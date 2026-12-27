# YouTube 发现页（Tonight）· 工作流说明书

> 最后同步：2026-12-27

## 1. 一句话定位与真实成本

- **定位**：逃离 YouTube / B 站推荐算法黑洞的个人娱乐盲盒页（`/discover/`，支持手机主屏幕 PWA「Tonight」）。每周从 Hacker News 真人高赞投票池拉取跨界 YouTube 宝藏视频，增量生成中文标题与一句话看点，打开即抽 6 张不同频道的卡片。
- **固定成本**：**极低（日常 < 0.4 港币 / 月）**。
  - 免费环节：HN Algolia 公开 API（0 密钥）、YouTube Data API v3 `videos.list`（每次全量仅 ~10 units，日免费配额 10,000 units）、Cloudflare Cron 派发、GitHub Actions & Pages。
  - 唯一付费环节：`gemini-helium`（`LOW` 思考）纯文本增量翻译：首次 410 条全量建池实测消耗 `48,014` 输入 + `31,222` 输出含思考 tokens，约 **\$0.31（≈ 2.4 港币，一次性）**；后续每周仅增量翻译 5–15 条新片，约 **\$0.004–\$0.011 / 周（< 0.1 港币）**。

---

## 2. 运转链路

```text
Cloudflare 单 Cron 路由（trigger-pm-rader，每周日北京时间 06:00 / UTC 周六 22:00）
        │  派发 workflow_dispatch（也可在 GitHub Actions 手动触发）
        ▼
.github/workflows/update-youtube-discovery.yml
        │  1. 运行单元测试 tests/test_youtube_discovery.py
        │  2. 运行 scripts/update_youtube_discovery.py
        │     ├─ 拉取 HN 历史高赞（>120赞）+ 近 1 年新鲜高赞（>50赞）的 YouTube 链接
        │     ├─ 调 YouTube videos.list 质检（公开可播 + 非直播，不限时长，同频道上限 2 条）
        │     └─ 复用旧 JSON 缓存，仅对新片批量调 gemini-helium 生成中文标题与看点
        │  3. 写入 data/youtube-discovery.json（上限 450 条）→ 若有变更提交 main → 调 deploy_pages.py
        ▼
浏览器 / iOS 主屏幕打开 /discover/
        └─ 前端洗牌抽 6 张不同频道卡片（显示中文标题、看点、HN 赞数、时长角标）
           → 点击跳 YouTube 播放并记已看（localStorage）
           → 右上角 × 可本地永久屏蔽某频道并当场补抽 1 张
```

---

## 3. 关键规则与已做取舍（Why）

- **纯 HN 人类投票池 + 同频道上限 2 条**：保证 400+ 条视频来自 200+ 个完全不同的跨界创作者（纪录片、音乐、科学、深度调查、奇观、硬核工程等），彻底避免同质化刷腻。
- **增量翻译缓存 + 优雅降级**：已翻译的 `videoId` 直接从旧 JSON 复用，不重复花钱；若某批 Gemini 请求失败，自动回退英文原标题，绝不阻塞更新。
- **已明确砍掉的设计（后续不要加回）**：
  - **砍掉原 23 个固定手工频道名单（`data/youtube-discovery-sources.json`）**：频道风格高度雷同（多为手工/翻新解压）且单频道占 25 条，看一周就严重重复；同时省去了昂贵的 `search.list`（2,300 units/次）。
  - **砍掉时长上下限过滤（原 2.5–30 分钟）**：不再一刀切筛掉短片或深度长片，改为前端角标展示时长由用户自行判断。
  - **砍掉 GitHub Actions `on.schedule`**：严格遵循全站硬规则，统一迁至 Cloudflare `trigger-pm-rader`。
  - **不接 Reddit 直连与第三方镜像**：实测 `reddit.com` 对云机房 IP 返回 `403 Blocked`，免费镜像（Arctic Shift / PullPush）不稳定，拒绝引入脆弱依赖。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个文件（或外部后台） |
| :--- | :--- |
| 调整 HN 门槛分数、同频道上限（2）或池子总量（450） | `scripts/update_youtube_discovery.py` 顶部常量 |
| 调整中文标题/简介的语气风格或模型 | `scripts/update_youtube_discovery.py` 中的 `GEMINI_MODEL` 与 `translate_batch_gemini()` |
| 调整单页抽卡数量（6 张）或屏蔽/已看交互 | `discover/discover.js`（顶部 `COUNT = 6`） |
| 调整每周自动刷新时间 | Cloudflare 后台 `trigger-pm-rader` Worker 的 `JOBS` 数组 |
| 临时立即刷新一次视频池 | GitHub Actions 手动运行 `Update YouTube Discovery` |

---

## 5. 现役文件清单

| 阶段 | 文件 | 用途 |
| :--- | :--- | :--- |
| 调度与发布 | `.github/workflows/update-youtube-discovery.yml` | 仅 `workflow_dispatch` 触发：跑单测 → 刷新视频池 → 有变更提交 `main` → 派发 Pages |
| 调度与发布 | `scripts/deploy_pages.py` | 全站共用发布器：视频池提交后显式触发 `deploy-pages.yml` |
| 采集与测试 | `scripts/update_youtube_discovery.py` | HN 投票池拉取、YouTube 公开质检、同频道限流与 Gemini 增量中文化 |
| 采集与测试 | `tests/test_youtube_discovery.py` | 离线单测：链接提取、时长解析、同频道限流（无时长过滤）与翻译缓存复用 |
| 数据快照 | `data/youtube-discovery.json` | 线上视频池（含中英文标题、中文看点、频道、时长、缩略图与 HN 赞数） |
| 前端展示 | `discover/index.html` | 「Tonight · YouTube 发现」页面骨架与 PWA 元信息 |
| 前端展示 | `discover/discover.js` | 抽 6 张不同频道卡片、中文文案渲染、本地已看记录与一键屏蔽频道补抽 |
| 前端展示 | `discover/discover.css` | 深色极简双列/单列响应式卡片样式与 iOS 安全区适配 |
| 前端展示 | `discover/manifest.json` | PWA 清单（支持手机添加到主屏幕独立运行） |
| 前端展示 | `discover/icon.svg` | 网页标签页 favicon 与矢量图标 |
| 前端展示 | `discover/icon-180.png` | iOS 主屏幕书签图标（180×180） |
| 站内集成 | `index.html` | 首页顶部工具栏的「发现页」入口 |
| 站内集成 | `pipeline-map/pipeline-map.js` | 链路透视监控条目（绑定本说明书与周更状态灯） |
