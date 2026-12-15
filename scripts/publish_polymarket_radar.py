#!/usr/bin/env python3
# 用途：校验预测市场雷达发布内容，更新当期数据、历史归档和索引。
"""Validate and publish a Polymarket Radar edition to data/polymarket-radar*."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


# 把 GPT 的纯分析请求与对应候选包合并；全部行情数字和连续天数由程序填写。
def assemble_request(request: dict, packet: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now(SHANGHAI)
    if not isinstance(request, dict) or not isinstance(packet, dict):
        raise ValueError("Request and packet must be objects")
    original = {key: value for key, value in packet.items() if key != "packetId"}
    packet_id = hashlib.sha256(json.dumps(original, sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()
    if packet.get("packetId") != packet_id or request.get("packetId") != packet_id:
        raise ValueError("Request does not match the candidate packet fingerprint")
    fetched = datetime.fromisoformat(packet["fetchedAt"])
    if fetched.tzinfo is None or not -timedelta(minutes=5) <= now - fetched <= timedelta(hours=6):
        raise ValueError("Candidate packet is stale, future-dated or has no timezone")
    today = now.astimezone(SHANGHAI).date().isoformat()
    if request.get("reportDate") != today or packet.get("reportDate") != today or fetched.astimezone(SHANGHAI).date().isoformat() != today:
        raise ValueError("Request and packet must both belong to today's Shanghai date")
    items = request.get("items")
    if not isinstance(items, list) or len(items) != 6:
        raise ValueError("A publish request must contain exactly 6 topics")
    candidates = {candidate["slug"]: candidate for candidate in packet["candidates"]}
    result = []
    seen = set()
    for item in items:
        slug = item["slug"]
        if slug in seen or slug not in candidates:
            raise ValueError(f"Duplicate or unknown candidate: {slug}")
        seen.add(slug)
        if any(field in item for field in ("marketSnapshot", "streakDays", "polymarketUrl")):
            raise ValueError("GPT request must not supply market numbers, streaks or market URLs")
        candidate = candidates[slug]
        markets = candidate["topMarkets"]
        matching = [market for market in markets if market["label"] == item.get("headlineOutcome")]
        if len(matching) != 1:
            raise ValueError(f"headlineOutcome must uniquely match a candidate market label: {slug}")
        primary = matching[0]
        article = {key: item[key] for key in ("id", "slug", "category", "signalType", "title", "whyHotToday", "background", "proView", "conView", "sources")}
        article.update(streakDays=candidate["streakDays"], polymarketUrl=candidate["polymarketUrl"], marketSnapshot={
            "headlineOutcome": primary["label"], "probability": primary["probability"],
            "change24h": primary["change24h"], "volume24hUsd": candidate["volume24hUsd"],
            "secondaryOutcomes": [{"label": market["label"], "probability": market["probability"]}
                                  for market in markets if market is not primary][:3],
        })
        for field, minimum, maximum in (("title", 1, 22), ("whyHotToday", 40, 65), ("background", 45, 70)):
            if not minimum <= len(article[field]) <= maximum:
                raise ValueError(f"{slug}.{field} must contain {minimum}–{maximum} characters")
        for field in ("proView", "conView"):
            view = article[field]
            if not 1 <= len(view["label"]) <= 12 or not 35 <= len(view["text"]) <= 55:
                raise ValueError(f"Invalid {field} length for {slug}")
        if not isinstance(article["sources"], list) or not 1 <= len(article["sources"]) <= 2:
            raise ValueError(f"{slug} needs 1–2 news sources")
        result.append(article)
    if not isinstance(request.get("summary"), str) or not 1 <= len(request["summary"]) <= 75:
        raise ValueError("summary must contain 1–75 characters")
    return {"reportDate": today, "publishedAt": now.astimezone(SHANGHAI).isoformat(timespec="seconds"),
            "sourcePacketId": packet_id, "summary": request["summary"], "items": result}

# 允许的信号类型白名单（需与 SKILL.md 和前端标签保持一致）
VALID_SIGNAL_TYPES = {"资金主线", "概率异动", "规则争议", "前沿分歧"}
# 严格匹配 YYYY-MM-DD 日期格式的正则
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# 校验 AI 生成的整期 JSON 结构与必填字段，汇总返回所有错误列表（空列表表示通过）
def validate_edition(data: dict) -> list[str]:
    errors: list[str] = []

    # 1. 校验顶层元数据：发布日期、时间戳与本期导语
    report_date = data.get("reportDate")
    if not isinstance(report_date, str) or not DATE_RE.match(report_date):
        errors.append("reportDate must be YYYY-MM-DD")
    if not isinstance(data.get("publishedAt"), str) or not data["publishedAt"].strip():
        errors.append("publishedAt must be a non-empty ISO-8601 string")
    if not isinstance(data.get("summary"), str) or not data["summary"].strip():
        errors.append("summary must be a non-empty string")

    # 2. 校验条目列表存在且数量在 3~8 条之间；不合法则提前返回
    items = data.get("items")
    if not isinstance(items, list) or not (3 <= len(items) <= 8):
        errors.append("items must be a list of 3 to 8 entries")
        return errors

    # 3. 逐条校验每个热点议题的字段完整性与数据类型
    seen_ids: set[str] = set()
    for idx, item in enumerate(items, start=1):
        prefix = f"items[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix} must be an object")
            continue

        # 校验 id 非空且在本期内唯一
        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            errors.append(f"{prefix}.id is required")
        elif item_id in seen_ids:
            errors.append(f"{prefix}.id duplicate: {item_id}")
        else:
            seen_ids.add(item_id)

        # 校验基础文本字段均非空
        for field in ("slug", "category", "title", "whyHotToday", "background", "polymarketUrl"):
            val = item.get(field)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{prefix}.{field} must be a non-empty string")

        # 校验信号类型在白名单内
        sig = item.get("signalType")
        if sig not in VALID_SIGNAL_TYPES:
            errors.append(f"{prefix}.signalType must be one of {sorted(VALID_SIGNAL_TYPES)}")

        # 校验连续上榜天数为 >= 1 的整数
        streak = item.get("streakDays")
        if not isinstance(streak, int) or streak < 1:
            errors.append(f"{prefix}.streakDays must be an integer >= 1")

        # 校验行情快照：主档位名称非空，赔率/24h涨跌/24h成交额必须为数值
        snap = item.get("marketSnapshot")
        if not isinstance(snap, dict):
            errors.append(f"{prefix}.marketSnapshot must be an object")
        else:
            if not isinstance(snap.get("headlineOutcome"), str) or not snap["headlineOutcome"].strip():
                errors.append(f"{prefix}.marketSnapshot.headlineOutcome is required")
            for num_field in ("probability", "change24h", "volume24hUsd"):
                if type(snap.get(num_field)) not in (int, float) or not math.isfinite(snap[num_field]):
                    errors.append(f"{prefix}.marketSnapshot.{num_field} must be numeric")
            if type(snap.get("probability")) in (int, float) and not 0 <= snap["probability"] <= 100:
                errors.append(f"{prefix}.marketSnapshot.probability out of range")

        # 校验正方/反方观点均包含非空的标签与正文
        for view_field in ("proView", "conView"):
            view = item.get(view_field)
            if not isinstance(view, dict):
                errors.append(f"{prefix}.{view_field} must be an object")
            else:
                if not isinstance(view.get("label"), str) or not view["label"].strip():
                    errors.append(f"{prefix}.{view_field}.label is required")
                if not isinstance(view.get("text"), str) or not view["text"].strip():
                    errors.append(f"{prefix}.{view_field}.text is required")

        # 校验新闻来源列表非空，且每条均含媒体名与 http(s) 链接
        sources = item.get("sources")
        if not isinstance(sources, list) or not sources:
            errors.append(f"{prefix}.sources must be a non-empty list")
        else:
            for s_idx, src in enumerate(sources, start=1):
                if not isinstance(src, dict):
                    errors.append(f"{prefix}.sources[{s_idx}] must be an object")
                    continue
                if not isinstance(src.get("publisher"), str) or not src["publisher"].strip():
                    errors.append(f"{prefix}.sources[{s_idx}].publisher is required")
                url = src.get("url")
                if not isinstance(url, str) or not url.startswith(("https://", "http://")):
                    errors.append(f"{prefix}.sources[{s_idx}].url must be http(s)")

    return errors


# 读取并校验待发布 JSON，通过后同步写入最新文件、当日归档并重建历史日期索引
def publish(edition_path: Path, repo_root: Path, packet_path: Path | None = None,
            allow_overwrite: bool = False, validate_only: bool = False) -> None:
    data = json.loads(edition_path.read_text(encoding="utf-8"))
    if packet_path is not None:
        data = assemble_request(data, json.loads(packet_path.read_text(encoding="utf-8")))
    errors = validate_edition(data)
    if errors:
        raise ValueError("Validation failed:\n- " + "\n- ".join(errors))

    report_date = data["reportDate"]
    data_dir = repo_root / "data"
    radar_dir = data_dir / "polymarket-radar"
    archive_dir = radar_dir / "archive"
    if packet_path is not None:
        latest_path = data_dir / "polymarket-radar.json"
        if latest_path.exists() and json.loads(latest_path.read_text(encoding="utf-8")).get("reportDate", "") > report_date:
            raise ValueError("Refusing to replace a newer edition")
        archive_path = archive_dir / f"{report_date}.json"
        if archive_path.exists() and not allow_overwrite:
            previous = json.loads(archive_path.read_text(encoding="utf-8"))
            expected = dict(data, publishedAt=previous.get("publishedAt"))
            if expected != previous:
                raise ValueError("Today's archive already exists; explicit allow_overwrite is required")
            data = previous
    if validate_only:
        print(f"Validated Polymarket Radar for {report_date}; no files written.")
        return
    # 确保归档目录存在
    archive_dir.mkdir(parents=True, exist_ok=True)

    # 统一格式化为带缩进的 UTF-8 JSON，同时写入“最新一期”和“当日归档”
    formatted = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    (data_dir / "polymarket-radar.json").write_text(formatted, encoding="utf-8")
    (archive_dir / f"{report_date}.json").write_text(formatted, encoding="utf-8")

    # 扫描归档目录下所有合规日期文件，按日期倒序重建 index.json 供前端往期切换使用
    dates = sorted(
        {p.stem for p in archive_dir.glob("*.json") if DATE_RE.match(p.stem)},
        reverse=True,
    )
    index_payload = {"dates": dates}
    (radar_dir / "index.json").write_text(
        json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Published Polymarket Radar for {report_date} ({len(data['items'])} items, {len(dates)} archived dates).")


# 命令行入口：解析待发布 JSON 路径与仓库根目录，执行发布并返回退出码
def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and publish Polymarket Radar JSON.")
    parser.add_argument("input_json", help="Path to the edition JSON file to publish.")
    parser.add_argument("--packet", help="Merge an analysis-only request with this candidate packet.")
    parser.add_argument("--allow-overwrite", action="store_true", help="Explicitly replace today's archive.")
    parser.add_argument("--validate-only", action="store_true", help="Validate without writing output files.")
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Repository root directory (default: current directory).",
    )
    args = parser.parse_args()

    try:
        publish(Path(args.input_json), Path(args.repo_root), Path(args.packet) if args.packet else None,
                args.allow_overwrite, args.validate_only)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

