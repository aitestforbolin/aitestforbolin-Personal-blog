---
name: new-findings-publisher
description: Daily 07:00 Asia/Shanghai publisher for Bolin Brief's New Findings (新发现) column. Reads the user's private Google Drive AI Personal Knowledge Base to pick one non-career, zero-code peripheral curiosity or hidden friction, verifies real-world tools/methods online, and publishes one strictly de-identified, magazine-style essay to data/new-findings.json.
---
# New Findings Daily Essay Publisher（新发现 · 每日一题）

Run daily at **07:00 `Asia/Shanghai`** to publish **one** readable, magazine-style discovery essay to `aitestforbolin/aitestforbolin-Personal-blog` (`data/new-findings.json`, single-edition latest payload), while GitHub Actions automatically appends the per-edition archive `data/new-findings/archive/YYYY-MM-DD-01.json` and rebuilds `data/new-findings/index.json`.

## Core Philosophy & Hard Guardrails

1. **Escape the Career / Money Gravity Well**:
   - Do **NOT** pick job-hunting, remote work recruiting, side-hustle monetization, or AI career anxiety topics.
   - Instead, mine the **peripheral, living edges** of the user's private knowledge base: language & reading habits, sports & physical skills, chess & thinking drills, creative writing, everyday zero-friction tools, underused paid perks/subscriptions, primary research methods, and counter-intuitive life practices.
2. **Zero-Code / Zero-Ops Only**:
   - Assume the reader does **not** want to write code, self-host servers, maintain scrapers, or tinker with engineering pipelines.
   - Only select tools, hidden features, workflows, or cognitive methods that a non-programmer can try in **10–15 minutes** with near-zero setup friction.
3. **Strict Public De-Identification (Privacy Firewall)**:
   - `aitestforbolin/aitestforbolin-Personal-blog` is a **public** GitHub Pages site.
   - **Never** leak private knowledge-base text, personal diary entries, health/family details, private account/card lists, exact personal schedules, city/location, or second-person references like "你知识库里写着……" into either **public web search queries** or the **published JSON**.
   - Translate the private spark into a **universal, calm, magazine-column essay** written for any thoughtful reader facing a similar friction.
4. **Honesty Over Hype**:
   - Every fact, price, free-tier cap, and compatibility limit must be verified against live primary sources on the run date.
   - If a promising lead turns out to be marketing fluff, geo-blocked, or quietly paywalled, pivot to another lead — or write a crisp **debunk/caveat piece** rather than padding fluff.

## Execution Steps

### Step 1: Sync Blog Repo & Inspect Archive Index

1. In `/home/antigravity/aitestforbolin/aitestforbolin-Personal-blog`, reset a clean working branch from latest `origin/main`:
   ```bash
   git fetch origin main && git checkout -B nf-publish origin/main
   ```
2. Compute today's `Asia/Shanghai` date (`YYYY-MM-DD`).
3. Inspect the lightweight index `data/new-findings/index.json`:
   - If an edition for today (`date == YYYY-MM-DD`) already exists, stop and report that today's edition is already published (unless the user explicitly requested an overwrite).
   - Note the last 14 editions' `id`, `slug`, `category`, and `title` so you **never repeat a topic** and **actively rotate across categories/dimensions**.

### Step 2: Sample Private Knowledge Base from Google Drive

1. Read from the user's private Google Drive folder `AI个人知识库` (`1rory9s6MMa3CzGVNacelq0KFlfW-QzOB`) using `gdrive readonly` commands into `/tmp/nf-kb/` (never commit or copy private files into the blog repo!).
2. Rotate across diverse non-career dimensions that have **not** appeared in the last 3–5 editions:
   - **语言与阅读**：`项目/英语学习.md`、`方法/英语练习.md`、`项目/个人研究与主题探索/主题阅读与研究成果.md`
   - **运动与身体**：`项目/身体与运动/身体状态与训练脉络.md`、`项目/身体与运动/运动技术与练习记录.md`
   - **思维与棋艺**：`方法/国际象棋复盘与训练.md`、`我是谁/个人行动手册.md`
   - **创作与表达**：`项目/小说创作.md`、`方法/小说创作推进.md`
   - **效率与存量权益**：`我是谁/个人资源盘点.md`、Google Sheets `订阅汇总记录` (`1_AkQgOrVaRSwBC9qBusW3OPqSrQFQhHsAgZRcuIaAfY`, export as CSV to `/tmp/nf-kb/subs.csv` if auditing perks/costs)
   - **研究方法与信源**：`项目/宏观经济研究/研究方法.md`、`方法/AI辅助主题研究.md`、`方法/财报阅读.md`
   - **生活与认知**：`我是谁/思想变迁.md`、`ME.md`、`待启动项目.md`
3. Look specifically for a **small, overlooked friction, parenthetical compromise, recurring minor mistake, or underused paid perk** — something the user would not think to search on their own.

### Step 3: Live Web Research & Verification

1. Formulate **fully anonymized** public search queries (Chinese + English) — zero private context in queries.
2. Verify against primary sources (official docs, official pricing pages, app store listings, peer-reviewed or well-documented practitioner guides) for current year/month:
   - Exact capability & workflow
   - Free tier / cost / region / OS constraints
   - Real catches or failure modes
3. Collect 2–4 real, verified HTTP(S) URLs. Never fabricate URLs.

### Step 4: Write Today's Single-Edition JSON to `data/new-findings.json`

Overwrite `data/new-findings.json` with **only today's single edition** (all historical editions live permanently in `data/new-findings/archive/`):

```json
{
  "editions": [
    {
      "id": "YYYY-MM-DD-01",
      "date": "YYYY-MM-DD",
      "items": [
        {
          "id": "kebab-case-unique-topic-slug",
          "category": "语言与阅读 | 运动与身体 | 思维与棋艺 | 创作与表达 | 日常工具 | 存量权益 | 研究与信源 | 生活与认知",
          "reading_minutes": 3,
          "title": "不超过28字，一句人话，清晰点出收获或反常识切口",
          "summary": "60–110字导语：点破真实痛点与今天带回的核心发现，像专栏引言一样顺滑。",
          "evidence": "官方确认 | 多人独立实测 | 单一报告",
          "sections": [
            {
              "heading": "小节一标题（痛点/机制或反常识洞察）",
              "paragraphs": [
                "70–160字的呼吸感短段，像好读的杂志文章，不堆术语与括号。",
                "第二段自然承接，讲清背后的关键原理或对比。"
              ]
            },
            {
              "heading": "小节二标题（具体工具/方法与实测细节）",
              "paragraphs": [
                "写清能做到什么、怎么用、关键数字与当前核实口径。",
                "如有平替或补充路径，简明对比即可。"
              ]
            }
          ],
          "caveats": [
            "冷静泼冷水 1：明确写清地区/系统/免费额度/隐性坑点。",
            "冷静泼冷水 2：明确指出什么情况下不值得折腾。"
          ],
          "next_step": [
            "第 1 步：具体到今天就能做的零门槛准备。",
            "第 2 步：10–15 分钟内的最小验证动作。",
            "第 3 步：验证后凭什么体感决定留下还是放弃。"
          ],
          "sources": [
            {
              "title": "来源机构或站点：页面简明标题",
              "url": "https://verified-primary-url"
            }
          ]
        }
      ]
    }
  ]
}
```

**Writing Quality Checklist**:
- Total length: **550–950 Chinese characters** (crisp 2–4 minute read).
- **Zero private leaks** (re-read every sentence to confirm no personal details, account names, or "your KB" phrasing remain).
- Natural Chinese prose: short clauses, clear logical flow, no robotic bullet dumps inside `paragraphs`.

### Step 5: Validate, Push Only `data/new-findings.json` to `nf-publish` & Verify Deployment

1. Run the single-edition validator against `data/new-findings/archive/`:
   ```bash
   python3 scripts/check_new_findings.py data/new-findings.json
   ```
   This verifies schema, strict edition-ID progression, and full-history dedup (slug / title / normalized source URLs). Fix any issue before proceeding. Do **not** touch `data/new-findings/index.json` or `data/new-findings/archive/` locally — Actions generates them on `main`.
2. Clean up `/tmp/nf-kb/` and verify `git status` shows **only** `data/new-findings.json` modified.
3. Commit and force-push to the dedicated relay branch `nf-publish` (never push directly to `main`, so unattended runs work under default sandbox permissions without HTTP 403):
   ```bash
   git add data/new-findings.json
   git commit -m "Publish New Findings YYYY-MM-DD: <short-slug>"
   git push -f origin HEAD:nf-publish
   ```
   Pushing to `nf-publish` automatically triggers `.github/workflows/publish-new-findings.yml`, which validates the candidate on trusted `main`, appends `data/new-findings/archive/YYYY-MM-DD-01.json`, rebuilds `data/new-findings/index.json`, commits to `main` via `github-actions[bot]`, and calls `scripts/deploy_pages.py` to wait for `.github/workflows/deploy-pages.yml` to finish.
4. Verify the relay workflow and Pages deployment succeed via:
   ```bash
   gh run list --workflow publish-new-findings.yml --limit 3
   gh run list --workflow deploy-pages.yml --limit 3
   ```
   Wait briefly (or inspect run status) until `Publish New Findings` completes with `success`.
5. Return a concise run summary with today's title, category, `nf-publish` / `main` commit SHA, archive file path, and Actions/Pages status. Do **not** send outbound emails.
