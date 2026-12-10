# 用途：离线验证切片边界、绝对时间戳、部分失败合并及65秒限速与请求次数。
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from google.genai import types
from scripts.diagnose_roundtable_youtube import VIDEO_URL, MODEL
from scripts.diagnose_roundtable_youtube_slices import build_slice_request, plan_segments, validate_slice, merge_segments, run


def extracted(seconds=10):
    stamp = f"{seconds // 60:02d}:{seconds % 60:02d}"
    return {"extractStatus": "ok", "extractError": "", "outline": [f"[{stamp}] 受访者认为搬家未能缓解不安全感"],
            "evidence": [], "timestamps": [f"{stamp} - 搬家仍未恢复安全感"]}


def response(seconds):
    return types.GenerateContentResponse(candidates=[types.Candidate(finish_reason="STOP", content=types.Content(parts=[
        types.Part.from_text(text=json.dumps(extracted(seconds), ensure_ascii=False))]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=100, candidates_token_count=10,
            total_token_count=110), model_version=MODEL)


class SliceProbeTests(unittest.TestCase):
    def args(self, path, **kw):
        return argparse.Namespace(video_url=VIDEO_URL, model=MODEL, segment_seconds=960, interval_seconds=65,
            output_dir=Path(path), preflight_only=kw.get("preflight", False),
            billing_reviewed=kw.get("reviewed", True), segment_index=kw.get("index"))

    def test_partition_keeps_tail_without_gaps_or_overlap(self):
        self.assertEqual(plan_segments(1892), [(0, 960), (960, 1892)])
        self.assertEqual(plan_segments(1800), [(0, 1800)])
        self.assertEqual(plan_segments(7200, 1800), [(0, 1800), (1800, 3600), (3600, 5400), (5400, 7200)])

    def test_request_sends_real_offsets_and_disables_hidden_requests(self):
        http, contents, config = build_slice_request(types, 960, 1892)
        self.assertEqual(contents[0].parts[0].video_metadata.start_offset, "960s")
        self.assertEqual(contents[0].parts[0].video_metadata.end_offset, "1892s")
        self.assertIn("16:00", contents[0].parts[1].text)
        self.assertFalse(config.automatic_continuation)
        self.assertTrue(config.automatic_function_calling.disable)
        self.assertEqual(http.retry_options.attempts, 1)

    def test_segment_relative_or_out_of_window_timestamps_are_rejected(self):
        self.assertTrue(validate_slice(extracted(20), 960, 1892))
        self.assertFalse(validate_slice(extracted(1000), 960, 1892))
        value = extracted(1000)
        value["outline"] = ["[03:00] 片段外的观点"]
        self.assertTrue(validate_slice(value, 960, 1892))

    def test_missing_slice_preserves_partial_result(self):
        good = {"index": 0, "usable": True, "extraction": extracted()}
        merged = merge_segments([good, {"index": 1, "usable": False}], 2)
        self.assertEqual(merged["extractStatus"], "partial")
        self.assertEqual(merged["outline"], good["extraction"]["outline"])
        self.assertEqual(merge_segments([], 2)["extractStatus"], "failed")

    def test_two_requests_wait_once_and_keep_actual_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory, sleeper = MagicMock(), MagicMock()
            client = factory.return_value.__enter__.return_value
            client.models.generate_content.side_effect = [response(10), response(1000)]
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-only"}, clear=True):
                self.assertEqual(run(self.args(tmp), factory, sleeper), 0)
            self.assertEqual(client.models.generate_content.call_count, 2)
            sleeper.assert_called_once_with(65)
            report = json.loads((Path(tmp) / "report.json").read_text())
            self.assertEqual(report["generationRequestsIssued"], 2)
            self.assertEqual(report["totals"]["prompt_token_count"], 200)
            self.assertEqual(json.loads((Path(tmp) / "extraction.json").read_text())["extractStatus"], "ok")

    def test_api_error_stops_without_retry_or_secret_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory, sleeper = MagicMock(), MagicMock()
            client = factory.return_value.__enter__.return_value
            client.models.generate_content.side_effect = RuntimeError("secret-not-for-logs")
            with patch.dict("os.environ", {"GEMINI_API_KEY": "secret-not-for-logs"}, clear=True):
                self.assertEqual(run(self.args(tmp), factory, sleeper), 1)
            client.models.generate_content.assert_called_once()
            sleeper.assert_not_called()
            self.assertNotIn("secret-not-for-logs", (Path(tmp) / "report.json").read_text())

    def test_preflight_and_missing_key_make_zero_requests(self):
        for preflight in [True, False]:
            with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {}, clear=True):
                factory = MagicMock()
                self.assertEqual(run(self.args(tmp, preflight=preflight), factory), 0 if preflight else 2)
                factory.assert_not_called()

    def test_mandarin_fixture_uses_its_own_duration_and_opinion_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = self.args(tmp, preflight=True)
            args.fixture, args.video_url, args.segment_seconds = "mandarin_commentary", None, 1200
            self.assertEqual(run(args, MagicMock()), 0)
            report = json.loads((Path(tmp) / "report.json").read_text())
            self.assertEqual(report["videoDurationSeconds"], 1923)
            self.assertEqual(report["plannedWindows"], [[0, 1200], [1200, 1923]])
            self.assertEqual(report["sourceRole"], "opinion_only")


if __name__ == "__main__":
    unittest.main()
