---
name: cloud-daily-briefing-publisher
description: Research daily U.S. market commentary; the publisher merges Yahoo quotes automatically.
---

# Daily Market Commentary

## 1. Execution Contract
- Use GitHub Connector for every repository read and write. Preserve the 08:30 Asia/Shanghai schedule (submit by 09:15 when possible, without sacrificing research quality). X publication remains paused.
- Determine the latest completed NYSE regular session (09:30–16:00 ET close benchmark, covering the full 23/5 trade date from 21:00 ET the prior evening plus major post-close corporate events). Stop without publishing on Shanghai mornings after a weekend or U.S. exchange holiday with no new completed regular session. Do not read the previous briefing (`data/daily-market-status.json`) to decide whether to write.
- Read `market-briefing-data:data/market-briefing-packet.json` (equities-only) for target-session context only (`priceDate == asOf`). Missing, stale, partial or invalid quotes NEVER prevent research and writing; never repair quotes, calculate replacement returns or copy `markets`.
- Commit ONLY `data/market-briefing-commentary.json` with `{ asOf, previousTradingDate, publishedAt (+08:00 ISO), view, verdict, sourceAudit: { evidenceUrls } }` (no extra fields or `markets`).
- If research or submission fails, record failed status in `data/run-status.json` (`runDate`, `asOf`, `stage`, `reasonCode`) using commit prefix `"Finalize early market briefing status"`.

## 2. Research (2–3 focused searches)
- Include the full calendar date (with year) in every query. Read original articles, never search snippets.
- Use only tier-1 journalism and primary sources (Reuters, Bloomberg, WSJ, FT, AP, CNBC, Fed/Treasury/BLS/BEA releases, official company filings); reject SEO aggregators, blogs and syndicated copies. Record 2–4 verified independent URLs in `sourceAudit.evidenceUrls`.
- Search 1: U.S. closing recap, major indices vs. market breadth, and the 1–2 decisive sector/stock catalysts (trace Asia/Europe hours if the move began there).
- Search 2: Macro releases, Treasury curve & Fed rate expectations, and only the cross-asset moves (USD, oil, gold or BTC) that materially interacted with the day's story.
- Search 3: (Optional) Primary filings, official releases or overseas-session verification for any unresolved anomaly or conflicting move.

## 3. Editorial Standard (Reuters *Morning Bid* Style)
- **One Thesis, Ruthless Selection**: Identify the single core pricing tension or anomaly driving the tape (why a key level held/broke, or where money diverged beneath index headlines). Drop every asset, sector or stock that merely drifted or did not serve that main story—the quote table already shows the numbers. If no single major catalyst drove the session, state plainly: `无单一重大新增催化，由仓位轮动/观望即将公布的数据驱动。`
- **Voice & Length**: Keep `view` to **500–700 Chinese characters total** across the 3 paragraphs. Write like a veteran trading-desk columnist drafting a morning memo: calm, plain, causal, natural sentence rhythm, at most 2–3 intuitive anchor numbers per paragraph. Zero sell-side jargon, zero first-person hedging, zero forced parallel slogans, zero statistical-window or engineering disclaimers in prose.
- **`view` (array of 3 Chinese strings, keeping exact prefixes)**:
  - `市场指数与板块：` Explain what actually drove the session (from overseas hours through NY close/post-close) and where money truly went beneath index headlines (breadth/rotation + only the 1–2 sectors or stocks with verified catalysts).
  - `宏观资产（美股时段）：` Connect the macro/policy trigger → Fed expectations & Treasury yields → only the 1–2 cross-asset ripples that mattered. Explain why key levels held or broke rather than calling the roll of every asset.
  - `看法和观点：` Zero recap of paragraphs 1–2. Pinpoint what market consensus or habit yesterday's move just broke (or confirmed), the sharpest contradiction in current pricing, and the 1–2 decisive tests over the next 1–3 days (Beijing time) with clear directional stakes.
- **`verdict`**: One plain, crisp sentence (≤55 Chinese characters): `昨日属于：[核心主线]的一天，[真实资金格局]，[下一个决胜关口]。`
