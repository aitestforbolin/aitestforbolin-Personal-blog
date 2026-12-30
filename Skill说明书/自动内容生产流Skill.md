# 自动内容生产流 Skill · 说明书

> 最后同步：2026-12-30
> 归属：GitHub 仓库 `.agents/skills/`（云端定时 Agent 读取执行；`/toolkit/` 构建期仍直接扫描真实 `SKILL.md` 源码，本表供在仓库内一眼总览）

本表汇总仓库内所有无人值守定时内容发布与全站巡检 Skill。增删 `.agents/skills/*/SKILL.md` 时请顺手同步本表（单测会校验两者名称完全一致，防止漂移）。

| Skill | 呼出方式 | 对应栏目 / 职责 | 一句话功能 | 源码位置 | 触发方式 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `cloud-daily-briefing-publisher` | `由云端定时任务自动加载` | 每日市场早报（Daily Market Status） | 综合已订阅的美股晨报邮件（Axios、Reuters Morning Bid、Opening Bell Daily）撰写中文早报点评，由发布脚本自动合并 Yahoo 行情上线 | `.agents/skills/cloud-daily-briefing-publisher/SKILL.md` | 定时自动 |
| `new-findings-publisher` | `由云端定时任务自动加载` | 新发现（New Findings） | 每日北京时间 07:00 抽样读取个人知识库边缘线索，联网核实一手来源后撰写严格脱敏杂志风短文并经 `nf-publish` 自动发布 | `.agents/skills/new-findings-publisher/SKILL.md` | 定时自动 |
| `roundtable-podcast-publisher` | `由云端定时任务自动加载` | 三人圆桌播客（Roundtable） | 基于当日纯中文 YouTube 素材包，按中国优先与高话题覆盖率撰写双人接力播客脚本并经 Actions 链条合成音频发布 | `.agents/skills/roundtable-podcast-publisher/SKILL.md` | 定时自动 |
| `world-notes-publisher` | `由云端定时任务自动加载` | 世界切片（World Notes） | 每日北京时间 06:00 核实并发布全球 5 个不同国家/地区的真实生活切片与配图，提交发布请求并核验公开上线 | `.agents/skills/world-notes-publisher/SKILL.md` | 定时自动 |
| `x-intelligence-publisher` | `由云端定时任务自动加载` | X 讯息（X Intelligence） | 基于当日 X 素材包撰写中文分类阅读摘要与可参与机会，提交写作结果并经 Actions 校验发布 | `.agents/skills/x-intelligence-publisher/SKILL.md` | 定时自动 |
| `site-verify-healer` | `由云端定时任务自动加载` | 全站巡检与分级自愈 | 先读 Cloudflare `/health` 哨兵与本地验收脚本 `scripts/verify_site.py`，全绿静默退出；异常时按 L0/L1/L2 分级自愈或发邮件拍板 | `.agents/skills/site-verify-healer/SKILL.md` | 定时自动 |
