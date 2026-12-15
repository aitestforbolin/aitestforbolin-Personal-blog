# 美国宏观实际值 Worker

用途：北京时间周一至周五23:32自动从 FRED 同步9项指标、11个实际值，保存到 Workers KV，首页和美国宏观页直接读取。页面不展示预期、前值或趋势判断。数据更新不依赖 GPT、GitHub Actions 或浏览器保持打开。

## 在 Cloudflare 控制台部署

### 1. 申请 FRED API Key

打开 https://fred.stlouisfed.org/docs/api/api_key.html ，注册、登录后点击 **Request or view your API keys**。用途可以填写：`Personal US macroeconomic dashboard displaying published inflation and employment data.`

Key 只保存在 Cloudflare Secret，不要放入 GitHub、前端配置或聊天记录。

### 2. 创建 Worker 并粘贴代码

Cloudflare → **Workers & Pages → Create application → Create Worker / Start with Hello World**，名称填写 `us-macro-data`，创建后点 **Edit code**。

用同目录的整个 [`worker.js`](worker.js) 替换示例代码，点 **Deploy**。这是一个独立 ES module 文件，无需安装依赖。配置由 Worker 从仓库 main 的 `data/us-macro-config.json` 读取。

此时访问返回 HTTP 503 和 `awaiting_configuration` 属于正常状态，完成下面两项绑定后再验收。

### 3. 创建并绑定 KV

Cloudflare → **Storage & databases → Workers KV → Create namespace**，名称填写 `us-macro-data`。

回到 Worker → **Settings → Bindings → Add binding → KV namespace**：

- Variable name：`MACRO_KV`
- KV namespace：选择刚创建的 `us-macro-data`

保存并部署。KV 内的结果不设置过期时间，采集失败时继续保留最近成功值。

### 4. 配置 FRED Key

Worker → **Settings → Variables and Secrets → Add variable**：

- Type：**Secret**
- Variable name：`FRED_API_KEY`
- Value：你申请到的 Key

点 **Deploy**。这里不是 GitHub 仓库 Secrets，也不需要 GitHub Token。

### 5. 添加 Cron

Worker → **Settings → Trigger events → Cron triggers → Add**，选择 Cron expression 并填入：

```text
32 15 * * 2-6
```

Cloudflare 使用 UTC，这对应北京时间周一至周五23:32；周六、周日不执行。Cron 修改可能需要最多15分钟生效。`wrangler.toml` 中也保存了相同计划；仅用控制台部署时无需上传该文件。

### 6. 首次验收

打开正式地址 `https://us-macro-data.sth9z8wwrp.workers.dev/`。首次没有 KV 结果时会初始化采集，之后普通访问只读取 KV。

完整成功时应看到：

- HTTP 200、`schemaVersion: 3`、`status: "healthy"`
- `successfulReadings: 11`、`totalReadings: 11`
- `groups` 只有 `inflation`、`employment`，共9项指标
- PCE 和核心 PCE 各有环比、同比；非农单位为万人
- `nextSyncAt` 对应下一次计划时间

刷新网站首页和 `/us-macro/`，页脚应从“历史数据 · 自动更新待接通”切换为 FRED 同步状态。浏览器每30分钟及返回页面时重读 KV 结果，这不会重复采集 FRED。

Worker 预设地址已写入 `data/us-macro-config.json`。如果创建后域名不同，只修改该文件的 `workerUrl`；不需要修改渲染代码。配置文件变更会触发网站部署。

最后在首次23:32定时执行后，检查 **Observability** 日志有 `us_macro_sync`，并核对响应中的 `checkedAt` 已更新。首次手动访问成功不代表 Cron 已验收。

## 数据与失败处理

- `pch` 为相邻期百分比变化（当前配置为月度），`pc1` 为同比，`chg` 为差值，`lin` 为原值。所有当前序列均为季调口径。
- PCE 指物价指数，个人消费支出金额没有纳入本次范围。
- PAYEMS 原始差值单位为千人，乘0.1后展示为万人；失业率不额外添加正号。
- FRED 缺失值 `.` 不转换成0，旧月份不会覆盖已保存的新月份。
- 超时、429及5xx最多尝试3次，重试前等待1.5秒、4秒；4xx配置错误不盲目重试。
- 单项失败保留该项的值、数据期和成功同步时间，其他项正常更新；全部失败明确标记 stale 或 unavailable。
- 超过下一次应执行时间1小时仍无新检查记录时，接口标记 `sync_overdue`，周六、周日正常间隔不误报。
- 没有配置 Key、KV 或没有有效结果时，不宣称健康。公开响应与日志不返回密钥或带密钥的请求 URL。
- `data/us-macro-dashboard.json`、`data/us-macro-history.json` 保留旧历史，客户端仅在首次接入前显示选定指标的旧实际值并明确标记为历史数据。它们不参与后续 FRED 更新。

## 配置扩展与离线验证

`data/us-macro-config.json` 同时驱动 Worker 和两个页面。新增同类型指标时追加配置即可；当前实现为免费计划预留重试余量，最多允许14个实际值请求，超过时需要调整批次或限制。

```bash
node --test tests/test_us_macro_fred_worker.mjs tests/test_us_macro_fred_frontend.mjs
```

离线测试验证口径与故障行为；真实 API 和定时执行需要按上述部署验收。
