// 用途：代理 Forex Factory 周更日历，仅输出美国中高影响日程、预期及前值，边缘缓存六小时。
// Cloudflare Workers ES module：直接粘贴部署，无密钥、绑定或定时触发器。
const UPSTREAM = "https://nfs.faireconomy.media/ff_calendar_thisweek.json";
const SOURCE_URL = "https://www.forexfactory.com/calendar";
const CACHE_SECONDS = 21600;
const CACHE_VERSION = "v2";
// 按指标系列配置中文标题、分类及各明细指标的名称。
const SERIES = {
  "CPI": [
    "美国CPI / 核心CPI",
    "inflation",
    5,
    {
      "CPI m/m": "CPI环比",
      "CPI y/y": "CPI同比",
      "Core CPI m/m": "核心CPI环比",
      "Core CPI y/y": "核心CPI同比"
    }
  ],
  "PPI": [
    "美国PPI",
    "inflation",
    3,
    {
      "PPI m/m": "PPI环比",
      "PPI y/y": "PPI同比",
      "Core PPI m/m": "核心PPI环比",
      "Core PPI y/y": "核心PPI同比"
    }
  ],
  "PCE": [
    "美国PCE / 个人消费与收入",
    "inflation",
    4,
    {
      "Core PCE Price Index m/m": "核心PCE环比",
      "Core PCE Price Index y/y": "核心PCE同比",
      "PCE Price Index m/m": "总体PCE环比",
      "PCE Price Index y/y": "总体PCE同比",
      "Personal Spending m/m": "个人消费支出(PCE)环比",
      "Personal Income m/m": "个人收入环比"
    }
  ],
  "NFP": [
    "美国非农 / 失业率 / 平均时薪",
    "jobs",
    5,
    {
      "Non-Farm Employment Change": "非农新增",
      "Unemployment Rate": "失业率",
      "Labor Force Participation Rate": "劳动参与率",
      "Average Hourly Earnings m/m": "时薪环比",
      "Average Hourly Earnings y/y": "时薪同比"
    }
  ],
  "Retail": [
    "美国零售销售",
    "growth",
    4,
    {
      "Retail Sales m/m": "零售环比",
      "Core Retail Sales m/m": "核心零售环比"
    }
  ],
  "GDP": [
    "美国GDP",
    "growth",
    4,
    {
      "Advance GDP q/q": "GDP年化环比",
      "Prelim GDP q/q": "GDP年化环比",
      "Final GDP q/q": "GDP年化环比"
    }
  ],
  "ISM Manufacturing": [
    "美国ISM制造业PMI",
    "growth",
    3,
    {
      "ISM Manufacturing PMI": "ISM制造业PMI"
    }
  ],
  "ISM Services": [
    "美国ISM服务业PMI",
    "growth",
    3,
    {
      "ISM Services PMI": "ISM服务业PMI"
    }
  ],
  "JOLTS": [
    "美国JOLTS职位空缺",
    "jobs",
    3,
    {
      "JOLTS Job Openings": "JOLTS职位空缺"
    }
  ],
  "Industrial Production": [
    "美国工业产出",
    "growth",
    3,
    {
      "Industrial Production m/m": "工业产出环比"
    }
  ],
  "Michigan": [
    "密歇根大学消费者信心 / 通胀预期",
    "consumption",
    3,
    {
      "Prelim UoM Consumer Sentiment": "消费者信心初值",
      "Revised UoM Consumer Sentiment": "消费者信心终值",
      "Prelim UoM Inflation Expectations": "通胀预期初值",
      "Revised UoM Inflation Expectations": "通胀预期终值"
    }
  ],
  "Jobless Claims": [
    "美国每周初请失业金",
    "jobs",
    3,
    {
      "Unemployment Claims": "初请失业金人数"
    }
  ],
  "Philly Fed": [
    "美国费城联储制造业指数",
    "growth",
    3,
    {
      "Philly Fed Manufacturing Index": "费城联储制造业指数"
    }
  ],
  "FOMC": [
    "FOMC 利率决议 / 经济预测",
    "fed",
    5,
    {
      "Federal Funds Rate": "联邦基金利率",
      "FOMC Economic Projections": "经济预测",
      "FOMC Statement": "FOMC声明"
    }
  ],
  "FOMC Press Conference": [
    "FOMC 主席新闻发布会",
    "fed",
    5,
    {
      "FOMC Press Conference": "新闻发布会"
    }
  ],
  "FOMC Minutes": [
    "FOMC 会议纪要",
    "fed",
    4,
    {
      "FOMC Meeting Minutes": "会议纪要"
    }
  ],
  "Treasury Secretary Speaks": [
    "美国财政部长贝森特讲话",
    "macro",
    3,
    {
      "Treasury Sec Bessent Speaks": "讲话"
    }
  ]
};
// 映射事件影响等级，并建立原标题到指标系列的索引。
const FF_IMPACT = { High: ["high", 5], Medium: ["medium", 3] };
// 宏观看板持续跟踪的核心系列：即使 Forex Factory 某周标为 Low，也一律放行展示。
const DASHBOARD_SERIES = new Set(["CPI", "PPI", "PCE", "NFP", "JOLTS", "Jobless Claims", "Retail", "ISM Services", "GDP"]);
const TITLE_MAP = new Map(Object.entries(SERIES).flatMap(([series, [, , , titles]]) =>
  Object.entries(titles).map(([title, label]) => [title, { series, label }])
));
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS" };

// 把同一时刻转换成指定时区的日期、时间和带偏移的 ISO 时间。
function localTime(moment, timeZone) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    timeZoneName: "longOffset",
  }).formatToParts(moment).map(({ type, value }) => [type, value]));
  const date = `${parts.year}-${parts.month}-${parts.day}`;
  const time = `${parts.hour}:${parts.minute}`;
  const offset = parts.timeZoneName.replace("GMT", "") || "+00:00";
  return { date, time, iso: `${date}T${time}:${parts.second}${offset}` };
}

// 保留上游提供的指标文本，将缺失值统一为空值。
function metricValue(value) {
  return value === null || value === undefined || value === "" ? null : String(value);
}

// 根据日期、时刻和系列生成稳定编号，供页面识别同一事件。
async function stableId(date, time, title) {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${date}|${time}|${title}`));
  return "us-" + Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("").slice(0, 12);
}

// 筛选美元中高影响事件 + 宏观看板全部关注指标，将同系列指标合并为统一日历条目。
export async function buildPayload(rows, now = new Date()) {
  if (!Array.isArray(rows)) throw new Error("Calendar must be an array");
  const grouped = new Map();
  for (const row of rows) {
    if (!row || row.country !== "USD") continue;
    const title = String(row.title || "").trim();
    const mapping = TITLE_MAP.get(title);
    const isDashboardMetric = Boolean(mapping && DASHBOARD_SERIES.has(mapping.series));
    if (!Object.hasOwn(FF_IMPACT, row.impact) && !isDashboardMetric) continue;
    // Require an explicit offset so conversion never depends on the runtime's local timezone.
    if (!title || typeof row.date !== "string" || !/(Z|[+-]\d{2}:\d{2})$/.test(row.date)) throw new Error("Invalid USD event");
    const moment = new Date(row.date);
    if (Number.isNaN(moment.getTime())) throw new Error("Invalid event date");
    // 分别生成美东与北京时间，避免页面再次猜测时区。
    const et = localTime(moment, "America/New_York"), cn = localTime(moment, "Asia/Shanghai");
    const series = mapping?.series || `FF::${title}`;
    const [titleCn, category] = mapping ? SERIES[series] : [title, "macro"];
    const [importance, stars] = FF_IMPACT[row.impact] || ["low", 2];
    const key = `${et.date}|${series}|${mapping ? "" : et.time}`;
    if (!grouped.has(key)) {
      grouped.set(key, {
        id: await stableId(cn.date, cn.time, series), eventType: "data", country: "US",
        period: null, scheduledAt: cn.iso, scheduledAtEt: et.iso, dateStatus: "confirmed",
        title: titleCn, category, importance, stars,
        source: "Forex Factory", sourceUrl: SOURCE_URL, metrics: [],
        retrievedAt: now.toISOString(), revisionStatus: "not_revised", releaseStatus: "scheduled",
        legacy: { date: cn.date, date_et: et.date, time_et: et.time, time_shanghai: cn.time,
          title: series, title_cn: titleCn, category, importance, stars, source: "Forex Factory",
          url: SOURCE_URL, calendar_status: "healthy", release_status: "scheduled", metric_values: [] },
      });
    }
    const event = grouped.get(key);
    if (stars > event.stars) {
      event.importance = event.legacy.importance = importance;
      event.stars = event.legacy.stars = stars;
    }
    const metric = { label: mapping?.label || "公布值", source_title: title,
      forecast: metricValue(row.forecast), previous: metricValue(row.previous) };
    event.legacy.metric_values.push(metric);
    event.metrics.push({ id: `metric-${event.metrics.length + 1}`, label: metric.label,
      forecast: metric.forecast, previous: metric.previous, unit: null, sourceUrl: SOURCE_URL });
  }
  // 按计划时间排序，并输出网站所需的日历和健康状态字段。
  const events = [...grouped.values()].sort((a, b) =>
    a.scheduledAt.localeCompare(b.scheduledAt) || a.id.localeCompare(b.id));
  return { schemaVersion: 2, generatedAt: now.toISOString(), timezone: "Asia/Shanghai",
    status: "healthy", failedSources: [], health: { US: { status: "healthy", primarySource: "Forex Factory" } },
    sourcePolicy: "Forex Factory weekly JSON: USD Medium/High events plus all dashboard-tracked indicators; schedule, Forecast and Previous only.", events };
}

const STALE_CACHE_SECONDS = 172800; // 48 hours

// 统一生成带跨域与缓存响应头的 JSON 返回值。
function jsonResponse(body, status, cacheControl) {
  return new Response(JSON.stringify(body), { status, headers: {
    ...CORS, "Content-Type": "application/json; charset=utf-8", "Cache-Control": cacheControl,
  } });
}

class CalendarError extends Error {
  constructor(code, detail = "") { super(code); this.code = code; this.detail = detail; }
}

// 校验备用旧日历是否仍在 48 小时有效窗口内，避免跨周展示已过期的旧日历。
function isStaleBackupValid(payload, nowMs = Date.now()) {
  if (!payload || typeof payload.generatedAt !== "string") return false;
  const generatedMs = Date.parse(payload.generatedAt);
  if (!Number.isFinite(generatedMs) || nowMs - generatedMs > STALE_CACHE_SECONDS * 1000) return false;
  if (Array.isArray(payload.events) && payload.events.length > 0) {
    const latestEventMs = Math.max(...payload.events.map(e => Date.parse(e?.scheduledAt || "")).filter(Number.isFinite));
    if (Number.isFinite(latestEventMs) && nowMs > latestEventMs + STALE_CACHE_SECONDS * 1000) return false;
  }
  return true;
}

async function fetchUpstreamOnce() {
  let upstream;
  try {
    upstream = await fetch(UPSTREAM, {
      headers: { "User-Agent": "Mozilla/5.0 (compatible; PersonalMacroCalendar/3.0)", Accept: "application/json" },
      signal: AbortSignal.timeout(15000),
    });
  } catch (error) {
    const isTimeout = error?.name === "TimeoutError" || error?.name === "AbortError";
    throw new CalendarError(isTimeout ? "upstream_timeout" : "upstream_network_error", String(error?.message || ""));
  }
  if (!upstream.ok) {
    if (upstream.body) await upstream.body.cancel();
    throw new CalendarError(`upstream_http_${upstream.status}`, `HTTP ${upstream.status}`);
  }
  let raw;
  try {
    raw = await upstream.json();
  } catch (error) {
    throw new CalendarError("upstream_json_parse_error", String(error?.message || ""));
  }
  try {
    return await buildPayload(raw);
  } catch (error) {
    throw new CalendarError("payload_build_error", String(error?.message || ""));
  }
}

async function fetchUpstreamWithRetry() {
  try {
    return await fetchUpstreamOnce();
  } catch (firstError) {
    const retryable = firstError instanceof CalendarError && (
      firstError.code === "upstream_timeout" ||
      firstError.code === "upstream_network_error" ||
      firstError.code === "upstream_http_429" ||
      /^upstream_http_5\d\d$/.test(firstError.code)
    );
    if (!retryable) throw firstError;
    await new Promise(resolve => setTimeout(resolve, 400));
    return await fetchUpstreamOnce();
  }
}

export default {
  // 处理预检及 GET、HEAD 请求，其他方法返回不允许。
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
    if (!["GET", "HEAD"].includes(request.method)) {
      return new Response("Method not allowed", { status: 405, headers: { ...CORS, Allow: "GET, HEAD, OPTIONS" } });
    }
    // One key per Worker host, regardless of path/query; cache-busting cannot bypass the edge cache.
    // 同一 Worker 主机共用缓存键，查询参数无法绕过边缘缓存。
    const origin = new URL(`/macro-calendar-${CACHE_VERSION}`, request.url).origin;
    const cacheKey = new Request(`${origin}/macro-calendar-${CACHE_VERSION}`);
    const staleKey = new Request(`${origin}/macro-calendar-stale-${CACHE_VERSION}`);
    const cache = caches.default;
    let response = null;
    try {
      response = await cache.match(cacheKey);
    } catch (error) {
      console.warn(JSON.stringify({ event: "macro_calendar_cache_read_error", message: String(error?.message || error) }));
    }

    // 缓存未命中时请求上游（短暂失败重试一次），成功后分别写入 6 小时正常缓存与 48 小时备用缓存。
    if (!response) {
      try {
        const payload = await fetchUpstreamWithRetry();
        response = jsonResponse(payload, 200, `public, max-age=300, s-maxage=${CACHE_SECONDS}`);
        // 缓存写入失败不影响已成功获取的日历返回。
        try {
          await cache.put(cacheKey, response.clone());
          const staleResponse = jsonResponse(payload, 200, `public, max-age=300, s-maxage=${STALE_CACHE_SECONDS}`);
          await cache.put(staleKey, staleResponse);
        } catch (cacheError) {
          console.warn(JSON.stringify({ event: "macro_calendar_cache_write_error", message: String(cacheError?.message || cacheError) }));
        }
      } catch (error) {
        const code = error instanceof CalendarError ? error.code : "unknown_error";
        const detail = error instanceof CalendarError ? error.detail : String(error?.message || error);
        console.error(JSON.stringify({ event: "macro_calendar_upstream_error", error: code, detail }));

        // 上游失败时尝试回退到 48 小时内有效周期的旧日历，并标注更新时间。
        let fallbackPayload = null;
        try {
          const cachedStale = await cache.match(staleKey);
          if (cachedStale) {
            const candidate = await cachedStale.json();
            if (isStaleBackupValid(candidate)) fallbackPayload = candidate;
          }
        } catch (staleError) {
          console.warn(JSON.stringify({ event: "macro_calendar_stale_read_error", message: String(staleError?.message || staleError) }));
        }

        if (fallbackPayload) {
          response = jsonResponse({
            ...fallbackPayload,
            status: "stale",
            staleFallback: true,
            lastUpdatedAt: fallbackPayload.generatedAt,
            fallbackError: code,
          }, 200, "public, max-age=60");
        } else {
          // 上游失败且无可用旧缓存时返回不可用状态，且不缓存错误响应。
          response = jsonResponse({ schemaVersion: 2, status: "unavailable", error: code, events: [],
            message: "Forex Factory 日历暂时不可用，请稍后重试。" }, 502, "no-store");
        }
      }
    }
    return request.method === "HEAD" ? new Response(null, { status: response.status, headers: response.headers }) : response;
  },
};
