import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import fs from "node:fs";
import test from "node:test";
import {fileURLToPath} from "node:url";
await import("../daily-market-status/x-copy.js");

const {build, copy, readSnapshot} = globalThis.BolinXCopy;
const cwd = fileURLToPath(new URL("..", import.meta.url));
const python = spawnSync("python3", ["-c", [
  "import json",
  "from tests.test_validate_x_snapshot import interval_snapshot",
  "from scripts.publish_x_post import build_x_post",
  "snapshot = interval_snapshot()",
  "snapshot['markets'][3].update(changePercent=-12.295, previousClose=101, price=88.58205)",
  "print(json.dumps([snapshot, build_x_post(snapshot)]))",
].join("\n")], {cwd, encoding: "utf8"});
assert.equal(python.status, 0, python.stderr);
const [snapshot, expected] = JSON.parse(python.stdout);

test("browser copy matches Python automatic publication for interval-only macro data", () => {
  assert.equal(build(snapshot), expected);
  assert.match(expected, /核心指数[\s\S]*VIX 恐慌指数 88.58 −12.30%/);
  assert.match(expected, /5 年期美债收益率 4.050% \+5.00 bp · \+1.25%/);
  assert.match(expected, /02｜宏观资产（美股时段）/);
  assert.doesNotMatch(expected, /日经225|韩国综合指数|沪深300|恒生指数|其他指数/);
  assert.match(expected, /COMEX 黄金期货/);
  assert.match(expected, /比特币（BTC-USD）/);
  assert.match(expected, / bp/);
  assert.doesNotMatch(expected, /FedWatch|加息概率/);
  assert.doesNotMatch(expected, /市场宽度|核心个股驱动|日历、事件|锚点|BTC ETF/);
});

test("unavailable macro session is shown without daily fallback", () => {
  const unavailable = {...snapshot, macroAssets: snapshot.macroAssets.map((row) =>
    row.id === "US05Y" ? {...row, session: {available: false, reason: "missing session bar"}} : row)};
  const text = build(unavailable);
  assert.match(text, /5 年期美债收益率 暂无 区间数据暂无/);
  assert.doesNotMatch(text, /5 年期美债收益率 4\.050%/);
});

test("copy retains complete market analysis", () => {
  const paragraph = "这是需要完整保留的研究判断，不能因为短帖字数限制而截断。".repeat(40);
  const text = build({...snapshot, view: [paragraph]});
  assert.ok(text.includes(paragraph));
  assert.doesNotMatch(text, /──────────|\n\d+\/\d+(?:\n|$)/);
});

test("older snapshot keeps instrument labels and its historical data", () => {
  const legacy = JSON.parse(fs.readFileSync(new URL("../tests/fixtures/x-publisher-approved-snapshot.json", import.meta.url)));
  const old = readSnapshot(legacy);
  assert.equal(old.legacy, true);
  assert.equal(old.macroConfig.find(([key]) => key === "US05Y")[1], "2 年期美债收益率");
  assert.equal(old.macroConfig.find(([key]) => key === "GOLD")[1], "黄金现货（XAU/USD）");
  assert.match(build(legacy), /宏观资产｜往期快照/);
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
  const writeText = async (text) => writes.push(text);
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
