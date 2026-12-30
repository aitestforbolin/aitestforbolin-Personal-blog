# Bolin Brief 个人网站

- **线上网站**：[aitestforbolin.github.io/aitestforbolin-Personal-blog](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/)
- **站内运维看板（日常推荐只看这里）**：[链路透视 `/pipeline-map/`](https://aitestforbolin.github.io/aitestforbolin-Personal-blog/pipeline-map/)（实时显示各栏目更新时间与状态灯，并直接阅读全部业务说明书）

## 仓库目录速览（平时只需要看 `工作流说明书/`）

| 目录 / 文件 | 一句话说明 | 需要你手动点吗？ |
|---|---|---|
| [`工作流说明书/`](工作流说明书/) | 每个自动化栏目的**一页纸业务说明书**（运行链路、成本、取舍与可调项） | **常看**（唯一人话文档） |
| [`site/`](site/) | **整个网站前端**：首页、各栏目页面、样式/脚本、国家笔记与 Jekyll 模板 | 交给 AI 维护即可 |
| [`data/`](data/) | **自动产出的数据**：各栏目的最新 JSON 快照与历史归档（路径固定供定时任务读写） | 机器自动写入 |
| [`scripts/`](scripts/) | **后台脚本**：采集、校验、音频合成、打包与统一部署脚本 | 交给 AI 维护即可 |
| [`tests/`](tests/) | **自动化测试**：Python 与 Node 契约单测 | 交给 AI 运行即可 |
| [`archive/`](archive/) | **历史留档**：已退役实验与旧版日志，仅供备查 | 不用管 |
| [`world-notes/`](world-notes/) | 仅保留 `EDITORIAL.md`（外部 06:00 ChatGPT 定时任务硬编码直读，路径固定勿动） | 改采编规则时看 |
| `.github/` & `.agents/` | GitHub Actions 流水线与 AI Skill 规范（平台固定位置） | 不用管 |

---

## 日常维护与本地检查

1. 改动任何自动化工作流（脚本、Workflow、Skill、配置或对应前端页面）后，在同一次提交中同步更新 `工作流说明书/` 下对应的 `.md` 文件，Pages 构建时会自动同步到 `/pipeline-map/`。
2. 保留 `market-briefing-data` 等现役数据分支；本地改动验证命令：

```bash
python3 scripts/verify_site.py --offline
python3 scripts/build_runbooks_bundle.py --check
```

## 网站部署

- **全站唯一入口**：`.github/workflows/deploy-pages.yml`（Source：GitHub Actions）。
- 构建时会先将 `site/` 与 `data/` 拼接到临时目录 `_build_src/`，生成 `_build_src/data/runbooks.json` 与 `pages-deployment.json`，再交由 Jekyll 构建并发布到 GitHub Pages（**对外网址路径与历史完全一致**，且不会把 `scripts/`、`tests/` 等后台文件暴露到线上站点）。
- 仅 `site/**`、`工作流说明书/*.md` 及少数公开成品 JSON 的推送会直接触发部署；各后台数据生产工作流在成品提交后统一调用 `python scripts/deploy_pages.py` 排队发布。

## 归档与退役记录

- `data/*/archive/` 保留现役栏目历史；`site/briefings/` 保留旧版文章归档链接；`archive/` 保留退役实验与旧运行日志。
- 已退役栏目：欧洲观察、AI/云/半导体财报追踪、Macro Brief、Web3 融资追踪、旧 X 自动发帖/看门狗、旧行情/ETF 采集脚本与仓库内 Cloudflare Worker 静态副本。


