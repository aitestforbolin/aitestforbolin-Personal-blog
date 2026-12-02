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
SCHEMA_VERSION = 4
SOURCE = "Yahoo Finance"

CORE = {"SPX": "^GSPC", "IXIC": "^IXIC", "DJI": "^DJI"}
OTHER = {"VIX": "^VIX", "N225": "^N225", "KOSPI": "^KS11",
         "CSI300": "000300.SS", "HSI": "^HSI"}
SECTORS = {symbol: symbol for symbol in "XLK XLY XLC XLV XLU XLP XLE XLI XLB XLRE XLF".split()}
SECTORS = {"SOX": "^SOX", **SECTORS}
MARKETS = {**CORE, **OTHER, **SECTORS}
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


def market_row(market_id, now):
    symbol = MARKETS[market_id]
    result = yahoo_chart(symbol, "1d", range="1mo")
    meta = result["meta"]
    zone = ZoneInfo(meta["exchangeTimezoneName"])
    regular = meta["currentTradingPeriod"]["regular"]
    opening = dt.datetime.fromtimestamp(regular["start"], zone)
    closing = dt.datetime.fromtimestamp(regular["end"], zone)
    # Yahoo advertised 15:00 for KOSPI even though KRX's regular session ends at 15:30.
    if symbol == "^KS11":
        closing = max(closing, opening.replace(hour=15, minute=30, second=0))
    quote_time = dt.datetime.fromtimestamp(meta["regularMarketTime"], zone)
    # The HK closing auction can end up to two minutes before Yahoo's session end.
    last_quote = closing - dt.timedelta(minutes=2) if symbol == "^HSI" else closing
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
    if price <= 0 or (prior is not None and prior <= 0):
        raise ValueError("Yahoo returned a non-positive index or ETF close")
    calculated = (price / prior - 1) * 100 if prior else None
    change = meta.get("regularMarketChangePercent")
    quoted_price = meta.get("regularMarketPrice")
    verified_quote = (
        price_date == quote_time.date().isoformat()
        and number(quoted_price) and abs(quoted_price - price) <= 0.005
        and number(change)
        and (calculated is None or abs(change - calculated) <= 0.05)
    )
    if not verified_quote:
        if calculated is None:
            raise ValueError("Yahoo has no verified regular-session percentage or preceding close")
        change = round(calculated, 6)
    return {
        "id": market_id, "symbol": symbol, "priceDate": price_date, "price": price,
        "previousCloseDate": prior_date, "changePercent": change,
        "changeBasis": "yahoo_regular_quote" if verified_quote else "yahoo_daily_closes",
    }


def at_16_et(date):
    return int(dt.datetime.fromisoformat(f"{date}T16:00:00").replace(tzinfo=ET).timestamp())


def macro_row(market_id, previous_date, date):
    symbol, unit = MACROS[market_id]
    row = {"id": market_id, "symbol": symbol, "unit": unit}
    previous_anchor, current_anchor = at_16_et(previous_date), at_16_et(date)
    result = yahoo_chart(symbol, "1m", period1=previous_anchor - 7 * 3600, period2=current_anchor)
    closes = chart_closes(result)
    if not closes:
        raise ValueError("Yahoo returned an empty intraday chart")
    missing = {}
    for session, anchor in ((previous_date, previous_anchor), (date, current_anchor)):
        if anchor - 60 not in closes:
            preceding = [ts for ts in closes if anchor - 16 * 3600 <= ts < anchor]
            missing[session] = (
                dt.datetime.fromtimestamp(max(preceding), ET).isoformat() if preceding else None
            )
    if missing:
        return {**row, "status": "anchor_unavailable", "lastBarBeforeMissingAnchors": missing}
    previous, current = closes[previous_anchor - 60], closes[current_anchor - 60]
    if unit == "yield":
        change = {"changeBp": round((current - previous) * 100, 6)}
    elif previous:
        change = {"changePercent": round((current / previous - 1) * 100, 6)}
    else:
        raise ValueError("Yahoo returned a zero preceding anchor")
    return {**row, "status": "ok", "previous": previous, "current": current, **change}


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
    markets, market_errors = collect(list(OTHER) + list(SECTORS), lambda key: market_row(key, now))
    errors.extend(market_errors)
    macros = {}
    if date:
        errors.extend(f"{key}: daily bars do not match the U.S. sessions {previous_date} → {date}"
                      for key in SECTORS if key in markets and
                      (markets[key]["previousCloseDate"], markets[key]["priceDate"]) != (previous_date, date))
        macros, macro_errors = collect(MACROS, lambda key: macro_row(key, previous_date, date))
        errors.extend(macro_errors)
        errors.extend(f"{key}: Yahoo is missing a 16:00 ET anchor on {', '.join(row['lastBarBeforeMissingAnchors'])}"
                      for key, row in macros.items() if row["status"] == "anchor_unavailable")
    else:
        errors.append("Yahoo core indices do not confirm the same pair of completed U.S. sessions")
    return {
        "schemaVersion": SCHEMA_VERSION, "generatedAt": now.isoformat(), "source": SOURCE,
        "tradingDate": date, "previousTradingDate": previous_date,
        "macroBasis": "16:00 America/New_York, Yahoo 15:59 one-minute bar close",
        "markets": list({**core, **markets}.values()), "macroAssets": list(macros.values()),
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
    if packet.get("schemaVersion") != SCHEMA_VERSION or packet.get("source") != SOURCE:
        return False
    if (packet.get("previousTradingDate"), packet.get("tradingDate")) != (previous_date, date):
        return False
    if packet.get("validation") != {"complete": True, "criticalErrors": []}:
        return False
    for field, expected in (("markets", MARKETS),
                            ("macroAssets", {key: spec[0] for key, spec in MACROS.items()})):
        rows = packet.get(field)
        if not isinstance(rows, list) or len(rows) != len(expected):
            return False
        if any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows):
            return False
        if {row.get("id"): row.get("symbol") for row in rows} != expected:
            return False
    for row in packet["markets"]:
        price_date = row.get("priceDate")
        if not isinstance(price_date, str) or not number(row.get("price")) or row["price"] <= 0:
            return False
        if not number(row.get("changePercent")):
            return False
        if row["id"] in CORE or row["id"] in SECTORS:
            if (row.get("previousCloseDate"), price_date) != (previous_date, date):
                return False
    for row in packet["macroAssets"]:
        unit = MACROS[row["id"]][1]
        fields = ("previous", "current", "changeBp" if unit == "yield" else "changePercent")
        if row.get("status") != "ok" or row.get("unit") != unit:
            return False
        if not all(number(row.get(field)) for field in fields):
            return False
    return True


def can_skip_before_fetching(packet, now):
    if not isinstance(packet, dict):
        return False
    date, previous_date = packet.get("tradingDate"), packet.get("previousTradingDate")
    if not packet_is_already_complete(packet, previous_date, date):
        return False
    try:
        generated = dt.datetime.fromisoformat(packet["generatedAt"])
        if generated.tzinfo is None:
            return False
        generated = generated.astimezone(ET)
    except (KeyError, TypeError, ValueError):
        return False
    eastern_now = now.astimezone(ET)
    return (
        generated.date().isoformat() == date
        and generated.date() == eastern_now.date()
        and generated.time() >= dt.time(16, 15)
        and generated <= eastern_now
    )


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
    if not args.force and packet_is_already_complete(previous_packet, *session_pair(core)):
        print(f"Packet already complete for {previous_packet['tradingDate']}; skipping collection.")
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
