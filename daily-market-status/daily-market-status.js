(function () {
  "use strict";

  const root = document.querySelector("[data-daily-status]");
  if (!root) return;
  const briefing = globalThis.BolinXCopy;
  const {number, change, tone, escapeHtml} = briefing;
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


  function render(snapshot) {
    const {markets} = briefing.readSnapshot(snapshot);
    query("[data-page-date]").textContent = "美股交易日 " + shortDate(snapshot.asOf, snapshot.asOf);
    query("[data-page-state]").textContent = (previewMode ? "预览版 · " : "发布于 ") + briefing.publishedDate(snapshot);
    query("[data-indices]").innerHTML = coreIndices(markets);
    query("[data-sectors]").innerHTML = sectorGroups(markets);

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
