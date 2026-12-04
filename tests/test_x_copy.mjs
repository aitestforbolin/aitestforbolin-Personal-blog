import assert from "node:assert/strict";
import test from "node:test";
await import("../daily-market-status/x-copy.js");

const {build, copy, readSnapshot} = globalThis.BolinXCopy;
const session = (endPrice, changePercent, extra = {}) => ({
  available: true, endPrice, changePercent,
  previousCloseDate: "2026-12-02", priceDate: "2026-12-03", ...extra,
});
const snapshot = {
  asOf: "2026-12-03",
  publishedAt: "2026-12-04T08:30:00+08:00",
  markets: [
    {id: "SPX", price: 6000, changePercent: 1.25, priceDate: "2026-12-03"},
    {id: "IXIC", price: 20000, changePercent: -0.25, priceDate: "2026-12-03"},
    {id: "DJI", price: 45000, changePercent: 0.5, priceDate: "2026-12-03"},
    {id: "VIX", price: 88.58205, changePercent: -12.295, priceDate: "2026-12-03"},
    ...["SOX", "XLK", "XLY", "XLC", "XLV", "XLU", "XLP", "XLE", "XLI", "XLB", "XLRE", "XLF"]
      .map(id => ({id, price: 100, changePercent: 1, priceDate: "2026-12-03"})),
  ],
  macroAssets: [
    {id: "DXY", unit: "index", session: session(101, 1)},
    {id: "US05Y", unit: "yield", session: session(4.05, 1.25, {changeBp: 5})},
    {id: "US10Y", unit: "yield", session: session(4.5, 0.5)},
    {id: "US30Y", unit: "yield", session: session(4.75, 0.25)},
    {id: "GOLD", unit: "USD", session: session(2000, 1)},
    {id: "BTCUSD", unit: "USD", session: session(90000, 2)},
    {id: "BRENT", unit: "USD", session: session(75, -1)},
  ],
  view: ["市场指数与板块：测试分析。", "宏观资产：测试信号。", "看法和观点：测试判断。"],
  verdict: "测试结论。",
};

test("copy uses daily close quotes with explicit comparison dates", () => {
  const text = build(snapshot);
  assert.match(text, /每日市场早报｜2026年12月4日/);
  assert.match(text, /核心指数[\s\S]*VIX 恐慌指数 88.58 −12.30%/);
  assert.match(text, /5 年期美债收益率 4.050% \+5.00 bp · \+1.25%/);
  assert.match(text, /02｜宏观资产（日线收盘）/);
  assert.match(text, /2026-12-02 → 2026-12-03/);
  assert.match(text, /COMEX 黄金期货 \$2,000.00/);
  assert.match(text, /比特币（BTC-USD） \$90,000.00/);
  assert.doesNotMatch(text, /日经225|韩国综合指数|沪深300|恒生指数|其他指数/);
  assert.doesNotMatch(text, /FedWatch|加息概率|市场宽度|核心个股驱动|日历、事件|锚点|BTC ETF/);
});

test("unavailable daily quote cannot fall back to a top-level price", () => {
  const unavailable = {...snapshot, macroAssets: snapshot.macroAssets.map(row =>
    row.id === "US05Y" ? {...row, price: 9, changePercent: 99,
      session: {available: false, reason: "missing daily bar"}} : row)};
  const text = build(unavailable);
  assert.match(text, /5 年期美债收益率 暂无 日线数据暂无/);
  assert.doesNotMatch(text, /5 年期美债收益率 (?:4\.050|9\.000)%/);
});

test("copy retains complete market analysis", () => {
  const paragraph = "这是需要完整保留的研究判断，不能因为短帖字数限制而截断。".repeat(40);
  const text = build({...snapshot, view: [paragraph]});
  assert.ok(text.includes(paragraph));
  assert.doesNotMatch(text, /──────────|\n\d+\/\d+(?:\n|$)/);
});

test("payloads without comparison dates are not labeled as daily close", () => {
  const current = {...snapshot, macroAssets: snapshot.macroAssets.map(row => {
    const {previousCloseDate, priceDate, ...observed} = row.session;
    return {...row, session: observed};
  })};
  assert.equal(readSnapshot(current).markets.get("SPX").price, 6000);
  const text = build(current);
  assert.match(text, /宏观资产（当前数据口径）/);
  assert.doesNotMatch(text, /宏观资产（日线收盘）/);
});

function fallbackEnvironment(success = true) {
  const calls = [];
  const textarea = {style: {}, setAttribute() {}, focus() {}, select() {}, setSelectionRange() {}, remove() {calls.push("remove");}};
  const environment = {navigator: {}, document: {
    activeElement: {focus() {calls.push("restore-focus");}},
    createElement() {return textarea;}, body: {appendChild() {}},
    execCommand(command) {calls.push(command); return success;},
  }};
  return {environment, calls, textarea};
}

test("native copying writes the supplied body once without changing clipboard methods", async () => {
  const {environment, calls} = fallbackEnvironment();
  const writes = [];
  const writeText = async text => writes.push(text);
  environment.navigator.clipboard = {writeText};
  await copy("普通正文保持原样\n03｜看法和观点", environment);
  assert.deepEqual(writes, ["普通正文保持原样\n03｜看法和观点"]);
  assert.deepEqual(calls, []);
  assert.equal(environment.navigator.clipboard.writeText, writeText);
});

test("fallback copies the same payload and restores focus after a permission failure", async () => {
  const {environment, calls, textarea} = fallbackEnvironment();
  environment.navigator.clipboard = {writeText: async () => {throw new Error("denied");}};
  await copy("完整长帖", environment);
  assert.equal(textarea.value, "完整长帖");
  assert.deepEqual(calls, ["copy", "remove", "restore-focus"]);
});

test("fallback failure is reported and still removes its temporary element", async () => {
  const {environment, calls} = fallbackEnvironment(false);
  await assert.rejects(copy("payload", environment), /Clipboard copy failed/);
  assert.deepEqual(calls, ["copy", "remove", "restore-focus"]);
});
