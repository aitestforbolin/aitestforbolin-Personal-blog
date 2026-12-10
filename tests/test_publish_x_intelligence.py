# 用途：验证单脚本 X 发布的来源校验、同日覆盖、一次提交和邮件不回写。
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import smtplib
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import publish_x_intelligence as publisher


def fixture():
    now = datetime(2026, 12, 10, 9, 0, tzinfo=publisher.SHANGHAI)
    packet = {
        "generatedAt": "2026-12-10T00:45:00+00:00", "listsRequested": 1,
        "executionLineage": {"requestId": "manual-123", "runId": "x-intelligence:manual-123"},
        "posts": [{"url": "https://x.com/author/status/1", "quote": {"url": "https://x.com/project/status/2"}}],
    }
    request = {
        "requestId": "manual-123", "overview": "模型开放测试，共 1 个机会。", "homeHighlights": ["模型公开测试已开放。"],
        "actionItems": [{"title": "模型测试报名", "type": "活动", "project": "模型", "detail": "注册即可参与。", "deadline": None, "sourceUrls": ["https://x.com/project/status/2"]}],
        "categories": [{"id": key, "name": name, "items": []} for key, name in publisher.CATEGORIES],
    }
    request["categories"][1]["items"] = [{"title": "模型开放测试", "summary": "注册即可参与。", "sourceUrls": ["https://x.com/author/status/1"]}]
    receipt = {"schemaVersion": 2, "requestId": "manual-123", "runId": "x-intelligence:manual-123", "result": "in_progress", "timestamps": {"startedAt": packet["generatedAt"]}, "stages": {"collection": {"status": "success"}, "validation": {"status": "success"}, "publication": {"status": "not_run"}, "notification": {"status": "not_run"}}}
    return now, request, packet, receipt


class XPublicationTests(unittest.TestCase):
    def test_metadata_and_panel_status_are_generated(self):
        now, request, packet, receipt = fixture()
        payload, status = publisher.build_publication(request, packet, receipt, now)
        self.assertEqual(payload["reportDate"], "2026-12-10")
        self.assertEqual(payload["sourcePostCount"], 1)
        self.assertEqual(payload["sourceGeneratedAt"], packet["generatedAt"])
        self.assertEqual(payload["executionLineage"]["requestId"], request["requestId"])
        self.assertEqual(status["result"], "success")
        self.assertEqual(status["stages"]["publication"]["status"], "success")
        self.assertNotIn("notification", status["stages"])
        self.assertNotIn("commitSha", status["stages"]["publication"])

    def test_all_item_sources_must_exist_in_input(self):
        for target in ("category", "opportunity"):
            now, request, packet, receipt = fixture()
            item = request["categories"][1]["items"][0] if target == "category" else request["actionItems"][0]
            item["sourceUrls"] = ["https://x.com/invented/status/999"]
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "absent from the input"):
                publisher.build_publication(request, packet, receipt, now)

    def test_missing_required_fields_rejected(self):
        now, request, packet, receipt = fixture()
        del request["actionItems"][0]["detail"]
        with self.assertRaisesRegex(ValueError, "missing detail"):
            publisher.build_publication(request, packet, receipt, now)

    def test_wrong_packet_or_failed_collection_rejected(self):
        now, request, packet, receipt = fixture()
        request["requestId"] = "other-run"
        with self.assertRaisesRegex(ValueError, "does not match"):
            publisher.build_publication(request, packet, receipt, now)
        request["requestId"] = "manual-123"
        receipt["stages"]["collection"]["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "collection did not succeed"):
            publisher.build_publication(request, packet, receipt, now)

    def test_old_packet_rejected(self):
        now, request, packet, receipt = fixture()
        packet["generatedAt"] = "2026-12-09T00:45:00+00:00"
        with self.assertRaisesRegex(ValueError, "not from today"):
            publisher.build_publication(request, packet, receipt, now)

    def test_empty_packet_does_not_allow_fabricated_items(self):
        now, request, packet, receipt = fixture()
        packet["posts"] = []
        request["actionItems"] = []
        for category in request["categories"]:
            category["items"] = []
        with self.assertRaisesRegex(ValueError, "empty input"):
            publisher.build_publication(request, packet, receipt, now)
        request["homeHighlights"] = []
        receipt["stages"]["collection"]["status"] = "empty_valid"
        payload, _ = publisher.build_publication(request, packet, receipt, now)
        self.assertEqual(payload["sourcePostCount"], 0)

    def test_same_day_overwrite_and_single_commit(self):
        now, request, packet, receipt = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            for name, value in (("x-intelligence-input.json", packet), ("x-intelligence-publish-request.json", request), ("x-intelligence-refresh-status.json", receipt), ("x-intelligence.json", {"old": True}), ("x-intelligence/archive/2026-12-10.json", {"old": True})):
                publisher.write_json(data / name, value)
            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
            git("init", "-q")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.com")
            git("add", ".")
            git("commit", "-qm", "baseline")
            publisher.publish(root, now)
            git("add", "data/x-intelligence.json", "data/x-intelligence/archive", "data/x-intelligence-refresh-status.json")
            git("commit", "-qm", "Publish X intelligence")
            self.assertEqual(git("rev-list", "--count", "HEAD"), "2")
            self.assertEqual(set(git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines()), {"data/x-intelligence.json", "data/x-intelligence/archive/2026-12-10.json", "data/x-intelligence-refresh-status.json"})
            current = data / "x-intelligence.json"
            archive = data / "x-intelligence/archive/2026-12-10.json"
            self.assertEqual(current.read_bytes(), archive.read_bytes())
            request["overview"] = "修订后的当天摘要。"
            publisher.write_json(data / "x-intelligence-publish-request.json", request)
            publisher.publish(root, now)
            self.assertEqual(publisher.read_json(archive)["overview"], request["overview"])
            self.assertFalse((data / "x-intelligence/run-receipts").exists())

    def test_invalid_sources_do_not_change_existing_files(self):
        now, request, packet, receipt = fixture()
        request["categories"][1]["items"][0]["sourceUrls"] = ["fake"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, value in (("x-intelligence-input.json", packet), ("x-intelligence-publish-request.json", request), ("x-intelligence-refresh-status.json", receipt), ("x-intelligence.json", {"old": True})):
                publisher.write_json(root / "data" / name, value)
            before = {p: p.read_bytes() for p in root.rglob("*.json")}
            with self.assertRaises(ValueError):
                publisher.publish(root, now)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*.json")})


class XEmailTests(unittest.TestCase):
    def test_success_and_failure_mail_never_write_files(self):
        now, request, packet, receipt = fixture()
        payload, _ = publisher.build_publication(request, packet, receipt, now)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            publisher.write_json(root / "data/x-intelligence.json", payload)
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            for result in ("success", "failure"):
                smtp = MagicMock()
                smtp.__enter__.return_value.send_message.return_value = {}
                with patch.dict(os.environ, {"ICLOUD_SMTP_USER": "from@icloud.com", "ICLOUD_APP_PASSWORD": "secret", "EMAIL_NOTIFY_TO": "me@example.com"}, clear=True), patch.object(publisher.smtplib, "SMTP", return_value=smtp):
                    publisher.notify(result, "https://example.com/run", root)
                message = smtp.__enter__.return_value.send_message.call_args.args[0]
                self.assertIn("已发布" if result == "success" else "失败", str(message["Subject"]))
                self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    def test_mail_errors_do_not_expose_password(self):
        smtp = MagicMock()
        smtp.__enter__.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b"private-secret")
        with patch.dict(os.environ, {"ICLOUD_SMTP_USER": "from@icloud.com", "ICLOUD_APP_PASSWORD": "private-secret", "EMAIL_NOTIFY_TO": "me@example.com"}, clear=True), patch.object(publisher.smtplib, "SMTP", return_value=smtp):
            with self.assertRaises(RuntimeError) as context:
                publisher.notify("failure", "")
        self.assertNotIn("private-secret", str(context.exception))


if __name__ == "__main__":
    unittest.main()
