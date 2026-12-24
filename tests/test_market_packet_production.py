# 用途：验证行情包包含十六项标的、容忍单项采集失败并正确保存生产结果。
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from tests.test_market_briefing_packet import PACKET, instant
except ModuleNotFoundError:
    from test_market_briefing_packet import PACKET, instant

PREVIOUS = "2026-12-02"
DATE = "2026-12-03"
NOW = instant("2026-12-03T17:30")


def market(key):
    return {"id": key, "symbol": PACKET.MARKETS[key], "priceDate": DATE,
            "previousCloseDate": PREVIOUS, "price": 101, "previousClose": 100,
            "changePercent": 1, "changeBasis": "yahoo_daily_close"}


def make_packet():
    with patch.object(PACKET, "market_row", side_effect=lambda key, now: market(key)):
        return PACKET.build_packet(NOW)


class ProductionTests(unittest.TestCase):
    def test_packet_contains_only_16_index_and_industry_rows(self):
        packet = make_packet()
        self.assertTrue(packet["validation"]["complete"])
        self.assertEqual(len(packet["markets"]), 16)
        self.assertEqual(set(packet), {
            "generatedAt", "source", "tradingDate", "previousTradingDate",
            "markets", "validation",
        })
        self.assertEqual((packet["previousTradingDate"], packet["tradingDate"]), (PREVIOUS, DATE))

    def test_failed_quote_is_nonfatal_and_recorded(self):
        def read(key, now):
            if key == "VIX":
                raise ValueError("quote unavailable")
            return market(key)
        with patch.object(PACKET, "market_row", side_effect=read):
            packet = PACKET.build_packet(NOW)
        self.assertEqual(len(packet["markets"]), 15)
        self.assertFalse(packet["validation"]["complete"])
        self.assertIn("VIX: quote unavailable", packet["validation"]["warnings"])

    def test_no_quotes_uses_latest_weekday(self):
        with patch.object(PACKET, "market_row", side_effect=ValueError("unavailable")):
            packet = PACKET.build_packet(instant("2026-12-05T17:30"))
        self.assertEqual(packet["tradingDate"], "2026-12-04")
        self.assertEqual(packet["previousTradingDate"], "2026-12-03")
        self.assertEqual(packet["markets"], [])
        self.assertEqual(len(packet["validation"]["warnings"]), 16)

    def test_each_run_collects_fresh_market_data(self):
        with patch.object(PACKET, "market_row", side_effect=lambda key, now: market(key)) as read:
            PACKET.build_packet(NOW)
            PACKET.build_packet(NOW)
        self.assertEqual(read.call_count, 32)

    def test_main_saves_packet_and_marks_it_ready(self):
        packet = make_packet()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "packet.json"
            output = Path(directory) / "github-output"
            with patch.object(PACKET, "OUTPUT", target), \
                 patch.object(PACKET, "build_packet", return_value=packet), \
                 patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
                self.assertEqual(PACKET.main(), 0)
            self.assertEqual(json.loads(target.read_text()), packet)
            self.assertEqual(output.read_text(), "packet_ready=true\n")


if __name__ == "__main__":
    unittest.main()
