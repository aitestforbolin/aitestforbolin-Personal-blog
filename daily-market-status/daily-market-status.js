(function () {
  "use strict";

  const root = document.querySelector("[data-daily-status]");
  if (!root) return;
  const briefing = globalThis.BolinXCopy;
  const {number, change, tone, escapeHtml, assetReading} = briefing;
  const query = (selector) => root.querySelector(selector);
  const previewMode = new URLSearchParams(window.location.search).get("preview") === "1";

  function shortDate(date, reference) {
    if (!date) return "";
    const [year, month, day] = date.split("-");
    return (year === reference?.slice(0, 4) ? "" : year + "年") + Number(month) + "月" + Number(day) + "日";
  }

  function coreIndices(markets) {
    return briefing.core.map(([id, label]) => {
      const row = markets.get(id);
      if (!row) return "";
      return '<article class="core-index"><span class="core-index-name">' + escapeHtml(label) +
        '</span><div class="core-reading"><strong class="core-price">' + number(row.price) +
        '</strong><span class="quote-change is-' + tone(row.changePercent) + '">' +
        change(row.changePercent) + '</span></div></article>';
    }).join("");
  }

  function sectorGroups(markets) {
    return briefing.sectors.map(([title, group]) => {
      const rows = group.map(([id, label]) => ({
        id,
        label: label.match(/（(.+)）$/)?.[1] || label,
        move: markets.get(id)?.changePercent,
      }));
      const validMoves = rows.map(({move}) => move).filter(Number.isFinite);
      const average = validMoves.length
        ? validMoves.reduce((sum, move) => sum + move, 0) / validMoves.length
        : null;

      rows.sort((a, b) => {
        if (!Number.isFinite(a.move)) return Number.isFinite(b.move) ? 1 : 0;
        if (!Number.isFinite(b.move)) return -1;
        return b.move - a.move;
      });

      const items = rows.map(({id, label, move}) => {
        const prominent = Number.isFinite(move) && Math.abs(move) >= 2 ? " is-prominent" : "";
        return '<div class="sector-row"><dt title="' + escapeHtml(id) + '">' +
          escapeHtml(label) + '</dt><dd class="sector-pill is-' + tone(move) + prominent + '">' +
          change(move) + '</dd></div>';
      }).join("");

      return '<section class="sector-group"><header class="sector-group-heading"><h4>' +
        escapeHtml(title) + '</h4><span class="sector-average">均值 ' + change(average) +
        '</span></header><dl class="sector-list">' + items + '</dl></section>';
    }).join("");
  }

  // 渲染宏观资产：展示前一根有效日线收盘价与最新有效日线收盘价
  function macroGrid(config, rows) {
    const items = config.map(([id, label]) => {
      const row = rows.get(id);
      if (!row) return "";

      const reading = assetReading(row);
      const session = row.session;
      let value = reading.value;

      // startPrice / endPrice 沿用现有字段名，分别代表前收与最新收盘价
      if (session?.available === true && Number.isFinite(session.startPrice) &&
          Number.isFinite(session.endPrice)) {
        const formatPrice = (price) => row.unit === "yield"
          ? number(price, 3) + "%"
          : (row.unit === "USD" ? "$" : "") + number(price);
        const hasDailyDates = Boolean(session.previousCloseDate && session.priceDate);
        const startTitle = hasDailyDates ? "前一根有效日线收盘价" : "当前数据区间起点";
        const endTitle = hasDailyDates ? "最新有效日线收盘价" : "当前数据区间终点";
        value = '<span title="' + startTitle + '">' + formatPrice(session.startPrice) +
          '</span><span class="macro-range-arrow" aria-label="至"> → </span><span title="' + endTitle + '">' +
          formatPrice(session.endPrice) + '</span>';
      }

      // 展示计算涨跌幅所使用的两根有效日线日期
      const dailyTiming = session?.available === true &&
          session.previousCloseDate && session.priceDate
        ? "日线 " + shortDate(session.previousCloseDate, session.priceDate) +
          " → " + shortDate(session.priceDate, session.priceDate)
        : "";
      const detail = [row.provider, row.symbol, dailyTiming].filter(Boolean).join(" · ");

      return '<article class="macro-row"><div class="macro-name">' + escapeHtml(label) +
        (detail ? '<small class="macro-symbol">' + escapeHtml(detail) + '</small>' : "") +
        '</div><div class="macro-value">' + value + '</div><div class="macro-change is-' +
        reading.direction + '">' + reading.change + '</div></article>';
    }).join("");

    if (!items) return '<p class="briefing-note">此期未收录。</p>';
    return '<div class="macro-grid">' + items + '</div>';
  }

  function groupedDates(config, rows, labelFor) {
    const labels = new Map();
    for (const [id, name] of config) {
      const row = rows.get(id);
      const label = row && labelFor(row);
      if (!label) continue;
      if (!labels.has(label)) labels.set(label, []);
      labels.get(label).push(name);
    }
    return [...labels].map(([date, names]) =>
      labels.size === 1 ? date : date + " " + names.join("、")
    ).join("；");
  }

  function utcDailyBoundary(date, reference) {
    if (!date) return "";
    const next = new Date(date + "T00:00:00Z");
    next.setUTCDate(next.getUTCDate() + 1);
    if (!Number.isFinite(next.getTime())) return "";
    return shortDate(next.toISOString().slice(0, 10), reference) + " 08:00";
  }

  // 展示宏观资产统一采用日线收盘价后的数据口径与完整性
  function renderMacroTiming(assets, config) {
    const timing = query("[data-macro-timing]");

    // 统计成功取得有效日线数据的资产数量
    const available = config
      .map(([id]) => assets.get(id))
      .filter((row) => row?.session?.available === true);
    const dailyAvailable = available.filter((row) =>
      row.session.previousCloseDate && row.session.priceDate
    );
    const dailyMode = available.length > 0 && dailyAvailable.length === available.length;

    // 新版日线数据包上线前，避免把旧版盘中区间误标为日线收盘价
    const notes = dailyMode ? [
      ["采样方式", "所有宏观资产统一使用 Yahoo Finance 1d 日线收盘价，涨跌幅根据最近两根有效日线的 Close 计算。"],
      ["日期口径", "各资产按照 Yahoo Finance 返回的日线日期处理，不强制与美股交易日对齐。"],
      ["无效数据", "空值日线不参与计算，向前寻找最近两根有效日线。"],
      ["数据完整性", dailyAvailable.length + "/" + config.length + " 项宏观资产成功取得有效日线数据。"],
      ["美债收益率", "同时显示收益率变化（基点）及相对百分比变化。"],
    ] : [
      ["当前数据包", "尚未包含完整的日线日期字段；新版本数据包生成后，页面将自动切换为标准日线收盘口径。"],
      ["数据完整性", available.length + "/" + config.length + " 项宏观资产取得当前版本数据。"],
    ];

    timing.innerHTML = '<details><summary>数据口径与对比时点</summary><div class="macro-timing-body"><dl>' +
      notes.map(([label, value]) => '<div><dt>' + escapeHtml(label) + '</dt><dd>' +
        escapeHtml(value) + '</dd></div>').join("") + '</dl></div></details>';
    timing.hidden = false;
  }

  function render(snapshot) {
    const {markets, assets, macroConfig} = briefing.readSnapshot(snapshot);
    query("[data-page-date]").textContent = "美股交易日 " + shortDate(snapshot.asOf, snapshot.asOf);
    query("[data-page-state]").textContent = (previewMode ? "预览版 · " : "发布于 ") + briefing.publishedDate(snapshot);
    query("[data-indices]").innerHTML = coreIndices(markets);
    query("[data-sectors]").innerHTML = sectorGroups(markets);
    query("[data-macro]").innerHTML = macroGrid(macroConfig, assets);

    query("#macro-assets-title").textContent = "宏观资产价格";
    const availableMacroRows = [...assets.values()].filter((row) => row.session?.available === true);
    const dailyMacroRows = availableMacroRows.filter((row) =>
      row.session.previousCloseDate && row.session.priceDate
    );
    const macroNote = query("[data-macro-note]");
    if (macroNote) {
      macroNote.textContent = availableMacroRows.length > 0 &&
        dailyMacroRows.length === availableMacroRows.length
        ? "Yahoo Finance · 各资产按自身日线日期计算"
        : "Yahoo Finance · 宏观资产数据口径见下方说明";
    }
    renderMacroTiming(assets, macroConfig);

    query("[data-view]").innerHTML = (snapshot.view || []).map((text) =>
      "<p>" + escapeHtml(text) + "</p>").join("");
    query("[data-verdict]").textContent = snapshot.verdict || "";

    for (const selector of ["[data-copy-body]", "[data-copy-x]"]) {
      const button = query(selector);
      button.disabled = false;
      button.addEventListener("click", async () => {
        const status = query("[data-copy-status]");
        try {
          await briefing.copy(briefing.build(snapshot));
          status.textContent = selector === "[data-copy-x]" ? "X 长帖已复制" : "正文已复制";
          status.dataset.level = "success";
        } catch {
          status.textContent = "复制失败";
          status.dataset.level = "error";
        }
      });
    }
  }

  fetch(previewMode ? "../data/daily-market-status-preview.json" : "../data/daily-market-status.json", {cache: "no-cache"})
    .then((response) => {
      if (!response.ok) throw new Error("Briefing unavailable");
      return response.json();
    })
    .then(render)
    .catch(() => {
      query("[data-page-state]").textContent = "早报载入失败";
    });
})();
