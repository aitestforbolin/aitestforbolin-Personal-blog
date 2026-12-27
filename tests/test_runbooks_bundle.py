import json
from pathlib import Path
import tempfile
import unittest

from scripts import build_runbooks_bundle as bundler


class RunbooksBundleTests(unittest.TestCase):
    def test_all_runbooks_valid_and_parseable(self):
        bundle = bundler.build_bundle()
        errors = bundler.validate_bundle(bundle)
        self.assertEqual(errors, [], f"Runbook validation failed: {errors}")
        slugs = {item["slug"] for item in bundle["runbooks"]}
        self.assertIn("Cloudflare调度总览", slugs)
        self.assertIn("世界切片", slugs)
        self.assertIn("新发现", slugs)

    def test_cli_writes_json_bundle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir) / "runbooks.json"
            rc = bundler.main(["--output", str(out)])
            self.assertEqual(rc, 0)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(payload["runbooks"]), 10)
            self.assertTrue(all(r["markdown"].startswith("#") for r in payload["runbooks"]))


if __name__ == "__main__":
    unittest.main()
