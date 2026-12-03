(function (global) {
  "use strict";

  const core = [
    ["SPX", "标普500"], ["IXIC", "纳斯达克"], ["DJI", "道琼斯"], ["VIX", "VIX 恐慌指数"],
  ];
  const sectors = [
    ["进攻和成长板块", [["SOX", "SOX（半导体指数）"], ["XLK", "XLK（信息技术）"], ["XLY", "XLY（可选消费）"], ["XLC", "XLC（通信服务）"]]],
    ["防御板块", [["XLV", "XLV（医疗保健）"], ["XLU", "XLU（公共事业）"], ["XLP", "XLP（必需消费）"]]],
    ["宏观敏感板块", [["XLE", "XLE（能源）"], ["XLI", "XLI（工业）"], ["XLB", "XLB（材料）"], ["XLRE", "XLRE（房地产）"], ["XLF", "XLF（金融）"]]],
  ];
  const macros = [
    ["DXY", "美元指数"], ["US05Y", "5 年期美债收益率"], ["US10Y", "10 年期美债收益率"],
    ["US30Y", "30 年期美债收益率"], ["GOLD", "COMEX 黄金期货"],
    ["BTCUSD", "比特币（BTC-USD）"], ["BRENT", "Brent 原油期货"],
  ];
  const number = (value, digits = 2) => Number.isFinite(value)
    ? value.toLocaleString("en-US", {minimumFractionDigits: digits, maximumFractionDigits: digits})
    : "暂无";
  const change = (value, digits = 2, suffix = "%") => Number.isFinite(value)
    ? (value > 0 ? "+" : value < 0 ? "−" : "") + number(Math.abs(value), digits) + suffix
    : "暂无";
  const tone = (value) => value > 0 ? "up" : value < 0 ? "down" : "flat";
  const clean = (text) => String(text || "").replace(/\s+/g, " ").trim();
  const byId = (rows) => new Map(rows.map((row) => [row.id, row]));

  function escapeHtml(value) {
    return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
  }

  function dateInET(timestamp) {
    if (!Number.isFinite(timestamp)) return "";
    return new Intl.DateTimeFormat("sv-SE", {timeZone: "America/New_York",
      year: "numeric", month: "2-digit", day: "2-digit"}).format(new Date(timestamp));
  }

  function readSnapshot(snapshot) {
    if (snapshot.schemaVersion === 4 || snapshot.schemaVersion === 5) {
      return {
        markets: byId(snapshot.markets),
        assets: byId(snapshot.macroAssets),
        macroConfig: macros,
        intervalOnly: snapshot.schemaVersion === 5,
      };
    }
    // Preserve the source and the observation dates of the already-published issue.
    const keys = new Map([["US02Y", "US05Y"], ["BRN1!", "BRENT"], ["BTCUSDT", "BTCUSD"]]);
    const assets = new Map((snapshot.macroAnchors || []).map((row) => {
      const id = keys.get(row.id) || row.id;
      const unit = row.id.startsWith("US") ? "yield" : row.id === "DXY" ? "index" : "USD";
      const price = row.anchor ?? row.latest;
      const comparable = Number.isFinite(row.previous) && Number.isFinite(row.anchor);
      const changePercent = comparable && row.previous ? (price / row.previous - 1) * 100 : null;
      return [id, {price, unit, changePercent, symbol: row.symbol, provider: row.provider,
        priceDate: dateInET(row.anchor == null ? row.latestTime : row.anchorObservedAt ?? row.anchorTime)}];
    }));
    const macroConfig = macros.map(([id, label]) => [id, id === "US05Y" ? "2 年期美债收益率"
      : id === "GOLD" && assets.get(id)?.symbol !== "GC=F" ? "黄金现货（XAU/USD）" : label]);
    return {markets: byId(snapshot.fallback?.markets || []), assets, macroConfig, legacy: true};
  }

  function assetReading(row, intervalOnly = false) {
    if (!row) return {value: "暂无", change: "暂无", direction: "flat"};
    const session = row.session;
    if (intervalOnly) {
      if (session?.available !== true || !Number.isFinite(session.endPrice) ||
          !Number.isFinite(session.changePercent)) {
        return {value: "暂无", change: "区间数据暂无", direction: "flat"};
      }
      const price = session.endPrice;
      const movement = session.changePercent;
      if (row.unit === "yield") {
        const bp = session.changeBp;
        const detail = Number.isFinite(bp) ? (bp > 0 ? "+" : bp < 0 ? "−" : "") +
          number(Math.abs(bp), 2) + " bp · " : "";
        return {value: number(price, 3) + "%", change: detail + change(movement),
          direction: tone(movement)};
      }
      return {value: (row.unit === "USD" ? "$" : "") + number(price),
        change: change(movement), direction: tone(movement)};
    }
    if (!Number.isFinite(row.price)) return {value: "暂无", change: "暂无", direction: "flat"};
    const price = session?.endPrice ?? row.price;
    const movement = session?.changePercent ?? row.changePercent;
    if (row.unit === "yield") {
      const bp = session?.changeBp ?? row.changeBp;
      const detail = Number.isFinite(bp) ? (bp > 0 ? "+" : bp < 0 ? "−" : "") +
        number(Math.abs(bp), 2) + " bp · " : "";
      return {value: number(price, 3) + "%", change: detail + change(movement),
        direction: tone(movement)};
    }
    return {value: (row.unit === "USD" ? "$" : "") + number(price),
      change: change(movement), direction: tone(movement)};
  }

  function publishedDate(snapshot) {
    const time = Date.parse(snapshot.publishedAt);
    return Number.isFinite(time)
      ? new Intl.DateTimeFormat("zh-CN", {timeZone: "Asia/Shanghai", year: "numeric", month: "long", day: "numeric"}).format(time)
      : snapshot.asOf;
  }

  function build(snapshot) {
    const {markets, assets, macroConfig, legacy, intervalOnly} = readSnapshot(snapshot);
    const lines = ["每日市场早报｜" + publishedDate(snapshot), "", "01｜市场指数与板块"];
    for (const [title, group] of [["核心指数", core]]) {
      const available = group.filter(([id]) => markets.has(id));
      if (!available.length) continue;
      lines.push("", "▍" + title);
      for (const [id, label] of available) {
        const row = markets.get(id);
        lines.push("• " + label + " " + number(row.price) + " " + change(row.changePercent) + "（" + row.priceDate + "）");
      }
    }
    lines.push("", "▍细分板块");
    for (const [group, items] of sectors) {
      const readings = items.map(([id, label]) => label + " " + change(markets.get(id)?.changePercent));
      lines.push("• " + group + "｜" + readings.join(" · "));
    }
    lines.push("", intervalOnly ? "02｜宏观资产｜美股交易时段区间" : legacy ? "02｜宏观资产｜往期快照" : "02｜宏观资产｜最新完成日线");
    for (const [id, label] of macroConfig) {
      const row = assets.get(id);
      if (!row) continue;
      const reading = assetReading(row, intervalOnly);
      const date = !intervalOnly && row.priceDate ? "（" + row.priceDate + "）" : "";
      lines.push("• " + label + " " + reading.value + " " + reading.change + date);
    }
    lines.push("", "03｜看法和观点");
    for (const paragraph of [...(snapshot.view || []), snapshot.verdict].map(clean).filter(Boolean)) {
      lines.push("", paragraph);
    }
    return lines.join("\n").trim();
  }

  async function copy(text, environment = global) {
    if (environment.navigator?.clipboard?.writeText) {
      try {
        await environment.navigator.clipboard.writeText(text);
        return;
      } catch (error) {
        // Clipboard permissions can be unavailable in embedded or local pages.
      }
    }
    const document = environment.document;
    const active = document.activeElement;
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.setAttribute("aria-hidden", "true");
    textarea.style.position = "fixed";
    textarea.style.left = "-9999px";
    document.body.appendChild(textarea);
    try {
      textarea.focus();
      textarea.select();
      textarea.setSelectionRange(0, text.length);
      if (!document.execCommand("copy")) throw new Error("Clipboard copy failed");
    } finally {
      textarea.remove();
      active?.focus?.();
    }
  }

  global.BolinXCopy = Object.freeze({build, copy, readSnapshot, assetReading, number, change, tone,
    escapeHtml, publishedDate, core, sectors});
})(globalThis);
