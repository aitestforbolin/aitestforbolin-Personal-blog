#!/usr/bin/env python3
"""Build the Yahoo Finance daily-bar input packet for the daily market briefing."""

from __future__ import annotations

import datetime as dt
import http.client
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "market-briefing-packet.json"
ET = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
SOURCE = "Yahoo Finance"

CORE = {"SPX": "^GSPC", "IXIC": "^IXIC", "DJI": "^DJI", "VIX": "^VIX"}
SECTORS = {
    "SOX": "^SOX",
    **{s: s for s in "XLK XLY XLC XLV XLU XLP XLE XLI XLB XLRE XLF".split()},
}
MARKETS = {**CORE, **SECTORS}
MACROS = {
    "DXY": ("DX-Y.NYB", "index"),
    "US05Y": ("^FVX", "yield"),
    "US10Y": ("^TNX", "yield"),
    "US30Y": ("^TYX", "yield"),
    "BRENT": ("BZ=F", "USD"),
    "GOLD": ("GC=F", "USD"),
    "BTCUSD": ("BTC-USD", "USD"),
}


# 判断数值是否有效
def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# 请求 Yahoo Finance 接口，获取指定资产的行情数据
def yahoo_chart(symbol, interval="1d", **period):
    query = urlencode({"interval": interval, "includePrePost": "false", **period})
    errors = []
    for host in ("query1", "query2", "query1"):
        if errors:
            time.sleep(1)
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}?{query}"
        request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
        try:
            with urlopen(request, timeout=15) as response:
                result = json.load(response)["chart"]["result"][0]
            if result["meta"]["symbol"] != symbol:
                raise ValueError("Yahoo returned a different symbol")
            return result
        except (HTTPError, URLError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
            errors.append(f"{host}: {error}")
    raise ValueError(f"{symbol}: " + " / ".join(errors))


# 获取最近一个月日线，过滤无效值与未完成日线，计算最近两根有效日线的涨跌幅
def fetch_daily(symbol, now):
    result = yahoo_chart(symbol, "1d", range="1mo")
    meta = result["meta"]
    tz_name = meta.get("exchangeTimezoneName") or "UTC"
    zone = ZoneInfo(tz_name)
    today = now.astimezone(zone).date()

    regular = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    reg_start = dt.datetime.fromtimestamp(regular["start"], zone) if regular.get("start") else None
    reg_end = dt.datetime.fromtimestamp(regular["end"], zone) if regular.get("end") else None

    timestamps = result.get("timestamp") or []
    closes = result["indicators"]["quote"][0].get("close") or [] if timestamps else []

    completed = {}
    for ts, close in zip(timestamps, closes):
        if not (number(ts) and number(close) and close > 0):
            continue
        bar_date = dt.datetime.fromtimestamp(ts, zone).date()
        if tz_name == "UTC" and bar_date >= today:
            continue
        if bar_date > today:
            continue
        if reg_start and reg_end and bar_date == reg_start.date() and now < reg_end:
            continue
        completed[bar_date.isoformat()] = float(close)

    dates = sorted(completed)
    if len(dates) < 2:
        raise ValueError("Not enough valid daily closes")

    prior_date, price_date = dates[-2], dates[-1]
    prior, price = completed[prior_date], completed[price_date]
    change_pct = round((price / prior - 1) * 100, 6)
    return price_date, price, prior_date, prior, change_pct


# 整理美股指数和行业 ETF 的行情数据
def market_row(market_id, now):
    symbol = MARKETS[market_id]
    price_date, price, prior_date, prior, change_pct = fetch_daily(symbol, now)
    return {
        "id": market_id,
        "symbol": symbol,
        "priceDate": price_date,
        "price": price,
        "previousCloseDate": prior_date,
        "previousClose": prior,
        "changePercent": change_pct,
        "changeBasis": "yahoo_daily_close",
    }


# 整理宏观资产行情，并在抓取失败时记录原因
def macro_asset_row(market_id, now):
    symbol, unit = MACROS[market_id]
    try:
        price_date, price, prior_date, prior, change_pct = fetch_daily(symbol, now)
        session = {
            "available": True,
            "priceDate": price_date,
            "previousCloseDate": prior_date,
            "startPrice": prior,
            "endPrice": price,
            "changePercent": change_pct,
            "changeBasis": "yahoo_daily_close",
        }
    except (OSError, http.client.HTTPException, LookupError, TypeError, ValueError, ArithmeticError) as error:
        session = {"available": False, "reason": str(error)}
    return {"id": market_id, "symbol": symbol, "unit": unit, "session": session}


# 并发抓取多项资产，并分别收集成功数据和失败原因
def collect(ids, read):
    rows, errors = {}, []

    def attempt(market_id):
        try:
            return read(market_id), None
        except (OSError, http.client.HTTPException, LookupError, TypeError, ValueError, ArithmeticError) as error:
            return None, f"{market_id}: {error}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        for market_id, (row, error) in zip(ids, pool.map(attempt, ids)):
            if error:
                errors.append(error)
            else:
                rows[market_id] = row
    return rows, errors


# 根据美股数据确定最新交易日期和前一交易日期
def session_pair(rows):
    pairs = [(r.get("previousCloseDate"), r.get("priceDate")) for r in rows.values()]
    pairs = [(p, d) for p, d in pairs if p and d and p < d]
    return max(pairs, key=lambda pair: pair[1]) if pairs else (None, None)


# 组织美股和宏观资产数据，检查完整性并生成数据包
def build_packet(now):
    markets, market_errors = collect(list(MARKETS), lambda k: market_row(k, now))
    macros, macro_errors = collect(list(MACROS), lambda k: macro_asset_row(k, now))
    previous_date, date = session_pair(markets)

    if not date:
        day = now.astimezone(ET).date()
        while day.weekday() >= 5:
            day -= dt.timedelta(days=1)
        date = day.isoformat()

    warnings = [*market_errors, *macro_errors]
    for key, row in macros.items():
        if not row.get("session", {}).get("available"):
            warnings.append(f"{key}: " + row["session"].get("reason", "unavailable"))

    complete = (
        set(markets) == set(MARKETS)
        and all(r.get("priceDate") == date for r in markets.values())
        and all(r.get("session", {}).get("available") for r in macros.values())
    )
    return {
        "generatedAt": now.isoformat(),
        "source": SOURCE,
        "tradingDate": date,
        "previousTradingDate": previous_date,
        "markets": list(markets.values()),
        "macroAssets": list(macros.values()),
        "validation": {"complete": complete, "criticalErrors": [], "warnings": warnings},
    }


# 主程序：启动数据生产、保存 JSON 并通知 GitHub Actions
def main():
    now = dt.datetime.now(UTC)
    packet = build_packet(now)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(packet, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(OUTPUT)

    if output_path := os.getenv("GITHUB_OUTPUT"):
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write("packet_ready=true\n")

    for warning in packet["validation"].get("warnings", []):
        print(f"Quote unavailable: {warning}")
    print(f"Packet saved for {packet['tradingDate']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
