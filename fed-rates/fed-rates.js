/* 美联储 SEP & CME FedWatch 精简渲染脚本（首页极简双卡 + 详情页矩阵/点阵图/对比表） */
(function () {
  const SNAPSHOT_REL_HOME = "data/fed-rates-snapshot.json";
  const SNAPSHOT_REL_PAGE = "../data/fed-rates-snapshot.json";
  const FEDWATCH_WORKER_URL = "https://update-us-calender.sth9z8wwrp.workers.dev/fedwatch";
  const FALLBACK_SEP_DATES = [
    "2026-03-18", "2026-06-17", "2026-09-16", "2026-12-09",
    "2027-03-17", "2027-06-09", "2027-09-15", "2027-11-17",
  ];

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatDateZh(iso) {
    if (!iso || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return "";
    const [y, m, d] = iso.split("-").map(Number);
    return `${y}年${m}月${d}日`;
  }

  function getNextSepDateZh(data) {
    const sepRelease = data?.sep?.releaseDate || "";
    const todayIso = new Date().toISOString().slice(0, 10);
    const cutoff = sepRelease > todayIso ? sepRelease : todayIso;
    const candidates = Array.isArray(data?.fomcMeetings) && data.fomcMeetings.length
      ? data.fomcMeetings.filter((m) => m && m.hasSep && m.date).map((m) => m.date)
      : FALLBACK_SEP_DATES;
    const nextIso = candidates.filter((d) => d > cutoff).sort()[0];
    return formatDateZh(nextIso);
  }

  function formatTimestamp(iso) {
    if (!iso) return "—";
    try {
      const fmt = new Intl.DateTimeFormat("zh-CN", {
        timeZone: "Asia/Shanghai",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      });
      return `${fmt.format(new Date(iso))} 北京时间`;
    } catch {
      return iso.slice(0, 10);
    }
  }

  function renderHome(root, data) {
    const grid = root.querySelector("[data-fed-rates-home-grid]");
    if (!grid) return;

    const sep = data.sep;
    const sepSum = sep.summary;
    const fwSum = data.fedwatch.summary;

    grid.innerHTML = `
      <a class="fed-entry-card fed-entry-card--compact" href="fed-rates/#fedwatch">
        <div class="fed-entry-top">
          <span class="fed-entry-kicker">CME FedWatch</span>
          <span class="fed-entry-meta">${esc(fwSum.nextMeetingLabel)}</span>
        </div>
        <div class="fed-entry-main">
          <span class="fed-entry-value">${esc(fwSum.nextTopActionLabel)} ${fwSum.nextTopProb.toFixed(1)}%</span>
          <span class="fed-entry-meta">${esc(fwSum.nextTopRangePct)}</span>
        </div>
      </a>

      <a class="fed-entry-card fed-entry-card--compact" href="fed-rates/#sep">
        <div class="fed-entry-top">
          <span class="fed-entry-kicker">美联储 SEP</span>
          <span class="fed-entry-meta">${esc(sep.releaseLabel)}</span>
        </div>
        <div class="fed-entry-main">
          <span class="fed-entry-value">${esc(sepSum.focusYear)} 利率中位数 ${sepSum.focusMedian.toFixed(1)}%</span>
        </div>
      </a>
    `;
  }

  function renderDotPlotSvg(dotPlot, targetMidpoint) {
    const horizons = dotPlot.horizons || [];
    const points = dotPlot.points || [];
    const medians = dotPlot.medians || {};

    const minRate = Math.floor((dotPlot.minRate - 0.125) * 4) / 4;
    const maxRate = Math.ceil((dotPlot.maxRate + 0.125) * 4) / 4;
    const width = 760;
    const height = 340;
    const padL = 56;
    const padR = 26;
    const padT = 22;
    const padB = 42;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    const yFor = (r) => padT + ((maxRate - r) / (maxRate - minRate)) * plotH;
    const colW = plotW / Math.max(horizons.length, 1);
    const xCenter = (idx) => padL + colW * (idx + 0.5);

    const gridLines = [];
    for (let r = Math.ceil(minRate * 2) / 2; r <= maxRate + 1e-6; r += 0.5) {
      const y = yFor(r);
      gridLines.push(`
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${width - padR}" y2="${y.toFixed(1)}" stroke="#e9dfd1" stroke-width="1" />
        <text x="${padL - 10}" y="${(y + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#756c61">${r.toFixed(1)}%</text>
      `);
    }

    let currentLine = "";
    if (targetMidpoint >= minRate && targetMidpoint <= maxRate) {
      const cy = yFor(targetMidpoint);
      currentLine = `
        <line x1="${padL}" y1="${cy.toFixed(1)}" x2="${width - padR}" y2="${cy.toFixed(1)}"
              stroke="#5d7b5a" stroke-width="1.5" stroke-dasharray="5 4" />
        <text x="${width - padR}" y="${(cy - 5).toFixed(1)}" text-anchor="end" font-size="10.5" font-weight="600" fill="#466343">当前中点 ${targetMidpoint.toFixed(3)}%</text>
      `;
    }

    const xLabels = [];
    const medianMarks = [];
    horizons.forEach((h, idx) => {
      const cx = xCenter(idx);
      const label = h.toLowerCase().includes("longer") ? "Long Run" : `${h}年`;
      xLabels.push(
        `<text x="${cx.toFixed(1)}" y="${height - 14}" text-anchor="middle" font-size="12" font-weight="600" fill="#2d2a26">${esc(label)}</text>`
      );
      const m = medians[h];
      if (typeof m === "number" && !Number.isNaN(m)) {
        const my = yFor(m);
        medianMarks.push(`
          <line x1="${(cx - colW * 0.34).toFixed(1)}" y1="${my.toFixed(1)}"
                x2="${(cx + colW * 0.34).toFixed(1)}" y2="${my.toFixed(1)}"
                stroke="#b86b4b" stroke-width="2.5" stroke-linecap="round" />
          <text x="${(cx + colW * 0.36).toFixed(1)}" y="${(my + 3.5).toFixed(1)}"
                font-size="10.5" font-weight="700" fill="#8f4d35">${m.toFixed(1)}%</text>
        `);
      }
    });

    const dotNodes = [];
    const dotRadius = 4.2;
    const dotGap = 10.2;
    points.forEach((pt) => {
      const idx = horizons.indexOf(pt.horizon);
      if (idx === -1) return;
      const cx = xCenter(idx);
      const cy = yFor(pt.rate);
      const count = pt.count;
      const maxPerRow = Math.max(4, Math.floor((colW * 0.78) / dotGap));
      const low = (pt.rate - 0.125).toFixed(2);
      const high = (pt.rate + 0.125).toFixed(2);
      const steps = Math.round((pt.rate - targetMidpoint) / 0.25);
      const stepTxt = steps > 0 ? `较当前 +${steps} 次` : steps < 0 ? `较当前 ${steps} 次` : "与当前持平";
      const hLabel = pt.horizon.toLowerCase().includes("longer") ? "Long Run" : `${pt.horizon}年底`;
      const tip = `${hLabel} · ${low}%–${high}%（中点 ${pt.rate.toFixed(3)}%）· ${count} 位官员（${stepTxt}）`;

      const circles = [];
      for (let k = 0; k < count; k++) {
        const row = Math.floor(k / maxPerRow);
        const inRow = Math.min(maxPerRow, count - row * maxPerRow);
        const col = k % maxPerRow;
        const dx = (col - (inRow - 1) / 2) * dotGap;
        const dy = row * -9.2;
        circles.push(
          `<circle cx="${(cx + dx).toFixed(1)}" cy="${(cy + dy).toFixed(1)}" r="${dotRadius}" fill="#35679b" opacity="0.92" />`
        );
      }
      dotNodes.push(
        `<g class="dotplot-group" data-tip="${esc(tip)}" style="cursor:pointer;">${circles.join("")}</g>`
      );
    });

    return `
      <svg class="dotplot-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="美联储点阵图">
        ${gridLines.join("")}
        ${currentLine}
        ${medianMarks.join("")}
        ${dotNodes.join("")}
        ${xLabels.join("")}
      </svg>
    `;
  }

  function renderSepTable(sep, mode) {
    const horizons = sep.horizons || [];
    const fieldMap = {
      median: ["median", "previousMedian"],
      ct: ["centralTendency", "previousCentralTendency"],
      range: ["range", "previousRange"],
    };
    const [curKey, prevKey] = fieldMap[mode] || fieldMap.median;

    const headCells = horizons
      .map((h) => `<th>${esc(h.toLowerCase().includes("longer") ? "Long Run" : h)}</th>`)
      .join("");

    const rowsHtml = sep.table
      .map((row) => {
        const isFedFunds = row.id === "fed-funds";
        const curCells = horizons
          .map((h) => {
            const val = row[curKey]?.[h] || "—";
            const prevVal = row[prevKey]?.[h] || "";
            let deltaHtml = "";
            if (mode === "median" && val !== "—" && prevVal) {
              const diff = Math.round((parseFloat(val) - parseFloat(prevVal)) * 10) / 10;
              if (!Number.isNaN(diff) && Math.abs(diff) >= 0.05) {
                const cls = diff > 0 ? "fed-delta-up" : "fed-delta-down";
                deltaHtml = `<span class="${cls}">${diff > 0 ? "+" : ""}${diff.toFixed(1)}</span>`;
              }
            }
            return `<td>${esc(val)}${deltaHtml}</td>`;
          })
          .join("");

        const prevCells = horizons
          .map((h) => `<td>${esc(row[prevKey]?.[h] || "—")}</td>`)
          .join("");

        return `
          <tr class="${isFedFunds ? "is-highlight" : ""}">
            <td><strong>${esc(row.label)}</strong></td>
            ${curCells}
          </tr>
          <tr class="is-prev">
            <td>${esc(sep.previousLabel)}预测</td>
            ${prevCells}
          </tr>
        `;
      })
      .join("");

    return `
      <div class="fed-table-scroll">
        <table class="fed-table">
          <thead>
            <tr>
              <th>指标（%）</th>
              ${headCells}
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  function renderFedWatchPanel(page, data) {
    const fw = data.fedwatch;
    const meetings = fw.meetings || [];

    const metaEl = page.querySelector("[data-fw-meta]");
    if (metaEl) {
      metaEl.textContent = `期货报价日 ${fw.asOfDate} · 覆盖未来 ${meetings.length} 次 FOMC 会议 · * 含 SEP 点阵图`;
    }

    const container = page.querySelector("[data-fw-content]");
    if (!container || !meetings.length) return;

    const allStepsSet = new Set();
    meetings.forEach((m) => m.buckets.forEach((b) => allStepsSet.add(b.steps)));
    const allSteps = Array.from(allStepsSet).sort((a, b) => a - b);

    const stepMeta = {};
    meetings.forEach((m) =>
      m.buckets.forEach((b) => {
        stepMeta[b.steps] = { rangePct: b.rangePct, actionLabel: b.actionLabel };
      })
    );

    const headCells = allSteps
      .map(
        (s) =>
          `<th>${esc(stepMeta[s].actionLabel)}<br /><span style="font-weight:400;color:var(--muted);">${esc(stepMeta[s].rangePct)}</span></th>`
      )
      .join("");

    const rowsHtml = meetings
      .map((m) => {
        const byStep = Object.fromEntries(m.buckets.map((b) => [b.steps, b.prob]));
        const cells = allSteps
          .map((s) => {
            const p = byStep[s];
            if (!p) return `<td class="fw-matrix-cell" style="color:#bfb6aa;">—</td>`;
            const cls = p >= 35 ? "is-strong" : p >= 15 ? "is-mid" : "";
            return `<td class="fw-matrix-cell ${cls}">${p.toFixed(1)}%</td>`;
          })
          .join("");
        return `
          <tr>
            <td><strong>${esc(m.date)}</strong>${m.hasSep ? ' <span style="color:var(--accent);">*</span>' : ""}</td>
            ${cells}
          </tr>
        `;
      })
      .join("");

    container.innerHTML = `
      <div class="fed-table-scroll">
        <table class="fed-table">
          <thead>
            <tr>
              <th>会议日期</th>
              ${headCells}
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
      <p class="fed-method-note">基于 30 天联邦基金期货（ZQ）实时计算（6 小时缓存），因 Yahoo 成交/结算价与 CME 盘口中间价口径不同，可能存在约 0.5%–2% 差异。</p>
    `;
  }

  function renderSepPanel(page, data) {
    const sep = data.sep;
    const policy = data.policyRate;
    const nextSepZh = getNextSepDateZh(data);

    const metaEl = page.querySelector("[data-sep-meta]");
    if (metaEl) {
      const nextPart = nextSepZh ? ` · 等待 ${nextSepZh} 手动更新` : "";
      metaEl.textContent = `${sep.releaseLabel}发布（对比 ${sep.previousLabel}）${nextPart}`;
    }
    const srcLink = page.querySelector("[data-sep-source-link]");
    if (srcLink && sep.sourceUrl) srcLink.href = sep.sourceUrl;

    const container = page.querySelector("[data-sep-content]");
    if (!container) return;

    container.innerHTML = `
      <div class="dotplot-wrap" data-dotplot-wrap>
        ${renderDotPlotSvg(sep.dotPlot, policy.targetMidpoint)}
        <div class="dotplot-tooltip" data-dotplot-tip hidden></div>
        <div class="dotplot-legend">
          <span class="dotplot-legend-item"><span class="dotplot-swatch dotplot-swatch--dot"></span>官员预测</span>
          <span class="dotplot-legend-item"><span class="dotplot-swatch dotplot-swatch--median"></span>SEP 中位数</span>
          <span class="dotplot-legend-item"><span class="dotplot-swatch dotplot-swatch--current"></span>当前中点（${policy.targetMidpoint.toFixed(3)}%）</span>
        </div>
      </div>

      <div class="sep-subhead">
        <h3>SEP 经济预测对比表</h3>
        <div class="fed-tabs" role="tablist" aria-label="切换 SEP 统计口径">
          <button type="button" class="fed-tab is-active" data-sep-tab="median" aria-selected="true">中位数</button>
          <button type="button" class="fed-tab" data-sep-tab="ct" aria-selected="false">中央趋势</button>
          <button type="button" class="fed-tab" data-sep-tab="range" aria-selected="false">全区间</button>
        </div>
      </div>
      <div data-sep-table-wrap>
        ${renderSepTable(sep, "median")}
      </div>
    `;

    const wrap = container.querySelector("[data-dotplot-wrap]");
    const tip = container.querySelector("[data-dotplot-tip]");
    if (wrap && tip) {
      wrap.querySelectorAll(".dotplot-group").forEach((g) => {
        g.addEventListener("mouseenter", (e) => {
          tip.textContent = g.getAttribute("data-tip") || "";
          tip.hidden = false;
          const rect = wrap.getBoundingClientRect();
          const left = Math.min(rect.width - 240, Math.max(12, e.clientX - rect.left + 12));
          const top = Math.max(8, e.clientY - rect.top - 36);
          tip.style.left = `${left}px`;
          tip.style.top = `${top}px`;
        });
        g.addEventListener("mouseleave", () => {
          tip.hidden = true;
        });
      });
    }

    const tableWrap = container.querySelector("[data-sep-table-wrap]");
    container.querySelectorAll("[data-sep-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const mode = btn.getAttribute("data-sep-tab");
        container.querySelectorAll("[data-sep-tab]").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        if (tableWrap) tableWrap.innerHTML = renderSepTable(sep, mode);
      });
    });
  }

  function renderPage(page, data) {
    const line = page.querySelector("[data-fed-policy-line]");
    if (line) {
      line.textContent = `当前目标区间 ${data.policyRate.targetLabel} · 同步于 ${formatTimestamp(data.generatedAt)}`;
    }
    renderFedWatchPanel(page, data);
    renderSepPanel(page, data);
  }

  async function fetchLiveFedWatch() {
    try {
      const resp = await fetch(FEDWATCH_WORKER_URL);
      if (!resp.ok) return null;
      const payload = await resp.json();
      if (payload && payload.fedwatch && Array.isArray(payload.fedwatch.meetings) && payload.fedwatch.meetings.length) {
        return payload;
      }
    } catch {
      // Fallback silently to static snapshot
    }
    return null;
  }

  async function init() {
    const homeRoot = document.querySelector("[data-fed-rates-home]");
    const pageRoot = document.querySelector("[data-fed-rates-page]");
    if (!homeRoot && !pageRoot) return;

    const url = pageRoot ? SNAPSHOT_REL_PAGE : SNAPSHOT_REL_HOME;
    try {
      const [snapResp, livePayload] = await Promise.all([
        fetch(`${url}?t=${Math.floor(Date.now() / 60000)}`, { cache: "no-cache" }),
        fetchLiveFedWatch(),
      ]);
      if (!snapResp.ok) throw new Error(`HTTP ${snapResp.status}`);
      const data = await snapResp.json();
      if (livePayload) {
        data.fedwatch = livePayload.fedwatch;
        if (livePayload.generatedAt) data.generatedAt = livePayload.generatedAt;
      }
      if (homeRoot) renderHome(homeRoot, data);
      if (pageRoot) renderPage(pageRoot, data);
    } catch (err) {
      const msg = `暂时无法载入美联储利率数据（${err.message}）。`;
      if (homeRoot) {
        const g = homeRoot.querySelector("[data-fed-rates-home-grid]");
        if (g) g.innerHTML = `<p class="fed-entry-brief">${esc(msg)}</p>`;
      }
      if (pageRoot) {
        const fw = pageRoot.querySelector("[data-fw-content]");
        if (fw) fw.innerHTML = `<p role="alert">${esc(msg)}</p>`;
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
