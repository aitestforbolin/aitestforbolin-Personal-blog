import datetime as dt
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
            "previousCloseDate": PREVIOUS, "price": 100, "previousClose": 99,
            "changePercent": 1.0, "changeBasis": "yahoo_regular_quote"}


def macro_session(market_id):
    unit = PACKET.MACROS[market_id][1]
    row = {
        "startAt": "2026-12-01T09:30:00-05:00",
        "endAt": "2026-12-01T16:00:00-05:00",
        "startPrice": 99.0,
        "endPrice": 100.0,
        "changePercent": 1.010101,
        "changeBasis": "yahoo_5m_us_equity_session",
        "interval": "5m",
        "startBar": "09:30",
        "endBar": "15:55",
    }
    if unit == "yield":
        row["changeBp"] = 100.0
    return row


def make_packet(session_reader=macro_session):
    with patch.object(PACKET, "market_row", side_effect=lambda market_id, now: market(market_id)), \
         patch.object(PACKET, "macro_session_row", side_effect=session_reader):
        return PACKET.build_packet(NOW, {key: market(key) for key in PACKET.CORE}, [])


class ProductionTests(unittest.TestCase):
    def test_packet_contains_exactly_23_instruments(self):
        packet = make_packet()
        self.assertTrue(packet["validation"]["complete"])
        self.assertEqual(len(packet["markets"]), 16)
        self.assertEqual(len(packet["macroAssets"]), 7)
        self.assertEqual(len({r["symbol"] for r in packet["markets"] + packet["macroAssets"]}), 23)
        self.assertEqual(packet["schemaVersion"], 6)

    def test_macro_rows_are_session_only_and_all_seven_are_present(self):
        packet = make_packet()
        self.assertEqual(len(packet["macroAssets"]), 7)
        for row in packet["macroAssets"]:
            self.assertIn("session", row)
            self.assertNotIn("price", row)
            self.assertNotIn("changePercent", row)
            self.assertEqual(row["session"]["changeBasis"], "yahoo_5m_us_equity_session")

    def test_old_packet_schema_or_stale_session_cannot_skip(self):
        packet = make_packet()
        self.assertFalse(PACKET.packet_is_already_complete({**packet, "schemaVersion": 4}, PREVIOUS, DATE))
        self.assertFalse(PACKET.packet_is_already_complete(packet, DATE, "2026-12-02"))
        self.assertTrue(PACKET.packet_is_already_complete(packet, PREVIOUS, DATE))

    def test_duplicate_guard_checks_only_packet_level_contract(self):
        packet = make_packet()
        packet["markets"] = []
        packet["macroAssets"] = []
        self.assertTrue(PACKET.packet_is_already_complete(packet, PREVIOUS, DATE))

    def test_repeat_run_for_current_session_skips_before_yahoo_requests(self):
        self.assertTrue(PACKET.can_skip_before_fetching(make_packet(), instant("2026-12-01T18:30")))
        self.assertTrue(PACKET.can_skip_before_fetching(make_packet(), instant("2026-12-01T19:15")))
        self.assertFalse(PACKET.can_skip_before_fetching(make_packet(), instant("2026-12-02T17:30")))

    def test_evening_guard_survives_utc_date_rollover(self):
        packet = make_packet()
        packet["tradingDate"] = "2026-12-02"
        packet["previousTradingDate"] = "2026-12-01"
        packet["generatedAt"] = "2026-12-02T16:30:00-05:00"
        now = dt.datetime.fromisoformat("2026-12-03T01:00:00+00:00")
        self.assertTrue(PACKET.collected_this_evening(packet, now))
        self.assertTrue(PACKET.can_skip_before_fetching(packet, now))

    def test_holiday_packet_only_skips_after_confirming_the_latest_close(self):
        packet = make_packet()
        packet["generatedAt"] = instant("2026-12-02T17:30").isoformat()
        now = instant("2026-12-02T18:30")
        self.assertTrue(PACKET.collected_this_evening(packet, now))
        self.assertFalse(PACKET.can_skip_before_fetching(packet, now))
        self.assertTrue(PACKET.packet_is_already_complete(packet, PREVIOUS, DATE))

    def test_missing_macro_session_is_unavailable_without_failing_packet(self):
        def read_session(key, date):
            if key == "US05Y":
                raise ValueError("missing exact 15:55 bar")
            return macro_session(key)

        packet = make_packet(read_session)
        self.assertTrue(packet["validation"]["complete"])
        row = next(item for item in packet["macroAssets"] if item["id"] == "US05Y")
        self.assertEqual(row["session"]["available"], False)
        self.assertIn("missing exact 15:55 bar", row["session"]["reason"])
        self.assertEqual(len(packet["macroAssets"]), 7)

    def test_workflow_runs_tests_on_main_push_and_packet_only_on_dispatch(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/build-market-briefing-packet.yml"
        if not workflow.exists():
            self.skipTest("workflow definition is checked from the repository")
        source = workflow.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", source)
        self.assertIn("push:", source)
        self.assertIn("if: github.event_name == 'push'", source)
        self.assertIn("if: github.event_name != 'push'", source)
        self.assertIn("market-briefing-data", source)
        self.assertNotIn("schedule:", source)


if __name__ == "__main__":
    unittest.main()
