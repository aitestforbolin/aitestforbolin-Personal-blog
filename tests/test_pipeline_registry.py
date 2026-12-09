# 用途：检查链路登记是否覆盖全部工作流、脚本与技能，以及 README 地图是否同步。
import unittest
from pathlib import Path

from scripts import build_pipeline_map


class PipelineRegistryTest(unittest.TestCase):
    def test_registry_covers_all_workflows_scripts_and_skills(self) -> None:
        registry = build_pipeline_map.load_registry()
        errors = build_pipeline_map.validate_registry(registry)
        self.assertEqual(
            errors,
            [],
            msg="Pipeline registry drift detected:\n" + "\n".join(errors),
        )

    def test_readme_pipeline_map_is_in_sync(self) -> None:
        registry = build_pipeline_map.load_registry()
        expected_block = build_pipeline_map.render_readme_section(registry)
        current_readme = Path(build_pipeline_map.README_PATH).read_text(
            encoding="utf-8"
        )
        synced = build_pipeline_map.sync_readme(current_readme, expected_block)
        self.assertEqual(
            current_readme,
            synced,
            msg="README.md pipeline map is out of date. Run: python scripts/build_pipeline_map.py",
        )


if __name__ == "__main__":
    unittest.main()
