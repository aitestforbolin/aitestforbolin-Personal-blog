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

  function readSnapshot(snapshot) {
    return {
      markets: byId(snapshot.markets || []),
      assets: byId(snapshot.macroAssets || []),
      macroConfig: macros,
    };
  }

  function assetReading(row) {
    if (!row) return {value: "暂无", change: "暂无", direction: "flat"};
    const session = row.session;
      if (session?.available !== true || !Number.isFinite(session.endPrice) ||
          !Number.isFinite(session.changePercent)) {
        return {value: "暂无", change: "日线数据暂无", direction: "flat"};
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

  function publishedDate(snapshot) {
    const time = Date.parse(snapshot.publishedAt);
    return Number.isFinite(time)
      ? new Intl.DateTimeFormat("zh-CN", {timeZone: "Asia/Shanghai", year: "numeric", month: "long", day: "numeric"}).format(time)
      : snapshot.asOf;
  }

  function build(snapshot) {
    const {markets, assets, macroConfig} = readSnapshot(snapshot);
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
    // 宏观资产统一使用标准日线收盘价
    const availableMacros = macroConfig
      .map(([id]) => assets.get(id))
      .filter((row) => row?.session?.available === true);
    const dailyMode = availableMacros.length > 0 && availableMacros.every((row) =>
      row.session.previousCloseDate && row.session.priceDate
    );
    // 只有新数据包包含日线日期时，才标注为日线收盘口径
    lines.push("", dailyMode ? "02｜宏观资产（日线收盘）" : "02｜宏观资产（当前数据口径）");
    for (const [id, label] of macroConfig) {
      const row = assets.get(id);
      if (!row) continue;
      const reading = assetReading(row);
      // 附带前收与最新收盘日期，明确每项资产的实际比较区间
      const session = row.session;
      const dates = session?.previousCloseDate && session?.priceDate
        ? "（" + session.previousCloseDate + " → " + session.priceDate + "）"
        : "";
      lines.push("• " + label + " " + reading.value + " " + reading.change + " " + dates);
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
