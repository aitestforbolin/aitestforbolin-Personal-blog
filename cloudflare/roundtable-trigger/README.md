# 圆桌素材采集 Cloudflare 定时入口

本目录是待部署的 Cloudflare Worker 配置，不代表已部署到 Cloudflare。

- 工作日 16:00 Asia/Shanghai（UTC 08:00）触发 `build-roundtable-packet.yml` 的 `workflow_dispatch`。
- 给 Worker 设置 **secret** `GITHUB_TOKEN`，应为仅对当前仓库拥有 Actions: write 的细粒度 GitHub token，**不要**写到仓库文件或日志。
- 在此目录以 Wrangler 部署并检查 Worker 的 Cron Trigger 已启用，然后在 GitHub Actions 确认出现由 Cloudflare 触发的采集运行。
- GitHub Actions 不再维护自己的定时 cron，避免重复采集。
- Worker 只负责触发采集；**采集后不会自动调用 ChatGPT 写稿**，后续写稿需另接已授权的 GPT 调用入口，按 `.agents/skills/roundtable-podcast-publisher/SKILL.md` 执行。
- 素材包写入 `data/roundtable/latest_input_packet.json`，写稿成功后提交 `data/roundtable/publish_request.json` 即触发原有发布 Actions。
