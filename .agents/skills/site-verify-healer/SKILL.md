---
name: site-verify-healer
description: Bolin Brief 全站巡检与分级自愈技能：先读 Cloudflare 哨兵 `/health` 与本地确定性验收脚本 `scripts/verify_site.py`，全绿则静默退出；仅发现异常时进仓库排查，按 L0（瞬态重跑）、L1（低风险白名单提 PR 修复，禁改测试断言）、L2（重大事项停手并发送结构化 Gmail 拍板邮件）分级处置。
---

# Bolin Brief 全站巡检与分级自愈（`site-verify-healer`）

> 定位：只在网站真的出故障时才干活。**正常时静默结束、0 邮件、0 提交**；异常时优先最小化自愈，命中红线立刻停手找人拍板。

## 1. 启动快路径（先看保安的小本本）

1. 先确保拉到最新 `main`（`git fetch origin main && git status`），不要在脏工作区操作。
2. 先读取 Cloudflare 边缘哨兵最新报告：
   ```bash
   curl -fsS "https://trigger-pm-rader.sth9z8wwrp.workers.dev/health"
   ```
3. 判断模式：
   - **日常模式（默认）**：若 Cloudflare `/health` 为 `overall: "ok"` 且用户未要求强制深检 → **直接结束**，不发邮件、不改代码。
   - **深检模式**（以下任一条件成立时进入）：
     - Cloudflare `/health` 报告 `fail` 或 `warn` 或接口不可达；
     - 今天是**周日**（每周一次全站深度体检）；
     - 用户手动要求“巡检网站 / 跑 verify / 修网站”。

## 2. 深度验收（只读尺子，严禁修改）

1. 运行仓库确定性总验收脚本：
   ```bash
   python3 scripts/verify_site.py --json
   ```
2. 查看最近失败的 GitHub Actions（如有）：
   ```bash
   gh run list --limit 15 --json databaseId,workflowName,status,conclusion,createdAt,url
   ```
3. **真浏览器抽检**（当发现前端/页面异常、或周日全站体检、或修复完前端代码复验时执行）：
   - 用内置浏览器打开线上首页 `https://aitestforbolin.github.io/aitestforbolin-Personal-blog/` 及异常子页（或 `/pipeline-map/`），检查：
     - 页面是否白屏或排版崩溃；
     - 控制台是否存在未捕获 JS 报错（Console Error）；
     - 核心数据卡片与列表是否正常渲染（非长期卡在“加载中”或报错占位）。
4. 若所有验收全绿 → 静默结束（仅手动触发时向用户简短回报全绿结果）。

## 3. 分级自愈与硬红线（核心规则）

针对每一条确认的故障，严格按以下三档处置：

### L0 · 瞬态重跑（不改代码）
- **适用**：某条数据采集 Workflow 偶发超时/429 失败，或单期数据偏旧但代码无错。
- **动作**：先检查 Cloudflare `/health` 是否已在 24h 内重跑过。
  - 若尚未重跑：用 `gh workflow run <workflow>.yml` 手动触发 1 次并观察结果；恢复即结束，不打扰用户。
  - 若已重跑过仍失败：**升级为 L1 或 L2**，绝不反复重跑。

### L1 · 低风险确定性修复（开 PR，严禁假自愈）
- **适用白名单**：
  - 单页前端 JS 小 Bug、空值/字段容错、静态资源路径修复；
  - 数据解析脚本对上游微小字段变更的兼容修复；
  - `工作流说明书/*.md` 格式错误导致打包失败。
- **四条不可逾越的硬锁**：
  1. **只读尺子禁区**：**严禁修改、删除、注释或放宽 `tests/` 与 `scripts/verify_site.py` 中的任何断言**来让红灯变绿（若真需改测试断言，必须升级 L2 让人拍板）。
  2. **爆炸半径上限**：单次修复最多改动 **≤ 5 个文件、≤ 150 行有效代码**。
  3. **24 小时单次熔断**：同一问题已有未合并的 `autofix/*` PR，或 24 小时内已试修过 1 次仍红灯 → 立刻停手，升级 L2。
  4. **验真闭环**：修完必须重新跑通 `python3 scripts/verify_site.py`（+ 对应改动页面真浏览器复验）全部通过。
- **交付动作（首周稳妥模式：开 PR 等一键确认）**：
  - 切独立分支 `autofix/YYYY-MM-DD-<short-slug>` 提交并推送；
  - 用 `gh pr create` 创建清晰 PR（写明现象、根因、改动文件与验证输出）；
  - 发送 1 封简洁通知邮件到当前已连接的默认 Gmail 主号邮箱（运行时通过 `gmail readonly sendas --json` 取 `isPrimary: true` 的 `sendAsEmail`，主题：`【网站小修待确认】<一句话摘要>`，附 PR 链接与 3 行摘要，用户点 Merge 即可上线）。
  - *（注：不直推 `main`，不新增 `.github/workflows/*.yml`，绝不使用 GitHub Actions `on.schedule`。）*

### L2 · 重大事项拍板升级（立刻停手 + 发 1 封选择题邮件）
- **命中以下任一红线，立刻停手，严禁擅自改代码**：
  1. 上游数据源彻底失效、改版收费或持续反爬封禁（需要用户决定换源或下线栏目）；
  2. GitHub PAT、API Key、Cloudflare Secret 过期或额度耗尽；
  3. 修复需触及 `.github/workflows/`、Cloudflare Worker 配置、`DESIGN.md` 视觉风格大改、或 `tests/` 断言变更；
  4. 改动超过 L1 爆炸半径（> 5 文件或 > 150 行）；
  5. L0 重跑或 L1 修复 1 次后仍未恢复。
- **交付动作**：先通过 `gmail readonly sendas --json` 获取当前已连接默认 Gmail 主号邮箱（`isPrimary: true` 的 `sendAsEmail`），再通过 `gmail` CLI 发送 1 封结构化决策邮件到该主号邮箱（严禁对其他外部邮箱发信）：
  - **主题**：`【网站需拍板】<栏目/页面> — <一句话问题>`
  - **正文（控制在 1 分钟读完）**：
    1. **坏了什么**：受影响页面/栏目与发生时间；
    2. **根因证据**：报错原文或失败 run 链接；
    3. **备选方案（2 选 1，标出推荐项）**：方案 A / 方案 B 的取舍与成本；
    4. **下一步**：回复“选 A / 选 B / 先搁置”即可继续处理。
