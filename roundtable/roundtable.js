(() => {
  const SPEAKER_LABELS = {
    A: "阿泽 · 新闻与案例",
    B: "林深 · 推理与观点",
    C: "老陈 · 毒舌老江湖",
  };

  const audio = document.getElementById("audioPlayer");
  const episodeSelect = document.getElementById("episodeSelect");
  const epSlot = document.getElementById("epSlot");
  const epDate = document.getElementById("epDate");
  const epDuration = document.getElementById("epDuration");
  const epTitle = document.getElementById("epTitle");
  const epSummary = document.getElementById("epSummary");
  const chapterList = document.getElementById("chapterList");
  const dialogueList = document.getElementById("dialogueList");
  const downloadLink = document.getElementById("downloadLink");
  const speedBtn = document.getElementById("speedBtn");
  const copyRssBtn = document.getElementById("copyRssBtn");
  const autoScrollToggle = document.getElementById("autoScrollToggle");
  const sourcesSection = document.getElementById("sourcesSection");
  const sourcesList = document.getElementById("sourcesList");

  const SPEEDS = [1.0, 1.2, 1.35, 1.5, 0.9];
  let speedIdx = 0;
  let masterIndex = null;
  let currentDialogue = [];
  let activeTurnIdx = -1;

  function fmtTime(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function renderExtractionAudit(audit, duration) {
    const panel = document.getElementById("extractionAudit");
    const list = document.getElementById("auditVideos");
    list.replaceChildren();
    panel.hidden = !audit || !Array.isArray(audit.videos) || !audit.videos.length;
    if (panel.hidden) return;
    const num = value => Number.isFinite(value) ? value.toLocaleString("en-US") : "—";
    const money = value => Number.isFinite(value) ? `约 HK$${value.toFixed(2)}` : "费用待估";
    const totals = audit.totals || {};
    const ratio = Number.isFinite(audit.compressionRatio) ? `${audit.compressionRatio.toFixed(1)}x` : "—";
    document.getElementById("auditSummary").textContent =
      `${(audit.totalVideoSeconds / 3600).toFixed(2)}h → ${Math.round(duration / 60)}m · ${ratio} ｜ 总 Token ${num(totals.totalTokens)}${Number.isFinite(totals.estimatedHkd) ? ` · ${money(totals.estimatedHkd)}` : ""} ｜ 重试 ${num(totals.retryApiCalls)}次` +
      (totals.currentRunTotalTokens !== totals.totalTokens ? ` ｜ 本次 Token ${num(totals.currentRunTotalTokens)}` : "") +
      (totals.unknownUsageCalls ? ` ｜ ${num(totals.unknownUsageCalls)}次调用未返回用量` : "");
    if (audit.costPricing && Number.isFinite(totals.estimatedHkd)) {
      document.getElementById("auditSummary").textContent +=
        ` ｜ 本次新增 ${money(totals.currentRunEstimatedHkd)}`;
    }
    if (audit.inputOrigin === "legacy_input_replay") {
      document.getElementById("auditSummary").textContent += " ｜ 旧版输入重写，未重新抽取；覆盖率仅针对现存条目";
    }
    const text = (parent, tag, value, cls) => {
      const el = document.createElement(tag);
      el.textContent = value;
      if (cls) el.className = cls;
      parent.appendChild(el);
      return el;
    };
    for (const v of audit.videos) {
      const card = document.createElement("article");
      card.className = "rt-audit-video";
      const link = text(card, "a", v.title || "原视频", "rt-audit-title");
      try {
        const url = new URL(v.url);
        if (url.protocol === "https:") link.href = url.href;
      } catch {}
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      text(card, "p", `${v.channelName || ""} · ${fmtTime(v.durationSeconds)}`, "rt-audit-meta");
      const badges = text(card, "div", "", "rt-audit-badges");
      const mode = {transcript: "字幕 (transcript)", audio: "音频 (audio)", video: "视频 (video)"}[v.modeUsed] || "方式未报告";
      text(badges, "span", mode, `rt-audit-badge${["audio", "video"].includes(v.modeUsed) ? " is-warning" : ""}`);
      if (v.cacheHit) text(badges, "span", "缓存 · 本次零调用", "rt-audit-badge");
      const tier = String(v.serviceTier || "").toLowerCase();
      const downgrade = v.requestedTier === "flex" && tier === "standard";
      const tierClass = downgrade || (tier !== "flex" && tier !== "standard") ? "is-warning" : (tier === "flex" ? "is-flex" : "");
      text(badges, "span", downgrade ? `Flex → Standard · 重试${v.retryCount}次` :
        `${tier === "flex" ? "Flex" : tier === "standard" ? "Standard" : "层级未报告"}${v.retryCount ? ` · 重试${v.retryCount}次` : ""}`,
        `rt-audit-badge${tierClass ? ` ${tierClass}` : ""}`);
      const tokens = v.tokens || {};
      const row = text(card, "p", "", "rt-audit-tokens");
      text(row, "span", `总计 ${num(tokens.total)} ｜ 输入 ${num(tokens.prompt)} · `);
      text(row, "span", `输出 ${num(tokens.output)}`, tokens.output < 800 ? "is-warning" : "");
      text(row, "span", " · ");
      text(row, "span", `思考 ${num(tokens.thoughts)}`, tokens.thoughts > 5000 ? "is-warning" : "");
      if (v.costEstimate) {
        const cost = text(row, "span", ` ｜ ${money(v.costEstimate.estimatedHkd)}`, "rt-audit-cost");
        cost.title = "抽取标价估算，输入按实际层级计价，输出含思考Token；未扣赠金，未返回用量的调用未计入";
        if (v.cacheHit) text(row, "span", " · 本次新增 HK$0.00");
      }
      if (Array.isArray(v.topicNavigation) && v.topicNavigation.length) {
        const nav = text(card, "div", "", "rt-audit-timeline");
        text(nav, "p", "原片议题定位 · 点击时间跳转 YouTube", "rt-audit-nav-title");
        const topics = text(nav, "ul", "", "rt-audit-topics");
        for (const topic of v.topicNavigation) {
          try {
            const url = new URL(v.url);
            if (url.protocol !== "https:" || !["youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"].includes(url.hostname) ||
                !Number.isInteger(topic.seconds) || topic.seconds < 0 || topic.seconds >= v.durationSeconds ||
                typeof topic.topic !== "string" || !topic.topic.trim()) continue;
            url.searchParams.set("t", `${topic.seconds}s`);
            const li = text(topics, "li", "");
            const a = text(li, "a", "", "rt-audit-topic");
            a.href = url.href;
            a.target = "_blank";
            a.rel = "noopener noreferrer";
            text(a, "span", fmtTime(topic.seconds), "rt-audit-topic-time");
            text(a, "span", topic.topic, "rt-audit-topic-label");
          } catch {}
        }
      }
      list.appendChild(card);
    }
    if (audit.costPricing && Number.isFinite(totals.estimatedHkd)) {
      const note = text(list, "p",
        `标价估算（含思考 Token），按 US$1 ≈ HK${audit.costPricing.usdToHkd} 换算，未扣赠金；${totals.unpricedCalls || 0}次调用缺少用量或价格，未计入。`,
        "rt-audit-meta");
      const source = text(note, "a", " 定价来源");
      const pricingSource = typeof audit.costPricing.source === "string" && audit.costPricing.source.startsWith("https://aistudio.google.com/docs/pricing")
        ? audit.costPricing.source : "https://aistudio.google.com/docs/pricing#gemini-helium";
      source.href = pricingSource;
      source.target = "_blank";
      source.rel = "noopener noreferrer";
    }
  }

  function jumpTo(seconds) {
    audio.currentTime = seconds;
    audio.play().catch(() => {});
  }

  async function loadEpisodeDetail(epMeta) {
    epSlot.textContent = epMeta.slotLabel || epMeta.slot;
    epDate.textContent = epMeta.date || "";
    epDuration.textContent = `时长 ${epMeta.durationLabel || "--:--"}`;
    epTitle.textContent = epMeta.title;
    epSummary.textContent = epMeta.summary || "";
    audio.src = epMeta.audioUrl;
    audio.playbackRate = SPEEDS[speedIdx];
    downloadLink.href = epMeta.audioUrl;
    downloadLink.setAttribute("download", `roundtable-${epMeta.episodeId}.mp3`);

    const detailUrl = epMeta.detailPath || `../data/roundtable/episodes/${epMeta.episodeId}.json`;
    const res = await fetch(`${detailUrl}?t=${Date.now()}`);
    if (!res.ok) throw new Error(`Failed to load episode detail: ${res.status}`);
    const detail = await res.json();

    renderExtractionAudit(detail.extractionAudit, detail.durationSeconds || epMeta.durationSeconds || 0);

    // Render chapters
    chapterList.innerHTML = "";
    (detail.chapters || []).forEach((ch) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "rt-chap-pill";
      btn.textContent = `${ch.timeLabel} ${ch.title}`;
      btn.addEventListener("click", () => jumpTo(ch.start));
      chapterList.appendChild(btn);
    });

    // Render dialogue turns
    currentDialogue = detail.dialogue || [];
    activeTurnIdx = -1;
    dialogueList.innerHTML = "";
    currentDialogue.forEach((turn, idx) => {
      const card = document.createElement("article");
      card.className = "rt-turn";
      card.id = `rt-turn-${idx}`;
      card.addEventListener("click", () => jumpTo(turn.start || 0));

      const head = document.createElement("div");
      head.className = "rt-turn-head";

      const spk = document.createElement("span");
      spk.className = `rt-spk-${turn.speaker}`;
      const secSuffix = turn.section ? ` · ${turn.section}` : "";
      spk.textContent = `${SPEAKER_LABELS[turn.speaker] || turn.speaker}${secSuffix}`;

      const tm = document.createElement("span");
      tm.className = "rt-turn-time";
      tm.textContent = fmtTime(turn.start || 0);

      head.appendChild(spk);
      head.appendChild(tm);

      const p = document.createElement("p");
      p.className = "rt-turn-text";
      p.textContent = turn.text;

      card.appendChild(head);
      card.appendChild(p);
      dialogueList.appendChild(card);
    });

    // Render sources
    const srcs = detail.sources || [];
    if (srcs.length > 0) {
      sourcesSection.hidden = false;
      sourcesList.innerHTML = "";
      srcs.forEach((s) => {
        const li = document.createElement("li");
        if (s.url) {
          const a = document.createElement("a");
          a.href = s.url;
          a.target = "_blank";
          a.rel = "noopener";
          a.textContent = s.title || s.url;
          li.appendChild(a);
          if (s.sourceName) {
            li.appendChild(document.createTextNode(` （${s.sourceName}）`));
          }
        } else {
          li.textContent = s.title || String(s);
        }
        sourcesList.appendChild(li);
      });
    } else {
      sourcesSection.hidden = true;
    }
  }

  audio.addEventListener("timeupdate", () => {
    if (!currentDialogue.length) return;
    const t = audio.currentTime;
    for (let i = currentDialogue.length - 1; i >= 0; i--) {
      if (t >= (currentDialogue[i].start || 0)) {
        if (i !== activeTurnIdx) {
          if (activeTurnIdx >= 0) {
            document.getElementById(`rt-turn-${activeTurnIdx}`)?.classList.remove("is-active");
          }
          activeTurnIdx = i;
          const activeEl = document.getElementById(`rt-turn-${i}`);
          if (activeEl) {
            activeEl.classList.add("is-active");
            if (autoScrollToggle.checked && !audio.paused) {
              activeEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
            }
          }
        }
        break;
      }
    }
  });

  speedBtn.addEventListener("click", () => {
    speedIdx = (speedIdx + 1) % SPEEDS.length;
    audio.playbackRate = SPEEDS[speedIdx];
    speedBtn.textContent = `倍速 ${SPEEDS[speedIdx]}x`;
  });

  copyRssBtn.addEventListener("click", async () => {
    const feedUrl = new URL("feed.xml", window.location.href).href;
    try {
      await navigator.clipboard.writeText(feedUrl);
      copyRssBtn.textContent = "已复制 RSS 链接 ✓";
      setTimeout(() => {
        copyRssBtn.textContent = "复制播客 RSS 链接";
      }, 2200);
    } catch {
      window.prompt("复制以下 RSS 链接到播客 App：", feedUrl);
    }
  });

  episodeSelect.addEventListener("change", () => {
    if (!masterIndex) return;
    const chosen = (masterIndex.episodes || []).find((e) => e.episodeId === episodeSelect.value);
    if (chosen) {
      const url = new URL(window.location.href);
      url.searchParams.set("ep", chosen.episodeId);
      window.history.replaceState({}, "", url);
      loadEpisodeDetail(chosen).catch(console.error);
    }
  });

  async function init() {
    try {
      const res = await fetch(`../data/roundtable.json?t=${Date.now()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      masterIndex = await res.json();
      const eps = masterIndex.episodes || [];
      if (!eps.length) {
        epTitle.textContent = "暂无已发布节目";
        return;
      }

      episodeSelect.innerHTML = "";
      eps.forEach((ep) => {
        const opt = document.createElement("option");
        opt.value = ep.episodeId;
        opt.textContent = `${ep.date} ${ep.slotLabel}｜${ep.title.slice(0, 26)}`;
        episodeSelect.appendChild(opt);
      });

      const requestedId = new URLSearchParams(window.location.search).get("ep");
      const initial = eps.find((e) => e.episodeId === requestedId) || eps[0];
      episodeSelect.value = initial.episodeId;
      await loadEpisodeDetail(initial);
    } catch (err) {
      epTitle.textContent = "读取节目单失败，请稍后刷新";
      console.error(err);
    }
  }

  init();
})();

