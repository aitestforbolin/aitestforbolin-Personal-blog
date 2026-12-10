# 用途：验证巡检能识别发布缺失、数据不一致及有效的无需更新状态。
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from health_check import check


class HealthCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = dt.datetime(2026, 9, 23, 13, 0, tzinfo=dt.timezone.utc)

    def tearDown(self):
        self.temp.cleanup()

    def put(self, name, obj):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj), encoding="utf-8")

    def market(self, website_only=False):
        payload = {"asOf": "2026-09-22"}
        self.put("data/daily-market-status.json", payload)
        self.put("data/daily-market-status/archive/2026-09-22.json", payload)
        self.put("data/run-status.json", {
            "runDate": "2026-09-23",
            "status": "success",
            "asOf": "2026-09-22",
            "briefingCommit": "a" * 40,
            "xPostId": None if website_only else "123",
            "xPostUrl": None if website_only else "https://x.com/i/web/status/123",
            "reasonCode": "x_publication_paused" if website_only else None,
        })

    def x(self, payload_status="success", receipt_status="success"):
        self.put("data/x-intelligence-trigger.json", {"requestId": "x-20260923-01", "scheduledAt": "2026-09-23T06:00:00Z"})
        self.put("data/x-intelligence-refresh-status.json", {"requestId": "x-20260923-01", "lineage": {"triggerSha": "abc"}, "stages": {"collection": {"status": "unchanged"}, "validation": {"status": "success"}, "publication": {"status": receipt_status}}})
        payload = {"reportDate": "2026-09-23", "executionLineage": {"requestId": "x-20260923-01", "triggerSha": "abc"}, "executionStatus": {"publication": payload_status}}
        self.put("data/x-intelligence.json", payload)
        self.put("data/x-intelligence/archive/2026-09-23.json", payload)

    def test_website_only_success_is_valid_while_x_is_paused(self):
        self.market(website_only=True)
        checked, issues = check(self.root, self.now)
        self.assertIn("market briefing", checked)
        self.assertFalse(issues)

    def test_known_x_mismatch_is_found(self):
        self.market()
        self.x(payload_status="not_run")
        _, issues = check(self.root, self.now)
        self.assertEqual([x[0] for x in issues], ["x.display_status"])

    def test_collector_success_without_publication_is_found(self):
        self.market()
        self.x(receipt_status="not_run")
        _, issues = check(self.root, self.now)
        self.assertEqual([x[0] for x in issues], ["x.publication_missing"])

    def test_unchanged_is_valid_and_no_trigger_means_no_obligation(self):
        self.market()
        self.x(payload_status="unchanged", receipt_status="unchanged")
        checked, issues = check(self.root, self.now)
        self.assertEqual(checked, ["market briefing", "x"])
        self.assertFalse(issues)

    def test_static_macro_snapshots_are_not_monitored(self):
        self.market(website_only=True)
        baseline = check(self.root, self.now)
        self.put("data/us-macro-dashboard.json", {"asOf": "2020-01-01"})
        self.put("data/us-macro-history.json", {"updatedAt": "2020-01-01"})
        self.assertEqual(check(self.root, self.now), baseline)
        self.assertFalse(baseline[1])

    def test_recent_trigger_gets_grace_period(self):
        self.market()
        self.put("data/x-intelligence-trigger.json", {"requestId": "x-20260923-01", "scheduledAt": "2026-09-23T12:40:00Z"})
        checked, issues = check(self.root, self.now)
        self.assertEqual(checked, ["market briefing"])
        self.assertFalse(issues)


if __name__ == "__main__":
    unittest.main()
