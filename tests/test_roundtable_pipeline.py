# 用途：验证圆桌播客的素材去重、早晚时段排序、发布请求及 RSS 生成。
import json
from pathlib import Path
import tempfile
import unittest

from scripts.build_roundtable_packet import (
    filter_and_rank_candidates,
    item_fingerprint,
    prune_ledger,
)
from scripts.publish_roundtable_episode import (
    build_rss_xml,
    compute_chapters,
    validate_publish_request,
)
from datetime import datetime
from zoneinfo import ZoneInfo


class RoundtablePipelineTests(unittest.TestCase):
    def test_dedup_filters_seen_fingerprints_and_prioritizes_slot(self):
        fp_old = item_fingerprint("https://example.com/old", "Old Story")
        fp_new_m = item_fingerprint("https://example.com/m", "Overnight Fed Hearing")
        fp_new_e = item_fingerprint("https://example.com/e", "Asia Market Close")

        ledger = {
            "seenItems": [{"fingerprint": fp_old, "seenAt": "2026-12-08T06:00:00+08:00"}],
            "coveredTopics": [],
        }
        raw = [
            {"fingerprint": fp_old, "titleHash": "h1", "slotAffinity": "morning", "sourceType": "upstream_rss", "title": "Old Story"},
            {"fingerprint": fp_new_e, "titleHash": "h2", "slotAffinity": "evening", "sourceType": "upstream_rss", "title": "Asia Market Close"},
            {"fingerprint": fp_new_m, "titleHash": "h3", "slotAffinity": "morning", "sourceType": "seed_youtube", "title": "Overnight Fed Hearing"},
        ]
        ranked = filter_and_rank_candidates(raw, ledger, slot="morning")
        self.assertEqual(len(ranked), 2)
        self.assertEqual(ranked[0]["fingerprint"], fp_new_m)
        self.assertEqual(ranked[1]["fingerprint"], fp_new_e)

    def test_validate_publish_request_and_rss_generation(self):
        root = Path(__file__).resolve().parents[1]
        cfg = json.loads((root / "data" / "roundtable" / "sources.json").read_text(encoding="utf-8"))
        req = {
            "schemaVersion": 1,
            "episodeId": "2026-12-08-morning",
            "date": "2026-12-08",
            "slot": "morning",
            "title": "测试圆桌标题",
            "summary": "测试导读",
            "dialogue": [
                {"speaker": "A", "section": "开场", "text": "第一句"},
                {"speaker": "C", "section": "开场", "text": "第二句"},
                {"speaker": "B", "section": "深挖", "text": "第三句"},
                {"speaker": "A", "section": "深挖", "text": "第四句"},
                {"speaker": "C", "section": "深挖", "text": "第五句"},
                {"speaker": "B", "section": "收尾", "text": "第六句"},
            ],
        }
        self.assertEqual(validate_publish_request(req, cfg["cast"]), [])

        timed = [dict(t, start=float(i * 10)) for i, t in enumerate(req["dialogue"])]
        chaps = compute_chapters(timed)
        self.assertEqual([c["title"] for c in chaps], ["开场", "深挖", "收尾"])

        rss = build_rss_xml(
            cfg["podcast"],
            [
                {
                    "episodeId": "2026-12-08-morning",
                    "title": "测试圆桌标题",
                    "summary": "测试导读",
                    "audioUrl": "https://example.com/ep1.mp3",
                    "audioBytes": 123456,
                    "publishedAt": "2026-12-08T07:00:00+08:00",
                    "durationLabel": "29:45",
                }
            ],
        )
        self.assertIn("<enclosure url=\"https://example.com/ep1.mp3\"", rss)
        self.assertIn("2026-12-08-morning", rss)

    def test_prune_ledger_drops_expired_entries(self):
        now = datetime(2026, 12, 8, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        ledger = {
            "seenItems": [
                {"fingerprint": "expired", "seenAt": "2026-11-20T07:00:00+08:00"},
                {"fingerprint": "fresh", "seenAt": "2026-12-07T17:00:00+08:00"},
            ],
            "coveredTopics": [],
        }
        pruned = prune_ledger(ledger, now, retention_days=10)
        self.assertEqual([i["fingerprint"] for i in pruned["seenItems"]], ["fresh"])


if __name__ == "__main__":
    unittest.main()
