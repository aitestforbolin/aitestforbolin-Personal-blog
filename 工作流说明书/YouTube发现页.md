# YouTube 发现页（Tonight）· 工作流说明书

> 最后同步：2026-12-31

## 1. 一句话定位与真实成本

- **定位**：逃离 YouTube / B 站推荐算法黑洞的个人纪实与风物发现页（`/discover/`，支持手机主屏幕 PWA「Tonight」）。每周从 **11 家顶级纪实、传统工艺与全球风物策展源**（占池子 ~87% 主力）混合 **轻量 TKSST + 去计算机化 HN**（占 ~13% 跨界调剂）拉取约 350–400 条宝藏视频，增量生成中文标题与一句话看点，打开即抽 6 张不同来源与频道的卡片。
- **固定成本**：**极低（日常 < 0.4 港币 / 月）**。
  - 免费环节：Top Documentary Films & Craftsmanship & TKSST WordPress REST API（0 密钥）、HN Algolia API（0 密钥）、YouTube Data API v3 `channels/playlistItems/videos`（每次全量刷新仅 ~32 units，占每日 10,000 免费配额的 0.3%）、Cloudflare Cron 派发、GitHub Actions & Pages。
  - 唯一付费环节：`gemini-helium`（`LOW` 思考）纯文本增量翻译：每条约 \$0.00075，已有视频直接命中旧 JSON 缓存；日常每周仅增量翻译 10–25 条新片，约 **\$0.008–\$0.019 / 周（< 0.15 港币）**。

---

## 2. 运转链路

```text
Cloudflare 单 Cron 路由（trigger-pm-rader，每周日北京时间 06:00 / UTC 周六 22:00）
        │  派发 workflow_dispatch（也可在 GitHub Actions 手动触发）
        ▼
.github/workflows/update-youtube-discovery.yml
        │  1. 运行单元测试 tests/test_youtube_discovery.py
        │  2. 运行 scripts/update_youtube_discovery.py
        │     ├─ 策展杂志轨（WP API）：Top Documentary Films（排除纯科学/阴谋论分类）、Craftsmanship Magazine（传统匠人与手作食物）
        │     ├─ 顶级纪实与风物机构轨（YouTube API playlistItems）：
        │     │    FRONTLINE PBS、ARTE.tv Documentary、NFB 加拿大国家电影局、Aeon Video、
        │     │    Al Jazeera Witness 专题播单、NHK WORLD-JAPAN（剔除新闻快讯/Shorts）、
        │     │    DW Documentary、CNA Insider、Insider Food（Regional Eats）、Business Insider（Still Standing 等古法工艺专题）
        │     ├─ 轻量跨界调剂轨：TKSST（上限 25）+ 去计算机化 HN（上限 25）
        │     ├─ 调 YouTube videos.list 质检（公开可播 + 非直播，不过滤地区版权锁）
        │     └─ 复用旧 JSON 缓存，仅对新片批量调 gemini-helium（LOW 思考）生成中文标题与看点
        │  3. 写入 data/youtube-discovery.json → 若有变更提交 main → 调 deploy_pages.py
        ▼
浏览器 / iOS 主屏幕打开 /discover/
        └─ 前端洗牌抽 6 张不同来源与频道的卡片（显示中文标题、看点、来源标签、时长角标）
           → 点击跳 YouTube 播放并记已看（localStorage）
           → 点「换一批」自动将未点开的卡片记入略过池，本轮不再反复回弹
           → 右上角 × 可本地永久屏蔽某频道并当场补抽 1 张
```

---

## 3. 关键规则与已做取舍（Why）

- **以纪实/风物/传统手艺为主力，少量保留 TKSST & HN**：此前 TKSST 占 62.5% 导致满屏少儿自然科普味过重；改为以 11 家真人策展的纪录片、传统工艺、手作美食与全球生活源为主力，仅保留少量 TKSST/HN（各 25 条）做跨界惊喜。
- **机构大台不设单频道 2 条死限，改为前端单屏分散**：DW、ARTE、NHK、Witness 等本身是全球纪实电视台，每期主题迥异，入库放宽至各 25–35 条，由前端抽卡时尽量保证同屏 6 张来自不同来源与频道。
- **不过滤地区版权锁（`regionRestriction`）**：用户可自行绕过地区限制，因此不做地区拦截，完整保留 FRONTLINE / ARTE / NFB 优质片源。
- **新闻快讯与短片去噪**：对 NHK WORLD-JAPAN、DW、CNA、FRONTLINE 等大台过滤掉每日新闻简报、预告片与 `< 3–5 分钟` Shorts，只留完整风物/手艺/深度纪实片；对 Al Jazeera 直接锁定 `Witness` 专题播单。
- **已明确砍掉的设计（后续不要加回）**：
  - **砍掉原 23 个个人博主频道名单（`data/youtube-discovery-sources.json`）**与昂贵的 `search.list` 全网搜片；
  - **砍掉 GitHub Actions `on.schedule`**：严格遵循全站硬规则，统一迁至 Cloudflare `trigger-pm-rader`；
  - **不接 Reddit 直连与 `youtube.com` 网页/Atom RSS 直爬**：实测云机房 IP 访问 Reddit 返回 403、访问 `youtube.com/feeds/videos.xml` 返回 503，统一走官方 Data API v3 与 WP REST API。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个文件（或外部后台） |
| :--- | :--- |
| 增删纪实/风物源、调整各源配额或新闻/时长过滤 | `scripts/update_youtube_discovery.py` 顶部常量与 `YOUTUBE_CURATED_SOURCES` |
| 调整中文标题/简介的语气风格或模型 | `scripts/update_youtube_discovery.py` 中的 `GEMINI_MODEL` 与 `translate_batch_gemini()` |
| 调整单页抽卡数量（6 张）、来源中文标签或略过/屏蔽交互 | `site/discover/discover.js`（顶部 `COUNT = 6` 与 `SOURCE_LABELS`） |
| 调整每周自动刷新时间 | Cloudflare 后台 `trigger-pm-rader` Worker 的 `JOBS` 数组 |
| 临时立即刷新一次视频池 | GitHub Actions 手动运行 `Update YouTube Discovery` |

---

## 5. 现役文件清单

| 阶段 | 文件 | 用途 |
| :--- | :--- | :--- |
| 调度与发布 | `.github/workflows/update-youtube-discovery.yml` | 仅 `workflow_dispatch` 触发：跑单测 → 刷新视频池 → 有变更提交 `main` → 派发 Pages |
| 调度与发布 | `scripts/deploy_pages.py` | 全站共用发布器：视频池提交后显式触发 `deploy-pages.yml` |
| 采集与测试 | `scripts/update_youtube_discovery.py` | 11 家纪实/风物/工艺策展源 + 轻量 TKSST/HN 拉取、YouTube 质检与 Gemini 增量中文化 |
| 采集与测试 | `tests/test_youtube_discovery.py` | 离线单测：链接提取、新闻/科技过滤、播放列表解析、多轨合并与翻译缓存复用 |
| 数据快照 | `data/youtube-discovery.json` | 线上视频池（含中英文标题、中文看点、频道、时长、缩略图、来源与 HN 赞数） |
| 前端展示 | `site/discover/index.html` | 「Tonight · YouTube 发现」页面骨架与 PWA 元信息 |
| 前端展示 | `site/discover/discover.js` | 抽 6 张不同来源与频道卡片、来源标签渲染、已看/划走防回弹与一键屏蔽补抽 |
| 前端展示 | `site/discover/discover.css` | 深色极简双列/单列响应式卡片样式与 iOS 安全区适配 |
| 前端展示 | `site/discover/manifest.json` | PWA 清单（支持手机添加到主屏幕独立运行） |
| 前端展示 | `site/discover/icon.svg` | 网页标签页 favicon 与矢量图标 |
| 前端展示 | `site/discover/icon-180.png` | iOS 主屏幕书签图标（180×180） |
| 站内集成 | `site/index.html` | 首页顶部工具栏的「发现页」入口 |
| 站内集成 | `site/pipeline-map/pipeline-map.js` | 链路透视监控条目（绑定本说明书与周更状态灯） |
