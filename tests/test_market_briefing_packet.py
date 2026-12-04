import datetime as dt
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_market_briefing_packet.py"
SPEC = importlib.util.spec_from_file_location("market_packet", SCRIPT)
PACKET = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACKET)

def instant(value, zone="America/New_York"):
    return dt.datetime.fromisoformat(value).replace(tzinfo=ZoneInfo(zone))

def chart(rows, *, zone="America/New_York", regular=None):
    meta = {"exchangeTimezoneName": zone}
    if regular:
        start, end = regular
        meta["currentTradingPeriod"] = {"regular": {
            "start": instant(start, zone).timestamp(),
            "end": instant(end, zone).timestamp(),
        }}
    return {"meta": meta,
        "timestamp": [int(instant(stamp, zone).timestamp()) for stamp, _ in rows],
        "indicators": {"quote": [{"close": [value for _, value in rows]}]}}

class DailyCloseTests(unittest.TestCase):
    def setUp(self):
        self.now = instant("2026-12-04T17:30")

    def test_core_contains_vix_and_excludes_asian_indices(self):
        self.assertEqual(set(PACKET.CORE), {"SPX", "IXIC", "DJI", "VIX"})
        self.assertFalse({"N225", "KOSPI", "CSI300", "HSI"} & set(PACKET.MARKETS))

    def test_market_uses_two_daily_closes_and_calculates_their_return(self):
        data = chart([("2026-12-02T09:30", 100), ("2026-12-03T09:30", 102)])
        data["meta"].update(regularMarketPrice=999, regularMarketChangePercent=99)
        with patch.object(PACKET, "yahoo_chart", return_value=data) as fetch:
            row = PACKET.market_row("SPX", self.now)
        self.assertEqual((row["previousCloseDate"], row["priceDate"]), ("2026-12-02", "2026-12-03"))
        self.assertEqual((row["previousClose"], row["price"], row["changePercent"]), (100, 102, 2))
        self.assertEqual(row["changeBasis"], "yahoo_daily_close")
        fetch.assert_called_once_with("^GSPC", "1d", range="1mo")

    def test_unfinished_equity_bar_is_excluded(self):
        data = chart([("2026-12-02T09:30", 100), ("2026-12-03T09:30", 110),
                      ("2026-12-04T09:30", 180)],
                     regular=("2026-12-04T09:30", "2026-12-04T16:00"))
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.market_row("SPX", instant("2026-12-04T14:24"))
        self.assertEqual(row["priceDate"], "2026-12-03")
        self.assertEqual(row["price"], 110)

    def test_completed_equity_bar_is_available_after_regular_close(self):
        data = chart([("2026-12-03T09:30", 100), ("2026-12-04T09:30", 101)],
                     regular=("2026-12-04T09:30", "2026-12-04T16:00"))
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.market_row("SPX", instant("2026-12-04T16:00"))
        self.assertEqual(row["priceDate"], "2026-12-04")

    def test_treasury_uses_its_own_1500_completion_boundary(self):
        data = chart([("2026-12-02T08:20", 4), ("2026-12-03T08:20", 4.04),
                      ("2026-12-04T08:20", 4.05)],
                     regular=("2026-12-04T08:20", "2026-12-04T15:00"))
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            before = PACKET.macro_asset_row("US05Y", instant("2026-12-04T14:59"))["session"]
            after = PACKET.macro_asset_row("US05Y", instant("2026-12-04T15:00"))["session"]
        self.assertEqual(before["priceDate"], "2026-12-03")
        self.assertEqual(after["priceDate"], "2026-12-04")

    def test_treasury_daily_comparison_does_not_require_meta_open(self):
        data = chart([("2026-12-02T08:20", 4), ("2026-12-03T08:20", 4.05)])
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.macro_asset_row("US10Y", self.now)
        self.assertEqual(row["unit"], "yield")
        self.assertEqual(row["session"]["startPrice"], 4)
        self.assertEqual(row["session"]["endPrice"], 4.05)
        self.assertEqual(row["session"]["changePercent"], 1.25)
        self.assertNotIn("changeBp", row["session"])

    def test_next_day_regular_period_does_not_invalidate_prior_daily_closes(self):
        data = chart([("2026-12-02T08:20", 4), ("2026-12-03T08:20", 4.05)],
                     regular=("2026-12-04T08:20", "2026-12-04T15:00"))
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.macro_asset_row("US05Y", instant("2026-12-04T09:00"))
        self.assertTrue(row["session"]["available"])
        self.assertEqual(row["session"]["priceDate"], "2026-12-03")

    def test_crypto_excludes_the_unfinished_utc_calendar_day(self):
        data = chart([("2026-12-02T00:00", 100), ("2026-12-03T00:00", 102),
                      ("2026-12-04T00:00", 150)], zone="UTC")
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.macro_asset_row("BTCUSD", self.now)
        self.assertEqual(row["session"]["priceDate"], "2026-12-03")
        self.assertEqual(row["session"]["endPrice"], 102)

    def test_daily_rows_are_matched_by_date_not_array_order(self):
        data = chart([("2026-12-03T08:20", 4.05), ("2026-12-01T08:20", 3),
                      ("2026-12-02T08:20", 4)])
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.macro_asset_row("US30Y", self.now)["session"]
        self.assertEqual(row["previousCloseDate"], "2026-12-02")
        self.assertEqual(row["startPrice"], 4)
        self.assertEqual(row["endPrice"], 4.05)

    def test_invalid_prices_and_future_bars_are_excluded(self):
        data = chart([("2026-11-27T09:30", 100), ("2026-11-30T09:30", None),
                      ("2026-12-01T09:30", 0), ("2026-12-02T09:30", 101),
                      ("2026-12-03T09:30", float("nan")), ("2026-12-04T09:30", True),
                      ("2026-12-05T09:30", float("inf")), ("2026-12-06T09:30", -1),
                      ("2026-12-08T09:30", 999)])
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            value = PACKET.fetch_daily("^GSPC", instant("2026-12-07T17:30"))
        self.assertEqual(value, ("2026-12-02", 101, "2026-11-27", 100, 1))

    def test_missing_daily_pair_is_marked_unavailable(self):
        data = chart([("2026-12-03T09:30", 2000)])
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.macro_asset_row("GOLD", self.now)
        self.assertFalse(row["session"]["available"])
        self.assertIn("Not enough valid daily closes", row["session"]["reason"])
        self.assertNotIn("endPrice", row["session"])

    def test_source_failure_is_preserved_as_an_unavailable_macro(self):
        with patch.object(PACKET, "yahoo_chart", side_effect=ValueError("Yahoo unavailable")):
            row = PACKET.macro_asset_row("DXY", self.now)
        self.assertEqual(row["session"], {"available": False, "reason": "Yahoo unavailable"})

if __name__ == "__main__":
    unittest.main()
