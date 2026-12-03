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
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "market-briefing-packet.json"
ET = ZoneInfo("America/New_York")
UTC = dt.timezone.utc
SCHEMA_VERSION = 5
PACKET_SCHEMA_VERSION = 12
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


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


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


def chart_closes(result):
    timestamps = result.get("timestamp") or []
    quotes = result["indicators"]["quote"][0]["close"] if timestamps else []
    if len(timestamps) != len(quotes):
        raise ValueError("Yahoo timestamps and close values differ in length")
    return {ts: close for ts, close in zip(timestamps, quotes)
            if number(ts) and number(close)}


def macro_session_row(market_id, trading_date):
    """Measure macro instruments from the U.S. regular-session opening to its final quote."""
    symbol, unit = MACROS[market_id]
    session_start = dt.datetime.combine(dt.date.fromisoformat(trading_date), dt.time(9, 30), ET)

    if unit == "yield":
        # Yahoo's CBOE yield-index intraday chart bars are not consistently exposed
        # by the chart endpoint. Use Yahoo's own regular-session open and last quote,
        # never the previous daily close or daily percentage change.
        result = yahoo_chart(symbol, "1d", range="5d")
        meta = result.get("meta") or {}
        zone = ZoneInfo(meta["exchangeTimezoneName"])
        quote_time = dt.datetime.fromtimestamp(meta["regularMarketTime"], ET)
        start_price = meta.get("regularMarketOpen")
        end_price = meta.get("regularMarketPrice")
        if quote_time.date().isoformat() != trading_date:
            raise ValueError(f"{symbol}: latest Yahoo quote does not belong to the target U.S. session")
        if not (dt.time(15, 30) <= quote_time.time() <= dt.time(16, 5)):
            raise ValueError(f"{symbol}: Yahoo final quote is outside the 15:30–16:05 ET close window")
        if not number(start_price) or not number(end_price) or start_price <= 0 or end_price <= 0:
            raise ValueError(f"{symbol}: Yahoo regular-session open or final quote is unavailable")
        regular_start = dt.datetime.fromtimestamp(meta["currentTradingPeriod"]["regular"]["start"], ET)
        if regular_start != session_start:
            raise ValueError(f"{symbol}: Yahoo regular-session open is not verified at 09:30 ET")
        row = {
            "startAt": session_start.isoformat(), "endAt": quote_time.isoformat(),
            "startPrice": float(start_price), "endPrice": float(end_price),
            "changePercent": round((end_price / start_price - 1) * 100, 6),
            "changeBasis": "yahoo_regular_quote_session", "interval": "session_quote",
            "startBar": "regularMarketOpen", "endBar": "regularMarketPrice",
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



def macro_asset_row(market_id, trading_date):
    """Return one macro asset using only its U.S. equity-session range."""
    symbol, unit = MACROS[market_id]
    try:
        session = {"available": True, **macro_session_row(market_id, trading_date)}
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        session = {"available": False, "reason": str(error)}
    return {"id": market_id, "symbol": symbol, "unit": unit, "session": session}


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
        and number(quoted_price) and abs(quoted_price - price) <= 0.005
        and number(change)
    )
    if not verified_quote:
        raise ValueError("Yahoo regular-session percentage does not match the completed daily close")
    return {**row, "changePercent": change, "changeBasis": "yahoo_regular_quote"}

def collect(ids, read):
    rows, errors = {}, []

    def attempt(market_id):
        try:
            return read(market_id), None
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            return None, f"{market_id}: {error}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        for market_id, (row, error) in zip(ids, pool.map(attempt, ids)):
            if error:
                errors.append(error)
            else:
                rows[market_id] = row
    return rows, errors


def session_pair(core):
    pairs = {(row["previousCloseDate"], row["priceDate"]) for row in core.values()}
    if set(core) == set(CORE) and len(pairs) == 1:
        previous, date = pairs.pop()
        if previous and previous < date:
            return previous, date
    return None, None


def build_packet(now, core, errors):
    previous_date, date = session_pair(core)
    errors = list(errors)
    markets, market_errors = collect(list(SECTORS), lambda key: market_row(key, now))
    errors.extend(market_errors)
    macros = {}
    if date:
        errors.extend(f"{key}: daily bars do not match the U.S. sessions {previous_date} → {date}"
                      for key in SECTORS if key in markets and
                      (markets[key]["previousCloseDate"], markets[key]["priceDate"]) != (previous_date, date))
        macros, macro_errors = collect(list(MACROS), lambda key: macro_asset_row(key, date))
        for error in macro_errors:
            market_id, _, reason = error.partition(": ")
            if market_id not in MACROS:
                continue
            symbol, unit = MACROS[market_id]
            macros[market_id] = {
                "id": market_id, "symbol": symbol, "unit": unit,
                "session": {"available": False, "reason": reason or error},
            }
        for market_id, (symbol, unit) in MACROS.items():
            macros.setdefault(market_id, {
                "id": market_id, "symbol": symbol, "unit": unit,
                "session": {"available": False, "reason": "No session result returned"},
            })
        if not any(row.get("session", {}).get("available") is True for row in macros.values()):
            errors.append("No macro assets have a valid U.S. equity-session range")
    else:
        errors.append("Yahoo core indices do not confirm the same pair of completed U.S. sessions")
    return {
        "schemaVersion": PACKET_SCHEMA_VERSION, "generatedAt": now.isoformat(), "source": SOURCE,
        "tradingDate": date, "previousTradingDate": previous_date,
        "markets": list({**core, **markets}.values()),
        "macroAssets": [macros[key] for key in MACROS if key in macros],
        "validation": {"complete": not errors, "criticalErrors": errors},
    }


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


def packet_is_already_complete(packet, previous_date, date):
    if not isinstance(packet, dict) or not previous_date or not date:
        return False
    if packet.get("schemaVersion") != PACKET_SCHEMA_VERSION or packet.get("source") != SOURCE:
        return False
    if (packet.get("previousTradingDate"), packet.get("tradingDate")) != (previous_date, date):
        return False
    if packet.get("validation") != {"complete": True, "criticalErrors": []}:
        return False
    return all(row.get("session", {}).get("available") is True for row in packet.get("macroAssets", [])) and len(packet.get("macroAssets", [])) == len(MACROS)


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


def can_skip_before_fetching(packet, now):
    if not collected_this_evening(packet, now):
        return False
    date = now.astimezone(ET).date().isoformat()
    return packet_is_already_complete(packet, packet.get("previousTradingDate"), date)


def write_github_output(ready):
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(f"packet_ready={str(ready).lower()}\n")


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

    packet = build_packet(now, core, errors)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(packet, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                         encoding="utf-8")
    temporary.replace(OUTPUT)
    ready = packet["validation"]["complete"]
    write_github_output(ready)
    if not ready:
        for error in packet["validation"]["criticalErrors"]:
            print(f"Packet validation failed: {error}")
        return 1
    print(f"Packet ready for {packet['tradingDate']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
