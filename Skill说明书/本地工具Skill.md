# 本地工具 Skill · 说明书

> 最后同步：2026-12-31
> 归属：桌面 Hermes Agent（个人本地桌面主动工具台，专注本地执行与记忆同步，不做策略问答）

本表只记录脱敏后的门牌号与触发场景，不存放私人邮箱、密钥或本机绝对路径。每当本机 Hermes 新增、修改或停用自定义 Skill，请同步更新下表对应行。

| Skill | 呼出方式 | 什么时候想起它 | 一句话功能 | 运行阵地 | 触发方式 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `x-download` | `/x-download` | 想保存 X 帖子、串帖、长文或视频，另存中文译文，或核对一批账号时 | 本地保存正文与媒体、另存英文帖中文译文，支持账号核对与首页批采（基于 SocialData API、Python、curl） | 桌面 Hermes | 主动呼出 |
| `code-change-review` | `/code-change-review` | 在本机要修改脚本或代码，想先确认改动边界、改完能验收时 | 改前确认改动范围，改后审查 Git diff、项目现有测试与 lint 验证结果 | 桌面 Hermes | 任务触发 |
| `hermes-daily-capture` | `/hermes-daily-capture` | 桌面私聊里刚确认了重要决定或进展，不想埋在本地聊天记录里时 | 去重后自动归入当日 Gmail `DAILY_BUFFER` 邮件串，与云端记忆汇总合流 | 桌面 Hermes | 后台静默 |
| `webpage-archive` | `/webpage-archive` | 想把网页保存下来离线阅读时 | 用 SingleFile 和 MarkItDown 保存网页快照并转换完整正文 | 桌面 Hermes | 主动呼出 |
| `bilibili-download` | `/bilibili-download` | 想把 B 站视频保存到本地时 | 生成 yt-dlp 与 FFmpeg 下载命令，由用户手动执行 | 桌面 Hermes | 主动呼出 |
| `kit` | `/kit` | 想查看当前可用的本地 Skill 时 | 列出已启用的本地 Skill，并可按名称转交（Hermes Agent） | 桌面 Hermes | 主动呼出 |
