---
name: cloud-daily-briefing-publisher
description: Publish the daily U.S. market briefing using the Yahoo Finance market-session packet, verified market research, an immutable archive, and website-only status/email finalization while X publication is paused.
---

# Cloud Daily Briefing Publisher

## Goal

Generate the daily market briefing for the latest complete U.S. trading session and publish it to `aitestforbolin/aitestforbolin-Personal-blog` on `main`.

This workflow is intentionally narrow:

- confirm the target completed U.S. trading session;
- read the packet and current status; use a complete packet directly or repair only missing/invalid data from verified sources;
- perform the qualitative research needed to explain the session;
- generate the schema 4 briefing;
- atomically publish the current briefing plus immutable archive when a new briefing is ready;
- otherwise write only the canonical early run status;
- stop after the briefing commit and leave website-only run-status finalization and email notification to the existing GitHub workflow; X publication is temporarily paused.

Follow the schema, repository paths, archive rules, and downstream X/email workflow documented here.

## Repository and access contract

Repository: `aitestforbolin/aitestforbolin-Personal-blog`

Production branch: `main`

Packet branch: `market-briefing-data`

Required files:

- `main:data/daily-market-status.json`
- `main:data/run-status.json`
- `market-briefing-data:data/market-briefing-packet.json`

Successful briefing publication writes:

- `main:data/daily-market-status.json`
- `main:data/daily-market-status/archive/YYYY-MM-DD.json`

All repository reads and writes must use the GitHub Connector. Do not use local Git, shell Git, CLI, direct unauthenticated GitHub writes, or any other GitHub write path.

When an atomic commit is required, use the GitHub Connector's Git Data operations so the current briefing and archive are committed together.

## Time and target session

Use `Asia/Shanghai` for the scheduled run and run-date interpretation.

The scheduled production task runs once per U.S. trading day, Tuesday through Saturday, at 08:30 Asia/Shanghai. There are no 10:00 or 11:00 scheduled retries. The website briefing and archive must be committed by 09:15 Asia/Shanghai; website-only status finalization and the normal email notification must complete by 09:30 Asia/Shanghai. X publication is temporarily paused by `X_PUBLISHING_PAUSED: "true"` in `.github/workflows/publish-x-manual.yml`; while paused, the downstream workflow validates the website briefing, records a website-only success status with `reasonCode = "x_publication_paused"`, and sends the normal email notification without creating an X Post. The 09:25 X publish cutoff is inactive during the pause. When X publication is deliberately resumed, set the workflow flag to `"false"` and restore the normal X-specific deadline and status contract. Use the latest complete U.S. trading session and the latest valid packet available at execution time.

Determine the latest complete U.S. trading session. Compare it with the currently published `data/daily-market-status.json`.

If there is no unpublished new complete trading session, do not generate another briefing and do not alter the existing briefing/archive.

## No-new-session status

Before writing a no-new-session status, read the existing `main:data/run-status.json`.

If the existing status has the same `runDate` as the current Asia/Shanghai calendar date and the same `asOf` as the target trading session, and any of the following is true:

- `briefingCommit` is non-null;
- `stage` is a downstream stage such as `x` or `email`;
- `status` is already `success` or `no_new_session`;

then treat this as a repeated execution of an already-started or completed daily run. Do not modify `data/run-status.json`, do not alter the briefing or archive, and stop. Preserve the existing downstream/final status exactly as-is.

This idempotency guard exists only to prevent a repeated/manual rerun from overwriting a real downstream result such as `x_publish_failed`. A failed status with `stage = "packet"` and no `briefingCommit` does not authorize later scheduled retries. Complete any targeted repair within the current production run before its publication cutoff.

When there is no unpublished new complete trading session and the idempotency guard above does not apply, update only `main:data/run-status.json`:

- `schemaVersion = 1`
- `runDate` = current calendar date in Asia/Shanghai
- `asOf` = current latest complete U.S. trading session
- `status = "no_new_session"`
- `stage = "done"`
- `briefingCommit = null`
- `xPostId = null`
- `xPostUrl = null`
- `reasonCode = "already_current"`

If it can be clearly determined that the U.S. market was closed because of a weekend or market holiday, use `reasonCode = "market_closed"` instead.

`updatedAt` must be an ISO timestamp with `+08:00`.

The commit message must start with:

`Finalize early market briefing status`

Then stop. The ChatGPT result should state the reason briefly.

Do not overwrite an already-existing terminal `success` or `no_new_session` status for the same run date with a failure.

## Packet and comparison windows

Read `market-briefing-data:data/market-briefing-packet.json` using the GitHub Connector. A usable packet has `schemaVersion: 10`, `source: "Yahoo Finance"`, completed U.S. `tradingDate` and `previousTradingDate`, ISO `generatedAt`, and `validation.complete: true` with an empty `validation.criticalErrors`. Use the latest completed U.S. trading session, regardless of the calendar date in Shanghai.

Copy the 16 `markets` and 7 `macroAssets` rows into the briefing unchanged after checking their instruments and comparison basis. Using the packet as supplied is the normal path.

| Group | IDs and Yahoo symbols |
| --- | --- |
| Core indices | SPX `^GSPC`, IXIC `^IXIC`, DJI `^DJI`, VIX `^VIX` |
| Sectors | SOX `^SOX`, XLK, XLY, XLC, XLV, XLU, XLP, XLE, XLI, XLB, XLRE, XLF |
| Macro assets | DXY `DX-Y.NYB`, US05Y `^FVX`, US10Y `^TNX`, US30Y `^TYX`, BRENT `BZ=F`, GOLD `GC=F`, BTCUSD `BTC-USD` |

Core indices and sectors retain daily-close comparisons: Yahoo Finance daily prices, previous closes, and percentage changes must match the same two completed U.S. trading sessions. This daily rule applies only to the 16 market rows.

Macro assets are interval-only. Each row contains only `id`, `symbol`, `unit` and `session`; do not request, calculate, validate, copy or display macro daily closes, previous closes, daily dates or daily percentage changes. Use Yahoo Finance intraday bars within the U.S. equity session: 1-minute bars for Treasury-yield indices (`^FVX`, `^TNX`, `^TYX`) and 5-minute bars for DXY, Brent, COMEX gold and BTC. Choose the first usable opening observation from 09:30–10:00 ET (prefer the bar open; if unavailable, use that bar's close and record its actual close time). Choose the last usable bar close from 15:30–16:00 ET. This accommodates sparse CBOE Treasury-yield quotes while keeping both observations inside the U.S. session. Record the actual observation timestamps and bar labels in `startAt`, `endAt`, `startBar` and `endBar`; never claim a fallback observation occurred at a different time. The session object also includes `startPrice`, `endPrice`, `changePercent`, `changeBasis: "yahoo_intraday_us_equity_session"` and `interval` (`1m` or `5m`). For Treasury yields also include `changeBp = (endPrice - startPrice) * 100`. Calculate every percentage as `(endPrice / startPrice - 1) * 100`. Display the session end price and interval change only. For Treasury yields show both basis-point and relative-percent changes.

If an asset's exact session bars are unavailable, keep its row with `session.available: false` and a reason. Do not substitute daily data. One unavailable macro asset does not block the other six; the packet is complete when at least one macro interval is available and all 16 market rows pass their existing daily checks. If no macro interval is available, fail the packet. Convert using `America/New_York` for daylight-saving changes. On early-close days, mark a macro session unavailable unless the endpoints are explicitly adjusted to the official shortened session.
## Targeted repair

For an absent, old-schema, stale or invalid packet, form an effective packet in memory. Keep valid rows and repair only missing or invalid fields in the same scheduled GPT run. Use Yahoo Finance alone for mechanical prices and changes. Validate core indices and sectors against completed daily closes; validate macro assets only against their exact 5-minute session endpoints. Do not use a search snippet, a different Yahoo instrument or another provider as numeric evidence. Do not update the canonical packet. Do not use a temporary failure-status commit to request another workflow run.

Keep the original `packetSha`, `packetGeneratedAt`, `packetTradingDate` and validation errors in the briefing's `sourceAudit` when available. For repairs, record the original issue, replacement values, Yahoo symbol and observation dates, retrieval time and Yahoo URLs in the audit. When any required row remains invalid before the cutoff, write only the canonical failed status, with null publication fields:

- `status = "failed"`
- `stage = "packet"`
- `reasonCode = "packet_missing"`, `"packet_wrong_session"` or `"packet_invalid"`
- actual `updatedAt` at `+08:00` and commit prefix `Finalize early market briefing status`

Preserve already-started downstream or terminal outcomes as required above. The watchdog handles missing terminal status.

## Published briefing schema and checks

Use `schemaVersion: 5` for the published briefing (the input packet uses schema version 10). Set `asOf` to the packet's U.S. `tradingDate`, copy `previousTradingDate`, and set `publishedAt` to the actual ISO time with `+08:00`. Copy `source`, `markets` and interval-only `macroAssets` from the effective packet, and include `view`, `verdict` and `sourceAudit`. Do not include FedWatch data or a FedWatch section in new briefings. Use the latest published file to check publication state. The schema here governs new briefings.

Apply the checks in `scripts/validate_x_snapshot.py` before publication. Verify all 23 rows, source and instrument identity; verify daily dates and changes only for the 16 market rows, and verify interval endpoints, interval percentages and Treasury basis-point changes for the 7 macro rows. Check that the source rows match the effective packet exactly and that the current file and archive contain identical bytes.

Failure of the briefing gate uses `stage = "briefing"` and `reasonCode = "briefing_generation_failed"`.
## Research and writing

Use reliable news and first-party evidence to explain the most important market drivers and the resulting market view. Verify publication times and company claims. Reuters, AP, company filings and regulators are useful for qualitative research. Research a major company event when it helps explain the session. Use the effective packet for mechanical figures and distinguish observations from different trading windows.

Write the view as the existing short Chinese analysis paragraphs. Begin the single-sentence `verdict` with `昨日属于：` and relate the main driver, the market outcome and the market structure or risk. Write three sections: 市场指数与板块, 宏观资产（最新完成日线）, and 看法和观点. Keep the market commentary grounded in the verified market data and cited news sources; do not add an unverified FedWatch probability.

## Successful publication and immutable archive

Only when:

- a new complete U.S. trading session exists;
- the effective packet passes all required data checks, with verified repair provenance when applicable; and
- the briefing is complete,

generate both:

- `main:data/daily-market-status.json`
- `main:data/daily-market-status/archive/YYYY-MM-DD.json`

Before publishing, confirm that the target archive does not already exist.

Never overwrite an existing archive.

Do not create blank, duplicate, speculative, or partially generated briefings.

The current file and archive must contain the same finalized briefing content.

The atomic website commit must complete no later than 09:15 Asia/Shanghai. Do not publish a partial or stale briefing after this cutoff and describe it as on time.

Publish both in one atomic commit through the GitHub Connector Git Data API, then confirm the commit succeeded.

## Handoff while X publication is paused

After the successful atomic briefing commit, stop immediately.

Do not:

- wait for or inspect GitHub Actions;
- read `data/x-publish-log.json`;
- publish to X directly;
- create or modify `data/x-publish-request.json`;
- invoke the X publisher manually;
- send Gmail/iCloud email directly;
- write `data/run-status.json` again after the successful briefing commit.

The existing GitHub workflow named `Finalize daily market briefing` still runs after a new briefing commit. While `X_PUBLISHING_PAUSED` is `"true"`, it must validate the briefing but skip every X publishing action, including automatic snapshot publication, manual publish requests, and workflow_dispatch publication. It then records a successful website-only run status (`reasonCode = "x_publication_paused"`, with null X Post fields), commits that status, and sends the normal email notification.

Do not report X publication as attempted, successful, or failed during this pause. Do not resume X automatically. Resumption requires an explicit user decision and changing the workflow pause flag back to `"false"`.

The briefing task must not duplicate or compete with the downstream workflow.

## Briefing-generation or commit failure

If writing/generation or the briefing commit unexpectedly fails, and it is still safe to commit only the canonical status file, update only `main:data/run-status.json`:

- `status = "failed"`
- `stage = "briefing"` with `reasonCode = "briefing_generation_failed"`, or
- `stage = "commit"` with `reasonCode = "briefing_commit_failed"`.

The commit message must start with:

`Finalize early market briefing status`

This is a terminal failure for the current daily run and triggers the existing failure notification. There is no later 10:00 or 11:00 scheduled retry. Do not publish a stale, partial, or late briefing to make the run appear successful. Never overwrite an existing archive or a real downstream/final status.

Do not replace an existing `success` or `no_new_session` terminal status for the same run date with `failed`.

If even the status file cannot be safely committed, do not attempt an alternate GitHub write path. Report the failure in ChatGPT; the existing 09:30 watchdog handles missing terminal status.

## Final ChatGPT response

Keep the scheduled-task result short.

State only:

- the target trading session; and
- whether the briefing commit succeeded, or the specific reason it was not published / failed.

Do not report X or email as successful or failed unless that downstream workflow has actually completed; this scheduled task normally stops before that stage.
