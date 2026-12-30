# 跨账号全局 Skill · 说明书

> 最后同步：2026-12-30
> 归属：Antigravity 账号云端（主脑思考、复盘与 GitHub 工程）＋ 跨端静默记忆捕获

本表只记录脱敏后的门牌号与触发场景，不存放私人邮箱、密钥或私密路径。凡新增、修改或停用账号级全局 Skill，请同步更新下表对应行。

| Skill | 呼出方式 | 什么时候想起它 | 一句话功能 | 运行阵地 | 触发方式 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `model-fusion` | `请用 model-fusion 审议：___` | 面对重要决策、架构取舍，或单一模型回答拿不准方向时 | 顶配三家族（Anthropic Opus + OpenAI Astra + DeepSeek Pro）并行独立作答、匿名同行质询，由 Gemini 盲审裁判并汇总美元成本 | Antigravity | 主动呼出 |
| `community-scout` | `先用 community-scout 查社区：___` | 面对新问题、技术选型，或准备搭建新工作流之前 | 定向检索 GitHub、Reddit、Hacker News 真实踩坑与反方观点，给出 Adopt / Extend / Compose / Build 四选一极简建议 | Antigravity | 主动呼出 |
| `workflow-runbook` | `请用 workflow-runbook 盘点：___` | 自动化链路看不清、成本不明，或准备去冗余瘦身与沉淀文档时 | 做链路架构第一性原理审查、全量文件与成本盘点，并按固定模板沉淀一页纸活说明书到 `工作流说明书/` | Antigravity | 主动呼出 |
| `weekly-review` | `请按 weekly-review 执行阶段 1：___` | 周末拉取一周 DAILY_BUFFER 写标准周报，或给 AI 个人知识库做增量 Diff 时 | 四阶段防幻觉复盘闭环：确定性拉取 Gmail 事实底稿 → 标准周报 → 证据锚定沉淀 → 个人知识库 Diff 门禁 | Antigravity | 主动呼出 |
| `github-relay-autopublish` | `请按 github-relay-autopublish 规范设计/排查：___` | 新建无人值守定时发布链路，或排查直推 main 403 / Pages 不触发时 | 标准化「中继分支 + Actions 受信任校验合入 + 幂等重试 + 显式触发 Pages 部署」工程范式 | Antigravity | 主动呼出（低频） |
| `daily-capture` | `每轮对话结束前静默检查` | 对话产生新确认的决策、已完成工作、认知变化或高优先级下一步时 | 静默追加 5 段标准记录到每日 Gmail `DAILY_BUFFER` 线程，防止灵感、决策与进度埋没在聊天里 | Antigravity | 后台静默 |
