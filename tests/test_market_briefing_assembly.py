# 用途：验证行情缺失或过期时保留分析，并在行情有效时原样合并数据。
import sys
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from assemble_market_briefing import assemble
import assemble_market_briefing as publisher


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.comment = {"asOf": "2026-12-02", "previousTradingDate": "2026-12-01",
                        "publishedAt": "2026-12-03T08:30:00+08:00",
                        "view": ["市场", "宏观", "观点"], "verdict": "总结"}

    def test_missing_packet_keeps_commentary_and_market_shape(self):
        result = assemble(self.comment, {})
        self.assertEqual(result["view"], self.comment["view"])
        self.assertEqual(result["markets"], [])
        self.assertEqual(set(result), {
            "asOf", "previousTradingDate", "publishedAt", "source",
            "markets", "view", "verdict",
        })

    def test_stale_packet_is_not_presented_as_current(self):
        result = assemble(self.comment, {"tradingDate": "2026-12-01",
            "markets": [{"id": "SPX", "price": 999}]})
        self.assertEqual(result["markets"], [])

    def test_current_rows_are_preserved_without_recalculation(self):
        row = {"id": "SPX", "symbol": "^GSPC", "price": 100,
            "priceDate": "2026-12-02", "previousCloseDate": "2026-12-01",
            "changePercent": 1.23}
        result = assemble(self.comment, {"tradingDate": "2026-12-02", "previousTradingDate": "2026-12-01", "markets": [row]})
        self.assertEqual(result["markets"][0], row)

    def test_mismatched_previous_close_date_is_rejected(self):
        good = {"id": "SPX", "symbol": "^GSPC", "price": 100,
            "priceDate": "2026-12-02", "previousCloseDate": "2026-12-01",
            "changePercent": 1.23}
        bad = {"id": "SOX", "symbol": "^SOX", "price": 200,
            "priceDate": "2026-12-02", "previousCloseDate": "2026-11-30",
            "changePercent": -2.91}
        result = assemble(self.comment, {
            "tradingDate": "2026-12-02", "previousTradingDate": "2026-12-01",
            "markets": [good, bad],
        })
        self.assertEqual(result["markets"], [good])
        # Packet-level previousTradingDate mismatch drops all markets while preserving commentary.
        bad_packet = assemble(self.comment, {
            "tradingDate": "2026-12-02", "previousTradingDate": "2026-11-30",
            "markets": [good],
        })
        self.assertEqual(bad_packet["markets"], [])
        self.assertEqual(bad_packet["view"], self.comment["view"])

    def test_assembly_does_not_claim_publication_before_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data/market-briefing-commentary.json").write_text(
                json.dumps(self.comment), encoding="utf-8"
            )
            status = root / "data/run-status.json"
            status.write_text('{"status": "failed"}\n', encoding="utf-8")
            with patch.object(publisher, "ROOT", root), patch.object(
                publisher.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "git")
            ):
                publisher.main()
            snapshot = json.loads((root / "data/daily-market-status.json").read_text())
            archive = json.loads((root / "data/daily-market-status/archive/2026-12-02.json").read_text())
            self.assertEqual(snapshot, archive)
            self.assertEqual(json.loads(status.read_text()), {"status": "failed"})

    def test_structured_briefing_payload_is_preserved(self):
        structured = {
            "asOf": "2026-12-24",
            "previousTradingDate": "2026-12-23",
            "publishedAt": "2026-12-25T08:30:00+08:00",
            "verdict": "贸易休战托底买盘扩散，芯片出口限制仍是焦点。",
            "briefing": {
                "items": [
                    {
                        "title": "买盘扩散但半导体分化",
                        "lead": "纽交所上涨家数接近下跌家数的四倍，通信领涨而费城半导体收跌。",
                        "bullets": [
                            {"label": "为什么重要", "text": "资金开始从单核科技向更广泛板块轮动。"},
                        ],
                    }
                ],
                "sources": ["Axios Markets", "Reuters Morning Bid", "Opening Bell Daily"],
            },
        }
        result = assemble(structured, {})
        self.assertEqual(result["briefing"], structured["briefing"])
        self.assertNotIn("view", result)
        self.assertEqual(result["verdict"], structured["verdict"])


