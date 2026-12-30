(function () {
  "use strict";

  const root = document.querySelector("[data-daily-status]");
  if (!root) return;
  const query = (selector) => root.querySelector(selector);

  const core = [
    ["SPX", "标普500"], ["IXIC", "纳斯达克"], ["DJI", "道琼斯"], ["VIX", "VIX 恐慌指数"],
  ];
  const sectors = [
    ["进攻和成长板块", [["SOX", "SOX（半导体指数）"], ["XLK", "XLK（信息技术）"], ["XLY", "XLY（可选消费）"], ["XLC", "XLC（通信服务）"]]],
    ["防御板块", [["XLV", "XLV（医疗保健）"], ["XLU", "XLU（公共事业）"], ["XLP", "XLP（必需消费）"]]],
    ["宏观敏感板块", [["XLE", "XLE（能源）"], ["XLI", "XLI（工业）"], ["XLB", "XLB（材料）"], ["XLRE", "XLRE（房地产）"], ["XLF", "XLF（金融）"]]],
  ];

  const number = (value, digits = 2) => Number.isFinite(value)
    ? value.toLocaleString("en-US", {minimumFractionDigits: digits, maximumFractionDigits: digits})
    : "暂无";
  const change = (value, digits = 2, suffix = "%") => Number.isFinite(value)
    ? (value > 0 ? "+" : value < 0 ? "−" : "") + number(Math.abs(value), digits) + suffix
    : "暂无";
  const tone = (value) => value > 0 ? "up" : value < 0 ? "down" : "flat";
  const clean = (text) => String(text || "").replace(/\s+/g, " ").trim();

  function escapeHtml(value) {
    return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#39;");
  }

  function publishedDate(snapshot) {
    const time = Date.parse(snapshot.publishedAt);
    return Number.isFinite(time)
      ? new Intl.DateTimeFormat("zh-CN", {timeZone: "Asia/Shanghai", year: "numeric", month: "long", day: "numeric"}).format(time)
      : snapshot.asOf;
  }

  function shortDate(date, reference) {
    if (!date) return "";
    const [year, month, day] = date.split("-");
    return (year === reference?.slice(0, 4) ? "" : year + "年") + Number(month) + "月" + Number(day) + "日";
  }

  function coreIndices(markets) {
    return core.map(([id, label]) => {
      const row = markets.get(id);
      if (!row) return "";
      return '<article class="core-index"><span class="core-index-name">' + escapeHtml(label) +
        '</span><div class="core-reading"><strong class="core-price">' + number(row.price) +
        '</strong><span class="quote-change is-' + tone(row.changePercent) + '">' +
        change(row.changePercent) + '</span></div></article>';
    }).join("");
  }

  function sectorGroups(markets) {
    const allMoves = sectors
      .flatMap(([, group]) => group.map(([id]) => markets.get(id)?.changePercent))
      .filter(Number.isFinite)
      .map((move) => Math.abs(move));
    const maxAbs = Math.max(1, ...allMoves);

    return sectors.map(([title, group]) => {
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
        const widthPct = Number.isFinite(move) ? Math.min(50, (Math.abs(move) / maxAbs) * 50) : 0;
        const barTone = tone(move);
        const barStyle = barTone === "up"
          ? 'left:50%;width:' + widthPct.toFixed(1) + '%'
          : barTone === "down"
            ? 'right:50%;width:' + widthPct.toFixed(1) + '%'
            : 'left:50%;width:0%';

        return '<div class="sector-row"><dt title="' + escapeHtml(id) + '">' +
          escapeHtml(label) + '</dt>' +
          '<div class="sector-bar-track" aria-hidden="true">' +
          '<span class="sector-bar-axis"></span>' +
          '<span class="sector-bar-fill is-' + barTone + '" style="' + barStyle + '"></span>' +
          '</div>' +
          '<dd class="sector-pill is-' + barTone + prominent + '">' +
          change(move) + '</dd></div>';
      }).join("");

      return '<section class="sector-group"><header class="sector-group-heading"><h4>' +
        escapeHtml(title) + '</h4><span class="sector-average">均值 ' + change(average) +
        '</span></header><dl class="sector-list">' + items + '</dl></section>';
    }).join("");
  }

  function renderCommentary(snapshot) {
    const items = snapshot.briefing?.items;
    if (Array.isArray(items) && items.length) {
      return items.map((item) => {
        const title = clean(item.title);
        const lead = clean(item.lead);
        const bullets = Array.isArray(item.bullets) ? item.bullets : [];
        const bulletHtml = bullets.map((bullet) => {
          const label = clean(bullet.label);
          const text = clean(bullet.text);
          if (!label && !text) return "";
          const prefix = label ? '<strong class="briefing-bullet-label">' + escapeHtml(label) + '：</strong>' : "";
          return "<li>" + prefix + escapeHtml(text) + "</li>";
        }).filter(Boolean).join("");

        return '<article class="briefing-item">' +
          (title ? '<h3 class="briefing-item-title">' + escapeHtml(title) + "</h3>" : "") +
          (lead ? '<p class="briefing-item-lead">' + escapeHtml(lead) + "</p>" : "") +
          (bulletHtml ? '<ul class="briefing-bullets">' + bulletHtml + "</ul>" : "") +
          "</article>";
      }).join("");
    }
    return (snapshot.view || []).map((text) =>
      "<p>" + escapeHtml(text) + "</p>").join("");
  }

  function buildPlainText(snapshot, markets) {
    const lines = ["每日市场早报｜" + publishedDate(snapshot)];
    const verdict = clean(snapshot.verdict);
    if (verdict) lines.push("", verdict);

    lines.push("", "01｜市场指数与板块");
    const available = core.filter(([id]) => markets.has(id));
    if (available.length) {
      lines.push("", "▍核心指数");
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
    lines.push("", "02｜看法和观点");
    const briefingItems = snapshot.briefing?.items;
    if (Array.isArray(briefingItems) && briefingItems.length) {
      for (const item of briefingItems) {
        const title = clean(item.title);
        const lead = clean(item.lead);
        if (title) lines.push("", "▍" + title);
        if (lead) lines.push(lead);
        for (const bullet of item.bullets || []) {
          const label = clean(bullet.label);
          const text = clean(bullet.text);
          if (label || text) lines.push("• " + (label ? label + "：" : "") + text);
        }
      }
      const sources = (snapshot.briefing?.sources || []).map(clean).filter(Boolean);
      if (sources.length) lines.push("", "参考信源：" + sources.join(" · "));
    } else {
      for (const paragraph of (snapshot.view || []).map(clean).filter(Boolean)) {
        lines.push("", paragraph);
      }
    }
    return lines.join("\n").trim();
  }

  async function copyText(text) {
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return;
      } catch {
        // Fallback below when clipboard API is restricted.
      }
    }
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

  function render(snapshot) {
    const markets = new Map((snapshot.markets || []).map((row) => [row.id, row]));
    query("[data-page-date]").textContent = "美股交易日 " + shortDate(snapshot.asOf, snapshot.asOf);
    query("[data-page-state]").textContent = "发布于 " + publishedDate(snapshot);
    query("[data-indices]").innerHTML = coreIndices(markets);
    query("[data-sectors]").innerHTML = sectorGroups(markets);

    const verdictEl = query("[data-verdict]");
    const verdict = clean(snapshot.verdict);
    if (verdictEl) {
      verdictEl.textContent = verdict;
      verdictEl.hidden = !verdict;
    }

    query("[data-view]").innerHTML = renderCommentary(snapshot);

    const sourcesEl = query("[data-sources]");
    const sources = (snapshot.briefing?.sources || []).map(clean).filter(Boolean);
    if (sourcesEl) {
      sourcesEl.textContent = sources.length ? "参考信源：" + sources.join(" · ") : "";
      sourcesEl.hidden = !sources.length;
    }

    const button = query("[data-copy-body]");
    if (button) {
      button.disabled = false;
      button.addEventListener("click", async () => {
        const status = query("[data-copy-status]");
        try {
          await copyText(buildPlainText(snapshot, markets));
          status.textContent = "正文已复制";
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
