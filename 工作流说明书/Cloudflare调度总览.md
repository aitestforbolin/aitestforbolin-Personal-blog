# Cloudflare Workers 与 Cron 调度总览 · 工作流说明书

> 最后同步：2026-12-27

## 1. 一句话定位与资源配额

- **定位**：全站外部调度与边缘接口总账本。统一登记 Cloudflare 账号下所有现役 Worker、Cron Trigger、绑定资源及对应 GitHub Actions 工作流，避免误删、重复建 Worker 或撞免费额度上限。
- **固定成本**：**\$0 / 月**（Cloudflare Workers Free 套餐）。
- **配额水位**：
  - **Workers 数量**：7 个（免费版上限 100）
  - **Cron Triggers**：**4 / 5（剩余 1 个免费名额）**
  - **KV Namespaces**：1 个（`us-macro-data`，用于首页宏观基本面手动刷新冷却与每日计数）
  - **自定义域名（Zone）**：0 个（所有 Worker 均运行在 `*.workers.dev`）

---

## 2. 现役 Worker 与 Cron 全景表

### A. 定时调度类（占用 4/5 Cron 名额）

| Worker 名称 | Cron（UTC） | 北京时间（UTC+8） | 派发目标 Workflow | 绑定密钥/存储 | 对应说明书 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `trigger-btc-etf-flow` | `30 6,10 * * TUE-SAT` | 周二至周六 14:30、18:30 | `update-btc-etf-flow.yml` | `GITHUB_TOKEN` | `比特币现货ETF资金流.md` |
| `trigger-market-briefing` | `17 0 * * TUE-SAT` | 周二至周六 08:17 | `build-market-briefing-packet.yml` | `GITHUB_TOKEN` | `每日市场早报.md` |
| `trigger-pm-rader` | `0 0,8 * * *` | 每日 08:00；周一至周五 16:00 | 08:00 → `collect-polymarket-radar.yml`、`update-us-macro-calendar.yml`<br>16:00（工作日）→ `build-roundtable-packet.yml` | `GITHUB_TOKEN` | `全球热点雷达.md`、`美国数据日历.md`、`圆桌播客.md` |
| `trigger-x-pull` | `45 0 * * *` | 每日 08:45 | `update-x-intelligence-input.yml` | `GITHUB_TOKEN` | `X讯息.md` |

### B. 纯 HTTP 接口类（0 Cron）

| Worker 名称 | 路径 / 功能 | 上游数据源 / 动作 | 绑定密钥/存储 | 对应说明书 |
| :--- | :--- | :--- | :--- | :--- |
| `us-macro-data` | `POST /trigger`：首页宏观基本面「手动刷新」限流触发（2 分钟冷却 + 每日上限 10 次） | 派发 `update-us-macro-data.yml` | `GITHUB_TOKEN`、`FRED_API_KEY`、`MACRO_KV` | `美国宏观核心数据.md` |
| `fedwatch` | `/`、`/fedwatch`：实时计算 CME FedWatch 利率概率 | Yahoo Finance（ZQ 期货）+ 静态基准利率快照 | 无 | `美联储SEP与FedWatch.md` |
| `update-home-yahoo-quotes` | `/`：代理首页 9 项主要资产实时报价 | Yahoo Finance / CNBC | 无 | `主要资产价格.md` |

---

## 3. 关键硬规则与踩坑经验（Why）

- **全站禁止 GitHub Actions `on.schedule`**：所有定时任务统一由上述 Cloudflare Cron 通过 `workflow_dispatch` 触发，彻底规避 GitHub Actions 定时漂移与 60 天自动停用问题。
- **合并定时任务省 Cron 名额**：`trigger-pm-rader` 用 1 条 Cron（`0 0,8 * * *`）按 UTC 小时/星期分流，同时承担每日 08:00 的 Polymarket + 美国宏观日历，以及工作日 16:00 的圆桌播客采集；未来新增定时任务也优先合入已有 Cron Worker，不浪费名额。
- **`*.workers.dev` 上 `caches.default` 无效（重要踩坑）**：账号未绑定自定义域名 Zone 时，Cloudflare Cache API（`caches.default`）每次 `match()` 永远返回空、`put()` 静默丢弃。因此**不要**把需要强缓存或上游严苛限流（如 Forex Factory 429）的接口做成纯 `*.workers.dev` 实时代理，优先改为「Cron 触发 GitHub Actions 生成静态 JSON 快照」或显式绑定 KV。
- **已下线的历史 Worker**：旧 `update-us-calender` 已拆解下线（日历迁至静态快照 + `trigger-pm-rader` 定时，FedWatch 迁至专用 `fedwatch` Worker），消除命名错位。
- **不在仓库保留 Worker 代码副本**：所有外部 Worker 直接在 Cloudflare 后台（或通过 Cloudflare API）维护，仓库仅保留本说明书与各业务说明书同步记录。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个位置 |
| :--- | :--- |
| 调整任意定时任务的执行时间 | Cloudflare 后台对应 Worker → **Triggers → Cron Triggers**（注意换算 UTC = 北京时间 - 8 小时） |
| 轮换 GitHub PAT（`GITHUB_TOKEN`） | 同步更新上述 5 个带 `GITHUB_TOKEN` 的 Worker（4 个 `trigger-*` + `us-macro-data`） |
| 新增一个定时任务 | 合并进 `trigger-pm-rader` 等已有 Cron Worker 的 `scheduled()` 逻辑（不占新 Cron 名额） |
| 排查定时任务是否按时触发 | Cloudflare 后台对应 Worker → **Logs / Observability**，配合 GitHub Actions 运行历史对照 |
