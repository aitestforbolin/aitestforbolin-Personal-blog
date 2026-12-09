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
        self.now = instant("2026-12-04T17:30")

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
        self.assertEqual(after["priceDate"], "2026-12-04")

    def test_missing_exchange_timezone_defaults_to_new_york(self):
        data = chart([("2026-12-02T09:30", 100), ("2026-12-03T09:30", 101)], include_zone=False)
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            row = PACKET.market_row("SPX", self.now)
        self.assertEqual(row["priceDate"], "2026-12-03")

    def test_invalid_and_future_prices_are_excluded(self):
        data = chart([
            ("2026-11-27T09:30", 100), ("2026-11-30T09:30", None),
            ("2026-12-01T09:30", 0), ("2026-12-02T09:30", 101),
            ("2026-12-03T09:30", float("nan")), ("2026-12-04T09:30", True),
            ("2026-12-08T09:30", 999),
        ])
        with patch.object(PACKET, "yahoo_chart", return_value=data):
            value = PACKET.fetch_daily("^GSPC", instant("2026-12-07T17:30"))
        self.assertEqual(value, ("2026-12-02", 101, "2026-11-27", 100, 1))


if __name__ == "__main__":
    unittest.main()
