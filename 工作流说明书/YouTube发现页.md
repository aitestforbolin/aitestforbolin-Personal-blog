# YouTube 发现页（Tonight）· 工作流说明书

> 最后同步：2026-12-30

## 1. 一句话定位与真实成本

- **定位**：逃离 YouTube / B 站推荐算法黑洞的个人娱乐盲盒页（`/discover/`，支持手机主屏幕 PWA「Tonight」）。每周从 **TKSST（The Kid Should See This）奇趣人工选片**（主力 ~250 条）与 **去计算机化 Hacker News 高赞池**（辅轨 ~150 条）混合拉取跨界 YouTube 宝藏视频，增量生成中文标题与一句话看点，打开即抽 6 张不同频道的卡片。
- **固定成本**：**极低（日常 < 0.4 港币 / 月）**。
  - 免费环节：TKSST WordPress 公开 REST API（0 密钥）、HN Algolia 公开 API（0 密钥）、YouTube Data API v3 `videos.list`（每次全量仅 ~15 units，日免费配额 10,000 units）、Cloudflare Cron 派发、GitHub Actions & Pages。
  - 唯一付费环节：`gemini-helium`（`LOW` 思考）纯文本增量翻译：每条约 \$0.00075（首次 410 条全量建池实测 \$0.31），已有视频直接命中旧 JSON 缓存；后续每周仅增量翻译 5–15 条新片，约 **\$0.004–\$0.011 / 周（< 0.1 港币）**。

---

## 2. 运转链路

```text
Cloudflare 单 Cron 路由（trigger-pm-rader，每周日北京时间 06:00 / UTC 周六 22:00）
        │  派发 workflow_dispatch（也可在 GitHub Actions 手动触发）
        ▼
.github/workflows/update-youtube-discovery.yml
        │  1. 运行单元测试 tests/test_youtube_discovery.py
        │  2. 运行 scripts/update_youtube_discovery.py
        │     ├─ 轨道 1（~250 条）：拉取 TKSST 最新 4 页奇趣人工选片，提取 YouTube ID
        │     ├─ 轨道 2（~150 条）：拉取 HN 历史高赞（>120赞）+ 近 1 年高赞（>50赞），剔除编程/AI/软件/科技演讲类
        │     ├─ 调 YouTube videos.list 质检（公开可播 + 非直播，不限时长，同频道上限 2 条）
        │     └─ 复用旧 JSON 缓存，仅对新片批量调 gemini-helium（LOW 思考）生成中文标题与看点
        │  3. 写入 data/youtube-discovery.json → 若有变更提交 main → 调 deploy_pages.py
        ▼
浏览器 / iOS 主屏幕打开 /discover/
        └─ 前端洗牌抽 6 张不同频道卡片（显示中文标题、看点、TKSST 精选 / HN 赞数、时长角标）
           → 点击跳 YouTube 播放并记已看（localStorage）
           → 右上角 × 可本地永久屏蔽某频道并当场补抽 1 张
```

---

## 3. 关键规则与已做取舍（Why）

- **TKSST 主力 + HN 去科技化提纯**：纯 HN 池子有约 70% 为编程/AI/科技大会演讲，娱乐放松时极易感到“满屏计算机”。改以 TKSST（自然、动物、艺术、动画、科学奇观、音乐、手工奇技）为主力，配合正则剔除编程/AI/软件类的 HN 非科技神作，彻底摆脱单一圈层味。
- **同频道上限 2 条 + 增量翻译缓存**：保证 400 条视频来自 300+ 个完全不同的创作者；已翻译的 `videoId` 直接从旧 JSON 复用，不重复花钱；若某批 Gemini 请求失败，自动回退英文原标题，绝不阻塞更新。
- **已明确砍掉的设计（后续不要加回）**：
  - **砍掉原 23 个固定手工频道名单（`data/youtube-discovery-sources.json`）**：频道风格高度雷同且单频道占 25 条，看一周就严重重复；同时省去昂贵的 `search.list`。
  - **砍掉时长上下限过滤（原 2.5–30 分钟）**：不再一刀切筛掉短片或深度长片，改为前端角标展示时长由用户自行判断。
  - **砍掉 GitHub Actions `on.schedule`**：严格遵循全站硬规则，统一迁至 Cloudflare `trigger-pm-rader`。
  - **不接 Reddit 直连与第三方镜像**：实测 `reddit.com` 对云机房 IP 返回 `403 Blocked`，免费镜像不稳定，拒绝引入脆弱依赖。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个文件（或外部后台） |
| :--- | :--- |
| 调整 TKSST / HN 配比、HN 去科技黑名单或同频道上限（2） | `scripts/update_youtube_discovery.py` 顶部常量与 `HN_TECH_EXCLUDE_RE` |
| 调整中文标题/简介的语气风格或模型 | `scripts/update_youtube_discovery.py` 中的 `GEMINI_MODEL` 与 `translate_batch_gemini()` |
| 调整单页抽卡数量（6 张）或屏蔽/已看交互 | `site/discover/discover.js`（顶部 `COUNT = 6`） |
| 调整每周自动刷新时间 | Cloudflare 后台 `trigger-pm-rader` Worker 的 `JOBS` 数组 |
| 临时立即刷新一次视频池 | GitHub Actions 手动运行 `Update YouTube Discovery` |

---

## 5. 现役文件清单

| 阶段 | 文件 | 用途 |
| :--- | :--- | :--- |
| 调度与发布 | `.github/workflows/update-youtube-discovery.yml` | 仅 `workflow_dispatch` 触发：跑单测 → 刷新视频池 → 有变更提交 `main` → 派发 Pages |
| 调度与发布 | `scripts/deploy_pages.py` | 全站共用发布器：视频池提交后显式触发 `deploy-pages.yml` |
| 采集与测试 | `scripts/update_youtube_discovery.py` | TKSST + 去计算机化 HN 双轨拉取、YouTube 质检、同频道限流与 Gemini 增量中文化 |
| 采集与测试 | `tests/test_youtube_discovery.py` | 离线单测：链接提取、HN 科技过滤、双轨合并限流与翻译缓存复用 |
| 数据快照 | `data/youtube-discovery.json` | 线上视频池（含中英文标题、中文看点、频道、时长、缩略图、来源与 HN 赞数） |
| 前端展示 | `site/discover/index.html` | 「Tonight · YouTube 发现」页面骨架与 PWA 元信息 |
| 前端展示 | `site/discover/discover.js` | 抽 6 张不同频道卡片、中文文案与来源渲染、本地已看记录与一键屏蔽频道补抽 |
| 前端展示 | `site/discover/discover.css` | 深色极简双列/单列响应式卡片样式与 iOS 安全区适配 |
| 前端展示 | `site/discover/manifest.json` | PWA 清单（支持手机添加到主屏幕独立运行） |
| 前端展示 | `site/discover/icon.svg` | 网页标签页 favicon 与矢量图标 |
| 前端展示 | `site/discover/icon-180.png` | iOS 主屏幕书签图标（180×180） |
| 站内集成 | `site/index.html` | 首页顶部工具栏的「发现页」入口 |
| 站内集成 | `site/pipeline-map/pipeline-map.js` | 链路透视监控条目（绑定本说明书与周更状态灯） |
