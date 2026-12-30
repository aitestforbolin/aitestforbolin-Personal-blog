// 用途：验证合并瘦身后的 macro-calendar.js（美国事件过滤、上海日期判断、代理请求、预期/前值展示、stale 兜底与刷新行为）。
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import test from "node:test";
import vm from "node:vm";
import fs from "node:fs";

const require = createRequire(import.meta.url);
const model = require("../site/macro-calendar.js");
const events = [
  { id: "retail", country: "US", scheduledAt: "2026-09-16T20:30:00+08:00" },
  { id: "fomc", country: "US", scheduledAt: "2026-09-17T02:00:00+08:00" },
  { id: "ism", country: "US", scheduledAt: "2026-09-18T22:00:00+08:00" },
  { id: "eur", country: "EU", scheduledAt: "2026-09-16T20:30:00+08:00" },
];

test("calendar filters to U.S.-only events within window and sorts by Shanghai time", () => {
  const visible = model.visibleEvents(events, { today: "2026-09-16", lookbackDays: 2, horizonDays: 7 });
  assert.deepEqual(visible.map((event) => event.id), ["retail", "fomc", "ism"]);
});

test("calendar envelope normalizes status, generatedAt, and events", () => {
  assert.deepEqual(
    model.normalizePayload({ status: "healthy", generatedAt: "2026-09-16T10:00:00Z", events }),
    { status: "healthy", generatedAt: "2026-09-16T10:00:00Z", events }
  );
});

test("today status uses the Shanghai calendar day", () => {
  const today = "2026-09-16";
  assert.equal(model.dayDistance(events[0], today), 0);
  assert.equal(model.dayDistance(events[1], today), 1);
});

function mountCalendar({ configured = true, fail = false, payloadOverrides = {} } = {}) {
  const node = () => ({
    children: [],
    dataset: {},
    textContent: "",
    _html: "",
    get innerHTML() { return this._html || this.textContent; },
    set innerHTML(value) { this._html = value; if (!value) this.children = []; },
    append(...children) { this.children.push(...children); },
    setAttribute() {},
  });
  const eventList = node();
  const status = node();
  const listeners = {};
  const requests = [];
  const document = {
    hidden: false,
    querySelector(selector) {
      if (selector === "[data-calendar-events]") return eventList;
      if (selector === "[data-calendar-status]") return status;
      return null;
    },
    createElement: node,
    addEventListener(name, handler) { listeners[name] = handler; },
  };
  let interval;
  class Clock extends Date {
    constructor(...args) { super(...(args.length ? args : ["2026-10-10T06:00:00Z"])); }
    static now() { return Date.parse("2026-10-10T06:00:00Z"); }
  }
  const payload = {
    schemaVersion: 2,
    status: "healthy",
    generatedAt: "2026-10-10T05:00:00Z",
    events: [
      {
        id: "claims",
        country: "US",
        scheduledAt: "2026-10-08T20:30:00+08:00",
        title: "初请失业金",
        source: "Forex Factory",
        sourceUrl: "https://www.forexfactory.com/calendar",
        metrics: [{ label: "初请", forecast: "200K", previous: "197K" }],
      },
    ],
    ...payloadOverrides,
  };
  let source = fs.readFileSync(new URL("../site/macro-calendar.js", import.meta.url), "utf8");
  const targetUrl = configured ? "data/us-macro-calendar.json" : "";
  source = source.replace(
    /const MACRO_CALENDAR_DATA_URL = "[^"]*";/,
    `const MACRO_CALENDAR_DATA_URL = "${targetUrl}";`
  );
  vm.runInNewContext(source, {
    globalThis: {},
    document,
    Date: Clock,
    Intl,
    Promise,
    setInterval(fn, ms) { interval = { fn, ms }; },
    async fetch(url, options) {
      requests.push({ url, options });
      return { ok: !fail, status: fail ? 502 : 200, async json() { return payload; } };
    },
  });
  return { eventList, status, listeners, requests, document, get interval() { return interval; } };
}

test("static calendar snapshot shows Forecast/Previous without Actual and fetches once on load", async () => {
  const app = mountCalendar();
  await new Promise(setImmediate);
  assert.equal(app.status.dataset.state, "notice");
  const html = JSON.stringify(app.eventList.children);
  assert.doesNotMatch(html, /实际值待补全|macro-result-actual|<span>实际<\/span>/);
  assert.match(html, /200K/);
  assert.match(html, /197K/);
  assert.match(html, /macro-metric-columns-3/);
  assert.equal(app.requests.length, 1);
  assert.equal(app.requests[0].url, "data/us-macro-calendar.json");
  assert.equal(app.requests[0].options, undefined);
  assert.equal(app.interval, undefined);
  assert.equal(app.listeners.visibilitychange, undefined);
});

test("stale fallback displays warning notice while still rendering events", async () => {
  const app = mountCalendar({ payloadOverrides: { status: "stale" } });
  await new Promise(setImmediate);
  assert.equal(app.status.dataset.state, "warning");
  assert.match(app.status.textContent, /备用缓存/);
  assert.match(JSON.stringify(app.eventList.children), /200K/);
});

test("unconfigured data source gives a clear notice without fetching", async () => {
  const app = mountCalendar({ configured: false });
  await new Promise(setImmediate);
  assert.equal(app.requests.length, 0);
  assert.equal(app.status.textContent, "日历数据源尚未配置。");
});

test("upstream 502 displays an availability warning", async () => {
  const app = mountCalendar({ fail: true });
  await new Promise(setImmediate);
  assert.equal(app.status.dataset.state, "warning");
  assert.equal(app.status.textContent, "日历暂时不可用，请稍后重试。");
});
