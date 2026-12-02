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
        "indicators": {"quote": [{"close": [value for _, value in rows]}]},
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
    def test_use_the_regular_quote_for_the_matching_daily_close(self):
        result = chart([("2026-11-30T09:30", 100), ("2026-12-01T09:30", 101.23)],
                       starts="2026-12-02T09:30", ends="2026-12-02T16:00",
                       quote=("2026-12-01T16:23", 101.23, 1.2))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.market_row("SPX", instant("2026-12-01T18:00"))
        self.assertEqual(row["priceDate"], "2026-12-01")
        self.assertEqual(row["previousCloseDate"], "2026-11-30")
        self.assertEqual(row["changePercent"], 1.2)
        self.assertEqual(row["changeBasis"], "yahoo_regular_quote")

    def test_ignore_an_in_progress_daily_bar_and_its_quote(self):
        result = chart([("2026-11-30T09:30", 100), ("2026-12-01T09:30", 110),
                        ("2026-12-02T09:30", 180)],
                       starts="2026-12-02T09:30", ends="2026-12-02T16:00",
                       quote=("2026-12-02T14:23", 180, 63.64))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.market_row("SPX", instant("2026-12-02T14:24"))
        self.assertEqual(row["priceDate"], "2026-12-01")
        self.assertEqual(row["changePercent"], 10.0)
        self.assertEqual(row["changeBasis"], "yahoo_daily_closes")

    def test_csi300_can_use_one_confirmed_close_and_yahoos_change(self):
        zone = "Asia/Shanghai"
        result = chart([("2026-12-02T15:00:25", 4076.092041)],
                       zone=zone, starts="2026-12-02T09:30", ends="2026-12-02T15:00",
                       quote=("2026-12-02T15:00:25", 4076.092, -0.1513))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.market_row("CSI300", instant("2026-12-02T15:22", zone))
        self.assertEqual(row["priceDate"], "2026-12-02")
        self.assertIsNone(row["previousCloseDate"])
        self.assertEqual(row["changePercent"], -0.1513)

    def test_kospi_waits_for_the_1530_close_when_yahoo_marks_1500(self):
        zone = "Asia/Seoul"
        result = chart([("2026-11-30T09:00", 100), ("2026-12-01T09:00", 110),
                        ("2026-12-02T09:00", 120)],
                       zone=zone, starts="2026-12-02T09:00", ends="2026-12-02T15:00",
                       quote=("2026-12-02T15:11", 120, 9.09))
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.market_row("KOSPI", instant("2026-12-02T15:12", zone))
        self.assertEqual(row["priceDate"], "2026-12-01")


class MacroTests(unittest.TestCase):
    def test_anchor_is_the_bar_ending_at_1600_and_uses_us_session_dates(self):
        result = chart([("2026-11-27T15:59", 100), ("2026-11-27T16:00", 90),
                        ("2026-11-29T15:59", 20), ("2026-11-30T15:59", 106),
                        ("2026-11-30T16:00", 999)])
        with patch.object(PACKET, "yahoo_chart", return_value=result) as fetch:
            row = PACKET.macro_row("BTCUSD", "2026-11-27", "2026-11-30")
        self.assertEqual((row["previous"], row["current"], row["changePercent"]), (100, 106, 6))
        fetch.assert_called_once()

    def test_early_yield_close_is_logged_without_a_fabricated_anchor(self):
        result = chart([("2026-11-30T14:59", 4.756), ("2026-12-01T14:59", 4.887)])
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.macro_row("US05Y", "2026-11-30", "2026-12-01")
        self.assertEqual(row["status"], "anchor_unavailable")
        self.assertNotIn("current", row)
        self.assertEqual(row["lastBarBeforeMissingAnchors"]["2026-12-01"], "2026-12-01T14:59:00-05:00")

    def test_yield_changes_are_basis_points(self):
        result = chart([("2026-11-30T15:59", 4.756), ("2026-12-01T15:59", 4.887)])
        with patch.object(PACKET, "yahoo_chart", return_value=result):
            row = PACKET.macro_row("US05Y", "2026-11-30", "2026-12-01")
        self.assertEqual(row["unit"], "yield")
        self.assertEqual(row["changeBp"], 13.1)

    def test_fixed_anchor_accounts_for_daylight_saving(self):
        self.assertEqual(PACKET.at_16_et("2026-07-01"), instant("2026-07-01T20:00", "UTC").timestamp())
        self.assertEqual(PACKET.at_16_et("2026-12-01"), instant("2026-12-01T21:00", "UTC").timestamp())


if __name__ == "__main__":
    unittest.main()
