// 用途：首页与明细页按同一份配置展示 FRED & ISM 实际值与交互走势，统一配色、分板块切换、动态状态灯与默认折叠标尺。
(function () {
  "use strict";
  const homeRoot = document.querySelector("[data-us-macro-home]");
  const pageRoot = document.querySelector("[data-us-macro-page]");
  if (!homeRoot && !pageRoot) return;
  const prefix = pageRoot ? "../" : "";
  const RANGES = [6, 12, 24];
  let config, currentData, loading = false, selectedRange = 12, activeSection = "all", showAllGuides = false, hashScrolled = false;
  const activeReadingByMetric = Object.create(null);
  const expandedGuides = Object.create(null);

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
    let rounded = Number(value.toFixed(reading?.precision ?? 1));
    if (Object.is(rounded, -0)) rounded = 0;
    const text = rounded.toFixed(reading?.precision ?? 1);
    if (reading?.unit === "%") return `${text}%`;
    if (reading?.unit === "万人") return `${text}万`;
    if (reading?.unit === "亿人") return `${text}亿`;
    if (reading?.unit === "小时") return `${text}h`;
    if (reading?.unit === "个") return `${text}个`;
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

  function latestNumeric(reading) {
    if (typeof reading?.value === "number" && Number.isFinite(reading.value)) return reading.value;
    const hist = Array.isArray(reading?.history) ? reading.history : [];
    for (let i = hist.length - 1; i >= 0; i -= 1) {
      if (typeof hist[i]?.value === "number" && Number.isFinite(hist[i].value)) return hist[i].value;
    }
    const parsed = parseFloat(String(reading?.actual ?? "").replace(/[^\d.+-]/g, ""));
    return Number.isFinite(parsed) ? parsed : null;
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

  // 根据最新读数自动评估状态胶囊（绿=健康正常 / 红=偏热警戒或萎缩 / 蓝=偏冷或放缓）。
  function evaluateStatus(kind, reading, extra) {
    const v = latestNumeric(reading);
    if (v === null) return null;
    if (kind === "initial-claims") {
      if (v >= 25) return { tone: "is-hot", label: "警戒区间 ≥25万" };
      if (v >= 20) return { tone: "is-normal", label: "正常安全区" };
      return { tone: "is-normal", label: "极低裁员" };
    }
    if (kind === "nfp") {
      if (v >= 25) return { tone: "is-hot", label: "过热增速" };
      if (v >= 15) return { tone: "is-normal", label: "正常增速" };
      if (v >= 0) return { tone: "is-cold", label: "温和放缓" };
      return { tone: "is-hot", label: "就业负增长" };
    }
    if (kind === "jolts") {
      if (reading?.id === "vu-ratio") {
        if (v >= 1.6) return { tone: "is-hot", label: "用工极紧" };
        if (v >= 1.0) return { tone: "is-normal", label: "接近常态" };
        return { tone: "is-cold", label: "需求降温" };
      }
      if (v >= 1000) return { tone: "is-hot", label: "需求过热" };
      if (v >= 700) return { tone: "is-normal", label: "接近常态" };
      return { tone: "is-cold", label: "招工偏冷" };
    }
    if (kind === "unemployment") {
      if (v <= 4.2) return { tone: "is-normal", label: "失业率偏稳" };
      if (v < 4.6) return { tone: "is-cold", label: "温和抬升" };
      return { tone: "is-hot", label: "走弱警戒" };
    }
    if (kind === "earnings") {
      if (v > 3.5) return { tone: "is-hot", label: "偏热区 >3.5%" };
      if (v >= 3.0) return { tone: "is-normal", label: "舒适均衡区" };
      return { tone: "is-cold", label: "偏冷区 <3.0%" };
    }
    if (kind === "pce") {
      if (v <= 2.2) return { tone: "is-normal", label: "贴近 2% 目标" };
      if (v <= 2.8) return { tone: "is-cold", label: "温和偏高" };
      return { tone: "is-hot", label: "高于目标偏热" };
    }
    if (kind === "cpi" || kind === "ppi") {
      if (v <= 2.4) return { tone: "is-normal", label: "温和可控" };
      if (v <= 3.0) return { tone: "is-cold", label: "小幅偏高" };
      return { tone: "is-hot", label: "通胀偏热" };
    }
    if (kind === "real-pce") {
      if (v >= 0.2) return { tone: "is-normal", label: "真实消费稳健" };
      if (v > 0) return { tone: "is-cold", label: "微幅扩张" };
      return { tone: "is-hot", label: "真实消费走弱" };
    }
    if (kind === "retail-control") {
      if (v >= 0.6) return { tone: "is-hot", label: "偏热警报 ≥+0.6%" };
      if (v >= 0.2 && v <= 0.4) return { tone: "is-normal", label: "健康温和区" };
      if (v <= 0) return { tone: "is-cold", label: "疲软/熄火 ≤0.0%" };
      return { tone: "is-normal", label: "温和偏强" };
    }
    if (kind === "ism-pmi") {
      const ordVal = latestNumeric(extra);
      const ordWarn = ordVal !== null && ordVal < 50 ? " · 新订单破50" : "";
      if (v >= 58) return { tone: "is-hot", label: `过热 ≥58${ordWarn}` };
      if (v >= 55) return { tone: "is-normal", label: `稳健偏强 55–57${ordWarn}` };
      if (v >= 51) return { tone: "is-cold", label: `温和慢扩张 51–54${ordWarn}` };
      if (v >= 49) return { tone: "is-cold", label: `停滞警戒 49–50.9${ordWarn}` };
      return { tone: "is-hot", label: `明确收缩 <49${ordWarn}` };
    }
    if (kind === "ism-prices") {
      if (v >= 70) return { tone: "is-hot", label: "高压警报 ≥70" };
      if (v >= 65) return { tone: "is-hot", label: "成本飙升 ≥65" };
      if (v <= 60) return { tone: "is-normal", label: "温和常态 55–60" };
      return { tone: "is-cold", label: "成本小幅抬升" };
    }
    if (kind === "gdp") {
      if (v > 3.2) return { tone: "is-hot", label: "明显偏热 >3.2%" };
      if (v >= 2.7) return { tone: "is-hot", label: "偏强扩张 2.7–3.2%" };
      if (v >= 1.9) return { tone: "is-normal", label: "温和健康 1.9–2.6%" };
      if (v >= 0) return { tone: "is-cold", label: v < 1 ? "失速预警 <1.0%" : "偏低放缓 0–1.8%" };
      return { tone: "is-hot", label: "经济萎缩 <0%" };
    }
    return null;
  }

  function statusAndGuideHtml(cardId, status, statsHtml, guideBodyHtml) {
    const isOpen = Boolean(showAllGuides || expandedGuides[cardId]);
    const pillHtml = status ? `<span class="us-macro-status-pill ${status.tone}">${escapeHtml(status.label)}</span>` : "";
    const btnHtml = guideBodyHtml
      ? `<button type="button" class="us-macro-guide-btn${isOpen ? " is-open" : ""}" data-macro-guide="${escapeHtml(cardId)}" aria-expanded="${isOpen ? "true" : "false"}">ⓘ 标尺</button>`
      : "";
    if (!pillHtml && !statsHtml && !btnHtml) return "";
    return `<div class="us-macro-status-strip">
      <div class="us-macro-status-left">${pillHtml}${statsHtml || ""}</div>
      ${btnHtml}
    </div>
    ${guideBodyHtml ? `<div class="us-macro-guide-body"${isOpen ? "" : " hidden"}>${guideBodyHtml}</div>` : ""}`;
  }

  function estimateNextIsmDate(period) {
    const m = /^(\d{4})-(\d{2})-\d{2}$/.exec(period || "");
    if (!m) return "下月初（每月第3个工作日）";
    const target = new Date(Date.UTC(Number(m[1]), Number(m[2]) + 1, 1));
    let bizDays = 0;
    while (bizDays < 3) {
      const day = target.getUTCDay();
      if (day !== 0 && day !== 6) bizDays += 1;
      if (bizDays < 3) target.setUTCDate(target.getUTCDate() + 1);
    }
    const y = target.getUTCFullYear();
    const mo = String(target.getUTCMonth() + 1).padStart(2, "0");
    const d = String(target.getUTCDate()).padStart(2, "0");
    return `${y}-${mo}-${d}`;
  }

  function ismManualBadgeHtml(metric) {
    const meta = metric?.manualMeta;
    const latestPeriod = metric?.readings?.[0]?.period || null;
    const updated = meta?.updatedAt || (latestPeriod ? periodText(latestPeriod, "monthly") : null);
    const next = meta?.nextUpdateAt || estimateNextIsmDate(latestPeriod);
    if (!updated && !next) return "";
    return `<div class="us-macro-manual-badge">当前数据 ${escapeHtml(updated || "—")} 更新，下次手动更新：${escapeHtml(next)}</div>`;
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
      const badgeHtml = ismManualBadgeHtml(metric);
      subAvgHtml = `${newOrd?.actual != null ? `<div class="us-macro-nfp-home-avgs"><span>新订单 <b>${escapeHtml(newOrd.actual)}</b></span></div>` : ""}${badgeHtml}`;
    } else if (metric.id === "core-pce") {
      const momR = readings.find(r => r.id === "mom");
      const { ann3, ann6 } = momR ? computeAnnualizedRate(momR) : { ann3: null, ann6: null };
      if (ann3 || ann6) {
        subAvgHtml = `<div class="us-macro-nfp-home-avgs">
          ${ann3 ? `<span>近3M年化 <b>${escapeHtml(ann3.text)}</b></span>` : ""}
          ${ann6 ? `<span>近6M年化 <b>${escapeHtml(ann6.text)}</b></span>` : ""}
        </div>`;
      }
    } else if (metric.id === "real-pce" && readings[0]) {
      const { ann3 } = computeAnnualizedRate(readings[0]);
      if (ann3) {
        subAvgHtml = `<div class="us-macro-nfp-home-avgs">
          <span>近3M年化 <b>${escapeHtml(ann3.text)}</b></span>
        </div>`;
      }
    } else if (metric.id === "real-gdp") {
      const coreGdp = groupMetrics.find(m => m.id === "core-gdp")?.readings?.[0];
      const nowcast = groupMetrics.find(m => m.id === "gdpnow")?.readings?.[0];
      if (coreGdp?.actual != null || nowcast?.actual != null) {
        const qLabel = nowcast?.period ? `${shortPeriod(nowcast.period, "quarterly")} ` : "";
        subAvgHtml = `<div class="us-macro-nfp-home-avgs">
          ${coreGdp?.actual != null ? `<span>核心内需 <b>${escapeHtml(coreGdp.actual)}</b></span>` : ""}
          ${nowcast?.actual != null ? `<span>GDPNow 实时预测 ${escapeHtml(qLabel)}<b>${escapeHtml(nowcast.actual)}</b></span>` : ""}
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
      : frequency === "quarterly" ? (range <= 6 ? 3 : range <= 12 ? 4 : 8)
      : range;
    return (Array.isArray(reading?.history) ? reading.history : [])
      .filter(item => item && typeof item.value === "number" && Number.isFinite(item.value))
      .slice(-limit);
  }

  function buildChartSvg(reading, metric, range, { wide = false } = {}) {
    const points = slicePoints(reading, metric.frequency, range);
    if (points.length < 2) {
      return `<div class="us-macro-chart-empty">暂无近月序列 · 同步完成后自动展示近 ${range} 个月图表。</div>`;
    }
    const isClaims = metric.id === "initial-claims";
    const isRetailControl = metric.id === "retail-control";
    const isRealConsumption = metric.id === "real-pce" || metric.id === "real-dpi";
    const isIsmPrices = metric.id === "ism-services-prices";
    const width = wide ? 720 : 440, height = wide ? 196 : 178, left = 50, right = 14, top = 16, bottom = 28;
    const plotW = width - left - right, plotH = height - top - bottom;
    const isBar = (reading.units === "pch" || reading.units === "chg") && !isRetailControl && !isRealConsumption;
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
    if (isRealConsumption) values.push(0);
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
    const toneClass = "is-primary";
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
      const warmY = yFor(3.5), coldY = yFor(3.0);
      return `<rect x="${left}" y="${warmY.toFixed(1)}" width="${plotW}" height="${Math.max(1, coldY - warmY).toFixed(1)}" class="us-macro-band-normal" />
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
      const peakY = yFor(peakVal), normY = yFor(normVal);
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
      const warmY = yFor(0.6), stallY = yFor(0.0);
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
      const surgeY = yFor(65), hotY = yFor(70);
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

    const realConsumptionZeroSvg = isRealConsumption ? (() => {
      const zeroY = yFor(0).toFixed(1);
      return `<line x1="${left}" y1="${zeroY}" x2="${width - right}" y2="${zeroY}" class="us-macro-ref-line is-cold" />
        <text x="${width - right}" y="${(Number(zeroY) - 4).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-cold">0.0% 荣枯线</text>`;
    })() : "";

    return `<svg class="us-macro-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="false">
      ${gridSvg}${nfpBandsSvg}${earningsZonesSvg}${joltsRefSvg}${claimsBandsSvg}${retailControlZonesSvg}${ismPricesZonesSvg}${realConsumptionZeroSvg}${fedTargetSvg}${seriesSvg}${xLabelsSvg}${hitsSvg}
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
    const sourceLinkLabel = metric.source === "ISM" ? "ISM 官网 ↗" : "FRED ↗";
    const tabsHtml = readings.length > 1
      ? `<div class="us-macro-reading-tabs" role="tablist">${readings.map(reading =>
        `<button type="button" class="us-macro-tab${reading.id === activeId ? " is-active" : ""}" data-macro-reading="${escapeHtml(reading.id)}" data-metric-id="${escapeHtml(metric.id)}">${escapeHtml(reading.label)}</button>`
      ).join("")}</div>`
      : `<span class="us-macro-chart-unit">${escapeHtml(activeReading?.label || "")}</span>`;

    let status = null, statsHtml = "", guideBodyHtml = "";
    if (metric.id === "nfp" && activeReading) {
      const { avg3, avg12 } = computeNfpAverages(activeReading);
      status = evaluateStatus("nfp", activeReading);
      statsHtml = `<span class="us-macro-inline-stat is-highlight">3M均 <b>${escapeHtml(avg3 ? avg3.text : "—")}</b></span>
        <span class="us-macro-inline-stat is-highlight">12M均 <b>${escapeHtml(avg12 ? avg12.text : "—")}</b></span>`;
      guideBodyHtml = `<div class="us-macro-nfp-norms">
          <span>历史常态参考</span>
          <span class="us-macro-norm-chip is-normal">正常增速 15–20 万人/月</span>
          <span class="us-macro-norm-chip is-hot">过热增速 25–30 万人/月</span>
        </div>`;
    } else if (metric.id === "jolts") {
      status = evaluateStatus("jolts", activeReading);
      guideBodyHtml = `<div class="us-macro-nfp-norms">
          <span>历史参照</span>
          <span class="us-macro-norm-chip is-normal">2019常态 约720万 (~1.2个)</span>
          <span class="us-macro-norm-chip is-hot">2022年3月巅峰 约1,220万 (~2.0个)</span>
        </div>`;
    } else if (metric.id === "earnings") {
      const yoyReading = readings.find(r => r.id === "yoy") || activeReading;
      status = evaluateStatus("earnings", yoyReading);
      guideBodyHtml = `<div class="us-macro-nfp-norms">
          <span>同比参考区间</span>
          <span class="us-macro-norm-chip is-cold">&lt; 3.0% 偏冷区</span>
          <span class="us-macro-norm-chip is-normal">3.0%–3.5% 舒适均衡区</span>
          <span class="us-macro-norm-chip is-hot">&gt; 3.5% 偏热区</span>
        </div>
        <span class="us-macro-bridge-note">滞后指标 · 用于验证就业韧性，并观察用工成本与消费能力向通胀板块的传导。</span>`;
    } else if (metric.id === "initial-claims") {
      status = evaluateStatus("initial-claims", activeReading);
      guideBodyHtml = `<div class="us-macro-nfp-norms">
          <span>警报尺子</span>
          <span class="us-macro-norm-chip is-normal">正常安全区 20–24 万人</span>
          <span class="us-macro-norm-chip is-hot">警戒区间 连续冲破 25–30 万人</span>
        </div>`;
    } else if (metric.id === "retail-control" && activeReading) {
      const avg3 = computePctAverage(activeReading, 3);
      const revText = formatRevision(activeReading);
      status = { label: "名义高频参考", tone: "is-muted" };
      statsHtml = `<span class="us-macro-inline-stat is-highlight">3M均 <b>${escapeHtml(avg3 ? avg3.text : "—")}</b></span>
        <span class="us-macro-inline-stat">上月修正 <b>${escapeHtml(revText)}</b></span>`;
      guideBodyHtml = `<div class="us-macro-nfp-norms">
          <span>标尺分区</span>
          <span class="us-macro-norm-chip is-normal">健康温和 +0.2% ~ +0.4%（年化 2.5%–5%）</span>
          <span class="us-macro-norm-chip is-hot">偏热警报 ≥ +0.6%（尤其连续 2–3 个月）</span>
          <span class="us-macro-norm-chip is-cold">疲软 / 熄火 ≤ 0.0%（连续持平或转负）</span>
        </div>
        <span class="us-macro-bridge-note">MARTS 零售贸易 (RSXFS) 剔除汽车 (RSMVPD)、加油站 (RSGASS)、建材 (RSBMGESD) 与餐饮服务，聚焦日常商品与电商消费；服务偏刚性，商品消费转弱往往是经济走弱的先行拐点。</span>`;
    }

    const isWide = metric.id === "earnings";
    const stepBadge = metric.step ? `<span class="us-macro-step-badge">${escapeHtml(metric.step)}</span>` : "";
    return `<article class="us-macro-chart-card${isWide ? " is-wide" : ""}" id="metric-${escapeHtml(metric.id)}" data-metric-id="${escapeHtml(metric.id)}">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt>${stepBadge}<span>${escapeHtml(metric.title)}</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">${readingsHtml(metric, period)}</span></dd>
        </dl>
        <a class="us-macro-fred-link" href="${escapeHtml(fredUrl)}" target="_blank" rel="noopener noreferrer">${sourceLinkLabel}</a>
      </div>
      ${statusAndGuideHtml(metric.id, status, statsHtml, guideBodyHtml)}
      <div class="us-macro-chart-bar">
        ${tabsHtml}
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${activeReading ? buildChartSvg(activeReading, metric, selectedRange, { wide: isWide }) : ""}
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
      return `<div class="us-macro-chart-empty">暂无近月序列 · 同步完成后自动展示近 ${range} 个月同图对照。</div>`;
    }
    const width = 460, height = 186, left = 44, right = 44, top = 16, bottom = 28;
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
        <text x="${left - 6}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" class="us-macro-axis-label is-dual-left">${escapeHtml(formatTick(tick, unempReading))}</text>
        <text x="${width - right + 6}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="start" class="us-macro-axis-label is-dual-right">${escapeHtml(formatTick(rTick, partReading))}</text>`;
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
        dots += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${isLast ? 3.8 : 2.6}" class="us-macro-dot ${cls}${isLast ? " is-active" : ""}" data-chart-item="${idx}" />`;
      });
      const path = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
      return `${path ? `<path d="${path}" class="us-macro-line ${cls}" />` : ""}${dots}`;
    };
    const leftSeriesSvg = makeSeries(leftMap, leftScale, "is-primary");
    const rightSeriesSvg = makeSeries(rightMap, rightScale, "is-secondary");

    const labelIndices = new Set([0, periods.length - 1]);
    if (periods.length >= 5) labelIndices.add(Math.floor((periods.length - 1) / 2));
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
    const status = evaluateStatus("unemployment", uReading);
    const guideHtml = `<div class="us-macro-nfp-norms">
        <span>双线方向对照</span>
        <span class="us-macro-norm-chip is-normal">失业率↘ 参与率↗ 真强</span>
        <span class="us-macro-norm-chip is-cold">失业率↘ 参与率↘ 有水分</span>
        <span class="us-macro-norm-chip is-cold">失业率↗ 参与率↗ 有缓冲</span>
        <span class="us-macro-norm-chip is-hot">失业率↗ 参与率↘ 真弱</span>
      </div>`;

    return `<article class="us-macro-chart-card" id="metric-unemployment" data-metric-id="unemployment">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">02</span><span>失业率 × 劳动参与率</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-primary-dot"></i>失业率</small><strong>${escapeHtml(uReading?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-secondary-dot"></i>参与率</small><strong>${escapeHtml(pReading?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <div class="us-macro-fred-links">
          <a class="us-macro-fred-link" href="${escapeHtml(uUrl)}" target="_blank" rel="noopener noreferrer">UNRATE ↗</a>
          <a class="us-macro-fred-link" href="${escapeHtml(pUrl)}" target="_blank" rel="noopener noreferrer">CIVPART ↗</a>
        </div>
      </div>
      ${statusAndGuideHtml("unemployment", status, "", guideHtml)}
      <div class="us-macro-chart-bar">
        <div class="us-macro-dual-legend">
          <span><i class="us-macro-legend-dot is-primary-dot"></i>失业率（左轴）</span>
          <span><i class="us-macro-legend-dot is-secondary-dot"></i>参与率（右轴）</span>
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

    let statsHtml = "";
    if (options.showAnnualized && coreMom) {
      const { ann3, ann6 } = computeAnnualizedRate(coreMom);
      statsHtml = `<span class="us-macro-inline-stat is-highlight">近3M年化 <b>${escapeHtml(ann3 ? ann3.text : "—")}</b></span>
        <span class="us-macro-inline-stat is-highlight">近6M年化 <b>${escapeHtml(ann6 ? ann6.text : "—")}</b></span>`;
    }
    const status = evaluateStatus(options.statusKind, coreYoy);
    const guideHtml = `<div class="us-macro-nfp-norms">
        ${options.weightChip ? `<span class="us-macro-norm-chip is-cold">${escapeHtml(options.weightChip)}</span>` : ""}
      </div>
      <span class="us-macro-bridge-note">${escapeHtml(options.note)}</span>`;

    return `<article class="us-macro-chart-card" id="metric-${escapeHtml(coreMetric.id)}" data-metric-id="${escapeHtml(coreMetric.id)}">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">${escapeHtml(options.step)}</span><span>${escapeHtml(options.title)}</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small>核心同比</small><strong>${escapeHtml(coreYoy?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small>核心环比</small><strong>${escapeHtml(coreMom?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <div class="us-macro-fred-links">
          <a class="us-macro-fred-link" href="${escapeHtml(coreUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(coreMetric.seriesId)} ↗</a>
          <a class="us-macro-fred-link" href="${escapeHtml(headUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(headlineMetric.seriesId)} ↗</a>
        </div>
      </div>
      ${statusAndGuideHtml(coreMetric.id, status, statsHtml, guideHtml)}
      <div class="us-macro-chart-bar">
        ${tabsHtml}
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${active?.reading ? buildChartSvg(active.reading, active.metric, selectedRange) : ""}
      </div>
    </article>`;
  }

  function detailRealConsumptionPairHtml(pceMetric, dpiMetric, historical) {
    const pairKey = "real-pce";
    const choices = [
      { key: "real-pce", label: "实际消费 (Real PCE)", metric: pceMetric, reading: pceMetric.readings?.[0] },
      { key: "real-dpi", label: "实际可支配收入 (Real DPI)", metric: dpiMetric, reading: dpiMetric.readings?.[0] },
    ].filter(c => c.reading);
    const activeKey = activeReadingByMetric[pairKey] && choices.some(c => c.key === activeReadingByMetric[pairKey])
      ? activeReadingByMetric[pairKey] : "real-pce";
    const active = choices.find(c => c.key === activeKey) || choices[0];
    const pceR = pceMetric.readings?.[0], dpiR = dpiMetric.readings?.[0];
    const period = pceR?.period || dpiR?.period || null;
    const periodLabel = period ? periodText(period, "monthly") : historical ? "历史数据" : "等待同步";
    const points = active?.reading ? slicePoints(active.reading, "monthly", selectedRange) : [];
    const latestPoint = points[points.length - 1];
    const defaultReadout = latestPoint ? `${periodText(latestPoint.period, "monthly")} · ${latestPoint.actual}` : (active?.reading?.actual ? `${periodText(active.reading.period, "monthly")} · ${active.reading.actual}` : "—");
    const tabsHtml = `<div class="us-macro-reading-tabs" role="tablist">${choices.map(c =>
      `<button type="button" class="us-macro-tab${c.key === activeKey ? " is-active" : ""}" data-macro-reading="${escapeHtml(c.key)}" data-metric-id="${pairKey}">${escapeHtml(c.label)}</button>`
    ).join("")}</div>`;
    const pceUrl = pceMetric.sourceUrl || `https://fred.stlouisfed.org/series/${pceMetric.seriesId}`;
    const dpiUrl = dpiMetric.sourceUrl || `https://fred.stlouisfed.org/series/${dpiMetric.seriesId}`;
    const status = evaluateStatus("real-pce", pceR);
    const { ann3, ann6 } = pceR ? computeAnnualizedRate(pceR) : { ann3: null, ann6: null };
    const statsHtml = pceR ? `<span class="us-macro-inline-stat is-highlight">近3M年化 <b>${escapeHtml(ann3 ? ann3.text : "—")}</b></span>
      <span class="us-macro-inline-stat is-highlight">近6M年化 <b>${escapeHtml(ann6 ? ann6.text : "—")}</b></span>` : "";
    const guideHtml = `<span class="us-macro-bridge-note">量价与收入校验：Real PCE 是剔除涨价后的真实消费支出环比，对照 Real DPI（税后真收入）判断是否只涨价不增量；近3M/6M年化可直接对照 01 的 +2.2% 增长中枢。</span>`;

    return `<article class="us-macro-chart-card" id="metric-real-pce" data-metric-id="real-pce">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">02</span><span>真实消费 × 真实收入</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small>Real PCE</small><strong>${escapeHtml(pceR?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small>Real DPI</small><strong>${escapeHtml(dpiR?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <div class="us-macro-fred-links">
          <a class="us-macro-fred-link" href="${escapeHtml(pceUrl)}" target="_blank" rel="noopener noreferrer">PCEC96 ↗</a>
          <a class="us-macro-fred-link" href="${escapeHtml(dpiUrl)}" target="_blank" rel="noopener noreferrer">DSPIC96 ↗</a>
        </div>
      </div>
      ${statusAndGuideHtml("real-pce", status, statsHtml, guideHtml)}
      <div class="us-macro-chart-bar">
        ${tabsHtml}
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${active?.reading ? buildChartSvg(active.reading, active.metric, selectedRange) : ""}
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
      return `<div class="us-macro-chart-empty">暂无近月序列 · 同步完成后自动展示近 ${range} 个月同图对照。</div>`;
    }
    const width = 720, height = 204, left = 48, right = 18, top = 18, bottom = 28;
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
    const ordSeriesSvg = makeSeries(ordMap, "is-secondary");
    const pmiSeriesSvg = makeSeries(pmiMap, "is-primary");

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

  function detailIsmUnifiedHtml(pmiMetric, ordMetric, pricesMetric, historical) {
    const tabKey = "ism-services-pmi";
    const activeTab = activeReadingByMetric[tabKey] === "prices" ? "prices" : "activity";
    const pReading = pmiMetric.readings?.[0];
    const oReading = ordMetric.readings?.[0];
    const prReading = pricesMetric?.readings?.[0];
    const period = pReading?.period || oReading?.period || prReading?.period || null;
    const periodLabel = period ? periodText(period, "monthly") : historical ? "历史数据" : "等待同步";
    const ismUrl = pmiMetric.sourceUrl || "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/";
    const isPricesTab = activeTab === "prices" && prReading;
    const defaultReadout = isPricesTab
      ? `${periodLabel} · 价格支付 ${prReading.actual ?? "—"}`
      : `${periodLabel} · 总指数 ${pReading?.actual ?? "—"} · 新订单 ${oReading?.actual ?? "—"}`;
    const status = isPricesTab
      ? evaluateStatus("ism-prices", prReading)
      : evaluateStatus("ism-pmi", pReading, oReading);
    const guideHtml = isPricesTab
      ? `<div class="us-macro-nfp-norms">
          <span>成本压力标尺（非看 50）</span>
          <span class="us-macro-norm-chip is-normal">55–60 温和通胀常态区</span>
          <span class="us-macro-norm-chip is-hot">冲破 65 成本明显飙升</span>
          <span class="us-macro-norm-chip is-hot">逼近/突破 70 利润压缩或向客户涨价</span>
        </div>
        <span class="us-macro-bridge-note">服务业价格支付已连续 110+ 个月位于 50 上方，温和通胀期常态落在 55–60；冲至 68–73 意味着 35%–50% 企业单月同时报告进货成本涨价。</span>`
      : `<div class="us-macro-nfp-norms">
          <span>总指数标尺</span>
          <span class="us-macro-norm-chip is-hot">&lt; 49 明确收缩（破经济底线）</span>
          <span class="us-macro-norm-chip is-cold">49–50.9 停滞警戒</span>
          <span class="us-macro-norm-chip is-cold">51–54 温和慢扩张（低于均值 54.8）</span>
          <span class="us-macro-norm-chip is-normal">55–57 稳健偏强（GDP≥2%）</span>
          <span class="us-macro-norm-chip is-hot">≥ 58–60 真正过热</span>
        </div>
        <span class="us-macro-bridge-note">先看总指数定扩张/收缩，再看新订单判 1–2 个月后劲：新订单稳在 50 以上且高于总指数说明需求有支撑；若率先跌破 50，哪怕总指数仍在 50 上方，也只是在消化老单子。</span>`;

    return `<article class="us-macro-chart-card" id="metric-ism-services-pmi" data-metric-id="ism-services-pmi">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">04</span><span>ISM 服务业 PMI</span><small class="us-macro-home-period">${escapeHtml(periodLabel)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-primary-dot"></i>总指数</small><strong>${escapeHtml(pReading?.actual ?? "—")}</strong></span>
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-secondary-dot"></i>新订单</small><strong>${escapeHtml(oReading?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <a class="us-macro-fred-link" href="${escapeHtml(ismUrl)}" target="_blank" rel="noopener noreferrer">ISM 官网 ↗</a>
      </div>
      ${ismManualBadgeHtml(pmiMetric)}
      ${statusAndGuideHtml("ism-services-pmi", status ? { ...status, tone: isPricesTab ? status.tone : "is-muted" } : null, "", guideHtml)}
      <div class="us-macro-chart-bar">
        <div class="us-macro-reading-tabs" role="tablist">
          <button type="button" class="us-macro-tab${!isPricesTab ? " is-active" : ""}" data-macro-reading="activity" data-metric-id="${tabKey}">景气与后劲（总指数 × 新订单）</button>
          ${prReading ? `<button type="button" class="us-macro-tab${isPricesTab ? " is-active" : ""}" data-macro-reading="prices" data-metric-id="${tabKey}">成本压力（价格支付）</button>` : ""}
        </div>
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${isPricesTab
          ? buildChartSvg(prReading, pricesMetric, selectedRange, { wide: true })
          : (pReading && oReading ? buildIsmServicesDualChartSvg(pReading, oReading, selectedRange) : "")}
      </div>
    </article>`;
  }

  function buildGdpCombinedChartSvg(gdpReading, nowReading, range, primaryTag = "官方实际 GDP") {
    const targetQuarters = range <= 6 ? 3 : range <= 12 ? 4 : 8;
    const gdpPtsRaw = slicePoints(gdpReading, "quarterly", range);
    const nowPts = nowReading ? slicePoints(nowReading, "quarterly", 2) : [];
    const latestNow = nowReading ? (nowPts[nowPts.length - 1] || (nowReading?.period && typeof nowReading?.value === "number" ? { period: nowReading.period, value: nowReading.value, actual: nowReading.actual } : null)) : null;
    const lastRaw = gdpPtsRaw[gdpPtsRaw.length - 1];
    const hasForwardNow = Boolean(latestNow && (!lastRaw || latestNow.period > lastRaw.period));
    const gdpPts = hasForwardNow ? gdpPtsRaw.slice(-Math.max(2, targetQuarters - 1)) : gdpPtsRaw;
    const allPts = gdpPts.map(p => ({ ...p, kind: "gdp" }));
    if (hasForwardNow) allPts.push({ ...latestNow, kind: "now" });
    if (allPts.length < 2) {
      return `<div class="us-macro-chart-empty">暂无近季序列 · 同步完成后自动展示季度走势。</div>`;
    }
    const width = 460, height = 186, left = 46, right = 14, top = 16, bottom = 28;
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
        <text x="${left - 6}" y="${(Number(y) + 3.5).toFixed(1)}" text-anchor="end" class="us-macro-axis-label">${escapeHtml(formatTick(tick, gdpReading))}</text>`;
    }).join("");

    const normTop = yFor(2.6), normBot = yFor(1.9), zeroY = yFor(0);
    const zonesSvg = `<rect x="${left}" y="${normTop.toFixed(1)}" width="${plotW}" height="${Math.max(1, normBot - normTop).toFixed(1)}" class="us-macro-band-normal" />
      <text x="${width - right - 2}" y="${(normTop + (normBot - normTop) / 2 + 3).toFixed(1)}" text-anchor="end" class="us-macro-band-label is-normal">温和健康 1.9%–2.6%</text>
      <line x1="${left}" y1="${zeroY.toFixed(1)}" x2="${width - right}" y2="${zeroY.toFixed(1)}" class="us-macro-ref-line is-cold" />
      <text x="${width - right}" y="${(zeroY + 11).toFixed(1)}" text-anchor="end" class="us-macro-ref-label is-cold">&lt;0.0% 经济萎缩</text>`;

    const gdpCoords = [];
    let dotsSvg = "";
    allPts.forEach((pt, idx) => {
      const x = xFor(idx), y = yFor(pt.value);
      const isLast = idx === allPts.length - 1;
      if (pt.kind === "gdp") {
        gdpCoords.push([x, y]);
        dotsSvg += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${isLast ? 4 : 2.8}" class="us-macro-dot is-primary${isLast ? " is-active" : ""}" data-chart-item="${idx}" />`;
      } else {
        dotsSvg += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4.2" class="us-macro-dot is-forecast is-active" data-chart-item="${idx}" />`;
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
      nowConnectorSvg = `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" class="us-macro-line is-forecast" stroke-dasharray="4 3" />`;
    }

    const labelIndices = allPts.length <= 5
      ? new Set(allPts.map((_, idx) => idx))
      : new Set([0, Math.floor((allPts.length - 1) / 2), allPts.length - 1]);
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
      const tag = pt.kind === "now" ? "GDPNow 实时预测" : primaryTag;
      const readout = `${periodText(pt.period, "quarterly")} · ${tag} ${pt.actual}`;
      return `<rect x="${hitX.toFixed(1)}" y="${top}" width="${Math.max(4, clippedW).toFixed(1)}" height="${plotH}" class="us-macro-hit" tabindex="0" role="img" aria-label="${escapeHtml(readout)}" data-point-index="${idx}" data-readout="${escapeHtml(readout)}" />`;
    }).join("");

    return `<svg class="us-macro-svg" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" aria-hidden="false">
      ${gridSvg}${zonesSvg}${gdpArea ? `<path d="${gdpArea}" class="us-macro-area is-primary" />` : ""}${gdpPath ? `<path d="${gdpPath}" class="us-macro-line is-primary" />` : ""}${nowConnectorSvg}${dotsSvg}${xLabelsSvg}${hitsSvg}
    </svg>`;
  }

  function detailGdpCombinedHtml(gdpMetric, nowMetric, coreGdpMetric, historical) {
    const gReading = gdpMetric.readings?.[0];
    const nReading = nowMetric.readings?.[0];
    const cReading = coreGdpMetric?.readings?.[0];
    const tabKey = "real-gdp";
    const isPdfpTab = Boolean(cReading) && activeReadingByMetric[tabKey] === "pdfp";
    const gPeriod = gReading?.period ? periodText(gReading.period, "quarterly") : (historical ? "历史数据" : "等待同步");
    const nPeriod = nReading?.period ? periodText(nReading.period, "quarterly") : "当季";
    const cPeriod = cReading?.period ? periodText(cReading.period, "quarterly") : gPeriod;
    const defaultReadout = isPdfpTab
      ? `${cPeriod} · 核心内需 (PDFP) ${cReading?.actual ?? "—"}`
      : nReading?.actual != null
        ? `${nPeriod} · GDPNow ${nReading.actual}（官方 ${gPeriod} ${gReading?.actual ?? "—"}）`
        : `${gPeriod} · 实际 GDP ${gReading?.actual ?? "—"}`;
    const gdpUrl = gdpMetric.sourceUrl || `https://fred.stlouisfed.org/series/${gdpMetric.seriesId}`;
    const coreGdpUrl = coreGdpMetric?.sourceUrl || (coreGdpMetric ? `https://fred.stlouisfed.org/series/${coreGdpMetric.seriesId}` : null);
    const nowUrl = nowMetric.sourceUrl || `https://fred.stlouisfed.org/series/${nowMetric.seriesId}`;
    const status = evaluateStatus("gdp", cReading?.actual != null ? cReading : gReading);
    const statsHtml = `<span class="us-macro-inline-stat">中枢 <b>+2.2%</b></span>`;
    const guideHtml = `<div class="us-macro-nfp-norms">
        <span>切分区间</span>
        <span class="us-macro-norm-chip is-hot">&gt; 3.2% 明显偏热</span>
        <span class="us-macro-norm-chip is-hot">2.7%–3.2% 偏强扩张</span>
        <span class="us-macro-norm-chip is-normal">1.9%–2.6% 温和健康区（紧贴 2.2%）</span>
        <span class="us-macro-norm-chip is-cold">0.0%–1.8% 偏低/放缓（&lt;1.0% 失速预警）</span>
        <span class="us-macro-norm-chip is-hot">&lt; 0.0% 经济萎缩（连负两季=技术性衰退）</span>
      </div>
      <span class="us-macro-bridge-note">核心内需（BEA Table 1.4.1 Line 8，私人国内最终销售 PDFP）剔除库存、净出口与政府支出噪音，直击占 GDP 约 85% 的个人消费与企业固定投资；亚特兰大联储 GDPNow 提供当季实时追踪。</span>`;
    const tabsHtml = cReading ? `<div class="us-macro-reading-tabs" role="tablist">
        <button type="button" class="us-macro-tab${!isPdfpTab ? " is-active" : ""}" data-macro-reading="gdp" data-metric-id="${tabKey}">GDP × GDPNow</button>
        <button type="button" class="us-macro-tab${isPdfpTab ? " is-active" : ""}" data-macro-reading="pdfp" data-metric-id="${tabKey}">核心内需 (PDFP)</button>
      </div>` : "";

    return `<article class="us-macro-chart-card" id="metric-real-gdp" data-metric-id="real-gdp">
      <div class="us-macro-chart-top">
        <dl class="us-macro-chart-head">
          <dt><span class="us-macro-step-badge">01</span><span>实际 GDP × GDPNow 预测</span><small class="us-macro-home-period">${escapeHtml(gPeriod)} / ${escapeHtml(nPeriod)}</small></dt>
          <dd><span class="us-macro-readings">
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-primary-dot"></i>实际 GDP</small><strong>${escapeHtml(gReading?.actual ?? "—")}</strong></span>
            ${cReading ? `<span class="us-macro-reading"><small>核心内需</small><strong>${escapeHtml(cReading.actual ?? "—")}</strong></span>` : ""}
            <span class="us-macro-reading"><small><i class="us-macro-legend-dot is-forecast-dot"></i>GDPNow</small><strong>${escapeHtml(nReading?.actual ?? "—")}</strong></span>
          </span></dd>
        </dl>
        <div class="us-macro-fred-links">
          <a class="us-macro-fred-link" href="${escapeHtml(gdpUrl)}" target="_blank" rel="noopener noreferrer">BEA ↗</a>
          ${coreGdpUrl ? `<a class="us-macro-fred-link" href="${escapeHtml(coreGdpUrl)}" target="_blank" rel="noopener noreferrer">PDFP ↗</a>` : ""}
          <a class="us-macro-fred-link" href="${escapeHtml(nowUrl)}" target="_blank" rel="noopener noreferrer">GDPNow ↗</a>
        </div>
      </div>
      ${statusAndGuideHtml("real-gdp", status, statsHtml, guideHtml)}
      <div class="us-macro-chart-bar">
        ${tabsHtml}
        <span class="us-macro-chart-readout" data-chart-readout data-default-readout="${escapeHtml(defaultReadout)}">${escapeHtml(defaultReadout)}</span>
      </div>
      <div class="us-macro-chart-wrap" data-chart-wrap>
        ${isPdfpTab
          ? buildGdpCombinedChartSvg(cReading, null, selectedRange, "核心内需 (PDFP)")
          : (gReading ? buildGdpCombinedChartSvg(gReading, nReading, selectedRange) : "")}
      </div>
    </article>`;
  }

  function buildGroupCards(group, historical) {
    const consumed = new Set();
    const parts = [];
    const byId = id => group.metrics.find(m => m.id === id);

    if (group.id === "employment") {
      const claims = byId("initial-claims"), nfp = byId("nfp"), jolts = byId("jolts");
      const unemp = byId("unemployment"), part = byId("participation");
      if (claims) { parts.push(detailMetricHtml(claims, group.id, historical)); consumed.add("initial-claims"); }
      if (unemp && part) { parts.push(detailSupplyCombinedHtml(unemp, part, historical)); consumed.add("unemployment"); consumed.add("participation"); }
      if (nfp) { parts.push(detailMetricHtml(nfp, group.id, historical)); consumed.add("nfp"); }
      if (jolts) { parts.push(detailMetricHtml(jolts, group.id, historical)); consumed.add("jolts"); }
      consumed.add("earnings");
    } else if (group.id === "inflation") {
      const corePce = byId("core-pce"), headPce = byId("headline-pce");
      const coreCpi = byId("core-cpi"), cpi = byId("cpi");
      if (corePce && headPce) {
        parts.push(detailInflationPairHtml(corePce, headPce, {
          step: "01", title: "PCE（核心 / 总体）", statusKind: "pce", showAnnualized: true,
          weightChip: "美联储法定 2.0% 锚点（月率 ≈ 0.17%）",
          note: "核心 PCE 剔除食品与能源，是美联储实际紧盯的核心趋势；总体 PCE 可在下方图表标签切换查看。",
        }, historical));
        consumed.add("core-pce"); consumed.add("headline-pce");
      }
      if (coreCpi && cpi) {
        parts.push(detailInflationPairHtml(coreCpi, cpi, {
          step: "02", title: "CPI（核心 / 总体）", statusKind: "cpi", weightChip: "占核心 PCE 约 65%",
          note: "直通主力：核心商品、房租（权重减半）、在外就餐；总体 CPI 可在下方图表标签切换查看。",
        }, historical));
        consumed.add("core-cpi"); consumed.add("cpi");
      }
      consumed.add("core-ppi"); consumed.add("ppi");
      consumed.add("real-pce"); consumed.add("real-dpi");
    } else if (group.id === "growth") {
      const gdp = byId("real-gdp"), gdpNow = byId("gdpnow"), coreGdp = byId("core-gdp");
      const realPce = byId("real-pce"), realDpi = byId("real-dpi");
      const retail = byId("retail-control");
      const ismPmi = byId("ism-services-pmi"), ismOrd = byId("ism-services-new-orders"), ismPr = byId("ism-services-prices");
      if (gdp && gdpNow) { parts.push(detailGdpCombinedHtml(gdp, gdpNow, coreGdp, historical)); consumed.add("real-gdp"); consumed.add("gdpnow"); if (coreGdp) consumed.add("core-gdp"); }
      if (realPce && realDpi) { parts.push(detailRealConsumptionPairHtml(realPce, realDpi, historical)); consumed.add("real-pce"); consumed.add("real-dpi"); }
      if (retail) { parts.push(detailMetricHtml(retail, group.id, historical)); consumed.add("retail-control"); }
      if (ismPmi && ismOrd) {
        parts.push(detailIsmUnifiedHtml(ismPmi, ismOrd, ismPr, historical));
        consumed.add("ism-services-pmi"); consumed.add("ism-services-new-orders");
        if (ismPr) consumed.add("ism-services-prices");
      }
    }

    for (const metric of group.metrics) {
      if (!consumed.has(metric.id)) parts.push(detailMetricHtml(metric, group.id, historical));
    }
    return parts;
  }

  function buildSignalStripHtml(groups) {
    const findMetric = id => groups.flatMap(g => g.metrics).find(m => m.id === id);
    const claims = findMetric("initial-claims")?.readings?.[0];
    const nfp = findMetric("nfp")?.readings?.[0];
    const unemp = findMetric("unemployment")?.readings?.[0];
    const corePceYoy = findMetric("core-pce")?.readings?.find(r => r.id === "yoy");
    const coreCpiYoy = findMetric("core-cpi")?.readings?.find(r => r.id === "yoy");
    const retail = findMetric("retail-control")?.readings?.[0];
    const ismPmi = findMetric("ism-services-pmi")?.readings?.[0];
    const ismOrd = findMetric("ism-services-new-orders")?.readings?.[0];
    const gdpNow = findMetric("gdpnow")?.readings?.[0];

    const empStatus = evaluateStatus("initial-claims", claims) || evaluateStatus("nfp", nfp);
    const infStatus = evaluateStatus("pce", corePceYoy) || evaluateStatus("cpi", coreCpiYoy);
    const groStatus = evaluateStatus("ism-pmi", ismPmi, ismOrd) || evaluateStatus("retail-control", retail);

    const cards = [
      {
        id: "employment", title: "就业", status: empStatus,
        summary: `初请 ${claims?.actual ?? "—"} · 非农 ${nfp?.actual ?? "—"} · 失业率 ${unemp?.actual ?? "—"}`,
      },
      {
        id: "inflation", title: "通胀", status: infStatus,
        summary: `核心PCE ${corePceYoy?.actual ?? "—"} · 核心CPI ${coreCpiYoy?.actual ?? "—"}`,
      },
      {
        id: "growth", title: "增长", status: groStatus,
        summary: `控制组 ${retail?.actual ?? "—"} · 服务PMI ${ismPmi?.actual ?? "—"} · GDPNow ${gdpNow?.actual ?? "—"}`,
      },
    ];
    return `<div class="us-macro-signal-strip" aria-label="三大板块速览">${cards.map(c =>
      `<button type="button" class="us-macro-signal-item${activeSection === c.id ? " is-active" : ""}" data-macro-section="${c.id}">
        <div class="us-macro-signal-head"><strong>${c.title}</strong>${c.status ? `<span class="us-macro-status-pill ${c.status.tone}">${escapeHtml(c.status.label)}</span>` : ""}</div>
        <p>${escapeHtml(c.summary)}</p>
      </button>`
    ).join("")}</div>`;
  }

  function normalizeGroups(data) {
    const allReceivedMetrics = (data.groups || []).flatMap(group => group.metrics || []);
    return config.groups.map(definition => {
      const received = data.groups?.find(group => group.id === definition.id);
      return { ...definition, metrics: definition.metrics.map(metric => {
        const found = received?.metrics?.find(item => item.id === metric.id) || allReceivedMetrics.find(item => item.id === metric.id);
        return { ...metric, source: found?.source || metric.source || "FRED",
          sourceUrl: found?.sourceUrl || (metric.source === "ISM" ? "https://www.ismworld.org/supply-management-news-and-reports/reports/ism-pmi-reports/services/" : `https://fred.stlouisfed.org/series/${metric.seriesId}`),
          manualMeta: found?.manualMeta || null,
          readings: metric.readings.map(reading => {
            const value = found?.readings?.find(item => item.id === reading.id);
            return { ...reading, actual: value?.actual ?? null, value: value?.value ?? null, period: value?.period ?? null,
              status: value?.status || "unavailable", history: Array.isArray(value?.history) ? value.history : [],
              revision: value?.revision ?? null };
          }) };
      }) };
    });
  }

  function render(data) {
    const groups = normalizeGroups(data);
    const root = homeRoot || pageRoot;
    if (homeRoot) {
      const html = groups.map(group => {
        const homeMetrics = group.metrics.some(metric => metric.home) ? group.metrics.filter(metric => metric.home) : group.metrics;
        return `<article class="us-macro-home-card" id="macro-${escapeHtml(group.id)}">
          <header class="us-macro-home-card-head"><h3>${escapeHtml(group.title)}</h3></header>
          <dl>${homeMetrics.map(metric => homeMetricHtml(metric, false, group.metrics)).join("")}</dl></article>`;
      }).join("");
      root.querySelector("[data-us-macro-home-grid]").innerHTML = html;
    } else {
      const groupCards = groups.map(group => ({ group, cards: buildGroupCards(group, false) }));
      const totalCards = groupCards.reduce((sum, item) => sum + item.cards.length, 0);
      const signalStrip = buildSignalStripHtml(groups);
      const sectionTabs = [
        { id: "all", label: `全部 (${totalCards})` },
        ...groupCards.map(({ group, cards }) => ({ id: group.id, label: `${group.title} (${cards.length})` })),
      ];
      const toolbar = `<div class="us-macro-toolbar is-sticky">
        <div class="us-macro-section-tabs" role="tablist" aria-label="板块筛选">${sectionTabs.map(tab =>
          `<button type="button" class="us-macro-section-btn${activeSection === tab.id ? " is-active" : ""}" data-macro-section="${escapeHtml(tab.id)}">${escapeHtml(tab.label)}</button>`
        ).join("")}</div>
        <div class="us-macro-toolbar-right">
          <div class="us-macro-range-group" role="group" aria-label="图表时间范围">${RANGES.map(months =>
            `<button type="button" class="us-macro-range-btn${selectedRange === months ? " is-active" : ""}" data-macro-range="${months}">近${months}月</button>`
          ).join("")}</div>
          <button type="button" class="us-macro-guide-all-btn${showAllGuides ? " is-active" : ""}" data-macro-toggle-guides>${showAllGuides ? "收起标尺" : "展开标尺"}</button>
        </div>
      </div>`;
      const visibleGroups = activeSection === "all" ? groupCards : groupCards.filter(item => item.group.id === activeSection);
      const sectionsHtml = visibleGroups.map(({ group, cards }) => {
        const bodyHtml = group.id === "growth" && cards.length >= 4
          ? `<div class="us-macro-tier-head"><span class="us-macro-tier-title">真实硬数据 · 定大方向</span><span class="us-macro-tier-note">剔除通胀后的 Real 口径，同一把年化尺子对照</span></div>
            <div class="us-macro-detail-grid">${cards.slice(0, 2).join("")}</div>
            <div class="us-macro-tier-head is-secondary"><span class="us-macro-tier-title">高频前瞻 · 辅助参考</span><span class="us-macro-tier-note">填补月底 Real PCE 出炉前的空窗，不作最终定性</span></div>
            <div class="us-macro-detail-grid is-secondary">${cards.slice(2).join("")}</div>`
          : `<div class="us-macro-detail-grid">${cards.join("")}</div>`;
        return `<section class="us-macro-detail-group" id="macro-${escapeHtml(group.id)}">
          <header class="us-macro-detail-group-head"><h2>${escapeHtml(group.title)}</h2><span class="us-macro-group-count">${cards.length} 张图表</span></header>
          ${bodyHtml}
        </section>`;
      }).join("");
      root.querySelector("[data-us-macro-groups]").innerHTML = signalStrip + toolbar + sectionsHtml;
      scrollToHashOnce();
    }
    let message = `FRED & ISM · ${config.schedule.label} · 最近更新 ${syncTime(data.lastCompleteSuccessAt || data.lastSuccessAt)}（北京时间）`;
    if (data.status === "partial") message += " · 部分指标本轮未同步，保留上次值";
    if (data.status === "stale") message += " · 同步延迟，保留上次值";
    if (data.status === "unavailable") message = "FRED & ISM 暂未取得有效数据，等待下次同步";
    root.querySelector("[data-us-macro-updated]").textContent = message;
    if (pageRoot) pageRoot.querySelector("[data-us-macro-quality]").textContent =
      "各项数据所属统计期分别标注（初请失业金为周度，GDP 为季度）；数值与走势跟随 FRED 与 ISM 官方最新修订。";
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
      const sectionBtn = event.target?.closest?.("[data-macro-section]");
      if (sectionBtn) {
        const nextSection = sectionBtn.getAttribute("data-macro-section");
        if (nextSection && nextSection !== activeSection) {
          activeSection = nextSection;
          if (currentData) render(currentData);
        }
        return;
      }
      const guideAllBtn = event.target?.closest?.("[data-macro-toggle-guides]");
      if (guideAllBtn) {
        showAllGuides = !showAllGuides;
        if (!showAllGuides) {
          for (const k of Object.keys(expandedGuides)) delete expandedGuides[k];
        }
        if (currentData) render(currentData);
        return;
      }
      const guideBtn = event.target?.closest?.("[data-macro-guide]");
      if (guideBtn) {
        const cardId = guideBtn.getAttribute("data-macro-guide");
        if (cardId) {
          if (showAllGuides) {
            showAllGuides = false;
            expandedGuides[cardId] = false;
          } else {
            expandedGuides[cardId] = !expandedGuides[cardId];
          }
          if (currentData) render(currentData);
        }
        return;
      }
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
      "metric-headline-pce": "metric-core-pce",
      "metric-cpi": "metric-core-cpi",
      "metric-ppi": "metric-core-ppi",
      "metric-real-dpi": "metric-real-pce",
      "metric-ism-services-new-orders": "metric-ism-services-pmi",
      "metric-ism-services-prices": "metric-ism-services-pmi",
      "metric-gdpnow": "metric-real-gdp",
    };
    const rawId = window.location.hash.slice(1);
    if (rawId === "metric-ism-services-prices" && activeReadingByMetric["ism-services-pmi"] !== "prices") {
      activeReadingByMetric["ism-services-pmi"] = "prices";
      if (currentData) render(currentData);
    }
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
      if (!Array.isArray(config.groups) || !config.snapshotPath) throw new Error("invalid_config");
      try {
        const candidate = await getJson(`${prefix}${config.snapshotPath}`);
        if (candidate.schemaVersion !== 3 || !Array.isArray(candidate.groups)) throw new Error("invalid_data");
        currentData = candidate;
      } catch {
        if (!currentData) throw new Error("data_unavailable");
        currentData = { ...currentData, status: "stale" };
      }
      render(currentData);
    } catch {
      const root = homeRoot || pageRoot;
      root.querySelector("[data-us-macro-updated]").textContent = "宏观数据暂时无法载入，请稍后刷新。";
    } finally { loading = false; }
  }

  function bindHomeTrigger() {
    if (!homeRoot) return;
    const btn = homeRoot.querySelector?.("[data-us-macro-trigger]");
    const note = homeRoot.querySelector?.("[data-us-macro-trigger-status]");
    if (!btn || typeof btn.addEventListener !== "function") return;
    let triggering = false;
    const showNote = (text, isError = false) => {
      if (!note) return;
      note.textContent = text;
      note.hidden = false;
      note.classList?.toggle?.("is-error", isError);
    };
    btn.addEventListener("click", async () => {
      if (triggering) return;
      if (!config?.triggerUrl) {
        showNote("手动刷新接口尚未配置。", true);
        return;
      }
      triggering = true;
      btn.disabled = true;
      const originalLabel = btn.textContent;
      btn.textContent = "触发中…";
      try {
        const res = await fetch(config.triggerUrl, {
          method: "POST",
          headers: { Accept: "application/json" },
          signal: AbortSignal.timeout(15000),
        });
        const body = await res.json().catch(() => ({}));
        if (res.ok && body.ok) {
          const remainText = Number.isInteger(body.remaining) && Number.isInteger(body.limit)
            ? `（今日剩余 ${body.remaining}/${body.limit}）` : "";
          showNote(`已触发，约 1–2 分钟后刷新页面生效${remainText}`, false);
        } else {
          showNote(body.message || "触发失败，请稍后重试。", true);
        }
      } catch {
        showNote("网络异常，触发失败，请稍后重试。", true);
      } finally {
        triggering = false;
        btn.disabled = false;
        btn.textContent = originalLabel;
      }
    });
  }

  bindDetailInteractions();
  bindHomeTrigger();
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 30 * 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();
