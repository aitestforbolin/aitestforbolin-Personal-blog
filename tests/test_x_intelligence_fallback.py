# 用途：验证 X 采集自动切换、分页重启、字段适配、预算和失败回执。
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from scripts import update_x_intelligence_input as updater
from scripts import x_intelligence_providers as providers


NOW = datetime.now(timezone.utc)
CUTOFF = NOW - timedelta(hours=24)
SOURCE = {"id": "123", "name": "Test List"}


def response(payload=None, status=200):
    return Mock(status_code=status, text=json.dumps(payload), json=Mock(return_value=payload))


def social_tweet(tweet_id="1", created=None):
    return {"id_str": tweet_id, "full_text": "primary post", "created_at": (created or NOW).isoformat(), "user": {"screen_name": "alice", "name": "Alice"}}


def backup_tweet(tweet_id="2", **fields):
    return {"id": tweet_id, "text": "backup post", "createdAt": NOW.strftime("%a %b %d %H:%M:%S %z %Y"), "author": {"userName": "bob", "name": "Bob"}, **fields}


def backup_page(tweets=None, cursor="", more=False):
    return {"tweets": tweets if tweets is not None else [backup_tweet()], "next_cursor": cursor, "has_next_page": more, "status": "success"}


class XFallbackTests(unittest.TestCase):
    def setUp(self):
        self.usage = updater.CollectionUsage(0.50)
        self.attempts = []

    def collect(self, fallback="backup-key", max_pages=50):
        return updater.collect_list(SOURCE, "primary-key", fallback, CUTOFF, max_pages, self.usage, self.attempts)

    def test_success_and_valid_empty_never_call_backup(self):
        for tweets in ([social_tweet()], []):
            with self.subTest(tweets=tweets), patch.object(providers.requests, "get", return_value=response({"tweets": tweets})) as get:
                rows, summary = self.collect()
                self.assertEqual(len(rows), len(tweets))
                self.assertEqual(summary["provider"], "socialdata")
                self.assertEqual(get.call_count, 1)
                self.assertNotIn("X-API-Key", get.call_args.kwargs["headers"])

    def test_500_exhausts_primary_retries_then_uses_backup(self):
        with patch.object(providers.requests, "get", side_effect=[response({"message": "upstream failed"}, 500)] * 5 + [response(backup_page())]) as get, patch.object(providers.time, "sleep") as sleep:
            rows, summary = self.collect()
        self.assertEqual(summary["provider"], "twitterapi_io")
        self.assertEqual(rows[0]["author"]["username"], "bob")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [5, 10, 20, 40])
        self.assertEqual(get.call_count, 6)
        self.assertEqual(get.call_args.kwargs["headers"]["X-API-Key"], "backup-key")
        self.assertEqual(get.call_args.kwargs["params"], {"listId": "123", "cursor": ""})
        self.assertAlmostEqual(self.usage.cost, 0.00015)
        self.assertEqual(self.attempts[0]["httpStatus"], 500)

    def test_mid_page_failure_restarts_backup_and_keeps_sunk_cost(self):
        replies = [
            response({"tweets": [social_tweet("primary-only")], "next_cursor": "social-cursor"}),
            response({}, 403),
            response(backup_page([backup_tweet("backup-first")], "backup-cursor", True)),
            response(backup_page([backup_tweet("backup-second")])),
        ]
        with patch.object(providers.requests, "get", side_effect=replies) as get:
            rows, summary = self.collect()
        self.assertEqual([row["tweet_id"] for row in rows], ["backup-first", "backup-second"])
        self.assertEqual(get.call_args_list[2].kwargs["params"]["cursor"], "")
        self.assertEqual(get.call_args_list[3].kwargs["params"]["cursor"], "backup-cursor")
        self.assertEqual(summary["pages"], 2)
        self.assertEqual(self.usage.billed, 3)
        self.assertAlmostEqual(self.usage.cost, 0.0005)

    def test_credentials_and_balance_errors_fallback_without_retry(self):
        for status in (401, 402, 403, 404):
            with self.subTest(status=status), patch.object(providers.requests, "get", side_effect=[response({}, status), response(backup_page())]) as get:
                self.collect()
                self.assertEqual(get.call_count, 2)

    def test_network_failure_can_fallback(self):
        with patch.object(providers.requests, "get", side_effect=[requests.Timeout()] * 5 + [response(backup_page())]), patch.object(providers.time, "sleep"):
            _, summary = self.collect()
        self.assertEqual(summary["provider"], "twitterapi_io")

    def test_http_200_business_errors_and_invalid_json_are_not_empty_success(self):
        malformed = response()
        malformed.json.side_effect = ValueError("bad JSON")
        for failure in (response({"status": "error", "msg": "unavailable", "tweets": []}), response({}), malformed):
            with self.subTest(failure=failure), patch.object(providers.requests, "get", side_effect=[failure] * 5 + [response(backup_page())]), patch.object(providers.time, "sleep"):
                _, summary = self.collect()
                self.assertEqual(summary["provider"], "twitterapi_io")

    def test_missing_backup_preserves_primary_error(self):
        with patch.object(providers.requests, "get", return_value=response({}, 404)) as get:
            with self.assertRaises(updater.SourceFetchError) as caught:
                self.collect(fallback="")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(caught.exception.http_status, 404)
        self.assertEqual(caught.exception.provider_attempts[-1]["status"], "not_configured")

    def test_both_providers_fail_and_backup_retries_are_bounded(self):
        with patch.object(providers.requests, "get", side_effect=[response({}, 401)] + [response({}, 503)] * 3) as get, patch.object(providers.time, "sleep"):
            with self.assertRaises(updater.SourceFetchError) as caught:
                self.collect()
        self.assertEqual(get.call_count, 4)
        self.assertIn("Both X API providers failed", str(caught.exception))
        self.assertEqual([a["httpStatus"] for a in caught.exception.provider_attempts], [401, 503])

    def test_budget_covers_both_providers_and_prevents_fallback_spend(self):
        self.usage = updater.CollectionUsage(0.0002)
        with patch.object(providers.requests, "get", return_value=response({"tweets": [social_tweet()], "next_cursor": "more"})) as get:
            with self.assertRaisesRegex(RuntimeError, "budget"):
                self.collect()
        self.assertEqual(get.call_count, 1)
        self.assertAlmostEqual(self.usage.cost, 0.0002)

    def test_page_limit_and_repeated_cursor_do_not_publish_partial_collection(self):
        for max_pages in (1, 3):
            with self.subTest(max_pages=max_pages), patch.object(providers.requests, "get", side_effect=lambda url, **kw: response(backup_page()) if url == providers.TWITTERAPI_URL else response({"tweets": [social_tweet()], "next_cursor": "same"})):
                rows, summary = self.collect(max_pages=max_pages)
                self.assertEqual(summary["provider"], "twitterapi_io")
                self.assertEqual(rows[0]["tweet_id"], "2")

    def test_quote_retweet_and_dates_preserve_existing_packet_contract(self):
        quoted = backup_tweet("3", text="quoted original")
        retweeted = backup_tweet("4", isQuote=True, quoted_tweet=quoted)
        raw = backup_tweet("5", isRetweet=True, retweeted_tweet=retweeted, likeCount=9, entities={"urls": [{"expanded_url": "https://example.com/report"}]})
        row = updater.normalize(providers.adapt_twitterapi_tweet(raw), "Test", "123")
        self.assertEqual(row["kind"], "retweet")
        self.assertTrue(row["retweet_is_quote"])
        self.assertEqual(row["retweet_quote"]["text"], "quoted original")
        self.assertEqual(row["retweet_quote"]["url"], "https://x.com/bob/status/3")
        self.assertEqual(row["engagement"]["likes"], 9)
        self.assertEqual(row["external_urls"], ["https://example.com/report"])
        self.assertIsNotNone(updater.parse_dt(row["created_at"]))
        missing = updater.normalize(providers.adapt_twitterapi_tweet(backup_tweet(isQuote=True, quoted_tweet={})), "Test", "123")
        self.assertTrue(missing["quote_context_missing"])

    def test_backup_empty_minimum_and_end_of_pagination(self):
        with patch.object(providers.requests, "get", side_effect=[response({}, 401), response(backup_page([], "ignored", False))]):
            rows, _ = self.collect()
        self.assertEqual(rows, [])
        self.assertEqual(self.usage.billed, 0)
        self.assertAlmostEqual(self.usage.cost, 0.00015)

    def test_invalid_dates_are_not_silently_discarded(self):
        bad = backup_tweet(createdAt="not a date")
        with patch.object(providers.requests, "get", return_value=response(backup_page([bad]))), patch.object(providers.time, "sleep"):
            with self.assertRaises(updater.SourceFetchError):
                providers.request_page("twitterapi_io", "key", "123")

    def run_main_in_temp(self, replies, fallback="backup-key", old_output=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources, output, receipt = (root / name for name in ("sources.json", "input.json", "receipt.json"))
            sources.write_text(json.dumps({"lists": [SOURCE]}))
            if old_output is not None:
                output.write_text(old_output)
            with patch.object(updater, "SOURCES_PATH", sources), patch.object(updater, "OUTPUT_PATH", output), patch.object(updater, "RECEIPT_PATH", receipt), patch.object(updater, "TRIGGER_PATH", root / "trigger.json"), patch.dict(os.environ, {"SOCIALDATA_API_KEY": "primary-key", "TWITTERAPI_IO_API_KEY": fallback, "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_RUN_ID": "123", "GITHUB_SHA": "a" * 40}), patch.object(providers.requests, "get", side_effect=replies), patch.object(providers.time, "sleep"):
                try:
                    updater.run_main()
                except updater.SourceFetchError:
                    pass
            return output.read_text() if output.exists() else None, json.loads(receipt.read_text())

    def test_fallback_success_packet_and_receipt_are_usable_for_writing(self):
        text, receipt = self.run_main_in_temp([response({}, 401), response(backup_page())])
        packet = json.loads(text)
        self.assertEqual(packet["schemaVersion"], 1)
        self.assertEqual(packet["source"], "TwitterAPI.io X List Tweets")
        self.assertEqual(packet["listsCompleted"], packet["listsRequested"])
        self.assertEqual(packet["stats"]["uniqueTweetsInWindow"], len(packet["posts"]))
        self.assertEqual(packet["executionLineage"]["requestId"], receipt["requestId"])
        self.assertEqual(receipt["stages"]["collection"]["status"], "success")
        self.assertEqual(receipt["stages"]["validation"]["status"], "success")
        self.assertEqual(receipt["stages"]["collection"]["details"]["providerAttempts"][0]["httpStatus"], 401)

    def test_failure_keeps_previous_input_and_persists_both_errors(self):
        text, receipt = self.run_main_in_temp([response({}, 401), response({}, 403)], old_output="previous valid packet")
        self.assertEqual(text, "previous valid packet")
        self.assertEqual(receipt["stages"]["collection"]["status"], "fetch_failed")
        attempts = receipt["stages"]["collection"]["details"]["providerAttempts"]
        self.assertEqual([a["httpStatus"] for a in attempts], [401, 403])
        self.assertEqual(receipt["stages"]["validation"]["status"], "not_run")


if __name__ == "__main__":
    unittest.main()
