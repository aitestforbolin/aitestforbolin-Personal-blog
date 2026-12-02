(function () {
  "use strict";

  const root = document.querySelector("[data-daily-status]");
  if (!root) return;
  const briefing = globalThis.BolinXCopy;
  const {number, change, tone, escapeHtml, assetReading} = briefing;
  const query = (selector) => root.querySelector(selector);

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

  function marketTape(config, rows, headingId) {
    const items = config.map(([id, label]) => {
      const row = rows.get(id);
      if (!row) return "";
      return '<article class="market-tape-item" role="listitem"><span class="market-tape-name">' +
        escapeHtml(label) + '</span><div class="market-tape-reading"><strong class="market-tape-value">' +
        number(row.price) + '</strong><span class="market-tape-change is-' + tone(row.changePercent) + '">' +
        change(row.changePercent) + '</span></div></article>';
    }).join("");

    if (!items) return '<p class="briefing-note">此期未收录。</p>';
    return '<div class="market-tape" role="list" aria-labelledby="' + headingId + '">' + items + '</div>';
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
      const detail = [row.provider, row.symbol].filter(Boolean).join(" · ");
      return '<article class="macro-row"><div class="macro-name">' + escapeHtml(label) +
        (detail ? '<small class="macro-symbol">' + escapeHtml(detail) + '</small>' : "") +
        '</div><div class="macro-value">' + reading.value + '</div><div class="macro-change is-' +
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
    const comparisonDays = groupedDates(config, assets, (row) =>
      row.previousCloseDate && row.priceDate
        ? shortDate(row.previousCloseDate, asOf) + " → " + shortDate(row.priceDate, asOf)
        : "");
    const btc = assets.get("BTCUSD");
    const btcStart = utcDailyBoundary(btc?.previousCloseDate, asOf);
    const btcEnd = utcDailyBoundary(btc?.priceDate, asOf);
    const notes = [
      comparisonDays && ["对比交易日", comparisonDays],
      ["5Y、10Y、30Y 美债", "常规交易日约美东 15:00（冬令时为次日北京时间 04:00，夏令时为 03:00），提前收市时按当日实际收盘。"],
      btcStart && btcEnd && ["比特币", "北京时间 " + btcStart + " → " + btcEnd + "（UTC 日线截止时间）。"],
      ["美元指数、Brent、黄金", "按 Yahoo 历史日线的收盘值比较。Yahoo 未给出这些收盘值的具体时刻。"],
    ].filter(Boolean);

    timing.innerHTML = '<details><summary>数据口径与对比时点</summary><div class="macro-timing-body"><dl>' +
      notes.map(([label, value]) => '<div><dt>' + escapeHtml(label) + '</dt><dd>' +
        escapeHtml(value) + '</dd></div>').join("") + '</dl></div></details>';
    timing.hidden = false;
  }

  function render(snapshot) {
    const {markets, assets, macroConfig, legacy} = briefing.readSnapshot(snapshot);
    query("[data-page-date]").textContent = "美股交易日 " + shortDate(snapshot.asOf, snapshot.asOf);
    query("[data-page-state]").textContent = "发布于 " + briefing.publishedDate(snapshot);
    query("[data-indices]").innerHTML = coreIndices(markets);
    query("[data-other-indices]").innerHTML = marketTape(briefing.other, markets, "other-indices-title");

    const indexDates = groupedDates(briefing.other, markets, (row) => shortDate(row.priceDate, snapshot.asOf));
    if (indexDates) {
      const detail = query("[data-other-dates]");
      detail.textContent = "收盘日期 · " + indexDates;
      detail.hidden = false;
    }

    query("[data-sectors]").innerHTML = sectorGroups(markets);
    query("[data-macro]").innerHTML = macroGrid(macroConfig, assets);

    if (legacy) {
      query("#macro-assets-title").textContent = "宏观资产｜往期快照";
      query("[data-macro-note]").textContent = "按当期早报刊载的数值展示。";
      query("[data-market-source]").textContent = "已发布收盘数据";
    } else {
      renderMacroTiming(assets, macroConfig, snapshot.asOf);
    }

    const fed = query("[data-fed-watch]");
    const fedLine = briefing.fedLine(snapshot.fedProbability);
    if (fedLine) {
      const label = document.createElement("strong");
      label.textContent = fedLine;
      fed.append(label);
      const source = snapshot.fedProbability.source;
      if (source) {
        const detail = document.createElement("small");
        detail.textContent = source;
        fed.append(detail);
      }
      fed.hidden = false;
    }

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

  fetch("../data/daily-market-status.json", {cache: "no-cache"})
    .then((response) => {
      if (!response.ok) throw new Error("Briefing unavailable");
      return response.json();
    })
    .then(render)
    .catch(() => {
      query("[data-page-state]").textContent = "早报载入失败";
    });
})();
