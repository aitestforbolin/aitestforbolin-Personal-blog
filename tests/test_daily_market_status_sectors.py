import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
STANDARD_SECTORS = {
    "XLC",
    "XLY",
    "XLP",
    "XLE",
    "XLF",
    "XLV",
    "XLI",
    "XLB",
    "XLRE",
    "XLK",
    "XLU",
}


class DailyMarketStatusSectorTests(unittest.TestCase):
    def test_published_data_contains_all_standard_sectors(self):
        payload = json.loads((ROOT / "data" / "daily-market-status.json").read_text(encoding="utf-8"))
        rows = payload["markets"] if payload.get("schemaVersion") == 4 else payload["fallback"]["markets"]
        ids = {row["id"] for row in rows}
        self.assertTrue(STANDARD_SECTORS | {"SOX"} <= ids)

    def test_page_and_copy_share_complete_sector_groups(self):
        folder = ROOT / "daily-market-status"
        copy = (folder / "x-copy.js").read_text(encoding="utf-8")
        page = (folder / "daily-market-status.js").read_text(encoding="utf-8")
        for sector in STANDARD_SECTORS | {"SOX"}:
            self.assertIn(f'"{sector}"', copy)
        self.assertIn("briefing.sectors", page)

    def test_market_briefing_uses_only_the_published_snapshot(self):
        source = (ROOT / "daily-market-status" / "daily-market-status.js").read_text(encoding="utf-8")
        self.assertIn("data/daily-market-status.json", source)
        self.assertNotIn("chatgpt.site", source)
        self.assertNotIn("setInterval", source)
        self.assertNotIn("localStorage", source)

    def test_homepage_uses_independent_yahoo_quotes(self):
        source = (ROOT / "home-market-snapshot.js").read_text(encoding="utf-8")
        self.assertIn("wss://streamer.finance.yahoo.com/", source)
        self.assertIn("home-yahoo-quotes.json", source)
        for dependency in ("daily-market-status", "chatgpt.site", "tradingview.com"):
            self.assertNotIn(dependency, source)

    def test_legacy_market_price_writers_are_removed(self):
        self.assertFalse((ROOT / ".github" / "workflows" / "capture-gold-close-backup.yml").exists())
        self.assertFalse((ROOT / ".github" / "workflows" / "update-market-prices.yml").exists())
        self.assertFalse((ROOT / "scripts" / "update_market_prices.py").exists())
        workflow = (
            ROOT / ".github" / "workflows" / "build-market-briefing-packet.yml"
        ).read_text(encoding="utf-8")
        self.assertNotIn("workflow_run:", workflow)
        self.assertIn('cron: "15,30,45 22 * * 1-5"', workflow)


if __name__ == "__main__":
    unittest.main()
