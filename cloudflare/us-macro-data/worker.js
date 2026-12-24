// 用途：按配置在美东工作日（北京时间23:32与次日06:32）同步 FRED/ISM 实际值，写入 KV 供网页读取。
const CONFIG_URL = "https://raw.githubusercontent.com/aitestforbolin/aitestforbolin-Personal-blog/main/data/us-macro-config.json";
const ISM_SEED_URL = "https://raw.githubusercontent.com/aitestforbolin/aitestforbolin-Personal-blog/main/data/us-macro-ism-seed.json";
const ISM_REPORT_BASE = "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/";
const SNAPSHOT_KEY = "us-macro:latest:v1";
const CHECK_KEY = "us-macro:check:v1";
const SNAPSHOT_VERSION = 9;
const HISTORY_LIMIT = 24;
const HISTORY_LIMIT_WEEKLY = 104;
const MAX_SUBREQUESTS = 45;
const MAX_CONCURRENCY = 4;
const VALID_UNITS = new Set(["lin", "chg", "ch1", "pch", "pc1", "pca", "cch", "cca", "log"]);
const VALID_DISPLAY_UNITS = new Set(["", "%", "万人", "亿人", "小时", "个"]);
const RETRY_BACKOFF_MS = [1200, 3000];
const MONTH_SLUGS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const MONTH_ABBR = { Jan: "01", Feb: "02", Mar: "03", Apr: "04", May: "05", Jun: "06", Jul: "07", Aug: "08", Sep: "09", Oct: "10", Nov: "11", Dec: "12" };

// 仅输出受控错误代码，避免把带 API Key 的上游 URL 写入响应和日志。
class SourceError extends Error {
  constructor(code, retryable = false) { super(code); this.retryable = retryable; }
}

// 全局子请求预算：Cloudflare Workers Free 单次执行最多 50 个外部子请求，严格控制在 45 以内。
function createBudget(limit = MAX_SUBREQUESTS) {
  let used = 0;
  return {
    get used() { return used; },
    get limit() { return limit; },
    remaining() { return Math.max(0, limit - used); },
    consume() {
      if (used >= limit) throw new SourceError("subrequest_budget_exhausted", false);
      used += 1;
    },
  };
}

// 按实际 HTTP 请求限制并发，避免组合指标（如零售控制组 4 条序列）瞬间拉高并发连接数。
function createLimiter(maxConcurrent = MAX_CONCURRENCY) {
  let active = 0;
  const queue = [];
  return async function run(fn) {
    if (active >= maxConcurrent) {
      await new Promise(resolve => queue.push(resolve));
    }
    active += 1;
    try {
      return await fn();
    } finally {
      active -= 1;
      if (queue.length) queue.shift()();
    }
  };
}

function classifyFetchError(error) {
  if (error instanceof SourceError) return error;
  const name = error?.name || "";
  const msg = String(error?.message || "");
  if (name === "TimeoutError" || name === "AbortError" || /timeout|timed out|aborted/i.test(msg)) {
    return new SourceError("upstream_timeout", true);
  }
  if (/too many subrequests/i.test(msg)) {
    return new SourceError("subrequest_budget_exhausted", false);
  }
  return new SourceError("network_error", true);
}

async function fetchJsonOnce(url, budget, limiter) {
  budget.consume();
  return limiter(async () => {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(12000), headers: { Accept: "application/json" } });
      if (!response.ok) {
        if (response.body) await response.body.cancel();
        throw new SourceError(`upstream_http_${response.status}`, response.status === 429 || response.status >= 500);
      }
      try { return await response.json(); }
      catch { throw new SourceError("invalid_json", false); }
    } catch (error) {
      throw classifyFetchError(error);
    }
  });
}

function scheduleUtcHours(schedule) {
  const raw = Array.isArray(schedule?.utcHours) && schedule.utcHours.length
    ? schedule.utcHours
    : Number.isInteger(schedule?.utcHour) ? [schedule.utcHour] : [];
  if (!raw.length || raw.some(hour => !Number.isInteger(hour) || hour < 0 || hour > 23)) return [];
  return [...new Set(raw)].sort((a, b) => a - b);
}

export function validateConfig(config) {
  if (config?.schemaVersion !== 1 || !Array.isArray(config.groups) || !config.groups.length) throw new SourceError("invalid_config");
  const schedule = config.schedule;
  const utcHours = scheduleUtcHours(schedule);
  if (!schedule?.label || !utcHours.length || !Number.isInteger(schedule.utcMinute) || schedule.utcMinute < 0 || schedule.utcMinute > 59 || !Array.isArray(schedule.utcWeekdays) || !schedule.utcWeekdays.length || schedule.utcWeekdays.some(day => !Number.isInteger(day) || day < 0 || day > 6)) throw new SourceError("invalid_schedule");
  const ids = new Set(), groups = new Set();
  let count = 0, hasIsm = false;
  for (const group of config.groups) {
    if (!group.id || !group.title || groups.has(group.id) || !Array.isArray(group.metrics) || !group.metrics.length) throw new SourceError("invalid_group");
    groups.add(group.id);
    for (const metric of group.metrics) {
      if (!metric.id || ids.has(metric.id) || !metric.title || !/^[A-Za-z0-9_]+$/.test(metric.seriesId) || !Array.isArray(metric.readings) || !metric.readings.length) throw new SourceError("invalid_metric");
      if (metric.subtract !== undefined && (!Array.isArray(metric.subtract) || !metric.subtract.length || metric.subtract.some(s => typeof s !== "string" || !/^[A-Za-z0-9_]+$/.test(s)))) throw new SourceError("invalid_metric");
      if (metric.source === "ISM" && !["pmi", "new_orders", "prices"].includes(metric.ismKey)) throw new SourceError("invalid_metric");
      ids.add(metric.id);
      const readings = new Set();
      for (const reading of metric.readings) {
        if (!reading.id || readings.has(reading.id) || !reading.label || !VALID_UNITS.has(reading.units) || !Number.isInteger(reading.precision) || reading.precision < 0 || reading.precision > 4 || !Number.isFinite(reading.scale ?? 1) || !(reading.scale ?? 1) || !VALID_DISPLAY_UNITS.has(reading.unit) || (reading.divideBy && !/^[A-Za-z0-9_]+$/.test(reading.divideBy))) throw new SourceError("invalid_reading");
        readings.add(reading.id);
        if (metric.source !== "ISM" && !metric.subtract) count += reading.divideBy ? 2 : 1;
      }
      if (metric.source === "ISM") hasIsm = true;
      else if (metric.subtract) count += 1 + metric.subtract.length;
    }
  }
  if (hasIsm) count += 3;
  // 免费计划每次执行最多 50 个子请求，为配置、KV 和有限重试预留余量。
  if (count > 35) throw new SourceError("too_many_readings");
  return config;
}

// 按实际计划计算下一次执行时间，周六与周日不会触发停更判断。
export function nextSyncAt(checkedAt, schedule) {
  const start = new Date(checkedAt);
  const utcHours = scheduleUtcHours(schedule);
  if (!utcHours.length) throw new SourceError("invalid_schedule");
  for (let offset = 0; offset <= 7; offset += 1) {
    for (const hour of utcHours) {
      const candidate = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), start.getUTCDate() + offset, hour, schedule.utcMinute));
      if (candidate > start && schedule.utcWeekdays.includes(candidate.getUTCDay())) return candidate.toISOString();
    }
  }
  throw new SourceError("invalid_schedule");
}

export function formatValue(value, reading) {
  let rounded = Number((value * (reading.scale ?? 1)).toFixed(reading.precision));
  if (Object.is(rounded, -0)) rounded = 0;
  const suffix = !reading.unit ? "" : reading.unit === "%" ? "%" : ` ${reading.unit}`;
  return `${reading.signed && rounded > 0 ? "+" : ""}${rounded.toFixed(reading.precision)}${suffix}`;
}

function findPrevious(snapshot, metricId, reading) {
  for (const group of snapshot?.groups || []) {
    const metric = group.metrics?.find(item => item.id === metricId);
    const old = metric?.readings?.find(item => item.id === reading.id);
    // 口径变化时不能把另一条序列或另一种转换的值作为当前配置的缓存。
    if (metric?.seriesId && old && metric.seriesId === reading.seriesId && JSON.stringify(metric.subtract || null) === JSON.stringify(reading.subtract || null) && old.units === reading.units && (old.scale ?? 1) === (reading.scale ?? 1) && (old.divideBy || null) === (reading.divideBy || null)) return old;
  }
  return null;
}

// 收集本轮需要请求的所有唯一 FRED 序列，优先完成全量首轮采集，再用剩余子请求预算仅重试失败项。
function collectFredRequests(config) {
  const specs = new Map();
  const add = (seriesId, units, limit) => {
    const key = `${seriesId}:${units}:${limit}`;
    if (!specs.has(key)) specs.set(key, { key, seriesId, units, limit });
  };
  for (const group of config.groups) {
    for (const metric of group.metrics) {
      if (metric.source === "ISM") continue;
      const historyLimit = metric.frequency === "weekly" ? HISTORY_LIMIT_WEEKLY : HISTORY_LIMIT;
      for (const reading of metric.readings) {
        if (Array.isArray(metric.subtract) && metric.subtract.length) {
          const fetchLimit = historyLimit + 16;
          for (const id of [metric.seriesId, ...metric.subtract]) add(id, "lin", fetchLimit);
        } else if (reading.divideBy) {
          add(metric.seriesId, reading.units, historyLimit + 4);
          add(reading.divideBy, "lin", historyLimit + 6);
        } else {
          add(metric.seriesId, reading.units, historyLimit + 4);
        }
      }
    }
  }
  return [...specs.values()];
}

async function fetchFredSeriesOnce(spec, apiKey, budget, limiter) {
  const url = new URL("https://api.stlouisfed.org/fred/series/observations");
  url.search = new URLSearchParams({
    series_id: spec.seriesId, api_key: apiKey, file_type: "json",
    sort_order: "desc", limit: String(spec.limit), units: spec.units,
  });
  const payload = await fetchJsonOnce(url.toString(), budget, limiter);
  // FRED 用 '.' 表示缺失，必须跳过，不能转换成 0。
  return (payload.observations || [])
    .filter(item => /^\d{4}-\d{2}-\d{2}$/.test(item.date) && typeof item.value === "string" && item.value.trim() && Number.isFinite(Number(item.value)));
}

async function fetchFredFirstPass(config, apiKey, budget, limiter) {
  const specs = collectFredRequests(config);
  const resolved = new Map();
  const failed = new Map();

  // 第一轮：每条 FRED 序列仅请求 1 次，确保所有指标先完成首轮探测而不被早期重试挤占预算。
  await Promise.all(specs.map(async spec => {
    try {
      const obs = await fetchFredSeriesOnce(spec, apiKey, budget, limiter);
      resolved.set(spec.key, obs);
    } catch (error) {
      failed.set(spec.key, { spec, error: classifyFetchError(error) });
    }
  }));

  return { resolved, failed };
}

async function retryFailedFredSeries(pool, apiKey, budget, limiter) {
  // 重试轮：仅在剩余子请求预算充足时，对可重试的失败项进行最多两轮有限重试。
  for (const delayMs of RETRY_BACKOFF_MS) {
    const retryable = [...pool.failed.values()].filter(entry => entry.error.retryable);
    if (!retryable.length || budget.remaining() <= 0) break;
    if (delayMs > 0) await new Promise(resolve => setTimeout(resolve, delayMs));
    await Promise.all(retryable.map(async entry => {
      if (budget.remaining() <= 0) return;
      try {
        const obs = await fetchFredSeriesOnce(entry.spec, apiKey, budget, limiter);
        pool.resolved.set(entry.spec.key, obs);
        pool.failed.delete(entry.spec.key);
      } catch (error) {
        pool.failed.set(entry.spec.key, { spec: entry.spec, error: classifyFetchError(error) });
      }
    }));
  }
}

function getSeriesFromPool(pool, seriesId, units, limit) {
  const key = `${seriesId}:${units}:${limit}`;
  if (pool.resolved.has(key)) return pool.resolved.get(key);
  const failure = pool.failed.get(key);
  throw failure ? failure.error : new SourceError("series_not_fetched");
}

function transformDerivedSeries(chronological, units) {
  if (units === "lin") return chronological.map(item => ({ date: item.date, value: String(item.value) })).reverse();
  if (units === "pch") {
    const out = [];
    for (let i = 1; i < chronological.length; i += 1) {
      const prev = chronological[i - 1].value;
      if (prev > 0) out.push({ date: chronological[i].date, value: String(((chronological[i].value - prev) / prev) * 100) });
    }
    return out.reverse();
  }
  if (units === "pc1") {
    const byDate = new Map(chronological.map(item => [item.date, item.value]));
    const out = [];
    for (const item of chronological) {
      const prevYear = `${Number(item.date.slice(0, 4)) - 1}${item.date.slice(4)}`;
      const base = byDate.get(prevYear);
      if (base > 0) out.push({ date: item.date, value: String(((item.value - base) / base) * 100) });
    }
    return out.reverse();
  }
  throw new SourceError("unsupported_derived_units");
}

function computeRevision(history, old) {
  if (!Array.isArray(history) || history.length < 2) return null;
  const prev = history[history.length - 2];
  const oldHistory = Array.isArray(old?.history) ? old.history : [];
  const oldMatch = oldHistory.find(item => item.period === prev.period);
  if (old?.revision?.period === prev.period && old.revision.before != null) {
    const delta = Number((prev.value - old.revision.before).toFixed(4));
    return { period: prev.period, before: old.revision.before, after: prev.value, delta };
  }
  if (oldMatch && typeof oldMatch.value === "number" && Number.isFinite(oldMatch.value)) {
    const delta = Number((prev.value - oldMatch.value).toFixed(4));
    return { period: prev.period, before: oldMatch.value, after: prev.value, delta };
  }
  return { period: prev.period, before: null, after: prev.value, delta: null };
}

function cleanCell(raw) {
  return raw.replace(/<[^>]+>/g, " ").replace(/&nbsp;/gi, " ").replace(/&reg;/gi, "").replace(/&#174;/gi, "").replace(/\s+/g, " ").trim();
}

export function parseIsmServicesHtml(html) {
  const result = { pmi: new Map(), new_orders: new Map(), prices: new Map() };
  if (typeof html !== "string" || !html) return result;
  const tables = html.match(/<table[\s\S]*?<\/table>/gi) || [];
  for (const table of tables) {
    const trList = table.match(/<tr[\s\S]*?<\/tr>/gi) || [];
    const rows = trList.map(tr => (tr.match(/<t[hd][\s\S]*?<\/t[hd]>/gi) || []).map(cleanCell)).filter(r => r.length);
    if (!rows.length) continue;
    const hdr = rows[0];
    if (hdr.length >= 2 && hdr[0] === "Month" && /Services PMI/i.test(hdr[1])) {
      for (const row of rows.slice(1)) {
        const m = /^([A-Za-z]{3})\s+(\d{4})$/.exec(row[0]);
        const val = Number(row[1]);
        if (m && MONTH_ABBR[m[1]] && Number.isFinite(val)) result.pmi.set(`${m[2]}-${MONTH_ABBR[m[1]]}-01`, Number(val.toFixed(1)));
      }
    } else if (hdr.length >= 5 && (hdr[0] === "New Orders" || hdr[0] === "Prices")) {
      const target = hdr[0] === "New Orders" ? result.new_orders : result.prices;
      for (const row of rows.slice(1)) {
        const m = /^([A-Za-z]{3})\s+(\d{4})$/.exec(row[0]);
        const val = Number(row[4]);
        if (m && MONTH_ABBR[m[1]] && Number.isFinite(val)) target.set(`${m[2]}-${MONTH_ABBR[m[1]]}-01`, Number(val.toFixed(1)));
      }
    }
  }
  return result;
}

async function fetchIsmPageWithCookies(startUrl, budget, limiter) {
  const cookies = new Map();
  let url = startUrl;
  for (let hop = 0; hop < 3; hop += 1) {
    budget.consume();
    const response = await limiter(async () => {
      const headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        Accept: "text/html,application/xhtml+xml",
      };
      if (cookies.size) headers.Cookie = [...cookies.entries()].map(([k, v]) => `${k}=${v}`).join("; ");
      try {
        return await fetch(url, { redirect: "manual", signal: AbortSignal.timeout(12000), headers });
      } catch (error) {
        throw classifyFetchError(error);
      }
    });
    const setCookies = typeof response.headers.getSetCookie === "function"
      ? response.headers.getSetCookie()
      : (response.headers.get("set-cookie") ? [response.headers.get("set-cookie")] : []);
    for (const raw of setCookies) {
      const pair = String(raw).split(";")[0];
      const eq = pair.indexOf("=");
      if (eq > 0) cookies.set(pair.slice(0, eq).trim(), pair.slice(eq + 1).trim());
    }
    if (response.status >= 300 && response.status < 400) {
      if (response.body) await response.body.cancel();
      const loc = response.headers.get("location");
      if (!loc) return { html: null, error: "ism_redirect_missing_location" };
      const nextUrl = new URL(loc, url).toString();
      if (/ecommerce\.ismworld\.org|\/SSO\/Login/i.test(nextUrl)) {
        return { html: null, error: "ism_login_redirect" };
      }
      url = nextUrl;
      continue;
    }
    if (!response.ok) {
      if (response.body) await response.body.cancel();
      return { html: null, error: `ism_http_${response.status}` };
    }
    return { html: await response.text(), error: null };
  }
  return { html: null, error: "ism_too_many_redirects" };
}

async function loadIsmServicesBundle(nowIso, budget, limiter) {
  const seed = { pmi: new Map(), new_orders: new Map(), prices: new Map() };
  try {
    const payload = await fetchJsonOnce(ISM_SEED_URL, budget, limiter);
    for (const key of ["pmi", "new_orders", "prices"]) {
      for (const item of payload?.series?.[key] || []) {
        if (/^\d{4}-\d{2}-\d{2}$/.test(item?.period) && Number.isFinite(Number(item?.value))) {
          seed[key].set(item.period, Number(item.value));
        }
      }
    }
  } catch { /* seed optional */ }

  const now = new Date(nowIso);
  const slugs = [1, 2].map(offset => {
    const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - offset, 1));
    return MONTH_SLUGS[d.getUTCMonth()];
  });
  // 依次尝试最近两个月报告页及总览页作为可验证的备用来源，遇到登录重定向或预算不足立即停止。
  const candidateUrls = [
    ...slugs.map(slug => `${ISM_REPORT_BASE}${slug}/`),
    ISM_REPORT_BASE,
  ];
  let live = { pmi: new Map(), new_orders: new Map(), prices: new Map() };
  let liveOk = false;
  let lastError = "ism_upstream_unavailable";
  for (const targetUrl of candidateUrls) {
    if (budget.remaining() <= 0) {
      lastError = "subrequest_budget_exhausted";
      break;
    }
    try {
      const { html, error } = await fetchIsmPageWithCookies(targetUrl, budget, limiter);
      if (error) {
        lastError = error;
        continue;
      }
      const parsed = parseIsmServicesHtml(html);
      if (parsed.pmi.size > 0) {
        live = parsed;
        liveOk = true;
        lastError = null;
        break;
      }
      lastError = "ism_html_parse_failed";
    } catch (error) {
      lastError = error instanceof SourceError ? error.message : "ism_upstream_unavailable";
    }
  }
  return { seed, live, liveOk, error: lastError };
}

function collectReading(metric, reading, previous, checkedAt, fredPool, ismBundle) {
  const definition = { ...reading, seriesId: metric.seriesId, subtract: metric.subtract || null };
  const old = findPrevious(previous, metric.id, definition);
  const historyLimit = metric.frequency === "weekly" ? HISTORY_LIMIT_WEEKLY : HISTORY_LIMIT;
  try {
    let valid;
    if (metric.source === "ISM") {
      if (!ismBundle?.liveOk && old?.actual != null) throw new SourceError(ismBundle?.error || "ism_upstream_unavailable");
      const merged = new Map();
      for (const [p, v] of ismBundle?.seed?.[metric.ismKey] || []) merged.set(p, v);
      for (const item of Array.isArray(old?.history) ? old.history : []) {
        if (/^\d{4}-\d{2}-\d{2}$/.test(item?.period) && Number.isFinite(Number(item?.value))) merged.set(item.period, Number(item.value));
      }
      for (const [p, v] of ismBundle?.live?.[metric.ismKey] || []) merged.set(p, v);
      valid = [...merged.entries()]
        .sort((a, b) => b[0].localeCompare(a[0]))
        .slice(0, historyLimit)
        .map(([date, val]) => ({ date, value: String(val) }));
    } else if (Array.isArray(metric.subtract) && metric.subtract.length) {
      const fetchLimit = historyLimit + 16;
      const lists = [metric.seriesId, ...metric.subtract].map(id => getSeriesFromPool(fredPool, id, "lin", fetchLimit));
      const [baseList, ...subLists] = lists;
      const subMaps = subLists.map(list => new Map(list.map(item => [item.date, Number(item.value)])));
      const chronological = baseList
        .filter(item => subMaps.every(map => map.has(item.date)))
        .map(item => ({ date: item.date, value: Number(item.value) - subMaps.reduce((sum, map) => sum + map.get(item.date), 0) }))
        .reverse();
      valid = transformDerivedSeries(chronological, reading.units).slice(0, historyLimit);
    } else if (reading.divideBy) {
      const numList = getSeriesFromPool(fredPool, metric.seriesId, reading.units, historyLimit + 4);
      const denList = getSeriesFromPool(fredPool, reading.divideBy, "lin", historyLimit + 6);
      const denMap = new Map(denList.map(item => [item.date, Number(item.value)]));
      valid = numList
        .filter(item => denMap.has(item.date) && denMap.get(item.date) > 0)
        .map(item => ({ date: item.date, value: String(Number(item.value) / denMap.get(item.date)) }))
        .slice(0, historyLimit);
    } else {
      valid = getSeriesFromPool(fredPool, metric.seriesId, reading.units, historyLimit + 4).slice(0, historyLimit);
    }
    const observation = valid[0];
    if (!observation) throw new SourceError("no_valid_observation");
    if (old?.period && observation.date < old.period) throw new SourceError("older_observation");
    const scale = reading.scale ?? 1;
    const value = Number(observation.value);
    const history = valid.slice().reverse().map(item => {
      const raw = Number(item.value);
      return { period: item.date, value: Number((raw * scale).toFixed(reading.precision + 2)), actual: formatValue(raw, reading) };
    });
    const revision = computeRevision(history, old);
    return { ...reading, actual: formatValue(value, reading), value: value * scale, period: observation.date, syncedAt: checkedAt, status: "ok", error: null, history, ...(revision ? { revision } : {}) };
  } catch (error) {
    return { ...reading, actual: old?.value != null ? formatValue(old.value / (old.scale ?? 1), reading) : null,
      value: old?.value ?? null, period: old?.period ?? null, syncedAt: old?.syncedAt ?? null,
      status: old?.actual != null ? "stale" : "unavailable", error: error instanceof SourceError ? error.message : "collection_failed",
      history: Array.isArray(old?.history) ? old.history : [],
      ...(old?.revision ? { revision: old.revision } : {}) };
  }
}

function summarizeErrors(results) {
  const counts = {};
  for (const item of results) {
    if (item.error) counts[item.error] = (counts[item.error] || 0) + 1;
  }
  return counts;
}

function hasUsableReadings(snapshot) {
  return Boolean(snapshot?.groups?.some(group => group.metrics?.some(metric => metric.readings?.some(reading => reading.actual != null))));
}

function markSnapshotStale(snapshot, checkedAt, nextSync, errorCode) {
  return {
    ...snapshot,
    checkedAt,
    nextSyncAt: nextSync,
    status: "stale",
    error: errorCode,
    groups: (snapshot.groups || []).map(group => ({
      ...group,
      metrics: (group.metrics || []).map(metric => ({
        ...metric,
        readings: (metric.readings || []).map(reading => ({
          ...reading,
          status: reading.actual === null ? "unavailable" : "stale",
        })),
      })),
    })),
  };
}

export async function refresh(env) {
  if (!env.MACRO_KV) throw new SourceError("missing_kv");
  if (!env.FRED_API_KEY) throw new SourceError("missing_fred_key");
  const checkedAt = new Date().toISOString();
  const previous = await env.MACRO_KV.get(SNAPSHOT_KEY, "json");
  const budget = createBudget(MAX_SUBREQUESTS);
  const limiter = createLimiter(MAX_CONCURRENCY);

  try {
    const config = validateConfig(await fetchJsonOnce(CONFIG_URL, budget, limiter));
    const hasIsm = config.groups.some(group => group.metrics.some(metric => metric.source === "ISM"));
    // 第一轮先完成全部 FRED 与 ISM 首轮采集，再用剩余预算仅重试失败的 FRED 序列。
    const fredPool = await fetchFredFirstPass(config, env.FRED_API_KEY, budget, limiter);
    const ismBundle = hasIsm ? await loadIsmServicesBundle(checkedAt, budget, limiter) : null;
    await retryFailedFredSeries(fredPool, env.FRED_API_KEY, budget, limiter);

    const results = [];
    const groups = config.groups.map(group => ({
      id: group.id, title: group.title,
      metrics: group.metrics.map(metric => {
        const readings = metric.readings.map(reading => {
          const item = collectReading(metric, reading, previous, checkedAt, fredPool, ismBundle);
          results.push(item);
          return item;
        });
        return {
          id: metric.id, title: metric.title, seriesId: metric.seriesId,
          ...(metric.subtract ? { subtract: metric.subtract } : {}),
          frequency: metric.frequency || "monthly", dimension: metric.dimension || null,
          source: metric.source || "FRED",
          sourceUrl: metric.source === "ISM" ? ISM_REPORT_BASE : `https://fred.stlouisfed.org/series/${metric.seriesId}`,
          readings,
        };
      }),
    }));

    const successful = results.filter(item => item.status === "ok").length;
    const available = results.filter(item => item.actual !== null).length;
    const errorCounts = summarizeErrors(results);
    const nextSync = nextSyncAt(checkedAt, config.schedule);

    const checkRecord = {
      checkedAt,
      status: successful === results.length ? "healthy" : successful ? "partial" : "failed",
      successfulReadings: successful,
      totalReadings: results.length,
      subrequestsUsed: budget.used,
      subrequestLimit: budget.limit,
      ismStatus: ismBundle ? (ismBundle.liveOk ? "ok" : ismBundle.error) : "disabled",
      errorCounts,
    };
    await env.MACRO_KV.put(CHECK_KEY, JSON.stringify(checkRecord));

    // 防止失败同步覆盖已有成功快照：当本轮 0 项成功且已有可用历史数据时，保留原成功快照并仅更新检查记录。
    if (successful === 0 && hasUsableReadings(previous)) {
      const preserved = markSnapshotStale(previous, checkedAt, nextSync, Object.keys(errorCounts)[0] || "all_sources_failed");
      await env.MACRO_KV.put(SNAPSHOT_KEY, JSON.stringify(preserved));
      console.log(JSON.stringify({ event: "us_macro_sync", ...checkRecord, preservedPrevious: true }));
      return preserved;
    }

    const snapshot = {
      schemaVersion: 3, snapshotVersion: SNAPSHOT_VERSION, source: "FRED", schedule: config.schedule, checkedAt,
      nextSyncAt: nextSync,
      lastSuccessAt: successful ? checkedAt : previous?.lastSuccessAt ?? null,
      lastCompleteSuccessAt: successful === results.length ? checkedAt : previous?.lastCompleteSuccessAt ?? null,
      status: successful === results.length ? "healthy" : successful ? "partial" : available ? "stale" : "unavailable",
      successfulReadings: successful, totalReadings: results.length, groups,
    };
    await env.MACRO_KV.put(SNAPSHOT_KEY, JSON.stringify(snapshot));
    console.log(JSON.stringify({ event: "us_macro_sync", ...checkRecord, preservedPrevious: false }));
    return snapshot;
  } catch (error) {
    const code = error instanceof SourceError ? error.message : "sync_failed";
    await env.MACRO_KV.put(CHECK_KEY, JSON.stringify({
      checkedAt, status: "error", error: code, subrequestsUsed: budget.used, subrequestLimit: budget.limit,
    }));
    if (previous) {
      const nextSync = previous.schedule ? nextSyncAt(checkedAt, previous.schedule) : previous.nextSyncAt;
      await env.MACRO_KV.put(SNAPSHOT_KEY, JSON.stringify(markSnapshotStale(previous, checkedAt, nextSync, code)));
    }
    console.log(JSON.stringify({ event: "us_macro_sync_error", error: code, subrequestsUsed: budget.used }));
    throw new SourceError(code);
  }
}

function respond(data, status = 200, head = false) {
  return new Response(head ? null : JSON.stringify(data), { status, headers: {
    "Content-Type": "application/json; charset=utf-8", "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  } });
}

const GITHUB_DISPATCH_URL = "https://api.github.com/repos/aitestforbolin/aitestforbolin-Personal-blog/actions/workflows/update-us-macro-data.yml/dispatches";
const FED_RATES_DISPATCH_URL = "https://api.github.com/repos/aitestforbolin/aitestforbolin-Personal-blog/actions/workflows/update-fed-rates.yml/dispatches";
const FED_RATES_ACTIONS_URL = "https://github.com/aitestforbolin/aitestforbolin-Personal-blog/actions/workflows/update-fed-rates.yml";
const FED_RATES_COOLDOWN_KEY = "fed_rates_dispatch_last_at";
const FED_RATES_COOLDOWN_MS = 90 * 1000;

async function dispatchMacroWorkflow(controller, env) {
  const scheduledAt = new Date(controller?.scheduledTime || Date.now()).toISOString();
  const res = await fetch(GITHUB_DISPATCH_URL, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "Bolin-Brief-Macro-Cron",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      ref: "main",
      inputs: { scheduled_at: scheduledAt, trigger_source: "cloudflare-cron" },
    }),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`GitHub dispatch failed (${res.status}): ${text}`);
  }
  console.log(JSON.stringify({ event: "us_macro_workflow_dispatched", scheduledAt }));
}

async function handleDispatchFedRates(env) {
  if (!env.GITHUB_TOKEN) {
    return respond({ status: "error", message: "未配置 GITHUB_TOKEN，无法触发更新。" }, 503);
  }
  const now = Date.now();
  if (env.MACRO_KV) {
    const lastStr = await env.MACRO_KV.get(FED_RATES_COOLDOWN_KEY);
    const lastTs = lastStr ? Number(lastStr) : 0;
    if (lastTs && now - lastTs < FED_RATES_COOLDOWN_MS) {
      const waitSec = Math.ceil((FED_RATES_COOLDOWN_MS - (now - lastTs)) / 1000);
      return respond({
        status: "cooldown",
        message: `刚刚已触发更新，请 ${waitSec} 秒后再试或稍后刷新页面查看最新数据。`,
        actionsUrl: FED_RATES_ACTIONS_URL,
      }, 429);
    }
  }
  const res = await fetch(FED_RATES_DISPATCH_URL, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "Bolin-Brief-Fed-Rates-Manual",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: "main" }),
  });
  if (!res.ok) {
    const text = await res.text();
    return respond({ status: "error", message: `GitHub 派发失败 (${res.status})`, detail: text.slice(0, 200) }, 502);
  }
  if (env.MACRO_KV) {
    await env.MACRO_KV.put(FED_RATES_COOLDOWN_KEY, String(now), { expirationTtl: 300 });
  }
  const dispatchedAt = new Date(now).toISOString();
  console.log(JSON.stringify({ event: "fed_rates_workflow_dispatched", dispatchedAt }));
  return respond({
    status: "dispatched",
    dispatchedAt,
    message: "已启动更新，约 1–2 分钟后刷新页面即可看到最新数据。",
    actionsUrl: FED_RATES_ACTIONS_URL,
  }, 202);
}

export default {
  async scheduled(controller, env, ctx) {
    // 方案 A：配置 GITHUB_TOKEN 后由 Cron 派发 GitHub Actions 在非 Cloudflare 出口采集 FRED/ISM；否则回退本地采集。
    if (env.GITHUB_TOKEN) {
      await dispatchMacroWorkflow(controller, env);
      return;
    }
    await refresh(env);
  },
  async fetch(request, env) {
    if (request.method === "OPTIONS") return respond(null, 204, true);
    const path = new URL(request.url).pathname;
    if (path === "/dispatch-fed-rates") {
      if (request.method !== "POST") return respond({ error: "method_not_allowed" }, 405);
      try {
        return await handleDispatchFedRates(env);
      } catch (err) {
        return respond({ status: "error", message: "触发更新时发生异常。" }, 500);
      }
    }
    if (!["GET", "HEAD"].includes(request.method)) return respond({ error: "method_not_allowed" }, 405);
    if (!["/", "/health"].includes(path)) return respond({ error: "not_found" }, 404);
    try {
      if (!env.MACRO_KV || !env.FRED_API_KEY) return respond({ schemaVersion: 3, status: "awaiting_configuration", message: "宏观自动更新尚未配置完成。" }, 503, request.method === "HEAD");
      // 网页 GET 仅读取 KV，版本升级也不再由普通访问触发全量采集，彻底消除并发写覆盖。
      let snapshot = await env.MACRO_KV.get(SNAPSHOT_KEY, "json");
      if (!snapshot) return respond({ schemaVersion: 3, status: "awaiting_first_sync" }, 503, request.method === "HEAD");
      if (Date.now() > Date.parse(snapshot.nextSyncAt) + 3600000) snapshot = { ...snapshot, status: "stale", error: "sync_overdue" };
      return respond(snapshot, snapshot.status === "unavailable" ? 503 : 200, request.method === "HEAD");
    } catch {
      return respond({ schemaVersion: 3, status: "unavailable", message: "宏观数据暂时不可用。" }, 503, request.method === "HEAD");
    }
  },
};
