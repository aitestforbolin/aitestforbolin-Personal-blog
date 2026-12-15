# 美国宏观日历 Worker

`worker.js` 是独立 Cloudflare Workers ES module，无需依赖、密钥、KV 或 Cron Trigger。

1. 在 Cloudflare Workers 新建 Worker，粘贴整个 `worker.js` 并部署。
2. 在 `macro-calendar.js` 顶部填写 `MACRO_CALENDAR_WORKER_URL`，例如 `https://your-calendar.your-account.workers.dev/`。留空时显示“日历代理尚未配置”，不会请求本地 JSON。
3. 访问部署地址，确认 HTTP 200、`schemaVersion: 2`、`status: "healthy"` 与 `events`；前端随后直接使用这个地址。

唯一上游是 Forex Factory 的公开周更 JSON。保留原 SERIES 中文分组与 FF_IMPACT 等级，展示全部 USD High / Medium 事件，包括没有中文映射的事件。美东时间按 `America/New_York` 自动处理夏令时，北京时间按 `Asia/Shanghai` 转换。Actual、FOMC 校验、BEA 与探针均不参与运行。

`caches.default` 以固定路径缓存成功响应 6 小时，忽略请求路径及查询参数；浏览器缓存 5 分钟。前端每 30 分钟及返回页面时请求，访问不会每次穿透到上游。Cache API 在各 Cloudflare 数据中心分别缓存，不保证全世界只有一次上游请求。Cloudflare 编辑器预览不等同于正式部署环境的缓存行为。参考：[Cloudflare Cache API](https://developers.cloudflare.com/workers/runtime-apis/cache/)。

上游超时、429、非成功 HTTP 或无效数据返回 HTTP 502 和中文提示，不缓存错误，不伪装成 healthy。成功响应支持空事件列表（例如无符合条件的事件）。所有响应允许跨域，支持 GET / HEAD / OPTIONS。不存在过期 Actual 警告。

日历继续只展示日程、预期与前值。`us-macro/` 的实际值由独立的 [FRED Worker](../us-macro-data/README.md) 更新；`data/us-macro-dashboard.json` 与 `data/us-macro-history.json` 保留旧历史，不参与 FRED 同步。ETF 的独立采集接口保留；融资板块已退役。

离线验证：

```bash
node --test tests/test_macro_calendar_frontend.mjs tests/test_macro_calendar_worker.mjs
python -m unittest discover -s tests -p 'test_health_check.py' -v
python scripts/health_check.py
python scripts/build_pipeline_map.py --check
```

健康巡检只核对早报与 X，不以静态宏观快照的日期告警。正式部署后可连续访问带不同查询参数的地址，检查返回的 `generatedAt` 在缓存有效期内保持一致。

