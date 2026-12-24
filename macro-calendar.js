(function () {
  // 部署 cloudflare/us-macro-calendar/worker.js 后，只需在这里填写最终 HTTPS 地址。
  const MACRO_CALENDAR_WORKER_URL = "https://update-us-calender.sth9z8wwrp.workers.dev/";
  const MODEL = window.MacroCalendarModel;
  const HORIZON_DAYS = 7;
  const RELEASE_LOOKBACK_DAYS = 2;
  const POLICY_LOOKBACK_DAYS = RELEASE_LOOKBACK_DAYS;
  const CATEGORY_LABELS = {
    inflation: "通胀",
    prices: "价格",
    jobs: "就业",
    growth: "增长/消费",
    consumption: "增长/消费",
    fed: "美联储",
    manufacturing: "景气",
    external: "外贸",
    credit: "货币信贷",
    activity: "经济活动",
    housing: "房地产",
    monetary_policy: "利率",
    reserves: "外储",
    fiscal: "财政",
    profits: "工业利润",
    policy_meeting: "经济政策会议",
    party_plenum: "中央全会",
  };
  const COUNTRY_LABELS = { US: "美国" };

  const state = {
    events: [],
    country: "US",
    dataStatus: "unknown",
    failedSources: [],
    policyEventsUpdatedAt: null,
    generatedAt: null,
  };

  const eventList = document.querySelector("[data-calendar-events]");
  const status = document.querySelector("[data-calendar-status]");
  const filterButtons = Array.from(
    document.querySelectorAll("[data-macro-country]")
  );

  if (!eventList || !status || !MODEL) {
    return;
  }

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
    const date = MODEL.parseShanghaiDay(day);
    if (!date) {
      return "日期待定";
    }
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "long",
      day: "numeric",
      weekday: "short",
    }).format(date);
  }

  function formatShortDay(day) {
    const date = MODEL.parseShanghaiDay(day);
    if (!date) {
      return "待定";
    }
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "numeric",
      day: "numeric",
    }).format(date);
  }

  function formatExpectedWindow(windowValue) {
    if (!windowValue || !windowValue.start) {
      return "日期待定";
    }
    const start = formatShortDay(windowValue.start);
    const end = windowValue.end ? formatShortDay(windowValue.end) : start;
    return start === end ? `预计 ${start}` : `预计 ${start}—${end}`;
  }

  function escapeHtml(value) {
    const node = document.createElement("span");
    node.textContent = String(value == null ? "" : value);
    return node.innerHTML;
  }

  function getImportanceStars(event) {
    const stars = Number(event.stars);
    if (Number.isInteger(stars) && stars >= 1 && stars <= 5) {
      return stars;
    }
    return {
      critical: 5,
      high: 4,
      medium: 3,
      low: 2,
      background: 1,
    }[event.importance] || 3;
  }

  function renderImportance(event) {
    const stars = getImportanceStars(event);
    const level = stars >= 4 ? "high" : stars === 3 ? "medium" : "low";
    const label = stars >= 4 ? "高影响" : stars === 3 ? "中影响" : "低影响";
    return `<span class="macro-impact macro-impact-${level}" role="img" aria-label="${label}" title="${label}"><i aria-hidden="true"></i></span>`;
  }

  function formatPeriod(period) {
    if (!period) {
      return "";
    }
    const isoMonth = period.match(/^(\d{4})-(\d{2})$/);
    if (isoMonth) {
      return `${isoMonth[1]}年${Number(isoMonth[2])}月`;
    }
    const cumulative = period.match(/^(\d{4})-01\/(\d{2})$/);
    if (cumulative) {
      return `${cumulative[1]}年1—${Number(cumulative[2])}月`;
    }
    const englishMonth = period.match(
      /^(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})$/
    );
    if (englishMonth) {
      const monthNumber = [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
      ].indexOf(englishMonth[1]);
      return `${englishMonth[2]}年${monthNumber + 1}月`;
    }
    const quarter = period.match(/^Q([1-4])\s+(\d{4})$/);
    if (quarter) {
      return `${quarter[2]}年${quarter[1]}季度`;
    }
    return period;
  }

  function formatMetricValue(value, unit) {
    if (value === null || value === undefined || value === "") {
      return "";
    }
    const text = String(value);
    if (!unit || text.includes(unit)) {
      return text;
    }
    return `${text}${unit}`;
  }

  function splitCompositeMetric(value) {
    if (typeof value !== "string" || !value.includes(" · ")) {
      return null;
    }
    const entries = value.split(" · ").map((part) => {
      const match = part.trim().match(/^(.+?)\s+([-+−]?\d[\d,.]*%?|—)$/u);
      return match ? [match[1].trim(), match[2].trim()] : null;
    });
    return entries.every(Boolean) ? new Map(entries) : null;
  }

  function displayMetrics(event) {
    const metrics = Array.isArray(event.metrics) ? event.metrics : [];
    if (metrics.length !== 1 || (metrics[0].label || "综合值") !== "综合值") {
      return metrics;
    }
    const metric = metrics[0];
    const parts = {
      forecast: splitCompositeMetric(metric.forecast),
      previous: splitCompositeMetric(metric.previous),
    };
    const labels = [...new Set(Object.values(parts).flatMap((values) =>
      values ? [...values.keys()] : []
    ))];
    if (labels.length < 2) {
      return metrics;
    }
    return labels.map((label) => ({
      label,
      forecast: parts.forecast?.get(label) || null,
      previous: parts.previous?.get(label) || null,
      unit: "",
    }));
  }

  function renderMetrics(event) {
    const displayRows = displayMetrics(event);
    if (!displayRows.length) {
      return "";
    }
    const metrics = displayRows
      .map((metric) => {
        if (![metric.forecast, metric.previous].some(
          (value) => value !== null && value !== undefined && value !== ""
        )) {
          return "";
        }
        const value = (value, className, label) => `<strong class="${className}" data-label="${label}">${escapeHtml(
          value === null || value === undefined || value === "" ? "—" : formatMetricValue(value, metric.unit)
        )}</strong>`;
        return `<div class="macro-metric macro-metric-columns-3"><span class="macro-metric-label">${escapeHtml(metric.label || "综合值")}</span>${value(metric.forecast, "macro-result-forecast", "预期")}${value(metric.previous, "macro-result-previous", "前值")}</div>`;
      })
      .filter(Boolean);
    if (!metrics.length) {
      return "";
    }
    return `<div class="macro-event-results" aria-label="预期与前值">${metrics.join(
      ""
    )}</div>`;
  }

  function eventDatePresentation(event) {
    if (event.dateStatus === "date_tbd" && !event.expectedWindow) {
      return { date: "日期待定", time: "—" };
    }
    if (event.dateStatus === "expected_window" && event.expectedWindow) {
      return {
        date: formatExpectedWindow(event.expectedWindow),
        time: "窗口",
      };
    }
    const day = MODEL.eventDisplayDay(event);
    const time = event.scheduledAt
      ? event.scheduledAt.slice(11, 16)
      : event.eventType === "policy_event"
      ? "时间未公开"
      : "待定";
    return { date: formatCnDate(day), time };
  }

  function isWindowEvent(event) {
    return Boolean(
      event &&
        event.dateStatus === "expected_window" &&
        event.expectedWindow &&
        event.expectedWindow.start
    );
  }

  function eventStatusBadge(event) {
    return MODEL.dayDistance(event, todayShanghai()) === 0
      ? '<small class="macro-upcoming-badge">今日日程</small>' : "";
  }

  function visibleEvents(country, eventType) {
    const events = MODEL.visibleEvents(state.events, {
      country,
      eventType,
      today: todayShanghai(),
      lookbackDays:
        eventType === "policy_event" ? POLICY_LOOKBACK_DAYS : RELEASE_LOOKBACK_DAYS,
      horizonDays: HORIZON_DAYS,
    });
    return events;
  }

  function updateFilterCounts() {
    const allWindowEvents = MODEL.sortEvents([
      ...visibleEvents("ALL", "data"),
      ...visibleEvents("ALL", "policy_event"),
    ]);
    const counts = {
      ALL: allWindowEvents.length,
      CN: allWindowEvents.filter((event) => event.country === "CN").length,
      US: allWindowEvents.filter((event) => event.country === "US").length,
    };
    filterButtons.forEach((button) => {
      const country = button.dataset.macroCountry;
      const count = button.querySelector("[data-filter-count]");
      button.setAttribute("aria-pressed", String(country === state.country));
      button.classList.toggle("is-active", country === state.country);
      if (count) {
        count.textContent = String(counts[country] || 0);
      }
    });
  }

  function renderStatus(dataEvents, policyEvents) {
    const events = [...dataEvents, ...policyEvents];
    if (!state.events.length) {
      status.textContent = "暂时没有可显示的宏观事件。";
      status.dataset.state = "empty";
      return;
    }
    const updatedAt = state.generatedAt
      ? new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(state.generatedAt))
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

  function renderPolicyDetails(event) {
    const summary = event.summary
      ? `<p class="macro-policy-summary">${escapeHtml(event.summary)}</p>`
      : "";
    const scheduleNote = event.scheduleNote
      ? `<small class="macro-policy-schedule">${escapeHtml(event.scheduleNote)}</small>`
      : "";
    const outcomeUrl = event.outcomeUrl || event.sourceUrl;
    const outcomeLink = outcomeUrl
      ? `<a class="macro-policy-outcome" href="${escapeHtml(
          outcomeUrl
        )}" target="_blank" rel="noreferrer">${escapeHtml(
          event.outcomeLabel || "查看官方通稿"
        )}</a>`
      : "";
    return `<div class="macro-policy-details">${summary}${scheduleNote}${outcomeLink}</div>`;
  }

  function renderCalendarItem(event) {
    const item = document.createElement("article");
    const eventType = event.eventType || "data";
    item.className = `macro-event macro-event-${escapeHtml(
      event.category || "macro"
    )} macro-event-type-${escapeHtml(eventType)} macro-country-${String(
      event.country || ""
    ).toLowerCase()}`;
    const date = eventDatePresentation(event);
    const sourceUrl = event.sourceUrl || "#";
    const primaryUrl = sourceUrl;
    const sourceLabel = "Forex Factory ↗";
    const fallbackLink = event.fallbackSourceUrl
      ? `<a class="macro-fallback-link" href="${escapeHtml(
          event.fallbackSourceUrl
        )}" target="_blank" rel="noreferrer">${escapeHtml(
          event.fallbackSourceLabel || "备用官方源"
        )}</a>`
      : "";
    const period = formatPeriod(event.period);
    const title = period ? `${event.title} ${period}` : event.title;
    const content =
      eventType === "policy_event"
        ? renderPolicyDetails(event)
        : renderMetrics(event);
    item.innerHTML = `
      <div class="macro-date">
        <span>${escapeHtml(date.date)}</span>
        <strong>${escapeHtml(date.time)}</strong>
        ${eventStatusBadge(event)}
      </div>
      <div class="macro-event-body">
        <div class="macro-event-summary">
          <div class="macro-event-heading">
            ${renderImportance(event)}
            <a class="macro-event-name" href="${escapeHtml(
              primaryUrl
            )}" target="_blank" rel="noreferrer">${escapeHtml(title)}</a>
          </div>
          <div class="macro-event-meta">
            ${event.source ? `<a class="macro-source-link" href="${escapeHtml(primaryUrl)}" target="_blank" rel="noreferrer" title="${escapeHtml(event.source)}">${escapeHtml(sourceLabel)}</a>` : ""}
            ${fallbackLink}
          </div>
        </div>
        <div class="macro-event-main">
          ${content}
        </div>
      </div>
    `;
    return item;
  }

  function renderEventGroup(fragment, title, events, eventType) {
    if (!events.length) {
      return;
    }
    const group = document.createElement("section");
    group.className = `macro-calendar-group macro-calendar-group-${eventType}`;
    const heading = document.createElement("div");
    heading.className = "macro-calendar-group-head";
    heading.innerHTML = `<h3>${escapeHtml(title)}</h3><span>${events.length} 项</span>`;
    const list = document.createElement("div");
    list.className = "macro-calendar-group-list";
    events.forEach((event) => list.append(renderCalendarItem(event)));
    const tableHead = document.createElement("div");
    tableHead.className = "macro-calendar-table-head";
    tableHead.setAttribute("aria-hidden", "true");
    tableHead.innerHTML = "<span>北京时间</span><span>事件 / 指标</span><span>预期</span><span>前值</span>";
    group.append(heading, tableHead, list);
    fragment.append(group);
  }

  function renderEvents() {
    const dataEvents = visibleEvents(state.country, "data");
    const scheduledDataEvents = dataEvents.filter((event) => !isWindowEvent(event));
    const windowDataEvents = dataEvents.filter(isWindowEvent);
    const policyEvents = visibleEvents(state.country, "policy_event");
    const events = MODEL.sortEvents([...scheduledDataEvents, ...policyEvents, ...windowDataEvents]);
    eventList.innerHTML = "";
    renderStatus(dataEvents, policyEvents);
    updateFilterCounts();

    if (!events.length) {
      const empty = document.createElement("p");
      empty.className = "macro-empty";
      empty.textContent = `最近 ${RELEASE_LOOKBACK_DAYS} 天及未来 ${HORIZON_DAYS} 天暂无重点日程。`;
      eventList.append(empty);
      return;
    }

    const fragment = document.createDocumentFragment();
    renderEventGroup(
      fragment,
      "美国宏观事件",
      MODEL.sortEvents([...scheduledDataEvents, ...policyEvents]),
      "data"
    );
    if (windowDataEvents.length) {
      renderEventGroup(
        fragment,
        "发布时间窗口待定",
        windowDataEvents,
        "expected-window"
      );
    }
    eventList.append(fragment);
  }

  filterButtons.forEach((button) => {
    button.addEventListener("click", () => {
      state.country = button.dataset.macroCountry || "ALL";
      renderEvents();
    });
  });

  function loadCalendar() {
    if (!MACRO_CALENDAR_WORKER_URL) {
      status.textContent = "日历代理尚未配置。";
      status.dataset.state = "notice";
      return Promise.resolve();
    }
    return fetch(MACRO_CALENDAR_WORKER_URL)
    .then((response) => {
      if (!response.ok) {
        throw new Error(`Calendar request failed: ${response.status}`);
      }
      return response.json();
    })
    .then((payload) => {
      const normalized = MODEL.normalizePayload(payload);
      state.events = normalized.events;
      state.dataStatus = normalized.status;
      state.failedSources = normalized.failedSources || [];
      state.policyEventsUpdatedAt = normalized.policyEventsUpdatedAt;
      state.generatedAt = normalized.generatedAt;
      renderEvents();
    })
    .catch(() => {
      status.textContent = "日历暂时不可用，请稍后重试。";
      status.dataset.state = "warning";
    });
  }
  loadCalendar();
  setInterval(() => { if (!document.hidden) loadCalendar(); }, 30 * 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) loadCalendar(); });
})();

