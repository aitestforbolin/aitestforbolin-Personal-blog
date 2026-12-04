#!/usr/bin/env python3
"""One-shot Yahoo daily-bar evidence collection; no production data writes."""
from __future__ import annotations

import datetime as dt
import json
import os
import platform
from pathlib import Path
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

# Reuse production symbols, URL encoding, request headers and urllib transport.
# Do NOT call yahoo_chart: it retries across hosts, forbidden for this diagnostic.
from build_market_briefing_packet import MACROS, Request, quote, urlencode, urlopen

UTC = dt.timezone.utc
BEIJING = ZoneInfo("Asia/Shanghai")
OUTPUT = Path("diagnostics/yahoo-daily-bars.json")
META_FIELDS = (
    "symbol", "exchangeName", "exchangeTimezoneName", "regularMarketTime",
    "regularMarketPrice", "chartPreviousClose", "currentTradingPeriod",
)

def iso(timestamp, zone):
    return dt.datetime.fromtimestamp(timestamp, zone).isoformat() if timestamp is not None else None

def collect_one(asset, symbol):
    query = urlencode({"interval": "1d", "includePrePost": "false", "range": "10d"})
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}?{query}"
    row = {"asset": asset, "requestedSymbol": symbol, "requestUrl": url,
           "requestedAtUTC": dt.datetime.now(UTC).isoformat(), "status": "error"}
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        # Exactly one request, sequential, with no host fallback or retry.
        with urlopen(request, timeout=15) as response:
            row["httpStatus"] = response.status
            row["rawResponseText"] = response.read().decode("utf-8")
        payload = json.loads(row["rawResponseText"])
        row["rawResponse"] = payload
        if payload.get("chart", {}).get("error"):
            raise ValueError(f"Yahoo chart error: {payload['chart']['error']}")
        result = payload["chart"]["result"][0]
        meta = result.get("meta") or {}
        row["meta"] = {key: meta.get(key) for key in META_FIELDS}
        if meta.get("symbol") != symbol:
            raise ValueError(f"Symbol mismatch: requested {symbol}, returned {meta.get('symbol')}")
        zone = ZoneInfo(meta["exchangeTimezoneName"])
        row["regularMarketTimeUTC"] = iso(meta.get("regularMarketTime"), UTC)
        row["regularMarketTimeBeijing"] = iso(meta.get("regularMarketTime"), BEIJING)
        row["regularMarketTimeExchange"] = iso(meta.get("regularMarketTime"), zone)
        row["currentTradingPeriodDecoded"] = {
            name: {key: {"timestamp": period.get(key), "utc": iso(period.get(key), UTC),
                         "beijing": iso(period.get(key), BEIJING),
                         "exchange": iso(period.get(key), zone)}
                   for key in ("start", "end")}
            for name, period in (meta.get("currentTradingPeriod") or {}).items()
        }
        timestamps = result.get("timestamp") or []
        quotes = (result.get("indicators", {}).get("quote") or [{}])[0]
        row["returnedBarCount"] = len(timestamps)
        row["arrayLengths"] = {field: len(quotes.get(field) or [])
                               for field in ("open", "high", "low", "close", "volume")}
        row["bars"] = []
        for i in range(max(0, len(timestamps) - 10), len(timestamps)):
            timestamp = timestamps[i]
            bar = {"timestamp": timestamp, "utc": iso(timestamp, UTC),
                   "beijing": iso(timestamp, BEIJING), "exchange": iso(timestamp, zone)}
            for field in ("open", "high", "low", "close", "volume"):
                values = quotes.get(field) or []
                bar[field] = values[i] if i < len(values) else None
            row["bars"].append(bar)
        row["status"] = "ok"
    except HTTPError as error:
        row.update(httpStatus=error.code, error=str(error),
                   errorBody=error.read().decode("utf-8", errors="replace"))
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
    row["receivedAtUTC"] = dt.datetime.now(UTC).isoformat()
    return row

def summary(report):
    lines = [
        "# Yahoo daily-bar diagnostic",
        f"- Actual start (UTC): {report['startedAtUTC']}",
        f"- Actual start (Beijing): {report['startedAtBeijing']}",
        f"- Runtime: Python {report['pythonVersion']}; runner {report['runnerOS']}",
        "- Request: interval=1d, range=10d; sequential; one attempt per asset.",
        "- 10d is a range, not a guarantee of 10 trading bars. Full response retained in JSON.",
        "- Timestamps are Yahoo bar labels, not proven close or settlement instants.",
        "- A single snapshot cannot establish when a tail bar stops changing.",
        "- Beijing 08:17 analysis is a separate inference unless this run actually starts then.",
        f"- Stopped on HTTP 429: {report['stoppedOn429']}",
        "",
        "| Asset | Status | Yahoo symbol | Exchange | Zone | Bars |",
        "|---|---|---|---|---|---|",
    ]
    for row in report["assets"]:
        meta = row.get("meta", {})
        lines.append(f"| {row['asset']} | {row['status']} | {meta.get('symbol', '')} | "
                     f"{meta.get('exchangeName', '')} | {meta.get('exchangeTimezoneName', '')} | "
                     f"{row.get('returnedBarCount', '')} |")
    for row in report["assets"]:
        lines.extend(["", f"## {row['asset']}", ""])
        if row["status"] != "ok":
            lines.append(row.get("error", row.get("reason", "Unavailable")))
            continue
        lines.extend(["```json", json.dumps(row["meta"], ensure_ascii=False, indent=2), "```", "",
                      f"regularMarketTime UTC: {row['regularMarketTimeUTC']}",
                      f"regularMarketTime Beijing: {row['regularMarketTimeBeijing']}", "",
                      "| Unix | UTC | Beijing | Exchange | Open | High | Low | Close | Volume |",
                      "|---|---|---|---|---|---|---|---|---|"])
        for bar in row["bars"]:
            lines.append("| " + " | ".join(str(bar[key]) for key in
                         ("timestamp", "utc", "beijing", "exchange", "open", "high", "low", "close", "volume")) + " |")
    return "\n".join(lines) + "\n"

def main():
    started = dt.datetime.now(UTC)
    report = {
        "startedAtUTC": started.isoformat(), "startedAtBeijing": started.astimezone(BEIJING).isoformat(),
        "pythonVersion": platform.python_version(), "runnerOS": os.getenv("RUNNER_OS"),
        "githubRunId": os.getenv("GITHUB_RUN_ID"), "githubSHA": os.getenv("GITHUB_SHA"),
        "requestPolicy": {"interval": "1d", "range": "10d", "host": "query1",
                          "maxAttemptsPerAsset": 1, "concurrent": False, "stopOn429": True},
        "boundaryStatus": "unconfirmed: raw snapshot only; analyze bar labels separately from close finality",
        "stoppedOn429": False, "assets": [],
    }
    for asset, (symbol, _unit) in MACROS.items():
        if report["stoppedOn429"]:
            row = {"asset": asset, "requestedSymbol": symbol, "status": "skipped",
                   "reason": "Not requested: an earlier asset returned HTTP 429."}
        else:
            row = collect_one(asset, symbol)
            report["stoppedOn429"] = row.get("httpStatus") == 429
        report["assets"].append(row)
        # Persist partial evidence after every asset, including failures and skips.
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(row, ensure_ascii=False), flush=True)
    report["finishedAtUTC"] = dt.datetime.now(UTC).isoformat()
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    rendered = summary(report)
    OUTPUT.with_suffix(".md").write_text(rendered, encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(rendered)
    print(f"Evidence: {OUTPUT}", flush=True)
    return 0 if all(row["status"] == "ok" for row in report["assets"]) else 1

if __name__ == "__main__":
    raise SystemExit(main())
