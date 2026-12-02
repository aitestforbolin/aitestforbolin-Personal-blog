import datetime as dt
import importlib.util
from pathlib import Path
import unittest
from unittest import mock


SCRIPT = Path(__file__).parents[1] / "scripts" / "build_market_briefing_packet.py"
SPEC = importlib.util.spec_from_file_location("market_packet_production", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def yahoo_payload(timestamp, close=100.0):
    return {
        "chart": {
            "result": [{
                "timestamp": [timestamp],
                "indicators": {"quote": [{"close": [close]}]},
            }]
        }
    }


def close_snapshot(day):
    timestamp = int(
        dt.datetime.fromisoformat(f"{day}T16:00:00-05:00").timestamp()
    )
    return {
        "symbols": [
            {"symbol": symbol, "points": [{"timestamp": timestamp, "value": 100.0}]}
            for symbol in ("SPY.US", "QQQ.US", "DIA.US")
        ],
        "errors": {},
    }


class MarketPacketProductionTests(unittest.TestCase):
    def test_close_snapshot_is_fetched_in_memory_from_three_etfs(self):
        timestamp = int(
            dt.datetime.fromisoformat("2026-12-01T16:00:00-05:00").timestamp()
        )

        def fake_fetch(url, attempts=3):
            symbol = next(key for key in ("SPY", "QQQ", "DIA") if f"/{key}?" in url)
            return yahoo_payload(timestamp, {"SPY": 600.0, "QQQ": 500.0, "DIA": 450.0}[symbol])

        with mock.patch.object(MODULE, "fetch_json", side_effect=fake_fetch):
            snapshot = MODULE.fetch_close_snapshot()

        self.assertEqual(
            {row["symbol"] for row in snapshot["symbols"]},
            {"SPY.US", "QQQ.US", "DIA.US"},
        )
        self.assertEqual(snapshot["errors"], {})
        now = dt.datetime(2026, 12, 1, 23, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(MODULE.closed_snapshot_target(snapshot, now), "2026-12-01")

    def test_close_snapshot_keeps_partial_errors_visible(self):
        timestamp = int(
            dt.datetime.fromisoformat("2026-12-01T16:00:00-05:00").timestamp()
        )

        def fake_fetch(url, attempts=3):
            if "/DIA?" in url:
                raise MODULE.FetchFailure(
                    category="http", attempts=3, exception_type="HTTPError", http_status=503
                )
            return yahoo_payload(timestamp)

        with mock.patch.object(MODULE, "fetch_json", side_effect=fake_fetch):
            snapshot = MODULE.fetch_close_snapshot()

        self.assertEqual(len(snapshot["symbols"]), 2)
        self.assertIn("DIA.US", snapshot["errors"])
        self.assertIsNone(
            MODULE.closed_snapshot_target(
                snapshot, dt.datetime(2026, 12, 1, 23, 0, tzinfo=dt.timezone.utc)
            )
        )

    def test_same_shanghai_day_complete_packet_skips_without_fetching_again(self):
        now = dt.datetime(2026, 12, 2, 0, 30, tzinfo=dt.timezone.utc)
        packet = {
            "tradingDate": "2026-12-01",
            "generatedAt": "2026-12-02T00:20:00+00:00",
            "sourceAudit": {
                "targetSession": {"date": "2026-12-01", "basis": "completed_etf_close_snapshot"},
                "closeSnapshot": {"date": "2026-12-01", "status": "ok"},
            },
            "validation": {"complete": True, "criticalErrors": []},
        }
        self.assertTrue(MODULE.packet_is_already_complete(packet, now))

    def test_main_exits_before_market_fetch_for_todays_complete_packet(self):
        now = dt.datetime.now(dt.timezone.utc)
        packet = {
            "tradingDate": "2026-12-01",
            "generatedAt": now.isoformat(),
            "sourceAudit": {
                "targetSession": {"date": "2026-12-01", "basis": "completed_etf_close_snapshot"},
                "closeSnapshot": {"date": "2026-12-01", "status": "ok"},
            },
            "validation": {"complete": True, "criticalErrors": []},
        }
        with (
            mock.patch.object(MODULE, "load_previous_packet", return_value=packet),
            mock.patch.object(MODULE, "fetch_close_snapshot") as fetch_snapshot,
            mock.patch("sys.argv", ["build_market_briefing_packet.py"]),
        ):
            self.assertEqual(MODULE.main(), 0)
        fetch_snapshot.assert_not_called()

    def test_prior_day_packet_skips_when_latest_close_clock_matches(self):
        now = dt.datetime(2026, 12, 2, 0, 30, tzinfo=dt.timezone.utc)
        packet = {
            "tradingDate": "2026-11-30",
            "generatedAt": "2026-12-01T00:20:00+00:00",
            "validation": {"complete": True, "criticalErrors": []},
        }
        self.assertTrue(
            MODULE.packet_is_already_complete(packet, now, {"asOf": "2026-11-27"}, close_snapshot("2026-11-30"))
        )

    def test_old_packet_does_not_skip_when_a_newer_session_has_closed(self):
        now = dt.datetime(2026, 12, 2, 0, 30, tzinfo=dt.timezone.utc)
        packet = {
            "tradingDate": "2026-11-30",
            "generatedAt": "2026-12-01T00:20:00+00:00",
            "validation": {"complete": True, "criticalErrors": []},
        }
        self.assertFalse(
            MODULE.packet_is_already_complete(packet, now, {"asOf": "2026-11-27"}, close_snapshot("2026-12-01"))
        )

    def test_same_day_published_session_waits_for_latest_close_clock(self):
        now = dt.datetime(2026, 12, 2, 0, 30, tzinfo=dt.timezone.utc)
        packet = {
            "tradingDate": "2026-11-30",
            "generatedAt": "2026-12-02T00:20:00+00:00",
            "sourceAudit": {
                "targetSession": {"date": "2026-11-30", "basis": "completed_etf_close_snapshot"},
                "closeSnapshot": {"date": "2026-11-30", "status": "ok"},
            },
            "validation": {"complete": True, "criticalErrors": []},
        }
        published = {"asOf": "2026-11-30"}
        self.assertFalse(MODULE.packet_is_already_complete(packet, now, published))
        self.assertTrue(
            MODULE.packet_is_already_complete(packet, now, published, close_snapshot("2026-11-30"))
        )
        self.assertFalse(
            MODULE.packet_is_already_complete(packet, now, published, close_snapshot("2026-12-01"))
        )

    def test_same_day_packet_without_verified_close_snapshot_does_not_skip(self):
        now = dt.datetime(2026, 12, 2, 0, 30, tzinfo=dt.timezone.utc)
        packet = {
            "tradingDate": "2026-12-01",
            "generatedAt": "2026-12-02T00:20:00+00:00",
            "sourceAudit": {
                "targetSession": {"date": "2026-12-01", "basis": "upstream_index_dates"},
                "closeSnapshot": {"date": None, "status": "unavailable"},
            },
            "validation": {"complete": True, "criticalErrors": []},
        }
        self.assertFalse(MODULE.packet_is_already_complete(packet, now))

    def test_incomplete_packet_never_triggers_idempotent_exit(self):
        now = dt.datetime(2026, 12, 2, 0, 30, tzinfo=dt.timezone.utc)
        packet = {
            "tradingDate": "2026-12-01",
            "generatedAt": "2026-12-02T00:20:00+00:00",
            "validation": {"complete": False, "criticalErrors": ["missing_markets:SPX"]},
        }
        self.assertFalse(
            MODULE.packet_is_already_complete(packet, now, {"asOf": "2026-11-30"}, close_snapshot("2026-12-01"))
        )

    def test_workflow_uses_nine_quarter_hour_checks_and_no_event_chain(self):
        workflow = (
            Path(__file__).parents[1]
            / ".github/workflows/build-market-briefing-packet.yml"
        ).read_text(encoding="utf-8")
        self.assertIn('cron: "15,30,45 22 * * 1-5"', workflow)
        self.assertIn('cron: "*/15 23 * * 1-5"', workflow)
        self.assertIn('cron: "0,15 0 * * 2-6"', workflow)
        self.assertNotIn("workflow_run:", workflow)
        self.assertNotIn("update-market-prices", workflow)
        self.assertNotIn("--check-only", workflow)
        self.assertIn("if: github.event_name == 'push'", workflow)
        self.assertIn("if: github.event_name != 'push'", workflow)
        self.assertIn("market-briefing-data", workflow)


if __name__ == "__main__":
    unittest.main()
