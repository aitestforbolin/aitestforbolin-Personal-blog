# 用途：验证 PM 采集重试、候选包血缘、数字合并和重复发布保护。
import copy
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

from scripts import fetch_polymarket_radar as collector
from scripts import publish_polymarket_radar as publisher

NOW = datetime(2026, 12, 15, 8, 15, tzinfo=ZoneInfo("Asia/Shanghai"))


def sign(packet):
    packet.pop("packetId", None)
    packet["packetId"] = hashlib.sha256(json.dumps(packet, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    return packet


def inputs():
    packet = sign({"reportDate": "2026-12-15", "fetchedAt": "2026-12-15T08:00:00+08:00", "candidates": [
        {"slug": f"event-{i}", "streakDays": i + 1, "polymarketUrl": f"https://polymarket.com/event/event-{i}",
         "volume24hUsd": 123456, "topMarkets": [
             {"label": "Yes", "probability": 42.1, "change24h": -3.2, "volume24hUsd": 999},
             {"label": "Other", "probability": 12.3, "change24h": 2.4, "volume24hUsd": 111}]} for i in range(6)]})
    request = {"reportDate": "2026-12-15", "packetId": packet["packetId"], "items": [
        {"id": c["slug"], "slug": c["slug"], "headlineOutcome": "Yes", "category": "宏观", "signalType": "资金主线",
         "title": "测试议题", "whyHotToday": "催" * 45, "background": "背" * 50,
         "proView": {"label": "正方", "text": "正" * 40}, "conView": {"label": "反方", "text": "反" * 40},
         "sources": [{"publisher": "Source", "url": "https://example.com/news"}]} for c in packet["candidates"]]}
    return request, packet


class PublicationTest(unittest.TestCase):
    def test_numbers_come_from_selected_market_and_event(self):
        request, packet = inputs()
        result = publisher.assemble_request(request, packet, NOW)
        self.assertEqual(publisher.validate_edition(result), [])
        self.assertNotIn("summary", result)
        snap = result["items"][0]["marketSnapshot"]
        self.assertEqual((snap["probability"], snap["change24h"], snap["volume24hUsd"]), (42.1, -3.2, 123456))
        request["items"][0]["headlineOutcome"] = "Other"
        result = publisher.assemble_request(request, packet, NOW)
        self.assertEqual(result["items"][0]["marketSnapshot"]["probability"], 12.3)

    def test_wrong_or_modified_packet_is_rejected(self):
        request, packet = inputs()
        packet["candidates"][0]["topMarkets"][0]["probability"] = 99
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            publisher.assemble_request(request, packet, NOW)

    def test_stale_future_naive_and_wrong_day_packets_are_rejected(self):
        for fetched in ("2026-12-15T00:00:00+08:00", "2026-12-15T09:00:00+08:00", "2026-12-15T08:00:00", "2026-12-14T23:59:00+08:00"):
            with self.subTest(fetched=fetched):
                request, packet = inputs()
                packet["fetchedAt"] = fetched
                sign(packet); request["packetId"] = packet["packetId"]
                with self.assertRaises(ValueError):
                    publisher.assemble_request(request, packet, NOW)

    def test_duplicate_unknown_label_and_gpt_numbers_are_rejected(self):
        for change in (lambda r: r["items"].pop(),
                       lambda r: r["items"][1].update(slug="event-0"),
                       lambda r: r["items"][0].update(slug="missing"),
                       lambda r: r["items"][0].update(headlineOutcome="invented"),
                       lambda r: r["items"][0].update(marketSnapshot={"probability": 100}),
                       lambda r: r["items"][0].update(whyHotToday="   "),
                       lambda r: r["items"][0].update(whyHotToday="长" * 121)):
            request, packet = inputs(); change(request)
            with self.assertRaises(ValueError):
                publisher.assemble_request(request, packet, NOW)

    def test_relaxed_length_bounds_allow_minor_variance(self):
        request, packet = inputs()
        request["items"][0]["title"] = "标" * 30
        request["items"][0]["whyHotToday"] = "近两天突发事件催化市场预期快速重估。"
        request["items"][0]["background"] = "背" * 90
        request["items"][0]["proView"]["text"] = "正" * 80
        result = publisher.assemble_request(request, packet, NOW)
        self.assertEqual(publisher.validate_edition(result), [])

    def test_publish_latest_only_idempotence_and_overwrite_guard(self):
        request, packet = inputs()
        assemble = publisher.assemble_request
        with tempfile.TemporaryDirectory() as temp, patch.object(publisher, "assemble_request", side_effect=lambda r, p: assemble(r, p, NOW)):
            root = Path(temp); req = root / "request.json"; pkt = root / "packet.json"
            req.write_text(json.dumps(request)); pkt.write_text(json.dumps(packet))
            publisher.publish(req, root, pkt, validate_only=True)
            self.assertFalse((root / "data").exists())
            publisher.publish(req, root, pkt)
            publisher.publish(req, root, pkt)
            self.assertTrue((root / "data/polymarket-radar.json").exists())
            self.assertFalse((root / "data/polymarket-radar/archive").exists())
            self.assertFalse((root / "data/polymarket-radar/index.json").exists())
            request["items"][0]["title"] = "修订标题"; req.write_text(json.dumps(request))
            before = (root / "data/polymarket-radar.json").read_bytes()
            with self.assertRaisesRegex(ValueError, "already exists"):
                publisher.publish(req, root, pkt)
            self.assertEqual((root / "data/polymarket-radar.json").read_bytes(), before)
            publisher.publish(req, root, pkt, allow_overwrite=True)
            self.assertEqual(json.loads((root / "data/polymarket-radar.json").read_text())["items"][0]["title"], "修订标题")

    def test_nonfinite_and_boolean_numbers_are_rejected(self):
        request, packet = inputs()
        for invalid in (float("nan"), float("inf"), True, 101):
            edition = publisher.assemble_request(request, packet, NOW)
            edition["items"][0]["marketSnapshot"]["probability"] = invalid
            self.assertTrue(publisher.validate_edition(edition))


class CollectionTest(unittest.TestCase):
    def test_503_retries_at_15_and_45_seconds(self):
        with patch.object(collector.urllib.request, "urlopen", side_effect=HTTPError("url", 503, "unavailable", None, None)) as fetch, patch.object(collector.time, "sleep") as sleep:
            with self.assertRaises(HTTPError):
                collector.fetch_events(pages=1)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual([c.args[0] for c in sleep.call_args_list], [15, 45])

    def test_non_retryable_http_error_fails_immediately(self):
        with patch.object(collector.urllib.request, "urlopen", side_effect=HTTPError("url", 403, "forbidden", None, None)), patch.object(collector.time, "sleep") as sleep:
            with self.assertRaises(HTTPError): collector.fetch_events(pages=1)
            sleep.assert_not_called()

    def test_streak_requires_consecutive_days(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "latest.json"
            for previous, expected in (("2026-12-15", {"event": 3}), ("2026-12-14", {"event": 4}), ("2026-12-13", {})):
                path.write_text(json.dumps({"reportDate": previous, "items": [{"slug": "event", "streakDays": 3}]}))
                self.assertEqual(collector.load_previous_streaks(path, "2026-12-15"), expected)

    def test_candidates_sorted_by_max_swing_then_volume_and_filtered(self):
        def make_event(slug, vol24, change, title=None):
            return {
                "slug": slug,
                "title": title or f"Event {slug}",
                "volume24hr": vol24,
                "volume": vol24 * 10,
                "tags": [{"label": "Politics"}],
                "markets": [{
                    "closed": False,
                    "outcomePrices": ["0.5", "0.5"],
                    "oneDayPriceChange": change,
                    "volume24hr": vol24,
                    "groupItemTitle": "Yes",
                }],
            }

        events = [
            make_event("flat-giant", 900000, 0.01),
            make_event("tie-smaller", 60000, -0.15),
            make_event("tie-larger", 80000, 0.15),
            make_event("top-mover", 55000, -0.32),
            make_event("too-small", 25000, 0.45),
            make_event("meta-odds", 90000, 0.50, title="Candidate's nomination odds hit 5%?"),
        ]
        result = collector.build_candidates(events, {}, max_candidates=3)
        self.assertEqual([c["slug"] for c in result], ["top-mover", "tie-larger", "tie-smaller"])


if __name__ == "__main__":
    unittest.main()
