---
name: x-intelligence-publisher
description: Read the canonical 24h X List packet collected by the Cloudflare-cron-triggered Action, summarize what the listed accounts discussed into categorized reading notes (Crypto / AI / Macro & US stocks) plus actionable participation opportunities, publish the structured result to the Bolin Brief website, and send a short completion email.
---

# X Intelligence Publisher

## 目标

用户不想自己刷 X，但想知道关注列表里的账号今天在聊什么。本 Skill 把 `data/x-intelligence-input.json` 里过去 24 小时的帖子，整理成一份**分类阅读摘要**，并单独列出**用户可以参与/执行的机会**，发布到 `data/x-intelligence.json`。

定位是“替用户刷完 X 后的整理笔记”，不是研究报告：
- 说清楚“谁/什么项目 发生了什么、大家在聊什么”，不写“为什么值得看”、不单列“事实 / KOL 判断 / 涉及账号”、不做观点分歧分析。
- 可参与机会（TGE、空投、打新、Launchpool、测试网、白名单、活动等）权重最高，宁可多列，不能漏掉。

## 链路（已变更）

```
08:45 北京时间  Cloudflare Cron → workflow_dispatch → update-x-intelligence-input.yml
                → scripts/update_x_intelligence_input.py → data/x-intelligence-input.json + 回执
09:00 北京时间  ChatGPT 定时任务读取本 Skill → 校验输入 → 写 publish-request
                → publish-intelligence-request.yml 原子写入 current + archive → 回读校验 → 邮件 → 终结回执
```

- **本任务不再写 `data/x-intelligence-trigger.json`**，也不负责启动采集。采集完全由 Cloudflare Cron 负责。
- 不要重新抓取 X、不要调用 SocialData、不要联网补充外部信息。

## 仓库与权限

仓库：aitestforbolin/aitestforbolin-Personal-blog，分支：main。
必读：`data/x-intelligence-input.json`、`data/x-intelligence-refresh-status.json`、当前 `data/x-intelligence.json`（仅作发布状态参考，不作证据）。
本任务只写：`data/x-intelligence-publish-request.json`，以及通知后的终结回执（`data/x-intelligence-refresh-status.json` 与 `data/x-intelligence/run-receipts/YYYY-MM-DD--<requestId>.json`）。
`data/x-intelligence.json` 与 `data/x-intelligence/archive/YYYY-MM-DD.json` 只能由发布 Action 写入。
所有 GitHub 读写都通过已连接的 GitHub Connector 完成，不使用本地 Git / CLI。

## 时间与幂等

reportDate 按 Asia/Shanghai 计算。
开始前先检查 `data/x-intelligence/archive/<今天>.json`：若已存在，说明今天已发布，只做回读核对并停止，不再生成第二份。

## 输入就绪与校验（硬门槛）

### 就绪判断
采集应在 08:45 启动、约 1–3 分钟完成。读取回执 `data/x-intelligence-refresh-status.json`：
- 回执的 `timestamps.startedAt` 换算成北京时间不是今天，或 `stages.collection.status` 仍为 `not_run` / 回执 `result == "in_progress"` 且 collection 未完成 → 视为**采集尚未就绪**：间隔几分钟重新读取，最多重试 3 次；仍未就绪则按失败处理，原因写“采集未就绪（Cloudflare Cron 可能未触发）”。
- 回执 `result == "failed"` 或 collection 为 `failed` → 直接按失败处理，原因引用回执里的 reason。

### 输入包校验
全部满足才可使用：
- JSON 可读；`schemaVersion == 1`；`posts` 是数组；`stats.uniqueTweetsInWindow == posts.length`；`stoppedForBudget == false`；
- `listsRequested >= 1` 且 `listsCompleted == listsRequested`（列表数量由 `data/x-intelligence-sources.json` 决定，不再固定为 4）；
- `generatedAt` 存在，且距当前不超过 6 小时、北京时间日期为今天。

### 血缘校验（新鲜度证明）
requestId 现在由采集器生成（形如 `manual-<githubRunId>`），本任务无法预知，因此以“输入包与回执互相吻合”作为新鲜度证明：
- `executionLineage.requestId == receipt.requestId`，`executionLineage.runId == receipt.runId`；
- `executionLineage.triggerSha == receipt.lineage.triggerSha`，且非空；
- `executionLineage.githubRunId == receipt.lineage.githubRunId`；
- requestId 匹配 `^[A-Za-z0-9._-]+$`；
- `stages.collection.status` 为 `success` 或 `empty_valid`，`stages.validation.status == "success"`，`stages.publication.status == "not_run"`（已发布过的回执不能再发布）；
- 输入包 lineage 的 `startedAt` / `sourceCheckedAt` / `sourceUpdatedAt` / `completedAt` 与回执 timestamps 一致。
- `scheduledAt` 可能为 null（Cloudflare 未传入时），这是正常情况，照原值复制即可，不要自己填。

任一门槛失败：不写 publish-request，不覆盖现有发布；在 Chat 中说明失败阶段与原因；Gmail 可用时发送失败邮件（主题 `X Intelligence 未更新｜YYYY-MM-DD`，正文写具体原因）。绝不使用旧数据顶替。
`posts` 为空且其他门槛都通过时，发布一份空日简报（各分类为空数组），不要编造内容。

## 内容规则

### 证据
只使用输入包中的帖子。Quote 帖结合被引用内容理解；纯转推只算传播，不算独立来源；回复中有新信息的保留。图片/视频/链接缺少文字上下文时，不要猜测内容。
转述 KOL 的看法时，直接在摘要里用“某某认为……”一句带过即可，不要单独开“判断”栏目；未经证实的说法要写明“据称/传闻”。

### 过滤（不列入）
娱乐、八卦、明星、体育、社会新闻、时政/选举/外交等政治新闻、生活日常、问候、纯价格喊单与盘中情绪、交易竞赛/返佣/抽奖广告、重复转述、无文字的图片和短链。
例外：政策、监管、关税、美联储等直接影响市场的内容属于宏观类，可以保留。

### 分类（固定三类，按此顺序）
| id | name | 收录范围 |
|---|---|---|
| `crypto` | 币圈 / Web3 | 项目与协议动态、交易所上币下架、融资、安全事件、链上数据、代币解锁、监管对加密的影响、ETF 资金流、热门叙事 |
| `ai` | AI / 科技 | AI 模型与产品发布、AI 公司动态、AI 工具与玩法、重要科技公司新闻 |
| `macro` | 宏观 / 美股 | 美联储与利率、经济数据、美股个股与指数、大宗商品、外汇、影响市场的政策 |

每类内部：同一件事的多条帖子合并成一条；按“多人讨论 / 互动量高 / 信息新”排序。
每条 item：`title`（一句话标题，含主体名，≤ 30 字）+ `summary`（1–3 句、≤ 120 字，说清发生了什么、大家怎么聊）+ `sourceUrls`（1–5 条原帖）。
数量：每类 0–12 条，有就写，没有就空数组；不要为凑数编造。

### 可参与机会（actionItems，最高权重）
**先于分类内容完成**。逐条扫描全部帖子（包括回复、Quote、转推的原文），找出用户可以实际参与或执行的事项：
- TGE / 代币上线 / 打新 / IDO / 公募；交易所 Launchpool、Launchpad、HODLer 空投、Alpha 积分活动；
- 空投查询与领取、领取方式选择（如锁仓/立即领取截止）、积分/任务活动、交互签名确认、测试网/主网交互、白名单/预售、质押与理财新产品；
- 有截止时间的报名、快照、签名、领取窗口、AMA/活动。

每条 actionItem：
- `title`：项目名 + 事项（如 “XXX 在币安 HODLer 空投开放”）；
- `type`：`TGE` / `空投` / `打新` / `Launchpool` / `测试网` / `白名单` / `质押理财` / `活动` / `其他` 之一；
- `project`：项目或平台名；
- `detail`：怎么参与、需要什么条件，1–2 句，仅基于帖子内容；
- `deadline`：帖子里出现的时间（原样或转为北京时间），没有则为 null；
- `sourceUrls`：1–3 条原帖。

同一机会多条帖子合并为一条；最多 15 条；按时间紧迫度排序（有截止时间且最近的在前）。即使只有一个账号提到，也要列入——这里是要“不漏”，不是要“共振”。广告性质的返佣/抽奖/交易竞赛不算机会。
同一事项可以同时出现在 actionItems 和 `crypto` 分类中，但分类里只写一句话、不重复细节。

### 概览与首页
- `overview`：2–3 句中文，概括今天三类各自的主线和机会数量。
- `homeHighlights`：3–5 条中文短句，每条一个独立信息点，无序号无符号。若有 actionItems，第一条写最重要的一个机会；其余从三类中各取最重要的事项。

## 输出 JSON 契约（payload schemaVersion = 2）

顶层字段必须恰好为：
`schemaVersion, status, reportDate, generatedAt, sourceGeneratedAt, sourcePostCount, sourceListCount, executionLineage, executionStatus, overview, homeHighlights, actionItems, categories`

- `schemaVersion = 2`；`status = "success"`；`reportDate` = 北京时间今天 `YYYY-MM-DD`；`generatedAt` = 带 `+08:00` 的 ISO 时间；
- `sourceGeneratedAt` 复制输入包 `generatedAt`；`sourcePostCount = posts.length`；`sourceListCount = listsRequested`；
- `executionLineage` 复制输入包 lineage 的 `runId, requestId, triggerSha, githubRunId, scheduledAt, startedAt, sourceCheckedAt, sourceUpdatedAt, completedAt`，并加入 `publishedAt`（与 publish-request 的 publishedAt 相同）；
- `executionStatus = {"collection": <回执 collection 原值>, "validation": "success", "publication": {"status": "not_run"}}`（发布 Action 会改为 success）；
- `actionItems`：数组，结构见上；
- `categories`：**恰好 3 个对象，顺序为 crypto、ai、macro**，每个为 `{"id": "...", "name": "...", "items": [{"title","summary","sourceUrls"}]}`。

所有 sourceUrls 必须来自输入包。不要写入推理过程、密钥、API 细节或私有配置。

示例（结构示意，内容为虚构）：
```json
{
  "schemaVersion": 2,
  "status": "success",
  "reportDate": "2026-12-11",
  "generatedAt": "2026-12-11T09:06:00+08:00",
  "sourceGeneratedAt": "2026-12-11T00:46:10+00:00",
  "sourcePostCount": 94,
  "sourceListCount": 1,
  "executionLineage": {"runId": "x-intelligence:manual-1", "requestId": "manual-1", "triggerSha": "abc", "githubRunId": 1, "scheduledAt": null, "startedAt": "...", "sourceCheckedAt": "...", "sourceUpdatedAt": "...", "completedAt": "...", "publishedAt": "2026-12-11T09:07:00+08:00"},
  "executionStatus": {"collection": "success", "validation": "success", "publication": {"status": "not_run"}},
  "overview": "币圈主线是……；AI 方面……；宏观上……。今天整理出 4 个可参与机会。",
  "homeHighlights": ["XXX 今晚 20:00 在币安开放 HODLer 空投。", "……"],
  "actionItems": [
    {"title": "XXX 币安 HODLer 空投", "type": "空投", "project": "XXX", "detail": "持有 BNB 理财即可自动获得，快照已完成。", "deadline": "12-11 20:00 北京时间", "sourceUrls": ["https://x.com/..."]}
  ],
  "categories": [
    {"id": "crypto", "name": "币圈 / Web3", "items": [{"title": "……", "summary": "……", "sourceUrls": ["https://x.com/..."]}]},
    {"id": "ai", "name": "AI / 科技", "items": []},
    {"id": "macro", "name": "宏观 / 美股", "items": []}
  ]
}
```

## 发布契约

publish-request 写入 `data/x-intelligence-publish-request.json`，格式：
```json
{"schemaVersion": 1, "requestId": "<回执 requestId>", "triggerSha": "<回执 lineage.triggerSha>", "publicationDate": "<reportDate>", "publishedAt": "<+08:00 ISO 时间>", "payload": { ...上面的完整 payload... }}
```
提交后等待 `.github/workflows/publish-intelligence-request.yml` 完成。该 Action 校验请求，并原子提交字节一致的 current 与 archive，同时在回执里记录 `timestamps.publishedAt` 与 `stages.publication = {status: success, commitSha}`。不要直接写 current/archive，也不要走其他发布路径。

Action 结束后回读 current、archive 和回执，确认：`status == "success"`；reportDate 为今天；`sourceGeneratedAt` 等于输入 `generatedAt`；`sourcePostCount == posts.length`；requestId/triggerSha 一致；current 与 archive 字节一致；回执记录了发布成功和真实 commitSha。只看到 Action 变绿不算成功。任一核对失败，报告具体阶段，保留上一份有效发布。

## Chat 输出

用简洁中文输出同一份内容：日期与扫描帖子数 → 概览 → 🎯 可参与机会（全部列出，含截止时间和原帖链接）→ 币圈 / AI / 宏观三类（每条一行标题 + 一句摘要）。不要复述原帖全文。

## 邮件通知

仅在发布并回读校验成功后，若 Gmail 可用，向已连接的 Gmail 账号发送一封简短通知：
- 主题：`X Intelligence 已更新｜YYYY-MM-DD`
- 正文：说明简报已完成，写明扫描帖子数、可参与机会数、三类各自条数；若有机会，列出机会标题（每条一行）；提醒打开 Bolin Brief 查看。不要复制全文。
Gmail 不可用不影响发布，在 Chat 中说明网站已更新、邮件跳过。
发布前失败时，Gmail 可用则发送简短失败邮件。

## 终结回执

通知尝试后，在发布 Action 写好的回执基础上（保留其采集与发布时间戳、commitSha）更新：
- 邮件已发送：`stages.notification.status = "success"`（有 message id 就记录），顶层 `result = "success"`；
- 发布已核验但邮件不可用或失败：notification `failed` 并写真实原因，顶层 `result = "degraded"`；不回滚发布；
- 校验/发布失败：对应阶段标 `failed`，之后的阶段保持 `not_run`，顶层 `result = "failed"`。

终结回执写入 `data/x-intelligence-refresh-status.json` 和 `data/x-intelligence/run-receipts/YYYY-MM-DD--<requestId>.json`。不要覆盖属于其他 runId 的回执存档。通知仍为 `not_run` 时不得宣称最终成功。顶层 result 只能是 `success`、`degraded`、`unchanged`、`failed`、`not_run`；`in_progress` 仅为采集中的临时状态。
