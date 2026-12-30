# 比特币现货 ETF 资金流 · 工作流说明书

> 最后同步：2026-12-30

## 1. 一句话定位与真实成本

- **定位**：博客首页 `#btc-etf-flow`（「比特币现货ETF资金流」）信号卡片，自动抓取 Farside Investors 每日美国比特币现货 ETF 净流入/流出总计，展示最新一日、近 5 个交易日累计与当前连续同向天数。
- **固定成本**：**$0 / 月**（公开仓库 GitHub Actions 免费额度、无付费 API、无 LLM 调用；外部桥接接口免费）。

---

## 2. 运转链路

```text
外部 Cloudflare Cron 触发器（北京时间 14:30、18:30 发 workflow_dispatch；亦支持手动触发）
  │
  ▼
.github/workflows/update-btc-etf-flow.yml
  ├─ 1. 运行单元测试：tests/test_btc_etf_flow.py
  ├─ 2. 运行采集脚本：scripts/update_btc_etf_flow.py
  │      ├─ 优先请求桥接接口：farside-etf-bridge.laibocszd.chatgpt.site/api/btc-etf-flow
  │      └─ 失败则回退直连 Farside 原站 HTML 解析
  │      → 校验最近 5 个交易日 Total 均已公布（未齐则静默保留旧文件）
  │      → 比对现有 JSON 的 latest 与 rows：无实质变化则跳过写入（0 commit、0 部署）
  ├─ 3. 有实质变更 → commit & push 到 main（最多 3 次 rebase 重试）
  └─ 4. 触发统一部署：scripts/deploy_pages.py → 全站 GitHub Pages 上线
  │
  ▼
首页 site/index.html（#btc-etf-flow）加载 site/btc-etf-flow-signal.js
  → fetch("data/btc-etf-flow.json", { cache: "no-store" })
  → 百万美元换算为亿美元，渲染 3 张信号卡
```

---

## 3. 关键规则与已做取舍（Why）

- **永远不用 GitHub Actions `schedule` 自动排期**：定时触发固定走外部 Cloudflare Cron（`workflow_dispatch`）；即使周末或节假日触发，也会被“数据未变跳过写入”拦截，0 commit、0 Pages 部署。
- **5 日 Total 齐备底线**：只要最近 5 个交易日中有任意一天尚未公布总计（`Total` 为空或 `-`），直接放弃覆盖并保留上一份完整 JSON，防止首页出现空值或白屏；单只基金缺失不影响当日总计。
- **数据未变不落盘（防空提交）**：写入前对比 `latest` 与 `rows`，未变时保留原 `updated_at` 并直接退出，避免节假日/周末/二次补抓时无意义提交和触发全站 Pages 重建。
- **为何保留桥接接口**：Farside 官网启用了 Cloudflare JS Challenge（`HTTP 403`），GitHub Actions 无法直接抓取；当前由 `farside-etf-bridge.laibocszd.chatgpt.site` 免费代理。
- **已明确砍掉的设计（后续不要加回）**：
  - 砍掉 GitHub Actions `schedule` 自动排期（永久禁用，统一使用 Cloudflare Cron）；
  - 砍掉“数据未变仍每次刷新 `updated_at` 触发 commit 与全站 Pages 部署”的空跑行为；
  - 砍掉 `data/btc-etf-flow.json` 中前端不读取的冗余元字段 `source`、`source_url`、`unit`（仅保留 `updated_at`、`latest`、`rows`）；
  - 砍掉 `site/editorial-refresh.css` 中旧版图表卡片残留的 5 组僵尸样式（`.btc-etf-panel`、`.btc-etf-stat`、`.btc-etf-chart`、`.btc-etf-source-link`、`.btc-etf-summary`）、合并 `site/btc-etf-flow-signal.css` 重复选择器并清理 `site/index.html` 重复的 `data-btc-etf-flow` 属性；
  - 砍掉各基金明细、BTC 价格联动和历史柱状图，首页仅保留 3 个核心信号数字。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个位置 |
| :--- | :--- |
| 调整抓取时间点 | **Cloudflare 后台** 对应 Cron 触发器（或在 GitHub Actions 手动 Run） |
| 更换数据源或桥接地址、调整统计窗口天数 | `scripts/update_btc_etf_flow.py`（顶部常量 `FARSIDE_BRIDGE_URL`、`SUMMARY_DAYS`） |
| 改区块标题、说明文案或外链来源 | `site/index.html`（`#btc-etf-flow` 区块） |
| 改数值换算（亿美元）或 3 张信号卡文案 | `site/btc-etf-flow-signal.js` |
| 改信号卡配色、网格布局与移动端适配 | `site/btc-etf-flow-signal.css` 与 `site/editorial-refresh.css`（`.btc-etf-flow-head`） |

---

## 5. 现役文件清单

- **触发与采集**：
  - `.github/workflows/update-btc-etf-flow.yml`：接收外部 Cloudflare Cron 的 `workflow_dispatch`（及手动触发），串联单测、抓取、推送与统一 Pages 部署
  - `scripts/update_btc_etf_flow.py`：请求桥接接口（失败回退直连）、校验 5 日总计、计算连续同向天数、数据未变跳过写入
  - `scripts/deploy_pages.py`：全站共用统一部署脚本，在数据有实质变化并推送 `main` 后触发 GitHub Pages 部署
- **静态数据**：
  - `data/btc-etf-flow.json`：精简版资金流快照（仅含 `updated_at`、`latest`、`rows`）
- **首页前端展示**：
  - `site/index.html`（`#btc-etf-flow` 区块）：首页容器、标题与 Farside Investors 外链
  - `site/btc-etf-flow-signal.js`：拉取静态 JSON、单位换算并渲染 3 张信号卡片
  - `site/btc-etf-flow-signal.css`：3 格信号卡片及移动端响应式样式
  - `site/editorial-refresh.css`（`.btc-etf-flow-head` 规则）：首页改版后的区块标题与分割线样式
- **测试与总图**：
  - `tests/test_btc_etf_flow.py`：4 项离线单元测试（字段精简、单基金缺失、Total 未齐保留旧数据、数据未变跳过写入、直连回退）
  - `tests/test_pages_deployment.py`：校验工作流正确接入全站统一部署链路
  - `data/pipeline-registry.json`：全站管线地图登记项
  - `README.md`：仓库根目录总览表登记项
- **外部依赖（不在仓库内）**：
  - Cloudflare Cron 定时触发器（每日北京时间 14:30、18:30 触发 `workflow_dispatch`）
  - 桥接接口 `https://farside-etf-bridge.laibocszd.chatgpt.site/api/btc-etf-flow`（代理抓取 Farside 表格）
