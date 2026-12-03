import datetime as dt
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_validate_x_snapshot import daily_snapshot


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "publish_x_post.py"
SPEC = importlib.util.spec_from_file_location("publish_x_post", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(MODULE)


class XPublisherTests(unittest.TestCase):
    def setUp(self):
        self.snapshot_path = ROOT / "tests" / "fixtures" / "x-publisher-approved-snapshot.json"
        self.snapshot = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        self.now = dt.datetime.fromisoformat("2026-08-20T03:30:00+00:00")

    def test_credentials_trim_surrounding_whitespace(self):
        values = {
            "X_API_KEY": " api-key ",
            "X_API_SECRET": "api-secret\n",
            "X_ACCESS_TOKEN": "\taccess-token\r\n",
            "X_ACCESS_TOKEN_SECRET": "access-token-secret",
        }
        with mock.patch.dict(MODULE.os.environ, values):
            credentials = MODULE.credentials_from_environment()
        self.assertEqual(
            credentials,
            {
                "X_API_KEY": "api-key",
                "X_API_SECRET": "api-secret",
                "X_ACCESS_TOKEN": "access-token",
                "X_ACCESS_TOKEN_SECRET": "access-token-secret",
            },
        )

    def test_daily_renderer_uses_four_core_indices_and_percentage_changes(self):
        text = MODULE.build_x_post(daily_snapshot())
        self.assertIn("▍核心指数", text)
        self.assertIn("• 标普500 101.00 +1.00%（2026-09-17）", text)
        self.assertIn("• VIX 恐慌指数 101.00 +1.00%（2026-09-17）", text)
        self.assertIn("• 5 年期美债收益率 4.100% +2.50%（2026-09-17）", text)
        self.assertIn("• COMEX 黄金期货 $101.00 +1.00%（2026-09-17）", text)
        for removed in ("日经225", "韩国综合指数", "沪深300", "恒生指数", "其他指数", " bp",
                        "固定锚点", "市场宽度", "BTC ETF", "核心个股驱动", "日历、事件"):
            self.assertNotIn(removed, text)

    def test_credentials_reject_embedded_whitespace(self):
        values = {
            "X_API_KEY": "api-key",
            "X_API_SECRET": "api secret",
            "X_ACCESS_TOKEN": "access-token",
            "X_ACCESS_TOKEN_SECRET": "access-token-secret",
        }
        with mock.patch.dict(MODULE.os.environ, values):
            with self.assertRaisesRegex(MODULE.PublishError, "X_API_SECRET"):
                MODULE.credentials_from_environment()

    def test_renderer_is_frozen_to_approved_web_output(self):
        text = MODULE.build_x_post(self.snapshot, now=self.now)
        self.assertEqual(len(text), 2309)
        self.assertEqual(
            hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "b6d7a0f2ad260756c67828cf3b5802de768924e48599ae85f5412ade9f11307b",
        )
        self.assertIn("（今晚）8月20日｜周四", text)
        self.assertNotIn("跨资产大体确认", text)
        self.assertNotIn("FedWatch", text)
        self.assertNotIn("加息概率", text)
        self.assertNotIn("昨日属于：", text)
        self.assertNotIn("──────────", text)

    def test_missing_sp500_breadth_values_block_publication(self):
        snapshot = json.loads(json.dumps(self.snapshot))
        sp500 = next(row for row in snapshot["fallback"]["breadth"] if row["id"] == "SP500")
        sp500["advancePercent"] = None
        with self.assertRaisesRegex(MODULE.PublishError, "SP500"):
            MODULE.build_x_post(snapshot, now=self.now)

    def test_gold_latest_quote_is_rendered_when_fixed_anchor_is_missing(self):
        snapshot = json.loads(json.dumps(self.snapshot))
        gold = next(row for row in snapshot["macroAnchors"] if row["id"] == "GOLD")
        gold["anchor"] = None
        gold["latest"] = 4603.56
        text = MODULE.build_x_post(snapshot, now=self.now)
        self.assertIn("黄金（XAU/USD）：最新 4,603.56", text)
        self.assertIn("固定锚点缺失，未计算日内变动", text)

    def test_gold_futures_proxy_is_never_labelled_as_spot(self):
        snapshot = json.loads(json.dumps(self.snapshot))
        gold = next(row for row in snapshot["macroAnchors"] if row["id"] == "GOLD")
        gold.update({
            "provider": "Yahoo Finance",
            "symbol": "GC=F",
            "previous": 4380.7,
            "anchor": 4400.5,
            "latest": 4400.5,
        })
        text = MODULE.build_x_post(snapshot, now=self.now)
        self.assertIn("COMEX黄金期货（XAU/USD代理）", text)
        self.assertNotIn("📈黄金（XAU/USD）： 4,380.70 → 4,400.50", text)

    def test_treasuries_render_from_official_macro_anchors(self):
        snapshot = json.loads(json.dumps(self.snapshot))
        for market_id in ("US02Y", "US10Y", "US30Y"):
            row = next(
                item for item in snapshot["fallback"]["markets"] if item["id"] == market_id
            )
            row["previousClose"] = 1.0
            row["price"] = 9.0
        text = MODULE.build_x_post(snapshot, now=self.now)
        self.assertIn("—美债2Y： 4.190% → 4.190%", text)
        self.assertIn("📉美债10Y： 4.710% → 4.650%", text)
        self.assertIn("📉美债30Y： 5.280% → 5.190%", text)
        self.assertNotIn("1.000% → 9.000%", text)

    def test_default_event_window_is_anchored_to_snapshot_publication_time(self):
        text = MODULE.build_x_post(self.snapshot)
        self.assertIn("Walmart 2027财年第二季度财报与电话会", text)
        self.assertIn("美国S&P Global制造业与服务业PMI初值", text)

    def test_missing_nasdaq_flat_count_is_omitted(self):
        snapshot = json.loads(json.dumps(self.snapshot))
        nasdaq = next(row for row in snapshot["fallback"]["breadth"] if row["id"] == "NASDAQ")
        nasdaq["unchanged"] = None
        text = MODULE.build_x_post(snapshot, now=self.now)
        nasdaq_line = next(line for line in text.splitlines() if line.startswith("· Nasdaq交易所"))
        self.assertNotIn("平—", nasdaq_line)

    def test_workflow_only_automates_completed_snapshot_updates(self):
        workflow = (ROOT / ".github" / "workflows" / "publish-x-manual.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("  push:\n    branches:\n      - main\n    paths:", workflow)
        self.assertIn("      - data/daily-market-status.json", workflow)
        self.assertIn("  workflow_dispatch:", workflow)
        self.assertIn("          fetch-depth: 0\n          ref: main", workflow)
        self.assertIn("          ref: main", workflow)
        self.assertIn("      - data/x-publish-request.json", workflow)
        self.assertIn("python scripts/read_x_publish_request.py", workflow)
        self.assertIn("PUBLISH_MODE: ${{ steps.gate.outputs.publish_mode }}", workflow)
        self.assertIn("INPUT_AS_OF: ${{ steps.gate.outputs.input_as_of }}", workflow)
        self.assertIn("git diff-tree --root", workflow)
        self.assertIn("grep -Fx 'data/daily-market-status.json'", workflow)
        self.assertIn("grep -Fx 'data/x-publish-request.json'", workflow)
        self.assertNotIn("rg -x", workflow)
        self.assertIn("steps.gate.outputs.publish == 'true'", workflow)
        self.assertIn("steps.gate.outputs.record == 'true'", workflow)
        self.assertIn("BRIEFING_SOURCE_COMMIT", workflow)
        self.assertNotIn("contains(github.event.head_commit.modified", workflow)

    def test_as_of_mismatch_stops_before_api(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with mock.patch.object(MODULE, "create_x_post") as create:
                with self.assertRaises(MODULE.PublishError):
                    MODULE.publish(
                        self.snapshot_path,
                        state,
                        "2026-08-18",
                        False,
                        "manual",
                        now=self.now,
                    )
                create.assert_not_called()

    def test_existing_as_of_is_a_no_op(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            state.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "publishedByAsOf": {
                            "2026-08-19": {
                                "postId": "123456789",
                                "url": "https://x.com/i/web/status/123456789",
                                "contentSha256": "b6d7a0f2ad260756c67828cf3b5802de768924e48599ae85f5412ade9f11307b",
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.object(MODULE, "create_x_post") as create:
                result = MODULE.publish(
                    self.snapshot_path, state, None, False, "manual", now=self.now
                )
                create.assert_not_called()
            self.assertEqual(result["status"], "skipped_duplicate")

    def test_existing_as_of_with_changed_content_is_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            state.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "publishedByAsOf": {
                            "2026-08-19": {
                                "postId": "123456789",
                                "url": "https://x.com/i/web/status/123456789",
                                "contentSha256": "different",
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            with mock.patch.object(MODULE, "create_x_post") as create:
                with self.assertRaisesRegex(MODULE.PublishError, "changed after publication"):
                    MODULE.publish(
                        self.snapshot_path, state, None, False, "manual", now=self.now
                    )
                create.assert_not_called()

    def test_api_failure_does_not_write_state(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with mock.patch.object(
                MODULE, "credentials_from_environment", return_value={}
            ), mock.patch.object(
                MODULE, "verify_target_account", return_value="whybolin"
            ), mock.patch.object(
                MODULE, "create_x_post", side_effect=MODULE.PublishError("rejected")
            ):
                with self.assertRaises(MODULE.PublishError):
                    MODULE.publish(
                        self.snapshot_path, state, None, False, "manual", now=self.now
                    )
            self.assertFalse(state.exists())

    def test_success_records_post_id_and_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with mock.patch.object(
                MODULE, "credentials_from_environment", return_value={}
            ), mock.patch.object(
                MODULE, "verify_target_account", return_value="whybolin"
            ), mock.patch.object(
                MODULE, "create_x_post", return_value="987654321"
            ) as create:
                result = MODULE.publish(
                    self.snapshot_path, state, None, False, "manual", now=self.now
                )
            created_text = create.call_args.args[0]
            saved = json.loads(state.read_text(encoding="utf-8"))
            record = saved["publishedByAsOf"]["2026-08-19"]
            self.assertEqual(result["status"], "published")
            self.assertEqual(record["postId"], "987654321")
            self.assertEqual(
                record["contentSha256"],
                "b6d7a0f2ad260756c67828cf3b5802de768924e48599ae85f5412ade9f11307b",
            )
            self.assertEqual(record["mode"], "manual")
            self.assertNotIn(MODULE.AUTOMATIC_DISCLOSURE, created_text)

    def test_source_commit_prefers_briefing_commit_override(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with (
                mock.patch.dict(
                    MODULE.os.environ,
                    {
                        "BRIEFING_SOURCE_COMMIT": "briefing-sha",
                        "GITHUB_SHA": "workflow-sha",
                    },
                ),
                mock.patch.object(MODULE, "credentials_from_environment", return_value={}),
                mock.patch.object(MODULE, "verify_target_account", return_value="whybolin"),
                mock.patch.object(MODULE, "create_x_post", return_value="987654321"),
            ):
                MODULE.publish(
                    self.snapshot_path, state, None, False, "manual", now=self.now
                )
            saved = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(
                saved["publishedByAsOf"]["2026-08-19"]["sourceCommit"],
                "briefing-sha",
            )

    def test_automatic_success_records_publish_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with mock.patch.object(
                MODULE, "credentials_from_environment", return_value={}
            ), mock.patch.object(
                MODULE, "verify_target_account", return_value="whybolin"
            ), mock.patch.object(
                MODULE, "create_x_post", return_value="987654321"
            ) as create:
                result = MODULE.publish(
                    self.snapshot_path, state, None, False, "automatic", now=self.now
                )
            created_text = create.call_args.args[0]
            saved = json.loads(state.read_text(encoding="utf-8"))
            record = saved["publishedByAsOf"]["2026-08-19"]
            self.assertEqual(result["status"], "published")
            self.assertEqual(record["mode"], "automatic")
            self.assertTrue(created_text.endswith("\n\n（本推文自动定时发布）"))
            self.assertEqual(
                created_text.removesuffix("\n\n（本推文自动定时发布）"),
                MODULE.build_x_post(self.snapshot, now=self.now),
            )
            self.assertEqual(
                record["contentSha256"],
                hashlib.sha256(created_text.encode("utf-8")).hexdigest(),
            )

    def test_automatic_disclosure_cannot_exceed_post_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with mock.patch.object(
                MODULE, "build_x_post", return_value="a" * MODULE.MAX_LONGFORM_CHARACTERS
            ), mock.patch.object(MODULE, "create_x_post") as create:
                with self.assertRaisesRegex(MODULE.PublishError, "disclosure"):
                    MODULE.publish(
                        self.snapshot_path, state, None, False, "automatic", now=self.now
                    )
                create.assert_not_called()
            self.assertFalse(state.exists())

    def test_wrong_x_account_stops_before_create(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            with mock.patch.dict(
                MODULE.os.environ, {"X_EXPECTED_USERNAME": "whybolin"}
            ), mock.patch.object(
                MODULE, "credentials_from_environment", return_value={}
            ), mock.patch.object(
                MODULE, "authenticated_username", return_value="BitalkNews"
            ), mock.patch.object(MODULE, "create_x_post") as create:
                with self.assertRaisesRegex(MODULE.PublishError, "expected @whybolin"):
                    MODULE.publish(
                        self.snapshot_path, state, None, False, "manual", now=self.now
                    )
                create.assert_not_called()
            self.assertFalse(state.exists())


if __name__ == "__main__":
    unittest.main()
