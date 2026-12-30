#!/usr/bin/env python3
"""Unit tests for scripts/verify_site.py."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import verify_site  # noqa: E402


class VerifySiteTests(unittest.TestCase):
    def test_extract_and_parse_timestamp_variants(self) -> None:
        self.assertEqual(verify_site.extract_timestamp({"publishedAt": "2026-12-30T08:00:00+08:00"}), "2026-12-30T08:00:00+08:00")
        self.assertEqual(verify_site.extract_timestamp({"editions": [{"date": "2026-12-30"}]}), "2026-12-30")
        dt = verify_site.parse_timestamp("2026-12-30")
        self.assertIsNotNone(dt)
        self.assertEqual(dt, datetime(2026, 12, 29, 23, 0, tzinfo=timezone.utc))

    def test_check_data_files_detects_missing_stale_and_manual(self) -> None:
        now = datetime(2026, 12, 30, 6, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            data_dir.mkdir(parents=True)
            # Fresh daily file
            (data_dir / "world-notes.json").write_text(
                json.dumps({"publishedAt": "2026-12-30T02:00:00Z", "items": [1]}),
                encoding="utf-8",
            )
            # Stale daily file (>72h)
            (data_dir / "x-intelligence.json").write_text(
                json.dumps({"generatedAt": "2026-12-20T00:00:00Z", "reportDate": "2026-12-20"}),
                encoding="utf-8",
            )
            # Old manual quarterly snapshot should still be ok
            (data_dir / "fed-rates-snapshot.json").write_text(
                json.dumps({"generatedAt": "2026-09-18T18:00:00Z", "policyRate": {}, "sep": {}}),
                encoding="utf-8",
            )
            results = {r["id"]: r for r in verify_site.check_data_files(root, now)}
            self.assertEqual(results["world-notes"]["status"], "ok")
            self.assertEqual(results["x-intelligence"]["status"], "fail")
            self.assertEqual(results["fed-rates-snapshot"]["status"], "ok")
            self.assertEqual(results["daily-market-status"]["status"], "fail")

    def test_check_html_assets_catches_missing_local_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            site_dir = root / "site"
            site_dir.mkdir(parents=True)
            (site_dir / "ok.js").write_text("console.log(1);", encoding="utf-8")
            (site_dir / "index.html").write_text(
                '<script src="ok.js"></script><script src="missing.js"></script><link rel="stylesheet" href="https://example.com/a.css">',
                encoding="utf-8",
            )
            results = {r["page"]: r for r in verify_site.check_html_assets(root)}
            self.assertEqual(results["site/index.html"]["status"], "fail")
            self.assertEqual(results["site/index.html"]["missing_assets"], ["missing.js"])

    def test_repo_offline_contracts_pass(self) -> None:
        report = verify_site.build_report(ROOT, offline=True, skip_tests=True)
        self.assertEqual(report["failCount"], 0, msg=json.dumps(report["issues"], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
