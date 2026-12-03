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


def macro(market_id, available=True):
    symbol, unit = PACKET.MACROS[market_id]
    if not available:
        session = {"available": False, "reason": "Yahoo intraday session bars unavailable"}
    else:
        start, end = (4.0, 4.05) if unit == "yield" else (100.0, 101.0)
        session = {
            "available": True,
            "startAt": "2026-12-01T09:30:00-05:00",
            "endAt": "2026-12-01T15:59:55-05:00" if unit == "yield" else "2026-12-01T16:00:00-05:00",
            "startPrice": start,
            "endPrice": end,
            "changePercent": round((end / start - 1) * 100, 6),
            "changeBasis": "yahoo_regular_quote_session" if unit == "yield" else "yahoo_intraday_us_equity_session",
            "interval": "session_quote" if unit == "yield" else "5m",
            "startBar": "regularMarketOpen" if unit == "yield" else "09:30 open",
            "endBar": "regularMarketPrice" if unit == "yield" else "15:55 close",
        }
        if unit == "yield":
            session["changeBp"] = round((end - start) * 100, 4)
    return {"id": market_id, "symbol": symbol, "unit": unit, "session": session}


def make_packet(macro_reader=macro):
    with patch.object(PACKET, "market_row", side_effect=lambda market_id, now: market(market_id)), patch.object(
        PACKET, "macro_asset_row", side_effect=lambda market_id, trading_date: macro_reader(market_id)
    ):
        return PACKET.build_packet(NOW, {key: market(key) for key in PACKET.CORE}, [])


class ProductionTests(unittest.TestCase):
    def test_packet_contains_exactly_23_instruments(self):
        packet = make_packet()
        self.assertTrue(packet["validation"]["complete"])
        self.assertEqual(len(packet["markets"]), 16)
        self.assertEqual(len(packet["macroAssets"]), 7)
        self.assertEqual(len({r["symbol"] for r in packet["markets"] + packet["macroAssets"]}), 23)
        self.assertNotIn("schemaVersion", packet)
        for row in packet["macroAssets"]:
            self.assertEqual(set(row), {"id", "symbol", "unit", "session"})
            self.assertTrue(row["session"]["available"])

    def test_stale_session_cannot_skip(self):
        packet = make_packet()
        self.assertFalse(PACKET.packet_is_already_complete(packet, DATE, "2026-12-02"))
        self.assertTrue(PACKET.packet_is_already_complete(packet, PREVIOUS, DATE))

    def test_duplicate_guard_retries_incomplete_macro_coverage(self):
        packet = make_packet()
        packet["markets"] = []
        packet["macroAssets"] = []
        self.assertFalse(PACKET.packet_is_already_complete(packet, PREVIOUS, DATE))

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

    def test_one_missing_macro_session_is_nonfatal_and_marked_unavailable(self):
        def read_macro(key):
            return macro(key, available=key != "US05Y")

        packet = make_packet(read_macro)
        self.assertFalse(packet["validation"]["complete"])
        self.assertEqual(packet["validation"]["criticalErrors"], [])
        row = next(row for row in packet["macroAssets"] if row["id"] == "US05Y")
        self.assertFalse(row["session"]["available"])
        self.assertIn("reason", row["session"])
        self.assertNotIn("price", row)
        self.assertNotIn("previousClose", row)

    def test_all_missing_macro_sessions_do_not_block_available_markets(self):
        packet = make_packet(lambda key: macro(key, available=False))
        self.assertFalse(packet["validation"]["complete"])
        self.assertEqual(packet["validation"]["criticalErrors"], [])
        self.assertEqual(len(packet["markets"]), 16)


    def test_missing_core_still_collects_sectors_and_macros(self):
        with patch.object(PACKET, "market_row", side_effect=lambda key, now: market(key)), patch.object(
            PACKET, "macro_asset_row", side_effect=lambda key, day: macro(key)
        ) as read_macro:
            packet = PACKET.build_packet(NOW, {"SPX": market("SPX")}, ["VIX unavailable"])
        self.assertEqual(packet["tradingDate"], DATE)
        self.assertEqual(len(packet["markets"]), 13)
        self.assertEqual(read_macro.call_count, 7)
        self.assertEqual(packet["validation"]["criticalErrors"], [])

    def test_retry_retains_earlier_successes(self):
        previous = make_packet()
        current = make_packet(lambda key: macro(key, available=False))
        current["markets"] = []
        result = PACKET.retain_available_rows(current, previous)
        self.assertEqual(len(result["markets"]), 16)
        self.assertTrue(all(row["session"]["available"] for row in result["macroAssets"]))

    def test_workflow_runs_tests_and_builds_packet_on_main_push(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/build-market-briefing-packet.yml"
        if not workflow.exists():
            self.skipTest("workflow definition is checked from the repository")
        source = workflow.read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", source)
        self.assertIn("push:", source)
        self.assertIn("if: github.event_name == 'push'", source)
        self.assertIn("if: success()", source)
        self.assertIn("market-briefing-data", source)
        self.assertNotIn("schedule:", source)


if __name__ == "__main__":
    unittest.main()
