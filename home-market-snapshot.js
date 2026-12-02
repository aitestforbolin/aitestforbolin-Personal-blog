(function () {
  "use strict";

  const root = document.querySelector("[data-market-snapshot]");
  if (!root) return;
  const {readSnapshot, assetReading, escapeHtml} = globalThis.BolinXCopy;
  const grid = root.querySelector("[data-market-snapshot-grid]");
  const status = root.querySelector("[data-market-snapshot-status]");
  const items = [
    ["SPX", "S&P 500", "^GSPC"],
    ["IXIC", "Nasdaq Composite", "^IXIC"],
    ["US05Y", "美国 5 年期美债收益率", "^FVX"],
    ["US10Y", "美国 10 年期美债收益率", "^TNX"],
    ["DXY", "美元指数", "DX-Y.NYB"],
    ["GOLD", "COMEX 黄金期货", "GC=F"],
    ["BRENT", "Brent 原油期货", "BZ=F"],
    ["BTCUSD", "比特币（BTC-USD）", "BTC-USD"],
  ];

  function render(snapshot, statusText) {
    const {markets, assets} = readSnapshot(snapshot);
    grid.innerHTML = items.map(([id, name, symbol]) => {
      const row = assets.get(id) || markets.get(id);
      // Old issues may carry Treasury rates or spot gold under the same display ID.
      const quote = (row?.symbol || row?.sourceSymbol) === symbol && Number.isFinite(row.price)
        ? row
        : null;
      const reading = assetReading(quote);
      const info = [symbol, quote?.priceDate].filter(Boolean).join(" · ");
      const href = "https://finance.yahoo.com/quote/" + encodeURIComponent(symbol) + "/";
      return '<a class="market-quote-card" href="' + href + '" target="_blank" rel="noreferrer">' +
        '<span class="market-quote-primary"><span class="market-quote-heading"><strong>' +
        escapeHtml(name) + '</strong><small>' + escapeHtml(info) + '</small></span>' +
        '<span class="market-quote-value">' + reading.value + '</span></span>' +
        '<span class="market-quote-change is-' + reading.direction + '">' +
        (quote ? reading.change : "查看报价") + '</span></a>';
    }).join("");
    status.textContent = statusText;
    root.setAttribute("aria-busy", "false");
  }

  fetch("data/daily-market-status.json", {cache: "no-cache"})
    .then((response) => {
      if (!response.ok) throw new Error("Briefing unavailable");
      return response.json();
    })
    .then((snapshot) => {
      const date = snapshot.asOf ? " · " + snapshot.asOf : "";
      render(snapshot, "最新已发布早报快照" + date);
    })
    .catch(() => render({}, "早报行情载入失败，可点击资产查看 Yahoo Finance 报价"));
})();
