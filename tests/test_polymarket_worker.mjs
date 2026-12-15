// 用途：检查 PM Cloudflare 定时入口只启动采集，错误不泄露 token。
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source = await readFile(new URL('../cloudflare/polymarket-trigger/index.js', import.meta.url), 'utf8');
const worker = (await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)).default;

test('dispatches only collection on main', async () => {
  const original = globalThis.fetch;
  try {
    let calls = [];
    globalThis.fetch = async (url, options) => { calls.push({url, options}); return {status: 204}; };
    await worker.scheduled({scheduledTime: 0}, {GITHUB_TOKEN: 'private-token'});
    assert.equal(calls.length, 1);
    assert.match(calls[0].url, /collect-polymarket-radar.yml\/dispatches$/);
    assert.deepEqual(JSON.parse(calls[0].options.body), {ref: 'main'});
    assert.equal(calls[0].options.headers.Authorization, 'Bearer private-token');
    globalThis.fetch = async () => ({status: 401});
    await assert.rejects(worker.scheduled({scheduledTime: 0}, {GITHUB_TOKEN: 'private-token'}), /HTTP 401/);
    await assert.rejects(worker.scheduled({scheduledTime: 0}, {}), /Missing GITHUB_TOKEN/);
  } finally { globalThis.fetch = original; }
});
