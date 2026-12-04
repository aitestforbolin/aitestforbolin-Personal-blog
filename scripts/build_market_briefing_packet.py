#!/usr/bin/env python3
"""Build the Yahoo Finance input packet for the daily market briefing."""

# 本脚本负责从 Yahoo Finance 抓取市场行情，整理并输出市场早报数据包。

from __future__ import annotations

import datetime as dt
import http.client
import json
import math
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

# ==================== 路径、时区与数据来源配置 ====================
# 项目根目录、输出 JSON 文件位置，以及美东/UTC 时区。
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "market-briefing-packet.json"
ET = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
SOURCE = "Yahoo Finance"

# ==================== 需要抓取的市场标的 ====================
# CORE：主要美股指数；SECTORS：半导体指数和 11 个行业 ETF。
# MACROS：美元指数、美债收益率、布伦特原油、黄金和比特币。
CORE = {"SPX": "^GSPC", "IXIC": "^IXIC", "DJI": "^DJI", "VIX": "^VIX"}
SECTORS = {symbol: symbol for symbol in "XLK XLY XLC XLV XLU XLP XLE XLI XLB XLRE XLF".split()}
SECTORS = {"SOX": "^SOX", **SECTORS}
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


# 检查数值是否有效：只接受有限的整数或浮点数，不接受布尔值、NaN 和无穷大。
def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# 请求 Yahoo Finance Chart 接口获取指定标的行情；依次尝试 query1、query2、query1，
# 并检查返回的标的代码，避免接口返回了其他品种的数据。
def yahoo_chart(symbol, interval, **period):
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
    raise ValueError(f"{symbol} {interval}: " + " / ".join(errors))


# 从 Yahoo 日线结果中提取时间戳与收盘价，并过滤无效记录。
def chart_closes(result):
    timestamps = result.get("timestamp") or []
    quotes = result["indicators"]["quote"][0]["close"] if timestamps else []
    if len(timestamps) != len(quotes):
        raise ValueError("Yahoo timestamps and close values differ in length")
    return {ts: close for ts, close in zip(timestamps, quotes) if number(ts) and number(close)}


# 抓取单个宏观资产在目标交易日的开盘至收盘观察值。
# 美债收益率使用 Yahoo 日线 open 和 regularMarketPrice；其他宏观资产使用 5 分钟 K 线。
def macro_session_row(market_id, trading_date):
    """Measure macro instruments from the U.S. regular-session opening to its final quote."""
    symbol, unit = MACROS[market_id]
    session_start = dt.datetime.combine(dt.date.fromisoformat(trading_date), dt.time(9, 30), ET)

    # 美债收益率：使用 Yahoo 元数据中的常规交易时段，并从目标日期日线 open 提取起点。
    if unit == "yield":
        result = yahoo_chart(symbol, "1d", range="5d")
        meta = result.get("meta") or {}
        quote_time = dt.datetime.fromtimestamp(meta["regularMarketTime"], ET)
        regular = meta["currentTradingPeriod"]["regular"]
        regular_start = dt.datetime.fromtimestamp(regular["start"], ET)
        regular_end = dt.datetime.fromtimestamp(regular["end"], ET)
        start_price = None
        timestamps = result.get("timestamp") or []
        opens = result["indicators"]["quote"][0].get("open") or []
        if len(timestamps) != len(opens):
            raise ValueError(f"{symbol}: Yahoo daily timestamps and opens differ in length")
        for timestamp, opening in zip(timestamps, opens):
            if (
                number(timestamp)
                and number(opening)
                and opening > 0
                and dt.datetime.fromtimestamp(timestamp, ET).date().isoformat() == trading_date
            ):
                start_price = float(opening)
                break
        end_price = meta.get("regularMarketPrice")
        if (
            regular_start.date().isoformat() != trading_date
            or regular_end.date().isoformat() != trading_date
            or quote_time.date().isoformat() != trading_date
        ):
            raise ValueError(f"{symbol}: Yahoo regular period or quote does not belong to the target trading day")
        if not (regular_start <= quote_time <= regular_end + dt.timedelta(minutes=5)):
            raise ValueError(f"{symbol}: quote is outside its Yahoo regular trading period")
        if not number(start_price) or not number(end_price) or start_price <= 0 or end_price <= 0:
            raise ValueError(f"{symbol}: Yahoo regular-session open or final quote is unavailable")
        row = {
            "startAt": regular_start.isoformat(),
            "endAt": quote_time.isoformat(),
            "regularStartAt": regular_start.isoformat(),
            "regularEndAt": regular_end.isoformat(),
            "startPrice": float(start_price),
            "endPrice": float(end_price),
            "changePercent": round((end_price / start_price - 1) * 100, 6),
            "changeBasis": "yahoo_regular_quote_session",
            "interval": "session_quote",
            "startBar": "daily open",
            "endBar": "regularMarketPrice",
            "changeBp": round((end_price - start_price) * 100, 4),
        }
        return row

    # 其他宏观资产：按美东 09:30–16:00 常规交易时段，抓取 5 分钟 K 线。
    session_end = dt.datetime.combine(dt.date.fromisoformat(trading_date), dt.time(16, 0), ET)
    result = yahoo_chart(
        symbol,
        "5m",
        period1=int((session_start - dt.timedelta(minutes=5)).timestamp()),
        period2=int((session_end + dt.timedelta(minutes=5)).timestamp()),
    )
    timestamps = result.get("timestamp") or []
    quote_data = result.get("indicators", {}).get("quote", [{}])[0]
    opens, closes = quote_data.get("open") or [], quote_data.get("close") or []
    if len(timestamps) != len(opens) or len(timestamps) != len(closes):
        raise ValueError(f"{symbol}: Yahoo timestamps and intraday bars differ in length")

    # 将目标交易日的 5 分钟 K 线整理为按时刻索引的字典。
    bars = {}
    for ts, opening, closing in zip(timestamps, opens, closes):
        if not number(ts):
            continue
        stamp = dt.datetime.fromtimestamp(ts, ET)
        if stamp.date().isoformat() == trading_date:
            bars[stamp.strftime("%H:%M")] = {"open": opening, "close": closing}

    # 在开盘附近寻找可用起点；优先使用 K 线 open，缺失时使用该根 K 线 close。
    start_price = start_at = start_bar = None
    start_candidates = sorted(
        (bar_time, bar) for bar_time, bar in bars.items() if "09:30" <= bar_time <= "10:00"
    )
    for bar_time, bar in start_candidates:
        bar_at = dt.datetime.combine(session_start.date(), dt.time.fromisoformat(bar_time), ET)
        if number(bar.get("open")):
            start_price = float(bar["open"])
            start_at = bar_at
            start_bar = f"{bar_time} open"
            break
        if number(bar.get("close")):
            start_price = float(bar["close"])
            start_at = bar_at + dt.timedelta(minutes=5)
            start_bar = f"{bar_time} close"
            break

    # 在收盘前最后一段时间内，从最新的有效 K 线 close 寻找终点。
    end_price = end_at = end_bar = None
    end_candidates = sorted(
        (bar_time, bar) for bar_time, bar in bars.items() if "15:30" <= bar_time <= "15:55"
    )
    for bar_time, bar in reversed(end_candidates):
        if number(bar.get("close")):
            end_price = float(bar["close"])
            end_at = dt.datetime.combine(session_end.date(), dt.time.fromisoformat(bar_time), ET) + dt.timedelta(minutes=5)
            end_bar = f"{bar_time} close"
            break

    if start_price is None or end_price is None:
        raise ValueError(
            f"{symbol}: no usable intraday opening observation in 09:30–10:00 ET "
            "or closing observation in 15:30–16:00 ET"
        )
    if end_at <= start_at:
        raise ValueError(f"{symbol}: session end observation does not follow start observation")
    if start_price <= 0 or end_price <= 0:
        raise ValueError(f"{symbol}: non-positive U.S. session observation")

    return {
        "startAt": start_at.isoformat(),
        "endAt": end_at.isoformat(),
        "startPrice": start_price,
        "endPrice": end_price,
        "changePercent": round((end_price / start_price - 1) * 100, 6),
        "changeBasis": "yahoo_intraday_us_equity_session",
        "interval": "5m",
        "startBar": start_bar,
        "endBar": end_bar,
    }


# 单个宏观资产的容错包装：成功时标记 available=True；失败时记录原因，避免单项失败中断整批抓取。
def macro_asset_row(market_id, trading_date):
    symbol, unit = MACROS[market_id]
    try:
        session = {"available": True, **macro_session_row(market_id, trading_date)}
    except (OSError, http.client.HTTPException, LookupError, TypeError, ValueError, ArithmeticError) as error:
        session = {"available": False, "reason": str(error)}
    return {"id": market_id, "symbol": symbol, "unit": unit, "session": session}


# 抓取一个美股指数或行业 ETF 的日线数据，识别最新已完成交易日，并核验 Yahoo 当前报价。
def market_row(market_id, now):
    symbol = MARKETS[market_id]
    result = yahoo_chart(symbol, "1d", range="1mo")
    meta = result["meta"]
    zone = ZoneInfo(meta["exchangeTimezoneName"])
    regular = meta["currentTradingPeriod"]["regular"]
    opening = dt.datetime.fromtimestamp(regular["start"], zone)
    closing = dt.datetime.fromtimestamp(regular["end"], zone)
    quote_time = dt.datetime.fromtimestamp(meta["regularMarketTime"], zone)
    last_quote = closing - dt.timedelta(seconds=5)
    day = now.astimezone(zone).date()

    # 过滤掉尚未完成的交易日，只保留已经确认完成的日线收盘价。
    completed = {}
    for timestamp, close in sorted(chart_closes(result).items()):
        bar_time = dt.datetime.fromtimestamp(timestamp, zone)
        if bar_time.date() > day:
            continue
        if bar_time.date() == opening.date() and (now < closing or quote_time < last_quote):
            continue
        if bar_time.date() == day and opening.date() < day:
            continue
        if bar_time.date() == day and opening.date() > day and quote_time.date() != day:
            continue
        completed[bar_time.date().isoformat()] = close

    if not completed:
        raise ValueError("Yahoo has no verified completed daily bar")

    dates = sorted(completed)
    price_date = dates[-1]
    price = completed[price_date]
    prior_date = dates[-2] if len(dates) > 1 else None
    prior = completed.get(prior_date)
    if price <= 0 or prior is None or prior <= 0:
        raise ValueError("Yahoo returned a non-positive close or has no preceding completed daily bar")

    row = {
        "id": market_id,
        "symbol": symbol,
        "priceDate": price_date,
        "price": price,
        "previousCloseDate": prior_date,
        "previousClose": prior,
    }
    change = meta.get("regularMarketChangePercent")
    quoted_price = meta.get("regularMarketPrice")
    verified_quote = (
        price_date == quote_time.date().isoformat()
        and number(quoted_price)
        and quoted_price > 0
        and number(change)
    )
    if not verified_quote:
        raise ValueError("Yahoo regular-session percentage does not match the completed daily close")

    return {**row, "price": quoted_price, "changePercent": change, "changeBasis": "yahoo_regular_quote"}


# 并行抓取一组标的。最多使用 4 个线程，分别返回成功数据和失败原因。
def collect(ids, read):
    rows, errors = {}, []

    # 单个标的的抓取包装：捕获常见数据/API 异常，转为错误文本返回。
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


# 从成功取得的市场数据中，找出最新的“前一交易日—当前交易日”日期组合。
def session_pair(core):
    pairs = [(row.get("previousCloseDate"), row.get("priceDate")) for row in core.values()]
    pairs = [(previous, date) for previous, date in pairs if previous and date and previous < date]
    return max(pairs, key=lambda pair: pair[1]) if pairs else (None, None)


# 组装完整数据包：补抓行业板块、确定交易日期、抓取宏观资产，并计算完整性标记和警告。
def build_packet(now, core, errors):
    markets, market_errors = collect(list(SECTORS), lambda key: market_row(key, now))
    all_markets = {**core, **markets}
    previous_date, date = session_pair(all_markets)

    # 如果没有任何市场数据能确定交易日期，则退回到最近一个工作日作为目标日期。
    if not date:
        day = now.astimezone(ET).date()
        while day.weekday() >= 5:
            day -= dt.timedelta(days=1)
        date = day.isoformat()

    macros, macro_errors = collect(list(MACROS), lambda key: macro_asset_row(key, date))
    warnings = [*errors, *market_errors, *macro_errors]

    for key, (symbol, unit) in MACROS.items():
        macros.setdefault(
            key,
            {
                "id": key,
                "symbol": symbol,
                "unit": unit,
                "session": {"available": False, "reason": "Yahoo observation unavailable"},
            },
        )
        if not macros[key].get("session", {}).get("available"):
            warnings.append(f"{key}: " + macros[key]["session"].get("reason", "unavailable"))

    # complete 只描述数据包是否齐全；它不会阻止数据包保存或提交。
    complete = (
        set(all_markets) == set(MARKETS)
        and all(row.get("priceDate") == date for row in all_markets.values())
        and all(row.get("session", {}).get("available") for row in macros.values())
    )
    return {
        "generatedAt": now.isoformat(),
        "source": SOURCE,
        "tradingDate": date,
        "previousTradingDate": previous_date,
        "markets": list(all_markets.values()),
        "macroAssets": list(macros.values()),
        "validation": {"complete": complete, "criticalErrors": [], "warnings": warnings},
    }


# 合并本次数据与上一期数据：同一交易日中，本次抓取失败的项目尽量沿用之前成功的数据。
def retain_available_rows(packet, previous):
    """A retry adds observations instead of losing an earlier successful row."""
    if not isinstance(previous, dict):
        return packet
    date = packet["tradingDate"]
    # 仅取上一期中交易日期与本次相同的市场数据，避免把不同交易日的数据混在一起。
    old_markets = {
        row["id"]: row
        for row in previous.get("markets", [])
        if isinstance(row, dict) and row.get("priceDate") == date and row.get("id") in MARKETS
    }
    old_markets.update({row["id"]: row for row in packet["markets"] if row.get("priceDate") == date})
    packet["markets"] = list(old_markets.values())

    # 只有前后两份数据包属于同一交易日时，才允许沿用上一期的宏观资产数据。
    if previous.get("tradingDate") == date:
        old_macros = {row["id"]: row for row in previous.get("macroAssets", []) if isinstance(row, dict)}
        packet["macroAssets"] = [
            old_macros.get(row["id"], row)
            if not row.get("session", {}).get("available")
            and old_macros.get(row["id"], {}).get("session", {}).get("available")
            else row
            for row in packet["macroAssets"]
        ]

    if packet["previousTradingDate"] is None:
        packet["previousTradingDate"], _ = session_pair(old_markets)

    # 合并后重新计算完整性：所有市场标的齐全，且所有宏观资产均可用。
    packet["validation"]["complete"] = (
        set(old_markets) == set(MARKETS)
        and all(row.get("session", {}).get("available") for row in packet["macroAssets"])
    )
    return packet


# 读取上一份数据包：优先使用 PREVIOUS_PACKET_PATH；否则从已 fetch 的远程数据分支读取。
def load_previous_packet():
    path = os.getenv("PREVIOUS_PACKET_PATH")
    try:
        if path:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        result = subprocess.run(
            ["git", "show", "refs/remotes/origin/market-briefing-data:data/market-briefing-packet.json"],
            capture_output=True,
            text=True,
            check=False,
        )
        return json.loads(result.stdout) if result.returncode == 0 else {}
    except (OSError, ValueError):
        return {}


# 将 packet_ready 写入 GitHub Actions 的输出文件，供 YAML 后续步骤判断是否提交。
def write_github_output(ready):
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(f"packet_ready={str(ready).lower()}\n")


# 主流程：读取旧数据 → 抓取本次行情 → 合并可用旧数据 → 写入 JSON → 通知 GitHub Actions。
# 本版本不再判断当天是否已经生产过，每次启动都会重新请求 Yahoo Finance。
def main():
    now = dt.datetime.now(UTC)
    previous_packet = load_previous_packet()
    core, errors = collect(CORE, lambda key: market_row(key, now))
    packet = retain_available_rows(build_packet(now, core, errors), previous_packet)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(packet, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(OUTPUT)

    # 只要本次 JSON 成功写入，就通知 YAML 继续提交；即使部分行情缺失也会提交并保留 warnings。
    write_github_output(True)
    for warning in packet["validation"].get("warnings", []):
        print(f"Quote unavailable: {warning}")
    print(f"Packet saved for {packet['tradingDate']}; available data retained.")
    return 0


# 直接运行本文件时，执行主流程并将返回码交给操作系统。
if __name__ == "__main__":
    raise SystemExit(main())
