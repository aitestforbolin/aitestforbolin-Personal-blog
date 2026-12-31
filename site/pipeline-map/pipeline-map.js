(() => {
  const REPO_BLOB_BASE =
    "https://github.com/aitestforbolin/aitestforbolin-Personal-blog/blob/main/";
  const RUNBOOKS_URL = "../data/runbooks.json";

  const GROUPS = [
    { id: "overview", label: "总览与运维" },
    { id: "content", label: "每日内容" },
    { id: "market", label: "市场与宏观" },
    { id: "other", label: "其他说明书" },
  ];

  // 轻量前端映射：仅负责监控表的数据源、预期节奏与前台入口；正文与同步日期全部来自 工作流说明书/*.md
  const MONITOR_ITEMS = [
    {
      slug: "每日市场早报",
      label: "每日市场早报",
      group: "content",
      pageUrl: "../daily-market-status/",
      dataPath: "../data/daily-market-status.json",
      schedule: "交易日 08:30",
      cadence: "trading",
    },
    {
      slug: "世界切片",
      label: "世界切片",
      group: "content",
      pageUrl: "../world-notes/",
      dataPath: "../data/world-notes.json",
      schedule: "每日 06:00",
      cadence: "daily",
    },
    {
      slug: "新发现",
      label: "新发现",
      group: "content",
      pageUrl: "../new-findings/",
      dataPath: "../data/new-findings.json",
      schedule: "每日 07:00",
      cadence: "daily",
    },
    {
      slug: "X讯息",
      label: "X 讯息",
      group: "content",
      pageUrl: "../x-intelligence/",
      dataPath: "../data/x-intelligence.json",
      schedule: "每日 09:00",
      cadence: "daily",
    },
    {
      slug: "圆桌播客",
      label: "圆桌播客",
      group: "content",
      pageUrl: "../roundtable/",
      dataPath: "../data/roundtable.json",
      schedule: "工作日 16:30",
      cadence: "trading",
    },
    {
      slug: "YouTube发现页",
      label: "YouTube 发现页",
      group: "content",
      pageUrl: "../discover/",
      dataPath: "../data/youtube-discovery.json",
      schedule: "每周日 06:00",
      cadence: "periodic",
    },
    {
      slug: "主要资产价格",
      label: "主要资产价格",
      group: "market",
      pageUrl: "../index.html",
      dataPath: null,
      schedule: "实时拉取（Worker）",
      cadence: "live",
    },
    {
      slug: "比特币现货ETF资金流",
      label: "比特币现货 ETF 资金流",
      group: "market",
      pageUrl: "../index.html",
      dataPath: "../data/btc-etf-flow.json",
      schedule: "交易日更新",
      cadence: "trading",
    },
    {
      slug: "美国数据日历",
      label: "美国数据日历",
      group: "market",
      pageUrl: "../index.html#macro-calendar",
      dataPath: "../data/us-macro-calendar.json",
      schedule: "每日核查 · 周更",
      cadence: "periodic",
    },
    {
      slug: "美国宏观核心数据",
      label: "美国宏观核心数据",
      group: "market",
      pageUrl: "../us-macro/",
      dataPath: "../data/us-macro-snapshot.json",
      schedule: "按发布日更新",
      cadence: "periodic",
    },
    {
      slug: "美联储SEP与FedWatch",
      label: "美联储 SEP 与 FedWatch",
      group: "market",
      pageUrl: "../fed-rates/",
      dataPath: "../data/fed-rates-snapshot.json",
      schedule: "交易日 / 实时",
      cadence: "trading",
    },
    {
      slug: "Cloudflare调度总览",
      label: "Cloudflare 调度总览",
      group: "overview",
      pageUrl: null,
      dataPath: null,
      schedule: "每 15 分钟巡检",
      cadence: "meta",
    },
    {
      slug: "链路透视",
      label: "链路透视（本页）",
      group: "overview",
      pageUrl: null,
      dataPath: null,
      schedule: "推送自动构建",
      cadence: "meta",
    },
    {
      slug: "全站巡检与自愈",
      label: "全站巡检与自愈",
      group: "overview",
      pageUrl: null,
      dataPath: null,
      schedule: "每日 10:00 / 20:00 哨兵",
      cadence: "meta",
    },
  ];

  const MONITOR_BY_SLUG = new Map(
    MONITOR_ITEMS.filter((item) => item.slug).map((item) => [item.slug, item])
  );

  const state = {
    runbooks: [],
    runbookBySlug: new Map(),
    statuses: new Map(), // key: item.label -> { level, text, tsDate, ageText }
    selectedSlug: null,
    query: "",
  };

  const els = {
    lastRefresh: document.getElementById("pm-last-refresh"),
    refreshBtn: document.getElementById("pm-refresh-btn"),
    summaryPills: document.getElementById("pm-summary-pills"),
    monitorBody: document.getElementById("pm-monitor-body"),
    visibleCount: document.getElementById("pm-visible-count"),
    search: document.getElementById("pm-search"),
    runbookList: document.getElementById("pm-runbook-list"),
    detailPane: document.getElementById("pm-detail-pane"),
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function extractTimestamp(payload) {
    if (!payload || typeof payload !== "object") return null;
    const directKeys = [
      "publishedAt",
      "generatedAt",
      "updatedAt",
      "updated_at",
      "lastSuccessAt",
      "checkedAt",
      "reportDate",
    ];
    for (const key of directKeys) {
      if (typeof payload[key] === "string" && payload[key].trim()) {
        return payload[key].trim();
      }
    }
    if (Array.isArray(payload.editions) && payload.editions.length > 0) {
      const first = payload.editions[0];
      if (first && typeof first.date === "string" && first.date.trim()) {
        return first.date.trim();
      }
    }
    return null;
  }

  function parseTimestamp(raw) {
    if (!raw) return null;
    // 纯日期 YYYY-MM-DD 按北京时间当天 07:00 估算
    if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
      const d = new Date(`${raw}T07:00:00+08:00`);
      return Number.isNaN(d.getTime()) ? null : { date: d, dateOnly: true, raw };
    }
    const d = new Date(raw);
    return Number.isNaN(d.getTime()) ? null : { date: d, dateOnly: false, raw };
  }

  function formatBjt(parsed) {
    if (!parsed) return "—";
    if (parsed.dateOnly) return parsed.raw;
    try {
      const parts = new Intl.DateTimeFormat("zh-CN", {
        timeZone: "Asia/Shanghai",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).formatToParts(parsed.date);
      const get = (t) => parts.find((p) => p.type === t)?.value || "";
      return `${get("month")}-${get("day")} ${get("hour")}:${get("minute")}`;
    } catch {
      return parsed.raw.slice(0, 16).replace("T", " ");
    }
  }

  function formatAge(date) {
    const diffMs = Date.now() - date.getTime();
    if (diffMs < 0) return "刚刚";
    const mins = Math.floor(diffMs / 60000);
    if (mins < 60) return `${Math.max(1, mins)}分钟前`;
    const hours = Math.floor(mins / 60);
    if (hours < 48) return `${hours}小时前`;
    const days = Math.floor(hours / 24);
    return `${days}天前`;
  }

  function evaluateFreshness(cadence, parsed) {
    if (cadence === "live") {
      return { level: "neutral", text: "实时拉取" };
    }
    if (cadence === "meta") {
      return { level: "neutral", text: "总览 / 运维" };
    }
    if (!parsed) {
      return { level: "fail", text: "读取失败" };
    }
    const hours = (Date.now() - parsed.date.getTime()) / 3600000;
    const limits =
      cadence === "daily"
        ? { ok: 36, warn: 72 }
        : cadence === "trading"
          ? { ok: 96, warn: 168 }
          : { ok: 336, warn: 720 };

    if (hours <= limits.ok) return { level: "ok", text: "正常" };
    if (hours <= limits.warn) return { level: "warn", text: "偏旧" };
    return { level: "fail", text: "疑断更" };
  }

  async function fetchJson(url, bustCache = false) {
    const target = bustCache
      ? `${url}${url.includes("?") ? "&" : "?"}t=${Date.now()}`
      : url;
    const res = await fetch(target, { cache: bustCache ? "no-store" : "default" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  async function refreshStatuses(bustCache = false) {
    els.refreshBtn.disabled = true;
    try {
      await Promise.all(
        MONITOR_ITEMS.map(async (item) => {
          if (!item.dataPath) {
            const evalRes = evaluateFreshness(item.cadence, null);
            state.statuses.set(item.label, {
              ...evalRes,
              timeText: item.cadence === "live" ? "打开即拉取" : "无落盘数据",
              ageText: "",
            });
            return;
          }
          try {
            const data = await fetchJson(item.dataPath, bustCache);
            const raw = extractTimestamp(data);
            const parsed = parseTimestamp(raw);
            const evalRes = evaluateFreshness(item.cadence, parsed);
            state.statuses.set(item.label, {
              ...evalRes,
              timeText: parsed ? formatBjt(parsed) : "无时间戳",
              ageText: parsed ? formatAge(parsed.date) : "",
            });
          } catch {
            state.statuses.set(item.label, {
              level: "fail",
              text: "读取失败",
              timeText: "—",
              ageText: "",
            });
          }
        })
      );
      const now = new Date();
      els.lastRefresh.textContent = `检查于 ${formatBjt({ date: now, dateOnly: false })}`;
      renderSummaryPills();
      renderMonitorTable();
      renderRunbookList();
      if (state.selectedSlug) renderDetail(state.selectedSlug);
    } finally {
      els.refreshBtn.disabled = false;
    }
  }

  function renderSummaryPills() {
    let ok = 0;
    let warn = 0;
    let fail = 0;
    for (const item of MONITOR_ITEMS) {
      if (!item.dataPath) continue;
      const st = state.statuses.get(item.label);
      if (!st) continue;
      if (st.level === "ok") ok += 1;
      else if (st.level === "warn") warn += 1;
      else if (st.level === "fail") fail += 1;
    }
    const pills = [];
    pills.push(`<span class="pm-pill pm-pill-ok">● ${ok} 正常</span>`);
    if (warn > 0) pills.push(`<span class="pm-pill pm-pill-warn">● ${warn} 偏旧</span>`);
    if (fail > 0) pills.push(`<span class="pm-pill pm-pill-fail">● ${fail} 需检查</span>`);
    pills.push(
      `<span class="pm-pill pm-pill-neutral">${state.runbooks.length} 份说明书</span>`
    );
    els.summaryPills.innerHTML = pills.join("");
  }

  function renderMonitorTable() {
    const rows = MONITOR_ITEMS.map((item) => {
      const st = state.statuses.get(item.label) || {
        level: "neutral",
        text: "检查中",
        timeText: "—",
        ageText: "",
      };
      const rb = item.slug ? state.runbookBySlug.get(item.slug) : null;
      const isSelected = Boolean(rb && rb.slug === state.selectedSlug);

      const titleCell = rb
        ? `<button type="button" class="pm-row-btn" data-select-slug="${escapeHtml(rb.slug)}">${escapeHtml(item.label)}</button>`
        : `<span class="pm-row-label-static">${escapeHtml(item.label)}</span>`;

      const pageLink = item.pageUrl
        ? `<a class="pm-ext-link" href="${escapeHtml(item.pageUrl)}">打开 ↗</a>`
        : "";

      const syncCell = rb
        ? `<span class="pm-mono">${escapeHtml(rb.lastSynced || "—")}</span>`
        : `<span class="pm-muted">待补说明书</span>`;

      const ageHtml = st.ageText ? `<span class="pm-age">${escapeHtml(st.ageText)}</span>` : "";

      return `
        <tr class="${isSelected ? "is-selected" : ""}">
          <td><div class="pm-row-title">${titleCell}${pageLink}</div></td>
          <td><span class="pm-pill pm-pill-${st.level}">● ${escapeHtml(st.text)}</span></td>
          <td><span class="pm-mono">${escapeHtml(st.timeText)}</span>${ageHtml}</td>
          <td><span class="pm-muted">${escapeHtml(item.schedule)}</span></td>
          <td>${syncCell}</td>
        </tr>
      `;
    });

    els.monitorBody.innerHTML = rows.join("");
  }

  function getStatusLevelForSlug(slug) {
    const item = MONITOR_BY_SLUG.get(slug);
    if (!item) return "neutral";
    return state.statuses.get(item.label)?.level || "neutral";
  }

  function renderRunbookList() {
    const q = state.query.trim().toLowerCase();
    const filtered = state.runbooks.filter((rb) => {
      if (!q) return true;
      return (
        rb.title.toLowerCase().includes(q) ||
        rb.slug.toLowerCase().includes(q) ||
        rb.markdown.toLowerCase().includes(q)
      );
    });

    els.visibleCount.textContent = `${filtered.length} 份`;
    if (filtered.length === 0) {
      els.runbookList.innerHTML = `<p class="pm-empty">没有匹配「${escapeHtml(state.query)}」的说明书。</p>`;
      return;
    }

    const grouped = new Map(GROUPS.map((g) => [g.id, []]));
    for (const rb of filtered) {
      const meta = MONITOR_BY_SLUG.get(rb.slug);
      const groupId = meta ? meta.group : "other";
      grouped.get(groupId).push(rb);
    }

    // 同组内按 MONITOR_ITEMS 顺序排序
    const orderIndex = new Map(
      MONITOR_ITEMS.filter((i) => i.slug).map((i, idx) => [i.slug, idx])
    );

    const html = [];
    for (const group of GROUPS) {
      const items = grouped.get(group.id);
      if (!items || items.length === 0) continue;
      items.sort(
        (a, b) =>
          (orderIndex.get(a.slug) ?? 999) - (orderIndex.get(b.slug) ?? 999) ||
          a.title.localeCompare(b.title, "zh-CN")
      );
      html.push(`<div class="pm-group">`);
      html.push(`<div class="pm-group-label">${escapeHtml(group.label)}</div>`);
      html.push(`<div class="pm-group-items">`);
      for (const rb of items) {
        const active = rb.slug === state.selectedSlug ? "is-active" : "";
        const level = getStatusLevelForSlug(rb.slug);
        html.push(`
          <button type="button" class="pm-item-btn ${active}" data-select-slug="${escapeHtml(rb.slug)}">
            <span class="pm-item-main">
              <span class="pm-dot pm-dot-${level}" aria-hidden="true"></span>
              <span class="pm-item-title">${escapeHtml(rb.title)}</span>
            </span>
            <span class="pm-item-date">${escapeHtml(rb.lastSynced ? rb.lastSynced.slice(5) : "")}</span>
          </button>
        `);
      }
      html.push(`</div></div>`);
    }

    els.runbookList.innerHTML = html.join("");
  }

  // 极简原生 Markdown 渲染器（零外部依赖，先转义 HTML 防 XSS）
  function renderInline(text) {
    let out = escapeHtml(text);
    const codeSpans = [];
    out = out.replace(/`([^`]+)`/g, (_, code) => {
      const idx = codeSpans.length;
      codeSpans.push(`<code>${code}</code>`);
      return `\u0000CODE${idx}\u0000`;
    });

    out = out.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_, label, rawHref) => {
      const href = rawHref.trim();
      let safeHref = null;
      if (/^https?:\/\//i.test(href) || href.startsWith("#")) {
        safeHref = href;
      } else if (!/^[a-z]+:/i.test(href)) {
        safeHref = REPO_BLOB_BASE + href.replace(/^\.?\//, "");
      }
      if (!safeHref) return label;
      const external = /^https?:\/\//i.test(safeHref)
        ? ' target="_blank" rel="noopener noreferrer"'
        : "";
      return `<a href="${escapeHtml(safeHref)}"${external}>${label}</a>`;
    });

    out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    out = out.replace(/(^|[^\w*])\*([^*]+)\*(?=[^\w*]|$)/g, "$1<em>$2</em>");

    out = out.replace(/\u0000CODE(\d+)\u0000/g, (_, idx) => codeSpans[Number(idx)]);
    return out;
  }

  function parseTableRow(line) {
    const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
    return trimmed.split("|").map((cell) => cell.trim());
  }

  function renderMarkdown(md) {
    // 去掉顶部已展示在标题栏的 H1 和 `> 最后同步：` 行，避免重复
    const lines = md.replace(/\r\n/g, "\n").split("\n");
    let startIdx = 0;
    while (startIdx < lines.length && !lines[startIdx].trim()) startIdx += 1;
    if (startIdx < lines.length && /^#\s+/.test(lines[startIdx])) {
      startIdx += 1;
      while (startIdx < lines.length && !lines[startIdx].trim()) startIdx += 1;
      if (startIdx < lines.length && /^>\s*最后同步[:：]/.test(lines[startIdx])) {
        startIdx += 1;
      }
    }

    const html = [];
    let i = startIdx;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        i += 1;
        continue;
      }

      // Fenced code block
      if (trimmed.startsWith("```")) {
        const codeLines = [];
        i += 1;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeLines.push(lines[i]);
          i += 1;
        }
        i += 1;
        html.push(`<pre><code>${escapeHtml(codeLines.join("\n"))}</code></pre>`);
        continue;
      }

      // Horizontal rule
      if (/^---+$/.test(trimmed) || /^\*\*\*+$/.test(trimmed)) {
        html.push("<hr />");
        i += 1;
        continue;
      }

      // Headings
      const heading = trimmed.match(/^(#{1,4})\s+(.+)$/);
      if (heading) {
        const level = Math.min(4, Math.max(2, heading[1].length));
        html.push(`<h${level}>${renderInline(heading[2])}</h${level}>`);
        i += 1;
        continue;
      }

      // Blockquote
      if (trimmed.startsWith(">")) {
        const quoteLines = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
          i += 1;
        }
        html.push(
          `<blockquote>${quoteLines.map((l) => `<p>${renderInline(l)}</p>`).join("")}</blockquote>`
        );
        continue;
      }

      // Table
      if (
        trimmed.includes("|") &&
        i + 1 < lines.length &&
        /^\|?[\s:-]+\|[\s|:-]+$/.test(lines[i + 1].trim())
      ) {
        const headers = parseTableRow(lines[i]);
        i += 2;
        const bodyRows = [];
        while (i < lines.length && lines[i].trim().includes("|") && lines[i].trim() !== "") {
          bodyRows.push(parseTableRow(lines[i]));
          i += 1;
        }
        html.push('<div class="pm-md-table-wrap"><table><thead><tr>');
        html.push(headers.map((h) => `<th>${renderInline(h)}</th>`).join(""));
        html.push("</tr></thead><tbody>");
        for (const row of bodyRows) {
          html.push(
            `<tr>${headers.map((_, idx) => `<td>${renderInline(row[idx] ?? "")}</td>`).join("")}</tr>`
          );
        }
        html.push("</tbody></table></div>");
        continue;
      }

      // Unordered list
      if (/^\s*[-*]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
          i += 1;
        }
        html.push(`<ul>${items.map((t) => `<li>${renderInline(t)}</li>`).join("")}</ul>`);
        continue;
      }

      // Ordered list
      if (/^\s*\d+\.\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
          items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
          i += 1;
        }
        html.push(`<ol>${items.map((t) => `<li>${renderInline(t)}</li>`).join("")}</ol>`);
        continue;
      }

      // Paragraph
      const para = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !lines[i].trim().startsWith("```") &&
        !/^#{1,4}\s+/.test(lines[i].trim()) &&
        !lines[i].trim().startsWith(">") &&
        !/^\s*[-*]\s+/.test(lines[i]) &&
        !/^\s*\d+\.\s+/.test(lines[i]) &&
        !/^---+$/.test(lines[i].trim())
      ) {
        para.push(lines[i].trim());
        i += 1;
      }
      html.push(`<p>${renderInline(para.join(" "))}</p>`);
    }

    return html.join("\n");
  }

  function renderDetail(slug) {
    const rb = state.runbookBySlug.get(slug);
    if (!rb) {
      els.detailPane.innerHTML = `<p class="pm-empty">未找到对应说明书。</p>`;
      return;
    }

    const meta = MONITOR_BY_SLUG.get(slug);
    const st = meta ? state.statuses.get(meta.label) : null;
    const sourceUrl = REPO_BLOB_BASE + encodeURI(rb.path);

    const statusBadge = st
      ? `<span class="pm-pill pm-pill-${st.level}">● ${escapeHtml(st.text)}${
          st.timeText && st.timeText !== "无落盘数据" ? ` · ${escapeHtml(st.timeText)}` : ""
        }</span>`
      : "";

    const pageBtn = meta?.pageUrl
      ? `<a class="pm-action-link" href="${escapeHtml(meta.pageUrl)}">打开前台栏目 ↗</a>`
      : "";

    els.detailPane.innerHTML = `
      <header class="pm-detail-bar">
        <div>
          <h2>${escapeHtml(rb.title)}</h2>
          <div class="pm-detail-meta">
            ${statusBadge}
            <span>说明书同步：<code class="pm-mono">${escapeHtml(rb.lastSynced || "—")}</code></span>
            <span>源文件：<code>${escapeHtml(rb.path)}</code></span>
          </div>
        </div>
        <div class="pm-detail-actions">
          ${pageBtn}
          <a class="pm-action-link" href="${escapeHtml(sourceUrl)}" target="_blank" rel="noopener noreferrer">GitHub 原文 ↗</a>
        </div>
      </header>
      <div class="pm-markdown">${renderMarkdown(rb.markdown)}</div>
    `;
  }

  function selectRunbook(slug, { scroll = false } = {}) {
    if (!state.runbookBySlug.has(slug)) return;
    state.selectedSlug = slug;
    if (window.location.hash !== `#${encodeURIComponent(slug)}`) {
      history.replaceState(null, "", `#${encodeURIComponent(slug)}`);
    }
    renderMonitorTable();
    renderRunbookList();
    renderDetail(slug);
    if (scroll) {
      document.getElementById("pm-reader")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function getInitialSlug() {
    const hash = decodeURIComponent(window.location.hash.replace(/^#/, ""));
    if (hash && state.runbookBySlug.has(hash)) return hash;
    if (state.runbookBySlug.has("Cloudflare调度总览")) return "Cloudflare调度总览";
    return state.runbooks[0]?.slug || null;
  }

  async function init() {
    document.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-select-slug]");
      if (!btn) return;
      const slug = btn.getAttribute("data-select-slug");
      const fromMonitor = Boolean(btn.closest(".pm-monitor-table"));
      selectRunbook(slug, { scroll: fromMonitor });
    });

    els.search.addEventListener("input", (event) => {
      state.query = event.target.value;
      renderRunbookList();
    });

    els.refreshBtn.addEventListener("click", () => {
      refreshStatuses(true);
    });

    try {
      const bundle = await fetchJson(RUNBOOKS_URL);
      state.runbooks = Array.isArray(bundle.runbooks) ? bundle.runbooks : [];
      state.runbookBySlug = new Map(state.runbooks.map((rb) => [rb.slug, rb]));
      const initial = getInitialSlug();
      if (initial) {
        state.selectedSlug = initial;
        renderDetail(initial);
      }
      renderRunbookList();
    } catch {
      els.runbookList.innerHTML = `<p class="pm-empty">未找到 <code>data/runbooks.json</code>。线上由 GitHub Pages 构建时自动生成；本地预览请先运行 <code>python3 scripts/build_runbooks_bundle.py --output data/runbooks.json</code>。</p>`;
      els.detailPane.innerHTML = `<p class="pm-empty">说明书清单加载失败。</p>`;
    }

    await refreshStatuses(false);
  }

  init();
})();
