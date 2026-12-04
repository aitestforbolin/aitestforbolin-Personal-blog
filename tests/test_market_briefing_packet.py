import datetime as dt
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo


HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "build_market_briefing_packet.py"
if not SCRIPT.exists():
    SCRIPT = HERE / SCRIPT.name
SPEC = importlib.util.spec_from_file_location("market_packet", SCRIPT)
PACKET = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PACKET)


def instant(value, zone="America/New_York"):
    return dt.datetime.fromisoformat(value).replace(tzinfo=ZoneInfo(zone))


def chart(rows, *, zone="America/New_York", starts=None, ends=None, quote=None):
    data = {
        "timestamp": [int(instant(stamp, zone).timestamp()) for stamp, _ in rows],
        "indicators": {"quote": [{"close": [value for _, value in rows], "open": [value for _, value in rows]}]},
    }
    if quote:
        data["meta"] = {
            "exchangeTimezoneName": zone,
            "currentTradingPeriod": {
                "regular": {"start": instant(starts, zone).timestamp(),
                            "end": instant(ends, zone).timestamp()},
            },
            "regularMarketTime": instant(quote[0], zone).timestamp(),
            "regularMarketOpen": rows[0][1],
            "regularMarketPrice": quote[1],
            "regularMarketChangePercent": quote[2],
            "fulldayChangePercent": 99.0,
            "chartPreviousClose": 50.0,
        }
    return data


class MarketTests(unittest.TestCase):
    def test_core_contains_vix_and_excludes_asian_indices(self):
        self.assertEqual(set(PACKET.CORE), {"SPX", "IXIC", "DJI", "VIX"})
        self.assertFalse({"N225", "KOSPI", "CSI300", "HSI"} & set(PACKET.MARKETS))

    def test_use_yahoo_regular_quote_for_the_matching_core_close(self):
        result = chart([("2026-11-30T09:30", 100), ("2026-12-01T09:30", 101.234)],
                       starts="2026-12-02T09:30", ends="2026-12-02T16:00",
                       quote=("2026-12-01T16:23", 101.234, 1.23))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.market_row("SPX", instant("2026-12-01T18:00"))
        self.assertEqual(row["priceDate"], "2026-12-01")
        self.assertEqual(row["previousCloseDate"], "2026-11-30")
        self.assertEqual(row["changePercent"], 1.23)
        self.assertEqual(row["changeBasis"], "yahoo_regular_quote")

    def test_core_quote_must_match_the_completed_close(self):
        result = chart([("2026-11-30T09:30", 100), ("2026-12-01T09:30", 110),
                        ("2026-12-02T09:30", 180)],
                       starts="2026-12-02T09:30", ends="2026-12-02T16:00",
                       quote=("2026-12-02T14:23", 180, 63.64))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            with self.assertRaisesRegex(ValueError, "does not match"):
                PACKET.market_row("SPX", instant("2026-12-02T14:24"))

    def test_treasury_session_uses_yahoo_open_and_final_quote(self):
        result = chart(
            [("2026-12-02T09:30", 4.0), ("2026-12-02T15:55", 4.05)],
            starts="2026-12-02T09:30", ends="2026-12-02T16:00",
            quote=("2026-12-02T15:59:55", 4.05, 1.25),
        )
        with patch.object(PACKET, "yahoo_chart", return_value=result) as fetch:
            row = PACKET.macro_asset_row("US05Y", "2026-12-02")
        session = row["session"]
        self.assertTrue(session["available"])
        self.assertEqual(session["startPrice"], 4.0)
        self.assertEqual(session["endPrice"], 4.05)
        self.assertEqual(session["changePercent"], 1.25)
        self.assertEqual(session["changeBp"], 5.0)
        self.assertEqual(session["startAt"], "2026-12-02T09:30:00-05:00")
        self.assertEqual(session["endAt"], "2026-12-02T15:59:55-05:00")
        self.assertEqual(session["startBar"], "daily open")
        self.assertEqual(session["endBar"], "regularMarketPrice")
        self.assertEqual(session["interval"], "session_quote")
        self.assertEqual(session["changeBasis"], "yahoo_regular_quote_session")
        fetch.assert_called_once_with("^FVX", "1d", range="5d")


    def test_treasury_uses_its_own_1500_close(self):
        result = chart(
            [("2026-12-02T08:20", 4.0), ("2026-12-02T14:59", 4.05)],
            starts="2026-12-02T08:20", ends="2026-12-02T15:00",
            quote=("2026-12-02T15:00", 4.05, 1.25))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.macro_asset_row("US05Y", "2026-12-02")
        self.assertTrue(row["session"]["available"])
        self.assertEqual(row["session"]["startAt"], "2026-12-02T08:20:00-05:00")
        self.assertEqual(row["session"]["endAt"], "2026-12-02T15:00:00-05:00")

    def test_treasury_rejects_next_day_period_for_previous_day_quote(self):
        result = chart(
            [("2026-12-02T08:20", 4.0)], starts="2026-12-03T08:20",
            ends="2026-12-03T15:00", quote=("2026-12-02T15:00", 4.05, 1.25))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.macro_asset_row("US05Y", "2026-12-02")
        self.assertFalse(row["session"]["available"])

    def test_treasury_without_meta_open_uses_target_daily_open(self):
        result = chart(
            [("2026-12-02T09:30", 4.0), ("2026-12-02T15:55", 4.05)],
            starts="2026-12-02T09:30", ends="2026-12-02T16:00",
            quote=("2026-12-02T15:59:55", 4.05, 1.25),
        )
        result["meta"].pop("regularMarketOpen")
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.macro_asset_row("US05Y", "2026-12-02")
        self.assertTrue(row["session"]["available"])
        self.assertEqual(row["session"]["startPrice"], 4.0)
        self.assertEqual(row["session"]["startBar"], "daily open")


    def test_treasury_daily_open_matches_date_instead_of_first_array_entry(self):
        result = chart(
            [("2026-12-01T08:20", 3.0), ("2026-12-02T08:20", 4.0)],
            starts="2026-12-02T08:20", ends="2026-12-02T15:00",
            quote=("2026-12-02T15:00", 4.05, 1.25))
        result["meta"].pop("regularMarketOpen")
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            session = PACKET.macro_asset_row("US10Y", "2026-12-02")["session"]
        self.assertTrue(session["available"])
        self.assertEqual(session["startPrice"], 4.0)
        self.assertEqual(session["changeBp"], 5.0)

    def test_macro_assets_use_only_intraday_session_data(self):
        result = chart([("2026-12-02T09:30", 100.0), ("2026-12-02T15:55", 102.0)])
        with patch.object(PACKET, "yahoo_chart", return_value=result) as fetch:
            row = PACKET.macro_asset_row("DXY", "2026-12-02")
        self.assertEqual(row["id"], "DXY")
        self.assertEqual(row["session"]["startPrice"], 100.0)
        self.assertEqual(row["session"]["endPrice"], 102.0)
        self.assertEqual(row["session"]["changePercent"], 2.0)
        self.assertNotIn("priceDate", row)
        self.assertNotIn("previousClose", row)
        self.assertNotIn("changePercent", row)
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.args[0], "DX-Y.NYB")
        self.assertEqual(fetch.call_args.args[1], "5m")

    def test_macro_session_uses_0930_open_and_1555_close(self):
        result = chart([("2026-12-02T09:30", 100.0), ("2026-12-02T15:55", 102.0)])
        with patch.object(PACKET, "yahoo_chart", return_value=result) as fetch:
            session = PACKET.macro_session_row("DXY", "2026-12-02")
        self.assertEqual(session["startPrice"], 100.0)
        self.assertEqual(session["endPrice"], 102.0)
        self.assertEqual(session["changePercent"], 2.0)
        self.assertEqual(session["changeBasis"], "yahoo_intraday_us_equity_session")
        self.assertEqual(session["startAt"], "2026-12-02T09:30:00-05:00")
        self.assertEqual(session["endAt"], "2026-12-02T16:00:00-05:00")
        self.assertEqual(session["startBar"], "09:30 open")
        self.assertEqual(session["endBar"], "15:55 close")
        self.assertEqual(session["interval"], "5m")
        fetch.assert_called_once()


class MacroTests(unittest.TestCase):
    def test_missing_session_bar_is_marked_unavailable_without_daily_fallback(self):
        result = chart([("2026-12-02T09:30", 100.0), ("2026-12-02T15:25", 101.0)])
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.macro_asset_row("GOLD", "2026-12-02")
        self.assertFalse(row["session"]["available"])
        self.assertIn("no usable intraday opening observation", row["session"]["reason"])
        self.assertNotIn("price", row)
        self.assertNotIn("changePercent", row)


if __name__ == "__main__":
    unittest.main()
