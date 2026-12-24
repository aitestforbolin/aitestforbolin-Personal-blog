# 用途：验证行情采集仅包含美股指数与行业 ETF，并按已完成交易日计算收盘变化。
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


def instant(value):
    return dt.datetime.fromisoformat(value).replace(tzinfo=ZoneInfo("America/New_York"))


def chart(rows, *, include_zone=True, regular=None):
    meta = {"exchangeTimezoneName": "America/New_York"} if include_zone else {}
    if regular:
        start, end = regular
        meta["currentTradingPeriod"] = {"regular": {
            "start": instant(start).timestamp(),
            "end": instant(end).timestamp(),
        }}
    return {
        "meta": meta,
        "timestamp": [int(instant(stamp).timestamp()) for stamp, _ in rows],
        "indicators": {"quote": [{"close": [value for _, value in rows]}]},
    }


class DailyCloseTests(unittest.TestCase):
    def setUp(self):
        self.now = instant("2026-12-03T17:30")

    def test_scope_is_indices_and_industry_etfs_only(self):
        self.assertEqual(set(PACKET.CORE), {"SPX", "IXIC", "DJI", "VIX"})
        self.assertEqual(set(PACKET.SECTORS), {
            "SOX", "XLK", "XLY", "XLC", "XLV", "XLU", "XLP",
            "XLE", "XLI", "XLB", "XLRE", "XLF",
        })
        self.assertFalse(hasattr(PACKET, "MACROS"))

    def test_market_uses_two_daily_closes(self):
        data = chart([("2026-12-02T09:30", 100), ("2026-12-03T09:30", 102)])
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.market_row("SPX", self.now)
        self.assertEqual((row["previousCloseDate"], row["priceDate"]), ("2026-12-02", "2026-12-03"))
        self.assertEqual((row["previousClose"], row["price"], row["changePercent"]), (100, 102, 2))

    def test_unfinished_bar_is_excluded_until_regular_close(self):
        data = chart(
            [("2026-12-02T09:30", 99), ("2026-12-03T09:30", 100), ("2026-12-04T09:30", 180)],
            regular=("2026-12-04T09:30", "2026-12-04T16:00"),
        )
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            before = PACKET.market_row("SPX", instant("2026-12-04T15:59"))
            after = PACKET.market_row("SPX", instant("2026-12-04T16:00"))
        self.assertEqual(before["priceDate"], "2026-12-03")
        self.assertEqual(before["previousCloseDate"], "2026-12-02")
        self.assertEqual(after["priceDate"], "2026-12-04")
        self.assertEqual(after["previousCloseDate"], "2026-12-03")

    def test_missing_exchange_timezone_defaults_to_new_york(self):
        data = chart([("2026-12-02T09:30", 100), ("2026-12-03T09:30", 101)], include_zone=False)
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.market_row("SPX", self.now)
        self.assertEqual(row["priceDate"], "2026-12-03")

    def test_invalid_and_future_prices_are_excluded(self):
        data = chart([
            ("2026-12-01T09:30", 100), ("2026-12-02T09:30", 101),
            ("2026-12-03T09:30", float("nan")), ("2026-12-04T09:30", True),
            ("2026-12-08T09:30", 999),
        ])
        with patch.object(PACKET, "RETRY_DELAY", 0), patch.object(PACKET, "yahoo_chart", return_value=data):
            value = PACKET.fetch_daily("^GSPC", instant("2026-12-02T17:30"))
        self.assertEqual(value, ("2026-12-02", 101, "2026-12-01", 100, 1))

    def test_holiday_calendar_skips_closed_days(self):
        # 2026-11-26 is Thanksgiving (Thu); Fri 2026-11-27 prior trading day is Wed 2026-11-25.
        self.assertEqual(PACKET.expected_trading_pair(instant("2026-11-27T17:30")), ("2026-11-25", "2026-11-27"))
        # 2026-12-25 is Christmas (Fri); latest completed trading day is Thu 2026-12-24 vs Wed 2026-12-23.
        self.assertEqual(PACKET.expected_trading_pair(instant("2026-12-25T17:30")), ("2026-12-23", "2026-12-24"))

    def test_weekend_uses_friday_and_thursday(self):
        self.assertEqual(PACKET.expected_trading_pair(instant("2026-12-05T12:00")), ("2026-12-03", "2026-12-04"))
        self.assertEqual(PACKET.expected_trading_pair(instant("2026-12-06T20:00")), ("2026-12-03", "2026-12-04"))

    def test_missing_prior_bar_retries_backup_host_and_rejects_cross_day(self):
        missing_dec22 = chart([("2026-12-21T09:30", 100), ("2026-12-23T09:30", 105)])
        complete_dec23 = chart([("2026-12-21T09:30", 100), ("2026-12-22T09:30", 104), ("2026-12-23T09:30", 105)])
        now = instant("2026-12-23T17:30")

        # Missing prior bar on all hosts must fail rather than compute Dec 23 vs Dec 21.
        with patch.object(PACKET, "RETRY_DELAY", 0), patch.object(PACKET, "yahoo_chart", return_value=missing_dec22) as mocked:
            with self.assertRaises(ValueError):
                PACKET.fetch_daily("^GSPC", now)
            self.assertEqual(mocked.call_count, len(PACKET.YAHOO_HOSTS))

        # If query1 misses Dec 22 but backup host query2 has it, retry succeeds with exact pair.
        with patch.object(PACKET, "RETRY_DELAY", 0), patch.object(PACKET, "yahoo_chart", side_effect=[missing_dec22, complete_dec23]) as mocked:
            price_date, price, prior_date, prior, pct = PACKET.fetch_daily("^GSPC", now)
            self.assertEqual((prior_date, price_date), ("2026-12-22", "2026-12-23"))
            self.assertEqual((prior, price), (104.0, 105.0))
            self.assertAlmostEqual(pct, round((105 / 104 - 1) * 100, 6))
            self.assertEqual(mocked.call_count, 2)


if __name__ == "__main__":
    unittest.main()
