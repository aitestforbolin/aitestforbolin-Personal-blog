import copy
import unittest

from scripts.validate_x_snapshot import (
    REQUIRED_SESSION_MARKETS,
    SnapshotQualityError,
    validate_snapshot,
)
from scripts.build_market_briefing_packet import MACROS, MARKETS, SCHEMA_VERSION


def daily_snapshot():
    markets = [
        {"id": key, "symbol": symbol, "price": 101.0, "previousClose": 100.0, "changePercent": 1.0,
         "priceDate": "2026-09-17", "previousCloseDate": "2026-09-16", "changeBasis": "yahoo_daily_closes"}
        for key, symbol in MARKETS.items()
    ]
    macros = []
    for key, (symbol, unit) in MACROS.items():
        reading = {"price": 4.1, "previousClose": 4.0, "changePercent": 2.5} if unit == "yield" else {
            "price": 101.0, "previousClose": 100.0, "changePercent": 1.0,
        }
        macros.append({"id": key, "symbol": symbol, "unit": unit, **reading,
                       "priceDate": "2026-09-17", "previousCloseDate": "2026-09-16",
                       "changeBasis": "yahoo_daily_closes"})
    return {"schemaVersion": 4, "asOf": "2026-09-17", "previousTradingDate": "2026-09-16",
            "publishedAt": "2026-09-18T08:34:00+08:00", "source": "Yahoo Finance",
            "markets": markets, "macroAssets": macros,
            "view": ["市场观点"], "verdict": "昨日属于：验收。"}

def interval_snapshot():
    snapshot = daily_snapshot()
    snapshot["schemaVersion"] = SCHEMA_VERSION
    macro_rows = []
    for key, (symbol, unit) in MACROS.items():
        start, end = (4.0, 4.05) if unit == "yield" else (100.0, 101.0)
        session = {
            "available": True,
            "startAt": "2026-09-17T09:50:00-04:00" if unit == "yield" else "2026-09-17T09:30:00-04:00",
            "endAt": "2026-09-17T15:50:00-04:00" if unit == "yield" else "2026-09-17T16:00:00-04:00",
            "startPrice": start,
            "endPrice": end,
            "changePercent": round((end / start - 1) * 100, 6),
            "changeBasis": "yahoo_intraday_us_equity_session",
            "interval": "30m" if unit == "yield" else "5m",
            "startBar": "09:50 close" if unit == "yield" else "09:30 open",
            "endBar": "15:50 close" if unit == "yield" else "15:55 close",
        }
        if unit == "yield":
            session["changeBp"] = round((end - start) * 100, 4)
        macro_rows.append({"id": key, "symbol": symbol, "unit": unit, "session": session})
    snapshot["macroAssets"] = macro_rows
    return snapshot


class IntervalMacroSnapshotTests(unittest.TestCase):
    def test_interval_only_macro_snapshot_passes_without_daily_prices(self):
        snapshot = interval_snapshot()
        validate_snapshot(snapshot)
        for row in snapshot["macroAssets"]:
            self.assertNotIn("price", row)
            self.assertNotIn("previousClose", row)
            self.assertNotIn("changePercent", row)

    def test_missing_macro_interval_row_is_blocked(self):
        snapshot = interval_snapshot()
        snapshot["macroAssets"].pop()
        with self.assertRaisesRegex(SnapshotQualityError, "macroAssets: incomplete"):
            validate_snapshot(snapshot)

    def test_incorrect_interval_percentage_is_blocked(self):
        snapshot = interval_snapshot()
        snapshot["macroAssets"][0]["session"]["changePercent"] = 0.1
        with self.assertRaisesRegex(SnapshotQualityError, "DXY: session percentage"):
            validate_snapshot(snapshot)

    def test_incorrect_treasury_basis_points_are_blocked(self):
        snapshot = interval_snapshot()
        snapshot["macroAssets"][1]["session"]["changeBp"] = 0.1
        with self.assertRaisesRegex(SnapshotQualityError, "US05Y: basis-point change"):
            validate_snapshot(snapshot)

    def test_treasury_session_start_can_use_the_0930_bar_close(self):
        snapshot = interval_snapshot()
        row = snapshot["macroAssets"][1]
        row["session"]["startAt"] = "2026-09-17T09:30:00-04:00"
        row["session"]["startBar"] = "09:30 close"
        row["session"]["startPrice"] = 4.0
        row["session"]["endPrice"] = 4.05
        row["session"]["changePercent"] = 1.25
        row["session"]["changeBp"] = 5.0
        validate_snapshot(snapshot)

    def test_sparse_treasury_interval_with_later_start_and_earlier_end_passes(self):
        snapshot = interval_snapshot()
        row = snapshot["macroAssets"][1]
        row["session"]["startAt"] = "2026-09-17T09:50:00-04:00"
        row["session"]["endAt"] = "2026-09-17T15:50:00-04:00"
        row["session"]["startBar"] = "09:50 close"
        row["session"]["endBar"] = "15:50 close"
        validate_snapshot(snapshot)

    def test_unavailable_asset_is_explicit_and_does_not_use_daily_fallback(self):
        snapshot = interval_snapshot()
        snapshot["macroAssets"][-1]["session"] = {
            "available": False, "reason": "Yahoo 5-minute bars unavailable"
        }
        validate_snapshot(snapshot)

    def test_obsolete_daily_macro_fields_are_rejected(self):
        snapshot = interval_snapshot()
        snapshot["macroAssets"][0]["price"] = 101.0
        with self.assertRaisesRegex(SnapshotQualityError, "DXY: obsolete daily macro fields"):
            validate_snapshot(snapshot)


class DailySnapshotTests(unittest.TestCase):
    def test_accepts_macro_assets_with_their_own_completed_dates(self):
        snapshot = daily_snapshot()
        btc = next(row for row in snapshot["macroAssets"] if row["id"] == "BTCUSD")
        btc.update(priceDate="2026-09-16", previousCloseDate="2026-09-15")
        validate_snapshot(snapshot)

    def test_rejects_missing_assets_and_incorrect_yield_comparison(self):
        snapshot = daily_snapshot()
        snapshot["macroAssets"].pop()
        snapshot["macroAssets"][1]["changePercent"] = 0.1
        with self.assertRaisesRegex(SnapshotQualityError, "US05Y.*BTCUSD"):
            validate_snapshot(snapshot)


class XSnapshotQualityTests(unittest.TestCase):
    def complete_snapshot(self):
        session_markets = [
            {
                "id": market_id,
                "price": 101.0,
                "previousClose": 100.0,
                "change": 1.0,
                "changePercent": 1.0,
                "priceDate": "2026-09-17",
                "previousCloseDate": "2026-09-16",
                "comparisonBasis": "yahoo_daily_history",
            }
            for market_id in REQUIRED_SESSION_MARKETS
        ]
        return {
            "asOf": "2026-09-17",
            "fallback": {
                "markets": session_markets + [
                    {"id": "US02Y", "previousClose": 4.1, "price": 4.2},
                    {"id": "US10Y", "previousClose": 4.6, "price": 4.7},
                    {"id": "US30Y", "previousClose": 5.1, "price": 5.2},
                ],
                "breadth": [
                    {
                        "id": "SP500",
                        "advancers": 250,
                        "decliners": 250,
                        "unchanged": 3,
                        "advancePercent": 50.0,
                        "status": "ok",
                    },
                    {
                        "id": "NASDAQ",
                        "advancers": 2400,
                        "decliners": 2300,
                        "unchanged": 100,
                        "advancePercent": 51.1,
                        "status": "ok",
                    },
                ],
            },
            "macroAnchors": [
                {"id": "DXY", "previous": 98.9, "anchor": 99.1},
                {"id": "US02Y", "previous": 4.1, "anchor": 4.2},
                {"id": "US10Y", "previous": 4.6, "anchor": 4.7},
                {"id": "US30Y", "previous": 5.1, "anchor": 5.2},
                {"id": "BRN1!", "previous": 86.0, "anchor": 86.5},
                {"id": "GOLD", "previous": 4667.1, "anchor": 4603.6},
                {"id": "BTCUSDT", "previous": 78789, "anchor": 78504},
            ],
            "view": ["市场观点"],
        }

    def test_complete_snapshot_passes(self):
        validate_snapshot(self.complete_snapshot())

    def test_fedwatch_data_is_not_required(self):
        snapshot = self.complete_snapshot()
        snapshot.pop("fedProbability", None)
        validate_snapshot(snapshot)

    def test_missing_sp500_breadth_is_blocked(self):
        snapshot = self.complete_snapshot()
        row = snapshot["fallback"]["breadth"][0]
        row.update(
            {
                "advancers": None,
                "decliners": None,
                "unchanged": None,
                "advancePercent": None,
                "status": "unavailable",
            }
        )
        with self.assertRaisesRegex(SnapshotQualityError, "SP500"):
            validate_snapshot(snapshot)

    def test_inconsistent_dow_change_is_blocked(self):
        snapshot = self.complete_snapshot()
        dow = next(row for row in snapshot["fallback"]["markets"] if row["id"] == "DJI")
        dow["change"] = -1.0
        dow["changePercent"] = -1.0
        with self.assertRaisesRegex(SnapshotQualityError, "DJI"):
            validate_snapshot(snapshot)

    def test_missing_previous_close_provenance_is_blocked(self):
        snapshot = self.complete_snapshot()
        spx = next(row for row in snapshot["fallback"]["markets"] if row["id"] == "SPX")
        spx.pop("previousCloseDate")
        with self.assertRaisesRegex(SnapshotQualityError, "SPX"):
            validate_snapshot(snapshot)

    def test_partial_nasdaq_flat_count_is_allowed(self):
        snapshot = self.complete_snapshot()
        snapshot["fallback"]["breadth"][1]["unchanged"] = None
        validate_snapshot(snapshot)

    def test_missing_gold_anchor_uses_latest_quote(self):
        snapshot = self.complete_snapshot()
        gold = next(row for row in snapshot["macroAnchors"] if row["id"] == "GOLD")
        gold["anchor"] = None
        gold["latest"] = 4603.56
        validate_snapshot(snapshot)

    def test_missing_gold_anchor_and_latest_quote_is_blocked(self):
        snapshot = self.complete_snapshot()
        gold = next(row for row in snapshot["macroAnchors"] if row["id"] == "GOLD")
        gold["anchor"] = None
        with self.assertRaisesRegex(SnapshotQualityError, "GOLD"):
            validate_snapshot(snapshot)

    def test_missing_treasury_macro_anchor_is_blocked(self):
        snapshot = self.complete_snapshot()
        snapshot["macroAnchors"] = [
            row for row in snapshot["macroAnchors"] if row["id"] != "US10Y"
        ]
        with self.assertRaisesRegex(SnapshotQualityError, "US10Y"):
            validate_snapshot(snapshot)


if __name__ == "__main__":
    unittest.main()
