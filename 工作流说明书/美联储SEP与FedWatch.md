# 美联储 SEP 与 CME FedWatch · 工作流说明书

> 最后同步：2026-12-26

## 1. 一句话定位与真实成本

- **定位**：博客首页 `#fed-rates` 双卡入口与独立详情页 `fed-rates/`，展示最新一期美联储 SEP（经济预测摘要与交互式点阵图）及基于 30 天联邦基金期货（ZQ）计算的未来 8 次 FOMC 会议加息/降息概率。
- **固定成本**：**\$0 / 月**（数据源全部为公开免费接口：FRED CSV、美联储官网 HTML、Yahoo Finance Chart JSON；使用 GitHub Actions 原生定时触发，**0 Cloudflare Cron 名额消耗**，零 API Key）。

---

## 2. 运转链路

```text
GitHub Actions 原生定时（UTC 周一至周五 22:15 ≈ 北京时间周二至周六 06:15）或手动 Run workflow
  │
  ▼
.github/workflows/update-fed-rates.yml
  → 运行 scripts/update_fed_rates.py（Python 3.12 纯标准库，耗时约 1m20s）
     ├── FRED CSV：EFFR、DFEDTARL、DFEDTARU（当前有效利率与目标区间）
     ├── 美联储官网：fomccalendars.htm + 最新 SEP 页面（Table 1 + 点阵图）
     └── Yahoo Finance：未来 8 次 FOMC 会议相关 ZQ 期货合约 → 按 CME 二叉树公式算概率
  │
  ▼
写入 data/fed-rates-snapshot.json → 校验 JSON → commit & push 到 main → deploy_pages.py 部署
  │
  ▼
前端 fed-rates/fed-rates.js 读取同一份静态快照
  ├── 首页 index.html#fed-rates：渲染 SEP 中位数 + 下次会议 FedWatch 概率双卡
  └── 详情页 fed-rates/index.html：渲染上栏 SEP（KPI + SVG 点阵图 + 3 口径表）
                                   + 下栏 FedWatch（分会议柱状图 + 8 次会议概率矩阵）
```

---

## 3. 关键规则与已做取舍（Why）

- **为什么用「GitHub Actions 原生定时 + 单份静态 JSON」而不上 Cloudflare Worker**：
  - 美联储官网、FRED、Yahoo Finance 均不支持浏览器跨域，必须在构建期/后端抓取与计算；
  - CME FedWatch 收盘概率对分钟级准点不敏感（晚 10–30 分钟完全不影响早起查看），用 GitHub Actions 原生 `schedule: cron` 即可每天自动刷新，**不占 Cloudflare 免费版 5 个 Cron 配额**，也不需要维护额外的外部 Worker；
  - 保留 `workflow_dispatch` 手动入口，方便议息夜或刚出重磅数据时随时点按钮立即刷新。
- **内置兜底日程**：`scripts/update_fed_rates.py` 保留 `FALLBACK_FOMC_MEETINGS`（2026–2027 年官方会议表），与官网实时解析合并，防止美联储官网改版导致中断。
- **已明确砍掉的设计（后续不要加回）**：
  - 砍掉 `scripts/update_fed_rates.py` 中前端根本不读的自动写作文死字段（`headline`、`stance`、`stanceLabel`、`takeaways`、`compactBrief` 及 `fedwatch.summary` 冗余远期字段），快照只留前端真正消费的 KPI 与明细；
  - 统一 `index.html` 与 `fed-rates/index.html` 中 `fed-rates.js` 的缓存版本号，避免浏览器重复下载两份脚本。

---

## 4. 日常旋钮（想改效果直接找这里）

| 想调整什么 | 改哪个位置 |
| :--- | :--- |
| 改自动更新频率或关闭定时（改回纯手动） | `.github/workflows/update-fed-rates.yml`（`schedule` 段） |
| 改 SEP 关注年份规则、ZQ 期货抓取或 2028+ 兜底会议表 | `scripts/update_fed_rates.py` |
| 改首页双卡文案、详情页点阵图/柱状图或概率矩阵展示 | `fed-rates/fed-rates.js` |
| 改首页区块标题或详情页顶部按钮与布局 | `index.html`（`#fed-rates`）、`fed-rates/index.html`、`fed-rates/fed-rates.css` |

---

## 5. 现役文件清单

- **触发与采集**：
  - `.github/workflows/update-fed-rates.yml`：工作日美股收盘后定时 + 手动触发工作流，校验快照并触发部署
  - `scripts/update_fed_rates.py`：纯标准库采集 FRED 利率、美联储 SEP/点阵图与 Yahoo ZQ 期货，计算 CME FedWatch 概率
  - `scripts/deploy_pages.py`：共享统一 Pages 部署脚本
- **静态数据**：
  - `data/fed-rates-snapshot.json`：唯一数据快照（政策利率、SEP 表与点阵图、未来 8 次 FOMC 会议 FedWatch 概率）
- **前端展示**：
  - `index.html`（`#fed-rates` 区块）：首页双卡入口容器
  - `fed-rates/index.html`：独立详情页（含顶部手动触发外链 + 上下两栏容器）
  - `fed-rates/fed-rates.js`：首页双卡、SVG 点阵图、3 口径 SEP 表格与 FedWatch 柱状图/矩阵渲染逻辑
  - `fed-rates/fed-rates.css`：首页双卡与详情页样式
- **测试与总图**：
  - `tests/test_fed_rates.py`：3 项离线单测（快照结构、SEP 摘要与点阵图、FedWatch 概率守恒）
  - `data/pipeline-registry.json`：全站管线地图登记项
