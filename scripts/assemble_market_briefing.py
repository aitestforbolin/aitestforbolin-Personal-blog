#!/usr/bin/env python3
"""Merge commentary and available Yahoo rows; no editorial review."""
import datetime as dt
import json
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]

def assemble(comment, packet):
    date = comment["asOf"]
    previous = comment["previousTradingDate"]
    if not isinstance(comment["view"], list) or not comment["view"]:
        raise ValueError("Commentary is missing")
    # Never attach stale quotes, even when the old packet was marked complete.
    usable = isinstance(packet, dict) and packet.get("schemaVersion") == 12 and packet.get("source") == "Yahoo Finance" and packet.get("tradingDate") == date and packet.get("previousTradingDate") == previous
    markets = packet.get("markets", []) if usable else []
    macros = packet.get("macroAssets", []) if usable else []
    markets = [row for row in markets if row.get("priceDate") == date and row.get("previousCloseDate") == previous]
    from build_market_briefing_packet import CORE, SECTORS, MACROS
    by_id = {row["id"]: row for row in markets}
    market_rows = [by_id.get(key, {"id": key, "symbol": symbol, "price": None, "changePercent": None}) for key, symbol in {**CORE, **SECTORS}.items()]
    macro_by_id = {row["id"]: row for row in macros}
    macro_rows = [macro_by_id.get(key, {"id": key, "symbol": symbol, "unit": unit, "session": {"available": False, "reason": "Target-session Yahoo data unavailable"}}) for key, (symbol, unit) in MACROS.items()]
    audit = dict(comment.get("sourceAudit", {}))
    audit.update({"packetAvailable": usable, "packetGeneratedAt": packet.get("generatedAt") if usable else None,
                  "criticalErrors": packet.get("validation", {}).get("criticalErrors", []) if usable else ["Target-session packet unavailable"]})
    return {"schemaVersion": 5, "asOf": date, "previousTradingDate": previous,
            "publishedAt": comment["publishedAt"], "source": "Yahoo Finance",
            "markets": market_rows, "macroAssets": macro_rows,
            "view": comment["view"], "verdict": comment.get("verdict", ""), "sourceAudit": audit}

def main():
    comment = json.loads((ROOT / "data/market-briefing-commentary.json").read_text())
    # Structural filename protection only, not a review of the generated article.
    date = dt.date.fromisoformat(comment["asOf"]).isoformat()
    archive = ROOT / "data/daily-market-status/archive" / (date + ".json")
    if archive.exists():
        print("Archive already exists; leaving published content unchanged.")
        return
    try:
        result = subprocess.run(["git", "show", "origin/market-briefing-data:data/market-briefing-packet.json"],
                                cwd=ROOT, capture_output=True, text=True, check=True)
        packet = json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError):
        packet = {}
    snapshot = assemble(comment, packet)
    body = json.dumps(snapshot, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    archive.parent.mkdir(parents=True, exist_ok=True)
    archive.write_text(body)
    (ROOT / "data/daily-market-status.json").write_text(body)
    now = dt.datetime.now(ZoneInfo("Asia/Shanghai"))
    status = {"schemaVersion": 1, "runDate": now.date().isoformat(), "asOf": date,
              "status": "success", "stage": "done", "reasonCode": "x_publication_paused",
              "briefingCommit": None, "xPostId": None, "xPostUrl": None, "updatedAt": now.isoformat()}
    (ROOT / "data/run-status.json").write_text(json.dumps(status, indent=2) + "\n")

if __name__ == "__main__":
    main()
