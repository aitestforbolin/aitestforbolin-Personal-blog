---
name: cloud-daily-briefing-publisher
description: Produce and publish an evidence-led daily U.S. market briefing from the validated Yahoo Finance packet.
---

# Cloud Daily Briefing Publisher

## Red lines
- Use the GitHub Connector for every repository read and write; never use local Git, CLI or another write path.
- Never overwrite an existing daily archive or a same-run terminal status.
- Fail fast on a missing, stale, wrong-session or invalid packet; never browse Yahoo pages to repair market data.
- Commit the current briefing and immutable archive atomically by 09:15 Asia/Shanghai.
- X is paused; after the atomic briefing-and-archive commit, stop immediately; downstream GitHub Actions records website-only success with reasonCode = "x_publication_paused" and handles email notification.

## Run
- Use Asia/Shanghai for run dates and target the latest fully completed U.S. trading session.
- Run once on each U.S. trading day at 08:30 Asia/Shanghai.
- Read main:data/daily-market-status.json, main:data/run-status.json and market-briefing-data:data/market-briefing-packet.json.
- Compare the target session with the published asOf. If no new session exists, do not change the briefing or archive.
- Before writing no_new_session, preserve a same-run status with the same runDate and asOf if it has a briefingCommit, a downstream stage, or terminal success/no_new_session; stop unchanged.
- Otherwise write schemaVersion: 1, current Shanghai runDate, target asOf, status=no_new_session, stage=done, null briefingCommit/xPostId/xPostUrl, reasonCode=market_closed or already_current, and actual ISO +08:00 updatedAt.
- Do not replace an existing success or no_new_session status for the same run date with failed.
- Use commit message prefix: Finalize early market briefing status.

## Packet and market data
- Require packet schemaVersion: 11, source=Yahoo Finance, target tradingDate and previousTradingDate, timezone-aware generatedAt, validation.complete=true and empty validation.criticalErrors.
- Require exactly 16 market rows and 7 macroAssets rows with the expected IDs, Yahoo symbols and units.
- Confirm tradingDate is the latest completed U.S. session and previousTradingDate is its preceding completed session.
- The 16 core-index and sector rows retain completed U.S. daily-close comparisons; dates must match tradingDate and previousTradingDate.
- Validate each market symbol, price, previous close, change and comparison basis against the packet; do not introduce another numeric provider.
- The 7 macroAssets are interval-only: each row contains id, symbol, unit and session, with no daily close, previous close, daily date or daily percentage fields.
- Use Yahoo intraday observations within the U.S. equity-session target of 09:30–16:00 ET: 1-minute bars for Treasury yields and 5-minute bars for DXY, Brent, COMEX gold and BTC.
- Choose the first usable opening observation from 09:30–10:00 ET, preferring the bar open; if only its close is usable, record that actual close time. Choose the last usable bar close from 15:30–16:00 ET.
- Preserve actual startAt/endAt timestamps and bar labels. Never relabel an observation as 09:30 or 16:00 when its recorded time differs.
- Calculate session.changePercent=(endPrice/startPrice-1)*100. For Treasury yields also calculate session.changeBp=(endPrice-startPrice)*100 and display both bp and relative percentage.
- An available session must use changeBasis=yahoo_intraday_us_equity_session, the correct 1m/5m interval and valid endpoint prices, timestamps and changes.
- If an asset has no usable session data, keep its row with session.available=false and a reason; never substitute daily data. One unavailable asset does not block the other six; if no macro session is available, the packet is invalid.
- Keep packet SHA, generatedAt, tradingDate and criticalErrors in sourceAudit. Do not change the canonical packet.
- On packet failure, write only status=failed, stage=packet, reasonCode=packet_missing, packet_wrong_session or packet_invalid, null publication fields and actual +08:00 updatedAt; use the required status commit prefix, then stop.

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

## Publish and failure
- Publish schemaVersion: 5 with asOf, previousTradingDate, publishedAt, source, markets, macroAssets, view, verdict and sourceAudit.
- Set asOf and previousTradingDate from the packet; set publishedAt to the actual ISO timestamp with +08:00.
- Copy all 23 source rows unchanged from the packet, preserving explicit macro-session unavailability.
- Run scripts/validate_x_snapshot.py. Confirm the target archive does not exist.
- Atomically commit identical finalized content to main:data/daily-market-status.json and main:data/daily-market-status/archive/YYYY-MM-DD.json.
- Never publish partial, stale or late content; never overwrite an archive or same-run terminal status.
- Set briefing_generation_failed and do not publish only if source/data reconciliation remains contradictory after checking dates, or no reliable closing-market recap can be found after the focused searches.
- A day without a single major catalyst is not a failure.
- For generation failure, write only status=failed, stage=briefing, reasonCode=briefing_generation_failed; for commit failure use stage=commit and reasonCode=briefing_commit_failed.
- Use commit message prefix: Finalize early market briefing status. Keep the scheduled-task response short: state the target trading date and whether the briefing commit succeeded or the specific failure reason.