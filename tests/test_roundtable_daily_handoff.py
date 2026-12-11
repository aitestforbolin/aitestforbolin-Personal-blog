# 用途：离线检验圆桌 daily 新稿件可由现有发布器接收，旧档位保持兼容。
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from publish_roundtable_episode import validate_publish_request


class DailyPublishHandoffTests(unittest.TestCase):
    def setUp(self):
        self.cast = {"A": {"voice": "zh-CN-YunxiNeural"},
                     "B": {"voice": "zh-CN-XiaoxiaoNeural"},
                     "C": {"voice": "zh-CN-YunjianNeural"}}
        self.req = {
            "schemaVersion": 1,
            "episodeId": "2026-12-11-daily",
            "date": "2026-12-11",
            "slot": "daily",
            "title": "测试",
            "dialogue": [{"speaker": ["A", "B", "C"][i % 3],
                          "section": "第一幕", "text": "内容"} for i in range(6)]
        }

    def test_daily_request_accepted(self):
        self.assertEqual(validate_publish_request(self.req, self.cast), [])

    def test_date_and_id_must_match(self):
        self.req["episodeId"] = "2026-12-10-daily"
        self.assertIn("daily episodeId must equal date + '-daily'",
                      validate_publish_request(self.req, self.cast))

    def test_old_slot_still_accepted(self):
        self.req["slot"] = "pilot"
        self.req["episodeId"] = "2026-12-11-pilot"
        self.assertEqual(validate_publish_request(self.req, self.cast), [])


if __name__ == "__main__":
    unittest.main()
