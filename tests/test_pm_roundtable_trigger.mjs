// 用途：验证合并触发器在正确的北京时间分别启动原 PM 与圆桌工作流。
import assert from "node:assert/strict";
import test from "node:test";
import worker, { dueJobs } from "../cloudflare/pm-roundtable-trigger/worker.js";

test("daily Shanghai 08:00 selects only PM, including weekends", () => {
  for (const day of ["2026-12-15", "2026-12-19", "2026-12-20"]) {
    assert.deepEqual(dueJobs(`${day}T00:00:00Z`).map(job => job.id), ["polymarket"]);
  }
});

test("Shanghai weekday 16:00 selects only roundtable and weekends select nothing", () => {
  for (const day of ["2026-12-14", "2026-12-15", "2026-12-18"]) {
    assert.deepEqual(dueJobs(`${day}T08:00:00Z`).map(job => job.id), ["roundtable"]);
  }
  for (const day of ["2026-12-19", "2026-12-20"]) assert.deepEqual(dueJobs(`${day}T08:00:00Z`), []);
  assert.deepEqual(dueJobs("2026-12-15T08:01:00Z"), []);
  assert.deepEqual(dueJobs("2026-12-15T16:00:00Z"), []);
});

test("both dispatched workflows keep their original inputs and use the existing secret", async t => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, options) => { calls.push({ url, options }); return new Response(null, { status: 204 }); });
  const env = { GITHUB_TOKEN: "private-test-token" };
  await worker.scheduled({ scheduledTime: Date.parse("2026-12-15T00:00:00Z") }, env);
  await worker.scheduled({ scheduledTime: Date.parse("2026-12-15T08:00:00Z") }, env);
  assert.equal(calls.length, 2);
  assert.match(calls[0].url, /collect-polymarket-radar.yml\/dispatches$/);
  assert.match(calls[1].url, /build-roundtable-packet.yml\/dispatches$/);
  assert.deepEqual(JSON.parse(calls[0].options.body), { ref: "main", inputs: {} });
  assert.deepEqual(JSON.parse(calls[1].options.body), { ref: "main", inputs: { max_yt_gemini: "6" } });
  assert.equal(calls[1].options.headers.Authorization, "Bearer private-test-token");
});

test("weekend roundtable does not require or access a secret", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => { throw new Error("unexpected request"); });
  await worker.scheduled({ scheduledTime: Date.parse("2026-12-19T08:00:00Z") }, {});
  assert.equal(fetch.mock.callCount(), 0);
});

test("missing token and rejected dispatch report failure without an automatic duplicate dispatch", async t => {
  await assert.rejects(worker.scheduled({ scheduledTime: Date.parse("2026-12-15T00:00:00Z") }, {}), /Missing GITHUB_TOKEN/);
  const fetch = t.mock.method(globalThis, "fetch", async () => new Response("private-test-token", { status: 403 }));
  await assert.rejects(worker.scheduled({ scheduledTime: Date.parse("2026-12-15T00:00:00Z") }, { GITHUB_TOKEN: "private-test-token" }), /polymarket dispatch failed: HTTP 403/);
  assert.equal(fetch.mock.callCount(), 1);
});

test("HTTP status checks never trigger production workflows", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async () => { throw new Error("unexpected request"); });
  const response = await worker.fetch(new Request("https://trigger.example/"));
  const body = await response.json();
  assert.equal(body.cron, "0 0,8 * * *");
  assert.equal(body.jobs.length, 2);
  assert.equal(fetch.mock.callCount(), 0);
  assert.equal((await worker.fetch(new Request("https://trigger.example/", { method: "POST" }))).status, 405);
});
