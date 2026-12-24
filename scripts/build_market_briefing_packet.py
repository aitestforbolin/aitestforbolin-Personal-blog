#!/usr/bin/env python3
# 用途：从 Yahoo Finance 采集美股指数及行业 ETF 日线，生成市场早报行情数据包。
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

YAHOO_HOSTS = ("query1", "query2", "query1")
RETRY_DELAY = 1

# 判断数值是否有效
def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

# 计算公历复活节日期（用于推导耶稣受难日休市）
def _easter_sunday(year):
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)

def _nth_weekday(year, month, weekday, n):
    first = dt.date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + dt.timedelta(days=offset + (n - 1) * 7)

def _last_weekday(year, month, weekday):
    last = dt.date(year, month + 1, 1) - dt.timedelta(days=1) if month < 12 else dt.date(year, 12, 31)
    offset = (last.weekday() - weekday) % 7
    return last - dt.timedelta(days=offset)

def _observed_fixed_holiday(year, month, day, *, observe_saturday=True):
    d = dt.date(year, month, day)
    if d.weekday() == 5:
        return d - dt.timedelta(days=1) if observe_saturday else None
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)
    return d

# 返回指定年份的纽交所常规休市日期集合
def us_market_holidays(year):
    holidays = {
        _nth_weekday(year, 1, 0, 3),        # MLK Jr. Day
        _nth_weekday(year, 2, 0, 3),        # Presidents' Day
        _easter_sunday(year) - dt.timedelta(days=2),  # Good Friday
        _last_weekday(year, 5, 0),          # Memorial Day
        _nth_weekday(year, 9, 0, 1),        # Labor Day
        _nth_weekday(year, 11, 3, 4),       # Thanksgiving Day
    }
    for month, day, observe_sat in ((1, 1, False), (6, 19, True), (7, 4, True), (12, 25, True)):
        if month == 6 and year < 2022:
            continue
        obs = _observed_fixed_holiday(year, month, day, observe_saturday=observe_sat)
        if obs is not None:
            holidays.add(obs)
    return holidays

def is_us_trading_day(day):
    return day.weekday() < 5 and day not in us_market_holidays(day.year)

def previous_us_trading_day(day):
    prev = day - dt.timedelta(days=1)
    while not is_us_trading_day(prev):
        prev -= dt.timedelta(days=1)
    return prev

# 根据美股交易日历与常规收盘时间，计算应精确匹配的（上一交易日, 最新已完成交易日）
def expected_trading_pair(now, reg_start=None, reg_end=None):
    now_et = now.astimezone(ET)
    day = now_et.date()
    if is_us_trading_day(day):
        if reg_start and reg_end and day == reg_start.date():
            if now < reg_end:
                day -= dt.timedelta(days=1)
        elif now_et.time() < dt.time(16, 0):
            day -= dt.timedelta(days=1)
    while not is_us_trading_day(day):
        day -= dt.timedelta(days=1)
    prior = previous_us_trading_day(day)
    return prior.isoformat(), day.isoformat()

# 请求 Yahoo Finance 接口，获取指定资产的行情数据
def yahoo_chart(symbol, interval="1d", hosts=YAHOO_HOSTS, **period):
    query = urlencode({"interval": interval, "includePrePost": "false", **period})
    errors = []
    for host in hosts:
        if errors and RETRY_DELAY:
            time.sleep(RETRY_DELAY)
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

# 获取最近一个月日线，按美股交易日历精确匹配最新交易日与上一交易日；缺失时切换备用域名重试
def fetch_daily(symbol, now):
    errors = []
    for idx, host in enumerate(YAHOO_HOSTS):
        if idx > 0 and RETRY_DELAY:
            time.sleep(RETRY_DELAY)
        try:
            result = yahoo_chart(symbol, "1d", hosts=(host,), range="1mo")
        except (HTTPError, URLError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
            errors.append(f"{host}: {error}")
            continue

        meta = result["meta"]
        zone = ZoneInfo(meta["exchangeTimezoneName"]) if meta.get("exchangeTimezoneName") else ET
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
            if bar_date > today:
                continue
            if reg_start and reg_end and bar_date == reg_start.date() and now < reg_end:
                continue
            completed[bar_date.isoformat()] = float(close)

        prior_date, price_date = expected_trading_pair(now, reg_start, reg_end)
        if price_date in completed and prior_date in completed:
            prior, price = completed[prior_date], completed[price_date]
            change_pct = round((price / prior - 1) * 100, 6)
            return price_date, price, prior_date, prior, change_pct

        missing = [d for d in (prior_date, price_date) if d not in completed]
        errors.append(f"{host}: missing daily close {', '.join(missing)}")

    raise ValueError(f"{symbol}: " + " / ".join(errors))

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

# 组织美股数据，检查完整性并生成数据包
def build_packet(now):
    expected_previous, expected_date = expected_trading_pair(now)
    raw_markets, warnings = collect(list(MARKETS), lambda k: market_row(k, now))
    markets = {}
    for market_id, row in raw_markets.items():
        if row.get("priceDate") == expected_date and row.get("previousCloseDate") == expected_previous:
            markets[market_id] = row
        else:
            warnings.append(
                f"{market_id}: unexpected session pair {row.get('previousCloseDate')}->{row.get('priceDate')} "
                f"(expected {expected_previous}->{expected_date})"
            )
    complete = set(markets) == set(MARKETS) and all(
        r.get("priceDate") == expected_date and r.get("previousCloseDate") == expected_previous
        for r in markets.values()
    )
    return {
        "generatedAt": now.isoformat(),
        "source": SOURCE,
        "tradingDate": expected_date,
        "previousTradingDate": expected_previous,
        "markets": list(markets.values()),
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
