// 用途：北京时间周一至周五23:32按配置同步 FRED 实际值，写入 KV 供网页读取。
const CONFIG_URL = "https://raw.githubusercontent.com/aitestforbolin/aitestforbolin-Personal-blog/main/data/us-macro-config.json";
const SNAPSHOT_KEY = "us-macro:latest:v1";
const SNAPSHOT_VERSION = 5;
const HISTORY_LIMIT = 24;
const HISTORY_LIMIT_WEEKLY = 104;
const VALID_UNITS = new Set(["lin", "chg", "ch1", "pch", "pc1", "pca", "cch", "cca", "log"]);
const VALID_DISPLAY_UNITS = new Set(["%", "万人", "亿人", "小时", "个"]);
const RETRY_DELAYS = [0, 1500, 4000];

// 仅输出受控错误代码，避免把带 API Key 的上游 URL 写入响应和日志。
class SourceError extends Error {
  constructor(code, retryable = false) { super(code); this.retryable = retryable; }
}

async function getJson(url) {
  for (let attempt = 0; attempt < RETRY_DELAYS.length; attempt += 1) {
    if (RETRY_DELAYS[attempt]) await new Promise(resolve => setTimeout(resolve, RETRY_DELAYS[attempt]));
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(12000), headers: { Accept: "application/json" } });
      if (!response.ok) {
        if (response.body) await response.body.cancel();
        throw new SourceError(`upstream_http_${response.status}`, response.status === 429 || response.status >= 500);
      }
      try { return await response.json(); }
      catch { throw new SourceError("invalid_json"); }
    } catch (error) {
      const safe = error instanceof SourceError ? error : new SourceError("network_or_timeout", true);
      if (!safe.retryable || attempt === RETRY_DELAYS.length - 1) throw safe;
    }
  }
}

export function validateConfig(config) {
  if (config?.schemaVersion !== 1 || !Array.isArray(config.groups) || !config.groups.length) throw new SourceError("invalid_config");
  const schedule = config.schedule;
  if (!schedule?.label || !Number.isInteger(schedule.utcHour) || schedule.utcHour < 0 || schedule.utcHour > 23 || !Number.isInteger(schedule.utcMinute) || schedule.utcMinute < 0 || schedule.utcMinute > 59 || !Array.isArray(schedule.utcWeekdays) || !schedule.utcWeekdays.length || schedule.utcWeekdays.some(day => !Number.isInteger(day) || day < 0 || day > 6)) throw new SourceError("invalid_schedule");
  const ids = new Set(), groups = new Set();
  let count = 0;
  for (const group of config.groups) {
    if (!group.id || !group.title || groups.has(group.id) || !Array.isArray(group.metrics) || !group.metrics.length) throw new SourceError("invalid_group");
    groups.add(group.id);
    for (const metric of group.metrics) {
      if (!metric.id || ids.has(metric.id) || !metric.title || !/^[A-Za-z0-9_]+$/.test(metric.seriesId) || !Array.isArray(metric.readings) || !metric.readings.length) throw new SourceError("invalid_metric");
      if (metric.subtract !== undefined && (!Array.isArray(metric.subtract) || !metric.subtract.length || metric.subtract.some(s => typeof s !== "string" || !/^[A-Za-z0-9_]+$/.test(s)))) throw new SourceError("invalid_metric");
      ids.add(metric.id);
      const readings = new Set();
      for (const reading of metric.readings) {
        if (!reading.id || readings.has(reading.id) || !reading.label || !VALID_UNITS.has(reading.units) || !Number.isInteger(reading.precision) || reading.precision < 0 || reading.precision > 4 || !Number.isFinite(reading.scale ?? 1) || !(reading.scale ?? 1) || !VALID_DISPLAY_UNITS.has(reading.unit) || (reading.divideBy && !/^[A-Za-z0-9_]+$/.test(reading.divideBy))) throw new SourceError("invalid_reading");
        readings.add(reading.id);
        if (!metric.subtract) count += reading.divideBy ? 2 : 1;
      }
      if (metric.subtract) count += 1 + metric.subtract.length;
    }
  }
  // 免费计划每次执行最多 50 个子请求，为配置、KV 和有限重试预留余量。
  if (count > 30) throw new SourceError("too_many_readings");
  return config;
}

// 按实际计划计算下一次执行时间，周六与周日不会触发停更判断。
export function nextSyncAt(checkedAt, schedule) {
  const start = new Date(checkedAt);
  for (let offset = 0; offset <= 7; offset += 1) {
    const candidate = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), start.getUTCDate() + offset, schedule.utcHour, schedule.utcMinute));
    if (candidate > start && schedule.utcWeekdays.includes(candidate.getUTCDay())) return candidate.toISOString();
  }
  throw new SourceError("invalid_schedule");
}

export function formatValue(value, reading) {
  let rounded = Number((value * (reading.scale ?? 1)).toFixed(reading.precision));
  if (Object.is(rounded, -0)) rounded = 0;
  return `${reading.signed && rounded > 0 ? "+" : ""}${rounded.toFixed(reading.precision)}${reading.unit === "%" ? "%" : ` ${reading.unit}`}`;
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

async function fetchValidObservations(seriesId, units, limit, apiKey, seriesCache) {
  const cacheKey = `${seriesId}:${units}:${limit}`;
  if (seriesCache?.has(cacheKey)) return seriesCache.get(cacheKey);
  const promise = (async () => {
    const url = new URL("https://api.stlouisfed.org/fred/series/observations");
    url.search = new URLSearchParams({ series_id: seriesId, api_key: apiKey, file_type: "json", sort_order: "desc", limit: String(limit), units });
    const payload = await getJson(url.toString());
    // FRED 用 '.' 表示缺失，必须跳过，不能转换成 0。
    return (payload.observations || [])
      .filter(item => /^\d{4}-\d{2}-\d{2}$/.test(item.date) && typeof item.value === "string" && item.value.trim() && Number.isFinite(Number(item.value)));
  })();
  if (seriesCache) seriesCache.set(cacheKey, promise);
  return promise;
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

async function collectReading(metric, reading, previous, checkedAt, apiKey, seriesCache) {
  const definition = { ...reading, seriesId: metric.seriesId, subtract: metric.subtract || null };
  const old = findPrevious(previous, metric.id, definition);
  const historyLimit = metric.frequency === "weekly" ? HISTORY_LIMIT_WEEKLY : HISTORY_LIMIT;
  try {
    let valid;
    if (Array.isArray(metric.subtract) && metric.subtract.length) {
      const fetchLimit = historyLimit + 16;
      const lists = await Promise.all([metric.seriesId, ...metric.subtract].map(id => fetchValidObservations(id, "lin", fetchLimit, apiKey, seriesCache)));
      const [baseList, ...subLists] = lists;
      const subMaps = subLists.map(list => new Map(list.map(item => [item.date, Number(item.value)])));
      const chronological = baseList
        .filter(item => subMaps.every(map => map.has(item.date)))
        .map(item => ({ date: item.date, value: Number(item.value) - subMaps.reduce((sum, map) => sum + map.get(item.date), 0) }))
        .reverse();
      valid = transformDerivedSeries(chronological, reading.units).slice(0, historyLimit);
    } else if (reading.divideBy) {
      const [numList, denList] = await Promise.all([
        fetchValidObservations(metric.seriesId, reading.units, historyLimit + 4, apiKey, seriesCache),
        fetchValidObservations(reading.divideBy, "lin", historyLimit + 6, apiKey, seriesCache),
      ]);
      const denMap = new Map(denList.map(item => [item.date, Number(item.value)]));
      valid = numList
        .filter(item => denMap.has(item.date) && denMap.get(item.date) > 0)
        .map(item => ({ date: item.date, value: String(Number(item.value) / denMap.get(item.date)) }))
        .slice(0, historyLimit);
    } else {
      valid = (await fetchValidObservations(metric.seriesId, reading.units, historyLimit + 4, apiKey, seriesCache)).slice(0, historyLimit);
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

export async function refresh(env) {
  if (!env.MACRO_KV) throw new SourceError("missing_kv");
  if (!env.FRED_API_KEY) throw new SourceError("missing_fred_key");
  const checkedAt = new Date().toISOString();
  const previous = await env.MACRO_KV.get(SNAPSHOT_KEY, "json");
  try {
    const config = validateConfig(await getJson(CONFIG_URL));
    // 分批处理，最多四个上游连接并行，避免超过 Workers 的六连接限制。
    const seriesCache = new Map();
    const tasks = config.groups.flatMap(group => group.metrics.flatMap(metric => metric.readings.map(reading => ({ metric, reading }))));
    const results = [];
    for (let index = 0; index < tasks.length; index += 4) {
      results.push(...await Promise.all(tasks.slice(index, index + 4).map(({ metric, reading }) => collectReading(metric, reading, previous, checkedAt, env.FRED_API_KEY, seriesCache))));
    }
    let offset = 0;
    const groups = config.groups.map(group => ({ id: group.id, title: group.title, metrics: group.metrics.map(metric => ({
      id: metric.id, title: metric.title, seriesId: metric.seriesId,
      ...(metric.subtract ? { subtract: metric.subtract } : {}),
      frequency: metric.frequency || "monthly", dimension: metric.dimension || null,
      source: "FRED", sourceUrl: `https://fred.stlouisfed.org/series/${metric.seriesId}`,
      readings: metric.readings.map(() => results[offset++]),
    })) }));
    const successful = results.filter(item => item.status === "ok").length;
    const available = results.filter(item => item.actual !== null).length;
    const snapshot = { schemaVersion: 3, snapshotVersion: SNAPSHOT_VERSION, source: "FRED", schedule: config.schedule, checkedAt,
      nextSyncAt: nextSyncAt(checkedAt, config.schedule),
      lastSuccessAt: successful ? checkedAt : previous?.lastSuccessAt ?? null,
      lastCompleteSuccessAt: successful === results.length ? checkedAt : previous?.lastCompleteSuccessAt ?? null,
      status: successful === results.length ? "healthy" : successful ? "partial" : available ? "stale" : "unavailable",
      successfulReadings: successful, totalReadings: results.length, groups };
    await env.MACRO_KV.put(SNAPSHOT_KEY, JSON.stringify(snapshot));
    console.log(JSON.stringify({ event: "us_macro_sync", status: snapshot.status, successful, total: results.length }));
    return snapshot;
  } catch (error) {
    const code = error instanceof SourceError ? error.message : "sync_failed";
    if (previous) await env.MACRO_KV.put(SNAPSHOT_KEY, JSON.stringify({ ...previous, checkedAt, nextSyncAt: nextSyncAt(checkedAt, previous.schedule), status: "stale", error: code,
      groups: previous.groups.map(group => ({ ...group, metrics: group.metrics.map(metric => ({ ...metric, readings: metric.readings.map(reading => ({ ...reading, status: reading.actual === null ? "unavailable" : "stale" })) })) })) }));
    throw new SourceError(code);
  }
}

function respond(data, status = 200, head = false) {
  return new Response(head ? null : JSON.stringify(data), { status, headers: {
    "Content-Type": "application/json; charset=utf-8", "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS", "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
  } });
}

export default {
  async scheduled(controller, env, ctx) {
    // 真正的更新由 Cron 启动，与用户是否访问网页无关。
    await refresh(env);
  },
  async fetch(request, env) {
    if (request.method === "OPTIONS") return respond(null, 204, true);
    if (!["GET", "HEAD"].includes(request.method)) return respond({ error: "method_not_allowed" }, 405);
    const path = new URL(request.url).pathname;
    if (!["/", "/health"].includes(path)) return respond({ error: "not_found" }, 404);
    try {
      if (!env.MACRO_KV || !env.FRED_API_KEY) return respond({ schemaVersion: 3, status: "awaiting_configuration", message: "宏观自动更新尚未配置完成。" }, 503, request.method === "HEAD");
      let snapshot = await env.MACRO_KV.get(SNAPSHOT_KEY, "json");
      // 初次配置好 Key 或指标清单升级后，访问一次正式地址即可自动补齐；以后只读 KV。
      const missingHistory = snapshot?.groups?.some(group => group.metrics?.some(metric => metric.readings?.some(reading => reading.actual != null && !Array.isArray(reading.history))));
      const needsUpgrade = !snapshot || snapshot.snapshotVersion !== SNAPSHOT_VERSION || missingHistory;
      if (needsUpgrade && request.method === "GET") snapshot = await refresh(env);
      if (!snapshot) return respond({ schemaVersion: 3, status: "awaiting_first_sync" }, 503, request.method === "HEAD");
      if (Date.now() > Date.parse(snapshot.nextSyncAt) + 3600000) snapshot = { ...snapshot, status: "stale", error: "sync_overdue" };
      return respond(snapshot, snapshot.status === "unavailable" ? 503 : 200, request.method === "HEAD");
    } catch {
      return respond({ schemaVersion: 3, status: "unavailable", message: "宏观数据暂时不可用。" }, 503, request.method === "HEAD");
    }
  },
};
