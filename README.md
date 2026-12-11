# Bolin Brief 个人网站

网站：[aitestforbolin.github.io/aitestforbolin-Personal-blog](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/)

这是一个由静态 HTML、CSS、JavaScript 和 JSON 组成的网站，通过 GitHub Pages 从 `main` 分支根目录发布。前端读取已发布的数据；Python 脚本、GitHub Actions 和 GPT 定时任务负责不同的数据采集与内容生产步骤。

## 仓库链路地图（非盲盒索引）

<!-- PIPELINE_MAP:START -->
> 以下链路图与索引表由 [`data/pipeline-registry.json`](data/pipeline-registry.json) 自动生成（当前已登记 **11** 条业务链路、**16** 个 Workflow、**22** 个脚本、**4** 个 Skill）。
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
    P_x_intelligence["X Intelligence 情报简报 (2 yml / 3 脚本)"]
    P_polymarket_radar["Polymarket 全球热点雷达 (0 yml / 2 脚本)"]
    P_us_macro["美国宏观日历与基本面 (0 yml / 0 脚本)"]
    P_tech_company_events["AI/云/半导体财报追踪 (1 yml / 1 脚本)"]
    P_btc_etf_flow["BTC ETF 资金流 (1 yml / 1 脚本)"]
    P_world_notes["世界切片（World Notes） (1 yml / 1 脚本)"]
    P_x_author_search["X 作者按需检索 (1 yml / 1 脚本)"]
    P_platform_ops["平台监控、回执与链路地图 (2 yml / 4 脚本)"]
    P_roundtable_podcast["圆桌播客 (6 yml / 6 脚本)"]
  end

  subgraph Outputs["产出与触达"]
    O_SITE["GitHub Pages 前端页面"]
    O_BRANCH["独立数据或音频分支"]
    O_OPS["健康巡检 / Gmail 通知 / 链路地图"]
  end

  T_HYB --> P_daily_market_briefing
  P_daily_market_briefing --> O_BRANCH
  P_daily_market_briefing --> O_SITE
  T_WORKER --> P_home_yahoo_quotes
  P_home_yahoo_quotes --> O_SITE
  T_HYB --> P_x_intelligence
  P_x_intelligence --> O_SITE
  T_AGT --> P_polymarket_radar
  P_polymarket_radar --> O_SITE
  T_WORKER --> P_us_macro
  P_us_macro --> O_SITE
  T_ACT --> P_tech_company_events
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
```

### 按业务链路速查（点击直达文件）

| 业务链路 | 触发模式 | Workflows | Skills / 规范 | 核心脚本 | 主要数据 & 页面 |
|---|---|---|---|---|---|
| **每日市场早报** | 混合 (Agent + Actions) | [`build-market-briefing-packet.yml`](.github/workflows/build-market-briefing-packet.yml)<br>[`publish-x-manual.yml`](.github/workflows/publish-x-manual.yml) | [`cloud-daily-briefing-publisher`](.agents/skills/cloud-daily-briefing-publisher/SKILL.md) | [`build_market_briefing_packet.py`](scripts/build_market_briefing_packet.py)<br>[`assemble_market_briefing.py`](scripts/assemble_market_briefing.py)<br>[`deploy_market_briefing.py`](scripts/deploy_market_briefing.py)<br>[`finalize_run_status.py`](scripts/finalize_run_status.py)<br>[`send_gmail_notification.py`](scripts/send_gmail_notification.py) | [`market-briefing-commentary.json`](data/market-briefing-commentary.json)<br>[`daily-market-status.json`](data/daily-market-status.json)<br>等 3 个 JSON<br>分支 `market-briefing-data`<br>[`daily-market-status/`](daily-market-status/)<br>[`index.html#daily-market-status`](index.html) |
| **首页实时行情** | Cloudflare Worker | — | — | — | [`index.html`](index.html) |
| **X Intelligence 情报简报** | 混合 (Agent + Actions) | [`update-x-intelligence-input.yml`](.github/workflows/update-x-intelligence-input.yml)<br>[`publish-x-intelligence.yml`](.github/workflows/publish-x-intelligence.yml) | [`x-intelligence-publisher`](.agents/skills/x-intelligence-publisher/SKILL.md) | [`update_x_intelligence_input.py`](scripts/update_x_intelligence_input.py)<br>[`publish_x_intelligence.py`](scripts/publish_x_intelligence.py)<br>[`execution_receipt.py`](scripts/execution_receipt.py) | [`x-intelligence-sources.json`](data/x-intelligence-sources.json)<br>[`x-intelligence-input.json`](data/x-intelligence-input.json)<br>等 5 个 JSON<br>[`x-intelligence/`](x-intelligence/)<br>[`index.html`](index.html) |
| **Polymarket 全球热点雷达** | 云端 Agent | — | [`polymarket-radar-publisher`](.agents/skills/polymarket-radar-publisher/SKILL.md) | [`fetch_polymarket_radar.py`](scripts/fetch_polymarket_radar.py)<br>[`publish_polymarket_radar.py`](scripts/publish_polymarket_radar.py) | [`polymarket-radar.json`](data/polymarket-radar.json)<br>[`polymarket-radar/`](polymarket-radar/)<br>[`index.html`](index.html) |
| **美国宏观日历与基本面** | Cloudflare Worker | — | — | — | [`us-macro-dashboard.json`](data/us-macro-dashboard.json)<br>[`us-macro-history.json`](data/us-macro-history.json)<br>[`us-macro/`](us-macro/)<br>[`index.html#macro-calendar`](index.html) |
| **AI/云/半导体财报追踪** | GitHub Actions | [`update-tech-company-events.yml`](.github/workflows/update-tech-company-events.yml) | — | [`update_tech_company_events.py`](scripts/update_tech_company_events.py) | [`tech-company-event-sources.json`](data/tech-company-event-sources.json)<br>[`tech-company-events-curated.json`](data/tech-company-events-curated.json)<br>等 3 个 JSON<br>[`index.html#tech-events`](index.html) |
| **BTC ETF 资金流** | GitHub Actions | [`update-btc-etf-flow.yml`](.github/workflows/update-btc-etf-flow.yml) | — | [`update_btc_etf_flow.py`](scripts/update_btc_etf_flow.py) | [`btc-etf-flow.json`](data/btc-etf-flow.json)<br>[`index.html`](index.html)<br>[`daily-market-status/`](daily-market-status/) |
| **世界切片（World Notes）** | 混合 (Agent + Actions) | [`publish-world-notes.yml`](.github/workflows/publish-world-notes.yml) | — | [`publish_world_notes.py`](scripts/publish_world_notes.py) | [`world-notes-publish-request.json`](data/world-notes-publish-request.json)<br>[`world-notes.json`](data/world-notes.json)<br>等 3 个 JSON<br>[`world-notes/`](world-notes/)<br>[`index.html`](index.html) |
| **X 作者按需检索** | 手动 / 请求触发 | [`search-x-author.yml`](.github/workflows/search-x-author.yml) | — | [`search_x_author.py`](scripts/search_x_author.py) | [`x-author-search-request.json`](data/x-author-search-request.json)<br>[`x-author-search.json`](data/x-author-search.json) |
| **平台监控、回执与链路地图** | GitHub Actions | [`health-check.yml`](.github/workflows/health-check.yml)<br>[`sync-pipeline-map.yml`](.github/workflows/sync-pipeline-map.yml) | — | [`health_check.py`](scripts/health_check.py)<br>[`execution_receipt.py`](scripts/execution_receipt.py)<br>[`send_gmail_notification.py`](scripts/send_gmail_notification.py)<br>[`build_pipeline_map.py`](scripts/build_pipeline_map.py) | [`pipeline-registry.json`](data/pipeline-registry.json)<br>[`pipeline-map/`](pipeline-map/) |
| **圆桌播客** | 混合 (Agent + Actions) | [`build-roundtable-packet.yml`](.github/workflows/build-roundtable-packet.yml)<br>[`publish-roundtable-episode.yml`](.github/workflows/publish-roundtable-episode.yml)<br>[`check-roundtable-contracts.yml`](.github/workflows/check-roundtable-contracts.yml)<br>[`test-single-youtube.yml`](.github/workflows/test-single-youtube.yml)<br>[`diagnose-roundtable-youtube.yml`](.github/workflows/diagnose-roundtable-youtube.yml)<br>[`diagnose-roundtable-youtube-slices.yml`](.github/workflows/diagnose-roundtable-youtube-slices.yml) | [`roundtable-podcast-publisher`](.agents/skills/roundtable-podcast-publisher/SKILL.md) | [`build_roundtable_packet.py`](scripts/build_roundtable_packet.py)<br>[`roundtable_youtube.py`](scripts/roundtable_youtube.py)<br>[`roundtable_youtube_prompt.py`](scripts/roundtable_youtube_prompt.py)<br>[`publish_roundtable_episode.py`](scripts/publish_roundtable_episode.py)<br>[`diagnose_roundtable_youtube.py`](scripts/diagnose_roundtable_youtube.py)<br>[`diagnose_roundtable_youtube_slices.py`](scripts/diagnose_roundtable_youtube_slices.py) | [`sources.json`](data/roundtable/sources.json)<br>[`latest_input_packet.json`](data/roundtable/latest_input_packet.json)<br>等 8 个 JSON<br>分支 `roundtable-audio-cdn`<br>[`roundtable/`](roundtable/)<br>[`index.html`](index.html) |

<details>
<summary>展开反查：全部 22 个 <code>scripts/</code> 文件归属表</summary>

| 脚本文件 | 所属业务链路 |
|---|---|
| [`scripts/assemble_market_briefing.py`](scripts/assemble_market_briefing.py) | 每日市场早报 |
| [`scripts/build_market_briefing_packet.py`](scripts/build_market_briefing_packet.py) | 每日市场早报 |
| [`scripts/build_pipeline_map.py`](scripts/build_pipeline_map.py) | 平台监控、回执与链路地图 |
| [`scripts/build_roundtable_packet.py`](scripts/build_roundtable_packet.py) | 圆桌播客 |
| [`scripts/deploy_market_briefing.py`](scripts/deploy_market_briefing.py) | 每日市场早报 |
| [`scripts/diagnose_roundtable_youtube.py`](scripts/diagnose_roundtable_youtube.py) | 圆桌播客 |
| [`scripts/diagnose_roundtable_youtube_slices.py`](scripts/diagnose_roundtable_youtube_slices.py) | 圆桌播客 |
| [`scripts/execution_receipt.py`](scripts/execution_receipt.py) | X Intelligence 情报简报、平台监控、回执与链路地图 |
| [`scripts/fetch_polymarket_radar.py`](scripts/fetch_polymarket_radar.py) | Polymarket 全球热点雷达 |
| [`scripts/finalize_run_status.py`](scripts/finalize_run_status.py) | 每日市场早报 |
| [`scripts/health_check.py`](scripts/health_check.py) | 平台监控、回执与链路地图 |
| [`scripts/publish_polymarket_radar.py`](scripts/publish_polymarket_radar.py) | Polymarket 全球热点雷达 |
| [`scripts/publish_roundtable_episode.py`](scripts/publish_roundtable_episode.py) | 圆桌播客 |
| [`scripts/publish_world_notes.py`](scripts/publish_world_notes.py) | 世界切片（World Notes） |
| [`scripts/publish_x_intelligence.py`](scripts/publish_x_intelligence.py) | X Intelligence 情报简报 |
| [`scripts/roundtable_youtube.py`](scripts/roundtable_youtube.py) | 圆桌播客 |
| [`scripts/roundtable_youtube_prompt.py`](scripts/roundtable_youtube_prompt.py) | 圆桌播客 |
| [`scripts/search_x_author.py`](scripts/search_x_author.py) | X 作者按需检索 |
| [`scripts/send_gmail_notification.py`](scripts/send_gmail_notification.py) | 每日市场早报、平台监控、回执与链路地图 |
| [`scripts/update_btc_etf_flow.py`](scripts/update_btc_etf_flow.py) | BTC ETF 资金流 |
| [`scripts/update_tech_company_events.py`](scripts/update_tech_company_events.py) | AI/云/半导体财报追踪 |
| [`scripts/update_x_intelligence_input.py`](scripts/update_x_intelligence_input.py) | X Intelligence 情报简报 |

</details>
<!-- PIPELINE_MAP:END -->

## 圆桌播客当前完整流程

调度：周一至周五北京时间16:00由Cloudflare Cron触发采集；目标17:00发布，须等当日素材就绪；GPT自动写稿尚未接通。以下为2026-12-11核对的代码链路；账号侧Cron首次生产仍待验收。

```mermaid
flowchart TD
  A["Cloudflare工作日16:00"] --> B["GitHub采集RSS与YouTube"]
  B --> C["回放筛选、Gemini提炼与缓存"]
  C --> D["提交当日素材包与统计"]
  D -. "自动写稿入口尚未接通" .-> E["GPT核验、选题与三人写稿"]
  E --> F["提交publish_request.json"]
  F --> G["Actions合成音频与时间轴"]
  G --> H["音频分支与jsDelivr"]
  G --> I["节目归档、索引、台账与RSS"]
  H --> J["Pages播放器与订阅"]
  I --> J
```

| 阶段 | 环节 | 实际行为与边界 |
|---|---|---|
| 1 | Cloudflare定时触发（首次生产待验收） | 周一至周五16:00（UTC 08:00），Worker通过workflow_dispatch启动main采集。当前固定max_yt_gemini=6、retry_failed=false、commit_results=true；仓库源码不等同于账号侧部署回执。 |
| 2 | RSS正文与YouTube候选发现 | 读取10个RSS源与王剑、三個水槍手两个频道，发现过去24小时素材，并按已发布指纹去重；RSS直摘正文，抓取失败时保留摘要。 |
| 3 | 筛选已结束直播回放 | YouTube Data API核对actualEndTime、直播状态和有限时长；排除普通上传及≤15分钟视频。直播中或元数据未就绪暂缓，不调用Gemini、不占视频尝试上限。 |
| 4 | Gemini提取作者观点 | gemini-4-hydrogen、LOW思考：TRANSCRIPT→AUDIO→0.1fps低分辨率回退。≤150分钟整条，超长均分两段且全部成功才算ok；429/503等待15/30秒，Flex→Flex→Standard。输出观点、作者论据与时间戳，硬事实仍由新闻来源核验。 |
| 5 | 素材包、缓存与实际消耗 | 提交latest_input_packet.json、10天缓存和去重台账，并留10天Actions工件；提交冲突只重推，不重复提炼。北京时间每日默认6个不同视频、代码最多8个，是项目自设上限；失败占名额，测试与生产共用计数。视频数、HTTP次数、Token分别记录。旧版本当天失败缓存可能阻止新版重试，此问题待修正。 |
| 6 | GPT选题与三人写稿（自动入口未接通） | 目前需显式运行GPT写稿交接，采集完成不会自动唤起GPT。先核对当天daily素材包及16:00后生成时间、完整性和可用来源，查10天话题避免重复；核实事实后写五幕、8500–9800字、95–120话轮，提交publish_request.json。素材不足时停止。 |
| 7 | 发布请求触发三人音频合成 | main上的publish_request.json变更触发发布工作流，也支持手动启动。发布器校验请求，Edge TTS按A/B/C声线合成对白，ffmpeg拼接MP3并计算逐字稿时间轴与章节；已兼容daily。 |
| 8 | 独立音频分支与节目归档 | MP3存roundtable-audio-cdn独立分支，当前代码保留最近14期并重建单提交分支，返回带提交SHA的jsDelivr音频URL；实际主路径不上传GitHub Releases。完整逐字稿存episodes/<episodeId>.json，并更新索引、去重台账和RSS。 |
| 9 | GitHub Pages播放器与订阅 | 首页圆桌卡片、roundtable/播放器读取节目索引与详情；支持音频、章节、逐字稿和RSS订阅。须核验发布Actions、Pages部署与实际页面，旧节目更新时间不能证明当日全链路成功。 |
| 10 | 离线契约检查与手动诊断（辅助） | 辅助工具不属于每日自动生产步骤：契约CI执行离线检查；单视频测试与两类诊断工作流仅手动运行，可能产生额外Gemini消耗，其结果不等同于正式素材包。 |

链路详情与全部文件入口见[链路透视仪](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/pipeline-map/)中的“圆桌播客”；[登记数据](data/pipeline-registry.json)为页面事实源。当前页面运行状态取自节目索引，只表示最近一次节目数据更新时间，不表示当日采集或自动写稿成功。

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

