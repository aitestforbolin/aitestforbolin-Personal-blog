---
name: polymarket-radar-publisher
description: Daily automated publisher for Bolin Brief's Polymarket Radar (全球热点雷达). Fetches live Polymarket Gamma API markets, filters out sports/short-term crypto/entertainment noise, researches real-world news background and pro/con viewpoints, and publishes structured JSON to the blog repository.
---
# Polymarket Radar Daily Publisher

Run this workflow daily (08:15 `Asia/Shanghai`) to update `aitestforbolin/aitestforbolin-Personal-blog`'s **Polymarket Radar (全球热点雷达)** homepage module and detail page.

## Execution Steps

1. **Read current inputs via GitHub Connector**
   - Read the latest `main` version of this Skill and `data/polymarket-radar/candidates.json` in `aitestforbolin/aitestforbolin-Personal-blog`.
   - Cloudflare Cron starts the collection Actions at 08:00 Asia/Shanghai; GPT analysis is intended for 08:15. GPT must not dispatch collection or fetch Gamma API itself.
   - Require today's Shanghai `reportDate`, timezone-aware `fetchedAt` no older than 6 hours (nor over 5 minutes in the future), a `packetId`, and at least 6 candidates. If invalid or missing, report the exact blocker and stop; never republish stale data as today's edition.
   - Use the candidate packet's `streakDays`; leave duplicate-publication protection to Actions.
   - Candidate filtering, numeric snapshots and streaks are computed by Python. Select only candidate slugs and exact `topMarkets[].label` values. Never fabricate or rewrite market numbers.

2. **Shortlist 6 primary topics + 2 backups**
   - The 30 candidates have already been filtered by 24h volume (default `>= $50,000`, with `$20,000` quiet-day fallback) and the noise blacklist, then sorted by `maxSwing24h` descending (tie-broken by 24h volume).
   - **Swing + Impact principle**: Prioritize markets with major 24h probability swings driven by genuine breaking news, while weighing **24h volume and global relevance** so a thinly traded minor market does not crowd out a `$100k+` macro, tech/AI, or geopolitical event. Do **not** impose category quotas, sub-topic caps, or `streakDays` cutoffs.
   - **Drop low-signal markets**: Exclude meta-markets betting on another market's odds (`odds hit __`), hyper-granular turnout/sub-range derivatives, and pure meme/novelty bets (e.g. aliens). Merge closely related derivative markets of the exact same event into one cohesive entry (using the highest-volume `slug` as primary, e.g. "Israel PM" + "Israeli government formation").
   - **Ordering**: Order the 6 items primarily by probability swing magnitude and real-world event significance; place pure rule disputes last.

3. **Research real-world context, swap weak picks, and finalize 6 items**
   - For each shortlisted event, run focused web searches using the available web search tool including the current calendar year and month.
   - **Drop-and-replace check**: If a primary pick has **no verifiable real-world catalyst or meaningful update in the last 48 hours** (e.g. stale news or unexplained wash volume), drop it and promote a backup so the final edition has **6 genuinely news-driven items**.
   - Verify for every finalized item:
     1. **What actually triggered today's volume or probability swing?**
     2. **News vs. Rule Dispute**: Confirm whether the move is driven by real-world news or a Polymarket contract resolution / UMA rule dispute. Assign the final `signalType` *after* verification; if it is primarily a rule dispute or clarification, explicitly set `"signalType": "规则争议"` and explain the exact rule boundary so readers are never misled. (For normal news-driven items, do **not** turn `background` into a contract-resolution disclaimer.)
     3. **Concrete Pro vs. Con logic**: Ground both sides in real-world facts, upcoming deadlines, or specific bargaining chips.
     4. **Verified news sources**: include 1–2 real, directly verified reporting URLs per item (`sources: [{publisher, url}]`). Never invent URLs.

4. **Compose analysis-only publish request**
   - **Title rule (STRICT)**: `title` must state ONLY the core event or question neutrally (ideally <= 22 Chinese characters, e.g. `美联储 12 月利率决议`, `美以—伊朗停火能否维持至 12 月底`, `黄仁勋复职后是否会再次卸任英伟达 CEO`). *Never* append conclusions, viewpoints, explanations, or probability numbers after a colon or question mark. Always use Arabic numerals for numbers, dates, and percentages (`5%`, `1 月 8 日`, `3 万美元` — never `百分之五` or `一月八日`).
   - **Readability & Anti-Boilerplate Rules (STRICT)**:
     - **Do NOT echo card header numbers**: The UI already displays `marketSnapshot` (`probability`, `change24h`, `volume24hUsd`). Never repeat the primary outcome's current odds, 24h change, or 24h volume in `whyHotToday` or `background`. (Only cite a number when referencing a *different* rival/related contract or a concrete real-world figure.)
     - **Strict role separation & concrete facts (zero boilerplate)**:
       - `whyHotToday` (**40–65 Chinese chars**, 1–2 short sentences): State ONLY the concrete catalyst from the last 24–48 hours. **Never** tack on filler hedging endings like `但尚不能认定……`, `仍需观察`, or `尚未确认`.
       - `background` (**45–70 Chinese chars**, 1–2 short sentences): Orient a reader new to the story with **who, where, and what happened before** (real-world stakes and prior developments). **Strictly forbid** legalistic contract disclaimers like `该盘口考察……` or `A、B 与 C 属于不同阶段，不能把 A 当作 B` — only discuss resolution wording when `signalType` is `"规则争议"`.
       - `proView.text` & `conView.text` (**35–55 Chinese chars each**, 1–2 short sentences): Cite concrete catalysts, dates, actors, or structural constraints behind each side. **Strictly forbid** generic `若……则可能……` hypothetical templates that could be copy-pasted onto any news story.
       - `proView.label` & `conView.label` (**<= 12 Chinese chars**): Punchy stance without parentheses (e.g. `押注鹰派延续`, `押注暂缓紧缩`).
     - **Short, scannable sentences**: Keep clauses short (target <= 30 chars per clause). Avoid chaining long clauses with semicolons (`；`) and avoid stuffing extra stats or English originals inside parentheses (`（……）`).
     - **Simplify names**: Use common short names (`AOC`, `勒庞`, `黄仁勋`). For lesser-known foreign politicians, identify their role briefly in `background` and omit English originals in parentheses.
   - **Style reference (illustrative only — never copy facts)**:
     - *Bad `background`*: `该盘口标题指定城堡，需区分省内推进、城市外围控制与合约目标达成，双方战报不能替代核实。` (Legalistic contract disclaimer; tells the reader nothing about the real-world conflict.)
     - *Good `background`*: `塔伊兹是也门第三大城市，长期由政府军守卫、胡塞武装外围封锁。高地阿鲁斯俯瞰全城，是双方争夺多年的核心制高点。`
     - *Bad `proView.text`*: `若外交接触未能产生可接受结果，政府又认定威胁迫近，有限军事行动可能在短期内发生。` (Generic `若……可能……` filler.)
     - *Good `proView.text`*: `美军两栖编队已在加勒比海完成集结，白宫又把年底设为最后通牒窗口，强硬派正推动趁古巴能源危机出手。`
   - Use GitHub Connector to create or replace **only** `data/polymarket-radar/publish-request.json` on current `main`. If updating, read the current file SHA first. Keep the request and candidate fingerprint aligned if a new collection appears before submission.
   - Use this exact request structure (6 items; copy the literal candidate label to `headlineOutcome`):
     ```json
     {
       "reportDate": "YYYY-MM-DD",
       "packetId": "exact packetId from candidates.json",
       "items": [
         {
           "id": "kebab-case-unique-id",
           "slug": "exact-candidate-slug",
           "headlineOutcome": "exact topMarkets label",
           "category": "宏观 | 中东 | 欧洲安全 | 美洲政治 | 科技商业 | AI 前沿 | 全球政策",
           "signalType": "资金主线 | 概率异动 | 规则争议 | 前沿分歧",
           "title": "事件或问题，建议<=22字，数字用阿拉伯数字",
           "whyHotToday": "40–65字，近24–48小时具体导火索，不加套话结尾",
           "background": "45–70字，补齐人物/地点/前因，禁写合约免责声明",
           "proView": {"label": "建议<=12字", "text": "35–55字，具体事实与筹码，禁用若……可能套话"},
           "conView": {"label": "建议<=12字", "text": "35–55字，具体约束与反转点，禁用若……可能套话"},
           "sources": [{"publisher": "媒体名", "url": "https://verified-news-url"}]
         }
       ]
     }
     ```
   - Do not supply `publishedAt`, `marketSnapshot`, `streakDays` or `polymarketUrl`; Actions fills these from the matching candidate packet. The card volume is the event volume; primary probability and move come from the chosen market. Other top market probabilities become secondary outcomes.

5. **Observe validation and publication**
   - The request push starts `publish-polymarket-radar.yml`. Do not manually dispatch a second publisher or run publication locally.
   - Actions pins the request and packet to the triggering commit, validates the fingerprint, date, freshness, exactly 6 unique candidate slugs, anti-bloat length bounds and required sources, then writes `data/polymarket-radar.json` in one commit. It calls `scripts/deploy_pages.py` exactly once and waits for that Pages run.
   - Track the publisher whose trigger SHA matches your request commit. Claim live publication only after that publisher and its Pages deployment succeed. If publication fails, inspect its logs and report the actual blocker.
   - For a user-authorized replacement of today's edition, submit the revised request (the default push publisher will reject an existing changed edition for today), then manually run the publisher on `main` with `allow_overwrite=true`; never enable overwrite by default.
   - Do not directly modify `data/polymarket-radar.json` from GPT.
   - Do not send publication email notifications.
