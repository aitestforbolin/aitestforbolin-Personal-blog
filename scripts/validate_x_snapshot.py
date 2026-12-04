#!/usr/bin/env python3
"""Validate a daily market briefing before automated X publication."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Any

try:
    from scripts.build_market_briefing_packet import CORE, MACROS, MARKETS, SECTORS, SOURCE, number
except ModuleNotFoundError:
    from build_market_briefing_packet import CORE, MACROS, MARKETS, SECTORS, SOURCE, number

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT = ROOT / "data" / "daily-market-status.json"
LEGACY_ASIAN_MARKETS = {
    "N225": "^N225",
    "KOSPI": "^KS11",
    "CSI300": "000300.SS",
    "HSI": "^HSI",
}
REQUIRED_INDEXES = ("SPX", "IXIC", "DJI", "VIX")
REQUIRED_SESSION_MARKETS = (
    "SPX", "IXIC", "DJI", "SOX",
    "XLK", "XLY", "XLC", "XLV", "XLU", "XLP",
    "XLE", "XLI", "XLB", "XLRE", "XLF",
)
MAX_SESSION_CHANGE_PERCENT = 25.0
REQUIRED_BREADTH = ("SP500", "NASDAQ")
REQUIRED_TREASURIES = ("US02Y", "US10Y", "US30Y")
REQUIRED_COMPARABLE_MACRO_ANCHORS = ("DXY", "BRN1!", "BTCUSDT")


class SnapshotQualityError(RuntimeError):
    """The daily snapshot is not complete enough for automatic X publication."""


def finite_number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def keyed_rows(rows: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(rows, list):
        return {}
    return {
        str(row.get("id")): row
        for row in rows
        if isinstance(row, dict) and row.get("id")
    }


def require_numbers(errors: list[str], label: str, row: dict[str, Any], fields: tuple[str, ...]) -> None:
    missing = [field for field in fields if finite_number(row.get(field)) is None]
    if missing:
        errors.append(f"{label}: missing numeric {', '.join(missing)}")


def validate_market_change(
    errors: list[str], market_id: str, row: dict[str, Any], snapshot_date: str | None
) -> None:
    """Require a plausible, reproducible previous-close comparison."""
    fields = ("price", "previousClose", "change", "changePercent")
    values = {field: finite_number(row.get(field)) for field in fields}
    missing = [field for field, value in values.items() if value is None]
    if missing:
        errors.append(f"{market_id}: missing numeric {', '.join(missing)}")
        return
    price = float(values["price"])
    previous = float(values["previousClose"])
    change = float(values["change"])
    percent = float(values["changePercent"])
    if price <= 0 or previous <= 0:
        errors.append(f"{market_id}: previousClose/price must be positive")
        return
    expected_change = price - previous
    expected_percent = expected_change / previous * 100
    if abs(change - expected_change) > max(0.02, abs(price) * 1e-9):
        errors.append(f"{market_id}: change != price - previousClose")
    if abs(percent - expected_percent) > 0.005:
        errors.append(f"{market_id}: changePercent cannot be recomputed")
    if change != 0 and percent != 0 and (change > 0) != (percent > 0):
        errors.append(f"{market_id}: change direction mismatch")
    if abs(percent) > MAX_SESSION_CHANGE_PERCENT:
        errors.append(f"{market_id}: implausible previousClose comparison")
    price_date = row.get("priceDate")
    previous_date = row.get("previousCloseDate")
    if price_date != snapshot_date:
        errors.append(f"{market_id}: priceDate does not match snapshot")
    if not isinstance(previous_date, str) or not isinstance(price_date, str) or previous_date >= price_date:
        errors.append(f"{market_id}: previousCloseDate is not an earlier trading day")
    if row.get("comparisonBasis") != "yahoo_daily_history":
        errors.append(f"{market_id}: unverified previousClose basis")


def validate_legacy_quotes(errors, snapshot):
    """Allow manual validation of previously published snapshots."""
    markets = keyed_rows(snapshot.get("fallback", {}).get("markets"))
    breadth = keyed_rows(snapshot.get("fallback", {}).get("breadth"))
    anchors = keyed_rows(snapshot.get("macroAnchors"))
    snapshot_date = snapshot.get("asOf")

    for market_id in REQUIRED_SESSION_MARKETS:
        row = markets.get(market_id)
        if not row:
            errors.append(f"{market_id}: missing market row")
            continue
        validate_market_change(errors, market_id, row, snapshot_date)

    for breadth_id in REQUIRED_BREADTH:
        row = breadth.get(breadth_id)
        if not row:
            errors.append(f"{breadth_id}: missing breadth row")
            continue
        require_numbers(
            errors,
            breadth_id,
            row,
            ("advancers", "decliners", "advancePercent"),
        )
        if str(row.get("status") or "").lower() == "unavailable":
            errors.append(f"{breadth_id}: source status is unavailable")

    for market_id in REQUIRED_TREASURIES:
        row = anchors.get(market_id)
        if not row:
            errors.append(f"{market_id}: missing Treasury macro anchor")
            continue
        require_numbers(errors, market_id, row, ("previous", "anchor"))

    for anchor_id in REQUIRED_COMPARABLE_MACRO_ANCHORS:
        row = anchors.get(anchor_id)
        if not row:
            errors.append(f"{anchor_id}: missing macro anchor row")
            continue
        require_numbers(errors, anchor_id, row, ("previous", "anchor"))

    gold = anchors.get("GOLD")
    if not gold:
        errors.append("GOLD: missing macro anchor row")
    else:
        has_comparison = all(
            finite_number(gold.get(field)) is not None for field in ("previous", "anchor")
        )
        if not has_comparison and finite_number(gold.get("latest")) is None:
            errors.append("GOLD: missing fixed anchor and latest quote")

def valid_date(value):
    try:
        return dt.date.fromisoformat(value).isoformat() == value
    except (ValueError, TypeError):
        return False


def validate_legacy_daily_quotes(errors, snapshot):
    as_of, previous_session = snapshot.get("asOf"), snapshot.get("previousTradingDate")
    if not valid_date(as_of) or not valid_date(previous_session) or previous_session >= as_of:
        errors.append("Invalid U.S. trading session dates")
    if snapshot.get("source") != SOURCE:
        errors.append("Daily snapshot source must be Yahoo Finance")

    legacy_market_snapshot = False
    for field, expected in (("markets", MARKETS), ("macroAssets", {key: spec[0] for key, spec in MACROS.items()})):
        rows = snapshot.get(field)
        by_id = keyed_rows(rows)
        actual_ids = set(by_id)
        expected_ids = set(expected)
        if field == "markets" and actual_ids == expected_ids | set(LEGACY_ASIAN_MARKETS):
            legacy_market_snapshot = True
        valid_ids = actual_ids == expected_ids or (field == "markets" and legacy_market_snapshot)
        if not isinstance(rows, list) or len(rows) != len(by_id) or not valid_ids:
            errors.append(f"{field}: incomplete, duplicate or unexpected instruments")

        instruments = {**expected, **(LEGACY_ASIAN_MARKETS if legacy_market_snapshot and field == "markets" else {})}
        for market_id, symbol in instruments.items():
            row = by_id.get(market_id)
            if not row:
                errors.append(f"{market_id}: missing row")
                continue
            if row.get("symbol") != symbol:
                errors.append(f"{market_id}: Yahoo symbol must be {symbol}")
            date, previous_date = row.get("priceDate"), row.get("previousCloseDate")
            price, previous = row.get("price"), row.get("previousClose")
            basis = row.get("changeBasis")
            if not valid_date(date):
                errors.append(f"{market_id}: invalid priceDate")
                continue
            if market_id in CORE or market_id in SECTORS:
                if (date, previous_date) != (as_of, previous_session):
                    errors.append(f"{market_id}: wrong U.S. close dates")
            if field == "macroAssets" and row.get("unit") != MACROS[market_id][1]:
                errors.append(f"{market_id}: wrong unit")
            if not number(price) or (field == "markets" and price <= 0):
                errors.append(f"{market_id}: invalid daily close")
                continue

            legacy_yield = (
                field == "macroAssets" and legacy_market_snapshot
                and MACROS[market_id][1] == "yield"
                and not number(row.get("changePercent")) and number(row.get("changeBp"))
            )
            change = row.get("changeBp") if legacy_yield else row.get("changePercent")
            if not number(change) or basis not in {"yahoo_daily_closes", "yahoo_regular_quote"}:
                errors.append(f"{market_id}: missing verified daily percentage change")
                continue

            if (legacy_market_snapshot and market_id == "CSI300"
                    and previous_date is None and previous is None
                    and basis == "yahoo_regular_quote"):
                continue
            if not valid_date(previous_date) or previous_date >= date or not number(previous):
                errors.append(f"{market_id}: missing earlier completed close")
                continue
            if previous <= 0:
                errors.append(f"{market_id}: previous close cannot be zero or negative")
                continue

            expected_change = (
                (price - previous) * 100
                if legacy_yield else (price / previous - 1) * 100
            )
            tolerance = 0.0055 if basis == "yahoo_regular_quote" else 0.00001
            if abs(expected_change - change) > tolerance:
                errors.append(f"{market_id}: daily change does not match its closing prices")



def validate_daily_quotes(errors, snapshot):
    """Validate daily close comparisons for U.S. indices and sectors only."""
    as_of, previous_session = snapshot.get("asOf"), snapshot.get("previousTradingDate")
    if not valid_date(as_of) or not valid_date(previous_session) or previous_session >= as_of:
        errors.append("Invalid U.S. trading session dates")
    if snapshot.get("source") != SOURCE:
        errors.append("Daily snapshot source must be Yahoo Finance")

    rows = snapshot.get("markets")
    by_id = keyed_rows(rows)
    actual_ids = set(by_id)
    expected_ids = set(MARKETS)
    legacy_market_snapshot = actual_ids == expected_ids | set(LEGACY_ASIAN_MARKETS)
    if not isinstance(rows, list) or len(rows) != len(by_id) or not (
        actual_ids == expected_ids or legacy_market_snapshot
    ):
        errors.append("markets: incomplete, duplicate or unexpected instruments")

    instruments = {**MARKETS, **(LEGACY_ASIAN_MARKETS if legacy_market_snapshot else {})}
    for market_id, symbol in instruments.items():
        row = by_id.get(market_id)
        if not row:
            errors.append(f"{market_id}: missing row")
            continue
        if row.get("symbol") != symbol:
            errors.append(f"{market_id}: Yahoo symbol must be {symbol}")
        date, previous_date = row.get("priceDate"), row.get("previousCloseDate")
        price, previous, change = row.get("price"), row.get("previousClose"), row.get("changePercent")
        basis = row.get("changeBasis")
        if not valid_date(date):
            errors.append(f"{market_id}: invalid priceDate")
            continue
        if market_id in CORE or market_id in SECTORS:
            if (date, previous_date) != (as_of, previous_session):
                errors.append(f"{market_id}: wrong U.S. close dates")
        if not number(price) or price <= 0:
            errors.append(f"{market_id}: invalid daily close")
            continue
        if not number(change) or basis not in {"yahoo_daily_closes", "yahoo_regular_quote"}:
            errors.append(f"{market_id}: missing verified daily percentage change")
            continue
        if (legacy_market_snapshot and market_id == "CSI300"
                and previous_date is None and row.get("previousClose") is None
                and basis == "yahoo_regular_quote"):
            continue
        if not valid_date(previous_date) or previous_date >= date or not number(previous):
            errors.append(f"{market_id}: missing earlier completed close")
            continue
        if previous <= 0:
            errors.append(f"{market_id}: previous close cannot be zero or negative")
            continue
        expected_change = (price / previous - 1) * 100
        tolerance = 0.0055 if basis == "yahoo_regular_quote" else 0.00001
        if abs(expected_change - change) > tolerance:
            errors.append(f"{market_id}: daily change does not match its closing prices")


def validate_macro_sessions(errors, snapshot):
    """Validate interval-only macro rows; no macro daily-close fields are accepted."""
    as_of = snapshot.get("asOf")
    expected = {key: (symbol, unit) for key, (symbol, unit) in MACROS.items()}
    rows = snapshot.get("macroAssets")
    by_id = keyed_rows(rows)
    if not isinstance(rows, list) or len(rows) != len(by_id) or set(by_id) != set(expected):
        errors.append("macroAssets: incomplete, duplicate or unexpected instruments")

    available_count = 0
    eastern = ZoneInfo("America/New_York")
    for market_id, (symbol, unit) in expected.items():
        row = by_id.get(market_id)
        if not row:
            errors.append(f"{market_id}: missing macro row")
            continue
        if row.get("symbol") != symbol:
            errors.append(f"{market_id}: Yahoo symbol must be {symbol}")
        if row.get("unit") != unit:
            errors.append(f"{market_id}: wrong unit")
        obsolete = [field for field in (
            "price", "priceDate", "previousClose", "previousCloseDate", "changePercent", "changeBasis"
        ) if field in row]
        if obsolete:
            errors.append(f"{market_id}: obsolete daily macro fields {', '.join(obsolete)}")

        session = row.get("session")
        if not isinstance(session, dict):
            errors.append(f"{market_id}: missing session object")
            continue
        available = session.get("available")
        if available is False:
            if not isinstance(session.get("reason"), str) or not session["reason"].strip():
                errors.append(f"{market_id}: unavailable session must include a reason")
            continue
        if available is not True:
            errors.append(f"{market_id}: session.available must be true or false")
            continue

        available_count += 1
        try:
            start_at = dt.datetime.fromisoformat(session.get("startAt", ""))
            end_at = dt.datetime.fromisoformat(session.get("endAt", ""))
            if start_at.tzinfo is None or end_at.tzinfo is None:
                raise ValueError("timestamps must include timezone offsets")
            start_et, end_et = start_at.astimezone(eastern), end_at.astimezone(eastern)
            if start_et.date().isoformat() != as_of or end_et.date().isoformat() != as_of:
                raise ValueError("session dates do not match snapshot")
            interval = session.get("interval")
            start_parts = str(session.get("startBar", "")).split()
            end_parts = str(session.get("endBar", "")).split()
            if unit == "yield":
                if interval != "session_quote":
                    raise ValueError("Treasury yields must use Yahoo regular-session quote endpoints")
                if session.get("startBar") != "regularMarketOpen" or session.get("endBar") != "regularMarketPrice":
                    raise ValueError("Treasury quote endpoints must be regularMarketOpen and regularMarketPrice")
                regular_start = dt.datetime.fromisoformat(session["regularStartAt"]).astimezone(eastern)
                regular_end = dt.datetime.fromisoformat(session["regularEndAt"]).astimezone(eastern)
                if (regular_start.date().isoformat() != as_of or
                        regular_end.date().isoformat() != as_of or start_et != regular_start):
                    raise ValueError("Treasury period does not match the target session")
                if not (regular_start <= end_et <= regular_end + dt.timedelta(minutes=5)):
                    raise ValueError("Treasury quote is outside its Yahoo regular trading period")
            else:
                if interval != "5m":
                    raise ValueError("non-yield macro assets must use Yahoo 5-minute bars")
                if len(start_parts) != 2 or start_parts[1] not in {"open", "close"}:
                    raise ValueError("invalid opening bar label")
                if len(end_parts) != 2 or end_parts[1] != "close":
                    raise ValueError("invalid closing bar label")
                start_bar_time = dt.time.fromisoformat(start_parts[0])
                end_bar_time = dt.time.fromisoformat(end_parts[0])
                if not (dt.time(9, 30) <= start_bar_time <= dt.time(10, 0)):
                    raise ValueError("opening observation must be within 09:30–10:00 ET")
                if not (dt.time(15, 30) <= end_bar_time <= dt.time(15, 55)):
                    raise ValueError("closing observation must be within 15:30–15:55 ET")
                if start_bar_time.minute % 5 or end_bar_time.minute % 5:
                    raise ValueError("5-minute bars must align to five-minute boundaries")
                expected_start = dt.datetime.combine(start_et.date(), start_bar_time, eastern)
                if start_parts[1] == "close":
                    expected_start += dt.timedelta(minutes=5)
                expected_end = dt.datetime.combine(end_et.date(), end_bar_time, eastern) + dt.timedelta(minutes=5)
                if start_et != expected_start:
                    raise ValueError("session start time does not match its Yahoo bar")
                if end_et != expected_end:
                    raise ValueError("session end time does not match its Yahoo bar")
            if end_at <= start_at:
                raise ValueError("session end must follow session start")
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            errors.append(f"{market_id}: invalid U.S. session timestamps ({error})")

        expected_basis = "yahoo_regular_quote_session" if unit == "yield" else "yahoo_intraday_us_equity_session"
        if session.get("changeBasis") != expected_basis:
            errors.append(f"{market_id}: unverified Yahoo session basis")

        start_price = finite_number(session.get("startPrice"))
        end_price = finite_number(session.get("endPrice"))
        change_percent = finite_number(session.get("changePercent"))
        if start_price is None or end_price is None or change_percent is None:
            errors.append(f"{market_id}: missing numeric session prices or percentage change")
            continue
        if start_price <= 0 or end_price <= 0:
            errors.append(f"{market_id}: session prices must be positive")
            continue
        expected_percent = (end_price / start_price - 1) * 100
        if abs(expected_percent - change_percent) > 0.00001:
            errors.append(f"{market_id}: session percentage does not match its endpoints")

        if unit == "yield":
            change_bp = finite_number(session.get("changeBp"))
            expected_bp = (end_price - start_price) * 100
            if change_bp is None or abs(expected_bp - change_bp) > 0.0001:
                errors.append(f"{market_id}: basis-point change does not match its endpoints")
        elif "changeBp" in session:
            errors.append(f"{market_id}: non-yield asset must not contain changeBp")

    if available_count == 0:
        errors.append("macroAssets: no valid U.S. equity-session ranges")



def validate_snapshot(snapshot: dict[str, Any]) -> None:
    errors = []
    if any("session" in row for row in snapshot.get("macroAssets", [])):
        validate_daily_quotes(errors, snapshot)
        validate_macro_sessions(errors, snapshot)
    elif "markets" in snapshot and "macroAssets" in snapshot:
        validate_legacy_daily_quotes(errors, snapshot)
    else:
        validate_legacy_quotes(errors, snapshot)

    if not snapshot.get("view"):
        errors.append("view: empty")

    if errors:
        raise SnapshotQualityError("X publication blocked: " + "; ".join(errors))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
        if not isinstance(snapshot, dict):
            raise SnapshotQualityError("snapshot root must be an object")
        validate_snapshot(snapshot)
    except (OSError, json.JSONDecodeError, SnapshotQualityError) as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    print("X snapshot quality gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
