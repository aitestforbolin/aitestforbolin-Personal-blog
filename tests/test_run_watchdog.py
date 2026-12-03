import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
MODULE_PATH = SCRIPTS / "watch_market_briefing_run.py"
SPEC = importlib.util.spec_from_file_location("watch_market_briefing_run", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(MODULE)


class RunWatchdogTests(unittest.TestCase):
    def test_daily_run_and_watchdog_use_separate_deadlines(self):
        workflow = (ROOT / ".github" / "workflows" / "publish-x-manual.yml").read_text(
            encoding="utf-8"
        )
        skill = (ROOT / ".agents" / "skills" / "cloud-daily-briefing-publisher" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn('cron: "30 1 * * 2-6"', workflow)
        self.assertNotIn('cron: "30 3 * * 2-6"', workflow)
        self.assertIn("08:30 Asia/Shanghai", skill)
        self.assertIn("09:15", skill)
        self.assertIn("Fail fast", skill)
        self.assertIn("stage=packet", skill)
        self.assertIn("Finalize early market briefing status", skill)
        self.assertNotIn("There are no 10:00 or 11:00 scheduled retries", skill)
        self.assertNotIn("09:25 X publish cutoff", skill)
        self.assertNotIn("Targeted repair", skill)

    def test_daily_briefing_skill_is_compact_and_research_focused(self):
        skill = (ROOT / ".agents" / "skills" / "cloud-daily-briefing-publisher" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertGreaterEqual(len(skill.splitlines()), 70)
        self.assertLessEqual(len(skill.splitlines()), 90)
        self.assertIn("2–3 focused searches", skill)
        self.assertIn("schemaVersion: 12", skill)
        self.assertIn("schemaVersion: 5", skill)
        self.assertIn("interval-only", skill)
        self.assertIn("session.changeBp", skill)
        self.assertIn("sourceAudit.evidenceUrls", skill)
        self.assertIn("Search 1:", skill)
        self.assertIn("Search 2:", skill)
        self.assertIn("Search 3:", skill)
        self.assertIn("at least 2–3 independent source URLs", skill)
        self.assertIn("Every sentence must add information", skill)
        self.assertIn("Do not state unsupported causal claims", skill)
        self.assertIn("市场指数与板块", skill)
        self.assertIn("宏观资产（美股时段）", skill)
        self.assertIn("看法和观点", skill)
        self.assertIn("昨日属于：[主因]的一天", skill)
        self.assertNotIn("Targeted repair", skill)

    def test_daily_x_publication_pause_is_explicit_and_website_only(self):
        workflow = (ROOT / ".github" / "workflows" / "publish-x-manual.yml").read_text(
            encoding="utf-8"
        )
        skill = (ROOT / ".agents" / "skills" / "cloud-daily-briefing-publisher" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn('X_PUBLISHING_PAUSED: "true"', workflow)
        self.assertIn("steps.gate.outputs.x_paused != 'true'", workflow)
        self.assertIn('reasonCode = "x_publication_paused"', skill)
        self.assertIn("downstream GitHub Actions", skill)
        self.assertIn("email notification", skill)

    def test_keeps_valid_status_for_today(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            status = root / "status.json"
            snapshot = root / "snapshot.json"
            status.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "runDate": "2026-09-15",
                        "asOf": "2026-09-14",
                        "status": "no_new_session",
                        "stage": "done",
                        "briefingCommit": None,
                        "xPostId": None,
                        "xPostUrl": None,
                        "reasonCode": "already_current",
                        "updatedAt": "2026-09-15T07:00:00+08:00",
                    }
                ),
                encoding="utf-8",
            )
            snapshot.write_text('{"asOf":"2026-09-14"}', encoding="utf-8")
            argv = [
                "watch",
                "--status",
                str(status),
                "--snapshot",
                str(snapshot),
                "--now",
                "2026-09-15T00:00:00+00:00",
            ]
            with mock.patch.object(sys, "argv", argv):
                self.assertEqual(MODULE.main(), 0)
            self.assertEqual(json.loads(status.read_text())["status"], "no_new_session")

    def test_writes_failure_when_status_is_stale(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            status = root / "status.json"
            snapshot = root / "snapshot.json"
            status.write_text('{"runDate":"2026-09-14"}', encoding="utf-8")
            snapshot.write_text('{"asOf":"2026-09-14"}', encoding="utf-8")
            argv = [
                "watch",
                "--status",
                str(status),
                "--snapshot",
                str(snapshot),
                "--now",
                "2026-09-15T00:00:00+00:00",
            ]
            with mock.patch.object(sys, "argv", argv), mock.patch.dict(os.environ, {}, clear=False):
                self.assertEqual(MODULE.main(), 0)
            payload = json.loads(status.read_text())
            self.assertEqual(payload["status"], "failed")
            self.assertEqual(payload["reasonCode"], "status_missing_after_deadline")

    def test_existing_failure_does_not_request_duplicate_notification(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            status = root / "status.json"
            snapshot = root / "snapshot.json"
            output = root / "github-output.txt"
            status.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "runDate": "2026-09-15",
                        "asOf": "2026-09-14",
                        "status": "failed",
                        "stage": "x",
                        "briefingCommit": None,
                        "xPostId": None,
                        "xPostUrl": None,
                        "reasonCode": "x_publish_failed",
                        "updatedAt": "2026-09-15T07:04:00+08:00",
                    }
                ),
                encoding="utf-8",
            )
            snapshot.write_text('{"asOf":"2026-09-14"}', encoding="utf-8")
            argv = [
                "watch",
                "--status",
                str(status),
                "--snapshot",
                str(snapshot),
                "--now",
                "2026-09-15T00:00:00+00:00",
            ]
            with mock.patch.object(sys, "argv", argv), mock.patch.dict(
                os.environ, {"GITHUB_OUTPUT": str(output)}, clear=False
            ):
                self.assertEqual(MODULE.main(), 0)
            self.assertIn("action=none", output.read_text())
            self.assertNotIn("notify_existing_failure", output.read_text())


if __name__ == "__main__":
    unittest.main()

