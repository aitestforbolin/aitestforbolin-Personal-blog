# 用途：测试《新发现》单期模式校验与中继发布脚本的增量归档、幂等保护、期号防倒退与防篡改逻辑。
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts import publish_new_findings as publisher


def make_edition(edition_id: str, slug: str, title: str, url: str) -> dict:
    return {
        "id": edition_id,
        "date": edition_id[:10],
        "items": [
            {
                "id": slug,
                "category": "日常工具",
                "reading_minutes": 3,
                "title": title,
                "summary": "用于自动化回归验证的简洁导语文本。",
                "evidence": "官方确认",
                "sections": [
                    {
                        "heading": "第一小节",
                        "paragraphs": ["第一段正文内容。", "第二段正文内容。"],
                    }
                ],
                "caveats": ["适用边界说明。"],
                "next_step": ["第一步验证动作。"],
                "sources": [{"title": "官方说明", "url": url}],
            }
        ],
    }


class PublishNewFindingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.target = self.root / "data" / "new-findings.json"
        self.archive_dir = self.root / "data" / "new-findings" / "archive"
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.base = make_edition(
            "2026-12-17-01",
            "first-topic",
            "第一期标题",
            "https://example.com/first",
        )
        self.target.write_text(
            json.dumps({"editions": [self.base]}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (self.archive_dir / "2026-12-17-01.json").write_text(
            json.dumps(self.base, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_candidate(self, editions: list[dict]) -> Path:
        path = self.root / "candidate.json"
        path.write_text(
            json.dumps({"editions": editions}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return path

    def test_publishes_single_new_edition_and_appends_archive(self) -> None:
        new_ed = make_edition(
            "2026-12-18-01",
            "second-topic",
            "第二期标题",
            "https://example.com/second",
        )
        candidate = self._write_candidate([new_ed])

        result = publisher.publish(candidate, self.target)

        self.assertTrue(result["changed"])
        self.assertEqual(result["edition_id"], "2026-12-18-01")
        self.assertEqual(result["slug"], "second-topic")
        self.assertEqual(result["count"], 2)

        saved = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual([e["id"] for e in saved["editions"]], ["2026-12-18-01"])

        index_path = self.root / "data" / "new-findings" / "index.json"
        archive_path = self.archive_dir / "2026-12-18-01.json"
        self.assertTrue(index_path.exists())
        self.assertTrue(archive_path.exists())
        index_data = json.loads(index_path.read_text(encoding="utf-8"))
        self.assertEqual(index_data["latestId"], "2026-12-18-01")
        self.assertEqual(index_data["count"], 2)
        self.assertEqual([e["id"] for e in index_data["editions"]], ["2026-12-18-01", "2026-12-17-01"])
        self.assertNotIn("item_count", index_data["editions"][0])

    def test_identical_latest_edition_is_idempotent_noop(self) -> None:
        candidate = self._write_candidate([deepcopy(self.base)])

        result = publisher.publish(candidate, self.target)

        self.assertFalse(result["changed"])
        self.assertEqual(result["edition_id"], "2026-12-17-01")
        self.assertTrue((self.root / "data" / "new-findings" / "index.json").exists())

    def test_tampered_existing_edition_is_rejected(self) -> None:
        tampered = deepcopy(self.base)
        tampered["items"][0]["title"] = "被篡改的旧标题"
        candidate = self._write_candidate([tampered])

        with self.assertRaisesRegex(ValueError, "不允许篡改"):
            publisher.publish(candidate, self.target)

    def test_older_edition_id_is_rejected(self) -> None:
        older = make_edition(
            "2026-12-16-01",
            "older-topic",
            "更早一期标题",
            "https://example.com/older",
        )
        candidate = self._write_candidate([older])

        with self.assertRaisesRegex(ValueError, "须晚于现有最新期"):
            publisher.publish(candidate, self.target)

    def test_multi_edition_candidate_is_rejected(self) -> None:
        new_ed = make_edition(
            "2026-12-18-01",
            "second-topic",
            "第二期标题",
            "https://example.com/second",
        )
        candidate = self._write_candidate([new_ed, deepcopy(self.base)])

        with self.assertRaisesRegex(ValueError, "须且仅须包含最新 1 期"):
            publisher.publish(candidate, self.target)

    def test_duplicate_title_slug_or_source_is_rejected(self) -> None:
        dup_source = make_edition(
            "2026-12-18-01",
            "second-topic",
            "不同标题但重复来源",
            "https://example.com/first",
        )
        with self.assertRaisesRegex(ValueError, "来源链接与历史期"):
            publisher.publish(self._write_candidate([dup_source]), self.target)

        dup_slug = make_edition(
            "2026-12-18-01",
            "first-topic",
            "全新标题",
            "https://example.com/second",
        )
        with self.assertRaisesRegex(ValueError, "条目键与历史期"):
            publisher.publish(self._write_candidate([dup_slug]), self.target)

        dup_title = make_edition(
            "2026-12-18-01",
            "second-topic",
            "第一期标题",
            "https://example.com/second",
        )
        with self.assertRaisesRegex(ValueError, "标题与历史期"):
            publisher.publish(self._write_candidate([dup_title]), self.target)


if __name__ == "__main__":
    unittest.main()
