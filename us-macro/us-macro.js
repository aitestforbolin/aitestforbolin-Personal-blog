// 用途：首页与明细页按同一份配置展示 FRED 实际值，失败时保留缓存并标明状态。
(function () {
  "use strict";
  const homeRoot = document.querySelector("[data-us-macro-home]");
  const pageRoot = document.querySelector("[data-us-macro-page]");
  if (!homeRoot && !pageRoot) return;
  const prefix = pageRoot ? "../" : "";
  let config, currentData, loading = false;

  function escapeHtml(value) {
    return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
  }
  function periodText(value) {
    const match = /^(\d{4})-(\d{2})-\d{2}$/.exec(value || "");
    return match ? `${match[1]}年${Number(match[2])}月` : value || "所属月份待核实";
  }
  function syncTime(value) {
    if (!value || !Number.isFinite(Date.parse(value))) return "尚无成功同步";
    return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(value));
  }
  async function getJson(url) {
    const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(60000) });
    const body = await response.json();
    if (!response.ok && !Array.isArray(body.groups)) throw new Error("data_unavailable");
    return body;
  }

  // 迁移期间只映射所选九项历史实际值，不把旧预期、前值或公布日当作新数据。
  function historicalData(data) {
    const oldCards = (data.groups || []).flatMap(group => group.cards || []);
    if (data.headlinePce) oldCards.push(data.headlinePce);
    return { status: "historical", lastSuccessAt: null, groups: config.groups.map(group => ({ ...group,
      metrics: group.metrics.map(metric => {
        const old = oldCards.find(card => card.id === metric.id);
        return { ...metric, source: old?.source || "历史数据", readings: metric.readings.map(reading => {
          const label = { mom: "MoM", yoy: "YoY", change: "Non-Farm Employment Change", level: "Unemployment Rate" }[reading.id];
          let actual = old?.rows?.find(row => row.label === label)?.actual ?? null;
          if (metric.id === "nfp" && actual !== null) {
            const match = /^([+-]?[\d,.]+)k$/i.exec(String(actual));
            actual = match ? `${Number(match[1].replaceAll(",", "")) > 0 ? "+" : ""}${(Number(match[1].replaceAll(",", "")) / 10).toFixed(1)} 万人` : null;
          }
          return { ...reading, actual, period: old?.period || null, status: "historical" };
        }) };
      }) })) };
  }

  function metricHtml(metric, historical) {
    const readings = metric.readings || [];
    const sharedPeriod = new Set(readings.map(reading => reading.period).filter(Boolean));
    const period = sharedPeriod.size === 1 ? [...sharedPeriod][0] : null;
    const values = readings.map(reading => {
      const stale = reading.status === "stale";
      return `<span class="us-macro-reading">${readings.length > 1 ? `<small>${escapeHtml(reading.label)}</small>` : ""}
        <strong>${reading.actual === null || reading.actual === undefined ? "—" : escapeHtml(reading.actual)}</strong>
        ${!period && reading.period ? `<small>${escapeHtml(periodText(reading.period))}</small>` : ""}
        ${stale ? '<small class="us-macro-stale">上次值</small>' : ""}</span>`;
    }).join("");
    return `<div class="us-macro-home-row">
      <dt><span>${escapeHtml(metric.title)}</span>${readings.length === 1 ? `<small>${escapeHtml(readings[0].label)}</small>` : ""}</dt>
      <dd><span class="us-macro-readings">${values}</span>
        <span class="us-macro-home-period">${escapeHtml(period ? periodText(period) : historical ? "历史数据" : readings.some(reading => reading.actual != null) ? "" : "等待同步")}</span></dd>
    </div>`;
  }

  function render(data) {
    const historical = data.status === "historical";
    const groups = config.groups.map(definition => {
      const received = data.groups?.find(group => group.id === definition.id);
      return { ...definition, metrics: definition.metrics.map(metric => {
        const found = received?.metrics?.find(item => item.id === metric.id);
        return { ...metric, readings: metric.readings.map(reading => {
          const value = found?.readings?.find(item => item.id === reading.id);
          return { ...reading, actual: value?.actual ?? null, period: value?.period ?? null, status: value?.status || "unavailable" };
        }) };
      }) };
    });
    const html = groups.map(group => `<article class="us-macro-home-card" id="macro-${escapeHtml(group.id)}">
      <header class="us-macro-home-card-head"><h3>${escapeHtml(group.title)}</h3></header>
      <dl>${group.metrics.map(metric => metricHtml(metric, historical)).join("")}</dl></article>`).join("");
    const root = homeRoot || pageRoot;
    root.querySelector(homeRoot ? "[data-us-macro-home-grid]" : "[data-us-macro-groups]").innerHTML = html;
    let message;
    if (historical) message = "历史数据 · 自动更新待接通";
    else {
      message = `FRED · ${config.schedule.label}同步 · 最近成功 ${syncTime(data.lastCompleteSuccessAt || data.lastSuccessAt)}（北京时间）`;
      if (data.status === "partial") message += " · 部分指标本轮未同步，保留上次值";
      if (data.status === "stale") message += " · 同步延迟，保留上次值";
      if (data.status === "unavailable") message = "FRED 暂未取得有效数据，等待下次同步";
    }
    root.querySelector("[data-us-macro-updated]").textContent = message;
    if (pageRoot) pageRoot.querySelector("[data-us-macro-quality]").textContent = historical
      ? "当前为迁移前保存的历史实际值；接通后自动替换为 FRED 最新可用值。"
      : "各项数据所属月份分别标注；数值跟随 FRED 最新修订。";
  }

  async function refresh() {
    if (loading) return;
    loading = true;
    try {
      config = await getJson(`${prefix}data/us-macro-config.json`);
      if (!Array.isArray(config.groups)) throw new Error("invalid_config");
      try {
        if (!config.workerUrl) throw new Error("worker_not_configured");
        const data = await getJson(config.workerUrl);
        if (data.schemaVersion !== 3 || !Array.isArray(data.groups)) throw new Error("invalid_data");
        currentData = data;
      } catch {
        currentData = currentData && currentData.status !== "historical" ? { ...currentData, status: "stale" }
          : historicalData(await getJson(`${prefix}data/us-macro-dashboard.json`));
      }
      render(currentData);
    } catch {
      const root = homeRoot || pageRoot;
      root.querySelector("[data-us-macro-updated]").textContent = "宏观数据暂时无法载入，请稍后刷新。";
    } finally { loading = false; }
  }

  refresh();
  // 浏览器只读取已保存的结果；定时采集由 Worker Cron 独立完成。
  setInterval(() => { if (!document.hidden) refresh(); }, 30 * 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();

