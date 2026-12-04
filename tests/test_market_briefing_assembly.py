import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from assemble_market_briefing import assemble

class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.comment = {"asOf": "2026-12-02", "previousTradingDate": "2026-12-01",
                        "publishedAt": "2026-12-03T08:30:00+08:00",
                        "view": ["市场", "宏观", "观点"], "verdict": "总结"}

    def test_missing_packet_still_produces_commentary_and_placeholders(self):
        result = assemble(self.comment, {})
        self.assertEqual(result["view"], self.comment["view"])
        self.assertEqual(result["markets"], [])
        self.assertEqual(len(result["macroAssets"]), 7)
        self.assertTrue(all(not row["session"]["available"] for row in result["macroAssets"]))

    def test_stale_packet_is_never_presented_as_current(self):
        result = assemble(self.comment, {"source": "Yahoo Finance",
            "tradingDate": "2026-12-01", "previousTradingDate": "2026-11-30",
            "markets": [{"id": "SPX", "price": 999}]})
        self.assertEqual(result["markets"], [])
        self.assertEqual(result["view"], self.comment["view"])

    def test_partial_current_packet_preserves_yahoo_change_without_recalculation(self):
        row = {"id": "SPX", "symbol": "^GSPC", "price": 100,
            "priceDate": "2026-12-02", "previousCloseDate": "2026-12-01",
            "changePercent": 1.23}
        packet = {"source": "Yahoo Finance",
            "tradingDate": "2026-12-02", "previousTradingDate": "2026-12-01", "markets": [row]}
        result = assemble(self.comment, packet)
        self.assertEqual(result["markets"][0], row)
        self.assertFalse(result["macroAssets"][0]["session"]["available"])

    def test_previous_date_difference_does_not_hide_current_quotes(self):
        row = {"id": "SPX", "symbol": "^GSPC", "price": 100,
               "priceDate": self.comment["asOf"], "previousCloseDate": "2026-11-30",
               "changePercent": 1.23}
        result = assemble(self.comment, {"tradingDate": self.comment["asOf"], "markets": [row]})
        self.assertEqual(result["markets"][0], row)
