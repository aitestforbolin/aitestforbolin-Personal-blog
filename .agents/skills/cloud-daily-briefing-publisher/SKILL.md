---
name: cloud-daily-briefing-publisher
description: Research daily U.S. market commentary; the publisher merges Yahoo quotes automatically.
---

# Daily market commentary

## Execution
- Use GitHub Connector for every repository read and write.
- Determine the latest completed NYSE session from the U.S. exchange calendar and current time. On Shanghai mornings following an exchange holiday/weekend with no new session, stop without publishing.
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
- Make 2–3 focused searches; use the full calendar date, including year, in each query.
- Search 1: full date + major indices + leading/lagging key stocks for the closing recap; prioritize Reuters, AP, CNBC and Yahoo Finance.
- Search 2: full date + macro data, interest rates and Federal Reserve context.
- Search 3: investigate only unresolved moves that matter.
- Open and read original articles, not search snippets. Verify publication dates, event timing, company catalysts and reported market direction.
- Record at least 2–3 independent source URLs in sourceAudit.evidenceUrls; prefer first-party evidence for company and policy claims, and do not count syndicated copies as independent sources.
- Reconcile news with market data. If directions conflict, check dates and observation periods first; never copy an unsupported attribution.
- Internally distill the main driver, leading/lagging sector catalysts, rate context, market breadth/volume, after-hours moves and 2–3 key events in the next 1–3 days with exact dates. Do not publish this working list verbatim.

### Three-paragraph view
- Write exactly three Chinese paragraphs in view, using these prefixes.
- 市场指数与板块：lead with the main market theme, then explain its verified cause; discuss only the 2–3 most important sectors. Name an individual stock only with its specific verified catalyst.
- 宏观资产（美股时段）：lead with the most important macro signal, such as a Treasury basis-point move or key level; explain the data or expectations behind it and connect it to U.S. equities.
- 看法和观点：give one qualitative judgment, interpret one anomaly or divergence, then name 2–3 specific events to watch over the next 1–3 days with dates.
- Every sentence must add information that cannot be obtained by reading the quote table alone; delete sentences that merely repeat prices or percentages.
- Use only the most relevant numbers, normally 1–2 decimal places; do not list every instrument.
- Never expose Packet, schema, JSON, window, validation or other internal engineering terms in the published Chinese copy.
- Do not state unsupported causal claims or unverified FedWatch probabilities.
- If there is no single major new catalyst, say plainly: 无单一重大新增催化，由仓位轮动/观望某项即将公布的数据驱动。 Do not invent a catalyst.
- Write verdict as one sentence, at most 60 Chinese characters: 昨日属于：[主因]的一天，[市场结果]，[下一个风险或关口]。 Do not repeat the 看法和观点 paragraph.



## Submit commentary only
- Do not add format-version fields or version-based branches. Use the single documented field layout.
- Commit only data/market-briefing-commentary.json, using GitHub Connector.
- Fields: asOf=target U.S. session YYYY-MM-DD, previousTradingDate=preceding session, publishedAt=actual ISO +08:00, view=the three paragraphs, verdict=one sentence, sourceAudit={evidenceUrls:[verified source URLs]}.
- Do not copy markets or macroAssets. The GitHub publisher reads the canonical packet itself and merges usable target-session rows into the existing website format.
- No numeric packet problem cancels commentary. The publisher displays missing prices as unavailable.
- The publisher saves current and archive together, records result and emails it; no post-publication content review.
- Re-running a session may replace its current briefing and archive. Partial quotes never block publication.
- If research or submission itself fails, record failed status in data/run-status.json with actual runDate, asOf, stage and reasonCode, using commit prefix "Finalize early market briefing status". This triggers the existing failure-mail path.
