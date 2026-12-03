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

    def test_dxy_uses_consecutive_completed_daily_closes(self):
        result = chart([("2026-11-30T09:00", 100), ("2026-12-01T09:00", 110),
                        ("2026-12-02T09:00", 180)],
                       starts="2026-12-02T09:00", ends="2026-12-02T16:00",
                       quote=("2026-12-02T14:23", 180, 63.64))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.market_row("DXY", instant("2026-12-02T14:24"))
        self.assertEqual(row["priceDate"], "2026-12-01")
        self.assertEqual(row["changePercent"], 10.0)
        self.assertEqual(row["changeBasis"], "yahoo_daily_closes")

    def test_macro_session_uses_0930_open_and_1555_close(self):
        result = chart([("2026-12-02T09:30", 100.0), ("2026-12-02T15:55", 102.0)])
        with patch.object(PACKET, "yahoo_chart", return_value=result) as fetch:
            session = PACKET.macro_session_row("DXY", "2026-12-02")
        self.assertEqual(session["startPrice"], 100.0)
        self.assertEqual(session["endPrice"], 102.0)
        self.assertEqual(session["changePercent"], 2.0)
        self.assertEqual(session["changeBasis"], "yahoo_5m_us_equity_session")
        fetch.assert_called_once()


class MacroTests(unittest.TestCase):
    def test_btc_uses_completed_utc_days_not_us_trading_days(self):
        result = chart([("2026-11-28T00:00", 100), ("2026-11-29T00:00", 106),
                        ("2026-11-30T00:00", 999)],
                       zone="UTC", starts="2026-11-30T00:00", ends="2026-11-30T23:59",
                       quote=("2026-11-30T00:10", 999, 842.4))
        with patch.object(PACKET, "yahoo_chart", return_value=result) as fetch:
            row = PACKET.market_row("BTCUSD", instant("2026-11-30T00:15", "UTC"))
        self.assertEqual((row["previousClose"], row["price"], row["changePercent"]), (100, 106, 6))
        self.assertEqual(row["priceDate"], "2026-11-29")
        fetch.assert_called_once_with("BTC-USD", "1d", range="1mo")

    def test_us_yields_use_yahoos_regular_session_percentage(self):
        result = chart([("2026-11-30T09:00", 4.756), ("2026-12-01T09:00", 4.887)],
                       starts="2026-12-01T09:00", ends="2026-12-01T15:00",
                       quote=("2026-12-01T14:59:55", 4.887, 2.754))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.market_row("US05Y", instant("2026-12-01T17:15"))
        self.assertEqual(row["priceDate"], "2026-12-01")
        self.assertEqual(row["unit"], "yield")
        self.assertEqual(row["changePercent"], 2.754)
        self.assertNotIn("changeBp", row)


if __name__ == "__main__":
    unittest.main()
