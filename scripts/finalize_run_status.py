#!/usr/bin/env python3
"""生成并校验每日市场早报的标准运行状态文件。"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


# 项目根目录：当前脚本位于 scripts/，因此向上一级就是仓库根目录
ROOT = Path(__file__).resolve().parents[1]

# 默认运行状态文件位置
DEFAULT_STATUS = ROOT / "data" / "run-status.json"

# 运行日期和更新时间统一使用上海时区
SHANGHAI = ZoneInfo("Asia/Shanghai")

# 允许写入状态文件的最终状态
TERMINAL_STATUSES = {
    "success",         # 本次任务成功完成
    "no_new_session",  # 没有新的交易日，无需生成早报
    "failed",          # 本次任务失败
}

# 允许记录的流程阶段
STAGES = {
    "packet",    # 行情数据包生成阶段
    "briefing",  # 早报观点生成或合并阶段
    "commit",    # Git 提交或推送阶段
    "deploy",    # GitHub Pages 部署阶段
    "x",         # X 发布阶段
    "done",      # 整个流程已经结束
}

# Git 完整 Commit SHA 必须是 40 位小写十六进制字符
SHA_PATTERN = re.compile(r"[0-9a-f]{40}")

# X Post ID 只允许包含数字，最长 25 位
POST_ID_PATTERN = re.compile(r"\d{1,25}")


class RunStatusError(RuntimeError):
    """运行状态不符合公开状态文件约定时抛出的异常。"""


def iso_date(
    value: object,
    label: str,
    *,
    optional: bool = False,
) -> str | None:
    """校验并标准化 YYYY-MM-DD 格式的日期。

    value:
        需要检查的原始值。

    label:
        字段名称，仅用于生成错误信息。

    optional:
        是否允许该日期为空。允许为空时返回 None。
    """

    # 将输入统一转换成去除首尾空格的字符串
    text = str(value or "").strip()

    # 可选字段为空时直接返回 None
    if not text and optional:
        return None

    try:
        # fromisoformat 负责验证日期是否合法，
        # isoformat 再将结果统一输出为 YYYY-MM-DD
        return dt.date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise RunStatusError(f"{label} must be YYYY-MM-DD") from exc


def parse_datetime(value: str | None) -> dt.datetime:
    """解析带时区的 ISO 时间。

    未提供时间时，使用当前 UTC 时间。
    """

    if not value:
        return dt.datetime.now(dt.timezone.utc)

    try:
        # Python 的 fromisoformat 不直接识别结尾的 Z，
        # 因此先将 Z 转换成等价的 +00:00
        parsed = dt.datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )
    except ValueError as exc:
        raise RunStatusError("--now must be an ISO datetime") from exc

    # 禁止使用不带时区的信息，避免服务器时区不同造成日期偏差
    if parsed.tzinfo is None:
        raise RunStatusError("--now must include a timezone")

    return parsed


def today_shanghai(now: dt.datetime) -> str:
    """将指定时间转换成上海时区，并返回当地日期。"""

    return now.astimezone(SHANGHAI).date().isoformat()


def build_status(
    *,
    status: str,
    stage: str,
    run_date: str,
    as_of: str | None,
    briefing_commit: str | None,
    x_post_id: str | None,
    x_post_url: str | None,
    reason_code: str | None,
    now: dt.datetime,
) -> dict[str, Any]:
    """构造标准运行状态，并在返回前进行完整校验。"""

    payload = {
        # 本次自动化任务实际运行的上海日期
        "runDate": run_date,

        # 本期早报对应的美股交易日
        "asOf": as_of,

        # success、no_new_session 或 failed
        "status": status,

        # 本次任务最终停留的流程阶段
        "stage": stage,

        # 发布早报所对应的完整 Git Commit SHA
        "briefingCommit": briefing_commit or None,

        # 已确认发布的 X Post ID
        "xPostId": x_post_id or None,

        # 已确认发布的 X Post 链接
        "xPostUrl": x_post_url or None,

        # 跳过、暂停或失败的结构化原因代码
        "reasonCode": reason_code or None,

        # 状态文件最后更新时间，统一记录为上海时区
        "updatedAt": now.astimezone(SHANGHAI).isoformat(
            timespec="seconds"
        ),
    }

    # 写入文件前先确保各字段之间的组合符合约定
    validate_status(payload)

    return payload


def validate_status(payload: object) -> None:
    """校验运行状态对象是否符合公开状态文件约定。"""

    # 最外层必须是 JSON 对象
    if not isinstance(payload, dict):
        raise RunStatusError("run status must be an object")

    # runDate 必填，asOf 可以为空
    iso_date(payload.get("runDate"), "runDate")
    iso_date(payload.get("asOf"), "asOf", optional=True)

    status = payload.get("status")
    stage = payload.get("stage")
    reason = payload.get("reasonCode")

    # 检查状态和阶段是否属于允许范围
    if status not in TERMINAL_STATUSES:
        raise RunStatusError(f"unsupported status: {status}")

    if stage not in STAGES:
        raise RunStatusError(f"unsupported stage: {stage}")

    # ---------------------------------------------------------
    # 成功状态校验
    # ---------------------------------------------------------
    if status == "success":
        # 成功意味着整条流程已经结束
        if stage != "done":
            raise RunStatusError("success requires stage=done")

        # 成功发布必须明确对应哪个交易日
        if not payload.get("asOf"):
            raise RunStatusError("success requires asOf")

        commit = str(payload.get("briefingCommit") or "")
        post_id = str(payload.get("xPostId") or "")
        post_url = str(payload.get("xPostUrl") or "")

        # 成功状态必须包含完整的 40 位 Commit SHA
        if not SHA_PATTERN.fullmatch(commit):
            raise RunStatusError(
                "success requires a full 40-character briefingCommit"
            )

        # 如果 X 自动发布处于暂停状态，
        # 网站可以单独发布成功，但不得填写 X Post 信息
        if reason == "x_publication_paused":
            if post_id or post_url:
                raise RunStatusError(
                    "website-only success while X is paused "
                    "cannot contain an X Post"
                )

        else:
            # 正常的完整成功状态不允许携带其他原因代码
            if reason is not None:
                raise RunStatusError(
                    "success reasonCode must be null unless "
                    "X publication is paused"
                )

            # X 没有暂停时，成功状态必须包含有效的 Post ID 和链接
            if (
                not POST_ID_PATTERN.fullmatch(post_id)
                or not post_url.startswith("https://x.com/")
            ):
                raise RunStatusError(
                    "success requires a confirmed X Post ID and URL"
                )

    # ---------------------------------------------------------
    # 没有新交易日状态校验
    # ---------------------------------------------------------
    elif status == "no_new_session":
        # 没有新交易日也属于正常结束，因此阶段必须是 done，
        # 同时必须写明跳过原因
        if stage != "done" or not reason:
            raise RunStatusError(
                "no_new_session requires stage=done and a reasonCode"
            )

        # 没有发布新早报时，不应该存在 X Post 信息
        if payload.get("xPostId") or payload.get("xPostUrl"):
            raise RunStatusError(
                "no_new_session cannot contain an X Post"
            )

    # ---------------------------------------------------------
    # 失败状态校验
    # ---------------------------------------------------------
    elif not reason:
        # 失败状态必须提供机器可读的原因代码
        raise RunStatusError("failed requires a reasonCode")


def atomic_write(
    path: Path,
    payload: dict[str, Any],
) -> None:
    """通过临时文件原子写入状态，避免产生半写入文件。"""

    # 确保目标目录存在
    path.parent.mkdir(parents=True, exist_ok=True)

    # 先写入同目录下的临时文件
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # 写入完成后再原子替换正式文件
    temporary.replace(path)


def github_output(**values: object) -> None:
    """将结果写入 GitHub Actions 的步骤输出文件。"""

    # GitHub Actions 会通过这个环境变量提供输出文件位置
    target = os.getenv("GITHUB_OUTPUT")

    # 在普通本地环境中运行时可能没有该变量，此时无需处理
    if not target:
        return

    # 使用追加模式，避免覆盖同一步骤已经写入的其他输出
    with Path(target).open("a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(
                f"{key}={'' if value is None else value}\n"
            )


def parse_args() -> argparse.Namespace:
    """读取命令行参数。"""

    parser = argparse.ArgumentParser(description=__doc__)

    # 状态文件输出路径，默认写入 data/run-status.json
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_STATUS,
    )

    # 可选的指定当前时间，主要用于测试
    parser.add_argument("--now")

    # 本期早报对应的完整 Git Commit SHA
    parser.add_argument(
        "--briefing-commit",
        default="",
    )

    # 本次运行的最终状态
    parser.add_argument(
        "--status",
        choices=sorted(TERMINAL_STATUSES),
    )

    # 本次运行最终停留的阶段
    parser.add_argument(
        "--stage",
        choices=sorted(STAGES),
    )

    # 自动化运行日期
    parser.add_argument("--run-date")

    # 本期早报对应的交易日
    parser.add_argument("--as-of")

    # 已确认的 X Post ID
    parser.add_argument("--x-post-id")

    # 已确认的 X Post 链接
    parser.add_argument("--x-post-url")

    # 跳过、暂停或失败的原因代码
    parser.add_argument("--reason-code")

    return parser.parse_args()


def main() -> int:
    """读取参数、生成状态、写入文件并返回退出码。"""

    args = parse_args()

    try:
        # 解析当前时间；未传入时使用当前 UTC 时间
        now = parse_datetime(args.now)

        # 当前脚本采用直接模式调用，
        # 因此 status 和 stage 都是必填参数
        if not args.status or not args.stage:
            raise RunStatusError(
                "direct mode requires --status and --stage"
            )

        # 构造并校验标准运行状态
        payload = build_status(
            status=args.status,
            stage=args.stage,

            # 未显式提供运行日期时，使用上海时区当天日期
            run_date=(
                iso_date(
                    args.run_date,
                    "runDate",
                    optional=True,
                )
                or today_shanghai(now)
            ),

            # asOf 可以为空，例如部分失败场景可能尚未确定交易日
            as_of=iso_date(
                args.as_of,
                "asOf",
                optional=True,
            ),

            # 空字符串统一转换成 None
            briefing_commit=(
                str(args.briefing_commit or "").strip()
                or None
            ),
            x_post_id=(
                str(args.x_post_id or "").strip()
                or None
            ),
            x_post_url=(
                str(args.x_post_url or "").strip()
                or None
            ),
            reason_code=(
                str(args.reason_code or "").strip()
                or None
            ),
            now=now,
        )

        # 以原子方式写入 data/run-status.json
        atomic_write(args.output, payload)

        # 同时将关键字段暴露给后续 GitHub Actions 步骤
        github_output(
            status=payload["status"],
            stage=payload["stage"],
            as_of=payload.get("asOf"),
            reason_code=payload.get("reasonCode"),
        )

        # 在工作流日志中输出简洁结果
        print(
            f"Run status finalized: {payload['status']} "
            f"({payload['stage']}, "
            f"{payload.get('asOf') or 'no asOf'})."
        )

        return 0

    except RunStatusError as exc:
        # 业务校验失败时输出错误，并返回非零退出码，
        # 使 GitHub Actions 将该步骤标记为失败
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    # 将 main 返回值作为脚本进程退出码
    raise SystemExit(main())
