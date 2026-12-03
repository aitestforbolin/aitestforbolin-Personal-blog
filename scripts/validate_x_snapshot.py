#!/usr/bin/env python3
"""Validate a daily market briefing before automated X publication."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

try:
    from scripts.build_market_briefing_packet import CORE, MACROS, MARKETS, SCHEMA_VERSION, SECTORS, SOURCE, number
except ModuleNotFoundError:
    from build_market_briefing_packet import CORE, MACROS, MARKETS, SCHEMA_VERSION, SECTORS, SOURCE, number

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT = ROOT / "data" / "daily-market-status.json"
ET = ZoneInfo("America/New_York")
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


def validate_macro_session(errors, market_id, row, snapshot_date):
    """Validate the 09:30–16:00 ET session; missing data is unavailable, never a daily fallback."""
    session = row.get("session")
    if session is None:
        return  # Existing published snapshots predate session capture; the renderer shows unavailable.
    if not isinstance(session, dict):
        errors.append(f"{market_id}: session must be an object")
        return
    if session.get("available") is False:
        if not str(session.get("reason") or "").strip():
            errors.append(f"{market_id}: unavailable session requires a reason")
        return
    if session.get("available") is not True:
        errors.append(f"{market_id}: session availability must be true or false")
        return

    try:
        start = dt.datetime.fromisoformat(str(session.get("startAt")))
        end = dt.datetime.fromisoformat(str(session.get("endAt")))
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("timezone required")
        start, end = start.astimezone(ET), end.astimezone(ET)
    except (TypeError, ValueError):
        errors.append(f"{market_id}: invalid session timestamps")
        return
    if start.date().isoformat() != snapshot_date or end.date().isoformat() != snapshot_date:
        errors.append(f"{market_id}: session dates do not match asOf")
    if start.time().replace(tzinfo=None) != dt.time(9, 30) or end.time().replace(tzinfo=None) != dt.time(16, 0):
        errors.append(f"{market_id}: session must run from 09:30 to 16:00 America/New_York")
    if (session.get("startBar"), session.get("endBar"), session.get("interval")) != ("09:30", "15:55", "5m"):
        errors.append(f"{market_id}: incorrect 5-minute session bar definition")
    if session.get("changeBasis") != "yahoo_5m_us_equity_session":
        errors.append(f"{market_id}: unverified U.S. session basis")

    start_price = finite_number(session.get("startPrice"))
    end_price = finite_number(session.get("endPrice"))
    percent = finite_number(session.get("changePercent"))
    if start_price is None or end_price is None or percent is None or start_price <= 0 or end_price <= 0:
        errors.append(f"{market_id}: incomplete or invalid session prices")
        return
    expected_percent = (end_price / start_price - 1) * 100
    if abs(expected_percent - percent) > 0.00002:
        errors.append(f"{market_id}: session percentage does not match its prices")

    if row.get("unit") == "yield":
        bp = finite_number(session.get("changeBp"))
        expected_bp = (end_price - start_price) * 100
        if bp is None or abs(expected_bp - bp) > 0.00015:
            errors.append(f"{market_id}: Treasury session basis-point change is missing or inconsistent")


def validate_daily_quotes(errors, snapshot):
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
        price, previous = finite_number(row.get("price")), finite_number(row.get("previousClose"))
        basis = row.get("changeBasis")
        change = finite_number(row.get("changePercent"))
        if date != as_of or previous_date != previous_session:
            errors.append(f"{market_id}: wrong U.S. daily-close dates")
        if price is None or previous is None or price <= 0 or previous <= 0 or change is None:
            errors.append(f"{market_id}: incomplete daily-close comparison")
            continue
        if basis not in {"yahoo_regular_quote", "yahoo_daily_closes"}:
            errors.append(f"{market_id}: unverified daily-close basis")
            continue
        expected = (price / previous - 1) * 100
        tolerance = 0.0055 if basis == "yahoo_regular_quote" else 0.00001
        if abs(expected - change) > tolerance:
            errors.append(f"{market_id}: daily change does not match its closing prices")

    macro_rows = snapshot.get("macroAssets")
    macro_by_id = keyed_rows(macro_rows)
    expected_macros = {key: spec[0] for key, spec in MACROS.items()}
    if not isinstance(macro_rows, list) or len(macro_rows) != len(macro_by_id) or set(macro_by_id) != set(expected_macros):
        errors.append("macroAssets: incomplete, duplicate or unexpected instruments")
    for market_id, (symbol, unit) in MACROS.items():
        row = macro_by_id.get(market_id)
        if not row:
            errors.append(f"{market_id}: missing macro session row")
            continue
        if row.get("symbol") != symbol:
            errors.append(f"{market_id}: Yahoo symbol must be {symbol}")
        if row.get("unit") != unit:
            errors.append(f"{market_id}: wrong unit")
        validate_macro_session(errors, market_id, row, as_of)


def validate_snapshot(snapshot: dict[str, Any]) -> None:
    errors = []
    if snapshot.get("schemaVersion") == SCHEMA_VERSION:
        validate_daily_quotes(errors, snapshot)
    elif snapshot.get("schemaVersion") is None:
        validate_legacy_quotes(errors, snapshot)
    else:
        errors.append("Unsupported briefing schema")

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
