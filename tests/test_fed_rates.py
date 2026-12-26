# 用途：验证 Fed SEP / CME FedWatch 快照结构与概率守恒性。
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "fed-rates-snapshot.json"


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


if __name__ == "__main__":
    unittest.main()
