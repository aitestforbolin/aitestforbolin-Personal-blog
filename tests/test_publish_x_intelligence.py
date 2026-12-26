# 用途：验证单脚本 X 发布的来源校验、完整性检查、同日覆盖与一次提交。
from datetime import datetime
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts import publish_x_intelligence as publisher


def fixture():
    now = datetime(2026, 12, 10, 9, 0, tzinfo=publisher.SHANGHAI)
    packet = {
        "generatedAt": "2026-12-10T00:45:00+00:00",
        "listsRequested": 1,
        "listsCompleted": 1,
        "stoppedForBudget": False,
        "executionLineage": {"requestId": "manual-123", "runId": "x-intelligence:manual-123"},
        "posts": [{"url": "https://x.com/author/status/1", "quote": {"url": "https://x.com/project/status/2"}}],
    }
    request = {
        "requestId": "manual-123",
        "overview": "模型开放测试，共 1 个机会。",
        "homeHighlights": ["模型公开测试已开放。"],
        "actionItems": [
            {
                "title": "模型测试报名",
                "type": "活动",
                "project": "模型",
                "detail": "注册即可参与。",
                "deadline": None,
                "sourceUrls": ["https://x.com/project/status/2"],
            }
        ],
        "categories": [{"id": key, "name": name, "items": []} for key, name in publisher.CATEGORIES],
    }
    request["categories"][1]["items"] = [
        {"title": "模型开放测试", "summary": "注册即可参与。", "sourceUrls": ["https://x.com/author/status/1"]}
    ]
    return now, request, packet


class XPublicationTests(unittest.TestCase):
    def test_metadata_is_generated(self):
        now, request, packet = fixture()
        payload = publisher.build_publication(request, packet, now)
        self.assertEqual(payload["reportDate"], "2026-12-10")
        self.assertEqual(payload["sourcePostCount"], 1)
        self.assertEqual(payload["sourceGeneratedAt"], packet["generatedAt"])
        self.assertEqual(payload["executionLineage"]["requestId"], request["requestId"])
        self.assertEqual(len(payload["categories"]), 4)

    def test_three_category_submission_still_accepted(self):
        now, request, packet = fixture()
        request["categories"] = request["categories"][:3]
        payload = publisher.build_publication(request, packet, now)
        self.assertEqual(len(payload["categories"]), 3)

    def test_all_item_sources_must_exist_in_input(self):
        for target in ("category", "opportunity"):
            now, request, packet = fixture()
            item = request["categories"][1]["items"][0] if target == "category" else request["actionItems"][0]
            item["sourceUrls"] = ["https://x.com/invented/status/999"]
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "absent from the input"):
                publisher.build_publication(request, packet, now)

    def test_missing_required_fields_rejected(self):
        now, request, packet = fixture()
        del request["actionItems"][0]["detail"]
        with self.assertRaisesRegex(ValueError, "missing detail"):
            publisher.build_publication(request, packet, now)

    def test_wrong_packet_or_incomplete_collection_rejected(self):
        now, request, packet = fixture()
        request["requestId"] = "other-run"
        with self.assertRaisesRegex(ValueError, "does not match"):
            publisher.build_publication(request, packet, now)
        request["requestId"] = "manual-123"
        packet["listsCompleted"] = 0
        with self.assertRaisesRegex(ValueError, "incomplete"):
            publisher.build_publication(request, packet, now)

    def test_old_packet_rejected(self):
        now, request, packet = fixture()
        packet["generatedAt"] = "2026-12-09T00:45:00+00:00"
        with self.assertRaisesRegex(ValueError, "not from today"):
            publisher.build_publication(request, packet, now)

    def test_empty_packet_does_not_allow_fabricated_items(self):
        now, request, packet = fixture()
        packet["posts"] = []
        request["actionItems"] = []
        for category in request["categories"]:
            category["items"] = []
        with self.assertRaisesRegex(ValueError, "empty input"):
            publisher.build_publication(request, packet, now)
        request["homeHighlights"] = []
        payload = publisher.build_publication(request, packet, now)
        self.assertEqual(payload["sourcePostCount"], 0)

    def test_same_day_overwrite_and_single_commit(self):
        now, request, packet = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            for name, value in (
                ("x-intelligence-input.json", packet),
                ("x-intelligence-publish-request.json", request),
                ("x-intelligence.json", {"old": True}),
                ("x-intelligence/archive/2026-12-10.json", {"old": True}),
            ):
                publisher.write_json(data / name, value)

            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

            git("init", "-q")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.com")
            git("add", ".")
            git("commit", "-qm", "baseline")
            publisher.publish(root, now)
            git("add", "data/x-intelligence.json", "data/x-intelligence/archive")
            git("commit", "-qm", "Publish X intelligence")
            self.assertEqual(git("rev-list", "--count", "HEAD"), "2")
            self.assertEqual(
                set(git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines()),
                {"data/x-intelligence.json", "data/x-intelligence/archive/2026-12-10.json"},
            )
            current = data / "x-intelligence.json"
            archive = data / "x-intelligence/archive/2026-12-10.json"
            self.assertEqual(current.read_bytes(), archive.read_bytes())
            request["overview"] = "修订后的当天摘要。"
            publisher.write_json(data / "x-intelligence-publish-request.json", request)
            publisher.publish(root, now)
            self.assertEqual(publisher.read_json(archive)["overview"], request["overview"])
            self.assertFalse((data / "x-intelligence-refresh-status.json").exists())

    def test_invalid_sources_do_not_change_existing_files(self):
        now, request, packet = fixture()
        request["categories"][1]["items"][0]["sourceUrls"] = ["fake"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, value in (
                ("x-intelligence-input.json", packet),
                ("x-intelligence-publish-request.json", request),
                ("x-intelligence.json", {"old": True}),
            ):
                publisher.write_json(root / "data" / name, value)
            before = {p: p.read_bytes() for p in root.rglob("*.json")}
            with self.assertRaises(ValueError):
                publisher.publish(root, now)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*.json")})


if __name__ == "__main__":
    unittest.main()
