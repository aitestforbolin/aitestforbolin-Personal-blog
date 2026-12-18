# 用途：测试《新发现》中继发布脚本的增量校验、幂等保护与历史防篡改逻辑。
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
        self.target.parent.mkdir(parents=True, exist_ok=True)
        self.base = [
            make_edition(
                "2026-12-17-01",
                "first-topic",
                "第一期标题",
                "https://example.com/first",
            )
        ]
        self.target.write_text(
            json.dumps({"editions": self.base}, ensure_ascii=False, indent=2) + "\n",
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

    def test_prepends_new_edition_and_syncs_archive(self) -> None:
        new_ed = make_edition(
            "2026-12-18-01",
            "second-topic",
            "第二期标题",
            "https://example.com/second",
        )
        candidate = self._write_candidate([new_ed] + deepcopy(self.base))

        result = publisher.publish(candidate, self.target)

        self.assertTrue(result["changed"])
        self.assertEqual(result["edition_id"], "2026-12-18-01")
        self.assertEqual(result["slug"], "second-topic")
        self.assertEqual(result["count"], 2)

        saved = json.loads(self.target.read_text(encoding="utf-8"))
        self.assertEqual([e["id"] for e in saved["editions"]], ["2026-12-18-01", "2026-12-17-01"])

        index_path = self.root / "data" / "new-findings" / "index.json"
        archive_path = self.root / "data" / "new-findings" / "archive" / "2026-12-18-01.json"
        self.assertTrue(index_path.exists())
        self.assertTrue(archive_path.exists())
        index_data = json.loads(index_path.read_text(encoding="utf-8"))
        self.assertEqual(index_data["latestId"], "2026-12-18-01")
        self.assertEqual(index_data["count"], 2)

    def test_identical_latest_edition_is_idempotent_noop(self) -> None:
        candidate = self._write_candidate(deepcopy(self.base))

        result = publisher.publish(candidate, self.target)

        self.assertFalse(result["changed"])
        self.assertEqual(result["edition_id"], "2026-12-17-01")
        self.assertTrue((self.root / "data" / "new-findings" / "index.json").exists())

    def test_tampered_history_is_rejected(self) -> None:
        tampered_base = deepcopy(self.base)
        tampered_base[0]["items"][0]["title"] = "被篡改的旧标题"
        new_ed = make_edition(
            "2026-12-18-01",
            "second-topic",
            "第二期标题",
            "https://example.com/second",
        )
        candidate = self._write_candidate([new_ed] + tampered_base)

        with self.assertRaisesRegex(ValueError, "过去各期必须原样保留"):
            publisher.publish(candidate, self.target)

    def test_duplicate_title_or_source_is_rejected(self) -> None:
        dup_source = make_edition(
            "2026-12-18-01",
            "second-topic",
            "不同标题但重复来源",
            "https://example.com/first",
        )
        candidate = self._write_candidate([dup_source] + deepcopy(self.base))

        with self.assertRaisesRegex(ValueError, "共用来源"):
            publisher.publish(candidate, self.target)


if __name__ == "__main__":
    unittest.main()
