
#!/usr/bin/env python3
"""Merge commentary and Yahoo market data into the daily briefing."""

import datetime as dt
import json
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]


def assemble(comment, packet):
    """合并 GPT 市场观点与 Yahoo 行情，并检查数据日期。"""
    date = comment["asOf"]
    previous = comment["previousTradingDate"]

    if not isinstance(comment["view"], list) or not comment["view"]:
        raise ValueError("Commentary is missing")

    # 先检查整个行情数据包的交易日期
    usable = isinstance(packet, dict) and packet.get("tradingDate") == date

    markets = packet.get("markets", []) if usable else []
    macros = packet.get("macroAssets", []) if usable else []

    # 只保留与 GPT 分析日期一致的美股行情
    markets = [
        row for row in markets
        if row.get("priceDate") == date
    ]

    # 只排除日期不匹配的可用宏观行情，保留原有失败记录
    macros = [
        row for row in macros
        if not row.get("session", {}).get("available")
        or row.get("session", {}).get("priceDate") == date
    ]

    from build_market_briefing_packet import MACROS

    # 整理宏观资产，缺失项目标记为不可用
    macro_by_id = {row["id"]: row for row in macros}

    macro_rows = [
        macro_by_id.get(
            key,
            {
                "id": key,
                "symbol": symbol,
                "unit": unit,
                "session": {
                    "available": False,
                    "reason": "Target-session Yahoo data unavailable"
                }
            }
        )
        for key, (symbol, unit) in MACROS.items()
    ]

    return {
        "asOf": date,
        "previousTradingDate": previous,
        "publishedAt": comment["publishedAt"],
        "source": "Yahoo Finance",
        "markets": markets,
        "macroAssets": macro_rows,
        "view": comment["view"],
        "verdict": comment.get("verdict", "")
    }


def main():
    """读取两份输入数据，生成早报、历史归档和运行状态。"""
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

    # 更新本次早报运行状态
    now = dt.datetime.now(ZoneInfo("Asia/Shanghai"))

    status = {
        "runDate": now.date().isoformat(),
        "asOf": date,
        "status": "success",
        "stage": "done",
        "reasonCode": "x_publication_paused",
        "briefingCommit": None,
        "xPostId": None,
        "xPostUrl": None,
        "updatedAt": now.isoformat()
    }

    (ROOT / "data/run-status.json").write_text(
        json.dumps(status, indent=2) + "\n",
        encoding="utf-8"
    )


if __name__ == "__main__":
    main()
