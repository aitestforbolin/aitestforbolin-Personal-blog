// 用途：验证美国宏观核心数据首页与明细页展示、静态快照读取与失败保留。
import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import vm from "node:vm";

const config = JSON.parse(fs.readFileSync(new URL("../data/us-macro-config.json", import.meta.url)));
const source = fs.readFileSync(new URL("../us-macro/us-macro.js", import.meta.url), "utf8");
function mount({ page = false, fail = false, status = "healthy" } = {}) {
  const grid = { innerHTML: "" }, updated = { textContent: "" }, quality = { textContent: "" }, listeners = {}, intervals = [], calls = [];
  const root = { querySelector(selector) { return selector === "[data-us-macro-updated]" ? updated : selector === "[data-us-macro-quality]" ? quality : grid; } };
  const document = { hidden: false, querySelector(selector) { return selector === (page ? "[data-us-macro-page]" : "[data-us-macro-home]") ? root : null; }, addEventListener(name, handler) { listeners[name] = handler; } };
  const result = { schemaVersion: 3, status, lastSuccessAt: "2026-12-15T08:17:00Z", groups: config.groups.map(group => ({ ...group, metrics: group.metrics.map(metric => ({ ...metric, ...(metric.source === "ISM" ? { manualMeta: { updatedAt: "2026-12-24", nextUpdateAt: "2027-01-06" } } : {}), readings: metric.readings.map(reading => ({ ...reading, actual: metric.id === "nfp" ? "+16.5 万人" : reading.id === "yoy" ? "+2.8%" : "+0.3%", period: "2026-10-01", status: "ok" })) })) })) };
  const controls = { fail };
  vm.runInNewContext(source, { document, Intl, Date, AbortSignal, setInterval(fn, ms) { intervals.push({ fn, ms }); }, async fetch(url) {
    calls.push(url);
    if (url.endsWith("us-macro-config.json")) return { ok: true, json: async () => config };
    if (controls.fail) throw new Error("unavailable");
    return { ok: true, json: async () => result };
  } });
  return { grid, updated, quality, listeners, intervals, calls, controls, document };
}

test("home shows three groups, nine flagship metrics and eleven actual values", async () => {
  const app = mount();
  await new Promise(setImmediate);
  assert.equal((app.grid.innerHTML.match(/<article /g) || []).length, 3);
  assert.equal((app.grid.innerHTML.match(/<dt>/g) || []).length, 9);
  assert.equal((app.grid.innerHTML.match(/<strong>/g) || []).length, 11);
  assert.match(app.grid.innerHTML, /核心 PCE/);
  assert.match(app.grid.innerHTML, /核心 CPI/);
  assert.match(app.grid.innerHTML, /实际消费 \(Real PCE\)/);
  assert.match(app.grid.innerHTML, /每周初请失业金/);
  assert.match(app.grid.innerHTML, /非农新增/);
  assert.match(app.grid.innerHTML, /失业率/);
  assert.match(app.grid.innerHTML, /零售销售控制组/);
  assert.match(app.grid.innerHTML, /ISM 服务业 PMI/);
  assert.match(app.grid.innerHTML, /实际 GDP/);
  assert.match(app.grid.innerHTML, /GDPNow 实时预测/);
  assert.match(app.grid.innerHTML, /新订单/);
  assert.match(app.grid.innerHTML, /当前数据 2026-12-24 更新，下次手动更新：2027-01-06/);
  assert.doesNotMatch(app.grid.innerHTML, /劳动力总人数|实际裁员数|平均每周工时/);
  assert.match(app.grid.innerHTML, /同比/);
  assert.match(app.grid.innerHTML, /2026年10月/);
  assert.match(app.grid.innerHTML, /\+16.5 万人/);
  assert.doesNotMatch(app.grid.innerHTML, /预期|前值|经济增长|趋势/);
  assert.match(app.updated.textContent, /FRED & ISM · 手动触发刷新/);
});

test("home manual refresh button dispatches POST and shows remaining quota or rate-limit message", async () => {
  const grid = { innerHTML: "" }, updated = { textContent: "" }, quality = { textContent: "" };
  let clickHandler = null;
  const triggerBtn = {
    textContent: "手动刷新",
    disabled: false,
    addEventListener(name, fn) { if (name === "click") clickHandler = fn; },
  };
  const triggerNote = { textContent: "", hidden: true, isError: false, classList: { toggle(cls, flag) { if (cls === "is-error") triggerNote.isError = flag; } } };
  const root = {
    querySelector(selector) {
      if (selector === "[data-us-macro-updated]") return updated;
      if (selector === "[data-us-macro-quality]") return quality;
      if (selector === "[data-us-macro-trigger]") return triggerBtn;
      if (selector === "[data-us-macro-trigger-status]") return triggerNote;
      return grid;
    },
  };
  const document = { hidden: false, querySelector(selector) { return selector === "[data-us-macro-home]" ? root : null; }, addEventListener() {} };
  const result = { schemaVersion: 3, status: "healthy", lastSuccessAt: "2026-12-25T22:33:00Z", groups: config.groups.map(g => ({ ...g, metrics: g.metrics.map(m => ({ ...m, readings: m.readings.map(r => ({ ...r, actual: "+0.3%", period: "2026-11-01", status: "ok" })) })) })) };
  let triggerCount = 0;
  vm.runInNewContext(source, { document, Intl, Date, AbortSignal, setInterval() {}, async fetch(url, opts) {
    if (url.endsWith("us-macro-config.json")) return { ok: true, json: async () => config };
    if (url === config.triggerUrl && opts?.method === "POST") {
      triggerCount += 1;
      if (triggerCount === 1) return { ok: true, json: async () => ({ ok: true, count: 1, limit: 10, remaining: 9 }) };
      return { ok: false, status: 429, json: async () => ({ ok: false, message: "今日手动刷新已达上限（10/10）。" }) };
    }
    return { ok: true, json: async () => result };
  } });
  await new Promise(setImmediate);
  assert.ok(clickHandler);
  await clickHandler();
  assert.equal(triggerNote.hidden, false);
  assert.equal(triggerNote.isError, false);
  assert.match(triggerNote.textContent, /已触发，约 1–2 分钟后刷新页面生效（今日剩余 9\/10）/);
  await clickHandler();
  assert.equal(triggerNote.isError, true);
  assert.match(triggerNote.textContent, /今日手动刷新已达上限（10\/10）/);
});

test("detail page renders 10 chart cards from static snapshot and reports unavailable cleanly on initial failure", async () => {
  const okApp = mount({ page: true });
  await new Promise(setImmediate);
  assert.match(okApp.grid.innerHTML, /\+16.5 万人/);
  assert.equal((okApp.grid.innerHTML.match(/<dt>/g) || []).length, 10);
  assert.match(okApp.grid.innerHTML, /class="us-macro-signal-strip"/);
  assert.match(okApp.grid.innerHTML, /全部 \(10\)/);
  assert.match(okApp.grid.innerHTML, /就业 \(4\)/);
  assert.match(okApp.grid.innerHTML, /通胀 \(2\)/);
  assert.match(okApp.grid.innerHTML, /增长 \(4\)/);
  assert.match(okApp.grid.innerHTML, /展开标尺/);
  assert.match(okApp.grid.innerHTML, /失业率 × 劳动参与率/);
  assert.match(okApp.grid.innerHTML, /PCE（核心 \/ 总体）/);
  assert.match(okApp.grid.innerHTML, /CPI（核心 \/ 总体）/);
  assert.match(okApp.grid.innerHTML, /真实消费 × 真实收入/);
  assert.match(okApp.grid.innerHTML, /ISM 服务业 PMI/);
  assert.match(okApp.grid.innerHTML, /实际 GDP × GDPNow 预测/);
  assert.ok(okApp.grid.innerHTML.indexOf('id="macro-employment"') < okApp.grid.innerHTML.indexOf('id="macro-inflation"'));
  assert.ok(okApp.grid.innerHTML.indexOf('id="macro-inflation"') < okApp.grid.innerHTML.indexOf('id="macro-growth"'));
  assert.ok(okApp.calls.includes("../data/us-macro-config.json"));
  assert.ok(okApp.calls.includes("../data/us-macro-snapshot.json"));
  assert.doesNotMatch(okApp.grid.innerHTML, /公布|预期|劳动力总人数|实际裁员数|平均每周工时/);

  const failApp = mount({ page: true, fail: true });
  await new Promise(setImmediate);
  assert.match(failApp.updated.textContent, /宏观数据暂时无法载入/);
  assert.ok(!failApp.calls.some(url => url.endsWith("us-macro-dashboard.json")));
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

test("home links each metric to detail anchor and detail page renders 12 unified interactive SVG charts with collapsible guides", async () => {
  const home = mount();
  await new Promise(setImmediate);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-core-cpi"/);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-initial-claims"/);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-real-pce"/);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-retail-control"/);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-ism-services-pmi"/);
  assert.match(home.grid.innerHTML, /href="us-macro\/#metric-real-gdp"/);

  let clickHandler = null;
  const grid = { innerHTML: "" };
  const updated = { textContent: "" }, quality = { textContent: "" };
  const root = { querySelector(selector) { return selector === "[data-us-macro-updated]" ? updated : selector === "[data-us-macro-quality]" ? quality : grid; }, addEventListener(name, fn) { if (name === "click") clickHandler = fn; } };
  const document = { hidden: false, querySelector(selector) { return selector === "[data-us-macro-page]" ? root : null; }, addEventListener() {} };
  const sampleHistory = [
    { period: "2026-05-01", value: 0.3, actual: "+0.3%" },
    { period: "2026-06-01", value: 0.3, actual: "+0.3%" },
    { period: "2026-07-01", value: 0.3, actual: "+0.3%" },
    { period: "2026-08-01", value: 0.3, actual: "+0.3%" },
    { period: "2026-09-01", value: 0.3, actual: "+0.3%" },
    { period: "2026-10-17", value: 0.3, actual: "+0.3%" },
  ];
  const gdpHistory = [
    { period: "2026-01-01", value: 2.5, actual: "+2.5%" },
    { period: "2026-04-01", value: 2.2, actual: "+2.2%" },
    { period: "2026-07-01", value: 4.3, actual: "+4.3%" },
  ];
  const gdpNowHistory = [
    { period: "2026-10-01", value: 2.4, actual: "+2.4%" },
  ];
  const liveWithHistory = {
    schemaVersion: 3, status: "healthy", lastSuccessAt: "2026-12-15T08:17:00Z",
    groups: config.groups.map(group => ({ ...group, metrics: group.metrics.map(metric => ({
      ...metric,
      source: metric.source || "FRED",
      sourceUrl: metric.source === "ISM" ? "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/" : `https://fred.stlouisfed.org/series/${metric.seriesId}`,
      readings: metric.readings.map(reading => ({
        ...reading,
        actual: metric.id === "real-gdp" ? "+4.3%" : metric.id === "gdpnow" ? "+2.4%" : metric.source === "ISM" ? "55.8" : "+0.3%",
        period: metric.id === "real-gdp" ? "2026-07-01" : metric.id === "gdpnow" ? "2026-10-01" : "2026-10-17",
        status: "ok",
        history: metric.id === "real-gdp" ? gdpHistory : metric.id === "gdpnow" ? gdpNowHistory : sampleHistory,
        ...(metric.id === "retail-control" ? { revision: { period: "2026-09-01", before: 0.1, after: 0.3, delta: 0.2 } } : {}),
      })),
    })) })),
  };
  vm.runInNewContext(source, { document, Intl, Date, AbortSignal, setInterval() {}, async fetch(url) {
    if (url.endsWith("us-macro-config.json")) return { ok: true, json: async () => config };
    return { ok: true, json: async () => liveWithHistory };
  } });
  await new Promise(setImmediate);
  assert.equal((grid.innerHTML.match(/<svg class="us-macro-svg"/g) || []).length, 10);
  assert.match(grid.innerHTML, /class="us-macro-guide-body" hidden/);
  assert.match(grid.innerHTML, /class="us-macro-status-pill /);
  assert.match(grid.innerHTML, /is-dual-left/);
  assert.match(grid.innerHTML, /is-dual-right/);
  assert.match(grid.innerHTML, /双线方向对照/);
  assert.match(grid.innerHTML, /2019常态 ~720万/);
  assert.match(grid.innerHTML, /2022巅峰 ~1,220万/);
  assert.match(grid.innerHTML, /正常 20-24万/);
  assert.match(grid.innerHTML, /警戒 25-30万/);
  assert.match(grid.innerHTML, /us-macro-line is-primary/);
  assert.match(grid.innerHTML, /us-macro-line is-forecast/);
  assert.match(grid.innerHTML, /健康温和 \+0\.2%~\+0\.4%/);
  assert.match(grid.innerHTML, /≥\+0\.6% 偏热警报/);
  assert.match(grid.innerHTML, /≤0\.0% 疲软\/熄火/);
  assert.match(grid.innerHTML, /3M均值 \+0\.3%/);
  assert.match(grid.innerHTML, /上月修正 <b>26\/09 \+0\.1% → \+0\.3% \(\+0\.2pp\)<\/b>/);
  assert.match(grid.innerHTML, /稳健偏强 55–57/);
  assert.match(grid.innerHTML, /≥58 过热/);
  assert.match(grid.innerHTML, /50 荣枯线/);
  assert.match(grid.innerHTML, /&lt;49 明确收缩/);
  assert.match(grid.innerHTML, /data-macro-reading="prices" data-metric-id="ism-services-pmi"/);
  assert.match(grid.innerHTML, /ISM 官网 ↗/);
  assert.match(grid.innerHTML, /温和健康 1\.9%–2\.6%/);
  assert.match(grid.innerHTML, /&gt; 3\.2% 明显偏热/);
  assert.match(grid.innerHTML, /&lt;0\.0% 经济萎缩/);
  assert.match(grid.innerHTML, /2026年Q3/);
  assert.match(grid.innerHTML, /2026年Q4/);
  assert.match(grid.innerHTML, /26Q4 预测/);
  assert.match(grid.innerHTML, /近3M年化 <b>\+3\.7%<\/b>/);
  assert.match(grid.innerHTML, /近6M年化 <b>\+3\.7%<\/b>/);
  assert.match(grid.innerHTML, /占核心 PCE 约 65%/);
  assert.match(grid.innerHTML, /data-macro-reading="vu-ratio"/);
  assert.match(grid.innerHTML, /data-macro-reading="core:yoy"/);
  assert.match(grid.innerHTML, /data-macro-reading="real-pce"/);
  assert.match(grid.innerHTML, /data-macro-reading="real-dpi"/);
  assert.match(grid.innerHTML, /data-macro-range="6"/);
  assert.match(grid.innerHTML, /data-macro-range="12"/);
  assert.match(grid.innerHTML, /data-macro-range="24"/);
  assert.match(grid.innerHTML, /https:\/\/fred\.stlouisfed\.org\/series\/PCEC96/);
  assert.match(grid.innerHTML, /https:\/\/fred\.stlouisfed\.org\/series\/DSPIC96/);
  assert.match(grid.innerHTML, /https:\/\/fred\.stlouisfed\.org\/series\/RSXFS/);
  assert.match(grid.innerHTML, /https:\/\/fred\.stlouisfed\.org\/series\/A191RL1Q225SBEA/);
  assert.match(grid.innerHTML, /https:\/\/fred\.stlouisfed\.org\/series\/GDPNOW/);
  assert.match(grid.innerHTML, /2026年10月17日/);
  assert.match(grid.innerHTML, /data-macro-reading="core:yoy"/);

  // 交互校验：切换到 ISM 价格支付 Tab、过滤增长板块（3 张卡）与全局展开标尺
  assert.ok(clickHandler);
  clickHandler({ target: { closest: (sel) => sel === "[data-macro-reading]" ? { getAttribute: (k) => k === "data-macro-reading" ? "prices" : "ism-services-pmi" } : null } });
  assert.match(grid.innerHTML, /常态温和 55–60/);
  assert.match(grid.innerHTML, /65 成本飙升/);
  assert.match(grid.innerHTML, /70 高压警报/);
  clickHandler({ target: { closest: (sel) => sel === "[data-macro-section]" ? { getAttribute: () => "growth" } : null } });
  assert.equal((grid.innerHTML.match(/<svg class="us-macro-svg"/g) || []).length, 4);
  clickHandler({ target: { closest: (sel) => sel === "[data-macro-toggle-guides]" ? { getAttribute: () => "" } : null } });
  assert.doesNotMatch(grid.innerHTML, /class="us-macro-guide-body" hidden/);
  assert.match(grid.innerHTML, /收起标尺/);
});

test("nfp dynamically computes 3-month and 12-month averages and shows historical benchmark bands", async () => {
  const nfpHistory = Array.from({ length: 12 }, (_, idx) => {
    const val = idx < 9 ? 10 : 20; // 12M avg = (90+60)/12 = 12.5; 3M avg = 60/3 = 20.0
    const month = String(idx + 1).padStart(2, "0");
    return { period: `2026-${month}-01`, value: val, actual: `+${val.toFixed(1)} 万人` };
  });
  const live = {
    schemaVersion: 3, status: "healthy", lastSuccessAt: "2026-12-15T08:17:00Z",
    groups: config.groups.map(group => ({ ...group, metrics: group.metrics.map(metric => ({
      ...metric, sourceUrl: `https://fred.stlouisfed.org/series/${metric.seriesId}`,
      readings: metric.readings.map(reading => ({
        ...reading, actual: metric.id === "nfp" ? "+20.0 万人" : "+0.3%", period: "2026-12-01", status: "ok",
        history: metric.id === "nfp" ? nfpHistory : [],
      })),
    })) })),
  };
  for (const page of [false, true]) {
    const grid = { innerHTML: "" }, updated = { textContent: "" }, quality = { textContent: "" };
    const root = { querySelector(selector) { return selector === "[data-us-macro-updated]" ? updated : selector === "[data-us-macro-quality]" ? quality : grid; } };
    const document = { hidden: false, querySelector(selector) { return selector === (page ? "[data-us-macro-page]" : "[data-us-macro-home]") ? root : null; }, addEventListener() {} };
    vm.runInNewContext(source, { document, Intl, Date, AbortSignal, setInterval() {}, async fetch(url) {
      if (url.endsWith("us-macro-config.json")) return { ok: true, json: async () => config };
      return { ok: true, json: async () => live };
    } });
    await new Promise(setImmediate);
    assert.match(grid.innerHTML, /\+20\.0 万人/);
    assert.match(grid.innerHTML, /\+12\.5 万人/);
    if (page) {
      assert.match(grid.innerHTML, /3M均 <b>\+20\.0 万人<\/b>/);
      assert.match(grid.innerHTML, /12M均 <b>\+12\.5 万人<\/b>/);
      assert.match(grid.innerHTML, /正常增速 15–20 万人\/月/);
      assert.match(grid.innerHTML, /过热增速 25–30 万人\/月/);
      assert.match(grid.innerHTML, /us-macro-band-normal/);
      assert.match(grid.innerHTML, /us-macro-band-hot/);
      assert.match(grid.innerHTML, /12M均值 \+12\.5 万人/);
    }
  }
});

test("employment, inflation and growth render 4+2+4 layout with core-only inflation headlines and Real PCE line chart", async () => {
  const grid = { innerHTML: "" }, updated = { textContent: "" }, quality = { textContent: "" };
  const root = { querySelector(selector) { return selector === "[data-us-macro-updated]" ? updated : selector === "[data-us-macro-quality]" ? quality : grid; } };
  const document = { hidden: false, querySelector(selector) { return selector === "[data-us-macro-page]" ? root : null; }, addEventListener() {} };
  const pceHistory = [
    { period: "2026-08-01", value: 0.2, actual: "+0.2%" },
    { period: "2026-09-01", value: -0.1, actual: "-0.1%" },
    { period: "2026-10-01", value: 0.3, actual: "+0.3%" },
  ];
  const live = {
    schemaVersion: 3, status: "healthy", lastSuccessAt: "2026-12-15T08:17:00Z",
    groups: config.groups.map(group => ({ ...group, metrics: [
      ...group.metrics.map(metric => ({
        ...metric, sourceUrl: `https://fred.stlouisfed.org/series/${metric.seriesId}`,
        readings: metric.readings.map(reading => ({
          ...reading, actual: "+0.3%", period: "2026-10-01", status: "ok",
          history: metric.id === "real-pce" || metric.id === "real-dpi" ? pceHistory : [],
        })),
      })),
      ...(group.id === "employment" ? [{ id: "earnings", title: "平均时薪", seriesId: "CES0500000003", readings: [{ id: "yoy", label: "同比", actual: "+3.0%", period: "2026-10-01", status: "ok", history: [] }] }] : []),
    ] })),
  };
  vm.runInNewContext(source, { document, Intl, Date, AbortSignal, setInterval() {}, async fetch(url) {
    if (url.endsWith("us-macro-config.json")) return { ok: true, json: async () => config };
    return { ok: true, json: async () => live };
  } });
  await new Promise(setImmediate);
  // Employment 2x2 order and earnings omission
  const idxClaims = grid.innerHTML.indexOf('id="metric-initial-claims"');
  const idxUnemp = grid.innerHTML.indexOf('id="metric-unemployment"');
  const idxNfp = grid.innerHTML.indexOf('id="metric-nfp"');
  const idxJolts = grid.innerHTML.indexOf('id="metric-jolts"');
  assert.ok(idxClaims > -1 && idxClaims < idxUnemp && idxUnemp < idxNfp && idxNfp < idxJolts);
  assert.equal(grid.innerHTML.indexOf('id="metric-earnings"'), -1);

  // Inflation: PPI removed, headline shows core only, tabs keep headline toggles
  assert.equal(grid.innerHTML.indexOf('id="metric-core-ppi"'), -1);
  assert.doesNotMatch(grid.innerHTML, /<small>总体同比<\/small>/);
  assert.doesNotMatch(grid.innerHTML, /<small>总体环比<\/small>/);
  assert.match(grid.innerHTML, /data-macro-reading="headline:yoy"/);
  assert.match(grid.innerHTML, /data-macro-reading="headline:mom"/);

  // Growth 2x2 order: GDP -> Real PCE -> Retail -> ISM, and Real PCE uses line chart
  const idxGdp = grid.innerHTML.indexOf('id="metric-real-gdp"');
  const idxRealPce = grid.innerHTML.indexOf('id="metric-real-pce"');
  const idxRetail = grid.innerHTML.indexOf('id="metric-retail-control"');
  const idxIsm = grid.innerHTML.indexOf('id="metric-ism-services-pmi"');
  assert.ok(idxGdp > -1 && idxGdp < idxRealPce && idxRealPce < idxRetail && idxRetail < idxIsm);
  const realPceCard = grid.innerHTML.slice(idxRealPce, idxRetail);
  assert.match(realPceCard, /class="us-macro-line/);
  assert.doesNotMatch(realPceCard, /class="us-macro-bar/);
  const gdpCard = grid.innerHTML.slice(idxGdp, idxRealPce);
  assert.match(gdpCard, /<small>核心内需<\/small>/);
  assert.match(gdpCard, /data-macro-reading="pdfp" data-metric-id="real-gdp"/);
  assert.match(gdpCard, /PB0000031Q225SBEA/);
});



