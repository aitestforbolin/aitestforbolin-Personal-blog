# Repository Agent Rules

## 工作流说明书同步规则（必读）

- 仓库根目录的 `工作流说明书/` 存放各自动化工作流的一页纸业务说明书（运行链路、成本、关键取舍/已砍功能、可调旋钮与现役文件清单）。
- **修改前先读**：改动任何自动化工作流（脚本、Workflow、Skill、配置或对应前端页面）前，先阅读 `工作流说明书/` 中对应文档，避免把用户已明确砍掉的设计重新加回。
- **修改后必更**：凡改动工作流的业务逻辑、规则、文件增删或成本配置，必须在同一次提交中顺手更新 `工作流说明书/` 下对应的 `.md` 文件，保持精简、讲人话、与线上代码 100% 同步。
- **链路透视监控表同步**：日常只改现有说明书时，`/pipeline-map/` 会在 Pages 构建期自动同步，无需动前端；仅当**新增/下线整条栏目**，或改动栏目的数据源 `data/*.json` 路径、前台入口、预期更新节奏时，同次提交顺手更新 `site/pipeline-map/pipeline-map.js` 顶部的 `MONITOR_ITEMS`。
- **目录分层约定**：网站前端源码（页面、CSS/JS、`countries/`、`_layouts/`、`_data/`）统一放在 `site/`，数据文件留在根目录 `data/`，全部 AI 发布与巡检 Skill 统一放在 `.agents/skills/`；`deploy-pages.yml` 构建时将 `site/` 与 `data/` 拼接进 `_build_src/` 交由 Jekyll 发布（线上 URL 保持不变）。

## Skill 说明书同步规则（必读）

- 仓库根目录的 `Skill说明书/` 存放脱敏后的三份总览表：`本地工具Skill.md`、`跨账号全局Skill.md` 与 `自动内容生产流Skill.md`（只记门牌号、呼出词、适用场景与公开工具名，严禁写入私人邮箱、密钥或本机绝对路径）；`/toolkit/` 构建期直接扫描 `.agents/skills/*/SKILL.md` 并校验其与 `自动内容生产流Skill.md` 名称 100% 一致。
- **修改后必更**：凡在本项目新建、修改或停用任何仓库 Skill、账号级全局 Skill 或本地桌面 Hermes Skill，必须在同一次提交中顺手更新 `Skill说明书/` 下对应 `.md` 表格及 `> 最后同步：YYYY-MM-DD`，`/toolkit/` 会在 Pages 构建期自动同步，无需手动改前端 JS。

## 定时排期硬规则（必读）

- **永远不要使用 GitHub Actions `schedule`（`cron`）自动排期**。
- 所有定时任务统一由外部调度器（如 Cloudflare Cron）通过 `workflow_dispatch` 触发，或采用前端直连边缘缓存，禁止在 `.github/workflows/*.yml` 中新增或恢复 `on.schedule`。

## 前端视觉规范（必读）

- 仓库根目录的 `DESIGN.md` 存放 Bolin Brief 的前端设计规范（**方向 B · 极简轻盈现代杂志风**：Apple HIG 主导、清透暖白 `#faf9f7` + 纯白面块、大留白、极淡边界、无多余线条与稿纸网格噪点，以及刻意保留的暗色特例）。
- 凡新建页面、新增栏目模块或改动 CSS/HTML 布局，**修改前先读 `DESIGN.md`**，严格遵守去线条/大留白原则与统一 Token，禁止随意画实线边框、叠加网格底纹或混入后台表单风。


