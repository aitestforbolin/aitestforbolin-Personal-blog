# 美联储 SEP 与 CME FedWatch · 工作流说明书

> 最后同步：2026-12-27

## 1. 一句话定位与真实成本

- **定位**：首页合并进 `#macro-calendar`（「美国宏观日程与利率预期」）上方双卡，独立详情页 `/fed-rates/` 按「上栏 CME FedWatch 实时概率 + 下栏美联储 SEP 与点阵图」排布。
- **固定成本**：**\$0 / 月**（高频 FedWatch 走 Cloudflare Worker 6 小时边缘缓存，**0 Cron / 0 KV**；低频 SEP 一年仅 4 次，走手动 GitHub Actions 更新静态 JSON）。

---

## 2. 运转链路

```text
【通道 A · 高频 CME FedWatch（0 Cron 边缘缓存）】
浏览器打开首页 #macro-calendar 或 /fed-rates/
  → fed-rates.js 请求 Cloudflare Worker：https://update-us-calender.sth9z8wwrp.workers.dev/fedwatch
  → 命中 6 小时边缘缓存直接返回；未命中则读取静态快照中的基准政策利率 + 并发拉取 Yahoo ZQ 期货
  → 按 CME 官方锚点月反推 + 二叉树卷积公式实时计算未来 8 次 FOMC 会议概率（异常时自动回退静态 JSON）

【通道 B · 低频美联储 SEP（一年 4 次按需手动更新）】
FOMC 发布新 SEP 后 → 点击详情页下栏 SEP 标题旁「↻ 手动更新 SEP ↗」按钮
  → 跳转 GitHub Actions 点 Run workflow（.github/workflows/update-fed-rates.yml）
  → scripts/update_fed_rates.py 抓 FRED 利率 + 美联储官方 SEP/点阵图 + 官方会议表
  → 写入 data/fed-rates-snapshot.json → 校验 → 推 main → deploy_pages.py 部署
```

---

## 3. 关键规则与已做取舍（Why）

- **按更新频率彻底解耦**：
  - CME FedWatch 每天随期货报价变化，耗时仅 ~1 秒且无需留历史归档，并入 `update-us-calender` Worker（`/fedwatch`）走 6 小时边缘缓存即可，**0 Cron 名额、0 KV、零仓库日常提交**；
  - 美联储 SEP 一年只出 4 次，保留静态快照 + 手动按钮；详情页下栏 SEP 副标题自动推算并提示 `等待 YYYY年M月D日 手动更新`。
- **绕开 Cloudflare 抓 FRED 限流坑 & 锚点月反推**：Worker 只抓 Yahoo ZQ 期货，当前目标利率区间直接复用静态快照；首场议息会议若上月也有会议，优先按 CME 官方锚点月公式从下月无会议合约反推会前利率（减少对静态 EFFR 的依赖），并明确接受免费 Yahoo 成交/结算价与 CME 盘口中间价之间约 **0.5%–2%** 的天然差异（不引入易失效的反爬或付费 API）。
- **极简信息层级**：
  - 首页 `#macro-calendar` 双卡只保留核心数字（左卡：FedWatch 下次会议 + 最可能结果；右卡：`美联储 SEP ｜ YYYY年M月` + `YYYY 利率中位数 X.X%`）；
  - 详情页 `/fed-rates/` 顶部仅保留一行目标区间与同步时间；上栏只留 **8 次会议概率总览矩阵**；下栏保留 **点阵图 + 3 口径切换对比表（中位数 / 中央趋势 / 全区间）**，标题旁放「↻ 手动更新 SEP ↗」按钮。
- **已明确砍掉/禁止的设计（后续不要加回）**：
  - **不使用 GitHub Actions 原生 `schedule: cron`**（不可靠）；
  - 移除首页独立的 `#fed-rates` 大区块、双卡底部虚线栏及冗余描述文字；
  - 砍掉详情页顶部 3 个重复 badge、FedWatch 4 张信息小卡、3 格 EASE/HOLD/HIKE 横条、单次会议柱状图、SEP 4 张重复 KPI 卡片以及各区块英文 eyebrow；
  - 砍掉 `scripts/update_fed_rates.py` 及快照中前端未读的自动写作文死字段（`headline`、`stance`、`takeaways`、`compactBrief` 等）。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个位置 |
| :--- | :--- |
| 改 FedWatch 实时计算、缓存时长或兜底会议表 | **Cloudflare 后台** `update-us-calender` Worker（`/fedwatch` 路径） |
| 季更 SEP / 议息后刷新基准目标利率 | 点击 `/fed-rates/` 下栏 SEP 标题旁「↻ 手动更新 SEP ↗」按钮 |
| 改首页双卡文案、SEP 提醒小字或详情页图表 | `fed-rates/fed-rates.js` 与 `fed-rates/fed-rates.css` |
| 改详情页上下栏布局或首页合并区标题 | `fed-rates/index.html` 与 `index.html`（`#macro-calendar`） |

---

## 5. 现役文件清单

- **触发与采集（SEP 季更 + 基准利率兜底）**：
  - `.github/workflows/update-fed-rates.yml`：手动触发工作流，校验快照并触发统一部署
  - `scripts/update_fed_rates.py`：纯标准库采集 FRED 利率、美联储 SEP/点阵图、官方 FOMC 会议表与 ZQ 期货兜底快照
  - `scripts/deploy_pages.py`：共享统一 Pages 部署脚本
- **静态数据**：
  - `data/fed-rates-snapshot.json`：SEP、点阵图、基准政策利率与 FedWatch 兜底快照
- **前端展示**：
  - `index.html`（`#macro-calendar` 合并区块）：首页日历 + FedWatch/SEP 双卡容器
  - `fed-rates/index.html`：独立详情页（上栏 CME FedWatch、下栏 SEP 及标题旁手动更新按钮）
  - `fed-rates/fed-rates.js`：并行拉取实时 Worker `/fedwatch` 与静态快照、渲染首页双卡（含下次 SEP 手动更新日期提醒）与详情页交互图表
  - `fed-rates/fed-rates.css`：首页双卡与详情页样式
- **测试与总图**：
  - `tests/test_fed_rates.py`：4 项离线单测（快照结构、SEP 摘要与点阵图、FedWatch 概率守恒、锚点月反推起算利率）
  - `data/pipeline-registry.json`：全站管线地图登记项
- **外部线上服务（不在仓库内）**：
  - Cloudflare Worker `update-us-calender.sth9z8wwrp.workers.dev`（`/fedwatch` 实时概率 + `/` 日历）
