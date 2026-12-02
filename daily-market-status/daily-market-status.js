(function () {
  "use strict";

  const root = document.querySelector("[data-daily-status]");
  if (!root) return;
  const briefing = globalThis.BolinXCopy;
  const {number, change, tone, escapeHtml, assetReading} = briefing;
  const query = (selector) => root.querySelector(selector);

  function indexLine(group, markets) {
    const items = group.map(([id, label]) => {
      const row = markets.get(id);
      if (!row) return "";
      return '<span class="pipe-item"><strong>' + escapeHtml(label) + '</strong> ' + number(row.price) +
        ' <span class="is-' + tone(row.changePercent) + '">' + change(row.changePercent) +
        '</span><small class="quote-date">' + escapeHtml(row.priceDate) + '</small></span>';
    }).filter(Boolean);
    return items.join("") || '<p class="method-note">此期未收录。</p>';
  }

  function sectorGroups(markets) {
    return briefing.sectors.map(([title, group]) =>
      '<div class="sector-group"><h4>' + escapeHtml(title) + '</h4><div class="sector-line">' +
      group.map(([id, label]) => {
        const move = markets.get(id)?.changePercent;
        return '<span class="pipe-item">' + escapeHtml(label) + ' <strong class="is-' +
          tone(move) + '">' + change(move) + '</strong></span>';
      }).join("") + '</div></div>'
    ).join("");
  }

  function macroRows(assets, config, legacy) {
    return config.map(([id, label]) => {
      const row = assets.get(id);
      if (!row) return "";
      const reading = assetReading(row);
      const detail = [legacy ? row.provider : null, row.symbol, row.priceDate].filter(Boolean).join(" · ");
      return '<div class="macro-row"><div><strong class="macro-name">' + escapeHtml(label) +
        '</strong><small class="quote-date">' + escapeHtml(detail) + '</small></div>' +
        '<span class="macro-value">' + reading.value + '</span><span class="macro-change is-' +
        reading.direction + '">' + reading.change + '</span></div>';
    }).join("");
  }

  function render(snapshot) {
    const {markets, assets, macroConfig, legacy} = briefing.readSnapshot(snapshot);
    query("[data-page-date]").textContent = "美股交易日 " + snapshot.asOf;
    query("[data-page-state]").textContent = "发布于 " + briefing.publishedDate(snapshot);
    query("[data-indices]").innerHTML = indexLine(briefing.core, markets);
    query("[data-other-indices]").innerHTML = indexLine(briefing.other, markets);
    query("[data-sectors]").innerHTML = sectorGroups(markets);
    query("[data-macro]").innerHTML = macroRows(assets, macroConfig, legacy);
    if (legacy) {
      query("#macro-assets-title").textContent = "｜宏观资产｜往期快照";
      query("[data-macro-note]").textContent = "以下为该期早报刊载的数值和数据日期。";
      query("[data-market-source]").textContent = "已发布收盘数据";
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
        detail.className = "quote-date";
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
