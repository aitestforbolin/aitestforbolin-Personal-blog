(function () {
  "use strict";

  const root = document.querySelector("[data-market-snapshot]");
  if (!root) return;
  const briefing = globalThis.BolinXCopy;
  const {assetReading, escapeHtml} = briefing;
  const grid = root.querySelector("[data-market-snapshot-grid]");
  const status = root.querySelector("[data-market-snapshot-status]");
  const items = [
    ["SPX", "S&P 500", "SP:SPX"], ["IXIC", "Nasdaq Composite", "NASDAQ:IXIC"],
    ["US05Y", "美国 5Y", "TVC:US05Y"], ["US10Y", "美国 10Y", "TVC:US10Y"],
    ["DXY", "美元指数", "TVC:DXY"], ["GOLD", "COMEX 黄金期货", "COMEX:GC1!"],
    ["BRENT", "Brent 原油期货", "ICEEUR:BRN1!"], ["BTCUSD", "比特币（BTC-USD）", "COINBASE:BTCUSD"],
  ];

  function render(snapshot) {
    const {markets, assets, macroConfig, legacy} = briefing.readSnapshot(snapshot);
    grid.innerHTML = items.map(([id, name, tradingView]) => {
      const row = markets.get(id) || assets.get(id);
      if (!row) return "";
      if (legacy && id === "US05Y") [name, tradingView] = ["美国 2Y", "TVC:US02Y"];
      if (legacy && id === "GOLD" && row.symbol !== "GC=F") {
        name = macroConfig.find(([key]) => key === id)[1];
        tradingView = "OANDA:XAUUSD";
      }
      const reading = assetReading(row);
      const info = [legacy ? row.provider : null, row.symbol || row.sourceSymbol, row.priceDate].filter(Boolean).join(" · ");
      const href = "https://www.tradingview.com/chart/?symbol=" + encodeURIComponent(tradingView);
      return '<a class="market-quote-card" href="' + href + '" target="_blank" rel="noreferrer">' +
        '<span class="market-quote-primary"><span class="market-quote-heading"><strong>' +
        escapeHtml(name) + '</strong><small>' + escapeHtml(info) + '</small></span>' +
        '<span class="market-quote-value">' + reading.value + '</span></span>' +
        '<span class="market-quote-change is-' + reading.direction + '">' + reading.change + '</span></a>';
    }).join("");
    status.textContent = legacy ? "已发布往期早报快照" : "Yahoo Finance · 最新早报日线";
    root.setAttribute("aria-busy", "false");
  }

  fetch("data/daily-market-status.json", {cache: "no-cache"})
    .then((response) => {
      if (!response.ok) throw new Error("Briefing unavailable");
      return response.json();
    })
    .then(render)
    .catch(() => {
      grid.textContent = "";
      status.textContent = "早报行情载入失败";
      root.setAttribute("aria-busy", "false");
    });
})();
