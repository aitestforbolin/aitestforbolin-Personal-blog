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

  function macroGrid(config, rows) {
    const items = config.map(([id, label]) => {
      const row = rows.get(id);
      if (!row) return "";
      const reading = assetReading(row);
      const session = row.session;
      let value = reading.value;
      if (session?.available === true && Number.isFinite(session.startPrice) &&
          Number.isFinite(session.endPrice)) {
        const formatPrice = (price) => row.unit === "yield"
          ? number(price, 3) + "%"
          : (row.unit === "USD" ? "$" : "") + number(price);
        value = '<span>' + formatPrice(session.startPrice) +
          '</span><span class="macro-range-arrow" aria-label="到"> → </span><span>' +
          formatPrice(session.endPrice) + '</span>';
      }
      const timeET = (value) => new Intl.DateTimeFormat("en-GB", {
        timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hour12: false
      }).format(new Date(value));
      const yieldTiming = row.unit === "yield" && session?.available === true
        ? "美债常规时段 · 美东 " + timeET(session.startAt) + " → " + timeET(session.endAt)
        : "";
      const detail = [row.provider, row.symbol, yieldTiming].filter(Boolean).join(" · ");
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

  function renderMacroTiming(assets, config, asOf) {
    const timing = query("[data-macro-timing]");
    const rows = config.map(([id, label]) => ({label, row: assets.get(id)}));
    const available = rows.filter(({row}) => row?.session?.available === true);
    const windows = new Map();
    for (const {label, row} of available) {
      const start = row.session.startAt;
      const end = row.session.endAt;
      const key = start.slice(11, 16) + " → " + end.slice(11, 16);
      if (!windows.has(key)) windows.set(key, []);
      windows.get(key).push(label);
    }
    const windowNote = windows.size === 1
      ? "美东 " + [...windows.keys()][0] + "（北京时间 " +
        new Intl.DateTimeFormat("zh-CN", {timeZone:"Asia/Shanghai", hour:"2-digit", minute:"2-digit", hour12:false}).format(new Date(available[0].row.session.startAt)) +
        " → " + new Intl.DateTimeFormat("zh-CN", {timeZone:"Asia/Shanghai", hour:"2-digit", minute:"2-digit", hour12:false}).format(new Date(available[0].row.session.endAt)) + "）。"
      : [...windows].map(([window, labels]) => "美东 " + window + "（" + labels.join("、") + "）").join("；");
    const notes = [
      windows.size > 0 && [windows.size === 1 ? "统一观察窗口" : "实际观察窗口", windowNote],
      ["采样方式", "Yahoo Finance盘中K线：美债收益率按Yahoo自身常规交易时段，使用开盘与末次报价；其他资产使用美股09:30–16:00期间的5分钟数据。各项均保留实际起止时间。"],
      ["数据完整性", available.length + "/" + config.length + " 项资产取得完整区间数据；其余项目不以日线涨跌幅代替。"],
      ["美债收益率", "同时显示收益率变化（基点）及相对百分比变化。"],
    ].filter(Boolean);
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
    renderMacroTiming(assets, macroConfig, snapshot.asOf);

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
