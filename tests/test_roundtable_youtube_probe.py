# 用途：离线验证单视频提炼的失败拦截、时间戳边界与“最多一次生成请求”的行为。
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from google.genai import types
from scripts.diagnose_roundtable_youtube import VIDEO_SECONDS, VIDEO_URL, MODEL, run, validate_extraction


class YoutubeProbeTests(unittest.TestCase):
    def extraction(self):
        return {"extractStatus": "ok", "extractError": "", "outline": ["[00:10] 作者观点"],
                "evidence": [], "timestamps": ["00:10 - 开场观点"]}

    def args(self, path, **kw):
        return argparse.Namespace(video_url=VIDEO_URL, model=MODEL, output_dir=Path(path),
                                  preflight_only=kw.get("preflight", False), billing_reviewed=kw.get("reviewed", True))

    def test_timestamp_outside_video_and_failed_claims_are_rejected(self):
        value = self.extraction()
        value["timestamps"] = ["32:00 - 视频结束之后"]
        self.assertTrue(validate_extraction(value, VIDEO_SECONDS))
        value = self.extraction()
        value.update(extractStatus="failed", extractError="unavailable")
        self.assertTrue(validate_extraction(value, VIDEO_SECONDS))

    def test_missing_key_or_review_blocks_before_client_creation(self):
        for env, reviewed in [({}, True), ({"GEMINI_API_KEY": "test-only"}, False)]:
            with self.subTest(reviewed=reviewed), tempfile.TemporaryDirectory() as tmp:
                factory = MagicMock()
                with patch.dict("os.environ", env, clear=True):
                    self.assertEqual(run(self.args(tmp, reviewed=reviewed), factory), 2)
                factory.assert_not_called()
                self.assertFalse(json.loads((Path(tmp) / "report.json").read_text())["apiRequestIssued"])

    def test_preflight_makes_zero_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory = MagicMock()
            self.assertEqual(run(self.args(tmp, preflight=True, reviewed=False), factory), 0)
            factory.assert_not_called()

    def test_success_issues_one_call_and_keeps_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory = MagicMock()
            factory.return_value.__enter__.return_value.models.generate_content.return_value = types.GenerateContentResponse(
                candidates=[types.Candidate(finish_reason="STOP", content=types.Content(parts=[
                    types.Part.from_text(text=json.dumps(self.extraction(), ensure_ascii=False))]))],
                usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=100,
                    candidates_token_count=20, total_token_count=120), model_version=MODEL)
            with patch.dict("os.environ", {"GEMINI_API_KEY": "test-only"}, clear=True):
                self.assertEqual(run(self.args(tmp), factory), 0)
            factory.return_value.__enter__.return_value.models.generate_content.assert_called_once()
            self.assertEqual(factory.call_args.kwargs["http_options"].retry_options.attempts, 1)
            call = factory.return_value.__enter__.return_value.models.generate_content.call_args
            self.assertFalse(call.kwargs["config"].automatic_continuation)
            report = json.loads((Path(tmp) / "report.json").read_text())
            self.assertEqual(report["usageMetadata"]["prompt_token_count"], 100)
            self.assertIsNone(report["billing"]["actualCharge"])

    def test_request_error_is_not_retried_or_leaked(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory = MagicMock()
            factory.return_value.__enter__.return_value.models.generate_content.side_effect = RuntimeError("secret-must-not-leak")
            with patch.dict("os.environ", {"GEMINI_API_KEY": "secret-must-not-leak"}, clear=True):
                self.assertEqual(run(self.args(tmp), factory), 1)
            factory.return_value.__enter__.return_value.models.generate_content.assert_called_once()
            self.assertNotIn("secret-must-not-leak", (Path(tmp) / "report.json").read_text())


if __name__ == "__main__":
    unittest.main()
