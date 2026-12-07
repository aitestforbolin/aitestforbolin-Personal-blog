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

3. **Select 6 highest-signal global topics**
   - Target **6 items** per edition (unless fewer than 6 genuinely high-signal topics exist).
   - Focus strictly on: **宏观/央行、地缘与国际政治、科技/AI、重大公共政策或商业事件**.
   - Avoid pure meme/novelty bets (e.g., aliens) and avoid repeating near-identical markets (merge closely related events such as "Israel PM" + "Israeli government formation" or "Israel-Iran ceasefire" + "US-Iran ceasefire" into one cohesive entry, using the highest-volume slug as primary).
   - Balance the 6 picks across:
     - Top `volume24hUsd` events (`资金主线`)
     - Largest `maxSwing24h` events (`概率异动` or `规则争议`)
     - High-divergence tech/AI/policy events (`前沿分歧`)

4. **Research real-world context & competing viewpoints**
   - For every selected event, run focused web searches (`google_search`) including the current calendar year and month.
   - Verify:
     1. **What actually triggered today's volume or probability swing?**
     2. **Is the swing driven by real-world news, or by a Polymarket contract resolution / UMA rule dispute?** If it is primarily a rule dispute or clarification, explicitly set `"signalType": "规则争议"` and explain the exact rule boundary so readers are never misled.
     3. **Balanced Pro vs. Con logic**: articulate the concrete evidence/thesis behind both sides of the market.
     4. **Verified news sources**: include 1–2 real, directly verified reporting URLs per item (`sources: [{publisher, url}]`). Never invent URLs.

5. **Compose edition JSON**
   - **Title rule (STRICT)**: `title` must state ONLY the core event or question neutrally (ideally <= 22 Chinese characters, e.g. `美联储 12 月利率决议`, `美以—伊朗停火能否维持至 12 月底`, `黄仁勋复职后是否会再次卸任英伟达 CEO`). **Never** append conclusions, viewpoints, explanations, or probability numbers after a colon or question mark — keep all analysis in the body.
   Write the edition to a temporary file (e.g., `/tmp/polymarket-radar-edition.json`) with the exact schema:
   ```json
   {
     "reportDate": "YYYY-MM-DD",
     "publishedAt": "YYYY-MM-DDTHH:MM:SS+08:00",
     "summary": "一句话概括今天全球资金最集中的焦点与最大异动（<= 90 字）。",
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
         "whyHotToday": "1–2 句话交代触发今天资金或赔率异动的具体导火索。",
         "background": "2–3 句话快速补课事件来龙去脉。",
         "proView": {
           "label": "押注 Yes / 正方逻辑",
           "text": "支持该结果发生的核心事实与判断。"
         },
         "conView": {
           "label": "押注 No / 反方逻辑",
           "text": "反方认为的阻力、反转点或市场过度反应之处。"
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
   - Do **not** send an email notification unless the user explicitly asks to enable email alerts later.
