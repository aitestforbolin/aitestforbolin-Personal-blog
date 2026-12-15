---
name: polymarket-radar-publisher
description: Daily automated publisher for Bolin Brief's Polymarket Radar (全球热点雷达). Fetches live Polymarket Gamma API markets, filters out sports/short-term crypto/entertainment noise, researches real-world news background and pro/con viewpoints, and publishes structured JSON to the blog repository.
---
# Polymarket Radar Daily Publisher

Run this workflow daily (08:15 `Asia/Shanghai`) to update `aitestforbolin/aitestforbolin-Personal-blog`'s **Polymarket Radar (全球热点雷达)** homepage module and archive.

## Execution Steps

1. **Read current inputs via GitHub Connector**
   - Read the latest `main` version of this Skill and `data/polymarket-radar/candidates.json` in `aitestforbolin/aitestforbolin-Personal-blog`.
   - Cloudflare Cron starts the collection Actions at 08:00 Asia/Shanghai; GPT analysis is intended for 08:15. GPT must not dispatch collection or fetch Gamma API itself.
   - Require today's Shanghai `reportDate`, timezone-aware `fetchedAt` no older than 6 hours (nor over 5 minutes in the future), a `packetId`, and at least 6 candidates. If invalid or missing, report the exact blocker and stop; never republish stale data as today's edition.
   - Check `data/polymarket-radar/archive/<reportDate>.json`. If today's archive already exists, return `already_published`; do not overwrite unless the user explicitly requests a replacement.
   - Candidate filtering, numeric snapshots and streaks are computed by Python. Select only candidate slugs and exact `topMarkets[].label` values. Never fabricate or rewrite market numbers.

3. **Shortlist 6 primary topics + 2 backups (with quotas & freshness rules)**
   - From the 18 candidates, merge closely related markets into one cohesive entry (using the highest-volume `slug` as primary, e.g. "Israel PM" + "Israeli government formation") and drop pure meme/novelty bets (e.g. aliens).
   - Focus strictly on: **宏观/央行、地缘与国际政治、科技/AI、重大公共政策或商业事件**.
   - Build a shortlist of **6 primary picks + 2 backups** using a **2 + 2 + 2** target split:
     - **2 Core Flow (`资金主线`)**: highest `volume24hUsd`. *Downgrade* any market whose leading outcome is already >95% with <1pp 24h move, **unless** today/tomorrow is its official decision or resolution day.
     - **2 Big Movers (`概率异动`)**: largest `maxSwing24h` (not already picked above).
     - **2 High-Divergence Picks (`前沿分歧`)**: leading outcome probability between **15% and 85%**, prioritizing **宏观、科技商业、AI 前沿、全球政策或地缘事件**.
     *(If a bucket lacks qualified candidates, backfill from the strongest remaining candidates.)*
   - **Category cap (anti-monotony)**: Allow **at most 2 items** from elections / national leadership races (e.g. presidential or PM nominations/elections) per edition so political races do not crowd out macro, tech/AI, or geopolitics.
   - **Streak freshness (`streakDays >= 2`)**: Returning topics may stay only if they have a **material new development in the last 24–48h** or a meaningful odds shift; otherwise rotate them out for fresh topics.

4. **Research real-world context, swap weak picks, and finalize 6 items**
   - For each shortlisted event, run focused web searches using the available web search tool including the current calendar year and month.
   - **Drop-and-replace check**: If a primary pick has **no verifiable real-world catalyst or meaningful update in the last 48 hours** (e.g. stale news or unexplained wash volume), drop it and promote a backup so the final edition has **6 genuinely news-driven items**.
   - Verify for every finalized item:
     1. **What actually triggered today's volume or probability swing?**
     2. **News vs. Rule Dispute**: Confirm whether the move is driven by real-world news or a Polymarket contract resolution / UMA rule dispute. Assign the final `signalType` *after* verification; if it is primarily a rule dispute or clarification, explicitly set `"signalType": "规则争议"` and explain the exact rule boundary so readers are never misled.
     3. **Balanced Pro vs. Con logic**: articulate the concrete evidence/thesis behind both sides of the market.
     4. **Verified news sources**: include 1–2 real, directly verified reporting URLs per item (`sources: [{publisher, url}]`). Never invent URLs.

5. **Compose analysis-only publish request**
   - **Title rule (STRICT)**: `title` must state ONLY the core event or question neutrally (ideally <= 22 Chinese characters, e.g. `美联储 12 月利率决议`, `美以—伊朗停火能否维持至 12 月底`, `黄仁勋复职后是否会再次卸任英伟达 CEO`). *Never* append conclusions, viewpoints, explanations, or probability numbers after a colon or question mark — keep all analysis in the body.
   - **Readability & Anti-Bloat Rules (STRICT)**:
     - **Do NOT echo card header numbers**: The UI already displays `marketSnapshot` (`probability`, `change24h`, `volume24hUsd`). Never repeat the primary outcome's current odds, 24h change, or 24h volume in `whyHotToday` or `background`. (Only cite a number when referencing a *different* rival/related contract or a concrete real-world figure.)
     - **Strict role separation (zero cross-field repetition)**:
       - `whyHotToday` (**40–65 Chinese chars**, 1–2 short sentences): State ONLY what new catalyst happened in the last 24–48 hours.
       - `background` (**45–70 Chinese chars**, 1–2 short sentences): Give ONLY the minimum prerequisite context for a reader new to this story. Skip minor figures and full timelines.
       - `proView.text` & `conView.text` (**35–55 Chinese chars each**, 1–2 short sentences): Focus strictly on the trading thesis, key driver, or reversal risk. Never retell facts already stated in `whyHotToday` or `background`.
       - `proView.label` & `conView.label` (**<= 12 Chinese chars**): Punchy stance without parentheses (e.g. `押注鹰派延续`, `押注暂缓紧缩`).
     - **Short, scannable sentences**: Keep clauses short (target <= 30 chars per clause). Avoid chaining long clauses with semicolons (`；`) and avoid stuffing extra stats or English originals inside parentheses (`（……）`).
     - **Simplify names**: Use common short names (`AOC`, `勒庞`, `黄仁勋`). For lesser-known foreign politicians, use surname only after first mention and omit English originals in parentheses.
   - **Style reference (illustrative only — never copy facts)**:
     - *Bad `whyHotToday`*: `某事件今日公布结果，24 小时成交额飙升至 1598 万美元；加息 25bp 以 98.0% 几乎锁定，市场焦点转向发布会（1 月合约为 51.5%、按兵不动为 43.5%）。` (Echoes header stats, semicolon run-on, parenthetical dump.)
     - *Good `whyHotToday`*: `美联储将于美东今日公布利率决议与最新点阵图。本月加息已无悬念，资金正集中押注主席发布会与明年 1 月的政策路径。`
   - Use GitHub Connector to create or replace **only** `data/polymarket-radar/publish-request.json` on current `main`. If updating, read the current file SHA first. Keep the request and candidate fingerprint aligned if a new collection appears before submission.
   - Use this exact request structure (6 items; copy the literal candidate label to `headlineOutcome`):
     ```json
     {
       "reportDate": "YYYY-MM-DD",
       "packetId": "exact packetId from candidates.json",
       "summary": "一句话概括焦点与异动，最多75字",
       "items": [
         {
           "id": "kebab-case-unique-id",
           "slug": "exact-candidate-slug",
           "headlineOutcome": "exact topMarkets label",
           "category": "宏观 | 中东 | 欧洲安全 | 美洲政治 | 科技商业 | AI 前沿 | 全球政策",
           "signalType": "资金主线 | 概率异动 | 规则争议 | 前沿分歧",
           "title": "事件或问题，最多22字",
           "whyHotToday": "40–65字，近24–48小时导火索",
           "background": "45–70字，必要前情",
           "proView": {"label": "最多12字", "text": "35–55字，正方逻辑"},
           "conView": {"label": "最多12字", "text": "35–55字，反方逻辑"},
           "sources": [{"publisher": "媒体名", "url": "https://verified-news-url"}]
         }
       ]
     }
     ```
   - Do not supply `publishedAt`, `marketSnapshot`, `streakDays` or `polymarketUrl`; Actions fills these from the matching candidate packet. The card volume is the event volume; primary probability and move come from the chosen market. Other top market probabilities become secondary outcomes.

6. **Observe validation and publication**
   - The request push starts `publish-polymarket-radar.yml`. Do not manually dispatch a second publisher or run publication locally.
   - Actions pins the request and packet to the triggering commit, validates the fingerprint, date, freshness, exactly 6 unique candidate slugs, field lengths and required sources, then writes latest JSON, archive and index in one commit. It calls `scripts/deploy_pages.py` exactly once and waits for that Pages run.
   - Track the publisher whose trigger SHA matches your request commit. Claim live publication only after that publisher and its Pages deployment succeed. If publication fails, inspect its logs and report the actual blocker.
   - For a user-authorized replacement of today's edition, submit the revised request (the default push publisher will reject an existing changed archive), then manually run the publisher on `main` with `allow_overwrite=true`; never enable overwrite by default.
   - Do not directly modify `data/polymarket-radar.json`, `data/polymarket-radar/index.json` or archive files from GPT.
   - Do not send publication email notifications.
