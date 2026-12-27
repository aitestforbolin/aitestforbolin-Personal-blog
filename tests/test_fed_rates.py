# 用途：验证 Fed SEP / CME FedWatch 快照结构与概率守恒性。
import json
from pathlib import Path
import datetime as dt
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "fed-rates-snapshot.json"
sys.path.insert(0, str(ROOT / "scripts"))
import update_fed_rates  # noqa: E402


class FedRatesSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    def test_snapshot_top_level_contract(self):
        self.assertEqual(self.data["schemaVersion"], 1)
        self.assertEqual(self.data["status"], "ok")
        self.assertIn("policyRate", self.data)
        self.assertIn("sep", self.data)
        self.assertIn("fedwatch", self.data)

    def test_sep_summary_and_dotplot(self):
        sep = self.data["sep"]
        self.assertGreaterEqual(len(sep["table"]), 5)
        self.assertGreaterEqual(len(sep["dotPlot"]["points"]), 10)
        summary = sep["summary"]
        self.assertTrue(summary["focusYear"])
        self.assertGreater(summary["focusMedian"], 0)
        self.assertGreater(summary["longerRunMedian"], 0)
        self.assertGreater(summary["participants"], 0)

    def test_fedwatch_probabilities_sum_near_100(self):
        meetings = self.data["fedwatch"]["meetings"]
        self.assertGreaterEqual(len(meetings), 4)
        for m in meetings:
            with self.subTest(meeting=m["date"]):
                total = sum(b["prob"] for b in m["buckets"])
                self.assertAlmostEqual(total, 100.0, delta=0.6)
                tri = m["easeProb"] + m["noChangeProb"] + m["hikeProb"]
                self.assertAlmostEqual(tri, 100.0, delta=0.3)
                self.assertIsNotNone(m["topBucket"])

    def test_first_meeting_bootstraps_from_next_anchor_month(self):
        # 2026-12 has a meeting, 2027-01 has a meeting on Jan 27, 2027-02 has no meeting (anchor).
        # CME methodology back-solves Jan pre-meeting rate from ZQF27 & ZQG27 rather than using static EFFR.
        meetings = [
            (dt.date(2026, 12, 9), True),
            (dt.date(2027, 1, 27), False),
            (dt.date(2027, 3, 17), True),
            (dt.date(2027, 4, 28), False),
        ]
        fake_prices = {
            (2026, 12): ("ZQZ26", "ZQZ26.CBT", 95.93, "2026-12-24"),
            (2027, 1): ("ZQF27", "ZQF27.CBT", 95.83, "2026-12-24"),
            (2027, 2): ("ZQG27", "ZQG27.CBT", 95.645, "2026-12-24"),
            (2027, 3): ("ZQH27", "ZQH27.CBT", 95.56, "2026-12-24"),
            (2027, 4): ("ZQJ27", "ZQJ27.CBT", 95.455, "2026-12-24"),
        }

        def fake_fetch(year, month):
            return fake_prices[(year, month)]

        with patch.object(update_fed_rates, "fetch_zq_contract", side_effect=fake_fetch):
            res = update_fed_rates.compute_fedwatch(
                all_meetings=meetings,
                effr=4.14,
                target_lower=4.0,
                target_upper=4.25,
                today=dt.date(2026, 12, 26),
            )

        jan = res["meetings"][0]
        mar = res["meetings"][1]
        # Back-solved s_jan = (31*4.17 - 4*4.355)/27 = 4.1425926 -> hike prob = 85.0% (not 86.0% from static 4.14)
        self.assertAlmostEqual(jan["hikeProb"], 85.0, delta=0.1)
        self.assertAlmostEqual(jan["noChangeProb"], 15.0, delta=0.1)
        mar_buckets = {b["rangeBps"]: b["prob"] for b in mar["buckets"]}
        self.assertAlmostEqual(mar_buckets["400-425"], 3.7, delta=0.1)
        self.assertAlmostEqual(mar_buckets["425-450"], 32.3, delta=0.1)
        self.assertAlmostEqual(mar_buckets["450-475"], 64.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
