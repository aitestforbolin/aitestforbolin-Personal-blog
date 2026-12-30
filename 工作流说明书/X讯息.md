# X 讯息 · 工作流说明书

> 最后同步：2026-12-30

## 1. 一句话定位与真实成本

- **定位**：每天早上自动拉取关注 X List（`List-2`）过去 24 小时推文，由定时 Agent 提炼为「可参与机会（含安全风控操作）+ 币圈 / Web3、AI / 科技、宏观 / 美股、其他值得看（有货才显示）」中文阅读摘要，发布到首页卡片与 `/x-intelligence/` 专页并按日归档。
- **固定成本**：
  - **唯一付费项**：SocialData API（主源，\$0.0002 / 条返回推文，单次硬上限 \$0.50）。实测每天 1 页约 95–99 条推文，单次 **\$0.019–\$0.020**，折合约 **\$0.58–\$0.65 / 月**；备用源 TwitterAPI.io（\$0.00015 / 条，空页最低 \$0.00015）仅主源故障切换时才扣费。
  - **免费项**：Cloudflare Cron、GitHub Actions / Pages（\$0）；写稿复用已有 ChatGPT / Agent 订阅，无额外 API 账单。

---

## 2. 运转链路

```text
① 08:45 (北京时间) Cloudflare Cron（外部后台）
   → workflow_dispatch 触发 .github/workflows/update-x-intelligence-input.yml
   → 检查 data/x-intelligence-input.json 同日防重 → 跑离线单测
   → scripts/update_x_intelligence_input.py 采集 24h 帖子（SocialData 主 / TwitterAPI.io 备）
   → 原子写入并提交 data/x-intelligence-input.json 到 main
         │
         ▼
② ~09:15 (北京时间) 定时 Agent（按 .agents/skills/x-intelligence-publisher/SKILL.md）
   → 读取 main:data/x-intelligence-input.json → 提炼可参与机会与四类中文摘要
   → 提交 data/x-intelligence-publish-request.json 到 main
         │
         ▼（push 自动触发 .github/workflows/publish-x-intelligence.yml）
③ 校验、归档与部署（scripts/publish_x_intelligence.py）
   → 校验 requestId、北京时间当日日期、采集完整度与每条 sourceUrls 均出自素材包白名单
   → 一次提交 data/x-intelligence.json 与 data/x-intelligence/archive/YYYY-MM-DD.json
   → scripts/deploy_pages.py 触发并等待统一 Pages 部署
         │
         ▼
④ 展示：首页「X 讯息」卡片 + /x-intelligence/ 专页（含历史按日查档）
```

---

## 3. 关键规则与已做取舍（Why）

- **主备切换与预算保护**：主源 SocialData 遇网络错误/429/5xx 最多试 5 次（5/10/20/40 秒），遇 401/402/403/404 直接切换；备用源 TwitterAPI.io 从第一页重采（不跨源复用 cursor），最多试 3 次（5/10 秒）。两家共享单次 \$0.50 估算预算上限；均失败时保留上一次有效素材包并让 Actions 标红告警。
- **反幻觉与高信噪比口径**：`publish_x_intelligence.py` 强制校验每条 `sourceUrls` 必须出自当日素材包白名单；写作规则禁止句尾说教式免责声明，机会区保留安全风控/停服撤资提醒、排除交易所 VIP 营销与常规产品上新；新增第 4 类 `other`（其他值得看）承接跨界好内容，空时前端自动隐藏。
- **保留旧版归档兼容**：`data/x-intelligence/archive/` 中 2026-09-18 至 12 月初的 80 期为旧版 `schemaVersion: 1`，前端 `x-intelligence.js` 保留十几行轻量转换以保证历史可读。
- **已明确砍掉的设计（后续不要加回）**：
  - **砍掉重型回执状态机与历史触发文件**（`scripts/execution_receipt.py`、`data/x-intelligence-refresh-status.json`、`data/x-intelligence-trigger.json`）：前端从未接入状态面板，同日防重与血缘校验直接复用 `data/x-intelligence-input.json` 的 `generatedAt` 与 `executionLineage.requestId` 即可。
  - **砍掉 iCloud SMTP 成功/失败邮件通知**：与「每日市场早报」一致，成功不发报平安邮件，失败直接由 GitHub Actions 原生邮件提醒。
  - **砍掉独立作者检索自动化工作流**（`search-x-author.yml`、`scripts/search_x_author.py` 及对应请求/结果 JSON）：该能力已转为个人 Skill，不再留在仓库自动化工作流中。
  - **砍掉散落文档 `docs/x-intelligence-api-fallback.md`**：主备 API 规则统一收编进本说明书，避免多头维护。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个位置 |
| :--- | :--- |
| 增减监控的 X List | `data/x-intelligence-sources.json` |
| 调整摘要分类、可参与机会口径或过滤规则 | `.agents/skills/x-intelligence-publisher/SKILL.md` |
| 改时间窗口（24h）、预算上限（\$0.50）或最大页数（50） | `.github/workflows/update-x-intelligence-input.yml` 环境变量 |
| 改主备 API 密钥（`SOCIALDATA_API_KEY` / `TWITTERAPI_IO_API_KEY`） | GitHub 仓库 Settings → Secrets and variables → Actions |
| 改每日采集触发时间（默认 08:45） | **Cloudflare 后台**对应 Cron Worker |
| 改首页卡片或 `/x-intelligence/` 专页样式 | `home-x-intelligence.{js,css}` 或 `site/x-intelligence/x-intelligence.{js,css}` |

---

## 5. 现役文件清单

### 采集与发布工作流
- `.github/workflows/update-x-intelligence-input.yml`：每日 08:45 采集工作流（同日防重、单测、拉取与提交输入包）。
- `.github/workflows/publish-x-intelligence.yml`：监听写作提交、生成成品与归档、触发统一 Pages 部署。

### 核心脚本
- `scripts/update_x_intelligence_input.py`：主采集脚本（翻页、预算控制、去重、引用/转推上下文展开与原子落盘）。
- `scripts/x_intelligence_providers.py`：SocialData（主）与 TwitterAPI.io（备）接口适配、重试与字段标准化。
- `scripts/publish_x_intelligence.py`：写稿校验（日期、血缘、链接白名单）并生成成品与当日归档。
- `scripts/deploy_pages.py`：全站共用的统一 GitHub Pages 部署触发与等待脚本。

### 写作规范与数据
- `.agents/skills/x-intelligence-publisher/SKILL.md`：定时 Agent 写稿规范与提交 JSON 协议。
- `data/x-intelligence-sources.json`：关注的 X List 配置清单。
- `data/x-intelligence-input.json`：每日采集产出的 24h 去重帖子素材包（同时承担同日防重与血缘校验）。
- `data/x-intelligence-publish-request.json`：写稿 Agent 提交的结构化摘要中转文件。
- `data/x-intelligence.json`：最新一期线上成品数据。
- `data/x-intelligence/archive/YYYY-MM-DD.json`：历史按日归档目录。

### 前端展示
- `site/home-x-intelligence.js`：首页「X 讯息」卡片数据加载与要点渲染。
- `site/home-x-intelligence.css`：首页「X 讯息」卡片样式。
- `site/x-intelligence/index.html`：`/x-intelligence/` 专页 HTML 结构。
- `site/x-intelligence/x-intelligence.js`：专页渲染、历史日期查档与旧版 v1 归档兼容。
- `site/x-intelligence/x-intelligence.css`：专页排版与卡片样式。

### 离线测试
- `tests/test_x_intelligence_fallback.py`：覆盖主备切换、重试、分页、预算熔断与失败保留旧包。
- `tests/test_publish_x_intelligence.py`：覆盖字段校验、原帖白名单、空包防护与同日归档覆盖。
