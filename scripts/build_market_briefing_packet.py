#!/usr/bin/env python3
"""Build the machine-collected input packet for the daily market briefing."""

from __future__ import annotations

import datetime as dt
import json
import os
import socket
import subprocess
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "market-briefing-packet.json"
MARKETS_URL = os.getenv(
    "MARKETS_API_URL",
    "https://cross-asset-pulse.laibocszd.chatgpt.site/api/markets?range=5d",
)
BREADTH_URL = os.getenv(
    "BREADTH_API_URL",
    "https://cross-asset-pulse.laibocszd.chatgpt.site/api/breadth",
)
REQUIRED_MARKETS = {
    "SPX", "IXIC", "DJI", "SOX",
    "XLK", "XLY", "XLC", "XLV", "XLU", "XLP",
    "XLE", "XLI", "XLB", "XLRE", "XLF",
    "DXY", "US02Y", "US10Y", "US30Y", "BRN1!", "GOLD", "BTCUSDT",
}
REQUIRED_BREADTH = {"SP500", "NASDAQ"}
CANDIDATES = ["NVDA", "AVGO", "AMD", "MU", "AMAT", "LRCX", "MSFT", "AAPL", "AMZN", "GOOGL", "META"]
FIXED_ANCHOR_IDS = {"DXY", "BRN1!", "GOLD", "BTCUSDT"}
TREASURY_IDS = {"US02Y", "US10Y", "US30Y"}
TREASURY_FIELDS = {
    "US02Y": ("BC_2YEAR", "2-Year"),
    "US10Y": ("BC_10YEAR", "10-Year"),
    "US30Y": ("BC_30YEAR", "30-Year"),
}
TREASURY_XML_URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
    "?data=daily_treasury_yield_curve&field_tdr_date_value_month="
)
MACRO_IDS = FIXED_ANCHOR_IDS | TREASURY_IDS
SESSION_MARKET_IDS = REQUIRED_MARKETS - MACRO_IDS
SESSION_YAHOO_SYMBOLS = {
    "SPX": "^GSPC",
    "IXIC": "^IXIC",
    "DJI": "^DJI",
    "SOX": "^SOX",
    "XLK": "XLK",
    "XLY": "XLY",
    "XLC": "XLC",
    "XLV": "XLV",
    "XLU": "XLU",
    "XLP": "XLP",
    "XLE": "XLE",
    "XLI": "XLI",
    "XLB": "XLB",
    "XLRE": "XLRE",
    "XLF": "XLF",
}
MAX_SESSION_CHANGE_PERCENT = 25.0
YAHOO_ANCHOR_SYMBOLS = {
    "DXY": "DX-Y.NYB",
    "BRN1!": "BZ=F",
    "BTCUSDT": "BTC-USD",
}
YAHOO_GOLD_PROXY_SYMBOL = "GC=F"
EXPECTED_MACRO_SOURCES = {
    "DXY": "Yahoo Finance",
    "US02Y": "U.S. Treasury",
    "US10Y": "U.S. Treasury",
    "US30Y": "U.S. Treasury",
    "BRN1!": "Yahoo Finance",
    "GOLD": "Swissquote",
    "BTCUSDT": "Yahoo Finance",
}
TIMEOUT = 35


class FetchFailure(RuntimeError):
    """Sanitized network failure with enough metadata for sourceAudit."""

    def __init__(
        self,
        *,
        category: str,
        attempts: int,
        exception_type: str,
        http_status: int | None = None,
    ) -> None:
        super().__init__(category)
        self.category = category
        self.attempts = attempts
        self.exception_type = exception_type
        self.http_status = http_status


def classify_fetch_error(exc: Exception) -> tuple[str, int | None]:
    if isinstance(exc, HTTPError):
        return "http", exc.code
    if isinstance(exc, URLError):
        reason = exc.reason
        if isinstance(reason, socket.gaierror):
            return "dns", None
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return "timeout", None
        return "network", None
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout", None
    if isinstance(exc, json.JSONDecodeError):
        return "invalid_json", None
    return "unexpected", None


def safe_error_details(exc: Exception) -> dict:
    """Return non-sensitive diagnostics without URLs or response bodies."""
    if isinstance(exc, FetchFailure):
        details = {
            "category": exc.category,
            "exceptionType": exc.exception_type,
            "attempts": exc.attempts,
            "retries": max(0, exc.attempts - 1),
        }
        if exc.http_status is not None:
            details["httpStatus"] = exc.http_status
        return details
    category, status = classify_fetch_error(exc)
    details = {
        "category": category,
        "exceptionType": type(exc).__name__,
        "attempts": 1,
        "retries": 0,
    }
    if status is not None:
        details["httpStatus"] = status
    return details


def fetch_json(url: str, attempts: int = 3) -> object:
    """Fetch JSON with bounded retries for transient scheduled-run failures."""
    request = Request(url, headers={"User-Agent": "personal-site-market-packet/1.0"})
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with urlopen(request, timeout=TIMEOUT) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            if attempt < attempts:
                time.sleep(attempt * 2)
    assert last_error is not None
    category, http_status = classify_fetch_error(last_error)
    raise FetchFailure(
        category=category,
        attempts=attempts,
        exception_type=type(last_error).__name__,
        http_status=http_status,
    ) from last_error


def load_json(path: Path, default: object) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def rows_from(payload: object, keys: tuple[str, ...]) -> list[dict]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in keys:
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
    return []


def finite_number(value: object) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number not in (float("inf"), float("-inf")) else None


def yahoo_daily_session_pair(payload: object, trading_date: str) -> dict | None:
    """Return the target close and the prior actual trading-day close.

    Yahoo metadata such as chartPreviousClose can refer to an unexpected session
    in multi-day requests. Daily bars are authoritative here: group them by the
    New York market date, select trading_date, then select the latest earlier bar.
    """
    try:
        result = payload["chart"]["result"][0]
        timestamps = result.get("timestamp") or []
        closes = result.get("indicators", {}).get("quote", [{}])[0].get("close") or []
    except (KeyError, IndexError, TypeError):
        return None

    eastern = ZoneInfo("America/New_York")
    by_date: dict[str, dict] = {}
    for raw_time, raw_close in zip(timestamps, closes):
        close = finite_number(raw_close)
        if close is None or not isinstance(raw_time, (int, float)):
            continue
        day = dt.datetime.fromtimestamp(raw_time, tz=dt.timezone.utc).astimezone(eastern).date().isoformat()
        if day > trading_date:
            continue
        by_date[day] = {"date": day, "value": close, "time": int(raw_time * 1000)}

    current = by_date.get(trading_date)
    if current is None:
        # Yahoo occasionally publishes a null latest daily close while its
        # completed regular-session quote is already available. Accept that
        # regularMarketPrice only at the session end or within its five-second
        # closing-auction publication delay, for this target date and only
        # when the target daily bar itself exists. Never use postMarketPrice,
        # pre-close, later after-hours, stale, or metadata previous-close values.
        meta = result.get("meta") or {}
        quote_time = meta.get("regularMarketTime")
        close_time = meta.get("currentTradingPeriod", {}).get("regular", {}).get("end")
        price = finite_number(meta.get("regularMarketPrice"))
        target_bars = [t for t, close in zip(timestamps, closes)
                       if isinstance(t, (int, float)) and close is None
                       and dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).astimezone(eastern).date().isoformat() == trading_date]
        if (target_bars and price is not None and price > 0
                and isinstance(quote_time, (int, float))
                and isinstance(close_time, (int, float)) and 0 <= quote_time - close_time <= 5
                and dt.datetime.fromtimestamp(quote_time, tz=dt.timezone.utc).astimezone(eastern).date().isoformat() == trading_date):
            current = {"date": trading_date, "value": price, "time": int(quote_time * 1000),
                       "valueSource": "completed_regular_session_quote"}
    previous_days = [day for day in sorted(by_date) if day < trading_date]
    if current is None or not previous_days:
        return None
    return {"current": current, "previous": by_date[previous_days[-1]]}


def session_change_issues(row: dict, trading_date: str | None) -> list[str]:
    """Validate a completed U.S. session change and its date provenance."""
    market_id = str(row.get("id") or "unknown")
    values = {
        key: finite_number(row.get(key))
        for key in ("price", "previousClose", "change", "changePercent")
    }
    issues: list[str] = []
    missing = [key for key, value in values.items() if value is None]
    if missing:
        return [f"{market_id}:missing_{','.join(missing)}"]
    price = float(values["price"])
    previous = float(values["previousClose"])
    change = float(values["change"])
    percent = float(values["changePercent"])
    if price <= 0 or previous <= 0:
        issues.append(f"{market_id}:non_positive_close")
        return issues
    expected_change = price - previous
    expected_percent = expected_change / previous * 100
    if abs(change - expected_change) > max(0.02, abs(price) * 1e-9):
        issues.append(f"{market_id}:change_mismatch")
    if abs(percent - expected_percent) > 0.005:
        issues.append(f"{market_id}:percent_mismatch")
    if (change > 0) != (percent > 0) and change != 0 and percent != 0:
        issues.append(f"{market_id}:direction_mismatch")
    if abs(percent) > MAX_SESSION_CHANGE_PERCENT:
        issues.append(f"{market_id}:implausible_percent")
    price_date = row.get("priceDate")
    previous_date = row.get("previousCloseDate")
    if not trading_date or price_date != trading_date:
        issues.append(f"{market_id}:price_date_mismatch")
    if not isinstance(previous_date, str) or not isinstance(price_date, str) or previous_date >= price_date:
        issues.append(f"{market_id}:previous_close_date_invalid")
    return issues


def normalize_session_market(row: dict, trading_date: str, payload: object) -> bool:
    """Replace upstream metadata changes with values derived from daily bars."""
    pair = yahoo_daily_session_pair(payload, trading_date)
    if pair is None:
        return False
    current = pair["current"]
    previous = pair["previous"]
    price = float(current["value"])
    previous_close = float(previous["value"])
    change = price - previous_close
    row.update({
        "price": price,
        "previousClose": previous_close,
        "change": change,
        "changePercent": change / previous_close * 100,
        "updatedAt": current["time"],
        "tradingDate": trading_date,
        "priceDate": current["date"],
        "previousCloseDate": previous["date"],
        "comparisonBasis": "yahoo_daily_history",
        "source": "Yahoo Finance",
        "sourceSymbol": SESSION_YAHOO_SYMBOLS[str(row.get("id"))],
        "status": "ok",
    })
    if current.get("valueSource"):
        row["priceSourceBasis"] = current["valueSource"]
    return True


def normalize_session_markets(rows: list[dict], trading_date: str | None) -> list[str]:
    """Normalize every index and sector against Yahoo daily history."""
    if not trading_date:
        return ["missing_trading_date"]
    by_id = {str(row.get("id")): row for row in rows if row.get("id")}
    errors: list[str] = []
    def fetch_daily(symbol: str) -> object:
        url = (
            "https://query1.finance.yahoo.com/v8/finance/chart/"
            f"{quote(symbol, safe='')}?range=10d&interval=1d&events=div%2Csplits"
        )
        payload = fetch_json(url, attempts=2)
        if yahoo_daily_session_pair(payload, trading_date) is not None:
            return payload
        # A successful cached response can omit the newest daily bar. Retry
        # the same provider with an explicit date window and alternate host.
        target = dt.date.fromisoformat(trading_date)
        start = int(dt.datetime.combine(target - dt.timedelta(days=35), dt.time(), dt.timezone.utc).timestamp())
        end = int(dt.datetime.combine(target + dt.timedelta(days=1), dt.time(), dt.timezone.utc).timestamp())
        for host in ("query2", "query1"):
            fallback = fetch_json(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}"
                f"?period1={start}&period2={end}&interval=1d&events=div%2Csplits", attempts=2)
            if yahoo_daily_session_pair(fallback, trading_date) is not None:
                return fallback
        return payload

    requested = {
        market_id: symbol
        for market_id, symbol in SESSION_YAHOO_SYMBOLS.items()
        if market_id in by_id
    }
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = {
            executor.submit(fetch_daily, symbol): market_id
            for market_id, symbol in requested.items()
        }
        for future in as_completed(futures):
            market_id = futures[future]
            try:
                payload = future.result()
                if not normalize_session_market(by_id[market_id], trading_date, payload):
                    errors.append(f"{market_id}:daily_pair_missing")
            except Exception as exc:
                errors.append(f"{market_id}:{safe_error_details(exc)['category']}")
    return sorted(errors)


def breadth_quality_issues(rows: list[dict]) -> tuple[list[str], list[str]]:
    """Validate IDs, counts and the published advance-percent calculation."""
    by_id = {str(row.get("id")): row for row in rows if row.get("id")}
    missing = sorted(REQUIRED_BREADTH - set(by_id))
    invalid: list[str] = []
    for breadth_id in sorted(REQUIRED_BREADTH & set(by_id)):
        row = by_id[breadth_id]
        advancers = finite_number(row.get("advancers"))
        decliners = finite_number(row.get("decliners"))
        percent = finite_number(row.get("advancePercent"))
        if advancers is None or decliners is None or percent is None or advancers + decliners <= 0:
            invalid.append(f"{breadth_id}:missing_numeric")
            continue
        expected = advancers / (advancers + decliners) * 100
        if abs(expected - percent) > 0.05:
            invalid.append(f"{breadth_id}:percent_mismatch")
        if str(row.get("status") or "").lower() == "unavailable":
            invalid.append(f"{breadth_id}:unavailable")
    return missing, invalid


def same_date_cached_breadth(packet: object, trading_date: str | None) -> list[dict]:
    """Reuse only a fully validated cache for the exact same trading date."""
    if not isinstance(packet, dict) or packet.get("tradingDate") != trading_date:
        return []
    rows = rows_from(packet.get("breadth"), ())
    missing, invalid = breadth_quality_issues(rows)
    return rows if not missing and not invalid else []


def source_metadata(payload: object) -> dict:
    """Preserve upstream revision and observation time for contract auditing."""
    if not isinstance(payload, dict):
        return {}
    return {
        key: payload[key]
        for key in ("sourceRevision", "fetchedAt")
        if payload.get(key) is not None
    }


def market_date(row: dict) -> str | None:
    for key in ("tradingDate", "date", "asOf"):
        value = row.get(key)
        if isinstance(value, str) and len(value) >= 10:
            return value[:10]
    timestamp = row.get("updatedAt") or row.get("time")
    if isinstance(timestamp, (int, float)):
        if timestamp > 10_000_000_000:
            timestamp /= 1000
        return dt.datetime.fromtimestamp(timestamp, tz=dt.timezone.utc).date().isoformat()
    return None


def session_market_date_issues(
    rows: list[dict], trading_date: str | None
) -> list[str]:
    """Require every index/sector observation to belong to one close session."""
    by_id = {str(row.get("id")): row for row in rows if row.get("id")}
    issues: list[str] = []
    for market_id in sorted(SESSION_MARKET_IDS):
        row = by_id.get(market_id)
        if not row:
            continue
        observed = market_date(row)
        if not trading_date or observed != trading_date:
            issues.append(f"{market_id}:{observed or 'missing_date'}")
            continue
        if (
            finite_number(row.get("price")) is None
            or finite_number(row.get("changePercent")) is None
            or str(row.get("status") or "ok").casefold() == "unavailable"
        ):
            issues.append(f"{market_id}:invalid_values")
    return issues


def is_yahoo_gold_proxy(asset: dict) -> bool:
    """Accept GC=F only when it is explicitly identified as a futures proxy."""
    return (
        asset.get("id") == "GOLD"
        and _same_provider(asset.get("source"), "Yahoo Finance")
        and asset.get("sourceSymbol") == YAHOO_GOLD_PROXY_SYMBOL
        and asset.get("instrumentType") == "futures_proxy"
        and asset.get("proxyFor") == "XAU/USD"
    )


def macro_provider_issues(assets: list[dict]) -> list[str]:
    by_id = {str(asset.get("id")): asset for asset in assets}
    issues: list[str] = []
    for asset_id, expected in EXPECTED_MACRO_SOURCES.items():
        asset = by_id.get(asset_id, {})
        if asset_id == "GOLD" and is_yahoo_gold_proxy(asset):
            continue
        actual = asset.get("source")
        if not _same_provider(actual, expected):
            issues.append(f"{asset_id}:{actual or 'missing'}")
    return sorted(issues)


def compact_market(row: dict, trading_date: str | None = None) -> dict:
    keys = (
        "id", "name", "price", "previousClose", "change", "changePercent",
        "currency", "updatedAt", "source", "sourceSymbol", "instrumentType",
        "proxyFor", "status", "seriesStatus", "priceDate", "previousCloseDate",
        "comparisonBasis", "priceSourceBasis",
    )
    item = {key: row.get(key) for key in keys if key in row}
    observed_date = market_date(row)
    if observed_date:
        item["observedDate"] = observed_date
    if row.get("id") in SESSION_MARKET_IDS and trading_date:
        item["tradingDate"] = trading_date
        item["valueRole"] = "completed_us_session"
    elif row.get("id") in MACRO_IDS:
        item["valueRole"] = "latest_quote"
    if row.get("id") == "GOLD":
        if is_yahoo_gold_proxy(item):
            item["instrumentId"] = "GC_FUTURES"
        elif _same_provider(item.get("source"), "Swissquote"):
            item["instrumentId"] = "XAUUSD_SPOT"
            item.setdefault("instrumentType", "spot")
    return item


def treasury_market_holiday(day: str | None) -> bool:
    """Bond-only federal holidays on which U.S. equities can still trade."""
    if not day:
        return False
    value = dt.date.fromisoformat(day)
    return ((value.month == 10 and value.weekday() == 0 and 8 <= value.day <= 14)
            or (value.month == 11 and value.day == 11 and value.weekday() < 5))


def treasury_observation_date(trading_date: str) -> str:
    value = dt.date.fromisoformat(trading_date)
    if treasury_market_holiday(trading_date):
        value -= dt.timedelta(days=1)
        while value.weekday() >= 5 or treasury_market_holiday(value.isoformat()):
            value -= dt.timedelta(days=1)
    return value.isoformat()


def parse_treasury_curve(raw: bytes) -> dict[str, dict[str, float]]:
    """Parse official Treasury observations without substituting missing dates."""
    observations = {}
    for element in ET.fromstring(raw).iter():
        if element.tag.rsplit("}", 1)[-1] != "properties":
            continue
        fields = {child.tag.rsplit("}", 1)[-1]: child.text for child in element}
        raw_date = fields.get("NEW_DATE")
        if not raw_date:
            continue
        try:
            day = dt.date.fromisoformat(raw_date[:10]).isoformat()
        except ValueError:
            continue
        for asset_id, (field, _) in TREASURY_FIELDS.items():
            try:
                value = finite_number(float(fields.get(field) or "nan"))
            except (TypeError, ValueError):
                continue
            if value is not None:
                observations.setdefault(day, {})[asset_id] = value
    return observations


def fetch_treasury_month(month: str) -> dict[str, dict[str, float]]:
    request = Request(TREASURY_XML_URL + month, headers={"User-Agent": "personal-site-market-packet/1.0"})
    with urlopen(request, timeout=TIMEOUT) as response:
        return parse_treasury_curve(response.read())


def recover_treasury_markets(markets: list[dict], trading_date: str | None) -> dict:
    """Repair only absent/invalid Treasury rows directly from the official curve."""
    audit = {"status": "not_needed", "provider": "U.S. Treasury", "urls": [], "recovered": []}
    if not trading_date:
        return audit
    existing = [macro_asset(row, trading_date) for row in markets if row.get("id") in TREASURY_IDS]
    needed = set(treasury_comparison_issues(existing, trading_date))
    needed.update(row["id"] for row in existing if not _same_provider(row.get("source"), "U.S. Treasury"))
    if not needed:
        return audit
    target = treasury_observation_date(trading_date)
    day = dt.date.fromisoformat(target)
    month = day.strftime("%Y%m")
    previous_month = (day.replace(day=1) - dt.timedelta(days=1)).strftime("%Y%m")
    observations: dict[str, dict[str, float]] = {}
    errors = {}
    for candidate_month in (month, previous_month):
        audit["urls"].append(TREASURY_XML_URL + candidate_month)
        try:
            for date, values in fetch_treasury_month(candidate_month).items():
                observations.setdefault(date, {}).update(values)
        except Exception as exc:
            errors[candidate_month] = safe_error_details(exc)
        if all(asset_id in observations.get(target, {}) and any(
                date < target and asset_id in values for date, values in observations.items()
                ) for asset_id in needed):
            break
    for asset_id in sorted(needed):
        earlier = sorted(date for date, values in observations.items() if date < target and asset_id in values)
        if not earlier or asset_id not in observations.get(target, {}):
            continue
        previous = earlier[-1]
        field, tenor = TREASURY_FIELDS[asset_id]
        points = [
            {"time": int(dt.datetime.combine(dt.date.fromisoformat(date), dt.time(15, 30),
                       tzinfo=ZoneInfo("America/New_York")).timestamp() * 1000),
             "value": observations[date][asset_id]}
            for date in (previous, target)
        ]
        old, new = (point["value"] for point in points)
        row = {"id": asset_id, "name": f"U.S. Treasury {tenor} Par Yield",
               "price": new, "previousClose": old, "change": new - old,
               "changePercent": (new - old) / old * 100 if old else None,
               "currency": "%", "updatedAt": points[-1]["time"], "source": "U.S. Treasury",
               "sourceSymbol": field, "status": "ok", "seriesStatus": "complete", "points": points}
        markets[:] = [item for item in markets if item.get("id") != asset_id] + [row]
        audit["recovered"].append(asset_id)
    audit["status"] = "ok" if set(audit["recovered"]) == needed else "partial" if audit["recovered"] else "unavailable"
    audit["errors"] = errors
    audit["observationDate"] = target
    return audit


def macro_asset(row: dict, trading_date: str | None) -> dict:
    item = compact_market(row)
    points = row.get("points") if isinstance(row.get("points"), list) else []
    valid = [
        point for point in points
        if isinstance(point, dict)
        and isinstance(point.get("time"), (int, float))
        and isinstance(point.get("value"), (int, float))
    ]
    valid.sort(key=lambda point: point["time"])
    if row.get("id") in TREASURY_IDS:
        # The official curve may be unchanged on consecutive days. Group by
        # data date, not by value, or a flat close incorrectly erases "previous".
        by_date: dict[str, dict] = {}
        for point in valid:
            day = market_date({"updatedAt": point["time"]})
            if not day or (trading_date and day > trading_date):
                continue
            old = by_date.get(day)
            if old is None or point["time"] > old["time"]:
                by_date[day] = {
                    "date": day,
                    "time": point["time"],
                    "value": point["value"],
                }
        days = sorted(by_date)
        observation_date = treasury_observation_date(trading_date) if trading_date else None
        current = by_date.get(observation_date) if observation_date else None
        previous_days = [day for day in days if not observation_date or day < observation_date]
        previous = by_date[previous_days[-1]] if previous_days else None
        item["comparison"] = {
            "kind": "official_daily",
            "previous": previous,
            "current": current,
        }
        if treasury_market_holiday(trading_date):
            item["comparison"].update({"marketClosed": True, "targetSession": trading_date,
                                      "observationDate": observation_date,
                                      "datePolicy": "latest_official_before_bond_holiday"})
        return item

    by_date: dict[str, dict] = {}
    eastern = ZoneInfo("America/New_York")
    for point in valid:
        timestamp = point["time"] / 1000 if point["time"] > 10_000_000_000 else point["time"]
        moment = dt.datetime.fromtimestamp(timestamp, tz=dt.timezone.utc).astimezone(eastern)
        minutes = moment.hour * 60 + moment.minute
        age = 16 * 60 - minutes
        if 0 <= age <= 60:
            key = moment.date().isoformat()
            existing = by_date.get(key)
            if not existing or point["time"] > existing["observedAt"]:
                by_date[key] = {"value": point["value"], "observedAt": point["time"], "minutesBeforeClose": age}
    anchors = sorted(by_date.items())
    if trading_date:
        anchors = [entry for entry in anchors if entry[0] <= trading_date]
    item["comparison"] = {
        "kind": "16:00_ET",
        "previous": {"date": anchors[-2][0], **anchors[-2][1]} if len(anchors) >= 2 else None,
        "current": {"date": anchors[-1][0], **anchors[-1][1]} if anchors else None,
    }
    return item


def yahoo_intraday_comparison(payload: object, trading_date: str) -> dict:
    """Extract exact same-provider anchors from Yahoo intraday chart data."""
    try:
        result = payload["chart"]["result"][0]
        timestamps = result.get("timestamp") or []
        closes = result.get("indicators", {}).get("quote", [{}])[0].get("close") or []
    except (KeyError, IndexError, TypeError):
        return {"kind": "16:00_ET", "previous": None, "current": None}

    eastern = ZoneInfo("America/New_York")
    by_date: dict[str, dict] = {}
    for raw_time, raw_value in zip(timestamps, closes):
        value = finite_number(raw_value)
        if value is None or not isinstance(raw_time, (int, float)):
            continue
        moment = dt.datetime.fromtimestamp(raw_time, tz=dt.timezone.utc).astimezone(eastern)
        minutes_before_close = 16 * 60 - (moment.hour * 60 + moment.minute)
        if not 0 <= minutes_before_close <= 60:
            continue
        day = moment.date().isoformat()
        if day > trading_date:
            continue
        observed_at = int(raw_time * 1000)
        old = by_date.get(day)
        if old is None or observed_at > old["observedAt"]:
            by_date[day] = {
                "date": day,
                "value": value,
                "observedAt": observed_at,
                "minutesBeforeClose": minutes_before_close,
            }

    days = sorted(by_date)
    current = by_date.get(trading_date)
    previous_days = [day for day in days if day < trading_date]
    previous = by_date[previous_days[-1]] if previous_days else None
    return {"kind": "16:00_ET", "previous": previous, "current": current}


def yahoo_gold_futures_proxy(trading_date: str) -> dict | None:
    """Build a complete, clearly labelled GC=F fallback from historical bars."""
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{YAHOO_GOLD_PROXY_SYMBOL}?range=5d&interval=5m&"
        "includePrePost=true&events=div%2Csplits"
    )
    comparison = yahoo_intraday_comparison(fetch_json(url), trading_date)
    previous = comparison.get("previous")
    current = comparison.get("current")
    if (
        not isinstance(previous, dict)
        or not isinstance(current, dict)
        or finite_number(previous.get("value")) is None
        or finite_number(current.get("value")) is None
        or current.get("date") != trading_date
    ):
        return None
    previous_value = float(previous["value"])
    current_value = float(current["value"])
    change = current_value - previous_value
    return {
        "id": "GOLD",
        "name": "COMEX Gold Futures (XAU/USD proxy)",
        "price": current_value,
        "previousClose": previous_value,
        "change": change,
        "changePercent": change / previous_value * 100 if previous_value else None,
        "currency": "USD",
        "updatedAt": current["observedAt"],
        "source": "Yahoo Finance",
        "sourceSymbol": YAHOO_GOLD_PROXY_SYMBOL,
        "instrumentId": "GC_FUTURES",
        "instrumentType": "futures_proxy",
        "proxyFor": "XAU/USD",
        "valueRole": "fixed_close_comparison",
        "status": "ok",
        "seriesStatus": "complete",
        "observedDate": trading_date,
        "tradingDate": trading_date,
        "comparison": comparison,
    }


def replace_missing_gold_anchor_with_yahoo_proxy(
    assets: list[dict], trading_date: str | None
) -> bool:
    """Replace an unusable spot comparison with a same-series futures proxy."""
    if not trading_date:
        return False
    for index, asset in enumerate(assets):
        if asset.get("id") != "GOLD":
            continue
        comparison = asset.get("comparison")
        if (
            isinstance(comparison, dict)
            and comparison.get("previous") is not None
            and comparison.get("current") is not None
        ):
            return False
        proxy = yahoo_gold_futures_proxy(trading_date)
        if proxy is None:
            return False
        assets[index] = proxy
        return True
    return False


def recover_yahoo_anchor(asset: dict, trading_date: str | None) -> bool:
    """Recover a missing fixed anchor without changing the provider contract."""
    asset_id = str(asset.get("id"))
    symbol = YAHOO_ANCHOR_SYMBOLS.get(asset_id)
    if not symbol or not trading_date or not _same_provider(asset.get("source"), "Yahoo Finance"):
        return False
    comparison = asset.get("comparison") if isinstance(asset.get("comparison"), dict) else {}
    def valid_anchor(anchor: object, key: str) -> bool:
        if not isinstance(anchor, dict) or finite_number(anchor.get("value")) is None:
            return False
        date = anchor.get("date")
        return isinstance(date, str) and (date == trading_date if key == "current" else date < trading_date)

    current_valid = valid_anchor(comparison.get("current"), "current")
    previous_valid = valid_anchor(comparison.get("previous"), "previous")
    if current_valid and previous_valid:
        return False
    base = "https://query1.finance.yahoo.com/v8/finance/chart/" + quote(symbol, safe="")
    day = dt.date.fromisoformat(trading_date)
    start = int(dt.datetime.combine(day - dt.timedelta(days=5), dt.time(), tzinfo=dt.timezone.utc).timestamp())
    end = int(dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), tzinfo=dt.timezone.utc).timestamp())
    urls = [
        base + "?range=5d&interval=5m&includePrePost=true&events=div%2Csplits",
        base + f"?period1={start}&period2={end}&interval=1m&includePrePost=true",
    ]
    recovered = {}
    last_error = None
    for url in urls:
        try:
            candidate = yahoo_intraday_comparison(fetch_json(url), trading_date)
        except Exception as exc:
            last_error = exc
            continue
        for key in ("previous", "current"):
            if valid_anchor(candidate.get(key), key):
                recovered[key] = candidate[key]
        if (current_valid or "current" in recovered) and (previous_valid or "previous" in recovered):
            break
    if not recovered and last_error is not None:
        raise last_error
    changed = False
    for key in ("previous", "current"):
        # A stale current may be yesterday's anchor; use its recovered pair
        # rather than retaining a previous anchor from two sessions ago.
        if key in recovered and (not valid_anchor(comparison.get(key), key) or not current_valid):
            comparison[key] = {**recovered[key], "inheritedFrom": "yahoo_intraday_recovery"}
            changed = True
    if changed:
        comparison["kind"] = "16:00_ET"
        asset["comparison"] = comparison
    return changed


def inherit_same_date_gold_latest(
    assets: list[dict], trading_date: str | None, previous_packet: object
) -> bool:
    """Keep a validated same-session Swissquote quote during delayed rebuilds."""
    if (
        not trading_date
        or not isinstance(previous_packet, dict)
        or previous_packet.get("tradingDate") != trading_date
    ):
        return False
    by_id = {str(asset.get("id")): asset for asset in assets}
    gold = by_id.get("GOLD")
    if not isinstance(gold, dict) or market_date(gold) == trading_date:
        return False
    previous_gold = next(
        (
            row for row in previous_packet.get("macroAssets", [])
            if isinstance(row, dict) and row.get("id") == "GOLD"
        ),
        None,
    )
    if (
        not isinstance(previous_gold, dict)
        or not _same_provider(previous_gold.get("source"), "Swissquote")
        or not _same_provider(gold.get("source"), previous_gold.get("source"))
        or finite_number(previous_gold.get("price")) is None
        or market_date(previous_gold) != trading_date
    ):
        return False
    for key in ("price", "updatedAt", "status", "seriesStatus", "observedDate"):
        if key in previous_gold:
            gold[key] = previous_gold[key]
    gold["latestInheritedFrom"] = "same_date_previous_packet"
    return True


def fetch_candidate(symbol: str, trading_date: str | None = None) -> dict:
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{symbol}?range=5d&interval=1d&events=div%2Csplits"
    )
    payload = fetch_json(url, attempts=2)
    result = payload["chart"]["result"][0]
    meta = result.get("meta", {})
    timestamps = result.get("timestamp") or []
    if trading_date is None and timestamps:
        trading_date = dt.datetime.fromtimestamp(timestamps[-1], tz=dt.timezone.utc).astimezone(ZoneInfo("America/New_York")).date().isoformat()
    pair = yahoo_daily_session_pair(payload, trading_date) if trading_date else None
    if pair is None and trading_date:
        # A cached range response can contain a null latest bar or omit the
        # target session. Retry the same provider with an explicit date window,
        # retaining the strict daily-bar/completed-close provenance checks.
        target = dt.date.fromisoformat(trading_date)
        start = int(dt.datetime.combine(target - dt.timedelta(days=35), dt.time(), dt.timezone.utc).timestamp())
        end = int(dt.datetime.combine(target + dt.timedelta(days=1), dt.time(), dt.timezone.utc).timestamp())
        for host in ("query2", "query1"):
            fallback = fetch_json(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}"
                f"?period1={start}&period2={end}&interval=1d&events=div%2Csplits",
                attempts=2,
            )
            pair = yahoo_daily_session_pair(fallback, trading_date)
            if pair is not None:
                break
    if pair is None:
        latest_result = (fallback if trading_date else payload).get("chart", {}).get("result") or [{}]
        latest_result = latest_result[0] or {}
        latest_meta = latest_result.get("meta") or {}
        print("Candidate close diagnostics:", json.dumps({
            "ticker": symbol, "target": trading_date,
            "originalQuoteTime": meta.get("regularMarketTime"),
            "originalSessionEnd": meta.get("currentTradingPeriod", {}).get("regular", {}).get("end"),
            "latestQuoteTime": latest_meta.get("regularMarketTime"),
            "latestSessionEnd": latest_meta.get("currentTradingPeriod", {}).get("regular", {}).get("end"),
            "latestBarTimes": (latest_result.get("timestamp") or [])[-2:],
            "latestCloseMissing": ((latest_result.get("indicators", {}).get("quote") or [{}])[0].get("close") or [None])[-1] is None,
        }), flush=True)
    current = pair["current"]["value"] if pair else None
    previous = pair["previous"]["value"] if pair else None
    change = (current - previous) / previous * 100 if pair and previous else None
    return {
        "ticker": symbol,
        "tradingDate": trading_date,
        "close": current,
        "previousClose": previous,
        "changePercent": change,
        "provider": "Yahoo Finance",
        "providerSymbol": symbol,
        "status": "ok" if change is not None else "incomplete",
        "priceDate": pair["current"]["date"] if pair else None,
        "previousCloseDate": pair["previous"]["date"] if pair else None,
        "comparisonBasis": "yahoo_daily_history" if pair else None,
        "priceSourceBasis": pair["current"].get("valueSource", "daily_bar_close") if pair else None,
    }


def candidate_validation_issues(candidate: object, trading_date: str | None) -> list[str]:
    if not isinstance(candidate, dict):
        return ["missing"]
    issues: list[str] = []
    if not trading_date or candidate.get("tradingDate") != trading_date:
        issues.append(f"wrong_date:{candidate.get('tradingDate') or 'missing'}")
    for key in ("close", "previousClose", "changePercent"):
        if finite_number(candidate.get(key)) is None:
            issues.append(f"missing_{key}")
    if str(candidate.get("status") or "").casefold() != "ok":
        issues.append("status_not_ok")
    if candidate.get("priceDate") != trading_date:
        issues.append("price_date_mismatch")
    previous_date = candidate.get("previousCloseDate")
    if not isinstance(previous_date, str) or not trading_date or previous_date >= trading_date:
        issues.append("previous_close_date_invalid")
    if candidate.get("comparisonBasis") != "yahoo_daily_history":
        issues.append("comparison_basis_unverified")
    price, previous, percent = (finite_number(candidate.get(k)) for k in ("close", "previousClose", "changePercent"))
    if price is not None and previous is not None and percent is not None:
        if price <= 0 or previous <= 0 or abs((price - previous) / previous * 100 - percent) > 0.005:
            issues.append("change_percent_mismatch")
    return issues


def valid_candidate(candidate: object, trading_date: str | None) -> bool:
    return not candidate_validation_issues(candidate, trading_date)


def same_date_cached_candidates(
    packet: object, trading_date: str | None
) -> dict[str, dict]:
    """Reuse only individually valid rows from a complete same-date packet."""
    if (
        not isinstance(packet, dict)
        or packet.get("tradingDate") != trading_date
        or not isinstance(packet.get("validation"), dict)
        or packet["validation"].get("complete") is not True
    ):
        return {}
    return {
        str(row.get("ticker")): row
        for row in rows_from(packet.get("candidateStocks"), ())
        if row.get("ticker") in CANDIDATES and valid_candidate(row, trading_date)
    }


def candidate_quote_issues(
    candidates: list[dict], trading_date: str | None
) -> list[str]:
    valid_count = sum(valid_candidate(row, trading_date) for row in candidates)
    return (
        []
        if valid_count >= 5
        else [f"insufficient_valid_candidate_quotes:{valid_count}"]
    )


def _event_rows(payload: object) -> list[dict]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("events"), list):
        return [row for row in payload["events"] if isinstance(row, dict)]
    return []


def local_calendar_date(moment: dt.datetime) -> dt.date:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt.timezone.utc)
    return moment.astimezone(ZoneInfo("Asia/Shanghai")).date()


def future_events(today: dt.date, root: Path = ROOT) -> list[dict]:
    output: list[dict] = []
    macro = load_json(root / "data" / "us-macro-calendar.json", [])
    tech = load_json(root / "data" / "tech-company-events-curated.json", [])
    cutoff = today + dt.timedelta(days=14)
    seen: set[tuple[str, str]] = set()
    for row in _event_rows(macro) + _event_rows(tech):
        value = row.get("date") or row.get("date_bjt") or row.get("window_start")
        try:
            day = dt.date.fromisoformat(str(value)[:10])
        except (TypeError, ValueError):
            continue
        if today <= day <= cutoff:
            identity = str(row.get("event_id") or row.get("id") or row.get("url") or row.get("title") or "")
            key = (identity, day.isoformat())
            if key not in seen:
                seen.add(key)
                output.append(row)
    return sorted(output, key=lambda row: str(row.get("date") or row.get("date_bjt") or row.get("window_start") or ""))


def _same_provider(left: object, right: object) -> bool:
    return bool(left and right) and str(left).strip().casefold() == str(right).strip().casefold()


def inherit_macro_comparisons(
    assets: list[dict],
    trading_date: str | None,
    previous_packet: object,
) -> tuple[list[str], list[str]]:
    """Fill fixed 16:00 ET anchors from the previous packet only."""
    inherited: list[str] = []
    previous_assets: dict[str, dict] = {}
    previous_date = None
    if isinstance(previous_packet, dict):
        previous_date = previous_packet.get("tradingDate")
        previous_assets = {
            str(row.get("id")): row
            for row in previous_packet.get("macroAssets", [])
            if isinstance(row, dict) and row.get("id")
        }

    for asset in assets:
        asset_id = str(asset.get("id"))
        if asset_id not in FIXED_ANCHOR_IDS:
            continue
        comparison = asset.get("comparison") if isinstance(asset.get("comparison"), dict) else {}

        old_asset = previous_assets.get(asset_id)
        old_current = None
        if isinstance(old_asset, dict):
            old_comparison = old_asset.get("comparison")
            if isinstance(old_comparison, dict):
                old_current = old_comparison.get("current")
        if (
            comparison.get("previous") is None
            and isinstance(old_current, dict)
            and trading_date
            and isinstance(previous_date, str)
            and previous_date < trading_date
            and old_current.get("date") == previous_date
            and isinstance(old_current.get("value"), (int, float))
            and _same_provider(asset.get("source"), old_asset.get("source"))
        ):
            comparison["previous"] = {**old_current, "inheritedFrom": "previous_packet"}
            asset["comparison"] = comparison
            inherited.append(f"{asset_id}:previous_packet")

    gaps = []
    by_id = {str(asset.get("id")): asset for asset in assets}
    for asset_id in sorted(FIXED_ANCHOR_IDS):
        comparison = by_id.get(asset_id, {}).get("comparison")
        if not isinstance(comparison, dict) or comparison.get("previous") is None or comparison.get("current") is None:
            gaps.append(asset_id)
    return inherited, gaps


def treasury_comparison_issues(
    assets: list[dict], trading_date: str | None
) -> list[str]:
    """Require the target official date, accounting for bond-only holidays."""
    by_id = {str(asset.get("id")): asset for asset in assets}
    issues: list[str] = []
    for asset_id in sorted(TREASURY_IDS):
        comparison = by_id.get(asset_id, {}).get("comparison")
        if not isinstance(comparison, dict):
            issues.append(asset_id)
            continue
        previous = comparison.get("previous")
        current = comparison.get("current")
        if (
            not isinstance(previous, dict)
            or not isinstance(current, dict)
            or finite_number(previous.get("value")) is None
            or finite_number(current.get("value")) is None
            or not trading_date
            or current.get("date") != treasury_observation_date(trading_date)
            or not isinstance(previous.get("date"), str)
            or previous["date"] >= current.get("date", "")
        ):
            issues.append(asset_id)
    return issues


def fixed_comparison_issues(
    assets: list[dict], trading_date: str | None
) -> list[str]:
    """Reject stale or malformed fixed-close comparisons, even when non-null."""
    by_id = {str(asset.get("id")): asset for asset in assets}
    issues: list[str] = []
    for asset_id in sorted(FIXED_ANCHOR_IDS - {"GOLD"}):
        comparison = by_id.get(asset_id, {}).get("comparison")
        previous = comparison.get("previous") if isinstance(comparison, dict) else None
        current = comparison.get("current") if isinstance(comparison, dict) else None
        if (
            not isinstance(previous, dict)
            or not isinstance(current, dict)
            or finite_number(previous.get("value")) is None
            or finite_number(current.get("value")) is None
            or not trading_date
            or current.get("date") != trading_date
            or not isinstance(previous.get("date"), str)
            or previous["date"] >= trading_date
        ):
            issues.append(asset_id)

    gold = by_id.get("GOLD", {})
    comparison = gold.get("comparison")
    if isinstance(comparison, dict) and comparison.get("current") is not None:
        previous = comparison.get("previous")
        current = comparison.get("current")
        if (
            not isinstance(previous, dict)
            or not isinstance(current, dict)
            or finite_number(previous.get("value")) is None
            or finite_number(current.get("value")) is None
            or not trading_date
            or current.get("date") != trading_date
            or not isinstance(previous.get("date"), str)
            or previous["date"] >= trading_date
        ):
            issues.append("GOLD")
    return issues


def classify_comparison_gaps(
    assets: list[dict], trading_date: str | None, gaps: list[str]
) -> tuple[list[str], list[str]]:
    """Keep a fresh Swissquote gold quote usable without inventing a 16:00 ET anchor."""
    by_id = {str(asset.get("id")): asset for asset in assets}
    critical: list[str] = []
    warnings: list[str] = []
    for asset_id in gaps:
        asset = by_id.get(asset_id, {})
        if (
            asset_id == "GOLD"
            and str(asset.get("source") or "").casefold() == "swissquote"
            and finite_number(asset.get("price")) is not None
            and market_date(asset) == trading_date
        ):
            warnings.append("GOLD:latest_only_no_16:00_ET_anchor")
        else:
            critical.append(asset_id)
    return critical, warnings


def generated_after_close(generated: dt.datetime, trading_date: str | None) -> bool:
    if not trading_date:
        return False
    day = dt.date.fromisoformat(trading_date)
    close = dt.datetime.combine(day, dt.time(16, 0), tzinfo=ZoneInfo("America/New_York"))
    return generated.astimezone(dt.timezone.utc) >= close.astimezone(dt.timezone.utc)



SPY_HOLDINGS_URL = "https://www.ssga.com/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx"
TV_SCAN_URL = "https://scanner.tradingview.com/america/scan"


def parse_spy_holdings(raw: bytes, trading_date: str) -> tuple[list[str], str]:
    """Read official holdings without an XLSX dependency; exclude cash/rights."""
    import io
    import re
    import zipfile
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        strings = [
            "".join(node.itertext())
            for node in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("m:si", ns)
        ]
        root = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    rows = []
    for row in root.findall(".//m:row", ns):
        cells = {}
        for cell in row:
            value = cell.findtext("m:v", "", ns)
            if cell.get("t") == "s" and value:
                value = strings[int(value)]
            cells[re.sub(r"\d", "", cell.get("r", ""))] = value
        rows.append(cells)
    as_of_text = next((r.get("B", "") for r in rows if r.get("A") == "Holdings:"), "")
    holdings_date = dt.datetime.strptime(as_of_text.removeprefix("As of "), "%d-%b-%Y").date()
    target = dt.date.fromisoformat(trading_date)
    if not 0 <= (target - holdings_date).days <= 3:
        raise ValueError("SPY holdings date is stale or later than the target session")
    tickers = sorted({
        r["B"] for r in rows
        if r.get("C") and re.fullmatch(r"[A-Z][A-Z0-9.]{0,9}", r.get("B", ""))
        and r.get("B") != "Ticker"
    })
    if not 480 <= len(tickers) <= 520:
        raise ValueError("SPY holdings universe is incomplete")
    return tickers, holdings_date.isoformat()


def scan_spy_breadth(payload: dict, tickers: list[str], trading_date: str,
                    holdings_date: str, now: dt.datetime) -> dict:
    """Require exactly one valid quote for every holding; never shrink the denominator."""
    by_ticker = {}
    for row in payload.get("data", []):
        symbol = str(row.get("s", "")).partition(":")[2]
        if symbol not in tickers:
            continue
        values = row.get("d", [])
        change = finite_number(values[0]) if values else None
        if change is None or symbol in by_ticker:
            raise ValueError("Missing or ambiguous SPY holding quote: " + symbol)
        by_ticker[symbol] = change
    missing = sorted(set(tickers) - set(by_ticker))
    if missing:
        raise ValueError("Missing SPY holding quotes: " + ",".join(missing))
    changes = list(by_ticker.values())
    advancers = sum(v > 0 for v in changes)
    decliners = sum(v < 0 for v in changes)
    if not advancers + decliners:
        raise ValueError("SPY holdings have no directional breadth")
    return {
        "id": "SP500", "label": "标普 500（SPY持仓代理）",
        "advancers": advancers, "decliners": decliners,
        "unchanged": sum(v == 0 for v in changes),
        "advancePercent": advancers / (advancers + decliners) * 100,
        "observed": len(changes), "updatedAt": int(now.timestamp() * 1000),
        "source": "TradingView Stock Screener; State Street SPY holdings proxy",
        "status": "ok", "tradingDate": trading_date,
        "universeBasis": "SPY_holdings_proxy", "holdingsDate": holdings_date,
        "holdingsSourceUrl": SPY_HOLDINGS_URL,
        "expectedCount": len(tickers), "missingCount": 0,
    }


def recover_sp500_breadth(trading_date: str, now: dt.datetime) -> dict:
    """Scanner changes are usable only after target close and before next US open."""
    eastern = now.astimezone(ZoneInfo("America/New_York"))
    target = dt.date.fromisoformat(trading_date)
    if (eastern.date() < target
        or (eastern.date() == target and eastern.time() < dt.time(16))
        or (eastern.date() > target and (
            eastern.date() > target + dt.timedelta(days=1)
            or eastern.time() >= dt.time(9, 30)))):
        raise ValueError("Live breadth is outside the target-session recovery window")
    request = Request(SPY_HOLDINGS_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=TIMEOUT) as response:
        tickers, holdings_date = parse_spy_holdings(response.read(), trading_date)
    request = Request(
        TV_SCAN_URL,
        data=json.dumps({
            "symbols": {"tickers": [
                exchange + ":" + ticker
                for ticker in tickers for exchange in ("NYSE", "NASDAQ", "AMEX", "BATS", "CBOE")
            ]},
            "columns": ["change"], "range": [0, 3000],
        }).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urlopen(request, timeout=TIMEOUT) as response:
        payload = json.load(response)
    return scan_spy_breadth(payload, tickers, trading_date, holdings_date, now)


def closed_snapshot_target(payload: object, now: dt.datetime) -> str | None:
    """Select a session only from three independently dated completed ETFs."""
    rows = payload.get("symbols", []) if isinstance(payload, dict) else []
    by_symbol = {r.get("symbol"): r for r in rows if isinstance(r, dict)}
    days = set()
    eastern = ZoneInfo("America/New_York")
    for symbol in ("SPY.US", "QQQ.US", "DIA.US"):
        times = [p.get("timestamp") for p in by_symbol.get(symbol, {}).get("points", [])
                 if isinstance(p, dict) and isinstance(p.get("timestamp"), (int, float))]
        if not times:
            return None
        moment = dt.datetime.fromtimestamp(max(times), tz=dt.timezone.utc).astimezone(eastern)
        if moment.time() < dt.time(16) or moment > now.astimezone(eastern):
            return None
        days.add(moment.date().isoformat())
    return next(iter(days)) if len(days) == 1 else None


def build_packet(
    now: dt.datetime | None = None,
    market_prices: object | None = None,
    previous_packet: object | None = None,
) -> dict:
    generated = now or dt.datetime.now(dt.timezone.utc)
    if generated.tzinfo is None:
        generated = generated.replace(tzinfo=dt.timezone.utc)
    source_audit: dict[str, dict] = {}
    critical_errors: list[str] = []
    if previous_packet is None:
        previous_packet_path = Path(os.getenv("PREVIOUS_PACKET_PATH", str(OUTPUT)))
        previous_packet = load_json(previous_packet_path, {})
    if not isinstance(market_prices, dict):
        market_prices = {}

    raw_markets: object = {}
    try:
        raw_markets = fetch_json(MARKETS_URL)
        markets = rows_from(raw_markets, ("markets", "data", "items"))
        source_audit["marketsApi"] = {
            "status": "ok", "url": MARKETS_URL, "count": len(markets),
            **source_metadata(raw_markets),
        }
    except Exception as exc:  # Actions must emit a diagnostic packet before failing validation.
        markets = []
        source_audit["marketsApi"] = {
            "status": "error",
            "url": MARKETS_URL,
            "error": safe_error_details(exc),
        }
        critical_errors.append("markets_api_unavailable")

    raw_breadth: object = {}
    try:
        raw_breadth = fetch_json(BREADTH_URL)
        breadth = rows_from(raw_breadth, ("breadth", "data", "items"))
        source_audit["breadthApi"] = {
            "status": "ok", "url": BREADTH_URL, "count": len(breadth),
            **source_metadata(raw_breadth),
        }
    except Exception as exc:
        breadth = []
        source_audit["breadthApi"] = {
            "status": "error",
            "url": BREADTH_URL,
            "error": safe_error_details(exc),
        }
        critical_errors.append("breadth_api_unavailable")

    index_dates = {
        value for value in (
            market_date(row)
            for row in markets
            if row.get("id") in {"SPX", "IXIC", "DJI"}
        ) if value
    }
    trading_date = next(iter(index_dates)) if len(index_dates) == 1 else None
    snapshot_date = closed_snapshot_target(market_prices, generated)
    source_audit["closeSnapshot"] = {
        "provider": "Yahoo Finance",
        "symbols": ["SPY.US", "QQQ.US", "DIA.US"],
        "date": snapshot_date,
        "status": "ok" if snapshot_date else "partial" if market_prices.get("symbols") else "unavailable",
        "errors": market_prices.get("errors", {}),
        "checkedAt": generated.isoformat(timespec="seconds"),
    }
    if snapshot_date and (not index_dates or snapshot_date >= max(index_dates)):
        trading_date = snapshot_date
    source_audit["targetSession"] = {"date": trading_date, "closeSnapshotDate": snapshot_date,
                                   "upstreamIndexDates": sorted(index_dates),
                                   "basis": "completed_etf_close_snapshot" if trading_date == snapshot_date else "upstream_index_dates"}
    source_audit["treasuryRecovery"] = recover_treasury_markets(markets, trading_date)
    market_ids = {str(row.get("id")) for row in markets}
    missing_markets = sorted(REQUIRED_MARKETS - market_ids)
    session_normalization_errors = normalize_session_markets(markets, trading_date)
    session_date_issues = session_market_date_issues(markets, trading_date)
    session_change_validation_issues = [
        issue
        for row in markets
        if row.get("id") in SESSION_MARKET_IDS
        for issue in session_change_issues(row, trading_date)
    ]
    source_audit["sessionCloseNormalization"] = {
        "status": "ok" if not session_normalization_errors else "error",
        "provider": "Yahoo Finance",
        "basis": "daily_history_current_and_previous_actual_trading_day",
        "count": len(SESSION_MARKET_IDS) - len(session_normalization_errors),
        "errors": session_normalization_errors,
    }

    missing_breadth, invalid_breadth = breadth_quality_issues(breadth)
    if missing_breadth or invalid_breadth:
        cached = same_date_cached_breadth(previous_packet, trading_date)
        if cached:
            breadth = cached
            missing_breadth, invalid_breadth = breadth_quality_issues(breadth)
            source_audit["breadthApi"]["fallback"] = "same_date_previous_packet"
            source_audit["breadthApi"]["count"] = len(breadth)
    if "SP500" in missing_breadth or any(issue.startswith("SP500:") for issue in invalid_breadth):
        try:
            recovered = recover_sp500_breadth(trading_date, generated)
            breadth = [row for row in breadth if row.get("id") != "SP500"] + [recovered]
            missing_breadth, invalid_breadth = breadth_quality_issues(breadth)
            source_audit["breadthApi"]["fallback"] = "official_spy_holdings_proxy"
            source_audit["breadthApi"]["count"] = len(breadth)
            source_audit["breadthApi"]["holdingsDate"] = recovered["holdingsDate"]
        except Exception as exc:
            source_audit["breadthApi"]["recoveryError"] = safe_error_details(exc)
    if missing_markets:
        critical_errors.append("missing_markets:" + ",".join(missing_markets))
    if missing_breadth:
        critical_errors.append("missing_breadth:" + ",".join(missing_breadth))
    if invalid_breadth:
        critical_errors.append("invalid_breadth:" + ",".join(invalid_breadth))
    if len(index_dates) > 1 and (not trading_date or session_normalization_errors):
        critical_errors.append("index_date_mismatch:" + ",".join(sorted(index_dates)))
    if session_date_issues:
        critical_errors.append("session_market_issues:" + ",".join(session_date_issues))
    if session_normalization_errors:
        critical_errors.append(
            "session_close_normalization_failed:" + ",".join(session_normalization_errors)
        )
    if session_change_validation_issues:
        critical_errors.append(
            "session_change_validation_failed:" + ",".join(session_change_validation_issues)
        )

    if not trading_date:
        critical_errors.append("trading_date_unavailable")
    elif not generated_after_close(generated, trading_date):
        critical_errors.append("packet_generated_before_market_close")

    candidates_by_ticker: dict[str, dict] = {}
    candidate_error_details: dict[str, object] = {}
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {executor.submit(fetch_candidate, ticker, trading_date): ticker for ticker in CANDIDATES}
        for future in as_completed(futures):
            ticker = futures[future]
            try:
                candidate = future.result()
                candidates_by_ticker[ticker] = candidate
                issues = candidate_validation_issues(candidate, trading_date)
                if issues:
                    candidate_error_details[ticker] = issues
            except Exception as exc:
                candidate_error_details[ticker] = safe_error_details(exc)

    cached_candidates = same_date_cached_candidates(previous_packet, trading_date)
    cached_tickers: list[str] = []
    for ticker in CANDIDATES:
        candidate = candidates_by_ticker.get(ticker)
        if valid_candidate(candidate, trading_date):
            continue
        cached = cached_candidates.get(ticker)
        if cached:
            candidates_by_ticker[ticker] = {
                **cached,
                "inheritedFrom": "same_date_previous_packet",
            }
            candidate_error_details.pop(ticker, None)
            cached_tickers.append(ticker)

    candidates = [
        candidates_by_ticker[ticker]
        for ticker in CANDIDATES
        if valid_candidate(candidates_by_ticker.get(ticker), trading_date)
    ]
    candidate_errors = sorted(set(CANDIDATES) - {
        str(row.get("ticker")) for row in candidates
    })
    source_audit["candidateQuotes"] = {
        "status": "ok" if not candidate_errors else "partial",
        "provider": "Yahoo Finance",
        "count": len(candidates),
        "validCount": len(candidates),
        "requestedCount": len(CANDIDATES),
        "cached": sorted(cached_tickers),
        "failed": candidate_errors,
        "errors": {
            ticker: candidate_error_details.get(ticker, ["missing"])
            for ticker in candidate_errors
        },
        "checkedAt": generated.isoformat(timespec="seconds"),
    }

    etf = load_json(ROOT / "data" / "btc-etf-flow.json", {})
    latest_etf = etf.get("latest") if isinstance(etf, dict) else None
    source_audit["btcEtf"] = {
        "status": "ok" if isinstance(latest_etf, dict) else "missing",
        "provider": etf.get("source") if isinstance(etf, dict) else None,
        "date": latest_etf.get("date") if isinstance(latest_etf, dict) else None,
        "checkedAt": generated.isoformat(timespec="seconds"),
    }

    macro_assets = [
        macro_asset(row, trading_date) for row in markets
        if row.get("id") in {"DXY", "US02Y", "US10Y", "US30Y", "BRN1!", "GOLD", "BTCUSDT"}
    ]
    gold_latest_inherited = inherit_same_date_gold_latest(
        macro_assets, trading_date, previous_packet
    )
    yahoo_recovered: list[str] = []
    yahoo_recovery_errors: dict[str, dict] = {}
    yahoo_assets = [
        asset for asset in macro_assets
        if str(asset.get("id")) in YAHOO_ANCHOR_SYMBOLS
    ]
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {
            executor.submit(recover_yahoo_anchor, asset, trading_date): asset
            for asset in yahoo_assets
        }
        for future in as_completed(futures):
            asset = futures[future]
            try:
                if future.result():
                    yahoo_recovered.append(str(asset.get("id")))
            except Exception as exc:
                yahoo_recovery_errors[str(asset.get("id"))] = safe_error_details(exc)
    yahoo_recovered.sort()
    source_audit["yahooAnchorRecovery"] = {
        "status": "ok" if yahoo_recovered else "error" if yahoo_recovery_errors else "not_needed",
        "recovered": yahoo_recovered,
        "errors": yahoo_recovery_errors,
        "symbols": YAHOO_ANCHOR_SYMBOLS,
    }

    inherited, comparison_gaps = inherit_macro_comparisons(
        macro_assets, trading_date, previous_packet
    )
    if gold_latest_inherited:
        inherited.append("GOLD:same_date_previous_packet_latest")

    gold_proxy_used = False
    gold_proxy_error = None
    if "GOLD" in comparison_gaps:
        try:
            gold_proxy_used = replace_missing_gold_anchor_with_yahoo_proxy(
                macro_assets, trading_date
            )
        except Exception as exc:
            gold_proxy_error = safe_error_details(exc)
        if gold_proxy_used:
            comparison_gaps = [
                asset_id for asset_id in comparison_gaps if asset_id != "GOLD"
            ]
    source_audit["goldAnchorFallback"] = {
        "status": (
            "used" if gold_proxy_used
            else "error" if gold_proxy_error
            else "not_needed" if "GOLD" not in comparison_gaps
            else "unavailable"
        ),
        "primary": "Swissquote XAU/USD",
        "fallbackProvider": "Yahoo Finance",
        "fallbackSymbol": YAHOO_GOLD_PROXY_SYMBOL,
        "instrument": "COMEX gold futures proxy",
        "error": gold_proxy_error,
        "checkedAt": generated.isoformat(timespec="seconds"),
    }

    critical_comparison_gaps, comparison_warnings = classify_comparison_gaps(
        macro_assets, trading_date, comparison_gaps
    )
    if any(row.get("universeBasis") == "SPY_holdings_proxy" for row in breadth):
        comparison_warnings.append("SP500:official_spy_holdings_proxy")
    for row in markets:
        if row.get("priceSourceBasis") == "completed_regular_session_quote":
            comparison_warnings.append(f"{row['id']}:yahoo_null_daily_close_completed_regular_quote")
    if gold_proxy_used:
        comparison_warnings.append(
            "GOLD:yahoo_gc_f_proxy_for_xauusd"
        )
    if treasury_market_holiday(trading_date):
        comparison_warnings.append("TREASURY:bond_market_holiday_latest_official_observation")
    critical_comparison_gaps = sorted(set(
        critical_comparison_gaps
        + treasury_comparison_issues(macro_assets, trading_date)
        + fixed_comparison_issues(macro_assets, trading_date)
    ))
    provider_issues = macro_provider_issues(macro_assets)
    source_audit["macroComparisons"] = {
        "status": "incomplete" if critical_comparison_gaps else "partial" if comparison_warnings else "ok",
        "inherited": inherited,
        "missing": critical_comparison_gaps,
        "warnings": comparison_warnings,
        "providerIssues": provider_issues,
        "checkedAt": generated.isoformat(timespec="seconds"),
    }
    source_audit["futureEvents"] = {
        "status": "ok",
        "timezone": "Asia/Shanghai",
        "techSource": "data/tech-company-events-curated.json",
        "checkedAt": generated.isoformat(timespec="seconds"),
    }
    if critical_comparison_gaps:
        critical_errors.append("missing_macro_comparisons:" + ",".join(critical_comparison_gaps))
    if provider_issues:
        critical_errors.append("macro_provider_mismatch:" + ",".join(provider_issues))
    critical_errors.extend(candidate_quote_issues(candidates, trading_date))
    if candidate_errors:
        comparison_warnings.append(
            "candidate_quote_failures:" + ",".join(sorted(set(candidate_errors)))
        )

    breadth = [
        {**row, "tradingDate": trading_date, "dateBasis": "latest_completed_us_session"}
        if trading_date else row
        for row in breadth
    ]

    packet = {
        "schemaVersion": 3,
        "generatedAt": generated.isoformat(timespec="seconds"),
        "tradingDate": trading_date,
        "dataContract": {
            "markets": "Latest upstream quotes; session assets are fixed to tradingDate, macro quotes may be later.",
            "macroAssets": "Fixed-close comparisons for tradingDate; inspect instrumentId before comparing series.",
            "goldLogicalId": "GOLD",
            "goldSpotInstrumentId": "XAUUSD_SPOT",
            "goldFallbackInstrumentId": "GC_FUTURES",
            "validationCompleteCovers": [
                "markets", "breadth", "macroAssets", "candidateStocks"
            ],
            "informationalOnly": ["fed", "btcEtf", "futureEvents"],
        },
        "sourceAudit": source_audit,
        "markets": [compact_market(row, trading_date) for row in markets],
        "breadth": breadth,
        "macroAssets": macro_assets,
        "fed": {"status": "requires_model_verification", "method": "CME FedWatch"},
        "btcEtf": latest_etf,
        "futureEvents": future_events(local_calendar_date(generated)),
        "candidateStocks": candidates,
        "modelTasks": [
            "核验最新完整交易日与异常字段",
            "核验FedWatch概率与本次核验时间",
            "为符合门槛的核心个股补充公司级直接证据",
            "解释市场并生成6—8段观点",
        ],
        "validation": {
            "complete": not critical_errors,
            "criticalErrors": critical_errors,
            "missingMarkets": missing_markets,
            "missingBreadth": missing_breadth,
            "invalidBreadth": invalid_breadth,
            "sessionMarketIssues": session_date_issues,
            "sessionCloseNormalizationErrors": session_normalization_errors,
            "sessionChangeValidationIssues": session_change_validation_issues,
            "macroProviderIssues": provider_issues,
            "candidateQuoteFailures": candidate_errors,
            "candidateQuoteErrors": {
                ticker: candidate_error_details.get(ticker, ["missing"])
                for ticker in candidate_errors
            },
            "warnings": comparison_warnings,
        },
    }
    return packet


YAHOO_CLOSE_SNAPSHOT_SYMBOLS = {
    "SPY": "SPY.US",
    "QQQ": "QQQ.US",
    "DIA": "DIA.US",
}


def fetch_close_snapshot() -> dict:
    """Fetch the three independent ETF close clocks in memory; never write a staging file."""
    rows: list[dict] = []
    errors: dict[str, dict] = {}

    def fetch_symbol(symbol: str, site_symbol: str) -> tuple[str, dict]:
        url = (
            f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}"
            "?range=1d&interval=5m"
        )
        payload = fetch_json(url)
        result = payload["chart"]["result"][0]
        timestamps = result.get("timestamp") or []
        closes = (
            result.get("indicators", {}).get("quote", [{}])[0].get("close") or []
        )
        points = [
            {"timestamp": int(timestamp), "value": finite_number(close)}
            for timestamp, close in zip(timestamps, closes)
            if isinstance(timestamp, (int, float)) and finite_number(close) is not None
        ]
        if not points:
            raise ValueError("No completed intraday bars returned")
        return site_symbol, {"symbol": site_symbol, "points": points}

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = {
            executor.submit(fetch_symbol, symbol, site_symbol): site_symbol
            for symbol, site_symbol in YAHOO_CLOSE_SNAPSHOT_SYMBOLS.items()
        }
        for future in as_completed(futures):
            site_symbol = futures[future]
            try:
                _, row = future.result()
                rows.append(row)
            except Exception as exc:
                errors[site_symbol] = safe_error_details(exc)

    rows.sort(key=lambda row: row["symbol"])
    return {"symbols": rows, "errors": errors}


def load_previous_packet() -> object:
    """Read the canonical packet directly from the fetched remote branch, without a staging file."""
    previous_path = os.getenv("PREVIOUS_PACKET_PATH")
    if previous_path:
        return load_json(Path(previous_path), {})
    result = subprocess.run(
        [
            "git", "show",
            "refs/remotes/origin/market-briefing-data:data/market-briefing-packet.json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return {}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {}


def packet_is_already_complete(
    packet: object,
    now: dt.datetime,
    published_briefing: object | None = None,
    market_prices: object | None = None,
) -> bool:
    """Skip only when a complete packet matches today's confirmed completed session."""
    if not isinstance(packet, dict):
        return False
    validation = packet.get("validation")
    if (
        not isinstance(validation, dict)
        or validation.get("complete") is not True
        or validation.get("criticalErrors")
    ):
        return False

    trading_date = packet.get("tradingDate")
    if not isinstance(trading_date, str):
        return False

    source_audit = packet.get("sourceAudit")
    target_session = source_audit.get("targetSession") if isinstance(source_audit, dict) else None
    close_snapshot = source_audit.get("closeSnapshot") if isinstance(source_audit, dict) else None
    snapshot_is_verified = (
        isinstance(target_session, dict)
        and target_session.get("date") == trading_date
        and target_session.get("basis") == "completed_etf_close_snapshot"
        and isinstance(close_snapshot, dict)
        and close_snapshot.get("date") == trading_date
        and close_snapshot.get("status") == "ok"
    )

    generated_at = packet.get("generatedAt")
    if isinstance(generated_at, str):
        try:
            generated = dt.datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
            if generated.tzinfo is None:
                generated = generated.replace(tzinfo=dt.timezone.utc)
            generated_today = (
                generated.astimezone(ZoneInfo("Asia/Shanghai")).date()
                == now.astimezone(ZoneInfo("Asia/Shanghai")).date()
            )
            published_date = (
                published_briefing.get("asOf")
                if isinstance(published_briefing, dict) else None
            )
            if (
                generated_today
                and snapshot_is_verified
                and (not isinstance(published_date, str) or trading_date > published_date)
            ):
                return True
        except ValueError:
            pass

    # Across a date boundary or market holiday, compare only the three cheap
    # Yahoo close clocks. This avoids both stale-session false skips and
    # unnecessary full packet rebuilds when no new U.S. session has closed.
    snapshot_date = closed_snapshot_target(market_prices, now) if market_prices else None
    return snapshot_date is not None and snapshot_date == trading_date


def write_github_output(name: str, value: str) -> None:
    output_path = os.getenv("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(f"{name}={value}\n")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Build and publish the market briefing packet.")
    parser.add_argument("--force", action="store_true",
                        help="Force a manual rebuild even when a complete packet already exists.")
    args = parser.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    previous_packet = load_previous_packet()
    published_briefing = load_json(ROOT / "data" / "daily-market-status.json", {})

    if not args.force and packet_is_already_complete(previous_packet, now, published_briefing):
        trading_date = previous_packet.get("tradingDate")
        print(f"Packet already complete for {trading_date}; exiting without market-data requests.")
        write_github_output("packet_ready", "false")
        return 0

    market_prices = fetch_close_snapshot()
    if not args.force and packet_is_already_complete(
        previous_packet, now, published_briefing, market_prices
    ):
        trading_date = previous_packet.get("tradingDate")
        print(f"Latest completed session is already covered by packet {trading_date}; exiting.")
        write_github_output("packet_ready", "false")
        return 0

    packet = build_packet(
        now=now,
        market_prices=market_prices,
        previous_packet=previous_packet,
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not packet["validation"]["complete"]:
        write_github_output("packet_ready", "false")
        print("Packet written with validation errors:", packet["validation"]["criticalErrors"])
        return 1
    write_github_output("packet_ready", "true")
    print(f"Packet ready for {packet['tradingDate']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


