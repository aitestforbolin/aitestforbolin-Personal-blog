#!/usr/bin/env python3
"""Build the Yahoo Finance input packet for the daily market briefing."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
import http.client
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
SECTORS = {symbol: symbol for symbol in "XLK XLY XLC XLV XLU XLP XLE XLI XLB XLRE XLF".split()}
SECTORS = {"SOX": "^SOX", **SECTORS}
MARKETS = {**CORE, **SECTORS}
MACROS = {
    "DXY": ("DX-Y.NYB", "index"), "US05Y": ("^FVX", "yield"),
    "US10Y": ("^TNX", "yield"), "US30Y": ("^TYX", "yield"),
    "BRENT": ("BZ=F", "USD"), "GOLD": ("GC=F", "USD"), "BTCUSD": ("BTC-USD", "USD"),
}

#检查一个值是不是有效的有限数字（排除 True/False、NaN 和无穷大）。
def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


#向 Yahoo Finance 接口拉取行情数据，内置 query1/query2 切换重试机制，并校验返回的标的代码是否一致。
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


#从 Yahoo 返回的日线结果里，提取 {时间戳: 收盘价} 字典，顺手过滤掉无效数据。
def chart_closes(result):
    timestamps = result.get("timestamp") or []
    quotes = result["indicators"]["quote"][0]["close"] if timestamps else []
    if len(timestamps) != len(quotes):
        raise ValueError("Yahoo timestamps and close values differ in length")
    return {ts: close for ts, close in zip(timestamps, quotes)
            if number(ts) and number(close)}


#抓取单个宏观资产在目标交易日的起止价格和涨跌幅。美债收益率（yield）走常规交易时段逻辑，其余宏观品种（美元、原油、黄金、BTC）走美东 09:30–16:00 的 5 分钟 K 线逻辑。
def macro_session_row(market_id, trading_date):
    """Measure macro instruments from the U.S. regular-session opening to its final quote."""
    symbol, unit = MACROS[market_id]
    session_start = dt.datetime.combine(dt.date.fromisoformat(trading_date), dt.time(9, 30), ET)

    if unit == "yield":
        # Yahoo's CBOE yield-index intraday chart bars are not consistently exposed
        # by the chart endpoint. Use the target daily bar's open and last quote,
        # never the previous daily close or daily percentage change.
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
            if (number(timestamp) and number(opening) and opening > 0 and
                    dt.datetime.fromtimestamp(timestamp, ET).date().isoformat() == trading_date):
                start_price = float(opening)
                break
        end_price = meta.get("regularMarketPrice")
        if (regular_start.date().isoformat() != trading_date or
                regular_end.date().isoformat() != trading_date or
                quote_time.date().isoformat() != trading_date):
            raise ValueError(f"{symbol}: Yahoo regular period or quote does not belong to the target trading day")
        if not (regular_start <= quote_time <= regular_end + dt.timedelta(minutes=5)):
            raise ValueError(f"{symbol}: quote is outside its Yahoo regular trading period")
        if not number(start_price) or not number(end_price) or start_price <= 0 or end_price <= 0:
            raise ValueError(f"{symbol}: Yahoo regular-session open or final quote is unavailable")
        row = {
            "startAt": regular_start.isoformat(), "endAt": quote_time.isoformat(),
            "regularStartAt": regular_start.isoformat(), "regularEndAt": regular_end.isoformat(),
            "startPrice": float(start_price), "endPrice": float(end_price),
            "changePercent": round((end_price / start_price - 1) * 100, 6),
            "changeBasis": "yahoo_regular_quote_session", "interval": "session_quote",
            "startBar": "daily open", "endBar": "regularMarketPrice",
        }
        row["changeBp"] = round((end_price - start_price) * 100, 4)
        return row

    session_end = dt.datetime.combine(dt.date.fromisoformat(trading_date), dt.time(16, 0), ET)
    result = yahoo_chart(symbol, "5m",
                         period1=int((session_start - dt.timedelta(minutes=5)).timestamp()),
                         period2=int((session_end + dt.timedelta(minutes=5)).timestamp()))
    timestamps = result.get("timestamp") or []
    quote = result.get("indicators", {}).get("quote", [{}])[0]
    opens, closes = quote.get("open") or [], quote.get("close") or []
    if len(timestamps) != len(opens) or len(timestamps) != len(closes):
        raise ValueError(f"{symbol}: Yahoo timestamps and intraday bars differ in length")
    bars = {}
    for ts, opening, closing in zip(timestamps, opens, closes):
        if not number(ts):
            continue
        stamp = dt.datetime.fromtimestamp(ts, ET)
        if stamp.date().isoformat() == trading_date:
            bars[stamp.strftime("%H:%M")] = {"open": opening, "close": closing}

    start_price = start_at = start_bar = None
    start_candidates = sorted(
        (bar_time, bar) for bar_time, bar in bars.items()
        if "09:30" <= bar_time <= "10:00"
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

    end_price = end_at = end_bar = None
    end_candidates = sorted(
        (bar_time, bar) for bar_time, bar in bars.items()
        if "15:30" <= bar_time <= "15:55"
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
        "startAt": start_at.isoformat(), "endAt": end_at.isoformat(),
        "startPrice": start_price, "endPrice": end_price,
        "changePercent": round((end_price / start_price - 1) * 100, 6),
        "changeBasis": "yahoo_intraday_us_equity_session", "interval": "5m",
        "startBar": start_bar, "endBar": end_bar,
    }


#macro_session_row 的安全外壳。抓成功标 available: True，抓失败捕获异常并标 available: False、记录报错原因，防止单项失败拖垮整个脚本。
def macro_asset_row(market_id, trading_date):
    """Return one macro asset using only its U.S. equity-session range."""
    symbol, unit = MACROS[market_id]
    try:
        session = {"available": True, **macro_session_row(market_id, trading_date)}
    except (OSError, http.client.HTTPException, LookupError, TypeError, ValueError, ArithmeticError) as error:
        session = {"available": False, "reason": str(error)}
    return {"id": market_id, "symbol": symbol, "unit": unit, "session": session}


#抓取单个美股指数或板块 ETF 的最新已完成日线收盘价、前一日收盘价和常规时段涨跌幅，并校验日期与收盘时间。
def market_row(market_id, now):
    """Read daily close data for U.S. indices and sectors only."""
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
    row = {"id": market_id, "symbol": symbol, "priceDate": price_date, "price": price,
           "previousCloseDate": prior_date, "previousClose": prior}
    change = meta.get("regularMarketChangePercent")
    quoted_price = meta.get("regularMarketPrice")
    verified_quote = (
        price_date == quote_time.date().isoformat()
        and number(quoted_price) and quoted_price > 0
        and number(change)
    )
    if not verified_quote:
        raise ValueError("Yahoo regular-session percentage does not match the completed daily close")
    return {**row, "price": quoted_price, "changePercent": change, "changeBasis": "yahoo_regular_quote"}


#并发调度器，用 4 个线程同时抓取一组标的，分别返回“成功结果字典”和“报错列表”。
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


#从成功抓取的核心美股指数里，找出最新的 (上一交易日, 当前交易日) 日期组合。
def session_pair(core):
    """Any successfully fetched market can identify a session; no unanimity gate."""
    pairs = [(row.get("previousCloseDate"), row.get("priceDate")) for row in core.values()]
    pairs = [(previous, date) for previous, date in pairs if previous and date and previous < date]
    return max(pairs, key=lambda pair: pair[1]) if pairs else (None, None)


#把核心指数、板块、宏观资产全部组装成最终的 JSON 数据包结构，同时汇总所有警告和完整性标记 complete
def build_packet(now, core, errors):
    markets, market_errors = collect(list(SECTORS), lambda key: market_row(key, now))
    all_markets = {**core, **markets}
    previous_date, date = session_pair(all_markets)
    # The scheduled collector runs after the U.S. close. If every daily quote
    # fails, still attempt the macro observations for that day.
    if not date:
        day = now.astimezone(ET).date()
        while day.weekday() >= 5:
            day -= dt.timedelta(days=1)
        date = day.isoformat()
    macros, macro_errors = collect(list(MACROS), lambda key: macro_asset_row(key, date))
    warnings = [*errors, *market_errors, *macro_errors]
    for key, (symbol, unit) in MACROS.items():
        macros.setdefault(key, {
            "id": key, "symbol": symbol, "unit": unit,
            "session": {"available": False, "reason": "Yahoo observation unavailable"},
        })
        if not macros[key].get("session", {}).get("available"):
            warnings.append(f"{key}: " + macros[key]["session"].get("reason", "unavailable"))
    complete = (set(all_markets) == set(MARKETS)
                and all(row.get("priceDate") == date for row in all_markets.values())
                and all(row.get("session", {}).get("available") for row in macros.values()))
    return {
        "generatedAt": now.isoformat(), "source": SOURCE,
        "tradingDate": date, "previousTradingDate": previous_date,
        "markets": list(all_markets.values()), "macroAssets": list(macros.values()),
        "validation": {"complete": complete, "criticalErrors": [], "warnings": warnings},
    }

#把本次抓取结果和同交易日的旧数据包合并——如果某个品种这次抓失败了、但上次成功过，就保留上次的有效数据，避免重试把已有数据覆盖没了。
def retain_available_rows(packet, previous):
    """A retry adds observations instead of losing an earlier successful row."""
    if not isinstance(previous, dict):
        return packet
    date = packet["tradingDate"]
    old_markets = {row["id"]: row for row in previous.get("markets", [])
                   if isinstance(row, dict) and row.get("priceDate") == date and row.get("id") in MARKETS}
    old_markets.update({row["id"]: row for row in packet["markets"] if row.get("priceDate") == date})
    packet["markets"] = list(old_markets.values())
    if previous.get("tradingDate") == date:
        old_macros = {row["id"]: row for row in previous.get("macroAssets", []) if isinstance(row, dict)}
        packet["macroAssets"] = [
            old_macros.get(row["id"], row)
            if not row.get("session", {}).get("available") and
               old_macros.get(row["id"], {}).get("session", {}).get("available")
            else row for row in packet["macroAssets"]
        ]
    if packet["previousTradingDate"] is None:
        packet["previousTradingDate"], _ = session_pair(old_markets)
    packet["validation"]["complete"] = (
        set(old_markets) == set(MARKETS) and
        all(row.get("session", {}).get("available") for row in packet["macroAssets"]))
    return packet


#读取上一次生成的旧数据包（优先读环境变量路径，其次从 Git 的 market-briefing-data 分支读取）。
def load_previous_packet():
    path = os.getenv("PREVIOUS_PACKET_PATH")
    try:
        if path:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        result = subprocess.run(
            ["git", "show", "refs/remotes/origin/market-briefing-data:data/market-briefing-packet.json"],
            capture_output=True, text=True, check=False,
        )
        return json.loads(result.stdout) if result.returncode == 0 else {}
    except (OSError, ValueError):
        return {}


#检查旧数据包是不是来源正确、日期匹配、且所有美股和宏观资产都已抓全。
def packet_is_already_complete(packet, previous_date, date):
    if not isinstance(packet, dict) or not previous_date or not date:
        return False
    if packet.get("source") != SOURCE:
        return False
    if (packet.get("previousTradingDate"), packet.get("tradingDate")) != (previous_date, date):
        return False
    if not packet.get("validation", {}).get("complete"):
        return False
    return ({row.get("id") for row in packet.get("markets", [])} == set(MARKETS)
            and all(row.get("session", {}).get("available") is True for row in packet.get("macroAssets", []))
            and len(packet.get("macroAssets", [])) == len(MACROS))


#检查旧数据包是不是今天美东时间 16:15（收盘后）才生成的。
def collected_this_evening(packet, now):
    if not isinstance(packet, dict):
        return False
    try:
        generated = dt.datetime.fromisoformat(packet["generatedAt"])
        if generated.tzinfo is None:
            return False
    except (KeyError, TypeError, ValueError):
        return False
    generated = generated.astimezone(ET)
    eastern_now = now.astimezone(ET)
    return (
        generated.date() == eastern_now.date()
        and generated.time() >= dt.time(16, 15)
        and generated <= eastern_now
    )

#结合上面两个函数，判断今天的数据是不是已经抓全了，如果是就直接跳过所有 Yahoo 请求。
def can_skip_before_fetching(packet, now):
    if not collected_this_evening(packet, now):
        return False
    date = now.astimezone(ET).date().isoformat()
    return packet_is_already_complete(packet, packet.get("previousTradingDate"), date)


#把 packet_ready=true/false 写入环境变量文件，通知后面的 GitHub Actions 步骤要不要继续执行。
def write_github_output(ready):
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(f"packet_ready={str(ready).lower()}\n")


#总入口。串联整条流水线：解析 --force 参数 → 读旧包 → 判断能否跳过 → 抓核心指数 → 再次判断能否跳过 → 抓全量并合并旧数据 → 原子写入 JSON 文件 → 打印警告。
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Rebuild an existing complete packet")
    args = parser.parse_args()
    now = dt.datetime.now(UTC)
    previous_packet = load_previous_packet()
    if not args.force and can_skip_before_fetching(previous_packet, now):
        print(f"Packet already complete for {previous_packet['tradingDate']}; skipping Yahoo requests.")
        write_github_output(False)
        return 0
    core, errors = collect(CORE, lambda key: market_row(key, now))
    if (not args.force and collected_this_evening(previous_packet, now)
            and packet_is_already_complete(previous_packet, *session_pair(core))):
        print(f"Latest completed U.S. session already covered by the packet for {previous_packet['tradingDate']}.")
        write_github_output(False)
        return 0

    packet = retain_available_rows(build_packet(now, core, errors), previous_packet)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(packet, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(OUTPUT)
    # Partial and even empty attempts are saved; consumers can still publish analysis.
    write_github_output(True)
    for warning in packet["validation"].get("warnings", []):
        print(f"Quote unavailable: {warning}")
    print(f"Packet saved for {packet['tradingDate']}; available data retained.")
    return 0

#启动式
if __name__ == "__main__":
    raise SystemExit(main())
