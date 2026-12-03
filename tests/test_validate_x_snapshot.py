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
        start_price, end_price = (4.0, 4.1) if unit == "yield" else (100.0, 101.0)
        session = {
            "available": True,
            "startAt": "2026-09-17T09:30:00-04:00",
            "endAt": "2026-09-17T16:00:00-04:00",
            "startPrice": start_price,
            "endPrice": end_price,
            "changePercent": round((end_price / start_price - 1) * 100, 6),
            "changeBasis": "yahoo_5m_us_equity_session",
            "interval": "5m",
            "startBar": "09:30",
            "endBar": "15:55",
        }
        if unit == "yield":
            session["changeBp"] = round((end_price - start_price) * 100, 4)
        macros.append({"id": key, "symbol": symbol, "unit": unit, "session": session})
    return {"schemaVersion": 4, "asOf": "2026-09-17", "previousTradingDate": "2026-09-16",
            "publishedAt": "2026-09-18T08:34:00+08:00", "source": "Yahoo Finance",
            "markets": markets, "macroAssets": macros,
            "view": ["市场指数与板块：市场主线。", "宏观资产（美股时段）：利率背景。", "看法和观点：独立判断。"],
            "verdict": "昨日属于：催化的一天，市场分化，关注利率。"}


class DailySnapshotTests(unittest.TestCase):
    def test_macro_assets_are_validated_by_us_session_not_daily_closes(self):
        snapshot = daily_snapshot()
        for row in snapshot["macroAssets"]:
            self.assertNotIn("price", row)
            self.assertNotIn("changePercent", row)
        validate_snapshot(snapshot)

    def test_unavailable_macro_session_is_allowed_without_daily_fallback(self):
        snapshot = daily_snapshot()
        row = next(row for row in snapshot["macroAssets"] if row["id"] == "US05Y")
        row["session"] = {"available": False, "reason": "missing exact 15:55 bar"}
        validate_snapshot(snapshot)

    def test_rejects_wrong_session_window_and_treasury_basis_points(self):
        snapshot = daily_snapshot()
        us05y = next(row for row in snapshot["macroAssets"] if row["id"] == "US05Y")
        us05y["session"]["changeBp"] = 99.0
        us10y = next(row for row in snapshot["macroAssets"] if row["id"] == "US10Y")
        us10y["session"]["endAt"] = "2026-09-17T15:55:00-04:00"
        with self.assertRaisesRegex(SnapshotQualityError, "US10Y.*09:30 to 16:00"):
            validate_snapshot(snapshot)

    def test_rejects_missing_assets_and_incorrect_yield_comparison(self):
        snapshot = daily_snapshot()
        snapshot["macroAssets"].pop()
        snapshot["macroAssets"][1]["session"]["changeBp"] = 0.1
        with self.assertRaisesRegex(SnapshotQualityError, "macroAssets.*BTCUSD|US05Y.*basis-point"):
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
