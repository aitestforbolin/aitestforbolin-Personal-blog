
#!/usr/bin/env python3
# 用途：合并 GPT 市场分析与可用的 Yahoo 行情，生成当日早报和历史归档。
"""Merge commentary and Yahoo market data into the daily briefing."""

import datetime as dt
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def assemble(comment, packet):
    """合并市场观点与 Yahoo 行情，并检查数据日期。"""
    date = comment["asOf"]
    previous = comment["previousTradingDate"]

    briefing = comment.get("briefing")
    has_briefing = (
        isinstance(briefing, dict)
        and isinstance(briefing.get("items"), list)
        and bool(briefing["items"])
    )
    view = comment.get("view")
    has_view = isinstance(view, list) and bool(view)

    if not has_briefing and not has_view:
        raise ValueError("Commentary is missing")

    usable = (
        isinstance(packet, dict)
        and packet.get("tradingDate") == date
        and (packet.get("previousTradingDate") in (None, previous))
    )

    markets = packet.get("markets", []) if usable else []

    # 只保留与分析最新交易日及上一交易日均严格一致的美股行情
    markets = [
        row for row in markets
        if row.get("priceDate") == date and row.get("previousCloseDate") == previous
    ]

    snapshot = {
        "asOf": date,
        "previousTradingDate": previous,
        "publishedAt": comment["publishedAt"],
        "source": "Yahoo Finance",
        "markets": markets,
        "verdict": comment.get("verdict", ""),
    }
    if has_briefing:
        snapshot["briefing"] = briefing
    if has_view:
        snapshot["view"] = view
    return snapshot

def main():
    """读取两份输入数据，生成早报和历史归档；运行状态由发布工作流写入。"""
    comment = json.loads(
        (ROOT / "data/market-briefing-commentary.json").read_text(
            encoding="utf-8"
        )
    )

    date = dt.date.fromisoformat(comment["asOf"]).isoformat()

    archive = (
        ROOT / "data/daily-market-status/archive" / (date + ".json")
    )

    # 从 market-briefing-data 分支读取 Yahoo 行情数据包
    try:
        result = subprocess.run(
            [
                "git",
                "show",
                "origin/market-briefing-data:data/market-briefing-packet.json"
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True
        )
        packet = json.loads(result.stdout)

    except (subprocess.SubprocessError, ValueError):
        packet = {}

    # 合并 GPT 观点和 Yahoo 行情
    snapshot = assemble(comment, packet)

    body = json.dumps(
        snapshot,
        ensure_ascii=False,
        allow_nan=False,
        indent=2
    ) + "\n"

    # 保存当日早报和历史归档
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text(body, encoding="utf-8")

    (ROOT / "data/daily-market-status.json").write_text(
        body,
        encoding="utf-8"
    )

if __name__ == "__main__":
    main()

