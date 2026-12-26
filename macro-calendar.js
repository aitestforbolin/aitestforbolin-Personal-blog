(function (root) {
  const MACRO_CALENDAR_WORKER_URL = "https://update-us-calender.sth9z8wwrp.workers.dev/";
  const DAY_MS = 86400000;
  const HORIZON_DAYS = 7;
  const LOOKBACK_DAYS = 2;
  const REFRESH_INTERVAL_MS = 30 * 60 * 1000;

  function normalizePayload(payload) {
    if (Array.isArray(payload)) {
      return { status: "legacy", generatedAt: null, events: payload };
    }
    return {
      status: payload && payload.status ? payload.status : "unknown",
      generatedAt: payload && payload.generatedAt ? payload.generatedAt : null,
      events: payload && Array.isArray(payload.events) ? payload.events : [],
    };
  }

  function parseShanghaiDay(day) {
    if (!day) return null;
    const date = new Date(`${day}T00:00:00+08:00`);
    return Number.isNaN(date.getTime()) ? null : date;
  }

  function eventDisplayDay(event) {
    if (event && event.scheduledAt) return event.scheduledAt.slice(0, 10);
    if (event && event.eventDate) return event.eventDate;
    return null;
  }

  function eventSortTimestamp(event) {
    if (event && event.scheduledAt) {
      const parsed = Date.parse(event.scheduledAt);
      if (!Number.isNaN(parsed)) return parsed;
    }
    const parsedDay = parseShanghaiDay(eventDisplayDay(event));
    return parsedDay ? parsedDay.getTime() : Number.POSITIVE_INFINITY;
  }

  function dayDistance(event, today) {
    const eventDate = parseShanghaiDay(eventDisplayDay(event));
    const todayDate = parseShanghaiDay(today);
    if (!eventDate || !todayDate) return Number.POSITIVE_INFINITY;
    return Math.round((eventDate.getTime() - todayDate.getTime()) / DAY_MS);
  }

  function sortEvents(events) {
    return [...events].sort((a, b) => {
      const diff = eventSortTimestamp(a) - eventSortTimestamp(b);
      return diff !== 0 ? diff : String(a.id || "").localeCompare(String(b.id || ""));
    });
  }

  function visibleEvents(events, { today, lookbackDays = LOOKBACK_DAYS, horizonDays = HORIZON_DAYS }) {
    if (!parseShanghaiDay(today)) return [];
    return sortEvents(
      events.filter((event) => {
        if (!event || (event.country && event.country !== "US")) return false;
        const distance = dayDistance(event, today);
        return distance >= -lookbackDays && distance <= horizonDays;
      })
    );
  }

  const model = {
    normalizePayload,
    parseShanghaiDay,
    eventDisplayDay,
    eventSortTimestamp,
    dayDistance,
    sortEvents,
    visibleEvents,
  };

  if (typeof module === "object" && module.exports) {
    module.exports = model;
  }
  root.MacroCalendarModel = model;

  if (typeof document === "undefined") return;

  const eventList = document.querySelector("[data-calendar-events]");
  const status = document.querySelector("[data-calendar-status]");
  if (!eventList || !status) return;

  const state = {
    events: [],
    dataStatus: "unknown",
    generatedAt: null,
  };

  function todayShanghai() {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(new Date());
    const values = Object.fromEntries(parts.map((part) => [part.type, part.value]));
    return `${values.year}-${values.month}-${values.day}`;
  }

  function formatCnDate(day) {
    const date = parseShanghaiDay(day);
    if (!date) return "日期待定";
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "long",
      day: "numeric",
      weekday: "short",
    }).format(date);
  }

  function escapeHtml(value) {
    const node = document.createElement("span");
    node.textContent = String(value == null ? "" : value);
    return node.innerHTML;
  }

  function renderImportance(event) {
    const stars = Number(event.stars);
    const score = Number.isInteger(stars) && stars >= 1 && stars <= 5
      ? stars
      : { critical: 5, high: 4, medium: 3, low: 2, background: 1 }[event.importance] || 3;
    const level = score >= 4 ? "high" : score === 3 ? "medium" : "low";
    const label = score >= 4 ? "高影响" : score === 3 ? "中影响" : "低影响";
    return `<span class="macro-impact macro-impact-${level}" role="img" aria-label="${label}" title="${label}"><i aria-hidden="true"></i></span>`;
  }

  function formatMetricValue(value, unit) {
    if (value === null || value === undefined || value === "") return "—";
    const text = String(value);
    return !unit || text.includes(unit) ? text : `${text}${unit}`;
  }

  function renderMetrics(event) {
    const rows = Array.isArray(event.metrics) ? event.metrics : [];
    const html = rows
      .filter((m) => [m.forecast, m.previous].some((v) => v !== null && v !== undefined && v !== ""))
      .map((m) => (
        `<div class="macro-metric macro-metric-columns-3">` +
        `<span class="macro-metric-label">${escapeHtml(m.label || "综合值")}</span>` +
        `<strong class="macro-result-forecast" data-label="预期">${escapeHtml(formatMetricValue(m.forecast, m.unit))}</strong>` +
        `<strong class="macro-result-previous" data-label="前值">${escapeHtml(formatMetricValue(m.previous, m.unit))}</strong>` +
        `</div>`
      ))
      .join("");
    return html ? `<div class="macro-event-results" aria-label="预期与前值">${html}</div>` : "";
  }

  function renderStatus(events) {
    if (!state.events.length) {
      status.textContent = "暂时没有可显示的宏观事件。";
      status.dataset.state = "empty";
      return;
    }
    const updatedAt = state.generatedAt
      ? new Intl.DateTimeFormat("zh-CN", {
          timeZone: "Asia/Shanghai",
          month: "numeric",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        }).format(new Date(state.generatedAt))
      : "刚刚";
    if (state.dataStatus === "stale") {
      status.textContent = `上游日历暂时异常，当前展示备用缓存 · 更新于 ${updatedAt}（北京时间）；仅展示日程、预期与前值。`;
      status.dataset.state = "warning";
      return;
    }
    status.textContent = events.length
      ? `Forex Factory 重点日历（含宏观看板关注指标）· 更新于 ${updatedAt}（北京时间）；仅展示日程、预期与前值。`
      : `更新于 ${updatedAt}（北京时间）；当前展示窗口暂无重点事项。`;
    status.dataset.state = events.length ? "notice" : "empty";
  }

  function renderCalendarItem(event, today) {
    const item = document.createElement("article");
    item.className = `macro-event macro-event-${escapeHtml(event.category || "macro")} macro-event-type-data macro-country-us`;
    const dateText = formatCnDate(eventDisplayDay(event));
    const timeText = event.scheduledAt ? event.scheduledAt.slice(11, 16) : "待定";
    const todayBadge = dayDistance(event, today) === 0 ? '<small class="macro-upcoming-badge">今日日程</small>' : "";
    const sourceUrl = event.sourceUrl || "#";
    item.innerHTML = `
      <div class="macro-date">
        <span>${escapeHtml(dateText)}</span>
        <strong>${escapeHtml(timeText)}</strong>
        ${todayBadge}
      </div>
      <div class="macro-event-body">
        <div class="macro-event-summary">
          <div class="macro-event-heading">
            ${renderImportance(event)}
            <a class="macro-event-name" href="${escapeHtml(sourceUrl)}" target="_blank" rel="noreferrer">${escapeHtml(event.title || "")}</a>
          </div>
          <div class="macro-event-meta">
            ${event.source ? `<a class="macro-source-link" href="${escapeHtml(sourceUrl)}" target="_blank" rel="noreferrer" title="${escapeHtml(event.source)}">Forex Factory ↗</a>` : ""}
          </div>
        </div>
        <div class="macro-event-main">
          ${renderMetrics(event)}
        </div>
      </div>
    `;
    return item;
  }

  function renderEvents() {
    const today = todayShanghai();
    const events = visibleEvents(state.events, { today, lookbackDays: LOOKBACK_DAYS, horizonDays: HORIZON_DAYS });
    eventList.innerHTML = "";
    renderStatus(events);

    if (!events.length) {
      const empty = document.createElement("p");
      empty.className = "macro-empty";
      empty.textContent = `最近 ${LOOKBACK_DAYS} 天及未来 ${HORIZON_DAYS} 天暂无重点日程。`;
      eventList.append(empty);
      return;
    }

    const group = document.createElement("section");
    group.className = "macro-calendar-group macro-calendar-group-data";
    const heading = document.createElement("div");
    heading.className = "macro-calendar-group-head";
    heading.innerHTML = `<h3>美国宏观事件</h3><span>${events.length} 项</span>`;
    const tableHead = document.createElement("div");
    tableHead.className = "macro-calendar-table-head";
    tableHead.setAttribute("aria-hidden", "true");
    tableHead.innerHTML = "<span>北京时间</span><span>事件 / 指标</span><span>预期</span><span>前值</span>";
    const list = document.createElement("div");
    list.className = "macro-calendar-group-list";
    events.forEach((event) => list.append(renderCalendarItem(event, today)));
    group.append(heading, tableHead, list);
    eventList.append(group);
  }

  function loadCalendar() {
    if (!MACRO_CALENDAR_WORKER_URL) {
      status.textContent = "日历代理尚未配置。";
      status.dataset.state = "notice";
      return Promise.resolve();
    }
    return fetch(MACRO_CALENDAR_WORKER_URL)
      .then((response) => {
        if (!response.ok) throw new Error(`Calendar request failed: ${response.status}`);
        return response.json();
      })
      .then((payload) => {
        const normalized = normalizePayload(payload);
        state.events = normalized.events;
        state.dataStatus = normalized.status;
        state.generatedAt = normalized.generatedAt;
        renderEvents();
      })
      .catch(() => {
        status.textContent = "日历暂时不可用，请稍后重试。";
        status.dataset.state = "warning";
      });
  }

  loadCalendar();
  setInterval(() => { if (!document.hidden) loadCalendar(); }, REFRESH_INTERVAL_MS);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loadCalendar(); });
})(typeof globalThis !== "undefined" ? globalThis : this);
