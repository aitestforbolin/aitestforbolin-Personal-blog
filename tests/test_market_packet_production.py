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

def macro(key, available=True):
    symbol, unit = PACKET.MACROS[key]
    session = {"available": False, "reason": "Yahoo daily closes unavailable"}
    if available:
        session = {"available": True, "previousCloseDate": PREVIOUS, "priceDate": DATE,
                   "startPrice": 100, "endPrice": 101, "changePercent": 1,
                   "changeBasis": "yahoo_daily_close"}
    return {"id": key, "symbol": symbol, "unit": unit, "session": session}

def make_packet(macro_reader=macro):
    with patch.object(PACKET, "market_row", side_effect=lambda key, now: market(key)), \
         patch.object(PACKET, "macro_asset_row", side_effect=lambda key, now: macro_reader(key)):
        return PACKET.build_packet(NOW)

class ProductionTests(unittest.TestCase):
    def test_packet_contains_all_23_instruments(self):
        packet = make_packet()
        self.assertTrue(packet["validation"]["complete"])
        self.assertEqual(len(packet["markets"]), 16)
        self.assertEqual(len(packet["macroAssets"]), 7)
        self.assertEqual(len({r["symbol"] for r in packet["markets"] + packet["macroAssets"]}), 23)
        self.assertEqual((packet["previousTradingDate"], packet["tradingDate"]), (PREVIOUS, DATE))

    def test_one_missing_macro_is_nonfatal_and_has_a_reason(self):
        packet = make_packet(lambda key: macro(key, available=key != "US05Y"))
        self.assertFalse(packet["validation"]["complete"])
        self.assertEqual(packet["validation"]["criticalErrors"], [])
        missing = next(r for r in packet["macroAssets"] if r["id"] == "US05Y")
        self.assertFalse(missing["session"]["available"])
        self.assertIn("US05Y:", packet["validation"]["warnings"][0])

    def test_all_missing_macros_preserve_available_markets(self):
        packet = make_packet(lambda key: macro(key, available=False))
        self.assertFalse(packet["validation"]["complete"])
        self.assertEqual(len(packet["markets"]), 16)
        self.assertEqual(len(packet["validation"]["warnings"]), 7)

    def test_one_failed_core_quote_does_not_stop_sectors_or_macros(self):
        def read(key, now):
            if key == "VIX":
                raise ValueError("quote unavailable")
            return market(key)
        with patch.object(PACKET, "market_row", side_effect=read), \
             patch.object(PACKET, "macro_asset_row", side_effect=lambda key, now: macro(key)):
            packet = PACKET.build_packet(NOW)
        self.assertEqual(len(packet["markets"]), 15)
        self.assertEqual(len(packet["macroAssets"]), 7)
        self.assertFalse(packet["validation"]["complete"])
        self.assertIn("VIX: quote unavailable", packet["validation"]["warnings"])

    def test_no_market_quotes_yields_partial_packet_with_weekday_date(self):
        with patch.object(PACKET, "market_row", side_effect=ValueError("unavailable")), \
             patch.object(PACKET, "macro_asset_row", side_effect=lambda key, now: macro(key)):
            packet = PACKET.build_packet(instant("2026-12-05T17:30"))
        self.assertEqual(packet["tradingDate"], "2026-12-04")
        self.assertIsNone(packet["previousTradingDate"])
        self.assertEqual(packet["markets"], [])
        self.assertEqual(len(packet["macroAssets"]), 7)
        self.assertFalse(packet["validation"]["complete"])

    def test_each_run_collects_fresh_data_without_reusing_a_previous_packet(self):
        with patch.object(PACKET, "market_row", side_effect=lambda key, now: market(key)) as read, \
             patch.object(PACKET, "macro_asset_row", side_effect=lambda key, now: macro(key)) as read_macro:
            PACKET.build_packet(NOW)
            PACKET.build_packet(NOW)
        self.assertEqual(read.call_count, 32)
        self.assertEqual(read_macro.call_count, 14)

    def test_main_saves_partial_packet_and_marks_it_ready(self):
        packet = make_packet(lambda key: macro(key, available=False))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "packet.json"
            output = Path(directory) / "github-output"
            with patch.object(PACKET, "OUTPUT", target), \
                 patch.object(PACKET, "build_packet", return_value=packet), \
                 patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}):
                self.assertEqual(PACKET.main(), 0)
            self.assertEqual(json.loads(target.read_text()), packet)
            self.assertFalse(target.with_suffix(".tmp").exists())
            self.assertEqual(output.read_text(), "packet_ready=true\n")

    def test_workflow_uses_dispatch_and_main_source_with_a_separate_data_branch(self):
        source = (Path(__file__).resolve().parents[1] /
                  ".github/workflows/build-market-briefing-packet.yml").read_text()
        self.assertIn("workflow_dispatch:", source)
        self.assertIn("ref: main", source)
        self.assertIn("market-briefing-data", source)
        self.assertNotIn("push:", source)
        self.assertNotIn("schedule:", source)

if __name__ == "__main__":
    unittest.main()
