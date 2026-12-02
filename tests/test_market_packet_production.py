import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from tests.test_market_briefing_packet import PACKET, instant
except ModuleNotFoundError:
    from test_market_briefing_packet import PACKET, instant


PREVIOUS = "2026-11-30"
DATE = "2026-12-01"
NOW = instant("2026-12-01T17:30")


def market(market_id):
    return {"id": market_id, "symbol": PACKET.MARKETS[market_id], "priceDate": DATE,
            "previousCloseDate": PREVIOUS, "price": 100, "changePercent": 1.0}


def macro(market_id, previous, date):
    symbol, unit = PACKET.MACROS[market_id]
    change = {"changeBp": 1.0} if unit == "yield" else {"changePercent": 1.0}
    return {"id": market_id, "symbol": symbol, "unit": unit, "status": "ok",
            "previous": 99, "current": 100, **change}


def make_packet(macro_reader=macro):
    with (patch.object(PACKET, "market_row", side_effect=lambda market_id, now: market(market_id)),
          patch.object(PACKET, "macro_row", side_effect=macro_reader)):
        return PACKET.build_packet(NOW, {key: market(key) for key in PACKET.CORE}, [])


class ProductionTests(unittest.TestCase):
    def test_separate_lists_contain_exactly_the_27_instruments(self):
        packet = make_packet()
        self.assertTrue(packet["validation"]["complete"])
        self.assertEqual(len(packet["markets"]), 20)
        self.assertEqual(len(packet["macroAssets"]), 7)
        self.assertEqual(len({r["symbol"] for r in packet["markets"] + packet["macroAssets"]}), 27)
        self.assertEqual(packet["schemaVersion"], 4)

    def test_old_schema_or_stale_session_cannot_skip(self):
        packet = make_packet()
        self.assertFalse(PACKET.packet_is_already_complete({**packet, "schemaVersion": 3}, PREVIOUS, DATE))
        self.assertFalse(PACKET.packet_is_already_complete(packet, DATE, "2026-12-02"))
        self.assertTrue(PACKET.packet_is_already_complete(packet, PREVIOUS, DATE))

    def test_packet_with_missing_display_data_cannot_skip(self):
        packet = make_packet()
        del packet["macroAssets"][0]["changePercent"]
        self.assertFalse(PACKET.packet_is_already_complete(packet, PREVIOUS, DATE))

    def test_repeat_run_for_current_session_skips_before_yahoo_requests(self):
        self.assertTrue(PACKET.can_skip_before_fetching(make_packet(), instant("2026-12-01T18:30")))
        self.assertFalse(PACKET.can_skip_before_fetching(make_packet(), instant("2026-12-02T17:30")))

    def test_missing_anchor_remains_a_validation_failure(self):
        def read_macro(key, previous, date):
            if key == "US05Y":
                return {"id": key, "status": "anchor_unavailable",
                        "lastBarBeforeMissingAnchors": {date: "2026-12-01T14:59:00-05:00"}}
            return macro(key, previous, date)

        packet = make_packet(read_macro)
        self.assertFalse(packet["validation"]["complete"])
        self.assertIn("US05Y: Yahoo is missing a 16:00 ET anchor on 2026-12-01",
                      packet["validation"]["criticalErrors"])

    def test_workflow_uses_nine_quarter_hour_checks_and_no_event_chain(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/build-market-briefing-packet.yml"
        if not workflow.exists():
            self.skipTest("workflow definition is checked from the repository")
        source = workflow.read_text(encoding="utf-8")
        self.assertIn('cron: "15,30,45 22 * * 1-5"', source)
        self.assertIn('cron: "*/15 23 * * 1-5"', source)
        self.assertIn('cron: "0,15 0 * * 2-6"', source)
        self.assertNotIn("workflow_run:", source)
        self.assertIn("if: github.event_name == 'push'", source)
        self.assertIn("if: github.event_name != 'push'", source)
        self.assertIn("market-briefing-data", source)


if __name__ == "__main__":
    unittest.main()
