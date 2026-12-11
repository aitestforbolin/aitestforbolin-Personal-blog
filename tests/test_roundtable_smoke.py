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
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_roundtable_packet as packet
import roundtable_youtube as youtube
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

    def test_publish_rejects_consecutive_speakers_even_across_sections(self):
        request = {
            "schemaVersion": 1, "episodeId": "2026-12-11-daily", "date": "2026-12-11",
            "slot": "daily", "title": "冒烟样本",
        }
        cast = {speaker: {} for speaker in "ABC"}
        for sequence, bad_index in (("ABABAC", None), ("ABBACB", 2), ("ABCCAB", 3)):
            with self.subTest(sequence=sequence):
                request["dialogue"] = [
                    {"speaker": speaker, "text": "离线样本", "section": "第一幕" if i < 3 else "第二幕"}
                    for i, speaker in enumerate(sequence)
                ]
                errors = validate_publish_request(request, cast)
                if bad_index is None:
                    self.assertEqual(errors, [])
                else:
                    self.assertEqual(len(errors), 1)
                    self.assertIn(f"turn[{bad_index}] consecutive speaker", errors[0])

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


class YoutubeTimestampTests(unittest.TestCase):
    @staticmethod
    def value():
        return {"extractStatus": "ok", "extractError": "",
                "outline": ["[05:25] 作者认为需求不足"],
                "evidence": ["【作者引用，未独立核实】行业报告"],
                "timestamps": ["05:25 - 需求不足"]}

    @staticmethod
    def item(duration=1800):
        return {"fingerprint": "video", "url": "https://www.youtube.com/watch?v=EF5lhbIMhGs",
                "metadataState": "ready", "durationSeconds": duration,
                "liveStreamingDetails": {"actualEndTime": "2026-12-11T08:00:00Z"}}

    @staticmethod
    def sdk():
        # 注入最小 SDK 外壳，仅验证调用边界；离线检查不能安装依赖或访问 API。
        class VideoMetadata:
            model_fields = {"content_layers": None}

            def __init__(self, **kwargs):
                pass

        genai = SimpleNamespace(types=SimpleNamespace(VideoMetadata=VideoMetadata))
        return {"google": SimpleNamespace(genai=genai), "google.genai": genai}

    def test_common_timestamp_formats_and_unlocated_text(self):
        value = self.value()
        value["outline"] = ["1:05 作者观点", "【01：02：03】 小时格式"]
        value["evidence"] += ["[99:00] 超出片段", "[00:99] 非法秒数"]
        value["timestamps"] = ["[01:05] — 具体判断"]
        normalized, warnings = youtube.normalize_timestamps(value, 0, 4000)
        self.assertEqual(normalized["outline"], ["[01:05] 作者观点", "[62:03] 小时格式"])
        self.assertEqual(normalized["timestamps"], ["01:05 - 具体判断"])
        for original, retained in zip(value["evidence"], normalized["evidence"]):
            self.assertEqual(retained, youtube.UNTIMED + " " + original)
        self.assertTrue(warnings)
        self.assertTrue(youtube.validate(normalized, 0, 4000))
        self.assertEqual(youtube.normalize_timestamps(normalized, 0, 4000)[0], normalized)
        value["timestamps"] = []
        self.assertTrue(youtube.validate(youtube.normalize_timestamps(value, 0, 4000)[0], 0, 4000))

    def test_fresh_extraction_retains_content_without_paid_format_retry(self):
        from unittest.mock import Mock
        value = self.value()
        generate = Mock(return_value=(value, {"prompt_token_count": 2000,
                        "candidates_token_count": 100, "total_token_count": 2100,
                        "service_tier": "flex"}, {"finishReasons": ["STOP"]}))
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, self.sdk()), contextlib.redirect_stdout(io.StringIO()):
            extractor = youtube.YoutubeExtractor(Path(folder) / "cache.json", packet.stamp("2026-12-11T16:00:00+08:00"),
                                                "unused", generate=generate)
            result = extractor.extract(self.item())
            self.assertEqual(result["extractStatus"], "ok")
            self.assertEqual(result["outline"], value["outline"])
            self.assertIn("行业报告", result["evidence"][0])
            self.assertTrue(result["timestampWarnings"])
            self.assertEqual(extractor.entries["video"]["calls"][0]["rawExtraction"], value)
            self.assertEqual(generate.call_count, 1)
            self.assertEqual(extractor.extract(self.item())["evidence"], result["evidence"])
            self.assertEqual(generate.call_count, 1)

    def test_failed_timestamp_cache_recovered_without_new_usage(self):
        from unittest.mock import Mock
        raw = self.value()
        cached = {"model": youtube.MODEL, "promptVersion": youtube.PROMPT_VERSION,
                  "durationSeconds": 1800, "cachedAt": "2026-12-11T16:00:00+08:00",
                  **youtube.empty("failed", "时间戳校验失败"), "total_token_count": 2100,
                  "calls": [{"start": 0, "end": 1800, "finishReasons": ["STOP"],
                             "validationErrors": ["evidence[0] has no valid timestamp prefix"],
                             "rawExtraction": raw}]}
        usage = {"2026-12-11": {"videoFingerprints": ["video"], "requestsIssued": 1,
                                "promptTokens": 2000, "outputTokens": 100, "total_token_count": 2100}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cache.json"
            youtube.save_json(path, {"entries": {"video": cached}, "dailyUsage": usage})
            generate = Mock(side_effect=AssertionError("No paid retry for recoverable content"))
            extractor = youtube.YoutubeExtractor(path, packet.stamp("2026-12-11T16:00:00+08:00"), "", generate=generate)
            result = extractor.extract(self.item())
            self.assertEqual(result["extractStatus"], "ok")
            self.assertTrue(result["cacheHit"])
            self.assertTrue(result["recoveredFromTimestampError"])
            self.assertEqual(len(result["evidence"]), 1)
            self.assertEqual(extractor.daily_usage, usage)
            self.assertEqual(extractor.stats["apiCalls"], 0)
            self.assertEqual(json.loads(path.read_text())["entries"]["video"]["extractStatus"], "ok")
            self.assertEqual(extractor.extract(self.item())["evidence"], result["evidence"])
            generate.assert_not_called()

    def test_structural_errors_and_incomplete_segments_still_fail(self):
        for field_value in (None, [1], [""], ["   "]):
            value = self.value()
            value["evidence"] = field_value
            self.assertFalse(youtube.validate(youtube.normalize_timestamps(value, 0, 1800)[0], 0, 1800))
        value = youtube.empty("failed", "只能提取部分观点")
        self.assertEqual(youtube.normalize_timestamps(value, 0, 1800)[0]["extractStatus"], "failed")
        with tempfile.TemporaryDirectory() as folder:
            extractor = youtube.YoutubeExtractor(Path(folder) / "cache.json", packet.stamp("2026-12-11T16:00:00+08:00"), "")
            cached = {"extractStatus": "failed", "calls": [{"start": 0, "end": 5000,
                      "finishReasons": ["STOP"], "validationErrors": ["evidence[0] has no valid timestamp prefix"],
                      "rawExtraction": self.value()}]}
            original = json.dumps(cached)
            self.assertFalse(extractor.recover_timestamp_cache(cached, 10000))
            self.assertEqual(json.dumps(cached), original)

    def test_503_waits_and_standard_fallback(self):
        from unittest.mock import Mock

        class ServerError(Exception):
            code = 503

        generate = Mock(side_effect=[ServerError(), ServerError(),
            (self.value(), {"prompt_token_count": 2000, "candidates_token_count": 100,
                           "total_token_count": 2100, "service_tier": "standard"}, {"finishReasons": ["STOP"]})])
        sleeper = Mock()
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, self.sdk()), contextlib.redirect_stdout(io.StringIO()):
            extractor = youtube.YoutubeExtractor(Path(folder) / "cache.json", packet.stamp("2026-12-11T16:00:00+08:00"),
                                                "unused", generate=generate, sleeper=sleeper)
            self.assertEqual(extractor.extract(self.item())["extractStatus"], "ok")
            self.assertEqual([call.args[0] for call in sleeper.call_args_list], [15, 30])
            self.assertEqual([call.kwargs["tier"] for call in generate.call_args_list], ["flex", "flex", "standard"])


if __name__ == "__main__":
    unittest.main()

