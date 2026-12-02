import copy
import unittest

from scripts.validate_x_snapshot import (
    REQUIRED_SESSION_MARKETS,
    SnapshotQualityError,
    validate_snapshot,
)
from scripts.build_market_briefing_packet import MACROS, MARKETS


def daily_snapshot():
    markets = [
        {"id": key, "symbol": symbol, "price": 101.0, "previousClose": 100.0, "changePercent": 1.0,
         "priceDate": "2026-09-17", "previousCloseDate": "2026-09-16", "changeBasis": "yahoo_daily_closes"}
        for key, symbol in MARKETS.items()
    ]
    macros = []
    for key, (symbol, unit) in MACROS.items():
        reading = {"price": 4.1, "previousClose": 4.0, "changeBp": 10.0} if unit == "yield" else {
            "price": 101.0, "previousClose": 100.0, "changePercent": 1.0,
        }
        macros.append({"id": key, "symbol": symbol, "unit": unit, **reading,
                       "priceDate": "2026-09-17", "previousCloseDate": "2026-09-16",
                       "changeBasis": "yahoo_daily_closes"})
    return {"schemaVersion": 4, "asOf": "2026-09-17", "previousTradingDate": "2026-09-16",
            "publishedAt": "2026-09-18T08:34:00+08:00", "source": "Yahoo Finance",
            "markets": markets, "macroAssets": macros, "fedProbability": {"previous": 40.1, "current": 39.0},
            "view": ["市场观点"], "verdict": "昨日属于：验收。"}


class DailySnapshotTests(unittest.TestCase):
    def test_accepts_each_instruments_own_completed_dates(self):
        snapshot = daily_snapshot()
        csi = next(row for row in snapshot["markets"] if row["id"] == "CSI300")
        csi.update(priceDate="2026-09-18", previousCloseDate=None, previousClose=None,
                   changeBasis="yahoo_regular_quote")
        btc = next(row for row in snapshot["macroAssets"] if row["id"] == "BTCUSD")
        btc.update(priceDate="2026-09-16", previousCloseDate="2026-09-15")
        validate_snapshot(snapshot)

    def test_rejects_missing_assets_and_incorrect_yield_comparison(self):
        snapshot = daily_snapshot()
        snapshot["macroAssets"].pop()
        snapshot["macroAssets"][1]["changeBp"] = 0.1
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
            "fedProbability": {"previous": 40.1, "current": 39.0},
            "view": ["市场观点"],
        }

    def test_complete_snapshot_passes(self):
        validate_snapshot(self.complete_snapshot())

    def test_missing_fedwatch_previous_is_blocked(self):
        snapshot = self.complete_snapshot()
        snapshot["fedProbability"]["previous"] = None
        with self.assertRaisesRegex(SnapshotQualityError, "fedProbability: missing numeric previous"):
            validate_snapshot(snapshot)

    def test_missing_fedwatch_current_is_blocked(self):
        snapshot = self.complete_snapshot()
        snapshot["fedProbability"]["current"] = None
        with self.assertRaisesRegex(SnapshotQualityError, "fedProbability: missing numeric current"):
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

    def test_fedwatch_transition_mismatch_is_blocked(self):
        snapshot = self.complete_snapshot()
        snapshot["fedProbability"] = {"previous": 55.4, "current": 53.1}
        snapshot["view"] = [
            "Reuters援引CME FedWatch显示10月加息概率由前一日57.6%降至53.1%。"
        ]
        with self.assertRaisesRegex(SnapshotQualityError, "FedWatch prose"):
            validate_snapshot(snapshot)

    def test_fedwatch_transition_matching_structured_values_passes(self):
        snapshot = self.complete_snapshot()
        snapshot["fedProbability"] = {"previous": 57.6, "current": 53.1}
        snapshot["view"] = [
            "Reuters援引CME FedWatch显示10月加息概率由前一日57.6%降至53.1%。"
        ]
        validate_snapshot(snapshot)


if __name__ == "__main__":
    unittest.main()
