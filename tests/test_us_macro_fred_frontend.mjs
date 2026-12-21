// 用途：验证两块九项实际值展示、历史数据标记和失败保留。
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import vm from "node:vm";

const config = JSON.parse(fs.readFileSync(new URL("../data/us-macro-config.json", import.meta.url)));
const history = JSON.parse(fs.readFileSync(new URL("../data/us-macro-dashboard.json", import.meta.url)));
const source = fs.readFileSync(new URL("../us-macro/us-macro.js", import.meta.url), "utf8");
function mount({ page = false, fail = false, status = "healthy" } = {}) {
  const grid = { innerHTML: "" }, updated = { textContent: "" }, quality = { textContent: "" }, listeners = {}, intervals = [], calls = [];
  const root = { querySelector(selector) { return selector === "[data-us-macro-updated]" ? updated : selector === "[data-us-macro-quality]" ? quality : grid; } };
  const document = { hidden: false, querySelector(selector) { return selector === (page ? "[data-us-macro-page]" : "[data-us-macro-home]") ? root : null; }, addEventListener(name, handler) { listeners[name] = handler; } };
  const result = { schemaVersion: 3, status, lastSuccessAt: "2026-12-15T08:17:00Z", groups: config.groups.map(group => ({ ...group, metrics: group.metrics.map(metric => ({ ...metric, readings: metric.readings.map(reading => ({ ...reading, actual: metric.id === "nfp" ? "+16.5 万人" : reading.id === "yoy" ? "+2.8%" : "+0.3%", period: "2026-10-01", status: "ok" })) })) })) };
  const controls = { fail };
  vm.runInNewContext(source, { document, Intl, Date, AbortSignal, setInterval(fn, ms) { intervals.push({ fn, ms }); }, async fetch(url) {
    calls.push(url);
    if (url.endsWith("us-macro-config.json")) return { ok: true, json: async () => config };
    if (url.endsWith("us-macro-dashboard.json")) return { ok: true, json: async () => history };
    if (controls.fail) throw new Error("unavailable");
    return { ok: true, json: async () => result };
  } });
  return { grid, updated, quality, listeners, intervals, calls, controls, document };
}

test("home shows two groups, fifteen metrics, eighteen actual values and both PCE rates", async () => {
  const app = mount();
  await new Promise(setImmediate);
  assert.equal((app.grid.innerHTML.match(/<article /g) || []).length, 2);
  assert.equal((app.grid.innerHTML.match(/<dt>/g) || []).length, 15);
  assert.equal((app.grid.innerHTML.match(/<strong>/g) || []).length, 18);
  assert.match(app.grid.innerHTML, /核心 PCE Price Index/);
  assert.match(app.grid.innerHTML, /职位空缺数（JOLTS）/);
  assert.match(app.grid.innerHTML, /每周初请失业金/);
  assert.match(app.grid.innerHTML, /同比/);
  assert.match(app.grid.innerHTML, /2026年10月/);
  assert.match(app.grid.innerHTML, /\+16.5 万人/);
  assert.doesNotMatch(app.grid.innerHTML, /预期|前值|经济增长|零售|GDP|ISM|趋势/);
  assert.match(app.updated.textContent, /FRED · 周一至周五23:32同步/);
});

test("detail page uses the same scope and only reads existing history when the Worker is unavailable", async () => {
  const app = mount({ page: true, fail: true });
  await new Promise(setImmediate);
  assert.match(app.updated.textContent, /历史数据 · 自动更新待接通/);
  assert.match(app.grid.innerHTML, /\+16.5 万人/);
  assert.equal((app.grid.innerHTML.match(/<dt>/g) || []).length, 15);
  assert.match(app.grid.innerHTML, /1\. 需求（量）/);
  assert.match(app.grid.innerHTML, /2\. 供给（盘子）/);
  assert.match(app.grid.innerHTML, /3\. 价格（价）/);
  assert.match(app.grid.innerHTML, /4\. 失速警报（底线）/);
  assert.match(app.quality.textContent, /历史实际值/);
  assert.ok(app.calls.includes("../data/us-macro-config.json"));
  assert.doesNotMatch(app.grid.innerHTML, /公布|预期|前值/);
});

test("after a live fetch, temporary failure retains FRED values and marks a delay", async () => {
  const app = mount();
  await new Promise(setImmediate);
  const original = app.grid.innerHTML;
  app.controls.fail = true;
  app.intervals[0].fn();
  await new Promise(setImmediate);
  assert.equal(app.grid.innerHTML, original);
  assert.match(app.updated.textContent, /同步延迟/);
  assert.ok(!app.calls.some(url => url.endsWith("us-macro-dashboard.json")));
  app.document.hidden = true;
  const count = app.calls.length;
  app.intervals[0].fn();
  app.listeners.visibilitychange();
  assert.equal(app.calls.length, count);
});

test("home links each metric to detail anchor and detail page renders 15 interactive SVG charts with FRED links", async () => {
  const home = mount();
  await new Promise(setImmediate);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-core-cpi"/);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-initial-claims"/);

  const grid = { innerHTML: "" }, updated = { textContent: "" }, quality = { textContent: "" };
  const root = { querySelector(selector) { return selector === "[data-us-macro-updated]" ? updated : selector === "[data-us-macro-quality]" ? quality : grid; } };
  const document = { hidden: false, querySelector(selector) { return selector === "[data-us-macro-page]" ? root : null; }, addEventListener() {} };
  const sampleHistory = [
    { period: "2026-07-01", value: 0.2, actual: "+0.2%" },
    { period: "2026-08-01", value: -0.1, actual: "-0.1%" },
    { period: "2026-09-01", value: 0.3, actual: "+0.3%" },
    { period: "2026-10-17", value: 0.4, actual: "+0.4%" },
  ];
  const liveWithHistory = {
    schemaVersion: 3, status: "healthy", lastSuccessAt: "2026-12-15T08:17:00Z",
    groups: config.groups.map(group => ({ ...group, metrics: group.metrics.map(metric => ({
      ...metric, sourceUrl: `https://fred.stlouisfed.org/series/${metric.seriesId}`,
      readings: metric.readings.map(reading => ({ ...reading, actual: "+0.4%", period: "2026-10-17", status: "ok", history: sampleHistory })),
    })) })),
  };
  vm.runInNewContext(source, { document, Intl, Date, AbortSignal, setInterval() {}, async fetch(url) {
    if (url.endsWith("us-macro-config.json")) return { ok: true, json: async () => config };
    return { ok: true, json: async () => liveWithHistory };
  } });
  await new Promise(setImmediate);
  assert.equal((grid.innerHTML.match(/<svg class="us-macro-svg"/g) || []).length, 15);
  assert.match(grid.innerHTML, /data-macro-range="6"/);
  assert.match(grid.innerHTML, /data-macro-range="12"/);
  assert.match(grid.innerHTML, /data-macro-range="24"/);
  assert.match(grid.innerHTML, /https:\/\/fred\.stlouisfed\.org\/series\/JTSJOL/);
  assert.match(grid.innerHTML, /https:\/\/fred\.stlouisfed\.org\/series\/ICSA/);
  assert.match(grid.innerHTML, /2026年10月17日/);
  assert.match(grid.innerHTML, /data-macro-reading="yoy"/);
});

