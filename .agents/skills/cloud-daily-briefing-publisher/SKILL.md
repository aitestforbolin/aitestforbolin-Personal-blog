---
name: cloud-daily-briefing-publisher
description: Produce and publish a concise, evidence-led daily U.S. market briefing from the validated Yahoo Finance packet.
---

# Cloud Daily Briefing Publisher

## Red lines
- Use the GitHub Connector for every repository read and write; never use local Git, CLI or another write path.
- Never overwrite an existing daily archive or an existing terminal run status for the same Shanghai run date.
- Fail fast on a missing, stale, wrong-session or invalid packet; never repair market data by browsing Yahoo pages.
- Commit the current briefing and its immutable archive atomically by 09:15 Asia/Shanghai.
- X is currently paused; after the atomic briefing-and-archive commit, stop immediately and leave status finalization and email notification to downstream GitHub Actions.

## Run
- Interpret run dates in Asia/Shanghai and target the latest fully completed U.S. trading session.
- Read main:data/daily-market-status.json, main:data/run-status.json and market-briefing-data:data/market-briefing-packet.json.
- Compare the target session with the published asOf. If no new session exists, do not change the briefing or archive.
- Before writing no_new_session, preserve any same-run terminal or downstream status; if one exists, stop without changing it.
- Otherwise write status=no_new_session, stage=done, null publication fields, reasonCode=market_closed or already_current, and an ISO +08:00 updatedAt.
- Set runDate to the current Shanghai calendar date and asOf to the latest completed U.S. trading date.
- Keep publication fields null for no_new_session and failed statuses.
- Use commit message prefix: Finalize early market briefing status.

## Packet and market data
- Require packet schemaVersion=6, source=Yahoo Finance, matching latest tradingDate and previousTradingDate, timezone-aware generatedAt, validation.complete=true and empty validation.criticalErrors.
- Require exactly 16 market rows and 7 macroAssets rows with the expected IDs, Yahoo symbols and units.
- Set the published asOf and previousTradingDate from the packet's tradingDate and previousTradingDate.
- Set publishedAt to the actual ISO timestamp with +08:00.
- Core indices and sectors keep the existing completed U.S. daily-close comparison; dates must match tradingDate and previousTradingDate.
- Treat the 7 macroAssets only as U.S. equity-session observations: Yahoo 5-minute bar open at 09:30 ET through the 15:55 bar close representing 16:00 ET.
- Use session.startPrice, session.endPrice and session.changePercent; for Treasury yields also validate and display session.changeBp=(endPrice-startPrice)*100.
- Each macro row must contain session.available=true with exact 09:30–16:00 ET timestamps and the 5-minute basis, or session.available=false with a reason.
- Missing macro-session data is unavailable; never substitute daily prices or daily percentage changes.
- Keep packet SHA, generatedAt, tradingDate and criticalErrors in sourceAudit. Do not change the canonical packet.
- On packet failure, write only a failed run status with stage=packet, reasonCode=packet_missing, packet_wrong_session or packet_invalid, null publication fields and actual +08:00 updatedAt; use the required status commit prefix, then stop.

## Research and writing
### Research
- Read the full packet first. Identify the largest moves, breaks of important levels and cross-asset divergences; list 3–5 questions that need explanation.
- Make 2–3 focused searches.
- Search 1: full date + major indices + leading/lagging key stocks for the closing recap; prioritize Reuters, AP, CNBC and Yahoo Finance.
- Search 2: full date + macro data, interest rates and Federal Reserve context.
- Search 3: investigate only the unresolved moves that matter.
- Open and read original articles, not search snippets. Verify publication dates, event timing, company catalysts and the direction of each reported move.
- Record at least 2–3 independent source URLs in sourceAudit.evidenceUrls; prefer first-party evidence for company or policy claims.
- Reconcile reports against market data. If directions conflict, check dates and observation periods first; never copy an unsupported attribution.
- Internally distill the main driver, leading/lagging sector catalysts, rate context, market breadth/volume, after-hours moves and 2–3 key events in the next 1–3 days with exact dates. Do not publish this working list verbatim.

### Three-paragraph view
- Write exactly three Chinese paragraphs in view, using the following prefixes.
- 市场指数与板块：lead with the market's main theme, then explain its verified cause; discuss only the 2–3 most important sectors. Name an individual stock only with its specific verified catalyst.
- 宏观资产（美股时段）：lead with the most important macro signal, such as a Treasury basis-point move or key level; explain the data or expectations behind it and connect it to U.S. equities.
- 看法和观点：give one qualitative judgment, interpret one anomaly or divergence, then name 2–3 specific events to watch over the next 1–3 days with dates.
- Every sentence must add information that cannot be obtained by reading the quote table alone. Delete sentences that merely repeat prices or percentages.
- Use only the most relevant numbers, normally 1–2 decimal places; do not list every instrument.
- Never expose internal terms such as Packet, schema, JSON, window or validation in the published Chinese copy.
- Do not state unsupported causal claims or unverified FedWatch probabilities.
- If there is no single major new catalyst, say plainly: 无单一重大新增催化，由仓位轮动/观望某项即将公布的数据驱动。 Do not invent a catalyst to fill space.
- Write verdict as one sentence, at most 60 Chinese characters: 昨日属于：[主因]的一天，[市场结果]，[下一个风险或关口]。 Do not repeat the 看法和观点 paragraph.

## Publish and failure
- Publish schemaVersion=4 with asOf, previousTradingDate, publishedAt, source, markets, macroAssets, view, verdict and sourceAudit.
- Keep all 23 source rows unchanged from the packet; preserve explicit macro-session unavailability.
- Run scripts/validate_x_snapshot.py. Confirm the target archive does not exist.
- Atomically commit identical finalized content to main:data/daily-market-status.json and main:data/daily-market-status/archive/YYYY-MM-DD.json.
- Never publish partial, stale or late content; never overwrite an archive.
- Set briefing_generation_failed and do not publish only if source/data reconciliation remains contradictory after checking dates, or no reliable closing-market recap can be found after the focused searches.
- A day without a single major catalyst is not a failure.
- For generation failure, write only status=failed, stage=briefing, reasonCode=briefing_generation_failed; for commit failure use stage=commit and reasonCode=briefing_commit_failed.
- Preserve existing terminal statuses and archives.
- Keep the scheduled-task response short: state the target trading date and whether the briefing commit succeeded or the specific failure reason.