// 用途：验证 FRED 实际值口径、部分失败保留、密钥隔离和独立定时同步。
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import worker, { refresh, validateConfig, formatValue, nextSyncAt, parseIsmServicesHtml } from "../cloudflare/us-macro-data/worker.js";

const config = JSON.parse(fs.readFileSync(new URL("../data/us-macro-config.json", import.meta.url)));
const ismSeed = JSON.parse(fs.readFileSync(new URL("../data/us-macro-ism-seed.json", import.meta.url)));
const key = "us-macro:latest:v1";
const SAMPLE_ISM_HTML = `
  <table><tr><th>Month</th><th>Services PMI&reg;</th></tr><tr><td>Nov 2026</td><td>55.8</td></tr><tr><td>Oct 2026</td><td>54.5</td></tr></table>
  <table><tr><th>New Orders</th><th>% Higher</th><th>% Same</th><th>% Lower</th><th>Index</th></tr><tr><td>Nov 2026</td><td>33.8</td><td>55.8</td><td>10.4</td><td>61.9</td></tr></table>
  <table><tr><th>Prices</th><th>% Higher</th><th>% Same</th><th>% Lower</th><th>Index</th></tr><tr><td>Nov 2026</td><td>34.3</td><td>62.5</td><td>3.2</td><td>68.5</td></tr></table>
`;
function setup(t, options = {}) {
  const values = new Map(), calls = [];
  const env = { FRED_API_KEY: "test-private-key", MACRO_KV: {
    async get(name) { return values.has(name) ? JSON.parse(values.get(name)) : null; },
    async put(name, value) { values.set(name, value); },
  } };
  t.mock.method(globalThis, "fetch", async input => {
    const url = new URL(input);
    calls.push(url);
    if (url.hostname === "raw.githubusercontent.com") {
      if (url.pathname.endsWith("us-macro-ism-seed.json")) {
        if (options.failAll) return new Response("failed", { status: 500 });
        return Response.json(ismSeed);
      }
      if (options.configFail) return new Response("failed", { status: 400 });
      return Response.json(config);
    }
    if (url.hostname === "www.ismworld.org") {
      if (options.failAll || options.failIsm) return new Response("failed", { status: 500 });
      return new Response(SAMPLE_ISM_HTML, { status: 200, headers: { "Content-Type": "text/html" } });
    }
    const series = url.searchParams.get("series_id");
    if (options.failAll || series === options.failSeries) return Response.json({ error: "test-private-key" }, { status: 400 });
    const retailLevels = {
      RSXFS: options.revisedRetail
        ? [{ date: "2026-11-01", value: "653449" }, { date: "2026-10-01", value: "653010" }, { date: "2026-09-01", value: "650000" }]
        : [{ date: options.older ? "2026-09-01" : "2026-10-01", value: "652150" }, { date: "2026-09-01", value: "650000" }],
      RSMVPD: options.revisedRetail
        ? [{ date: "2026-11-01", value: "130000" }, { date: "2026-10-01", value: "130000" }, { date: "2026-09-01", value: "130000" }]
        : [{ date: options.older ? "2026-09-01" : "2026-10-01", value: "130000" }, { date: "2026-09-01", value: "130000" }],
      RSGASS: options.revisedRetail
        ? [{ date: "2026-11-01", value: "50000" }, { date: "2026-10-01", value: "50000" }, { date: "2026-09-01", value: "50000" }]
        : [{ date: options.older ? "2026-09-01" : "2026-10-01", value: "50000" }, { date: "2026-09-01", value: "50000" }],
      RSBMGESD: options.revisedRetail
        ? [{ date: "2026-11-01", value: "40000" }, { date: "2026-10-01", value: "40000" }, { date: "2026-09-01", value: "40000" }]
        : [{ date: options.older ? "2026-09-01" : "2026-10-01", value: "40000" }, { date: "2026-09-01", value: "40000" }],
    };
    if (retailLevels[series]) {
      return Response.json({ observations: [
        ...(options.missing ? [{ date: "2026-12-01", value: "." }] : []),
        ...retailLevels[series],
      ] });
    }
    const valueMap = {
      PAYEMS: "165", JTSJOL: "7739", UNEMPLOY: "7068", UNRATE: "4.1", CIVPART: "62.5",
      ICSA: "220000", JTSLDL: "1720", AWHAETP: "34.3", A191RL1Q225SBEA: "4.3", GDPNOW: "2.4", PB0000031Q225SBEA: "5.5",
    };
    const value = valueMap[series] ?? (url.searchParams.get("units") === "pc1" ? "2.8" : "0.3");
    return Response.json({ observations: [
      ...(options.missing ? [{ date: "2026-12-01", value: "." }] : []),
      { date: options.older ? "2026-09-01" : "2026-10-01", value },
    ] });
  });
  return { env, values, calls };
}
const reading = (snapshot, id, field = "mom") => snapshot.groups.flatMap(g => g.metrics).find(m => m.id === id).readings.find(r => r.id === field);

test("configuration has three groups, eighteen metrics and twenty-three actual readings", () => {
  validateConfig(config);
  assert.deepEqual(config.groups.map(g => g.id), ["employment", "inflation", "growth"]);
  assert.equal(config.groups.flatMap(g => g.metrics).length, 18);
  assert.equal(config.groups.flatMap(g => g.metrics.flatMap(m => m.readings)).length, 23);
  const byId = id => config.groups.flatMap(g => g.metrics).find(m => m.id === id);
  assert.equal(formatValue(165, byId("nfp").readings[0]), "+16.5 万人");
  assert.equal(formatValue(-0.01, byId("headline-pce").readings[0]), "0.0%");
  assert.equal(formatValue(220000, byId("initial-claims").readings[0]), "22.0 万人");
  assert.equal(formatValue(55.8, byId("ism-services-pmi").readings[0]), "55.8");
  assert.equal(formatValue(4.3, byId("real-gdp").readings[0]), "+4.3%");
  assert.equal(formatValue(2.4, byId("gdpnow").readings[0]), "+2.4%");
  assert.equal(formatValue(5.5, byId("core-gdp").readings[0]), "+5.5%");
  assert.deepEqual(byId("retail-control").subtract, ["RSMVPD", "RSGASS", "RSBMGESD"]);
  const parsed = parseIsmServicesHtml(SAMPLE_ISM_HTML);
  assert.equal(parsed.pmi.get("2026-11-01"), 55.8);
  assert.equal(parsed.new_orders.get("2026-11-01"), 61.9);
  assert.equal(parsed.prices.get("2026-11-01"), 68.5);
});

test("collects monthly change, annual change, weekly claims, JOLTS V/U ratio, Real PCE, Real DPI, Retail Sales Control Group, ISM Services PMI, Real GDP, Core GDP and GDPNow", async t => {
  const { env, calls, values } = setup(t);
  const result = await refresh(env);
  assert.equal(result.status, "healthy");
  assert.equal(result.successfulReadings, 23);
  assert.equal(reading(result, "headline-pce").actual, "+0.3%");
  assert.equal(reading(result, "headline-pce", "yoy").actual, "+2.8%");
  assert.equal(reading(result, "core-pce", "yoy").actual, "+2.8%");
  assert.equal(reading(result, "core-cpi", "yoy").actual, "+2.8%");
  assert.equal(reading(result, "real-pce").actual, "+0.3%");
  assert.equal(reading(result, "real-dpi").actual, "+0.3%");
  assert.equal(reading(result, "retail-control", "mom").actual, "+0.5%");
  assert.equal(reading(result, "ism-services-pmi", "level").actual, "55.8");
  assert.equal(reading(result, "ism-services-new-orders", "level").actual, "61.9");
  assert.equal(reading(result, "ism-services-prices", "level").actual, "68.5");
  assert.equal(reading(result, "ism-services-pmi", "level").history.length, 24);
  assert.equal(reading(result, "real-gdp", "saar").actual, "+4.3%");
  assert.equal(reading(result, "gdpnow", "saar").actual, "+2.4%");
  assert.equal(reading(result, "core-gdp", "saar").actual, "+5.5%");
  assert.equal(reading(result, "nfp", "change").actual, "+16.5 万人");
  assert.equal(reading(result, "jolts", "level").actual, "773.9 万人");
  assert.equal(reading(result, "jolts", "vu-ratio").actual, "1.09 个");
  assert.equal(reading(result, "unemployment", "level").actual, "4.1%");
  assert.equal(reading(result, "participation", "level").actual, "62.5%");
  assert.equal(reading(result, "initial-claims", "level").actual, "22.0 万人");
  assert.equal(calls.filter(url => url.hostname === "api.stlouisfed.org").length, 23);
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "PAYEMS").searchParams.get("units"), "chg");
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "UNRATE").searchParams.get("units"), "lin");
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "ICSA").searchParams.get("limit"), "108");
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "PCEC96").searchParams.get("units"), "pch");
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "DSPIC96").searchParams.get("units"), "pch");
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "RSXFS").searchParams.get("units"), "lin");
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "A191RL1Q225SBEA").searchParams.get("units"), "lin");
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "GDPNOW").searchParams.get("units"), "lin");
  assert.doesNotMatch(values.get(key), /test-private-key|realtime_start|forecast|previous/);
});

test("tracks previous-month revision when new month releases and revises prior print", async t => {
  const options = {};
  const { env } = setup(t, options);
  const first = await refresh(env);
  assert.equal(reading(first, "retail-control", "mom").actual, "+0.5%");
  options.revisedRetail = true;
  const second = await refresh(env);
  const ctrl = reading(second, "retail-control", "mom");
  assert.equal(ctrl.period, "2026-11-01");
  assert.equal(ctrl.actual, "+0.1%");
  assert.equal(ctrl.revision.period, "2026-10-01");
  assert.equal(ctrl.revision.before, 0.5);
  assert.equal(ctrl.revision.after, 0.7);
  assert.equal(ctrl.revision.delta, 0.2);
});

test("missing observations are skipped rather than converted to zero", async t => {
  const { env } = setup(t, { missing: true });
  const result = await refresh(env);
  assert.equal(reading(result, "cpi").actual, "+0.3%");
  assert.equal(reading(result, "cpi").period, "2026-10-01");
});

test("single failed series retains its successful value and sync time while others update", async t => {
  const options = {};
  const { env } = setup(t, options);
  const first = await refresh(env);
  options.failSeries = "CPIAUCSL";
  const second = await refresh(env);
  assert.equal(second.status, "partial");
  assert.equal(second.successfulReadings, 21);
  assert.equal(reading(second, "cpi").actual, reading(first, "cpi").actual);
  assert.equal(reading(second, "cpi").syncedAt, reading(first, "cpi").syncedAt);
  assert.equal(reading(second, "cpi").status, "stale");
  assert.equal(reading(second, "core-pce").status, "ok");
  assert.equal(second.lastCompleteSuccessAt, first.lastCompleteSuccessAt);
});

test("older observations cannot replace a newer data period", async t => {
  const options = {};
  const { env } = setup(t, options);
  await refresh(env);
  options.older = true;
  const result = await refresh(env);
  assert.equal(result.status, "partial");
  assert.equal(reading(result, "cpi").period, "2026-10-01");
  assert.equal(reading(result, "cpi").error, "older_observation");
});

test("total upstream failure preserves successful observations and hides upstream error text", async t => {
  const options = {};
  const { env } = setup(t, options);
  const first = await refresh(env);
  options.failAll = true;
  const result = await refresh(env);
  assert.equal(result.status, "stale");
  assert.equal(result.lastSuccessAt, first.lastSuccessAt);
  assert.equal(reading(result, "nfp", "change").actual, "+16.5 万人");
  assert.equal(reading(result, "ism-services-pmi", "level").actual, "55.8");
  assert.doesNotMatch(JSON.stringify(result), /test-private-key/);
});

test("configuration source failure marks the stored snapshot stale without deleting values", async t => {
  const options = {};
  const { env, values } = setup(t, options);
  await refresh(env);
  options.configFail = true;
  await assert.rejects(refresh(env), /upstream_http_400/);
  const stored = JSON.parse(values.get(key));
  assert.equal(stored.status, "stale");
  assert.equal(reading(stored, "cpi").status, "stale");
  assert.equal(reading(stored, "cpi").actual, "+0.3%");
});

test("public GET is strictly read-only and never triggers FRED collection", async t => {
  const { env, calls } = setup(t);
  // Before first scheduled sync, GET returns 503 awaiting_first_sync without calling upstream.
  const empty = await worker.fetch(new Request("https://macro.example/"), env);
  assert.equal(empty.status, 503);
  assert.equal((await empty.json()).status, "awaiting_first_sync");
  assert.equal(calls.length, 0);

  // Populate KV via scheduled sync, then verify GET & HEAD read KV only.
  await refresh(env);
  const count = calls.length;
  const first = await worker.fetch(new Request("https://macro.example/?fresh=1"), env);
  assert.equal(first.status, 200);
  assert.equal(calls.length, count);
  assert.equal((await first.json()).status, "healthy");
  assert.equal(first.headers.get("Access-Control-Allow-Origin"), "*");
  const head = await worker.fetch(new Request("https://macro.example/", { method: "HEAD" }), env);
  assert.equal(await head.text(), "");
});

test("missing configuration never leaks credentials or calls an upstream", async t => {
  const { env, calls } = setup(t);
  delete env.FRED_API_KEY;
  const result = await worker.fetch(new Request("https://macro.example/"), env);
  assert.equal(result.status, 503);
  assert.equal((await result.json()).status, "awaiting_configuration");
  assert.equal(calls.length, 0);
  assert.equal((await worker.fetch(new Request("https://macro.example/", { method: "POST" }), env)).status, 405);
  assert.equal((await worker.fetch(new Request("https://macro.example/", { method: "OPTIONS" }), env)).status, 204);
});

test("scheduled event collects with no browser visit; overdue invocations remain visible", async t => {
  const { env, values, calls } = setup(t);
  await worker.scheduled({}, env, {});
  assert.ok(values.has(key));
  assert.equal(calls.length, 26);
  const snapshot = JSON.parse(values.get(key));
  snapshot.nextSyncAt = "2000-01-01T00:00:00Z";
  values.set(key, JSON.stringify(snapshot));
  const result = await worker.fetch(new Request("https://macro.example/health"), env);
  const body = await result.json();
  assert.equal(body.status, "stale");
  assert.equal(body.error, "sync_overdue");
});

test("next planned synchronization supports dual daily hours and skips UTC weekends", () => {
  assert.equal(nextSyncAt("2026-12-19T15:32:00Z", config.schedule), "2026-12-21T15:32:00.000Z");
  assert.equal(nextSyncAt("2026-12-18T15:32:00Z", config.schedule), "2026-12-18T22:32:00.000Z");
  assert.equal(nextSyncAt("2026-12-18T22:32:00Z", config.schedule), "2026-12-21T15:32:00.000Z");
  assert.equal(nextSyncAt("2026-12-15T15:31:00Z", config.schedule), "2026-12-15T15:32:00.000Z");
  assert.equal(nextSyncAt("2026-12-15T15:32:00Z", config.schedule), "2026-12-15T22:32:00.000Z");
  assert.equal(config.schedule.cron, "32 15,22 * * 2-6");
});

test("collects chronological history and GET never triggers refresh even on legacy snapshotVersion", async t => {
  const { env, values, calls } = setup(t);
  const first = await refresh(env);
  const cpi = reading(first, "cpi");
  assert.equal(Array.isArray(cpi.history), true);
  assert.equal(cpi.history.length, 1);
  assert.deepEqual(cpi.history[0], { period: "2026-10-01", value: 0.3, actual: "+0.3%" });
  assert.equal(calls.find(url => url.searchParams.get("series_id") === "CPIAUCSL").searchParams.get("limit"), "28");

  // Simulate an older KV snapshot version: GET must still read KV only without launching a refresh.
  const legacy = JSON.parse(values.get(key));
  delete legacy.snapshotVersion;
  values.set(key, JSON.stringify(legacy));
  const before = calls.length;
  const resp = await worker.fetch(new Request("https://macro.example/"), env);
  assert.equal(resp.status, 200);
  assert.equal(calls.length, before);
});

test("global subrequest budget caps retries at 45 and ISM login redirect is classified", async t => {
  const values = new Map(), calls = [];
  const env = { FRED_API_KEY: "test-private-key", MACRO_KV: {
    async get(name) { return values.has(name) ? JSON.parse(values.get(name)) : null; },
    async put(name, value) { values.set(name, value); },
  } };
  t.mock.method(globalThis, "fetch", async input => {
    const url = new URL(input);
    calls.push(url);
    if (url.hostname === "raw.githubusercontent.com") {
      if (url.pathname.endsWith("us-macro-ism-seed.json")) return Response.json(ismSeed);
      return Response.json(config);
    }
    if (url.hostname === "www.ismworld.org") {
      return new Response("", { status: 302, headers: { Location: "https://ecommerce.ismworld.org/SSO/Login.aspx" } });
    }
    return new Response("CF 520", { status: 520 });
  });
  await refresh(env);
  assert.ok(calls.length <= 45, `Expected <= 45 subrequests, got ${calls.length}`);
  const check = JSON.parse(values.get("us-macro:check:v1"));
  assert.ok(check.subrequestsUsed <= 45);
  assert.equal(check.errorCounts.upstream_http_520 > 0, true);
});

