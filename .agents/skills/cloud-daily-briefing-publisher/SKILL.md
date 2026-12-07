---
name: cloud-daily-briefing-publisher
description: Research daily U.S. market commentary; the publisher merges Yahoo quotes automatically.
---

# Daily market commentary

## Execution
- Use GitHub Connector for every repository read and write.
- Determine the latest completed NYSE session from the U.S. exchange calendar and current time. Official 09:30–16:00 ET regular-session closes remain the sole benchmark, even under 23/5 trading (where a trade date begins at 21:00 ET the prior evening, covering Asia and Europe hours). On Shanghai mornings following an exchange holiday/weekend with no new completed regular session, stop without publishing.
- Do not read the previous briefing (data/daily-market-status.json) to decide whether to write.
- Read market-briefing-data:data/market-briefing-packet.json for research context only. Missing, stale, partial or invalid quotes NEVER prevent research and writing. Never repair quotes by browsing, calculate replacement index returns or copy numeric rows.
- Treasury yields use Yahoo's own regular trading period, not the U.S. equity 09:30–16:00 window. State actual observed times when discussing them; never claim all macro observations share one interval.
- Treat only rows for the target session as current. Use news to research when quotes are unavailable; never present old quotes as current.
- Preserve the existing 08:30 Asia/Shanghai schedule. Submit by 09:15 when possible, but do not abandon research because of a missed deadline.
- Do not run validate_x_snapshot.py or request a downstream briefing review.
- X publication remains paused.

## Research and writing
### Research
- Read the full packet first. Identify the largest moves, breaks of important levels and cross-asset divergences; list 3–5 questions that need explanation.
- Cover the full 23/5 trade date (prior day 21:00 ET through 16:00 ET close, plus major post-close corporate filings or events before writing). If the decisive move began during Asia or Europe hours, trace that overseas catalyst instead of forcing attribution onto minor U.S.-hours headlines.
- Make 2–3 focused searches; use the full calendar date, including year, in each query.
- Search 1: full date + major indices + market breadth + leading/lagging key stocks for the closing recap; prioritize Reuters, AP, CNBC and Yahoo Finance.
- Search 2: full date + macro data, Treasury yields across maturities, Federal Reserve rate expectations, dollar, gold and oil/crypto context.
- Search 3: investigate only unresolved moves, overseas-session catalysts or primary filings/releases that matter.
- Open and read original articles, not search snippets. Verify publication dates, event timing, company catalysts and reported market direction.
- Record at least 2–3 independent source URLs in sourceAudit.evidenceUrls; prefer first-party evidence for company and policy claims, and do not count syndicated copies as independent sources.
- Reconcile news with market data. If directions conflict, check dates and observation periods first; never copy an unsupported attribution.
- Internally map the economic transmission chain: what happened → how growth/inflation or Fed rate-path expectations shifted → how yields, the dollar and commodities reacted → where equity money flowed (mega-cap weights vs. the broader market). Also note major after-close catalysts and the 1–2 most decisive events over the next 1–3 days. Do not publish this working list verbatim.

### Three-paragraph view
- Write in the spirit of Reuters *Morning Bid*: deep on economic mechanism, effortless to read. Explain how the financial machine moved in plain, vivid Chinese.
- Readability rules (strictly enforced):
  - Open every paragraph with a crisp, contrast-driven topic sentence (under ~35 Chinese characters) that states the core tension of the day.
  - Keep sentences short and direct. Avoid long European-style multi-clause sentences.
  - Ban sell-side jargon (such as 分子端/分母端, 久期轮动, 牛市陡峭化/熊平, 去拥挤度, 风险溢价重估). Translate mechanisms into concrete market behavior—who bought or sold what, why expectations changed, and where the money went.
  - Ban first-person phrases and empty hedging (such as 我的理解是, 我倾向于, 更合适的判断是, 尚不能把…等同于, 尚不足以说明). State verified mechanisms directly.
- Write exactly three Chinese paragraphs in view, using these prefixes:
- 市场指数与板块：open with the core market tension, then explain the verified catalyst (including whether it started in Asia/Europe hours or escalated after the close). Contrast index-level moves with underlying market breadth (e.g., mega-cap drag vs. advancing stocks, defensive vs. rate-sensitive rotation) so the reader sees where money actually went. Discuss only the 2–3 most telling sectors; name an individual stock only with its verified catalyst.
- 宏观资产（美股时段）：trace the cross-asset chain rather than listing isolated moves. Show how economic data or policy signals shifted near-term vs. further-out Fed expectations, why short- and long-end Treasury yields moved as they did (noting key levels), and how that rippled into the dollar, gold, oil or bitcoin. When packet macro rows are unavailable, describe verified directions and levels from reporting without inventing exact table closes.
- 看法和观点：do NOT repeat the price action or breadth facts from paragraphs 1–2. Structure this paragraph in three steps: (1) state what recent market assumption or habit yesterday's cross-asset move just broke or confirmed; (2) pinpoint the sharpest current tension in pricing (e.g., bond traders pricing a slowdown while the Fed faces an upcoming decision before key inflation data); (3) highlight the 1–2 most decisive catalysts over the next 1–3 days (giving Beijing time, with ET where helpful) as concrete `if X → then Y` scenarios rather than a calendar list.
- Every sentence must add causal or structural insight beyond the quote table; delete sentences that merely repeat prices or percentages.
- Use only anchor numbers that aid intuition (normally 1–2 decimal places); do not list every instrument.
- Never expose Packet, schema, JSON, window, validation or other internal engineering terms in the published Chinese copy.
- Do not state unsupported causal claims or unverified FedWatch probabilities.
- If there is no single major new catalyst, say plainly: 无单一重大新增催化，由仓位轮动/观望某项即将公布的数据驱动。 Do not invent a catalyst.
- Write verdict as one plain-spoken sentence, at most 60 Chinese characters: 昨日属于：[核心矛盾或主因]的一天，[谁涨谁跌的真实格局]，[下一个决定性关口]。 Do not repeat the 看法和观点 paragraph verbatim.



## Submit commentary only
- Do not add format-version fields or version-based branches. Use the single documented field layout.
- Commit only data/market-briefing-commentary.json, using GitHub Connector.
- Fields: asOf=target U.S. session YYYY-MM-DD, previousTradingDate=preceding session, publishedAt=actual ISO +08:00, view=the three paragraphs, verdict=one sentence, sourceAudit={evidenceUrls:[verified source URLs]}.
- Do not copy markets or macroAssets. The GitHub publisher reads the canonical packet itself and merges usable target-session rows into the existing website format.
- No numeric packet problem cancels commentary. The publisher displays missing prices as unavailable.
- The publisher saves current and archive together, records result and emails it; no post-publication content review.
- Re-running a session may replace its current briefing and archive. Partial quotes never block publication.
- If research or submission itself fails, record failed status in data/run-status.json with actual runDate, asOf, stage and reasonCode, using commit prefix "Finalize early market briefing status". This triggers the existing failure-mail path.
