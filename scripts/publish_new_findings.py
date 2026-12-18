#!/usr/bin/env python3
# 用途：校验候选《新发现》数据并合入当前 main 主文件，同步归档与索引供 Actions 自动发布。
"""Validate a candidate New Findings payload against main and sync per-edition archives."""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGET = ROOT / "data" / "new-findings.json"
CHECK_SCRIPT = ROOT / "new-findings" / "check.py"


# 动态加载 new-findings/check.py，确保主干与本地共用同一套校验与归档逻辑。
def _load_checker():
    spec = importlib.util.spec_from_file_location("new_findings_check", CHECK_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载校验模块：{CHECK_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# 读取 JSON 文件中的 editions 列表并做基础类型校验。
def _load_editions(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("editions"), list):
        raise ValueError(f"{path} 缺少有效的 editions 列表")
    return payload["editions"]


# 校验候选数据相对当前 main 的增量合法性，写入主文件并同步归档。
def publish(candidate_path: Path, target_path: Path = DEFAULT_TARGET) -> dict[str, object]:
    """Validate candidate against current target, update target if new, and sync archive."""
    checker = _load_checker()
    candidate_editions = _load_editions(candidate_path)
    if not candidate_editions:
        raise ValueError("候选 data/new-findings.json 不能为空")

    previous_editions = _load_editions(target_path) if target_path.exists() else []

    # 幂等保护：若最新一期与 main 完全一致，仅校验并确保归档同步，不重复提交。
    if previous_editions and candidate_editions[0] == previous_editions[0]:
        if candidate_editions != previous_editions:
            raise ValueError("候选文件与 main 最新一期相同，但历史期次存在分歧")
        checker.validate(previous_editions)
        archive_root = checker.sync_archive(previous_editions, target_path)
        lead = previous_editions[0]
        return {
            "changed": False,
            "edition_id": lead["id"],
            "slug": lead["items"][0]["id"],
            "count": len(previous_editions),
            "archive_root": str(archive_root),
        }

    # 严格保留历史：每次只能且必须在原历史开头新增恰好 1 期。
    if not (
        len(candidate_editions) == len(previous_editions) + 1
        and candidate_editions[1:] == previous_editions
    ):
        raise ValueError("每次只在文件开头新增一期。过去各期必须原样保留")

    checker.validate(candidate_editions)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(
        json.dumps({"editions": candidate_editions}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    archive_root = checker.sync_archive(candidate_editions, target_path)
    lead = candidate_editions[0]
    return {
        "changed": True,
        "edition_id": lead["id"],
        "slug": lead["items"][0]["id"],
        "count": len(candidate_editions),
        "archive_root": str(archive_root),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path, help="来自投稿分支的候选 data/new-findings.json")
    parser.add_argument(
        "--target",
        type=Path,
        default=DEFAULT_TARGET,
        help="当前 main 上的目标 data/new-findings.json",
    )
    args = parser.parse_args(argv)
    try:
        result = publish(args.candidate, args.target)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as error:
        parser.exit(1, f"发布校验未通过：{error}\n")
    status = "已更新" if result["changed"] else "已是最新，无需重复提交"
    print(
        f"{status}：{result['edition_id']} ({result['slug']})，共 {result['count']} 期，归档已同步至 {result['archive_root']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
