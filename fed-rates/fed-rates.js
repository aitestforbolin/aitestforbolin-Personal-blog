/* 美联储 SEP & CME FedWatch 渲染脚本（同时支持首页紧凑双卡与详情页上下两栏） */
(function () {
  const SNAPSHOT_REL_HOME = "data/fed-rates-snapshot.json";
  const SNAPSHOT_REL_PAGE = "../data/fed-rates-snapshot.json";
  const DISPATCH_ENDPOINT = "https://us-macro-data.sth9z8wwrp.workers.dev/dispatch-fed-rates";
  const ACTIONS_WORKFLOW_URL = "https://github.com/aitestforbolin/aitestforbolin-Personal-blog/actions/workflows/update-fed-rates.yml";

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatTimestamp(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      const fmt = new Intl.DateTimeFormat("zh-CN", {
        timeZone: "Asia/Shanghai",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      });
      return `${fmt.format(d)} 北京时间`;
    } catch {
      return iso.slice(0, 10);
    }
  }

  function renderHome(root, data) {
    const grid = root.querySelector("[data-fed-rates-home-grid]");
    if (!grid) return;

    const sep = data.sep;
    const sepSum = sep.summary;
    const fw = data.fedwatch;
    const fwSum = fw.summary;

    grid.innerHTML = `
      <a class="fed-entry-card" href="fed-rates/#sep">
        <div>
          <div class="fed-entry-top">
            <span class="fed-entry-kicker">美联储 SEP</span>
            <span class="fed-entry-meta">${esc(sep.releaseLabel)}</span>
          </div>
          <div class="fed-entry-main" style="margin-top:8px;">
            <span class="fed-entry-value">${esc(sepSum.focusYear)} 中位数 ${sepSum.focusMedian.toFixed(1)}%</span>
            <span class="fed-entry-meta">Long Run ${sepSum.longerRunMedian.toFixed(1)}%</span>
          </div>
        </div>
        <div class="fed-entry-foot">
          <span>中央趋势 ${esc(sepSum.focusCentralTendency)}%</span>
          <span class="fed-entry-cta">点阵图与 SEP →</span>
        </div>
      </a>

      <a class="fed-entry-card" href="fed-rates/#fedwatch">
        <div>
          <div class="fed-entry-top">
            <span class="fed-entry-kicker">CME FedWatch</span>
            <span class="fed-entry-meta">下次会议 ${esc(fwSum.nextMeetingLabel)}</span>
          </div>
          <div class="fed-entry-main" style="margin-top:8px;">
            <span class="fed-entry-value">${esc(fwSum.nextTopActionLabel)} ${fwSum.nextTopProb.toFixed(1)}%</span>
            <span class="fed-entry-meta">${esc(fwSum.nextTopRangePct)}</span>
          </div>
        </div>
        <div class="fed-entry-foot">
          <span>基准日 ${esc(fw.asOfDate)}</span>
          <span class="fed-entry-cta">各次会议概率 →</span>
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

    // Current target midpoint reference line
    let currentLine = "";
    if (targetMidpoint >= minRate && targetMidpoint <= maxRate) {
      const cy = yFor(targetMidpoint);
      currentLine = `
        <line x1="${padL}" y1="${cy.toFixed(1)}" x2="${width - padR}" y2="${cy.toFixed(1)}"
              stroke="#5d7b5a" stroke-width="1.5" stroke-dasharray="5 4" />
        <text x="${width - padR}" y="${(cy - 5).toFixed(1)}" text-anchor="end" font-size="10.5" font-weight="600" fill="#466343">当前中点 ${targetMidpoint.toFixed(3)}%</text>
      `;
    }

    // X-axis labels + median markers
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

    // Render individual dots (grouped horizontally at each (horizon, rate))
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

  function renderSepPanel(page, data) {
    const sep = data.sep;
    const sum = sep.summary;
    const policy = data.policyRate;

    const metaEl = page.querySelector("[data-sep-meta]");
    if (metaEl) {
      metaEl.textContent = `${sep.releaseLabel} FOMC 议息会议发布（${sep.releaseDate}）· 对比基准：${sep.previousLabel}预测`;
    }
    const srcLink = page.querySelector("[data-sep-source-link]");
    if (srcLink && sep.sourceUrl) srcLink.href = sep.sourceUrl;

    const container = page.querySelector("[data-sep-content]");
    if (!container) return;

    const deltaSign = sum.focusDeltaBps > 0 ? `+${sum.focusDeltaBps}bp` : sum.focusDeltaBps < 0 ? `${sum.focusDeltaBps}bp` : "持平";
    const lrDelta = sum.longerRunDeltaBps > 0 ? `较上期 +${sum.longerRunDeltaBps}bp` : sum.longerRunDeltaBps < 0 ? `较上期 ${sum.longerRunDeltaBps}bp` : "与上期持平";

    container.innerHTML = `
      <div class="sep-kpi-grid">
        <div class="sep-kpi">
          <div class="sep-kpi-label">${esc(sum.focusYear)} 年利率中位数</div>
          <div class="sep-kpi-val">${sum.focusMedian.toFixed(1)}%</div>
          <div class="sep-kpi-sub">较${esc(sep.previousLabel)} ${esc(deltaSign)}</div>
        </div>
        <div class="sep-kpi">
          <div class="sep-kpi-label">${esc(sum.focusYear)} 年中央趋势</div>
          <div class="sep-kpi-val">${esc(sum.focusCentralTendency)}%</div>
          <div class="sep-kpi-sub">剔除最高/最低各 3 人共识</div>
        </div>
        <div class="sep-kpi">
          <div class="sep-kpi-label">Long Run 长期中性利率</div>
          <div class="sep-kpi-val">${sum.longerRunMedian.toFixed(1)}%</div>
          <div class="sep-kpi-sub">${esc(lrDelta)} · 中央趋势 ${esc(sum.longerRunCentralTendency)}%</div>
        </div>
        <div class="sep-kpi">
          <div class="sep-kpi-label">点阵图投票人数</div>
          <div class="sep-kpi-val">${sum.participants} 位</div>
          <div class="sep-kpi-sub">全区间 ${esc(sum.focusRange)}%</div>
        </div>
      </div>

      <div class="sep-subhead">
        <h3>点阵图（FOMC 官员利率预期分布）</h3>
        <span class="sep-subhead-note">每个圆点代表 1 位官员，悬停查看精确档位</span>
      </div>
      <div class="dotplot-wrap" data-dotplot-wrap>
        ${renderDotPlotSvg(sep.dotPlot, policy.targetMidpoint)}
        <div class="dotplot-tooltip" data-dotplot-tip hidden></div>
        <div class="dotplot-legend">
          <span class="dotplot-legend-item"><span class="dotplot-swatch dotplot-swatch--dot"></span>单个官员预测</span>
          <span class="dotplot-legend-item"><span class="dotplot-swatch dotplot-swatch--median"></span>SEP 中位数</span>
          <span class="dotplot-legend-item"><span class="dotplot-swatch dotplot-swatch--current"></span>当前目标中点（${policy.targetMidpoint.toFixed(3)}%）</span>
        </div>
      </div>

      <div class="sep-subhead">
        <h3>完整 SEP 经济预测对比表</h3>
        <div class="fed-tabs" role="tablist" aria-label="切换 SEP 统计口径">
          <button type="button" class="fed-tab is-active" data-sep-tab="median" aria-selected="true">中位数 (Median)</button>
          <button type="button" class="fed-tab" data-sep-tab="ct" aria-selected="false">中央趋势 (Central Tendency)</button>
          <button type="button" class="fed-tab" data-sep-tab="range" aria-selected="false">全区间 (Range)</button>
        </div>
      </div>
      <div data-sep-table-wrap>
        ${renderSepTable(sep, "median")}
      </div>
    `;

    // Bind tooltip on dotplot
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

    // Bind table mode tabs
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

  function renderMeetingDetail(meeting, policy) {
    const maxProb = Math.max(...meeting.buckets.map((b) => b.prob), 1);
    const topSteps = meeting.topBucket ? meeting.topBucket.steps : null;

    const barsHtml = meeting.buckets
      .map((b) => {
        const heightPct = Math.max(4, Math.round((b.prob / Math.max(maxProb, 50)) * 100));
        const isTop = b.steps === topSteps;
        return `
          <div class="fw-bar-col ${isTop ? "is-top" : ""}">
            <div class="fw-bar-track">
              <span class="fw-bar-pct">${b.prob.toFixed(1)}%</span>
              <div class="fw-bar-fill" style="height:${heightPct}%"></div>
            </div>
            <div class="fw-bar-labels">
              <span class="fw-bar-action">${esc(b.actionLabel)}</span>
              <span class="fw-bar-range">${esc(b.rangePct)}</span>
            </div>
          </div>
        `;
      })
      .join("");

    return `
      <div class="fw-info-strip">
        <div class="fw-info-card">
          <span>会议日期</span>
          <strong>${esc(meeting.label)}${meeting.hasSep ? " · 含 SEP" : ""}</strong>
        </div>
        <div class="fw-info-card">
          <span>对应期货合约</span>
          <strong>${esc(meeting.contract)}</strong>
        </div>
        <div class="fw-info-card">
          <span>期货报价 / 隐含月均利率</span>
          <strong>${meeting.futuresPrice.toFixed(4)} / ${meeting.impliedAvgRate.toFixed(2)}%</strong>
        </div>
        <div class="fw-info-card">
          <span>最可能结果</span>
          <strong>${esc(meeting.topBucket ? `${meeting.topBucket.actionLabel}（${meeting.topBucket.prob.toFixed(1)}%）` : "—")}</strong>
        </div>
      </div>

      <div class="fw-tri-bar">
        <div class="fw-tri-cell fw-tri-cell--ease">
          <span>降息概率（EASE）</span>
          <strong>${meeting.easeProb.toFixed(1)}%</strong>
        </div>
        <div class="fw-tri-cell fw-tri-cell--hold">
          <span>维持不变（NO CHANGE）</span>
          <strong>${meeting.noChangeProb.toFixed(1)}%</strong>
        </div>
        <div class="fw-tri-cell fw-tri-cell--hike">
          <span>加息概率（HIKE）</span>
          <strong>${meeting.hikeProb.toFixed(1)}%</strong>
        </div>
      </div>

      <div class="fw-bars-wrap">
        <div class="fw-bars-title">
          <strong>${esc(meeting.label)} FOMC 目标利率概率分布</strong>
          <span>当前目标区间：${esc(policy.targetLabel)}</span>
        </div>
        <div class="fw-bars-grid">
          ${barsHtml}
        </div>
      </div>
    `;
  }

  function renderFedWatchMatrix(meetings) {
    const allStepsSet = new Set();
    meetings.forEach((m) => m.buckets.forEach((b) => allStepsSet.add(b.steps)));
    const allSteps = Array.from(allStepsSet).sort((a, b) => a - b);

    // Map steps -> rangePct & actionLabel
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

    return `
      <div class="sep-subhead">
        <h3>未来各次 FOMC 会议概率总览矩阵</h3>
        <span class="sep-subhead-note">* 标记表示该次会议同步发布 SEP 点阵图</span>
      </div>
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
    `;
  }

  function renderFedWatchPanel(page, data) {
    const fw = data.fedwatch;
    const policy = data.policyRate;
    const meetings = fw.meetings || [];

    const metaEl = page.querySelector("[data-fw-meta]");
    if (metaEl) {
      metaEl.textContent = `期货报价日 ${fw.asOfDate} · EFFR ${policy.effr.toFixed(2)}%（${policy.effrDate}）· 覆盖未来 ${meetings.length} 次 FOMC 会议`;
    }

    const container = page.querySelector("[data-fw-content]");
    if (!container || !meetings.length) return;

    const tabsHtml = meetings
      .map(
        (m, idx) => `
        <button type="button" class="fw-meeting-btn ${idx === 0 ? "is-active" : ""}" data-fw-idx="${idx}">
          ${esc(m.shortLabel)}${m.hasSep ? '<span class="fw-sep-star" title="含 SEP 点阵图">*</span>' : ""}
        </button>
      `
      )
      .join("");

    container.innerHTML = `
      <div class="fw-meeting-tabs" role="tablist" aria-label="选择 FOMC 会议日期">
        ${tabsHtml}
      </div>
      <div data-fw-detail>
        ${renderMeetingDetail(meetings[0], policy)}
      </div>
      ${renderFedWatchMatrix(meetings)}
      <p class="fed-method-note">
        计算说明：${esc(fw.methodology)} 点击页面顶部「手动更新数据」按钮即可通过 GitHub Actions 按需更新静态快照；与盘中实时报价相比可能存在 0.5%–1.5% 左右的日内波动差异。
      </p>
    `;

    const detailWrap = container.querySelector("[data-fw-detail]");
    container.querySelectorAll("[data-fw-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-fw-idx"));
        container.querySelectorAll("[data-fw-idx]").forEach((b) => b.classList.toggle("is-active", b === btn));
        if (detailWrap && meetings[idx]) {
          detailWrap.innerHTML = renderMeetingDetail(meetings[idx], policy);
        }
      });
    });
  }

  function bindDispatchButton(page) {
    const btn = page.querySelector("[data-fed-dispatch-btn]");
    const statusEl = page.querySelector("[data-fed-dispatch-status]");
    if (!btn || !statusEl) return;

    btn.addEventListener("click", async () => {
      btn.disabled = true;
      btn.textContent = "↻ 正在触发更新…";
      statusEl.textContent = "正在派发 GitHub Actions workflow_dispatch…";

      try {
        const res = await fetch(DISPATCH_ENDPOINT, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });
        const payload = await res.json().catch(() => ({}));
        const actionsUrl = payload.actionsUrl || ACTIONS_WORKFLOW_URL;

        if (res.ok || res.status === 202) {
          btn.textContent = "✓ 已启动更新";
          statusEl.innerHTML = `${esc(payload.message || "已启动更新，约 1–2 分钟后刷新页面生效。")}<a href="${esc(actionsUrl)}" target="_blank" rel="noreferrer">查看运行进度 ↗</a>`;
          setTimeout(() => {
            btn.disabled = false;
            btn.textContent = "↻ 手动更新数据";
          }, 15000);
          return;
        }

        if (res.status === 429) {
          btn.disabled = false;
          btn.textContent = "↻ 手动更新数据";
          statusEl.innerHTML = `${esc(payload.message || "刚刚已触发更新，请稍后再试。")}<a href="${esc(actionsUrl)}" target="_blank" rel="noreferrer">查看运行进度 ↗</a>`;
          return;
        }

        throw new Error(payload.message || `HTTP ${res.status}`);
      } catch (err) {
        btn.disabled = false;
        btn.textContent = "↻ 手动更新数据";
        statusEl.innerHTML = `自动触发失败（${esc(err.message)}），可<a href="${esc(ACTIONS_WORKFLOW_URL)}" target="_blank" rel="noreferrer">前往 GitHub Actions 手动运行 ↗</a>`;
      }
    });
  }

  function renderPage(page, data) {
    const badges = page.querySelector("[data-fed-policy-badges]");
    if (badges) {
      const p = data.policyRate;
      badges.innerHTML = `
        <div class="fed-rate-badge">
          <span>当前目标区间</span>
          <strong>${esc(p.targetLabel)}</strong>
        </div>
        <div class="fed-rate-badge">
          <span>有效利率 EFFR</span>
          <strong>${p.effr.toFixed(2)}%</strong>
        </div>
        <div class="fed-rate-badge">
          <span>最近同步</span>
          <strong>${esc(formatTimestamp(data.generatedAt))}</strong>
        </div>
      `;
    }
    renderSepPanel(page, data);
    renderFedWatchPanel(page, data);
  }

  async function init() {
    const homeRoot = document.querySelector("[data-fed-rates-home]");
    const pageRoot = document.querySelector("[data-fed-rates-page]");
    if (!homeRoot && !pageRoot) return;
    if (pageRoot) bindDispatchButton(pageRoot);

    const url = pageRoot ? SNAPSHOT_REL_PAGE : SNAPSHOT_REL_HOME;
    try {
      const resp = await fetch(`${url}?t=${Math.floor(Date.now() / 60000)}`, { cache: "no-cache" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      if (homeRoot) renderHome(homeRoot, data);
      if (pageRoot) renderPage(pageRoot, data);
    } catch (err) {
      const msg = `暂时无法载入美联储利率数据（${err.message}）。`;
      if (homeRoot) {
        const g = homeRoot.querySelector("[data-fed-rates-home-grid]");
        if (g) g.innerHTML = `<p class="fed-entry-brief">${esc(msg)}</p>`;
      }
      if (pageRoot) {
        const s = pageRoot.querySelector("[data-sep-content]");
        if (s) s.innerHTML = `<p role="alert">${esc(msg)}</p>`;
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
