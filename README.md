# Bolin Brief 个人网站

网站：[aitestforbolin.github.io/aitestforbolin-Personal-blog](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/)

这是一个由静态 HTML、CSS、JavaScript 和 JSON 组成的网站，通过统一的 `deploy-pages.yml` 构建 Jekyll 并发布到 GitHub Pages（Source：GitHub Actions）。前端读取已发布的数据；Python 脚本、GitHub Actions 和 GPT 定时任务负责不同的数据采集与内容生产步骤。

## 仓库链路地图（非盲盒索引）

<!-- PIPELINE_MAP:START -->
> 以下链路图与索引表由 [`data/pipeline-registry.json`](data/pipeline-registry.json) 自动生成（当前已登记 **14** 条业务链路、**22** 个 Workflow、**26** 个脚本、**5** 个 Skill）。
> 交互式可视化看板（带实时运行回执与文件反查）：[在线打开链路透视仪](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/pipeline-map/) · 本地入口：[`pipeline-map/`](pipeline-map/)

```mermaid
flowchart LR
  subgraph Triggers["触发与调度层"]
    T_HYB["云端 Agent + Actions 协同"]
    T_ACT["GitHub Actions 定时/路径触发"]
    T_AGT["云端 Agent 独立调度"]
    T_MAN["手动 / 请求文件触发"]
    T_WORKER["Cloudflare Worker / 浏览器"]
  end

  subgraph Pipelines["业务生产链路"]
    P_daily_market_briefing["每日市场早报 (2 yml / 5 脚本)"]
    P_home_yahoo_quotes["首页实时行情 (0 yml / 0 脚本)"]
    P_x_intelligence["X Intelligence 情报简报 (2 yml / 4 脚本)"]
    P_polymarket_radar["Polymarket 全球热点雷达 (2 yml / 2 脚本)"]
    P_us_macro["美国宏观日历与基本面 (1 yml / 1 脚本)"]
    P_fed_rates["美联储 SEP 与 CME FedWatch (1 yml / 2 脚本)"]
    P_tech_company_events["AI/云/半导体财报追踪 (1 yml / 1 脚本)"]
    P_btc_etf_flow["BTC ETF 资金流 (1 yml / 1 脚本)"]
    P_world_notes["世界切片（World Notes） (1 yml / 1 脚本)"]
    P_x_author_search["X 作者按需检索 (1 yml / 1 脚本)"]
    P_platform_ops["平台回执、通知与链路地图 (2 yml / 4 脚本)"]
    P_roundtable_podcast["圆桌播客 (6 yml / 6 脚本)"]
    P_new_findings["新发现（每日一题） (1 yml / 1 脚本)"]
    P_youtube_discovery["YouTube 宝藏发现（常青视频库） (1 yml / 1 脚本)"]
  end

  subgraph Outputs["产出与触达"]
    O_SITE["GitHub Pages 前端页面"]
    O_BRANCH["独立数据或音频分支"]
    O_OPS["执行回执 / Gmail 通知 / 链路地图"]
  end

  T_HYB --> P_daily_market_briefing
  P_daily_market_briefing --> O_BRANCH
  P_daily_market_briefing --> O_SITE
  T_WORKER --> P_home_yahoo_quotes
  P_home_yahoo_quotes --> O_SITE
  T_HYB --> P_x_intelligence
  P_x_intelligence --> O_SITE
  T_HYB --> P_polymarket_radar
  P_polymarket_radar --> O_SITE
  T_HYB --> P_us_macro
  P_us_macro --> O_SITE
  T_MAN --> P_fed_rates
  P_fed_rates --> O_SITE
  T_HYB --> P_tech_company_events
  P_tech_company_events --> O_SITE
  T_ACT --> P_btc_etf_flow
  P_btc_etf_flow --> O_SITE
  T_HYB --> P_world_notes
  P_world_notes --> O_SITE
  T_MAN --> P_x_author_search
  P_x_author_search --> O_OPS
  T_ACT --> P_platform_ops
  P_platform_ops --> O_OPS
  T_HYB --> P_roundtable_podcast
  P_roundtable_podcast --> O_BRANCH
  P_roundtable_podcast --> O_SITE
  T_HYB --> P_new_findings
  P_new_findings --> O_BRANCH
  P_new_findings --> O_SITE
  T_ACT --> P_youtube_discovery
  P_youtube_discovery --> O_SITE
```

### 按业务链路速查（点击直达文件）

| 业务链路 | 触发模式 | Workflows | Skills / 规范 | 核心脚本 | 主要数据 & 页面 |
|---|---|---|---|---|---|
| **每日市场早报** | 混合 (Agent + Actions) | [`build-market-briefing-packet.yml`](.github/workflows/build-market-briefing-packet.yml)<br>[`publish-x-manual.yml`](.github/workflows/publish-x-manual.yml) | [`cloud-daily-briefing-publisher`](.agents/skills/cloud-daily-briefing-publisher/SKILL.md) | [`build_market_briefing_packet.py`](scripts/build_market_briefing_packet.py)<br>[`assemble_market_briefing.py`](scripts/assemble_market_briefing.py)<br>[`deploy_pages.py`](scripts/deploy_pages.py)<br>[`finalize_run_status.py`](scripts/finalize_run_status.py)<br>[`send_gmail_notification.py`](scripts/send_gmail_notification.py) | [`market-briefing-commentary.json`](data/market-briefing-commentary.json)<br>[`daily-market-status.json`](data/daily-market-status.json)<br>等 3 个 JSON<br>分支 `market-briefing-data`<br>[`daily-market-status/`](daily-market-status/)<br>[`index.html#daily-market-status`](index.html) |
| **首页实时行情** | Cloudflare Worker | — | — | — | [`index.html`](index.html) |
| **X Intelligence 情报简报** | 混合 (Agent + Actions) | [`update-x-intelligence-input.yml`](.github/workflows/update-x-intelligence-input.yml)<br>[`publish-x-intelligence.yml`](.github/workflows/publish-x-intelligence.yml) | [`x-intelligence-publisher`](.agents/skills/x-intelligence-publisher/SKILL.md) | [`update_x_intelligence_input.py`](scripts/update_x_intelligence_input.py)<br>[`publish_x_intelligence.py`](scripts/publish_x_intelligence.py)<br>[`execution_receipt.py`](scripts/execution_receipt.py)<br>[`x_intelligence_providers.py`](scripts/x_intelligence_providers.py) | [`x-intelligence-sources.json`](data/x-intelligence-sources.json)<br>[`x-intelligence-input.json`](data/x-intelligence-input.json)<br>等 5 个 JSON<br>[`x-intelligence/`](x-intelligence/)<br>[`index.html`](index.html) |
| **Polymarket 全球热点雷达** | 混合 (Agent + Actions) | [`collect-polymarket-radar.yml`](.github/workflows/collect-polymarket-radar.yml)<br>[`publish-polymarket-radar.yml`](.github/workflows/publish-polymarket-radar.yml) | [`polymarket-radar-publisher`](.agents/skills/polymarket-radar-publisher/SKILL.md) | [`fetch_polymarket_radar.py`](scripts/fetch_polymarket_radar.py)<br>[`publish_polymarket_radar.py`](scripts/publish_polymarket_radar.py) | [`polymarket-radar.json`](data/polymarket-radar.json)<br>[`polymarket-radar/`](polymarket-radar/)<br>[`index.html`](index.html) |
| **美国宏观日历与基本面** | 混合 (Agent + Actions) | [`update-us-macro-data.yml`](.github/workflows/update-us-macro-data.yml) | — | [`update_us_macro_data.py`](scripts/update_us_macro_data.py) | [`us-macro-config.json`](data/us-macro-config.json)<br>[`us-macro-snapshot.json`](data/us-macro-snapshot.json)<br>等 5 个 JSON<br>[`us-macro/`](us-macro/)<br>[`index.html#us-macro`](index.html) |
| **美联储 SEP 与 CME FedWatch** | 手动 / 请求触发 | [`update-fed-rates.yml`](.github/workflows/update-fed-rates.yml) | — | [`update_fed_rates.py`](scripts/update_fed_rates.py)<br>[`deploy_pages.py`](scripts/deploy_pages.py) | [`fed-rates-snapshot.json`](data/fed-rates-snapshot.json)<br>[`fed-rates/`](fed-rates/)<br>[`index.html#fed-rates`](index.html) |
| **AI/云/半导体财报追踪** | 混合 (Agent + Actions) | [`update-tech-company-events.yml`](.github/workflows/update-tech-company-events.yml) | — | [`update_tech_company_events.py`](scripts/update_tech_company_events.py) | [`tech-company-event-sources.json`](data/tech-company-event-sources.json)<br>[`tech-company-events-curated.json`](data/tech-company-events-curated.json)<br>等 3 个 JSON<br>[`index.html#tech-events`](index.html) |
| **BTC ETF 资金流** | GitHub Actions | [`update-btc-etf-flow.yml`](.github/workflows/update-btc-etf-flow.yml) | — | [`update_btc_etf_flow.py`](scripts/update_btc_etf_flow.py) | [`btc-etf-flow.json`](data/btc-etf-flow.json)<br>[`index.html`](index.html)<br>[`daily-market-status/`](daily-market-status/) |
| **世界切片（World Notes）** | 混合 (Agent + Actions) | [`publish-world-notes.yml`](.github/workflows/publish-world-notes.yml) | — | [`publish_world_notes.py`](scripts/publish_world_notes.py) | [`world-notes-publish-request.json`](data/world-notes-publish-request.json)<br>[`world-notes.json`](data/world-notes.json)<br>[`world-notes/`](world-notes/)<br>[`index.html`](index.html) |
| **X 作者按需检索** | 手动 / 请求触发 | [`search-x-author.yml`](.github/workflows/search-x-author.yml) | — | [`search_x_author.py`](scripts/search_x_author.py) | [`x-author-search-request.json`](data/x-author-search-request.json)<br>[`x-author-search.json`](data/x-author-search.json) |
| **平台回执、通知与链路地图** | GitHub Actions | [`sync-pipeline-map.yml`](.github/workflows/sync-pipeline-map.yml)<br>[`deploy-pages.yml`](.github/workflows/deploy-pages.yml) | — | [`execution_receipt.py`](scripts/execution_receipt.py)<br>[`send_gmail_notification.py`](scripts/send_gmail_notification.py)<br>[`build_pipeline_map.py`](scripts/build_pipeline_map.py)<br>[`deploy_pages.py`](scripts/deploy_pages.py) | [`pipeline-registry.json`](data/pipeline-registry.json)<br>[`pipeline-map/`](pipeline-map/) |
| **圆桌播客** | 混合 (Agent + Actions) | [`build-roundtable-packet.yml`](.github/workflows/build-roundtable-packet.yml)<br>[`publish-roundtable-episode.yml`](.github/workflows/publish-roundtable-episode.yml)<br>[`check-roundtable-contracts.yml`](.github/workflows/check-roundtable-contracts.yml)<br>[`test-single-youtube.yml`](.github/workflows/test-single-youtube.yml)<br>[`diagnose-roundtable-youtube.yml`](.github/workflows/diagnose-roundtable-youtube.yml)<br>[`diagnose-roundtable-youtube-slices.yml`](.github/workflows/diagnose-roundtable-youtube-slices.yml) | [`roundtable-podcast-publisher`](.agents/skills/roundtable-podcast-publisher/SKILL.md) | [`build_roundtable_packet.py`](scripts/build_roundtable_packet.py)<br>[`roundtable_youtube.py`](scripts/roundtable_youtube.py)<br>[`roundtable_youtube_prompt.py`](scripts/roundtable_youtube_prompt.py)<br>[`publish_roundtable_episode.py`](scripts/publish_roundtable_episode.py)<br>[`diagnose_roundtable_youtube.py`](scripts/diagnose_roundtable_youtube.py)<br>[`diagnose_roundtable_youtube_slices.py`](scripts/diagnose_roundtable_youtube_slices.py) | [`sources.json`](data/roundtable/sources.json)<br>[`latest_input_packet.json`](data/roundtable/latest_input_packet.json)<br>等 8 个 JSON<br>分支 `roundtable-audio-cdn`<br>[`roundtable/`](roundtable/)<br>[`index.html`](index.html) |
| **新发现（每日一题）** | 混合 (Agent + Actions) | [`publish-new-findings.yml`](.github/workflows/publish-new-findings.yml) | [`new-findings-publisher`](.agents/skills/new-findings-publisher/SKILL.md) | [`publish_new_findings.py`](scripts/publish_new_findings.py) | [`new-findings.json`](data/new-findings.json)<br>[`index.json`](data/new-findings/index.json)<br>等 3 个 JSON<br>分支 `nf-publish`<br>[`new-findings/`](new-findings/)<br>[`index.html#new-findings`](index.html) |
| **YouTube 宝藏发现（常青视频库）** | GitHub Actions | [`update-youtube-discovery.yml`](.github/workflows/update-youtube-discovery.yml) | — | [`update_youtube_discovery.py`](scripts/update_youtube_discovery.py) | [`youtube-discovery.json`](data/youtube-discovery.json)<br>[`discover/`](discover/) |

<details>
<summary>展开反查：全部 26 个 <code>scripts/</code> 文件归属表</summary>

| 脚本文件 | 所属业务链路 |
|---|---|
| [`scripts/assemble_market_briefing.py`](scripts/assemble_market_briefing.py) | 每日市场早报 |
| [`scripts/build_market_briefing_packet.py`](scripts/build_market_briefing_packet.py) | 每日市场早报 |
| [`scripts/build_pipeline_map.py`](scripts/build_pipeline_map.py) | 平台回执、通知与链路地图 |
| [`scripts/build_roundtable_packet.py`](scripts/build_roundtable_packet.py) | 圆桌播客 |
| [`scripts/deploy_pages.py`](scripts/deploy_pages.py) | 每日市场早报、美联储 SEP 与 CME FedWatch、平台回执、通知与链路地图 |
| [`scripts/diagnose_roundtable_youtube.py`](scripts/diagnose_roundtable_youtube.py) | 圆桌播客 |
| [`scripts/diagnose_roundtable_youtube_slices.py`](scripts/diagnose_roundtable_youtube_slices.py) | 圆桌播客 |
| [`scripts/execution_receipt.py`](scripts/execution_receipt.py) | X Intelligence 情报简报、平台回执、通知与链路地图 |
| [`scripts/fetch_polymarket_radar.py`](scripts/fetch_polymarket_radar.py) | Polymarket 全球热点雷达 |
| [`scripts/finalize_run_status.py`](scripts/finalize_run_status.py) | 每日市场早报 |
| [`scripts/publish_new_findings.py`](scripts/publish_new_findings.py) | 新发现（每日一题） |
| [`scripts/publish_polymarket_radar.py`](scripts/publish_polymarket_radar.py) | Polymarket 全球热点雷达 |
| [`scripts/publish_roundtable_episode.py`](scripts/publish_roundtable_episode.py) | 圆桌播客 |
| [`scripts/publish_world_notes.py`](scripts/publish_world_notes.py) | 世界切片（World Notes） |
| [`scripts/publish_x_intelligence.py`](scripts/publish_x_intelligence.py) | X Intelligence 情报简报 |
| [`scripts/roundtable_youtube.py`](scripts/roundtable_youtube.py) | 圆桌播客 |
| [`scripts/roundtable_youtube_prompt.py`](scripts/roundtable_youtube_prompt.py) | 圆桌播客 |
| [`scripts/search_x_author.py`](scripts/search_x_author.py) | X 作者按需检索 |
| [`scripts/send_gmail_notification.py`](scripts/send_gmail_notification.py) | 每日市场早报、平台回执、通知与链路地图 |
| [`scripts/update_btc_etf_flow.py`](scripts/update_btc_etf_flow.py) | BTC ETF 资金流 |
| [`scripts/update_fed_rates.py`](scripts/update_fed_rates.py) | 美联储 SEP 与 CME FedWatch |
| [`scripts/update_tech_company_events.py`](scripts/update_tech_company_events.py) | AI/云/半导体财报追踪 |
| [`scripts/update_us_macro_data.py`](scripts/update_us_macro_data.py) | 美国宏观日历与基本面 |
| [`scripts/update_x_intelligence_input.py`](scripts/update_x_intelligence_input.py) | X Intelligence 情报简报 |
| [`scripts/update_youtube_discovery.py`](scripts/update_youtube_discovery.py) | YouTube 宝藏发现（常青视频库） |
| [`scripts/x_intelligence_providers.py`](scripts/x_intelligence_providers.py) | X Intelligence 情报简报 |

</details>
<!-- PIPELINE_MAP:END -->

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
3. 新增或删除 workflow / 脚本 / Skill 后，更新 `data/pipeline-registry.json` 并运行 `python scripts/build_pipeline_map.py` 刷新本页链路图与站内可视化看板。
4. 通过 GitHub Pages 的部署结果核验实际上线；部署任务的事件 SHA 与实际 checkout SHA 可能不同，必要时检查构建日志。
5. 保留 `market-briefing-data` 数据分支。首页行情使用 Cloudflare Worker 与 Yahoo WebSocket；旧 Actions 采集脚本及 `home-yahoo-quotes` 数据分支已退役。其他旧开发分支应先核对提交关系和开放 PR，再清理。
6. 早报页的“复制正文”和“复制 X 文案”共用一次复制流程；`daily-market-status/x-copy.js` 直接生成长帖，不能再通过改写浏览器剪贴板原型叠加补丁。

## 本地检查

```bash
python -m unittest discover -s tests -p 'test_*.py'
python -m pytest -q tests/test_run_status.py tests/test_daily_market_status_sectors.py
node --test tests/test_macro_calendar_frontend.mjs tests/test_x_copy.mjs
python scripts/update_tech_company_events.py --validate-only
python scripts/build_pipeline_map.py --check
```

运行线上采集脚本会访问外部来源并更新本地 JSON；普通代码验证应优先使用现有测试和 `--validate-only`。

## 归档与退役记录

- `data/*/archive/` 保留仍在使用的栏目历史；X 发布只更新正文、当日归档和面板状态，邮件结果只见于 Actions 日志。
- `briefings/`、`markets/` 是旧版文章归档，保留已有链接。
- `archive/experiments/` 保存退役的联合调度与定时执行测试结果，只作历史记录。
- “欧洲观察”及其采集工作流、旧行情图表、旧 ETF 图表和逐项目研究按钮已退役。

- Macro Brief 已退役，页面、入口、工作流、构建/邮件脚本、数据和配套测试已删除。
- 旧 X 自动发布、补发和早报看门狗已清理；网页复制功能保留，测试使用独立日线样例。
- 旧 X 发布日志和世界切片运行日志移入 `archive/`，仅供历史查阅。

- 美国宏观日历改为 [Cloudflare Worker 代理](cloudflare/us-macro-calendar/README.md)，仅展示日程、Forecast 与 Previous；部署后填写 `macro-calendar.js` 的 `MACRO_CALENDAR_WORKER_URL`。旧日历工作流及 Python 采集链路已退役。

- Web3 融资追踪与 AI 初筛已退役，专属工作流、Skill、脚本、测试、数据归档和融资页面均已删除。

- 独立健康检查已退役；各生产工作流仍自行确认发布结果并发送邮件，早报 `briefingCommit` 记录真实正文提交 SHA。


## 网站部署

- 全站唯一入口：`.github/workflows/deploy-pages.yml`。前端页面、样式、国家笔记和直接发布的公开成品 JSON 推送后自动部署；素材包、写稿请求、缓存和状态回执不触发部署。
- 早报、X、PM、世界切片、播客、ETF 和财报日历在最终内容落库后调用 `python scripts/deploy_pages.py`。它只发出一次 workflow_dispatch，按唯一请求号找到部署运行，再等待该运行成功；不查询旧 `/pages/builds/latest`。
- 所有部署共享 `github-pages` 并发组，`cancel-in-progress: false` + `queue: max`，排到任务后读取最新 main，并验证其中包含调用方的成品提交，避免旧快照覆盖新内容。
- 国家笔记继续通过 Jekyll 构建；公开 `pages-deployment.json` 记录请求号、运行 ID、目标提交和实际构建提交，便于核验。
- 只有 `main` 可以发布。迁移时先准备代码，再将 Settings → Pages → Source 切换为 GitHub Actions；不再提交世界切片部署触发文件。


