# 用途：验证美国宏观日历快照脚本的 USD 筛选、看板指标放行、北京时间转换、去 Actual 与幂等写入逻辑。
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from scripts import update_us_macro_calendar as cal


class UsMacroCalendarTests(unittest.TestCase):
    def test_filters_usd_groups_series_and_strips_actual(self):
        rows = [
            {
                "title": "Core PCE Price Index m/m",
                "country": "USD",
                "date": "2026-12-23T08:30:00-05:00",
                "impact": "High",
                "forecast": "0.2%",
                "previous": "0.3%",
                "actual": "0.2%",
            },
            {
                "title": "Personal Spending m/m",
                "country": "USD",
                "date": "2026-12-23T08:30:00-05:00",
                "impact": "Low",
                "forecast": "0.3%",
                "previous": "0.3%",
            },
            {
                "title": "Unemployment Claims",
                "country": "USD",
                "date": "2026-12-23T08:30:00-05:00",
                "impact": "Low",
                "forecast": "190K",
                "previous": "181K",
            },
            {
                "title": "Crude Oil Inventories",
                "country": "USD",
                "date": "2026-12-23T10:30:00-05:00",
                "impact": "Low",
                "forecast": "-0.9M",
                "previous": "-2.1M",
            },
            {
                "title": "GDP m/m",
                "country": "CAD",
                "date": "2026-12-23T08:30:00-05:00",
                "impact": "High",
                "forecast": "0.2%",
                "previous": "-0.3%",
            },
        ]
        now = datetime(2026, 12, 27, 3, 0, 0, tzinfo=timezone.utc)
        payload = cal.build_calendar_payload(rows, now=now)

        self.assertEqual(payload["schemaVersion"], 2)
        self.assertEqual(payload["status"], "healthy")
        self.assertEqual(payload["timezone"], "Asia/Shanghai")
        self.assertEqual(len(payload["events"]), 2)

        by_title = {e["title"]: e for e in payload["events"]}
        self.assertIn("美国PCE / 个人消费与收入", by_title)
        self.assertIn("美国每周初请失业金", by_title)

        pce = by_title["美国PCE / 个人消费与收入"]
        self.assertEqual(pce["scheduledAt"], "2026-12-23T21:30:00+08:00")
        self.assertEqual(pce["stars"], 5)
        self.assertEqual([m["label"] for m in pce["metrics"]], ["核心PCE环比", "个人消费支出(PCE)环比"])
        for metric in pce["metrics"]:
            self.assertNotIn("actual", metric)

    def test_write_snapshot_skips_when_events_unchanged(self):
        rows = [
            {
                "title": "Unemployment Claims",
                "country": "USD",
                "date": "2026-12-23T08:30:00-05:00",
                "impact": "Low",
                "forecast": "190K",
                "previous": "181K",
            }
        ]
        t1 = datetime(2026, 12, 27, 0, 0, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc)
        p1 = cal.build_calendar_payload(rows, now=t1)
        p2 = cal.build_calendar_payload(rows, now=t2)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "us-macro-calendar.json"
            self.assertTrue(cal.write_snapshot_if_changed(p1, out))
            first_text = out.read_text(encoding="utf-8")
            self.assertFalse(cal.write_snapshot_if_changed(p2, out))
            self.assertEqual(out.read_text(encoding="utf-8"), first_text)

            rows[0]["forecast"] = "195K"
            p3 = cal.build_calendar_payload(rows, now=t2)
            self.assertTrue(cal.write_snapshot_if_changed(p3, out))
            saved = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(saved["events"][0]["metrics"][0]["forecast"], "195K")


if __name__ == "__main__":
    unittest.main()
