---
name: cloud-daily-briefing-publisher
description: Publish the daily U.S. market briefing from Yahoo Finance market data, verified research, and an immutable archive.
---

# Cloud Daily Briefing Publisher

## Goal
Publish the latest complete U.S. trading session to the `main` branch of `aitestforbolin/aitestforbolin-Personal-blog`.
Use this skill as the production contract; do not invent a parallel workflow.

## Repository and schedule
Read and write repository data only through the GitHub Connector.
Read the packet from `market-briefing-data:data/market-briefing-packet.json`.
Publish `main:data/daily-market-status.json` and `main:data/daily-market-status/archive/YYYY-MM-DD.json`.
Interpret the run date in `Asia/Shanghai`; the scheduled run is Tuesday–Saturday at 08:30 Asia/Shanghai.
Complete the website commit by 09:15 and website-only status/email finalization by 09:30.
Do not publish a partial, stale, duplicate, or late briefing; no later retry run is scheduled.
If no new complete U.S. session exists, preserve the briefing and archive and write only the no-new-session status when the idempotency guard permits it.

## Packet contract
The packet contract is schemaVersion=10; the published briefing contract is schemaVersion=5. A usable packet has `schemaVersion: 10`, `source: "Yahoo Finance"`, valid `tradingDate` and `previousTradingDate`, `generatedAt`, and `validation.complete: true` with no critical errors.
Use the packet's latest completed U.S. trading session, regardless of the Shanghai calendar date.
Copy the 16 `markets` rows and 7 `macroAssets` rows from the packet; do not rebuild valid rows.

| Group | IDs and Yahoo symbols |
| --- | --- |
| Core indices | SPX `^GSPC`, IXIC `^IXIC`, DJI `^DJI`, VIX `^VIX` |
| Sectors | SOX `^SOX`, XLK, XLY, XLC, XLV, XLU, XLP, XLE, XLI, XLB, XLRE, XLF |
| Macro | DXY `DX-Y.NYB`, US05Y `^FVX`, US10Y `^TNX`, US30Y `^TYX`, BRENT `BZ=F`, GOLD `GC=F`, BTCUSD `BTC-USD` |

## Comparison rules
Core indices and sectors retain Yahoo daily-close comparisons for the same two completed U.S. sessions.
Macro assets are interval-only: rows contain `id`, `symbol`, `unit`, and `session`; never require or display macro daily closes, previous closes, daily dates, or daily percentage changes.
Use Yahoo 1-minute bars for Treasury-yield indices and 5-minute bars for DXY, Brent, COMEX gold, and BTC.
Choose the first usable opening observation from 09:30–10:00 ET; prefer the bar open, otherwise use its close and record the actual observation time.
Choose the last usable bar close from 15:30–16:00 ET; record the actual observation time.
Store `startAt`, `endAt`, `startBar`, `endBar`, `startPrice`, `endPrice`, `changePercent`, `changeBasis`, and `interval`.
Use `changeBasis: "yahoo_intraday_us_equity_session"`; calculate percentage change as `(endPrice / startPrice - 1) * 100`.
For Treasury yields also calculate `changeBp = (endPrice - startPrice) * 100`.
Display macro end price and interval change only; show both bp and relative-percent changes for yields.
If an asset has no valid intraday endpoints, set `session.available: false` with a reason; never substitute daily data.
One unavailable macro asset does not block the other six; at least one macro interval and all 16 market rows must validate.
On early-close days, mark the macro interval unavailable unless the actual shortened-session endpoints are used.

## Validation and failure handling
Validate all 23 instruments, symbols, source fields, market daily dates, macro observation timestamps, interval percentages, and Treasury basis-point changes.
Reject obsolete daily macro fields in the new schema; retain legacy validation only for archived schema-4 briefings.
Fail fast if the packet is missing, stale, incomplete, or invalid; do not silently publish a fallback.
If the packet gate fails, write only `main:data/run-status.json` with `status = "failed"`, `stage=packet`, a specific `reasonCode`, and the actual `updatedAt`.
Use `packet_missing`, `packet_wrong_session`, or `packet_invalid` as the packet failure reason codes. Start failure-status commits with `Finalize early market briefing status`.
Do not overwrite a terminal success/no-new-session status or an already-started downstream result.

## Research and writing
Use 2–3 focused searches for the main market driver and relevant company or macro events.
Prefer Reuters, AP, company filings, regulators, and other first-party evidence; verify publication times and claims.
Record source URLs in `sourceAudit.evidenceUrls`; preserve packet SHA, generation time, trading date, and validation notes.
Write concise Chinese analysis, distinguishing market facts from interpretation and keeping each observation in its correct time window.
Produce three sections: 市场指数与板块, 宏观资产（美股时段）, and 看法和观点.
Begin the one-sentence verdict with `昨日属于：[主因]的一天`; relate the driver, market outcome, and market structure/risk.
Do not add unverified FedWatch probabilities or unsupported explanations.

## Publication and X pause
Use published `schemaVersion: 5`; set `asOf`, `previousTradingDate`, and actual `publishedAt` from the effective packet/run.
Copy `source`, `markets`, and interval-only `macroAssets`; include `view`, `verdict`, and `sourceAudit`.
Check that the archive date does not already exist; never overwrite an existing archive.
Publish current briefing and archive in one atomic Git Data commit; verify both contain identical finalized content.
X publication is paused by `X_PUBLISHING_PAUSED: "true"`; do not create or publish X posts or manual requests.
After a successful briefing commit, stop and let the downstream GitHub Actions workflow validate the site, record `reasonCode = "x_publication_paused"`, and send the normal email notification.
Do not write `data/run-status.json` after that successful commit or duplicate the downstream workflow.

## Final response
State the target U.S. trading session and whether the briefing commit succeeded; if not, state the exact blocking reason.
Keep the scheduled-task result short.
