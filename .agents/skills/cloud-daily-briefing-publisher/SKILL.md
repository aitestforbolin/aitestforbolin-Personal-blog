---
name: cloud-daily-briefing-publisher
description: Synthesize daily U.S. market briefing from subscribed Gmail newsletters (Axios, Reuters Morning Bid, Opening Bell Daily); the publisher merges Yahoo quotes automatically.
---

# Daily Market Commentary

## 1. Execution Contract
- Determine the latest completed NYSE regular session (09:30–16:00 ET close benchmark, plus major post-close corporate/policy events). Stop without publishing on Shanghai mornings after a weekend or U.S. exchange holiday with no new completed regular session.
- Commit ONLY `data/market-briefing-commentary.json` with:
  `{ asOf, previousTradingDate, publishedAt (+08:00 ISO), verdict, briefing: { items: [{ title, lead, bullets: [{ label, text }] }], sources: [...] } }`
  (no `markets` field, and never commit raw English newsletter text or unsubscribe links to the public repo).
- Pushing `data/market-briefing-commentary.json` triggers `.github/workflows/publish-x-manual.yml`, which merges Yahoo quotes, writes the daily snapshot & archive, and runs `deploy-pages.yml` once.

## 2. Source Gathering (Gmail First + Optional Gap-Fill)
- **Primary (Gmail newsletters, read in memory only)**:
  Run:
  `gmail readonly read "from:(markets@axios.com OR macro@axios.com OR opening-bell@mail.beehiiv.com OR email.reuters.com) newer_than:2d" --max 8`
  - Skip welcome, verification, or sign-up confirmation emails.
  - Keep raw English email content strictly in memory; publish only original Chinese synthesis with source attribution.
- **Optional gap-fill / fallback (1–2 searches)**:
  - If a major U.S. late-session or post-close catalyst happened after the newsletters were sent (e.g., Fed decision, mega-cap earnings), or if Gmail has no fresh issue for the trading day, run 1–2 focused searches against tier-1 sources (Reuters, Bloomberg, WSJ, FT, CNBC, official releases) so the briefing stays aligned with the latest U.S. close.

## 3. Editorial Standard (Axios Spine + Multi-Newsletter Synthesis)
- **Use Axios as the structural spine**: Follow Axios Markets / Macro's natural Smart Brevity flow—organize by today's genuinely important topics (typically 1–3 items) rather than forcing fixed boilerplate slots or a rigid word count.
- **Weave in the other newsletters seamlessly**:
  - Anchor the latest U.S. close, late-session moves, and cross-market reaction with **Reuters Morning Bid (Asia / US)** so prose matches the Yahoo closing quote table.
  - Weave standout statistics, historical comparisons, or sharp angles from **Opening Bell Daily** directly into the relevant topic where they add value.
  - Synthesize by topic—never write "Reuters said…, Axios said…, Opening Bell said…".
- **Scannable Chinese output**:
  - `verdict`: One crisp top-banner sentence capturing the session's core tone and driver.
  - `briefing.items`: Array of 1–3 topic blocks, each containing:
    - `title`: Direct, concrete Chinese topic headline.
    - `lead`: 1–2 plain sentences stating what happened.
    - `bullets`: 2–4 concise points `{ label, text }`, choosing natural content-driven bold lead-ins (`为什么重要`, `关键数字`, `背后逻辑`, `市场分歧`, `接下来看`, etc.) strictly based on what the newsletters actually contain—never pad or invent empty slots.
  - `briefing.sources`: Clean list of source names actually used (e.g., `["Axios Markets", "Reuters Morning Bid", "Opening Bell Daily"]`).
