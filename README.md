# Bolin Brief 个人网站

网站：[aitestforbolin.github.io/aitestforbolin-Personal-blog](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/)

这是一个由静态 HTML、CSS、JavaScript 和 JSON 组成的网站，通过统一的 `deploy-pages.yml` 构建 Jekyll 并发布到 GitHub Pages（Source：GitHub Actions）。前端读取已发布的数据；Python 脚本、GitHub Actions 和 GPT 定时任务负责不同的数据采集与内容生产步骤。

## 工作流说明书与链路透视

- **唯一真相源**：各自动化栏目的运行链路、成本、规则取舍、可调旋钮与现役文件清单统一维护在 [`工作流说明书/`](工作流说明书/)。
- **站内可视化看板**：[在线打开链路透视](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/pipeline-map/)（顶部展示各栏目实时数据更新时间与状态灯，下方直接阅读全部工作流说明书正文，由 `deploy-pages.yml` 在构建期自动同步）。

## 圆桌播客当前完整流程

周一至周五北京时间 **16:00 采集 → 16:30 GPT 写稿 → Actions 合成发布**。

| 环节 | 职责 |
|---|---|
| Cloudflare 定时触发 | 16:00 启动 GitHub 采集工作流 |
| 素材采集与提炼 | 采集 RSS 正文与 YouTube 回放，Gemini 提炼观点并保存素材包 |
| GPT 编写三人对话 | 16:30 读取最新 Skill，核验素材、选题并提交发布请求 |
| 音频合成与发布 | Actions 合成三人音频，更新节目归档与 RSS |
| 播放器与订阅 | 首页及圆桌页面展示音频、逐字稿、章节和订阅入口 |

文件入口见[链路透视仪](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/pipeline-map/)中的“圆桌播客”。

## 日常维护

1. 修改前读取当前 `main`；使用隔离副本验证，通过后提交到 GitHub。
2. 涉及内容发布时遵循对应业务规则，保留当前内容、不可变归档和本次请求的执行回执之间的一致性。
3. 改动任何自动化工作流（脚本、Workflow、Skill、配置或对应页面）后，在同一次提交中同步更新 `工作流说明书/` 下对应的 `.md` 文件，Pages 构建时会自动打包同步到 `/pipeline-map/`。
4. 通过 GitHub Pages 的部署结果核验实际上线；部署任务的事件 SHA 与实际 checkout SHA 可能不同，必要时检查构建日志。
5. 保留 `market-briefing-data` 数据分支。首页行情使用 Cloudflare Worker 与 Yahoo WebSocket；旧 Actions 采集脚本及 `home-yahoo-quotes` 数据分支已退役。其他旧开发分支应先核对提交关系和开放 PR，再清理。
6. 早报页的“复制正文”和“复制 X 文案”共用一次复制流程；`daily-market-status/x-copy.js` 直接生成长帖，不能再通过改写浏览器剪贴板原型叠加补丁。

## 本地检查

```bash
python -m unittest discover -s tests -p 'test_*.py'
python -m pytest -q tests/test_run_status.py tests/test_daily_market_status_sectors.py
node --test tests/test_macro_calendar_frontend.mjs tests/test_x_copy.mjs
python scripts/build_runbooks_bundle.py --check
```

运行线上采集脚本会访问外部来源并更新本地 JSON；普通代码验证应优先使用现有测试和 `--validate-only`。

## 归档与退役记录

- `data/*/archive/` 保留仍在使用的栏目历史；X 发布只更新正文、当日归档和面板状态，邮件结果只见于 Actions 日志。
- `briefings/`、`markets/` 是旧版文章归档，保留已有链接。
- `archive/experiments/` 保存退役的联合调度与定时执行测试结果，只作历史记录。
- “欧洲观察”及其采集工作流、AI/云/半导体财报追踪版块及其采集工作流、旧行情图表、旧 ETF 图表和逐项目研究按钮已退役。

- Macro Brief 已退役，页面、入口、工作流、构建/邮件脚本、数据和配套测试已删除。
- 旧 X 自动发布、补发和早报看门狗已清理；网页复制功能保留，测试使用独立日线样例。
- 旧 X 发布日志和世界切片运行日志移入 `archive/`，仅供历史查阅。

- 美国宏观日历改为外部 Cloudflare Worker 代理（详见 [工作流说明书/美国重要宏观数据日历.md](工作流说明书/美国重要宏观数据日历.md)），仅展示日程、Forecast 与 Previous；旧日历工作流、Python 采集链路及仓库内 Worker 静态副本均已退役。

- Web3 融资追踪与 AI 初筛已退役，专属工作流、Skill、脚本、测试、数据归档和融资页面均已删除。

- 独立健康检查已退役；各生产工作流仍自行确认发布结果并发送邮件，早报 `briefingCommit` 记录真实正文提交 SHA。


## 网站部署

- 全站唯一入口：`.github/workflows/deploy-pages.yml`。前端页面、样式、国家笔记和直接发布的公开成品 JSON 推送后自动部署；素材包、写稿请求、缓存和状态回执不触发部署。
- 早报、X、PM、世界切片、播客、ETF 和财报日历在最终内容落库后调用 `python scripts/deploy_pages.py`。它只发出一次 workflow_dispatch，按唯一请求号找到部署运行，再等待该运行成功；不查询旧 `/pages/builds/latest`。
- 所有部署共享 `github-pages` 并发组，`cancel-in-progress: false` + `queue: max`，排到任务后读取最新 main，并验证其中包含调用方的成品提交，避免旧快照覆盖新内容。
- 国家笔记继续通过 Jekyll 构建；公开 `pages-deployment.json` 记录请求号、运行 ID、目标提交和实际构建提交，便于核验。
- 只有 `main` 可以发布。迁移时先准备代码，再将 Settings → Pages → Source 切换为 GitHub Actions；不再提交世界切片部署触发文件。


