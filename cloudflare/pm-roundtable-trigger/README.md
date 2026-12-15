# 合并 PM 与圆桌的定时触发

这是待用户手动应用的合并方案，不表示现有 Cloudflare 配置已经切换。

两项采集仍调用原来的 GitHub Actions，GPT写稿任务、发布时间和采集参数不变：

| 任务 | 北京时间 | GitHub 工作流 |
|---|---|---|
| PM候选采集 | 每天08:00 | collect-polymarket-radar.yml |
| 圆桌素材采集 | 周一至周五16:00 | build-roundtable-packet.yml |

合并后，只需要一条 Cron：

```text
0 0,8 * * *
```

每天 UTC 00:00 与08:00各唤醒一次同一 Worker。代码根据 `event.scheduledTime` 选择任务；UTC 08:00如果是周末就跳过圆桌。它不是每次启动都把两个任务一起执行。

## 控制台操作顺序

选择距离08:00、16:00至少15分钟的时间操作，避免Cron配置传播期间重复启动。

1. 打开现有 **trigger-pm-rader → Edit code**，用同目录 [`worker.js`](worker.js) 全文替换并 Deploy。保留现有 `GITHUB_TOKEN` Secret；它需要能够触发同一仓库的两个 Actions 工作流。
2. 打开 `https://trigger-pm-rader.sth9z8wwrp.workers.dev/`，应返回 `cron: "0 0,8 * * *"` 和两项任务的时间。普通访问不会触发生产。
3. 在 **trigger-roundtable-packet → Settings → Trigger events → Cron triggers** 删除圆桌那一条 Cron，保留 Worker 和密钥作为回退。此时释放一个名额。
4. 在 **trigger-pm-rader** 中，把原 `0 0 * * *` 替换为 **`0 0,8 * * *`**，确保只保留合并后的这一条。合并代码已兼容原来的 PM Cron，所以修改期间 PM 时间不变。
5. 在 **us-macro-data** 添加 FRED Cron：**`32 15 * * 2-6`**，即北京时间周一至周五23:32。
6. 下一次08:00、工作日16:00后，分别核对 PM 与圆桌 Actions 已启动；日志中的 `collection_dispatched` 会说明实际选择的任务。

只移动多条 Cron 到同一 Worker 不会节省名额；必须把旧的两条改为这里的一条。全部应用后，原来5条减为4条，加入FRED后回到5条。其他三个现有定时任务无需迁移。

HTTP检查只能验证新代码已部署，两个真实计划时刻均执行成功后才算完成迁移验收。若需回退，恢复原PM代码和 `0 0 * * *`，并给圆桌恢复原Cron（工作日UTC08:00，Cloudflare为 `0 8 * * 2-6`）。回退前先移除新增FRED Cron以释放名额。

## 离线验证

```bash
node --test tests/test_pm_roundtable_trigger.mjs
```

测试覆盖周末跳过、分时选择、时区、原采集参数、鉴权和普通HTTP访问不触发任务。
