# 用途：验证精简 X 写作请求的校验、实际发布、通知与回执隔离，并回归 Web3 发布路径。
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import smtplib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import finalize_x_intelligence as finalizer
from scripts.execution_receipt import lineage_for_payload, new_receipt, set_collection, set_validation
from scripts.x_intelligence_publication import CATEGORIES, SHANGHAI, prepare_x_request

ROOT = Path(__file__).resolve().parents[1]


def fixture(empty=False):
    now = datetime.now(SHANGHAI).replace(microsecond=0)
    started = (now - timedelta(seconds=30)).isoformat()
    completed = (now - timedelta(seconds=20)).isoformat()
    context = {"requestId": "manual-123", "runId": "x-intelligence:manual-123", "triggerSha": "a" * 40, "triggerType": "workflow_dispatch", "githubRunId": 123}
    receipt = new_receipt("x-intelligence", context, started)
    posts = [] if empty else [{"url": "https://x.com/example/status/123", "text": "Example released a model", "quote": {"url": "https://x.com/quoted/status/456", "text": "Beta open"}}]
    set_collection(receipt, "empty_valid" if empty else "success", source_checked_at=completed, source_updated_at=None if empty else started, completed_at=completed)
    set_validation(receipt, "success", completed_at=completed)
    packet = {"schemaVersion": 1, "generatedAt": started, "posts": posts, "stats": {"uniqueTweetsInWindow": len(posts)}, "listsRequested": 1, "listsCompleted": 1, "stoppedForBudget": False, "executionLineage": lineage_for_payload(receipt)}
    request = {"requestId": "manual-123", "overview": "今天没有可参与机会。", "homeHighlights": [] if empty else ["Example 发布新模型。"], "actionItems": [], "categories": [{"id": key, "name": name, "items": []} for key, name in CATEGORIES]}
    if not empty:
        request["categories"][1]["items"] = [{"title": "Example 发布新模型", "summary": "Example 公布新模型。", "sourceUrls": [posts[0]["url"]]}]
    return now, packet, receipt, request


class XWritingValidationTests(unittest.TestCase):
    def test_metadata_is_built_from_packet_and_receipt(self):
        now, packet, receipt, request = fixture()
        result = prepare_x_request(request, receipt, packet, now)
        payload = result["payload"]
        self.assertEqual(payload["schemaVersion"], 2)
        self.assertEqual(payload["sourcePostCount"], 1)
        self.assertEqual(payload["sourceListCount"], 1)
        self.assertEqual(payload["sourceGeneratedAt"], packet["generatedAt"])
        self.assertEqual(payload["executionLineage"]["triggerSha"], "a" * 40)
        self.assertIsNone(payload["executionLineage"]["scheduledAt"])
        self.assertEqual(result["publicationDate"], now.date().isoformat())
        self.assertEqual(set(request), {"requestId", "overview", "homeHighlights", "actionItems", "categories"})

    def test_empty_valid_packet_produces_empty_report(self):
        now, packet, receipt, request = fixture(empty=True)
        self.assertEqual(prepare_x_request(request, receipt, packet, now)["payload"]["sourcePostCount"], 0)
        request["homeHighlights"] = ["虚构信息"]
        with self.assertRaisesRegex(ValueError, "empty packet"):
            prepare_x_request(request, receipt, packet, now)

    def test_stale_and_future_packets_are_rejected(self):
        now, packet, receipt, request = fixture()
        for delta in (timedelta(hours=-7), timedelta(days=-1), timedelta(minutes=10)):
            with self.subTest(delta=delta):
                packet["generatedAt"] = (now + delta).isoformat()
                with self.assertRaises(ValueError):
                    prepare_x_request(request, receipt, packet, now)

    def test_utc_previous_day_is_valid_in_shanghai(self):
        now, packet, receipt, request = fixture()
        now = now.replace(hour=8, minute=0, second=0)
        generated = (now - timedelta(minutes=15)).isoformat()
        packet["generatedAt"] = generated
        for field in ("startedAt", "sourceCheckedAt", "sourceUpdatedAt", "completedAt"):
            packet["executionLineage"][field] = generated
            receipt["timestamps"][field] = generated
        packet["generatedAt"] = (now - timedelta(minutes=15)).astimezone(timezone.utc).isoformat()
        self.assertEqual(prepare_x_request(request, receipt, packet, now)["payload"]["reportDate"], now.date().isoformat())

    def test_all_lineage_fields_must_match(self):
        for field in ("requestId", "runId", "triggerSha", "githubRunId", "scheduledAt", "startedAt", "sourceCheckedAt", "sourceUpdatedAt", "completedAt"):
            now, packet, receipt, request = fixture()
            with self.subTest(field=field):
                packet["executionLineage"][field] = "other"
                with self.assertRaisesRegex(ValueError, "lineage mismatch"):
                    prepare_x_request(request, receipt, packet, now)

    def test_failed_incomplete_and_budget_stopped_inputs_are_rejected(self):
        for mode in ("failed", "incomplete", "budget", "count", "published"):
            now, packet, receipt, request = fixture()
            if mode == "failed":
                receipt["stages"]["collection"]["status"] = "fetch_failed"
            elif mode == "incomplete":
                packet["listsCompleted"] = 0
            elif mode == "budget":
                packet["stoppedForBudget"] = True
            elif mode == "count":
                packet["stats"]["uniqueTweetsInWindow"] = 999
            else:
                receipt["stages"]["publication"]["status"] = "success"
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                prepare_x_request(request, receipt, packet, now)

    def test_fabricated_links_rejected_and_nested_quote_links_accepted(self):
        now, packet, receipt, request = fixture()
        item = request["categories"][1]["items"][0]
        item["sourceUrls"] = [packet["posts"][0]["quote"]["url"]]
        prepare_x_request(request, receipt, packet, now)
        item["sourceUrls"] = ["https://x.com/fake/status/999"]
        with self.assertRaisesRegex(ValueError, "not in input"):
            prepare_x_request(request, receipt, packet, now)

    def test_category_order_and_limits_are_enforced(self):
        now, packet, receipt, request = fixture()
        request["categories"].reverse()
        with self.assertRaisesRegex(ValueError, "category order"):
            prepare_x_request(request, receipt, packet, now)
        request["categories"].reverse()
        request["categories"][1]["items"][0]["summary"] = "字" * 121
        with self.assertRaisesRegex(ValueError, "exceeds"):
            prepare_x_request(request, receipt, packet, now)

    def test_legacy_or_extra_metadata_cannot_override_source(self):
        now, packet, receipt, request = fixture()
        request["sourcePostCount"] = 999
        with self.assertRaisesRegex(ValueError, "request fields"):
            prepare_x_request(request, receipt, packet, now)


class XPublicationIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.previous = Path.cwd()
        os.chdir(self.root)
        (self.root / "scripts").mkdir()
        (self.root / "data").mkdir()
        for name in ("publish_intelligence_request.py", "execution_receipt.py", "x_intelligence_publication.py"):
            shutil.copyfile(ROOT / "scripts" / name, self.root / "scripts" / name)
        self.now, self.packet, self.receipt, self.request = fixture()
        self.date = self.now.date().isoformat()
        self.write("data/x-intelligence-input.json", self.packet)
        self.write("data/x-intelligence-refresh-status.json", self.receipt)
        self.write("data/x-intelligence-publish-request.json", self.request)
        for args in (("init", "-q"), ("config", "user.name", "Test"), ("config", "user.email", "test@example.com"), ("add", "."), ("commit", "-qm", "fixture")):
            self.git(*args)

    def tearDown(self):
        os.chdir(self.previous)
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def publish(self, kind="x"):
        return subprocess.run([sys.executable, "scripts/publish_intelligence_request.py", "--kind", kind], capture_output=True, text=True)

    def test_real_git_publication_and_terminal_receipt(self):
        run = self.publish()
        self.assertEqual(run.returncode, 0, run.stderr)
        current = Path("data/x-intelligence.json")
        archive = Path(f"data/x-intelligence/archive/{self.date}.json")
        self.assertEqual(current.read_bytes(), archive.read_bytes())
        receipt = finalizer.load(finalizer.RECEIPT)
        self.assertEqual(self.git("rev-parse", "HEAD^"), receipt["stages"]["publication"]["commitSha"])
        with patch.object(finalizer, "send_notification", return_value={"status": "success", "messageId": "<test>"}) as send:
            result = finalizer.prepare_terminal(self.request, True, "https://example.com/run")
            send.assert_called_once()
        finalizer.apply_terminal(result)
        self.assertEqual(finalizer.load(finalizer.RECEIPT)["result"], "success")
        self.assertEqual(finalizer.load(finalizer.RECEIPT), finalizer.load(Path(f"data/x-intelligence/run-receipts/{self.date}--manual-123.json")))
        with patch.object(finalizer, "send_notification") as send:
            self.assertIsNone(finalizer.prepare_terminal(self.request, True, ""))
            send.assert_not_called()

    def test_duplicate_publication_is_noop(self):
        self.assertEqual(self.publish().returncode, 0)
        head = self.git("rev-parse", "HEAD")
        self.assertIn("already_published=", self.publish().stdout)
        self.assertEqual(head, self.git("rev-parse", "HEAD"))
        other = deepcopy(self.request)
        other["requestId"] = "manual-other"
        with patch.object(finalizer, "send_notification") as send:
            self.assertIsNone(finalizer.prepare_terminal(other, True, ""))
            send.assert_not_called()

    def test_invalid_request_preserves_previous_report(self):
        self.write("data/x-intelligence.json", {"old": True})
        self.request["categories"][1]["items"][0]["sourceUrls"] = ["https://x.com/fake/status/999"]
        self.write("data/x-intelligence-publish-request.json", self.request)
        self.assertNotEqual(self.publish().returncode, 0)
        self.assertEqual(finalizer.load(Path("data/x-intelligence.json")), {"old": True})
        self.assertFalse(Path(f"data/x-intelligence/archive/{self.date}.json").exists())

    def test_missing_mail_credentials_records_degraded_without_rollback(self):
        self.assertEqual(self.publish().returncode, 0)
        with patch.dict(os.environ, {}, clear=True):
            result = finalizer.prepare_terminal(self.request, True, "")
        finalizer.apply_terminal(result)
        self.assertEqual(finalizer.load(finalizer.RECEIPT)["result"], "degraded")
        self.assertEqual(finalizer.load(Path("data/x-intelligence.json"))["status"], "success")

    def test_new_collection_receipt_survives_notification_save(self):
        self.assertEqual(self.publish().returncode, 0)
        with patch.object(finalizer, "send_notification", return_value={"status": "success"}):
            result = finalizer.prepare_terminal(self.request, True, "")
        newer = deepcopy(self.receipt)
        newer.update(requestId="manual-456", runId="x-intelligence:manual-456")
        self.write("data/x-intelligence-refresh-status.json", newer)
        finalizer.apply_terminal(result)
        self.assertEqual(finalizer.load(finalizer.RECEIPT), newer)
        self.assertEqual(finalizer.load(Path(f"data/x-intelligence/run-receipts/{self.date}--manual-123.json"))["result"], "success")

    def test_readback_detects_tampering(self):
        self.assertEqual(self.publish().returncode, 0)
        self.write("data/x-intelligence.json", {"tampered": True})
        with patch.object(finalizer, "send_notification") as send:
            with self.assertRaisesRegex(ValueError, "current and archive differ"):
                finalizer.prepare_terminal(self.request, True, "")
            send.assert_not_called()

    def test_failed_publication_sends_failure_and_finalizes(self):
        with patch.object(finalizer, "send_notification", return_value={"status": "success"}) as send:
            result = finalizer.prepare_terminal(self.request, False, "https://example.com/run")
            self.assertIsNone(send.call_args.args[0])
        finalizer.apply_terminal(result)
        self.assertEqual(finalizer.load(finalizer.RECEIPT)["result"], "failed")
        self.assertEqual(finalizer.load(finalizer.RECEIPT)["stages"]["publication"]["status"], "failed")

    def test_corrected_writing_can_retry_after_publication_failure(self):
        with patch.object(finalizer, "send_notification", return_value={"status": "success"}):
            result = finalizer.prepare_terminal(self.request, False, "")
        finalizer.apply_terminal(result)
        self.assertEqual(self.publish().returncode, 0)
        receipt = finalizer.load(finalizer.RECEIPT)
        self.assertEqual(receipt["stages"]["notification"]["status"], "not_run")
        with patch.object(finalizer, "send_notification", return_value={"status": "success"}) as send:
            result = finalizer.prepare_terminal(self.request, True, "")
            self.assertIsNotNone(send.call_args.args[0])
        finalizer.apply_terminal(result)
        self.assertEqual(finalizer.load(finalizer.RECEIPT)["result"], "success")

    def test_web3_legacy_request_still_publishes(self):
        receipt = deepcopy(self.receipt)
        receipt["stages"]["collection"]["status"] = "unchanged"
        self.write("data/crypto-fundraising-refresh-status.json", receipt)
        payload = {"runDate": self.date, "status": "success", "counts": {"new": 0}, "executionLineage": {"requestId": "manual-123", "triggerSha": "a" * 40}, "executionStatus": {"publication": "not_run"}}
        self.write("data/web3-daily-triage-publish-request.json", {"requestId": "manual-123", "triggerSha": "a" * 40, "publicationDate": self.date, "publishedAt": self.now.isoformat(), "payload": payload})
        self.assertEqual(self.publish("web3").returncode, 0)
        self.assertEqual(finalizer.load(Path("data/web3-daily-triage.json"))["status"], "unchanged")


class XNotificationTests(unittest.TestCase):
    def test_smtp_uses_existing_icloud_secrets(self):
        smtp = MagicMock()
        smtp.__enter__.return_value.send_message.return_value = {}
        with patch.dict(os.environ, {"ICLOUD_SMTP_USER": "sender@icloud.com", "ICLOUD_APP_PASSWORD": "secret", "EMAIL_NOTIFY_TO": "me@example.com"}, clear=True), patch.object(finalizer.smtplib, "SMTP", return_value=smtp):
            result = finalizer.send_notification(None, "2026-12-10", "https://example.com/run", "发布失败")
        self.assertEqual(result["status"], "success")
        smtp.__enter__.return_value.login.assert_called_once_with("sender@icloud.com", "secret")
        message = smtp.__enter__.return_value.send_message.call_args.args[0]
        self.assertIn("未更新", str(message["Subject"]))
        self.assertEqual(str(message["To"]), "me@example.com")

    def test_smtp_error_does_not_expose_secrets(self):
        smtp = MagicMock()
        smtp.__enter__.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"private-secret")
        with patch.dict(os.environ, {"ICLOUD_SMTP_USER": "sender@icloud.com", "ICLOUD_APP_PASSWORD": "secret", "EMAIL_NOTIFY_TO": "me@example.com"}, clear=True), patch.object(finalizer.smtplib, "SMTP", return_value=smtp):
            result = finalizer.send_notification(None, "2026-12-10", "", "failed")
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("private-secret", result["reason"])


if __name__ == "__main__":
    unittest.main()
