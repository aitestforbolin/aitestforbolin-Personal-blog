# Cloudflare Workers 与 Cron 调度总览 · 工作流说明书

> 最后同步：2026-12-30

## 1. 一句话定位与资源配额

- **定位**：全站外部调度、边缘接口与免费健康巡检总账本。统一登记 Cloudflare 账号下所有现役 Worker、Cron Trigger、绑定资源及对应 GitHub Actions 工作流，避免误删、重复建 Worker 或撞免费额度上限。
- **固定成本**：**\$0 / 月**（Cloudflare Workers Free 套餐）。
- **配额水位**：
  - **Workers 数量**：7 个（免费版上限 100；含 3 个已清空 Cron 的旧 `trigger-*` 48h 热备回滚 Worker）
  - **Cron Triggers**：**1 / 5（剩余 4 个免费名额）**
  - **KV Namespaces**：2 个（`us-macro-data` 用于首页宏观手动刷新限流；`site-health-sentinel` 用于全站健康快照与 24h 重跑防抖）
  - **自定义域名（Zone）**：0 个（所有 Worker 均运行在 `*.workers.dev`）

---

## 2. 现役 Worker 与 Cron 全景表

### A. 统一单 Cron 路由调度器 + 边缘哨兵（仅占用 1/5 Cron 名额）

- **Worker 名称**：`trigger-pm-rader`
  - 只读排期自检：`https://trigger-pm-rader.sth9z8wwrp.workers.dev/`
  - 只读全站健康报告：`https://trigger-pm-rader.sth9z8wwrp.workers.dev/health`（加 `?live=1` 可实时只读复测）
- **Cron 表达式**：`*/15 * * * *`（每 15 分钟唤醒一次，每天 96 次，占免费额度 10 万次/天的 0.1%）
- **绑定资源**：`GITHUB_TOKEN`（Secret）、`SITE_HEALTH_KV`（KV `site-health-sentinel`）、`QUOTES_WORKER`（Service Binding → `update-home-yahoo-quotes`）、`FEDWATCH_WORKER`（Service Binding → `fedwatch`）
- **核心机制**：
  1. **定时任务派发**：按 `event.scheduledTime` 匹配下方 7 条排期表，使用 `Promise.allSettled` 故障隔离 + 2 次短退避重试（3s / 6s）并发派发 `workflow_dispatch`；
  2. **每日两次全站健康巡检与 L0 自动重跑**：每天北京时间 **10:00**（UTC `02:00`）与 **20:00**（UTC `12:00`）并行检查线上 10 路 `data/*.json`、10 个核心页面、2 个边缘 Worker 与最近 24h Actions 状态；若发现数据超时或 Workflow 失败，按 KV 24h 防抖自动重跑 1 次并把报告写入 `SITE_HEALTH_KV`（详见 `全站巡检与自愈.md`）。

| 排期 ID | 北京时间（UTC+8） | UTC 规则 | 派发目标 Workflow | 专属 `inputs` | 对应说明书 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `youtube-discovery` | 每周日 06:00 | `22:00` `Sat` | `update-youtube-discovery.yml` | `{}` | `YouTube发现页.md` |
| `market-briefing` | 周二至周六 08:15 | `00:15` `Tue–Sat` | `build-market-briefing-packet.yml` | `{}` | `每日市场早报.md` |
| `us-macro-calendar` | 每日 08:15 | `00:15` 每天 | `update-us-macro-calendar.yml` | `{ trigger_source: "cloudflare-cron" }` | `美国数据日历.md` |
| `x-intelligence` | 每日 08:45 | `00:45` 每天 | `update-x-intelligence-input.yml` | `{ scheduled_at, trigger_source: "cloudflare-cron" }` | `X讯息.md` |
| `btc-etf-flow-1430` | 周二至周六 14:30 | `06:30` `Tue–Sat` | `update-btc-etf-flow.yml` | `{}` | `比特币现货ETF资金流.md` |
| `roundtable` | 周一至周五 16:00 | `08:00` `Mon–Fri` | `build-roundtable-packet.yml` | `{ max_yt_gemini: "6" }` | `圆桌播客.md` |
| `btc-etf-flow-1830` | 周二至周六 18:30 | `10:30` `Tue–Sat` | `update-btc-etf-flow.yml` | `{}` | `比特币现货ETF资金流.md` |
| `site-health-patrol` | 每日 10:00 / 20:00 | `02:00` / `12:00` 每天 | Worker 内置巡检 + L0 按需重跑 | 无（写入 `SITE_HEALTH_KV`） | `全站巡检与自愈.md` |

*(注：旧的 `trigger-btc-etf-flow`、`trigger-market-briefing`、`trigger-x-pull` 已清空全部 Cron Trigger，暂留作 48 小时热备回滚，首轮 24–48h 验收通过后可随时删除。)*

### B. 纯 HTTP 接口类（0 Cron）

| Worker 名称 | 路径 / 功能 | 上游数据源 / 动作 | 绑定密钥/存储 | 对应说明书 |
| :--- | :--- | :--- | :--- | :--- |
| `us-macro-data` | `POST /trigger`：首页宏观基本面「手动刷新」限流触发（2 分钟冷却 + 每日上限 10 次） | 派发 `update-us-macro-data.yml` | `GITHUB_TOKEN`、`FRED_API_KEY`、`MACRO_KV` | `美国宏观核心数据.md` |
| `fedwatch` | `/`、`/fedwatch`：实时计算 CME FedWatch 利率概率 | Yahoo Finance（ZQ 期货）+ 静态基准利率快照 | 无 | `美联储SEP与FedWatch.md` |
| `update-home-yahoo-quotes` | `/`：代理首页 9 项主要资产实时报价 | Yahoo Finance / CNBC | 无 | `主要资产价格.md` |

---

## 3. 关键硬规则与踩坑经验（Why）

- **全站禁止 GitHub Actions `on.schedule`**：所有定时任务统一由上述单 Cron 调度器 `trigger-pm-rader`（历史遗留名称，原 Polymarket 全球热点雷达已下线）通过 `workflow_dispatch` 触发，彻底规避 GitHub Actions 定时漂移与 60 天自动停用问题。
- **单 Cron 路由分发（1/5 名额撑起全站）**：以后新增任何定时 Workflow，**不要新建 Cron Trigger 或新 Worker**，只需在 `trigger-pm-rader` 的 `JOBS` 数组加 1 行（时间对齐 `:00 / :15 / :30 / :45`）即可。
- **`*.workers.dev` 上 `caches.default` 无效（重要踩坑）**：账号未绑定自定义域名 Zone 时，Cloudflare Cache API（`caches.default`）每次 `match()` 永远返回空、`put()` 静默丢弃。因此**不要**把需要强缓存或上游严苛限流（如 Forex Factory 429）的接口做成纯 `*.workers.dev` 实时代理，优先改为「Cron 触发 GitHub Actions 生成静态 JSON 快照」或显式绑定 KV。
- **同账号 Worker 互调必须用 Service Binding（重要踩坑）**：在 Cloudflare Workers 内直接 `fetch()` 同账号其他 `*.workers.dev` 域名会返回 HTTP 404，因此 `trigger-pm-rader` 巡检 `update-home-yahoo-quotes` 与 `fedwatch` 必须通过原生 Service Binding 内部直连（0 延迟、不计外网 subrequest）。
- **已下线的历史 Worker**：旧 `update-us-calender` 已拆解下线（日历迁至静态快照 + `trigger-pm-rader` 定时，FedWatch 迁至专用 `fedwatch` Worker），消除命名错位。
- **不在仓库保留 Worker 代码副本**：所有外部 Worker 直接在 Cloudflare 后台（或通过 Cloudflare API）维护，仓库仅保留本说明书与各业务说明书同步记录。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个位置 |
| :--- | :--- |
| 增删定时任务或调整触发时间 | 修改 `trigger-pm-rader` Worker 代码顶部 `JOBS` / `HEALTH_SLOTS` 数组（对齐 `:00/:15/:30/:45`，注意换算 UTC = 北京时间 - 8 小时） |
| 快速核对当前线上排期表 / 最新全站健康状态 | 浏览器打开 `https://trigger-pm-rader.sth9z8wwrp.workers.dev/` 或 `/health`（加 `?live=1` 实时只读复测） |
| 轮换 GitHub PAT（`GITHUB_TOKEN`） | 仅需更新 `trigger-pm-rader` 与 `us-macro-data` 共 2 个 Worker 的 Secret |
| 排查定时任务与巡检日志 | Cloudflare 后台 `trigger-pm-rader` → **Logs / Observability**（查 `dispatch_ok` / `dispatch_error` / `health_patrol`），配合 GitHub Actions 运行历史对照 |
