# 用途：仅离线检查采集入口、JSON结构和抓取失败标记，不调用模型或合成音频。
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_roundtable_packet as packet
from publish_roundtable_episode import validate_publish_request


class RoundtableSmokeTests(unittest.TestCase):
    def run_collector(self, rss, videos, rss_errors=(), youtube_errors=()):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "sources.json").write_text(
                json.dumps({"upstreamRssFeeds": [], "seedYoutubeChannels": []}),
                encoding="utf-8",
            )
            extraction = {
                "extractStatus": "ok", "extractError": "",
                "outline": ["[00:00] 作者观点"], "evidence": [],
                "timestamps": ["00:00 - 作者观点"],
            }
            with patch.multiple(
                packet, SOURCES_PATH=root / "sources.json",
                LEDGER_PATH=root / "ledger.json", PACKET_PATH=root / "packet.json",
                CACHE_PATH=root / "cache.json",
            ), patch.object(
                packet, "collect_feeds",
                side_effect=[(rss, list(rss_errors)), (videos, list(youtube_errors))],
            ), patch.object(
                packet, "filter_youtube", side_effect=lambda items, key: items,
            ), patch.object(
                packet, "enrich_rss", side_effect=lambda item: item.update(contentExcerpt="正文"),
            ), patch.object(
                packet.YoutubeExtractor, "extract", return_value=extraction,
            ), patch.object(
                packet, "fetch_bytes", side_effect=AssertionError("Smoke checks must stay offline"),
            ), patch.object(
                sys, "argv", ["build_roundtable_packet.py"],
            ), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(packet.main(), 0)
            result = json.loads((root / "packet.json").read_text(encoding="utf-8"))
            for name in ("cache.json", "ledger.json"):
                self.assertIsInstance(json.loads((root / name).read_text(encoding="utf-8")), dict)
            return result

    @staticmethod
    def rss():
        return [{"fingerprint": "rss", "sourceType": "upstream_rss",
                 "sourceName": "RSS", "url": "https://example.org/news", "summary": "摘要"}]

    def test_collector_cli_runs(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/build_roundtable_packet.py"), "--help"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--max-yt-gemini", result.stdout)

    def test_packet_json_and_daily_publish_contract(self):
        videos = [{"fingerprint": "yt", "sourceType": "seed_youtube", "sourceName": "YouTube"}]
        result = self.run_collector(self.rss(), videos)
        self.assertEqual(result["schemaVersion"], 2)
        self.assertEqual(result["slot"], "daily")
        self.assertEqual(result["episodeId"], result["date"] + "-daily")
        self.assertTrue(packet.stamp(result["generatedAt"]))
        self.assertEqual(result["stats"]["freshCandidateCount"], len(result["candidates"]))
        self.assertEqual(result["stats"]["youtubeStatuses"]["ok"], 1)
        self.assertFalse(result["stats"]["collectionIncomplete"])
        self.assertEqual(result["stats"]["incompleteReason"], "")
        self.assertEqual(result["candidates"][0]["sourceType"], "seed_youtube")
        self.assertEqual(result["candidates"][1]["contentExcerpt"], "正文")
        request = {
            "schemaVersion": 1, "episodeId": result["episodeId"], "date": result["date"],
            "slot": "daily", "title": "冒烟样本",
            "dialogue": [{"speaker": speaker, "text": "离线样本"} for speaker in "ABCABC"],
        }
        self.assertEqual(validate_publish_request(request, {speaker: {} for speaker in "ABC"}), [])

    def test_failed_or_empty_collection_is_incomplete(self):
        cases = [
            ([], ["rss: TimeoutError"], ["yt: TimeoutError"], ["RSS", "YouTube", "未采集到可用素材"]),
            ([], [], [], ["未采集到可用素材"]),
            (self.rss(), ["rss: TimeoutError"], [], ["RSS"]),
            (self.rss(), [], ["yt: TimeoutError"], ["YouTube"]),
        ]
        for rss, rss_errors, yt_errors, expected in cases:
            with self.subTest(expected=expected):
                result = self.run_collector(rss, [], rss_errors, yt_errors)
                self.assertTrue(result["stats"]["collectionIncomplete"])
                for reason in expected:
                    self.assertIn(reason, result["stats"]["incompleteReason"])
                self.assertEqual(result["stats"]["rssErrors"], rss_errors)
                self.assertEqual(result["stats"]["youtubeErrors"], yt_errors)


if __name__ == "__main__":
    unittest.main()
