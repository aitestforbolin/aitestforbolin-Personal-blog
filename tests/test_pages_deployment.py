# 用途：验证唯一部署请求、按运行 ID 等待、排队设置和后台文件不触发部署。
import fnmatch
from pathlib import Path
import unittest
from unittest.mock import patch

import yaml
from scripts import deploy_pages as publisher

ROOT = Path(__file__).resolve().parents[1]
TARGET = "a" * 40
TRIGGER = "b" * 40


def run(run_id=42, status="completed", conclusion="success", request="test-one"):
    return dict(id=run_id, display_title=f"Pages / {request}", status=status,
                conclusion=conclusion, head_branch="main", head_sha=TRIGGER)


class DeploymentTests(unittest.TestCase):
    def test_dispatches_once_and_ignores_another_publishers_run(self):
        with patch.object(publisher, "api", side_effect=[
            {"workflow_runs": [run(41, request="other")]}, {},
            {"workflow_runs": [run(43, request="other"), run()]},
            run(status="queued", conclusion=None), run(), {"status": "ahead"},
        ]) as api, patch.object(publisher.time, "sleep"):
            self.assertEqual(publisher.deploy("o/r", "token", TARGET, "test-one"), 42)
        calls = api.call_args_list
        posts = [c for c in calls if len(c.args) > 2 and c.args[2] == "POST"]
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0].args[3]["inputs"]["commit"], TARGET)
        waited = [c.args[0] for c in calls if "/actions/runs/" in c.args[0]]
        self.assertEqual(waited, ["https://api.github.com/repos/o/r/actions/runs/42"] * 2)

    def test_existing_request_is_reused_without_another_dispatch(self):
        with patch.object(publisher, "api", side_effect=[
            {"workflow_runs": [run()]}, run(), {"status": "identical"},
        ]) as api:
            self.assertEqual(publisher.deploy("o/r", "token", TARGET, "test-one"), 42)
        self.assertTrue(all(len(c.args) == 2 for c in api.call_args_list))

    def test_lost_dispatch_response_is_reconciled_without_retrying_post(self):
        with patch.object(publisher, "api", side_effect=[
            {"workflow_runs": []}, RuntimeError("response lost"),
            {"workflow_runs": [run()]}, run(), {"status": "ahead"},
        ]) as api:
            self.assertEqual(publisher.deploy("o/r", "token", TARGET, "test-one"), 42)
        self.assertEqual(sum(len(c.args) > 2 for c in api.call_args_list), 1)

    def test_only_this_runs_failure_is_reported(self):
        for conclusion in ("failure", "cancelled", "timed_out"):
            with self.subTest(conclusion=conclusion), patch.object(publisher, "api", side_effect=[
                {"workflow_runs": [run()]}, run(conclusion=conclusion),
            ]), self.assertRaisesRegex(RuntimeError, conclusion):
                publisher.deploy("o/r", "token", TARGET, "test-one")

    def test_success_without_target_commit_is_rejected(self):
        with patch.object(publisher, "api", side_effect=[
            {"workflow_runs": [run()]}, run(), {"status": "behind"},
        ]), self.assertRaisesRegex(RuntimeError, "does not contain target"):
            publisher.deploy("o/r", "token", TARGET, "test-one")

    def test_invalid_target_or_request_does_not_call_github(self):
        for commit, request in (("short", "test-one"), (TARGET, "unsafe/request")):
            with self.subTest(commit=commit, request=request), patch.object(publisher, "api") as api:
                with self.assertRaises(ValueError):
                    publisher.deploy("o/r", "token", commit, request)
                api.assert_not_called()


class WorkflowContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # BaseLoader 保留 GitHub 的 on 键，避免 YAML 1.1 把它当布尔值。
        cls.workflow = yaml.load((ROOT / ".github/workflows/deploy-pages.yml").read_text(), Loader=yaml.BaseLoader)

    def test_queue_preserves_running_and_pending_deployments(self):
        self.assertEqual(self.workflow["concurrency"], dict(group="github-pages", **{"cancel-in-progress": "false", "queue": "max"}))

    def test_background_updates_do_not_match_push_filters(self):
        patterns = self.workflow["on"]["push"]["paths"]
        def matches(path):
            selected = False
            for pattern in patterns:
                negative = pattern.startswith("!")
                pattern = pattern.lstrip("!")
                if fnmatch.fnmatchcase(path, pattern) or (pattern.startswith("**/") and fnmatch.fnmatchcase(path, pattern[3:])):
                    selected = not negative
            return selected
        for path in ("data/polymarket-radar/candidates.json", "data/polymarket-radar/publish-request.json", "data/run-status.json", "data/world-notes-publish-request.json",
                     "data/x-intelligence-input.json", "data/x-intelligence-refresh-status.json",
                     "data/roundtable/latest_input_packet.json", "data/roundtable/publish_request.json",
                     "data/market-briefing-commentary.json", "data/pages-deployment-probe.json",
                     "scripts/update_btc_etf_flow.py", "cloudflare/roundtable-trigger/index.js"):
            with self.subTest(path=path):
                self.assertFalse(matches(path))
        for path in ("index.html", "styles.css", "world-notes/world-notes.js",
                     "countries/germany.md", "_layouts/country.html", "data/new-findings.json"):
            with self.subTest(path=path):
                self.assertTrue(matches(path))

    def test_each_content_publisher_has_one_dispatch_after_its_final_push(self):
        for filename in ("publish-x-manual.yml", "publish-x-intelligence.yml", "publish-world-notes.yml",
                         "publish-roundtable-episode.yml", "publish-polymarket-radar.yml", "publish-new-findings.yml",
                         "update-btc-etf-flow.yml", "update-tech-company-events.yml"):
            with self.subTest(workflow=filename):
                text = (ROOT / ".github/workflows" / filename).read_text()
                self.assertEqual(text.count("python scripts/deploy_pages.py"), 1)
                self.assertNotIn("/pages/builds", text)
                before_deploy = text[:text.index("python scripts/deploy_pages.py")]
                self.assertIn("git push", before_deploy)
                self.assertIn("actions: write", text)
                if "Send success email" in text:
                    self.assertLess(text.index("python scripts/deploy_pages.py"), text.index("Send success email"))

    def test_collectors_do_not_dispatch_pages(self):
        for filename in ("collect-polymarket-radar.yml", "build-roundtable-packet.yml", "build-market-briefing-packet.yml", "update-x-intelligence-input.yml"):
            text = (ROOT / ".github/workflows" / filename).read_text()
            self.assertNotIn("deploy_pages.py", text)
            self.assertNotIn("/pages/builds", text)


if __name__ == "__main__":
    unittest.main()

