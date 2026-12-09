// 用途：验证早报复制文案的内容完整性、剪贴板写入及回退时的焦点恢复。
import assert from "node:assert/strict";
import test from "node:test";
await import("../daily-market-status/x-copy.js");

const {build, copy, readSnapshot} = globalThis.BolinXCopy;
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
  view: ["市场指数与板块：测试分析。", "宏观资产：测试信号。", "看法和观点：测试判断。"],
  verdict: "测试结论。",
};

test("copy contains indices, industry groups and analysis only", () => {
  const text = build(snapshot);
  assert.match(text, /核心指数[\s\S]*VIX 恐慌指数 88.58 −12.30%/);
  assert.match(text, /细分板块[\s\S]*SOX（半导体指数）/);
  assert.match(text, /02｜看法和观点/);
  assert.doesNotMatch(text, /宏观资产（日线收盘）|DXY|美债收益率|COMEX 黄金期货|BTC-USD|Brent 原油期货/);
});

test("snapshot reader exposes only markets", () => {
  const result = readSnapshot(snapshot);
  assert.equal(result.markets.get("SPX").price, 6000);
  assert.deepEqual(Object.keys(result), ["markets"]);
});

test("copy keeps complete analysis", () => {
  const paragraph = "这是需要完整保留的研究判断。".repeat(40);
  assert.ok(build({...snapshot, view: [paragraph]}).includes(paragraph));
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

test("native copy writes once", async () => {
  const {environment, calls} = fallbackEnvironment();
  const writes = [];
  environment.navigator.clipboard = {writeText: async text => writes.push(text)};
  await copy("完整正文", environment);
  assert.deepEqual(writes, ["完整正文"]);
  assert.deepEqual(calls, []);
});

test("fallback copy restores focus", async () => {
  const {environment, calls, textarea} = fallbackEnvironment();
  environment.navigator.clipboard = {writeText: async () => {throw new Error("denied");}};
  await copy("完整长帖", environment);
  assert.equal(textarea.value, "完整长帖");
  assert.deepEqual(calls, ["copy", "remove", "restore-focus"]);
});
