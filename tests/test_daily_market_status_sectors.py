# 用途：检查早报行业分组、网页展示、首页行情及现行发布链路约定。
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
        rows = payload["markets"]
        ids = {row["id"] for row in rows}
        self.assertTrue(STANDARD_SECTORS | {"SOX"} <= ids)
        self.assertIn("VIX", ids)

    def test_page_and_copy_share_complete_sector_groups(self):
        folder = ROOT / "daily-market-status"
        copy = (folder / "x-copy.js").read_text(encoding="utf-8")
        page = (folder / "daily-market-status.js").read_text(encoding="utf-8")
        for sector in STANDARD_SECTORS | {"SOX"}:
            self.assertIn(f'"{sector}"', copy)
        self.assertIn("briefing.sectors", page)
        self.assertIn('"VIX", "VIX 恐慌指数"', copy)
        for obsolete in ("N225", "KOSPI", "CSI300", "HSI", "日经225", "恒生指数", "沪深300"):
            self.assertNotIn(obsolete, copy)
        html = (folder / "index.html").read_text(encoding="utf-8")
        self.assertIn('aria-label="核心指数"', html)
        self.assertNotIn("其他指数", html)

    def test_market_briefing_uses_only_the_published_snapshot(self):
        source = (ROOT / "daily-market-status" / "daily-market-status.js").read_text(encoding="utf-8")
        self.assertIn("data/daily-market-status.json", source)
        self.assertNotIn("chatgpt.site", source)
        self.assertNotIn("setInterval", source)
        self.assertNotIn("localStorage", source)

    def test_active_briefing_chain_is_equities_only(self):
        packet = (ROOT / "scripts" / "build_market_briefing_packet.py").read_text(encoding="utf-8")
        assembly = (ROOT / "scripts" / "assemble_market_briefing.py").read_text(encoding="utf-8")
        page = (ROOT / "daily-market-status" / "daily-market-status.js").read_text(encoding="utf-8")
        copy = (ROOT / "daily-market-status" / "x-copy.js").read_text(encoding="utf-8")
        html = (ROOT / "daily-market-status" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("MACROS =", packet)
        self.assertNotIn("macro_" + "asset", packet)
        self.assertNotIn("macro" + "Assets", assembly + page + copy)
        self.assertNotIn('id="macro-assets"', html)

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
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("push:", workflow)
        self.assertNotIn("schedule:", workflow)


    def test_daily_briefing_schedule_and_research_are_preserved(self):
        workflow = (ROOT / ".github/workflows/publish-x-manual.yml").read_text()
        skill = (ROOT / ".agents/skills/cloud-daily-briefing-publisher/SKILL.md").read_text()
        self.assertNotIn("validate_x_snapshot.py", workflow)
        self.assertIn("08:30 Asia/Shanghai", skill)
        self.assertIn("NEVER prevent research and writing", skill)
        self.assertIn("Do not read the previous briefing", skill)

    def test_daily_briefing_skill_is_compact_and_research_focused(self):
        skill = (ROOT / ".agents/skills/cloud-daily-briefing-publisher/SKILL.md").read_text()
        for phrase in ("2–3 focused searches", "Search 1:", "Search 2:", "Search 3:", "市场指数与板块", "宏观资产（美股时段）", "看法和观点", "market-briefing-commentary.json"):
            self.assertIn(phrase, skill)

    def test_daily_x_publication_pause_is_explicit_and_website_only(self):
        workflow = (ROOT / ".github/workflows/publish-x-manual.yml").read_text()
        self.assertNotIn("publish_x_post.py", workflow)
        self.assertNotIn("data/x-publish-request.json", workflow)
        self.assertIn("assemble_market_briefing.py", workflow)
        self.assertIn("send_gmail_notification.py", workflow)

if __name__ == "__main__":
    unittest.main()
