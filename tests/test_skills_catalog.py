import json
from pathlib import Path
import tempfile
import unittest

from scripts import build_skills_catalog as bundler


class SkillsCatalogTests(unittest.TestCase):
    def test_catalog_valid_and_contains_all_three_groups(self):
        catalog = bundler.build_catalog()
        errors = bundler.validate_catalog(catalog)
        self.assertEqual(errors, [], f"Skills catalog validation failed: {errors}")

        by_group = {}
        for item in catalog["skills"]:
            by_group.setdefault(item["group"], set()).add(item["name"])

        self.assertIn("x-download", by_group["local"])
        self.assertIn("code-change-review", by_group["local"])
        self.assertIn("hermes-daily-capture", by_group["local"])
        self.assertIn("model-fusion", by_group["global"])
        self.assertIn("community-scout", by_group["global"])
        self.assertIn("workflow-runbook", by_group["global"])
        self.assertIn("daily-capture", by_group["global"])
        self.assertNotIn("code-business-lens", by_group["global"])
        self.assertIn("new-findings-publisher", by_group["auto"])
        self.assertIn("site-verify-healer", by_group["auto"])

    def test_cli_writes_json_bundle(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir) / "skills-catalog.json"
            rc = bundler.main(["--output", str(out)])
            self.assertEqual(rc, 0)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(payload["skills"]), 10)
            self.assertTrue(payload["lastSynced"])


if __name__ == "__main__":
    unittest.main()
