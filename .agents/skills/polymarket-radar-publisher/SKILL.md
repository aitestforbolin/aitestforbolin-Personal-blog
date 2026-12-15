---
name: polymarket-radar-publisher
description: Daily automated publisher for Bolin Brief's Polymarket Radar (全球热点雷达). Fetches live Polymarket Gamma API markets, filters out sports/short-term crypto/entertainment noise, researches real-world news background and pro/con viewpoints, and publishes structured JSON to the blog repository.
---
# Polymarket Radar Daily Publisher

Run this workflow daily (08:15 `Asia/Shanghai`) to update `aitestforbolin/aitestforbolin-Personal-blog`'s **Polymarket Radar (全球热点雷达)** homepage module and archive.

## Execution Steps

1. **Sync repository**
   - Ensure you are on the latest `main` branch (`git pull --rebase origin main`).

2. **Fetch filtered candidates from Polymarket Gamma API**
   - Run:
     ```bash
     python3 scripts/fetch_polymarket_radar.py --latest-json data/polymarket-radar.json --limit 18
     ```
   - This automatically:
     - Pulls the top 100 active open events by `volume24hr`.
     - Filters out sports, esports, short-term crypto price brackets, tweet-count recurring markets, weather, and entertainment/awards noise.
     - Computes `streakDays` for each candidate by comparing `slug` against the previous `data/polymarket-radar.json`.

*3. **Shortlist 6 primary topics + 2 backups (with quotas & freshness rules)**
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
   - For each shortlisted event, run focused web searches (`google_search`) including the current calendar year and month.
   - **Drop-and-replace check**: If a primary pick has **no verifiable real-world catalyst or meaningful update in the last 48 hours** (e.g. stale news or unexplained wash volume), drop it and promote a backup so the final edition has **6 genuinely news-driven items**.
   - Verify for every finalized item:
     1. **What actually triggered today's volume or probability swing?**
     2. **News vs. Rule Dispute**: Confirm whether the move is driven by real-world news or a Polymarket contract resolution / UMA rule dispute. Assign the final `signalType` *after* verification; if it is primarily a rule dispute or clarification, explicitly set `"signalType": "规则争议"` and explain the exact rule boundary so readers are never misled.
     3. **Balanced Pro vs. Con logic**: articulate the concrete evidence/thesis behind both sides of the market.
     4. **Verified news sources**: include 1–2 real, directly verified reporting URLs per item (`sources: [{publisher, url}]`). Never invent URLs.

5. **Compose edition JSON**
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
   - Write the edition to a temporary file (e.g., `/tmp/polymarket-radar-edition.json`) with the exact schema:
     ```json
     {
       "reportDate": "YYYY-MM-DD",
       "publishedAt": "YYYY-MM-DDTHH:MM:SS+08:00",
       "summary": "一句话概括今天全球资金最集中的焦点与最大异动（<= 75 字，不堆砌数字）。",
       "items": [
         {
           "id": "kebab-case-unique-id",
           "slug": "exact-polymarket-event-slug",
           "category": "宏观 | 中东 | 欧洲安全 | 美洲政治 | 科技商业 | AI 前沿 | 全球政策",
           "signalType": "资金主线 | 概率异动 | 规则争议 | 前沿分歧",
           "streakDays": 1,
           "title": "只写事件或问题本身，不带观点、结论或数字（<= 22 字）",
           "marketSnapshot": {
             "headlineOutcome": "核心档位名称",
             "probability": 97.4,
             "change24h": 0.4,
             "volume24hUsd": 4253303,
             "secondaryOutcomes": [
               { "label": "次要档位1", "probability": 1.2 }
             ]
           },
           "whyHotToday": "40–65 字，1–2 句短句交代近 24–48h 导火索，不复述顶部赔率与成交额。",
           "background": "45–70 字，1–2 句短句补齐最低限度前情，不写流水账。",
           "proView": {
             "label": "正方立场（<= 12 字，无括号）",
             "text": "35–55 字，核心支撑逻辑或催化条件，不重复前文事实。"
           },
           "conView": {
             "label": "反方立场（<= 12 字，无括号）",
             "text": "35–55 字，核心阻力或反转触发点，不重复前文事实。"
           },
           "polymarketUrl": "https://polymarket.com/event/<slug>",
           "sources": [
             { "publisher": "媒体名", "url": "https://..." }
           ]
         }
       ]
     }
     ```

6. **Validate, publish, and push silently**
   - Run:
     ```bash
     python3 scripts/publish_polymarket_radar.py /tmp/polymarket-radar-edition.json --repo-root .
     ```
   - Verify `git status` shows only `data/polymarket-radar.json`, `data/polymarket-radar/index.json`, and `data/polymarket-radar/archive/<reportDate>.json`.
   - Commit and push directly to `main`:
     ```bash
     git add data/polymarket-radar.json data/polymarket-radar/index.json data/polymarket-radar/archive/
     git commit -m "Publish Polymarket Radar for <reportDate>"
     git push origin main
     ```
   - Push all final JSON files in one commit. The final `data/polymarket-radar.json` push triggers the unified `deploy-pages.yml`; do not also dispatch another deployment. Wait for this deployment to succeed before claiming the edition is live.
   - Do **not** send an email notification unless the user explicitly asks to enable email alerts later.

