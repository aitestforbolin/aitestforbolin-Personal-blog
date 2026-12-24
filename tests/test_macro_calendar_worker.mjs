// 用途：验证 Worker 的时区、中文分组、仅日程输出、六小时缓存及上游失败行为。
import assert from "node:assert/strict";
import test from "node:test";
import fs from "node:fs";
const source = fs.readFileSync(new URL("../cloudflare/us-macro-calendar/worker.js", import.meta.url), "utf8");
const { default: worker, buildPayload } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
const row = (overrides = {}) => ({ country: "USD", impact: "High", date: "2026-12-09T14:00:00-05:00", title: "Federal Funds Rate", forecast: "4.0%", previous: "4.25%", actual: "3.75%", ...overrides });

test("USD High/Medium filtering, dashboard-tracked Low passthrough, SERIES grouping, deterministic IDs, and no Actual", async () => {
  const rows = [row(), row({ title: "FOMC Statement", forecast: "", previous: "" }),
    row({ impact: "Medium", title: "Unknown USD Event" }), row({ country: "EUR" }),
    row({ impact: "Low", title: "Crude Oil Inventories" }),
    row({ impact: "Low", title: "Unemployment Claims", date: "2026-12-24T08:30:00-05:00", forecast: "225K", previous: "220K" }),
    row({ impact: "High", title: "Core PCE Price Index m/m", date: "2026-12-23T08:30:00-05:00", forecast: "0.3%", previous: "0.3%" }),
    row({ impact: "Low", title: "Personal Spending m/m", date: "2026-12-23T08:30:00-05:00", forecast: "0.2%", previous: "0.0%" }),
    row({ impact: "Low", title: "Personal Income m/m", date: "2026-12-23T08:30:00-05:00", forecast: "0.4%", previous: "0.5%" })];
  const payload = await buildPayload(rows);
  assert.equal(payload.schemaVersion, 2);
  assert.equal(payload.status, "healthy");
  assert.equal(payload.timezone, "Asia/Shanghai");
  assert.equal(payload.events.length, 4);
  const fomc = payload.events.find(event => event.legacy.title === "FOMC");
  assert.equal(fomc.title, "FOMC 利率决议 / 经济预测");
  assert.equal(fomc.metrics.length, 2);
  assert.equal(fomc.metrics[0].label, "联邦基金利率");
  assert.equal(fomc.metrics[0].forecast, "4.0%");
  assert.equal(fomc.metrics[0].previous, "4.25%");
  assert.equal(fomc.metrics[1].forecast, null);
  assert.equal(fomc.scheduledAt, "2026-12-10T03:00:00+08:00");
  assert.equal(fomc.scheduledAtEt, "2026-12-09T14:00:00-05:00");
  const pce = payload.events.find(event => event.legacy.title === "PCE");
  assert.equal(pce.metrics.length, 3);
  assert.ok(pce.metrics.some(m => m.label === "个人消费支出(PCE)环比"));
  assert.ok(pce.metrics.some(m => m.label === "个人收入环比"));
  const claims = payload.events.find(event => event.legacy.title === "Jobless Claims");
  assert.equal(claims.title, "美国每周初请失业金");
  assert.equal(payload.events.some(event => event.title.includes("Crude Oil")), false);
  assert.equal(payload.events.find(event => event.legacy.title.startsWith("FF::")).stars, 3);
  assert.deepEqual(payload.events.map(event => event.id), (await buildPayload(rows)).events.map(event => event.id));
  assert.doesNotMatch(JSON.stringify(payload), /actual|Actual|fomcValidation|overdue/);
});

test("summer DST, UTC input and Shanghai midnight are converted correctly", async () => {
  const payload = await buildPayload([row({ date: "2026-07-15T18:00:00Z" })]);
  assert.equal(payload.events[0].scheduledAt, "2026-07-16T02:00:00+08:00");
  assert.equal(payload.events[0].scheduledAtEt, "2026-07-15T14:00:00-04:00");
  assert.equal(payload.events[0].legacy.date_et, "2026-07-15");
});

test("empty weeks succeed; malformed upstream data fails instead of hiding missing events", async () => {
  assert.deepEqual((await buildPayload([])).events, []);
  await assert.rejects(buildPayload({ events: [] }));
  await assert.rejects(buildPayload([row({ date: "bad" })]));
  await assert.rejects(buildPayload([row({ date: "2026-12-09T14:00:00" })]));
});

test("edge cache reuses one normalized key across query strings, paths and HEAD", async () => {
  const originalFetch = globalThis.fetch, originalCaches = globalThis.caches;
  const entries = new Map(), requests = [];
  globalThis.caches = { default: { async match(key) { return entries.get(key.url)?.clone(); }, async put(key, response) { entries.set(key.url, response); } } };
  globalThis.fetch = async (url, options) => { requests.push({ url, options }); return Response.json([row()]); };
  try {
    const first = await worker.fetch(new Request("https://calendar.example/?checked=1"));
    assert.equal(first.status, 200);
    assert.equal(first.headers.get("Access-Control-Allow-Origin"), "*");
    assert.match(first.headers.get("Cache-Control"), /s-maxage=21600/);
    const firstBody = await first.json();
    const second = await worker.fetch(new Request("https://calendar.example/another?checked=2"));
    assert.deepEqual(await second.json(), firstBody);
    const head = await worker.fetch(new Request("https://calendar.example/", { method: "HEAD" }));
    assert.equal(await head.text(), "");
    assert.equal(head.status, 200);
    assert.equal(requests.length, 1);
    assert.equal(requests[0].url, "https://nfs.faireconomy.media/ff_calendar_thisweek.json");
    assert.ok(requests[0].options.headers["User-Agent"]);
    assert.ok(entries.has("https://calendar.example/macro-calendar-v3"));
    assert.ok(entries.has("https://calendar.example/macro-calendar-stale-v3"));
    const options = await worker.fetch(new Request("https://calendar.example/", { method: "OPTIONS" }));
    assert.equal(options.status, 204);
    assert.equal(options.headers.get("Access-Control-Allow-Origin"), "*");
    assert.equal((await worker.fetch(new Request("https://calendar.example/", { method: "POST" }))).status, 405);
  } finally { globalThis.fetch = originalFetch; globalThis.caches = originalCaches; }
});

test("upstream HTTP, network and JSON failures return uncached 502 with CORS when no stale backup exists", async () => {
  const originalFetch = globalThis.fetch, originalCaches = globalThis.caches;
  globalThis.caches = { default: { async match() {}, async put() { assert.fail("errors must never be cached"); } } };
  try {
    for (const fetcher of [async () => new Response("rate limit", { status: 429 }), async () => { throw new Error("timeout"); }, async () => new Response("not JSON"), async () => Response.json({ error: "bad data" })]) {
      globalThis.fetch = fetcher;
      const response = await worker.fetch(new Request("https://calendar.example/"));
      assert.equal(response.status, 502);
      assert.equal(response.headers.get("Cache-Control"), "no-store");
      assert.equal(response.headers.get("Access-Control-Allow-Origin"), "*");
      const body = await response.json();
      assert.equal(body.status, "unavailable");
      assert.ok(body.error);
    }
  } finally { globalThis.fetch = originalFetch; globalThis.caches = originalCaches; }
});

test("upstream failure falls back to valid 48h stale cache and cache write failure does not break 200", async () => {
  const originalFetch = globalThis.fetch, originalCaches = globalThis.caches;
  const entries = new Map();
  const futureDate = new Date(Date.now() + 3600 * 1000).toISOString();
  globalThis.caches = { default: { async match(key) { return entries.get(key.url)?.clone(); }, async put(key, response) { entries.set(key.url, response); } } };
  globalThis.fetch = async () => Response.json([row({ date: futureDate })]);
  try {
    const ok = await worker.fetch(new Request("https://calendar.example/"));
    assert.equal(ok.status, 200);
    // Expire primary 6h cache while keeping 48h stale backup
    entries.delete("https://calendar.example/macro-calendar-v3");
    let attempts = 0;
    globalThis.fetch = async () => { attempts += 1; return new Response("bad gateway", { status: 502 }); };
    const staleResp = await worker.fetch(new Request("https://calendar.example/"));
    assert.equal(attempts, 2); // retried once
    assert.equal(staleResp.status, 200);
    const staleBody = await staleResp.json();
    assert.equal(staleBody.status, "stale");
    assert.equal(staleBody.staleFallback, true);
    assert.ok(staleBody.lastUpdatedAt);
    assert.equal(staleBody.events.length, 1);

    // Cache write error must not prevent returning freshly fetched calendar
    globalThis.caches = { default: { async match() { return null; }, async put() { throw new Error("cache quota"); } } };
    globalThis.fetch = async () => Response.json([row({ date: futureDate })]);
    const writeErrResp = await worker.fetch(new Request("https://calendar.example/"));
    assert.equal(writeErrResp.status, 200);
  } finally { globalThis.fetch = originalFetch; globalThis.caches = originalCaches; }
});
