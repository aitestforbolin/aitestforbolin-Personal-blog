# PM 定时采集入口

此目录提供 Worker 配置，提交仓库不代表已在 Cloudflare 部署。

每天北京时间 **08:00 采集 → 08:15 GPT 分析 → Actions 校验发布**。

- 在本目录运行 `npx wrangler secret put GITHUB_TOKEN`，设置当前仓库具有 Actions: write 权限的 GitHub token；随后运行 `npx wrangler deploy`。不要把 token 写入源码或日志。
- Worker 只通过 `workflow_dispatch` 启动 `collect-polymarket-radar.yml`；Gamma API 由 GitHub Runner 访问，复用 Python 筛选逻辑，不依赖 GPT 容器网络。
- 候选包位于 `main:data/polymarket-radar/candidates.json`，采集失败不覆盖上一份包，GPT 和发布程序都必须检查日期、六小时有效期与 `packetId`。
- GPT 只读取候选包并核实新闻，提交 `data/polymarket-radar/publish-request.json`；不启动采集，不直接写成品。请求格式见仓库 `.agents/skills/polymarket-radar-publisher/SKILL.md`。
- 请求推送后，发布 Actions 合并数字、校验、写最新正文与归档，并等待统一 Pages 部署成功。候选包和分析请求本身不部署。
- GPT 定时任务单独创建；Worker 不会唤醒 ChatGPT。迁移验收后停用旧 Antigravity PM 定时任务，避免双写。
