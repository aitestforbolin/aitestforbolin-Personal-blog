// 用途：首页与明细页按同一份配置展示 FRED 实际值与近月/近周交互图，失败时保留缓存并标明状态。
(function () {
  "use strict";
  const homeRoot = document.querySelector("[data-us-macro-home]");
  const pageRoot = document.querySelector("[data-us-macro-page]");
  if (!homeRoot && !pageRoot) return;
  const prefix = pageRoot ? "../" : "";
  const RANGES = [6, 12, 24];
  let config, currentData, loading = false, selectedRange = 12, hashScrolled = false;
  const activeReadingByMetric = Object.create(null);

  function escapeHtml(value) {
    return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
  }
  function periodText(value, frequency) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    if (!match) return value || "所属期待核实";
    if (frequency === "quarterly") return `${match[1]}年Q${Math.floor((Number(match[2]) - 1) / 3) + 1}`;
    return frequency === "weekly" ? `${match[1]}年${Number(match[2])}月${Number(match[3])}日` : `${match[1]}年${Number(match[2])}月`;
  }
  function shortPeriod(value, frequency) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
    if (!match) return value || "";
    if (frequency === "quarterly") return `${match[1].slice(2)}Q${Math.floor((Number(match[2]) - 1) / 3) + 1}`;
    return frequency === "weekly" ? `${match[1].slice(2)}/${match[2]}/${match[3]}` : `${match[1].slice(2)}/${match[2]}`;
  }
  function syncTime(value) {
    if (!value || !Number.isFinite(Date.parse(value))) return "尚无成功同步";
    return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(value));
  }
  function formatTick(value, reading) {
    let rounded = Number(value.toFixed(reading.precision ?? 1));
    if (Object.is(rounded, -0)) rounded = 0;
    const text = rounded.toFixed(reading.precision ?? 1);
    if (reading.unit === "%") return `${text}%`;
    if (reading.unit === "万人") return `${text}万`;
    if (reading.unit === "亿人") return `${text}亿`;
    if (reading.unit === "小时") return `${text}h`;
    if (reading.unit === "个") return `${text}个`;
    return text;
  }
  function shortDimension(label) {
    const match = /^\d+\.\s*([^\s（(]+)/.exec(label || "");
    return match ? match[1] : "";
  }
  async function getJson(url) {
    const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(60000) });
    const body = await response.json();
    if (!response.ok && !Array.isArray(body.groups)) throw new Error("data_unavailable");
    return body;
  }

  // 迁移期间只映射已有历史实际值，不把旧预期、前值或公布日当作新数据。
  function historicalData(data) {
    const oldCards = (data.groups || []).flatMap(group => group.cards || []);
    if (data.headlinePce) oldCards.push(data.headlinePce);
    return { status: "historical", lastSuccessAt: null, groups: config.groups.map(group => ({ ...group,
      metrics: group.metrics.map(metric => {
        const old = oldCards.find(card => card.id === metric.id);
        return { ...metric, source: old?.source || "历史数据", readings: metric.readings.map(reading => {
          const label = { mom: "MoM", yoy: "YoY", change: "Non-Farm Employment Change", level: "Unemployment Rate" }[reading.id];
          let actual = old?.rows?.find(row => row.label === label)?.actual ?? null;
          if (metric.id === "nfp" && actual !== null) {
            const match = /^([+-]?[\d,.]+)k$/i.exec(String(actual));
            actual = match ? `${Number(match[1].replaceAll(",", "")) > 0 ? "+" : ""}${(Number(match[1].replaceAll(",", "")) / 10).toFixed(1)} 万人` : null;
          }
          return { ...reading, actual, period: old?.period || null, status: "historical", history: [] };
        }) };
      }) })) };
  }

  function readingsHtml(metric, period) {
    return (metric.readings || []).map(reading => {
      const stale = reading.status === "stale";
      return `<span class="us-macro-reading"><small>${escapeHtml(reading.label)}</small>
        <strong>${reading.actual === null || reading.actual === undefined ? "—" : escapeHtml(reading.actual)}</strong>
        ${!period && reading.period ? `<small>${escapeHtml(periodText(reading.period, metric.frequency))}</small>` : ""}
        ${stale ? '<small class="us-macro-stale">上次值</small>' : ""}</span>`;
    }).join("");
  }

  function metricPeriod(metric) {
    const sharedPeriod = new Set((metric.readings || []).map(reading => reading.period).filter(Boolean));
    return sharedPeriod.size === 1 ? [...sharedPeriod][0] : null;
  }

  function formatSignedWan(value) {
    let rounded = Number(value.toFixed(1));
    if (Object.is(rounded, -0)) rounded = 0;
    return `${rounded > 0 ? "+" : ""}${rounded.toFixed(1)} 万人`;
  }

  function computeNfpAverages(reading) {
    const valid = (Array.isArray(reading?.history) ? reading.history : [])
      .filter(item => item && typeof item.value === "number" && Number.isFinite(item.value));
    const avg = count => {
      if (valid.length < count) return null;
      const slice = valid.slice(-count);
      const mean = slice.reduce((sum, item) => sum + item.value, 0) / count;
      return { value: mean, text: formatSignedWan(mean) };
    };
    return { avg3: avg(3), avg12: avg(12) };
  }

  function formatSignedPct(value) {
    let rounded = Number(value.toFixed(1));
    if (Object.is(rounded, -0)) rounded = 0;
    return `${rounded > 0 ? "+" : ""}${rounded.toFixed(1)}%`;
  }

  // 用高精度单月变动率复利年化：((∏(1+r_i))^(12/m) - 1) × 100%，等价于原始指数复利年化。
  function computeAnnualizedRate(momReading) {
    const valid = (Array.isArray(momReading?.history) ? momReading.history : [])
      .filter(item => item && typeof item.value === "number" && Number.isFinite(item.value));
    const compound = months => {
      if (valid.length < months) return null;
      const slice = valid.slice(-months);
      const ratio = slice.reduce((acc, item) => acc * (1 + item.value / 100), 1);
      const ann = (Math.pow(ratio, 12 / months) - 1) * 100;
      return { value: ann, text: formatSignedPct(ann) };
    };
    return { ann3: compound(3), ann6: compound(6) };
  }

  function computePctAverage(reading, count = 3) {
    const valid = (Array.isArray(reading?.history) ? reading.history : [])
      .filter(item => item && typeof item.value === "number" && Number.isFinite(item.value));
    if (valid.length < count) return null;
    const slice = valid.slice(-count);
    const mean = slice.reduce((sum, item) => sum + item.value, 0) / count;
    return { value: mean, text: formatSignedPct(mean) };
  }

  function formatRevision(reading) {
    const rev = reading?.revision;
    if (rev && rev.period && typeof rev.after === "number" && Number.isFinite(rev.after)) {
      const p = shortPeriod(rev.period, "monthly");
      if (typeof rev.before === "number" && Number.isFinite(rev.before) && typeof rev.delta === "number" && Number.isFinite(rev.delta)) {
        const deltaRounded = Number(rev.delta.toFixed(1));
        if (Math.abs(deltaRounded) < 0.05) return `${p} 无修正 (${formatSignedPct(rev.after)})`;
        return `${p} ${formatSignedPct(rev.before)} → ${formatSignedPct(rev.after)} (${deltaRounded > 0 ? "+" : ""}${deltaRounded.toFixed(1)}pp)`;
      }
      return `${p} ${formatSignedPct(rev.after)}（下期起自动对比）`;
    }
    const valid = (Array.isArray(reading?.history) ? reading.history : [])
      .filter(item => item && typeof item.value === "number" && Number.isFinite(item.value));
    if (valid.length >= 2) {
      const prev = valid[valid.length - 2];
      return `${shortPeriod(prev.period, "monthly")} ${formatSignedPct(prev.value)}（下期起自动对比）`;
    }
    return "—";
  }

  function homeMetricHtml(metric, historical, groupMetrics = []) {
    const readings = metric.readings || [];
    const period = metricPeriod(metric);
    const periodLabel = period ? periodText(period, metric.frequency) : historical ? "历史数据" : readings.some(reading => reading.actual != null) ? "" : "等待同步";
    const dimTag = metric.tag || shortDimension(metric.dimension);
    let subAvgHtml = "";
    if (metric.id === "nfp" && readings[0]) {
      const { avg3, avg12 } = computeNfpAverages(readings[0]);
      if (avg3 || avg12) {
        subAvgHtml = `<div class="us-macro-nfp-home-avgs">
          ${avg3 ? `<span>近3月均值 <b>${escapeHtml(avg3.text)}</b></span>` : ""}
          ${avg12 ? `<span>近12月均值 <b>${escapeHtml(avg12.text)}</b></span>` : ""}
        </div>`;
      }
    } else if (metric.id === "retail-control" && readings[0]) {
      const avg3 = computePctAverage(readings[0], 3);
      const revText = formatRevision(readings[0]);
      if (avg3 || revText !== "—") {
        subAvgHtml = `<div class="us-macro-nfp-home-avgs">
          ${avg3 ? `<span>近3月均值 <b>${escapeHtml(avg3.text)}</b></span>` : ""}
          ${revText !== "—" ? `<span>上月修正 <b>${escapeHtml(revText)}</b></span>` : ""}
        </div>`;
      }
    } else if (metric.id === "ism-services-pmi") {
      const newOrd = groupMetrics.find(m => m.id === "ism-services-new-orders")?.readings?.[0];
      if (newOrd?.actual != null) {
        subAvgHtml = `<div class="us-macro-nfp-home-avgs">
          <span>新订单 <b>${escapeHtml(newOrd.actual)}</b></span>
        </div>`;
      }
    } else if (metric.id === "real-gdp") {
      const nowcast = groupMetrics.find(m => m.id === "gdpnow")?.readings?.[0];
      if (nowcast?.actual != null) {
        const qLabel = nowcast.period ? `${shortPeriod(nowcast.period, "quarterly")} ` : "";
        subAvgHtml = `<div class="us-macro-nfp-home-avgs">
          <span>GDPNow 实时预测 ${escapeHtml(qLabel)}<b>${escapeHtml(nowcast.actual)}</b></span>
        </div>`;
      }
    }
    return `<a class="us-macro-home-row us-macro-home-row-link" href="us-macro/#metric-${escapeHtml(metric.id)}">
      <dt><span class="us-macro-home-name">${escapeHtml(metric.title)}${dimTag ? `<em class="us-macro-dim-tag">${escapeHtml(dimTag)}</em>` : ""}</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
      <dd><span class="us-macro-readings">${readingsHtml(metric, period)}</span>${subAvgHtml}</dd>
    </a>`;
  }

  function slicePoints(reading, frequency, range) {
    const limit = frequency === "weekly" ? Math.round(range * 4.35)
      : frequency === "quarterly" ? (range <= 6 ? 4 : range <= 12 ? 8 : 12)
      : range;
    return (Array.isArray(reading.history) ? reading.history : [])
      .filter(item => item && typeof item.value === "number" && Number.isFinite(item.value))
      .slice(-limit);
  }

  function buildChartSvg(reading, metric, groupId, range) {
    const points = slicePoints(reading, metric.frequency, range);
    if (points.length < 2) {
      return `<div class="us-macro-chart-empty">暂无近月序列 · 更新 Worker 后自动展示近 ${range} 个月图表，或点击右上角前往 FRED 查看。</div>`;
    }
    const isClaims = metric.id === "initial-claims";
    const isRetailControl = metric.id === "retail-control";
    const isIsmPrices = metric.id === "ism-services-prices";
    const isWideSingle = isClaims || metric.id === "earnings" || isRetailControl || isIsmPrices;
    const width = isWideSingle ? 720 : 440, height = isWideSingle ? 196 : 178, left = 52, right = 14, top = 16, bottom = 28;
    const plotW = width - left - right, plotH = height - top - bottom;
    const isBar = (reading.units === "pch" || reading.units === "chg") && !isRetailControl;
    const isPce = metric.id === "core-pce" || metric.id === "headline-pce";
    const showFedTarget = isPce && reading.units === "pc1";
    const showPceMomTarget = isPce && reading.units === "pch";
    const isNfp = metric.id === "nfp";
    const isEarningsYoy = metric.id === "earnings" && reading.id === "yoy";
    const isJoltsLevel = metric.id === "jolts" && reading.id === "level";
    const isJoltsRatio = metric.id === "jolts" && reading.id === "vu-ratio";
    const nfpAvgs = isNfp ? computeNfpAverages(reading) : null;
    const retailAvg3 = isRetailControl ? computePctAverage(reading, 3) : null;
    const values = points.map(point => point.value);
    if (isBar) values.push(0);
    if (showFedTarget) values.push(2);
    if (showPceMomTarget) values.push(0.17);
    if (isNfp) values.push(15, 20, 25, 30);
    if (isEarningsYoy) values.push(3.0, 3.5);
    if (isJoltsLevel) values.push(720, 1220);
    if (isJoltsRatio) values.push(1.2, 2.0);
    if (isClaims) values.push(20, 24, 25, 30);
    if (isRetailControl) values.push(0, 0.2, 0.4, 0.6);
    if (isIsmPrices) values.push(55, 60, 65, 70);
    let minVal = Math.min(...values), maxVal = Math.max(...values);
    if (maxVal - minVal < 0.0001) { maxVal += 1; minVal -= 1; }
    const pad = (maxVal - minVal) * 0.14;
    if (isBar) {
      maxVal = maxVal > 0 ? maxVal + pad : Math.max(0, maxVal);
      minVal = minVal < 0 ? minVal - pad : Math.min(0, minVal);
    } else {
      maxVal += pad;
      minVal -= pad;
    }
    const yFor = val => top + ((maxVal - val) / (maxVal - minVal)) * plotH;
    const step = plotW / points.length;
    const xFor = idx => isBar ? left + step * idx + step / 2 : left + (points.length === 1 ? plotW / 2 : (idx / (points.length - 1)) * plotW);
    const toneClass = groupId === "employment" ? "is-employment" : groupId === "growth" ? "is-growth" : "is-inflation";
    const ticks = [maxVal, isBar && minVal < 0 && maxVal > 0 ? 0 : (maxVal + minVal) / 2, minVal];

    const gridSvg = ticks.map(tick => {
      const y = yFor(tick).toFixed(1);
      const isZero = isBar && Math.abs(tick) < 1e-6;
      return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-grid-line${isZero ? " is-zero" : ""}" />
        <text x="${left - 7}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" class="us-macro-axis-label">${escapeHtml(formatTick(tick, reading))}</text>`;
    }).join("");

    const fedTargetSvg = showFedTarget ? (() => {
      const y = yFor(2).toFixed(1);
      return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-target-line" />
        <text x="${width - right}" y="${(Number(y) - 4).toFixed(1)}" text-anchor="end" class="us-macro-target-label">2% 目标</text>`;
    })() : showPceMomTarget ? (() => {
      const y = yFor(0.17).toFixed(1);
      return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-target-line" />
        <text x="${width - right}" y="${(Number(y) - 4).toFixed(1)}" text-anchor="end" class="us-macro-target-label">0.17% (≈年化2%)</text>`;
    })() : "";

    const nfpBandsSvg = isNfp ? (() => {
      const normTop = yFor(20), normBot = yFor(15);
      const hotTop = yFor(30), hotBot = yFor(25);
      const avg12Svg = nfpAvgs?.avg12 ? (() => {
        const y = yFor(nfpAvgs.avg12.value).toFixed(1);
        return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-avg-line" />
          <text x="${left + 4}" y="${(Number(y) - 3.5).toFixed(1)}" text-anchor="start" class="us-macro-avg-label">12M均值 ${escapeHtml(nfpAvgs.avg12.text)}</text>`;
      })() : "";
      return `<rect x="${left}" y="${hotTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, hotBot - hotTop).toFixed(1)}" class="us-macro-band-hot" />
        <text x="${width - right - 2}" y="${(hotTop + (hotBot - hotTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-hot">过热 25-30万</text>
        <rect x="${left}" y="${normTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, normBot - normTop).toFixed(1)}" class="us-macro-band-normal" />
        <text x="${width - right - 2}" y="${(normTop + (normBot - normTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-normal">正常 15-20万</text>
        ${avg12Svg}`;
    })() : "";

    const earningsZonesSvg = isEarningsYoy ? (() => {
      const warmY = yFor(3.5);
      const coldY = yFor(3.0);
      return `<rect x="${left}" y="${warmY.toFixed(1)}" width="${plotW}" height="${Math.max(1, coldY - warmY).toFixed(1)}" class="us-macro-band-comfort" />
        <line x1="${left}" y1="${warmY.toFixed(1)}" x2="${width - right}" y2="${warmY.toFixed(1)}" class="us-macro-ref-line is-warm" />
        <text x="${width - right}" y="${(warmY - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-warm">3.5% 偏热</text>
        <line x1="${left}" y1="${coldY.toFixed(1)}" x2="${width - right}" y2="${coldY.toFixed(1)}" class="us-macro-ref-line is-cold" />
        <text x="${width - right}" y="${(coldY + 11).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-cold">3.0% 偏冷</text>`;
    })() : "";

    const joltsRefSvg = (isJoltsLevel || isJoltsRatio) ? (() => {
      const peakVal = isJoltsRatio ? 2.0 : 1220;
      const normVal = isJoltsRatio ? 1.2 : 720;
      const peakLabel = isJoltsRatio ? "2022巅峰 ~2.0个" : "2022巅峰 ~1,220万";
      const normLabel = isJoltsRatio ? "2019常态 ~1.2个" : "2019常态 ~720万";
      const peakY = yFor(peakVal);
      const normY = yFor(normVal);
      return `<line x1="${left}" y1="${peakY.toFixed(1)}" x2="${width - right}" y2="${peakY.toFixed(1)}" class="us-macro-ref-line is-warm" />
        <text x="${width - right}" y="${(peakY - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-warm">${peakLabel}</text>
        <line x1="${left}" y1="${normY.toFixed(1)}" x2="${width - right}" y2="${normY.toFixed(1)}" class="us-macro-avg-line" />
        <text x="${width - right}" y="${(normY - 4).toFixed(1)}" text-anchor="end" class="us-macro-avg-label">${normLabel}</text>`;
    })() : "";

    const claimsBandsSvg = isClaims ? (() => {
      const normTop = yFor(24), normBot = yFor(20);
      const warnTop = yFor(30), warnBot = yFor(25);
      return `<rect x="${left}" y="${warnTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, warnBot - warnTop).toFixed(1)}" class="us-macro-band-hot" />
        <line x1="${left}" y1="${warnBot.toFixed(1)}" x2="${width - right}" y2="${warnBot.toFixed(1)}" class="us-macro-ref-line is-warm" />
        <text x="${width - right - 2}" y="${(warnTop + (warnBot - warnTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-hot">警戒 25-30万</text>
        <rect x="${left}" y="${normTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, normBot - normTop).toFixed(1)}" class="us-macro-band-normal" />
        <text x="${width - right - 2}" y="${(normTop + (normBot - normTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-normal">正常 20-24万</text>`;
    })() : "";

    const retailControlZonesSvg = isRetailControl ? (() => {
      const normTop = yFor(0.4), normBot = yFor(0.2);
      const warmY = yFor(0.6);
      const stallY = yFor(0.0);
      const avg3Svg = retailAvg3 ? (() => {
        const y = yFor(retailAvg3.value).toFixed(1);
        return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-avg-line" />
          <text x="${left + 4}" y="${(Number(y) - 3.5).toFixed(1)}" text-anchor="start" class="us-macro-avg-label">3M均值 ${escapeHtml(retailAvg3.text)}</text>`;
      })() : "";
      return `<rect x="${left}" y="${normTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, normBot - normTop).toFixed(1)}" class="us-macro-band-normal" />
        <text x="${width - right - 2}" y="${(normTop + (normBot - normTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-normal">健康温和 +0.2%~+0.4%</text>
        <line x1="${left}" y1="${warmY.toFixed(1)}" x2="${width - right}" y2="${warmY.toFixed(1)}" class="us-macro-ref-line is-warm" />
        <text x="${width - right}" y="${(warmY - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-warm">≥+0.6% 偏热警报</text>
        <line x1="${left}" y1="${stallY.toFixed(1)}" x2="${width - right}" y2="${stallY.toFixed(1)}" class="us-macro-ref-line is-cold" />
        <text x="${width - right}" y="${(stallY + 11).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-cold">≤0.0% 疲软/熄火</text>
        ${avg3Svg}`;
    })() : "";

    const ismPricesZonesSvg = isIsmPrices ? (() => {
      const normTop = yFor(60), normBot = yFor(55);
      const surgeY = yFor(65);
      const hotY = yFor(70);
      return `<rect x="${left}" y="${normTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, normBot - normTop).toFixed(1)}" class="us-macro-band-normal" />
        <text x="${width - right - 2}" y="${(normTop + (normBot - normTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-normal">常态温和 55–60</text>
        <line x1="${left}" y1="${surgeY.toFixed(1)}" x2="${width - right}" y2="${surgeY.toFixed(1)}" class="us-macro-ref-line is-warm" />
        <text x="${width - right}" y="${(surgeY - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-warm">65 成本飙升</text>
        <line x1="${left}" y1="${hotY.toFixed(1)}" x2="${width - right}" y2="${hotY.toFixed(1)}" class="us-macro-ref-line is-warm" />
        <text x="${width - right}" y="${(hotY - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-warm">70 高压警报</text>`;
    })() : "";

    let seriesSvg = "";
    if (isBar) {
      const zeroY = yFor(0);
      const barW = Math.max(6, Math.min(24, step * 0.62));
      seriesSvg = points.map((point, idx) => {
        const y = yFor(point.value);
        const barY = Math.min(y, zeroY);
        const barH = Math.max(2, Math.abs(y - zeroY));
        const x = (xFor(idx) - barW / 2).toFixed(1);
        const isLast = idx === points.length - 1;
        const negClass = point.value < 0 ? " is-negative" : "";
        return `<rect x="${x}" y="${barY.toFixed(1)}" width="${barW.toFixed(1)}" height="${barH.toFixed(1)}" rx="3" class="us-macro-bar ${toneClass}${negClass}${isLast ? " is-active" : ""}" data-chart-item="${idx}" />`;
      }).join("");
    } else {
      const coords = points.map((point, idx) => [xFor(idx), yFor(point.value)]);
      const linePath = coords.map(([x, y], idx) => `${idx === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
      const areaPath = `${linePath} L${coords[coords.length - 1][0].toFixed(1)},${(top + plotH).toFixed(1)} L${coords[0][0].toFixed(1)},${(top + plotH).toFixed(1)} Z`;
      const dense = points.length > 30;
      const dots = coords.map(([x, y], idx) => {
        const isLast = idx === points.length - 1;
        const r = isLast ? 4 : dense ? 0 : 2.8;
        return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" class="us-macro-dot ${toneClass}${dense ? " is-dense" : ""}${isLast ? " is-active" : ""}" data-chart-item="${idx}" />`;
      }).join("");
      seriesSvg = `<path d="${areaPath}" class="us-macro-area ${toneClass}" />
        <path d="${linePath}" class="us-macro-line ${toneClass}" />${dots}`;
    }

    const labelIndices = new Set([0, points.length - 1]);
    if (points.length >= 5) labelIndices.add(Math.floor((points.length - 1) / 2));
    if (points.length >= 10) {
      labelIndices.add(Math.floor((points.length - 1) / 3));
      labelIndices.add(Math.floor(((points.length - 1) * 2) / 3));
    }
    const xLabelsSvg = [...labelIndices].sort((a, b) => a - b).map(idx => {
      const x = xFor(idx);
      const anchor = idx === 0 ? "start" : idx === points.length - 1 ? "end" : "middle";
      return `<text x="${x.toFixed(1)}" y="${height - 8}" text-anchor="${anchor}" class="us-macro-axis-label">${escapeHtml(shortPeriod(points[idx].period, metric.frequency))}</text>`;
    }).join("");

    const hitsSvg = points.map((point, idx) => {
      const center = xFor(idx);
      const hitW = isBar ? step : plotW / Math.max(1, points.length - 1);
      const hitX = Math.max(left, center - hitW / 2);
      const clippedW = Math.min(width - right - hitX, hitW);
      return `<rect x="${hitX.toFixed(1)}" y="${top}" width="${Math.max(3, clippedW).toFixed(1)}" height="${plotH}" class="us-macro-hit" tabindex="0" role="img" aria-label="${escapeHtml(`${periodText(point.period, metric.frequency)} ${point.actual}`)}" data-point-index="${idx}" data-period="${escapeHtml(point.period)}" data-actual="${escapeHtml(point.actual)}" data-frequency="${escapeHtml(metric.frequency || "monthly")}" />`;
    }).join("");

    return `<svg class="us-macro-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="false">
      ${gridSvg}${nfpBandsSvg}${earningsZonesSvg}${joltsRefSvg}${claimsBandsSvg}${retailControlZonesSvg}${ismPricesZonesSvg}${fedTargetSvg}${seriesSvg}${xLabelsSvg}${hitsSvg}
    </svg>`;
  }

  function detailMetricHtml(metric, groupId, historical) {
    const readings = metric.readings || [];
    const period = metricPeriod(metric);
    const periodLabel = period ? periodText(period, metric.frequency) : historical ? "历史数据" : readings.some(reading => reading.actual != null) ? "" : "等待同步";
    const defaultReadingId = readings.some(r => r.id === "yoy") ? "yoy" : readings[0]?.id;
    const activeId = activeReadingByMetric[metric.id] && readings.some(r => r.id === activeReadingByMetric[metric.id])
      ? activeReadingByMetric[metric.id] : defaultReadingId;
    const activeReading = readings.find(r => r.id === activeId) || readings[0];
    const points = activeReading ? slicePoints(activeReading, metric.frequency, selectedRange) : [];
    const latestPoint = points[points.length - 1];
    const defaultReadout = latestPoint ? `${periodText(latestPoint.period, metric.frequency)} · ${latestPoint.actual}` : (activeReading?.actual ? `${periodText(activeReading.period, metric.frequency)} · ${activeReading.actual}` : "—");
    const fredUrl = metric.sourceUrl || `https://fred.stlouisfed.org/series/${metric.seriesId}`;
    const sourceLinkLabel = metric.source === "ISM" ? "ISM 官网 ↗" : "FRED 原表 ↗";
    const tabsHtml = readings.length > 1
      ? `<div class="us-macro-reading-tabs" role="tablist">${readings.map(reading =>
        `<button type="button" class="us-macro-tab${reading.id === activeId ? " is-active" : ""}" data-macro-reading="${escapeHtml(reading.id)}" data-metric-id="${escapeHtml(metric.id)}">${escapeHtml(reading.label)}</button>`
      ).join("")}</div>`
      : `<span class="us-macro-chart-unit">${escapeHtml(activeReading?.label || "")}</span>`;

    let benchmarkPanelHtml = "";
    if (metric.id === "nfp" && activeReading) {
      const { avg3, avg12 } = computeNfpAverages(activeReading);
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-avgs">
          <span class="us-macro-nfp-stat"><small>近3个月均值</small><b>${escapeHtml(avg3 ? avg3.text : "—")}</b></span>
          <span class="us-macro-nfp-stat"><small>过去12个月均值</small><b>${escapeHtml(avg12 ? avg12.text : "—")}</b></span>
        </div>
        <div class="us-macro-nfp-norms">
          <span>历史常态参考</span>
          <span class="us-macro-norm-chip is-normal">正常增速 15–20 万人/月</span>
          <span class="us-macro-norm-chip is-hot">过热增速 25–30 万人/月</span>
        </div>
      </div>`;
    } else if (metric.id === "jolts") {
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-norms">
          <span>历史参照</span>
          <span class="us-macro-norm-chip is-normal">2019常态 约720万 (~1.2个)</span>
          <span class="us-macro-norm-chip is-hot">2022年3月巅峰 约1,220万 (~2.0个)</span>
        </div>
      </div>`;
    } else if (metric.id === "earnings" && activeReading?.id === "yoy") {
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-norms">
          <span>同比参考区间</span>
          <span class="us-macro-norm-chip is-cold">&lt; 3.0% 偏冷区</span>
          <span class="us-macro-norm-chip is-normal">3.0%–3.5% 舒适均衡区</span>
          <span class="us-macro-norm-chip is-hot">&gt; 3.5% 偏热区</span>
        </div>
        <span class="us-macro-bridge-note">滞后指标 · 用于验证就业韧性，并观察用工成本与消费能力向下方通胀板块的传导 ↓</span>
      </div>`;
    } else if (metric.id === "initial-claims") {
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-norms">
          <span>警报尺子</span>
          <span class="us-macro-norm-chip is-normal">正常安全区 20–24 万人</span>
          <span class="us-macro-norm-chip is-hot">警戒区间 连续冲破 25–30 万人</span>
        </div>
      </div>`;
    } else if (metric.id === "core-pce") {
      const momReading = readings.find(r => r.id === "mom");
      const { ann3, ann6 } = computeAnnualizedRate(momReading);
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-avgs">
          <span class="us-macro-nfp-stat"><small>近3个月复利年化</small><b>${escapeHtml(ann3 ? ann3.text : "—")}</b></span>
          <span class="us-macro-nfp-stat"><small>近6个月复利年化</small><b>${escapeHtml(ann6 ? ann6.text : "—")}</b></span>
        </div>
        <span class="us-macro-bridge-note">剔除食品与能源，美联储实际紧盯的核心趋势（同比目标 2.0%，月率约 0.17%）。</span>
      </div>`;
    } else if (metric.id === "headline-pce") {
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <span class="us-macro-bridge-note">含食品与能源，美联储法定 2.0% 物价稳定锚点；短期受油价与菜价扰动较大。</span>
      </div>`;
    } else if (metric.id === "real-pce") {
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <span class="us-macro-bridge-note">消费的「量」· 剔除涨价后的真实消费支出环比，与上方 PCE「价」对照判断是否只涨价不增量。</span>
      </div>`;
    } else if (metric.id === "real-dpi") {
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <span class="us-macro-bridge-note">到手「真收入」· 税后剔除通胀的可支配收入环比（留意一次性医保退费等非经常项）。</span>
      </div>`;
    } else if (metric.id === "retail-control" && activeReading) {
      const avg3 = computePctAverage(activeReading, 3);
      const { ann3 } = computeAnnualizedRate(activeReading);
      const revText = formatRevision(activeReading);
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-avgs">
          <span class="us-macro-nfp-stat"><small>近3个月均值</small><b>${escapeHtml(avg3 ? `${avg3.text}${ann3 ? `（折合年化 ${ann3.text}）` : ""}` : "—")}</b></span>
          <span class="us-macro-nfp-stat"><small>上月前值修正</small><b>${escapeHtml(revText)}</b></span>
        </div>
        <div class="us-macro-nfp-norms">
          <span>标尺分区</span>
          <span class="us-macro-norm-chip is-normal">健康温和 +0.2% ~ +0.4%（年化 2.5%–5%）</span>
          <span class="us-macro-norm-chip is-hot">偏热警报 ≥ +0.6%（尤其连续 2–3 个月）</span>
          <span class="us-macro-norm-chip is-cold">疲软 / 熄火 ≤ 0.0%（连续持平或转负）</span>
        </div>
        <span class="us-macro-bridge-note">MARTS 零售贸易 (RSXFS) 剔除汽车 (RSMVPD)、加油站 (RSGASS)、建材 (RSBMGESD) 与餐饮服务，聚焦日常商品与电商消费；服务偏刚性，商品消费转弱往往是经济走弱的先行拐点。</span>
      </div>`;
    } else if (metric.id === "ism-services-prices") {
      benchmarkPanelHtml = `<div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-norms">
          <span>成本压力标尺（非看 50）</span>
          <span class="us-macro-norm-chip is-normal">55–60 温和通胀常态区</span>
          <span class="us-macro-norm-chip is-hot">冲破 65 成本明显飙升</span>
          <span class="us-macro-norm-chip is-hot">逼近/突破 70 利润压缩或向客户涨价</span>
        </div>
        <span class="us-macro-bridge-note">服务业价格支付已连续 110+ 个月位于 50 上方，温和通胀期常态落在 55–60；冲至 68–73 意味着 35%–50% 企业单月同时报告进货成本涨价。</span>
      </div>`;
    }

    const wideClass = metric.id === "initial-claims" || metric.id === "earnings" || metric.id === "retail-control" || metric.id === "ism-services-prices" ? " is-wide" : "";
    const stepBadge = metric.step ? `<span class="us-macro-step-badge">${escapeHtml(metric.step)}</span>` : "";
    return `<article class="us-macro-chart-card${wideClass}" id="metric-${escapeHtml(metric.id)}" data-metric-id="${escapeHtml(metric.id)}">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt>${stepBadge}<span>${escapeHtml(metric.title)}</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">${readingsHtml(metric, period)}</span></dd>
        </dl>
        <a class="us-macro-fred-link" href="${escapeHtml(fredUrl)}" target="_blank" rel="noopener noreferrer">${sourceLinkLabel}</a>
      </div>
      ${benchmarkPanelHtml}
      <div class="us-macro-chart-bar">
        ${tabsHtml}
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${activeReading ? buildChartSvg(activeReading, metric, groupId, selectedRange) : ""}
      </div>
    </article>`;
  }

  function buildDualAxisChartSvg(unempReading, partReading, range) {
    const leftPts = slicePoints(unempReading, "monthly", range);
    const rightPts = slicePoints(partReading, "monthly", range);
    const leftMap = new Map(leftPts.map(p => [p.period, p]));
    const rightMap = new Map(rightPts.map(p => [p.period, p]));
    const periods = [...new Set([...leftPts.map(p => p.period), ...rightPts.map(p => p.period)])].sort().slice(-range);
    if (periods.length < 2) {
      return `<div class="us-macro-chart-empty">暂无近月序列 · 更新 Worker 后自动展示近 ${range} 个月同图对照，或点击右上角前往 FRED 查看。</div>`;
    }
    const width = 720, height = 212, left = 48, right = 48, top = 18, bottom = 28;
    const plotW = width - left - right, plotH = height - top - bottom;
    const scaleY = pts => {
      const vals = pts.map(p => p.value);
      let minVal = Math.min(...vals), maxVal = Math.max(...vals);
      if (maxVal - minVal < 0.0001) { maxVal += 0.5; minVal -= 0.5; }
      const pad = (maxVal - minVal) * 0.16;
      maxVal += pad; minVal -= pad;
      return { minVal, maxVal, yFor: v => top + ((maxVal - v) / (maxVal - minVal)) * plotH };
    };
    const leftScale = scaleY(leftPts.length ? leftPts : [{ value: 4 }]);
    const rightScale = scaleY(rightPts.length ? rightPts : [{ value: 62 }]);
    const xFor = idx => left + (periods.length === 1 ? plotW / 2 : (idx / (periods.length - 1)) * plotW);

    const leftTicks = [leftScale.maxVal, (leftScale.maxVal + leftScale.minVal) / 2, leftScale.minVal];
    const rightTicks = [rightScale.maxVal, (rightScale.maxVal + rightScale.minVal) / 2, rightScale.minVal];
    const gridSvg = leftTicks.map((tick, idx) => {
      const y = leftScale.yFor(tick).toFixed(1);
      const rTick = rightTicks[idx];
      return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-grid-line" />
        <text x="${left - 7}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" class="us-macro-axis-label is-dual-left">${escapeHtml(formatTick(tick, unempReading))}</text>
        <text x="${width - right + 7}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="start" class="us-macro-axis-label is-dual-right">${escapeHtml(formatTick(rTick, partReading))}</text>`;
    }).join("");

    const makeSeries = (map, scale, cls) => {
      const coords = [];
      let dots = "";
      periods.forEach((period, idx) => {
        const pt = map.get(period);
        if (!pt) return;
        const x = xFor(idx), y = scale.yFor(pt.value);
        coords.push([x, y]);
        const isLast = idx === periods.length - 1;
        dots += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${isLast ? 4 : 2.8}" class="us-macro-dot ${cls}${isLast ? " is-active" : ""}" data-chart-item="${idx}" />`;
      });
      const path = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
      return `${path ? `<path d="${path}" class="us-macro-line ${cls}" />` : ""}${dots}`;
    };
    const leftSeriesSvg = makeSeries(leftMap, leftScale, "is-inflation");
    const rightSeriesSvg = makeSeries(rightMap, rightScale, "is-employment");

    const labelIndices = new Set([0, periods.length - 1]);
    if (periods.length >= 5) labelIndices.add(Math.floor((periods.length - 1) / 2));
    if (periods.length >= 10) {
      labelIndices.add(Math.floor((periods.length - 1) / 3));
      labelIndices.add(Math.floor(((periods.length - 1) * 2) / 3));
    }
    const xLabelsSvg = [...labelIndices].sort((a, b) => a - b).map(idx => {
      const x = xFor(idx);
      const anchor = idx === 0 ? "start" : idx === periods.length - 1 ? "end" : "middle";
      return `<text x="${x.toFixed(1)}" y="${height - 8}" text-anchor="${anchor}" class="us-macro-axis-label">${escapeHtml(shortPeriod(periods[idx], "monthly"))}</text>`;
    }).join("");

    const hitsSvg = periods.map((period, idx) => {
      const center = xFor(idx);
      const hitW = plotW / Math.max(1, periods.length - 1);
      const hitX = Math.max(left, center - hitW / 2);
      const clippedW = Math.min(width - right - hitX, hitW);
      const u = leftMap.get(period)?.actual ?? "—";
      const p = rightMap.get(period)?.actual ?? "—";
      const readout = `${periodText(period, "monthly")} · 失业率 ${u} · 参与率 ${p}`;
      return `<rect x="${hitX.toFixed(1)}" y="${top}" width="${Math.max(4, clippedW).toFixed(1)}" height="${plotH}" class="us-macro-hit" tabindex="0" role="img" aria-label="${escapeHtml(readout)}" data-point-index="${idx}" data-readout="${escapeHtml(readout)}" />`;
    }).join("");

    return `<svg class="us-macro-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="false">
      ${gridSvg}${rightSeriesSvg}${leftSeriesSvg}${xLabelsSvg}${hitsSvg}
    </svg>`;
  }

  function detailSupplyCombinedHtml(unemp, part, historical) {
    const uReading = unemp.readings?.[0];
    const pReading = part.readings?.[0];
    const period = uReading?.period || pReading?.period || null;
    const periodLabel = period ? periodText(period, "monthly") : historical ? "历史数据" : "等待同步";
    const defaultReadout = `${periodLabel} · 失业率 ${uReading?.actual ?? "—"} · 参与率 ${pReading?.actual ?? "—"}`;
    const uUrl = unemp.sourceUrl || `https://fred.stlouisfed.org/series/${unemp.seriesId}`;
    const pUrl = part.sourceUrl || `https://fred.stlouisfed.org/series/${part.seriesId}`;

    return `<article class="us-macro-chart-card is-wide" id="metric-unemployment" data-metric-id="unemployment">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">04</span><span>失业率 × 劳动参与率</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-left"></i>失业率（左轴）</small><strong>${escapeHtml(uReading?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-right"></i>劳动参与率（右轴）</small><strong>${escapeHtml(pReading?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <div class="us-macro-fred-links">
          <a class="us-macro-fred-link" href="${escapeHtml(uUrl)}" target="_blank" rel="noopener noreferrer">UNRATE ↗</a>
          <a class="us-macro-fred-link" href="${escapeHtml(pUrl)}" target="_blank" rel="noopener noreferrer">CIVPART ↗</a>
        </div>
      </div>
      <div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-norms">
          <span>双线方向对照</span>
          <span class="us-macro-norm-chip is-normal">失业率↘ 参与率↗ 真强</span>
          <span class="us-macro-norm-chip is-cold">失业率↘ 参与率↘ 有水分</span>
          <span class="us-macro-norm-chip is-cold">失业率↗ 参与率↗ 有缓冲</span>
          <span class="us-macro-norm-chip is-hot">失业率↗ 参与率↘ 真弱</span>
        </div>
      </div>
      <div class="us-macro-chart-bar">
        <div class="us-macro-dual-legend">
          <span><i class="us-macro-legend-dot is-left"></i>失业率（左轴）</span>
          <span><i class="us-macro-legend-dot is-right"></i>劳动参与率（右轴）</span>
        </div>
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${uReading && pReading ? buildDualAxisChartSvg(uReading, pReading, selectedRange) : ""}
      </div>
    </article>`;
  }

  function detailInflationPairHtml(coreMetric, headlineMetric, options, historical) {
    const pairKey = coreMetric.id;
    const seriesChoices = [
      { key: "core:yoy", label: "核心同比", metric: coreMetric, reading: coreMetric.readings?.find(r => r.id === "yoy") },
      { key: "core:mom", label: "核心环比", metric: coreMetric, reading: coreMetric.readings?.find(r => r.id === "mom") },
      { key: "headline:yoy", label: "总体同比", metric: headlineMetric, reading: headlineMetric.readings?.find(r => r.id === "yoy") },
      { key: "headline:mom", label: "总体环比", metric: headlineMetric, reading: headlineMetric.readings?.find(r => r.id === "mom") },
    ].filter(item => item.reading);
    const activeKey = activeReadingByMetric[pairKey] && seriesChoices.some(c => c.key === activeReadingByMetric[pairKey])
      ? activeReadingByMetric[pairKey] : (seriesChoices[0]?.key || "core:yoy");
    const active = seriesChoices.find(c => c.key === activeKey) || seriesChoices[0];
    const coreYoy = coreMetric.readings?.find(r => r.id === "yoy");
    const coreMom = coreMetric.readings?.find(r => r.id === "mom");
    const headYoy = headlineMetric.readings?.find(r => r.id === "yoy");
    const headMom = headlineMetric.readings?.find(r => r.id === "mom");
    const period = coreYoy?.period || coreMom?.period || headYoy?.period || headMom?.period || null;
    const periodLabel = period ? periodText(period, "monthly") : historical ? "历史数据" : "等待同步";
    const points = active?.reading ? slicePoints(active.reading, "monthly", selectedRange) : [];
    const latestPoint = points[points.length - 1];
    const defaultReadout = latestPoint ? `${periodText(latestPoint.period, "monthly")} · ${latestPoint.actual}` : (active?.reading?.actual ? `${periodText(active.reading.period, "monthly")} · ${active.reading.actual}` : "—");
    const tabsHtml = `<div class="us-macro-reading-tabs" role="tablist">${seriesChoices.map(choice =>
      `<button type="button" class="us-macro-tab${choice.key === activeKey ? " is-active" : ""}" data-macro-reading="${escapeHtml(choice.key)}" data-metric-id="${escapeHtml(pairKey)}">${escapeHtml(choice.label)}</button>`
    ).join("")}</div>`;
    const coreUrl = coreMetric.sourceUrl || `https://fred.stlouisfed.org/series/${coreMetric.seriesId}`;
    const headUrl = headlineMetric.sourceUrl || `https://fred.stlouisfed.org/series/${headlineMetric.seriesId}`;

    return `<article class="us-macro-chart-card" id="metric-${escapeHtml(coreMetric.id)}" data-metric-id="${escapeHtml(coreMetric.id)}">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">${escapeHtml(options.step)}</span><span>${escapeHtml(options.title)}</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small>核心同比</small><strong>${escapeHtml(coreYoy?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small>核心环比</small><strong>${escapeHtml(coreMom?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small>总体同比</small><strong>${escapeHtml(headYoy?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small>总体环比</small><strong>${escapeHtml(headMom?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <div class="us-macro-fred-links">
          <a class="us-macro-fred-link" href="${escapeHtml(coreUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(coreMetric.seriesId)} ↗</a>
          <a class="us-macro-fred-link" href="${escapeHtml(headUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(headlineMetric.seriesId)} ↗</a>
        </div>
      </div>
      <div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-norms">
          <span class="us-macro-norm-chip is-hot">${escapeHtml(options.weightChip)}</span>
        </div>
        <span class="us-macro-bridge-note">${escapeHtml(options.note)}</span>
      </div>
      <div class="us-macro-chart-bar">
        ${tabsHtml}
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${active?.reading ? buildChartSvg(active.reading, active.metric, "inflation", selectedRange) : ""}
      </div>
    </article>`;
  }

  function buildIsmServicesDualChartSvg(pmiReading, ordReading, range) {
    const pmiPts = slicePoints(pmiReading, "monthly", range);
    const ordPts = slicePoints(ordReading, "monthly", range);
    const pmiMap = new Map(pmiPts.map(p => [p.period, p]));
    const ordMap = new Map(ordPts.map(p => [p.period, p]));
    const periods = [...new Set([...pmiPts.map(p => p.period), ...ordPts.map(p => p.period)])].sort().slice(-range);
    if (periods.length < 2) {
      return `<div class="us-macro-chart-empty">暂无近月序列 · 更新 Worker 后自动展示近 ${range} 个月同图对照，或点击右上角前往 ISM 官网查看。</div>`;
    }
    const width = 720, height = 212, left = 48, right = 18, top = 18, bottom = 28;
    const plotW = width - left - right, plotH = height - top - bottom;
    const vals = [...pmiPts.map(p => p.value), ...ordPts.map(p => p.value), 49, 50, 55, 57, 58];
    let minVal = Math.min(...vals), maxVal = Math.max(...vals);
    if (maxVal - minVal < 0.0001) { maxVal += 2; minVal -= 2; }
    const pad = (maxVal - minVal) * 0.12;
    maxVal += pad; minVal -= pad;
    const yFor = v => top + ((maxVal - v) / (maxVal - minVal)) * plotH;
    const xFor = idx => left + (periods.length === 1 ? plotW / 2 : (idx / (periods.length - 1)) * plotW);

    const ticks = [maxVal, (maxVal + minVal) / 2, minVal];
    const gridSvg = ticks.map(tick => {
      const y = yFor(tick).toFixed(1);
      return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-grid-line" />
        <text x="${left - 7}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" class="us-macro-axis-label">${escapeHtml(tick.toFixed(1))}</text>`;
    }).join("");

    const strongTop = yFor(57), strongBot = yFor(55);
    const hotY = yFor(58), boomY = yFor(50), shrinkY = yFor(49);
    const zonesSvg = `<rect x="${left}" y="${strongTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, strongBot - strongTop).toFixed(1)}" class="us-macro-band-normal" />
      <text x="${width - right - 2}" y="${(strongTop + (strongBot - strongTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-normal">稳健偏强 55–57</text>
      <line x1="${left}" y1="${hotY.toFixed(1)}" x2="${width - right}" y2="${hotY.toFixed(1)}" class="us-macro-ref-line is-warm" />
      <text x="${width - right}" y="${(hotY - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-warm">≥58 过热</text>
      <line x1="${left}" y1="${boomY.toFixed(1)}" x2="${width - right}" y2="${boomY.toFixed(1)}" class="us-macro-avg-line" />
      <text x="${left + 4}" y="${(boomY - 3.5).toFixed(1)}" text-anchor="start" class="us-macro-avg-label">50 荣枯线</text>
      <line x1="${left}" y1="${shrinkY.toFixed(1)}" x2="${width - right}" y2="${shrinkY.toFixed(1)}" class="us-macro-ref-line is-cold" />
      <text x="${width - right}" y="${(shrinkY + 11).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-cold">&lt;49 明确收缩</text>`;

    const makeSeries = (map, cls) => {
      const coords = [];
      let dots = "";
      periods.forEach((period, idx) => {
        const pt = map.get(period);
        if (!pt) return;
        const x = xFor(idx), y = yFor(pt.value);
        coords.push([x, y]);
        const isLast = idx === periods.length - 1;
        dots += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${isLast ? 4 : 2.8}" class="us-macro-dot ${cls}${isLast ? " is-active" : ""}" data-chart-item="${idx}" />`;
      });
      const path = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
      return `${path ? `<path d="${path}" class="us-macro-line ${cls}" />` : ""}${dots}`;
    };
    const ordSeriesSvg = makeSeries(ordMap, "is-employment");
    const pmiSeriesSvg = makeSeries(pmiMap, "is-growth");

    const labelIndices = new Set([0, periods.length - 1]);
    if (periods.length >= 5) labelIndices.add(Math.floor((periods.length - 1) / 2));
    if (periods.length >= 10) {
      labelIndices.add(Math.floor((periods.length - 1) / 3));
      labelIndices.add(Math.floor(((periods.length - 1) * 2) / 3));
    }
    const xLabelsSvg = [...labelIndices].sort((a, b) => a - b).map(idx => {
      const x = xFor(idx);
      const anchor = idx === 0 ? "start" : idx === periods.length - 1 ? "end" : "middle";
      return `<text x="${x.toFixed(1)}" y="${height - 8}" text-anchor="${anchor}" class="us-macro-axis-label">${escapeHtml(shortPeriod(periods[idx], "monthly"))}</text>`;
    }).join("");

    const hitsSvg = periods.map((period, idx) => {
      const center = xFor(idx);
      const hitW = plotW / Math.max(1, periods.length - 1);
      const hitX = Math.max(left, center - hitW / 2);
      const clippedW = Math.min(width - right - hitX, hitW);
      const pVal = pmiMap.get(period)?.actual ?? "—";
      const oVal = ordMap.get(period)?.actual ?? "—";
      const readout = `${periodText(period, "monthly")} · 总指数 ${pVal} · 新订单 ${oVal}`;
      return `<rect x="${hitX.toFixed(1)}" y="${top}" width="${Math.max(4, clippedW).toFixed(1)}" height="${plotH}" class="us-macro-hit" tabindex="0" role="img" aria-label="${escapeHtml(readout)}" data-point-index="${idx}" data-readout="${escapeHtml(readout)}" />`;
    }).join("");

    return `<svg class="us-macro-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="false">
      ${gridSvg}${zonesSvg}${ordSeriesSvg}${pmiSeriesSvg}${xLabelsSvg}${hitsSvg}
    </svg>`;
  }

  function detailIsmServicesCombinedHtml(pmiMetric, ordMetric, historical) {
    const pReading = pmiMetric.readings?.[0];
    const oReading = ordMetric.readings?.[0];
    const period = pReading?.period || oReading?.period || null;
    const periodLabel = period ? periodText(period, "monthly") : historical ? "历史数据" : "等待同步";
    const defaultReadout = `${periodLabel} · 总指数 ${pReading?.actual ?? "—"} · 新订单 ${oReading?.actual ?? "—"}`;
    const ismUrl = pmiMetric.sourceUrl || "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/";

    return `<article class="us-macro-chart-card is-wide" id="metric-ism-services-pmi" data-metric-id="ism-services-pmi">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">02</span><span>ISM 服务业 PMI（总指数 × 新订单）</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-growth-dot"></i>总指数</small><strong>${escapeHtml(pReading?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-right"></i>新订单</small><strong>${escapeHtml(oReading?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <a class="us-macro-fred-link" href="${escapeHtml(ismUrl)}" target="_blank" rel="noopener noreferrer">ISM 官网 ↗</a>
      </div>
      <div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-norms">
          <span>总指数标尺</span>
          <span class="us-macro-norm-chip is-hot">&lt; 49 明确收缩（破经济底线）</span>
          <span class="us-macro-norm-chip is-cold">49–50.9 停滞警戒</span>
          <span class="us-macro-norm-chip is-cold">51–54 温和慢扩张（低于均值 54.8）</span>
          <span class="us-macro-norm-chip is-normal">55–57 稳健偏强（GDP≥2%）</span>
          <span class="us-macro-norm-chip is-hot">≥ 58–60 真正过热</span>
        </div>
        <span class="us-macro-bridge-note">先看总指数定扩张/收缩，再看新订单判 1–2 个月后劲：新订单稳在 50 以上且高于总指数说明需求有支撑；若率先跌破 50，哪怕总指数仍在 50 上方，也只是在消化老单子。</span>
      </div>
      <div class="us-macro-chart-bar">
        <div class="us-macro-dual-legend">
          <span><i class="us-macro-legend-dot is-growth-dot"></i>总指数（Services PMI）</span>
          <span><i class="us-macro-legend-dot is-right"></i>新订单（New Orders）</span>
        </div>
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${pReading && oReading ? buildIsmServicesDualChartSvg(pReading, oReading, selectedRange) : ""}
      </div>
    </article>`;
  }

  function buildGdpCombinedChartSvg(gdpReading, nowReading, range) {
    const gdpPts = slicePoints(gdpReading, "quarterly", range);
    const nowPts = slicePoints(nowReading, "quarterly", 2);
    const latestNow = nowPts[nowPts.length - 1] || (nowReading?.period && typeof nowReading?.value === "number" ? { period: nowReading.period, value: nowReading.value, actual: nowReading.actual } : null);
    const allPts = gdpPts.map(p => ({ ...p, kind: "gdp" }));
    const lastGdp = allPts[allPts.length - 1];
    const hasForwardNow = Boolean(latestNow && (!lastGdp || latestNow.period > lastGdp.period));
    if (hasForwardNow) allPts.push({ ...latestNow, kind: "now" });
    if (allPts.length < 2) {
      return `<div class="us-macro-chart-empty">暂无近季序列 · 更新 Worker 后自动展示实际 GDP 与 GDPNow 实时预测走势。</div>`;
    }
    const width = 720, height = 212, left = 48, right = 18, top = 18, bottom = 28;
    const plotW = width - left - right, plotH = height - top - bottom;
    const vals = [...allPts.map(p => p.value), 0, 1.9, 2.2, 2.6, 3.2];
    let minVal = Math.min(...vals), maxVal = Math.max(...vals);
    if (maxVal - minVal < 0.0001) { maxVal += 1; minVal -= 1; }
    const pad = (maxVal - minVal) * 0.14;
    maxVal += pad; minVal -= pad;
    const yFor = v => top + ((maxVal - v) / (maxVal - minVal)) * plotH;
    const xFor = idx => left + (allPts.length === 1 ? plotW / 2 : (idx / (allPts.length - 1)) * plotW);

    const ticks = [maxVal, (maxVal + minVal) / 2, minVal];
    const gridSvg = ticks.map(tick => {
      const y = yFor(tick).toFixed(1);
      return `<line x1="${left}" y1="${y}" x2="${width - right}" y2="${y}" class="us-macro-grid-line" />
        <text x="${left - 7}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" class="us-macro-axis-label">${escapeHtml(formatTick(tick, gdpReading))}</text>`;
    }).join("");

    const hotY = yFor(3.2);
    const normTop = yFor(2.6), normBot = yFor(1.9);
    const potY = yFor(2.2);
    const zeroY = yFor(0);
    const zonesSvg = `<rect x="${left}" y="${normTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, normBot - normTop).toFixed(1)}" class="us-macro-band-normal" />
      <text x="${width - right - 2}" y="${(normTop + (normBot - normTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-normal">温和健康 1.9%–2.6%</text>
      <line x1="${left}" y1="${potY.toFixed(1)}" x2="${width - right}" y2="${potY.toFixed(1)}" class="us-macro-avg-line" />
      <text x="${left + 4}" y="${(potY - 3.5).toFixed(1)}" text-anchor="start" class="us-macro-avg-label">潜在增速中枢 2.2%</text>
      <line x1="${left}" y1="${hotY.toFixed(1)}" x2="${width - right}" y2="${hotY.toFixed(1)}" class="us-macro-ref-line is-warm" />
      <text x="${width - right}" y="${(hotY - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-warm">&gt;3.2% 明显偏热</text>
      <line x1="${left}" y1="${zeroY.toFixed(1)}" x2="${width - right}" y2="${zeroY.toFixed(1)}" class="us-macro-ref-line is-cold" />
      <text x="${width - right}" y="${(zeroY + 11).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-cold">&lt;0.0% 经济萎缩</text>`;

    const gdpCoords = [];
    let dotsSvg = "";
    allPts.forEach((pt, idx) => {
      const x = xFor(idx), y = yFor(pt.value);
      const isLast = idx === allPts.length - 1;
      if (pt.kind === "gdp") {
        gdpCoords.push([x, y]);
        dotsSvg += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${isLast ? 4 : 3}" class="us-macro-dot is-growth${isLast ? " is-active" : ""}" data-chart-item="${idx}" />`;
      } else {
        dotsSvg += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4.5" class="us-macro-dot is-inflation is-active" data-chart-item="${idx}" />`;
      }
    });
    const gdpPath = gdpCoords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
    const gdpArea = gdpCoords.length >= 2
      ? `${gdpPath} L${gdpCoords[gdpCoords.length - 1][0].toFixed(1)},${(top + plotH).toFixed(1)} L${gdpCoords[0][0].toFixed(1)},${(top + plotH).toFixed(1)} Z`
      : "";
    let nowConnectorSvg = "";
    if (hasForwardNow && gdpCoords.length) {
      const [x1, y1] = gdpCoords[gdpCoords.length - 1];
      const x2 = xFor(allPts.length - 1), y2 = yFor(allPts[allPts.length - 1].value);
      nowConnectorSvg = `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" class="us-macro-line is-inflation" stroke-dasharray="4 3" />`;
    }

    const labelIndices = new Set([0, allPts.length - 1]);
    if (allPts.length >= 4) labelIndices.add(Math.floor((allPts.length - 1) / 2));
    if (allPts.length >= 8) {
      labelIndices.add(Math.floor((allPts.length - 1) / 3));
      labelIndices.add(Math.floor(((allPts.length - 1) * 2) / 3));
    }
    const xLabelsSvg = [...labelIndices].sort((a, b) => a - b).map(idx => {
      const x = xFor(idx);
      const anchor = idx === 0 ? "start" : idx === allPts.length - 1 ? "end" : "middle";
      const suffix = allPts[idx].kind === "now" ? " 预测" : "";
      return `<text x="${x.toFixed(1)}" y="${height - 8}" text-anchor="${anchor}" class="us-macro-axis-label">${escapeHtml(`${shortPeriod(allPts[idx].period, "quarterly")}${suffix}`)}</text>`;
    }).join("");

    const hitsSvg = allPts.map((pt, idx) => {
      const center = xFor(idx);
      const hitW = plotW / Math.max(1, allPts.length - 1);
      const hitX = Math.max(left, center - hitW / 2);
      const clippedW = Math.min(width - right - hitX, hitW);
      const tag = pt.kind === "now" ? "GDPNow 实时预测" : "官方实际 GDP";
      const readout = `${periodText(pt.period, "quarterly")} · ${tag} ${pt.actual}`;
      return `<rect x="${hitX.toFixed(1)}" y="${top}" width="${Math.max(4, clippedW).toFixed(1)}" height="${plotH}" class="us-macro-hit" tabindex="0" role="img" aria-label="${escapeHtml(readout)}" data-point-index="${idx}" data-readout="${escapeHtml(readout)}" />`;
    }).join("");

    return `<svg class="us-macro-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="false">
      ${gridSvg}${zonesSvg}${gdpArea ? `<path d="${gdpArea}" class="us-macro-area is-growth" />` : ""}${gdpPath ? `<path d="${gdpPath}" class="us-macro-line is-growth" />` : ""}${nowConnectorSvg}${dotsSvg}${xLabelsSvg}${hitsSvg}
    </svg>`;
  }

  function detailGdpCombinedHtml(gdpMetric, nowMetric, historical) {
    const gReading = gdpMetric.readings?.[0];
    const nReading = nowMetric.readings?.[0];
    const gPeriod = gReading?.period ? periodText(gReading.period, "quarterly") : (historical ? "历史数据" : "等待同步");
    const nPeriod = nReading?.period ? periodText(nReading.period, "quarterly") : "当季";
    const defaultReadout = nReading?.actual != null
      ? `${nPeriod} · GDPNow 实时预测 ${nReading.actual}（官方 ${gPeriod} ${gReading?.actual ?? "—"}）`
      : `${gPeriod} · 官方实际 GDP ${gReading?.actual ?? "—"}`;
    const gdpUrl = gdpMetric.sourceUrl || `https://fred.stlouisfed.org/series/${gdpMetric.seriesId}`;
    const nowUrl = nowMetric.sourceUrl || `https://fred.stlouisfed.org/series/${nowMetric.seriesId}`;

    return `<article class="us-macro-chart-card is-wide" id="metric-real-gdp" data-metric-id="real-gdp">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">04</span><span>实际 GDP（环比折年率）× GDPNow 实时预测</span><small class="us-macro-home-period">官方 ${escapeHtml(gPeriod)} · 预测 ${escapeHtml(nPeriod)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-growth-dot"></i>实际 GDP（${escapeHtml(gPeriod)}）</small><strong>${escapeHtml(gReading?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-left"></i>GDPNow 实时预测（${escapeHtml(nPeriod)}）</small><strong>${escapeHtml(nReading?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <div class="us-macro-fred-links">
          <a class="us-macro-fred-link" href="${escapeHtml(gdpUrl)}" target="_blank" rel="noopener noreferrer">BEA/FRED ↗</a>
          <a class="us-macro-fred-link" href="${escapeHtml(nowUrl)}" target="_blank" rel="noopener noreferrer">GDPNow ↗</a>
        </div>
      </div>
      <div class="us-macro-nfp-panel">
        <div class="us-macro-nfp-avgs">
          <span class="us-macro-nfp-stat"><small>最新官方实际 GDP</small><b>${escapeHtml(gReading?.actual ?? "—")}（${escapeHtml(gPeriod)}）</b></span>
          <span class="us-macro-nfp-stat"><small>亚特兰大联储 GDPNow</small><b>${escapeHtml(nReading?.actual ?? "—")}（${escapeHtml(nPeriod)}）</b></span>
          <span class="us-macro-nfp-stat"><small>美联储潜在增速中枢</small><b>+2.2%</b></span>
        </div>
        <div class="us-macro-nfp-norms">
          <span>切分区间</span>
          <span class="us-macro-norm-chip is-hot">&gt; 3.2% 明显偏热</span>
          <span class="us-macro-norm-chip is-hot">2.7%–3.2% 偏强扩张</span>
          <span class="us-macro-norm-chip is-normal">1.9%–2.6% 温和健康区（紧贴 2.2%）</span>
          <span class="us-macro-norm-chip is-cold">0.0%–1.8% 偏低/放缓（&lt;1.0% 失速预警）</span>
          <span class="us-macro-norm-chip is-hot">&lt; 0.0% 经济萎缩（连负两季=技术性衰退）</span>
        </div>
        <span class="us-macro-bridge-note">GDP 按季度统计、逐月发布初值/修正值/终值；亚特兰大联储 GDPNow 提供当季实时追踪（季度初忽略剧烈波动，季度末数据出齐后看趋势）。</span>
      </div>
      <div class="us-macro-chart-bar">
        <div class="us-macro-dual-legend">
          <span><i class="us-macro-legend-dot is-growth-dot"></i>官方实际 GDP（BEA 环比折年率）</span>
          <span><i class="us-macro-legend-dot is-left"></i>GDPNow 实时预测（虚线延伸）</span>
        </div>
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${gReading ? buildGdpCombinedChartSvg(gReading, nReading, selectedRange) : ""}
      </div>
    </article>`;
  }

  function detailGroupBodyHtml(group, historical) {
    const hasDimensions = group.metrics.some(metric => metric.dimension);
    if (!hasDimensions) {
      return `<div class="us-macro-detail-grid">${group.metrics.map(metric => detailMetricHtml(metric, group.id, historical)).join("")}</div>`;
    }
    const buckets = [];
    for (const metric of group.metrics) {
      const label = metric.dimension || "其他";
      let bucket = buckets.find(item => item.label === label);
      if (!bucket) { bucket = { label, metrics: [] }; buckets.push(bucket); }
      bucket.metrics.push(metric);
    }
    return buckets.map(bucket => {
      const consumed = new Set();
      const parts = [];
      const unemp = bucket.metrics.find(m => m.id === "unemployment");
      const part = bucket.metrics.find(m => m.id === "participation");
      if (unemp && part) {
        parts.push(detailSupplyCombinedHtml(unemp, part, historical));
        consumed.add("unemployment"); consumed.add("participation");
      }
      const coreCpi = bucket.metrics.find(m => m.id === "core-cpi");
      const cpi = bucket.metrics.find(m => m.id === "cpi");
      if (coreCpi && cpi) {
        parts.push(detailInflationPairHtml(coreCpi, cpi, {
          step: "03", title: "CPI（核心 / 总体）", weightChip: "占核心 PCE 约 65%",
          note: "直通主力：核心商品、房租（权重减半）、在外就餐；忽略 CPI 中的医疗、保险与机票。",
        }, historical));
        consumed.add("core-cpi"); consumed.add("cpi");
      }
      const corePpi = bucket.metrics.find(m => m.id === "core-ppi");
      const ppi = bucket.metrics.find(m => m.id === "ppi");
      if (corePpi && ppi) {
        parts.push(detailInflationPairHtml(corePpi, ppi, {
          step: "04", title: "PPI（核心 / 总体）", weightChip: "占核心 PCE 约 15–18%",
          note: "直奔报告底部 Table 2 盯 Group 51（医疗）；Group 41（保险）与 Group 30（机票）仅看极端异动。",
        }, historical));
        consumed.add("core-ppi"); consumed.add("ppi");
      }
      const ismPmi = bucket.metrics.find(m => m.id === "ism-services-pmi");
      const ismOrd = bucket.metrics.find(m => m.id === "ism-services-new-orders");
      if (ismPmi && ismOrd) {
        parts.push(detailIsmServicesCombinedHtml(ismPmi, ismOrd, historical));
        consumed.add("ism-services-pmi"); consumed.add("ism-services-new-orders");
      }
      const realGdp = bucket.metrics.find(m => m.id === "real-gdp");
      const gdpNow = bucket.metrics.find(m => m.id === "gdpnow");
      if (realGdp && gdpNow) {
        parts.push(detailGdpCombinedHtml(realGdp, gdpNow, historical));
        consumed.add("real-gdp"); consumed.add("gdpnow");
      }
      for (const metric of bucket.metrics) {
        if (!consumed.has(metric.id)) parts.push(detailMetricHtml(metric, group.id, historical));
      }
      return `<div class="us-macro-dimension">
        <h3 class="us-macro-dimension-title">${escapeHtml(bucket.label)}</h3>
        <div class="us-macro-detail-grid">${parts.join("")}</div>
      </div>`;
    }).join("");
  }

  function normalizeGroups(data) {
    return config.groups.map(definition => {
      const received = data.groups?.find(group => group.id === definition.id);
      return { ...definition, metrics: definition.metrics.map(metric => {
        const found = received?.metrics?.find(item => item.id === metric.id);
        return { ...metric, source: found?.source || metric.source || "FRED",
          sourceUrl: found?.sourceUrl || (metric.source === "ISM" ? "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/" : `https://fred.stlouisfed.org/series/${metric.seriesId}`),
          readings: metric.readings.map(reading => {
            const value = found?.readings?.find(item => item.id === reading.id);
            return { ...reading, actual: value?.actual ?? null, period: value?.period ?? null,
              status: value?.status || "unavailable", history: Array.isArray(value?.history) ? value.history : [],
              revision: value?.revision ?? null };
          }) };
      }) };
    });
  }

  function render(data) {
    const historical = data.status === "historical";
    const groups = normalizeGroups(data);
    const root = homeRoot || pageRoot;
    if (homeRoot) {
      const html = groups.map(group => {
        const homeMetrics = group.metrics.some(metric => metric.home) ? group.metrics.filter(metric => metric.home) : group.metrics;
        return `<article class="us-macro-home-card" id="macro-${escapeHtml(group.id)}">
          <header class="us-macro-home-card-head"><h3>${escapeHtml(group.title)}</h3></header>
          <dl>${homeMetrics.map(metric => homeMetricHtml(metric, historical, group.metrics)).join("")}</dl></article>`;
      }).join("");
      root.querySelector("[data-us-macro-home-grid]").innerHTML = html;
    } else {
      const rangeToolbar = `<div class="us-macro-toolbar">
        <span class="us-macro-toolbar-label">图表周期</span>
        <div class="us-macro-range-group" role="group" aria-label="图表时间范围">${RANGES.map(months =>
          `<button type="button" class="us-macro-range-btn${selectedRange === months ? " is-active" : ""}" data-macro-range="${months}">近${months}个月</button>`
        ).join("")}</div>
      </div>`;
      const sectionsHtml = groups.map(group => `<section class="us-macro-detail-group" id="macro-${escapeHtml(group.id)}">
        <header class="us-macro-detail-group-head"><h2>${escapeHtml(group.title)}</h2></header>
        ${detailGroupBodyHtml(group, historical)}
      </section>`).join("");
      root.querySelector("[data-us-macro-groups]").innerHTML = rangeToolbar + sectionsHtml;
      scrollToHashOnce();
    }
    let message;
    if (historical) message = "历史数据 · 自动更新待接通";
    else {
      message = `FRED & ISM · ${config.schedule.label}同步 · 最近成功 ${syncTime(data.lastCompleteSuccessAt || data.lastSuccessAt)}（北京时间）`;
      if (data.status === "partial") message += " · 部分指标本轮未同步，保留上次值";
      if (data.status === "stale") message += " · 同步延迟，保留上次值";
      if (data.status === "unavailable") message = "FRED & ISM 暂未取得有效数据，等待下次同步";
    }
    root.querySelector("[data-us-macro-updated]").textContent = message;
    if (pageRoot) pageRoot.querySelector("[data-us-macro-quality]").textContent = historical
      ? "当前为迁移前保存的历史实际值；接通后自动替换为 FRED & ISM 最新可用值。"
      : "各项数据所属统计期分别标注（初请失业金为周度）；数值与近月走势跟随 FRED 与 ISM 官方月报最新修订。";
  }

  function highlightPoint(card, index) {
    if (!card || typeof card.querySelectorAll !== "function") return;
    const items = card.querySelectorAll("[data-chart-item]");
    items.forEach(node => {
      const active = Number(node.getAttribute("data-chart-item")) === index;
      node.classList.toggle("is-active", active);
      if (node.classList.contains("is-dense")) node.setAttribute("r", active ? "4" : "0");
    });
  }

  function bindDetailInteractions() {
    if (!pageRoot || typeof pageRoot.addEventListener !== "function") return;
    pageRoot.addEventListener("click", event => {
      const rangeBtn = event.target?.closest?.("[data-macro-range]");
      if (rangeBtn) {
        const nextRange = Number(rangeBtn.getAttribute("data-macro-range"));
        if (RANGES.includes(nextRange) && nextRange !== selectedRange) {
          selectedRange = nextRange;
          if (currentData) render(currentData);
        }
        return;
      }
      const tabBtn = event.target?.closest?.("[data-macro-reading]");
      if (tabBtn) {
        const metricId = tabBtn.getAttribute("data-metric-id");
        const readingId = tabBtn.getAttribute("data-macro-reading");
        if (metricId && readingId) {
          activeReadingByMetric[metricId] = readingId;
          if (currentData) render(currentData);
        }
      }
    });
    const onInspect = event => {
      const hit = event.target?.closest?.("[data-point-index]");
      if (!hit) return;
      const card = hit.closest("[data-metric-id]");
      const readout = card?.querySelector("[data-chart-readout]");
      const idx = Number(hit.getAttribute("data-point-index"));
      const customReadout = hit.getAttribute("data-readout");
      const period = hit.getAttribute("data-period");
      const actual = hit.getAttribute("data-actual");
      const frequency = hit.getAttribute("data-frequency");
      if (readout && customReadout) readout.textContent = customReadout;
      else if (readout && period && actual) readout.textContent = `${periodText(period, frequency)} · ${actual}`;
      highlightPoint(card, idx);
    };
    pageRoot.addEventListener("pointerover", onInspect);
    pageRoot.addEventListener("focusin", onInspect);
    pageRoot.addEventListener("pointerout", event => {
      const wrap = event.target?.closest?.("[data-chart-wrap]");
      if (!wrap || (event.relatedTarget && wrap.contains(event.relatedTarget))) return;
      const card = wrap.closest("[data-metric-id]");
      const readout = card?.querySelector("[data-chart-readout]");
      if (readout) readout.textContent = readout.getAttribute("data-default-readout") || "—";
      const items = card?.querySelectorAll?.("[data-chart-item]") || [];
      const maxIndex = [...items].reduce((max, node) => Math.max(max, Number(node.getAttribute("data-chart-item"))), -1);
      if (maxIndex >= 0) highlightPoint(card, maxIndex);
    });
  }

  function scrollToHashOnce() {
    if (hashScrolled || typeof window === "undefined" || !window.location?.hash) return;
    const hashMap = {
      "metric-participation": "metric-unemployment",
      "metric-cpi": "metric-core-cpi",
      "metric-ppi": "metric-core-ppi",
      "metric-ism-services-new-orders": "metric-ism-services-pmi",
      "metric-gdpnow": "metric-real-gdp",
    };
    const rawId = window.location.hash.slice(1);
    const targetId = hashMap[rawId] || rawId;
    if (!targetId.startsWith("metric-")) return;
    const el = document.getElementById?.(targetId);
    if (!el) return;
    hashScrolled = true;
    el.classList?.add("is-targeted");
    el.scrollIntoView?.({ behavior: "smooth", block: "center" });
  }

  async function refresh() {
    if (loading) return;
    loading = true;
    try {
      config = await getJson(`${prefix}data/us-macro-config.json`);
      if (!Array.isArray(config.groups)) throw new Error("invalid_config");
      try {
        if (!config.workerUrl) throw new Error("worker_not_configured");
        const data = await getJson(config.workerUrl);
        if (data.schemaVersion !== 3 || !Array.isArray(data.groups)) throw new Error("invalid_data");
        currentData = data;
      } catch {
        currentData = currentData && currentData.status !== "historical" ? { ...currentData, status: "stale" }
          : historicalData(await getJson(`${prefix}data/us-macro-dashboard.json`));
      }
      render(currentData);
    } catch {
      const root = homeRoot || pageRoot;
      root.querySelector("[data-us-macro-updated]").textContent = "宏观数据暂时无法载入，请稍后刷新。";
    } finally { loading = false; }
  }

  bindDetailInteractions();
  refresh();
  // 浏览器只读取已保存的结果；定时采集由 Worker Cron 独立完成。
  setInterval(() => { if (!document.hidden) refresh(); }, 30 * 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();
