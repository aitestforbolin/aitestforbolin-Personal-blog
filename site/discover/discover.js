(() => {
  const DATA_URL = "../data/youtube-discovery.json";
  const SEEN_KEY = "bolin_yt_seen_v2";
  const SKIPPED_KEY = "bolin_yt_skipped_v1";
  const MUTED_KEY = "bolin_yt_muted_channels_v1";
  const COUNT = 6;

  const SOURCE_LABELS = {
    TDF: "TDF 纪录片",
    CRAFTSMANSHIP: "Craftsmanship",
    FRONTLINE: "FRONTLINE",
    ARTE: "ARTE 纪录片",
    NFB: "NFB 电影局",
    AEON: "Aeon 短片",
    WITNESS: "半岛 Witness",
    NHK: "NHK 风物",
    DW: "DW 纪录片",
    CNA: "CNA Insider",
    INSIDER_FOOD: "Regional Eats",
    STILL_STANDING: "Still Standing",
    TKSST: "TKSST 精选",
  };

  const deckEl = document.getElementById("cardDeck");
  const rerollBtn = document.getElementById("rerollBtn");
  const resetBtn = document.getElementById("resetBtn");
  const unmuteBtn = document.getElementById("unmuteBtn");

  function loadSet(key) {
    try {
      const arr = JSON.parse(localStorage.getItem(key) || "[]");
      return new Set(Array.isArray(arr) ? arr : []);
    } catch (_) {
      return new Set();
    }
  }

  function saveSet(key, set) {
    try {
      localStorage.setItem(key, JSON.stringify([...set]));
    } catch (_) {}
  }

  function formatDuration(sec) {
    if (typeof sec !== "number" || sec <= 0) return "";
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    if (h > 0) {
      return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
    }
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function shuffle(arr) {
    const copy = arr.slice();
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  }

  function pickBatch(videos, seen, skipped, muted, excludeIds, count = COUNT) {
    const allowed = videos.filter((v) => !muted.has(v.channel));
    const base = allowed.length ? allowed : videos;

    let pool = base.filter((v) => !seen.has(v.id) && !skipped.has(v.id) && !excludeIds.has(v.id));
    if (pool.length < count) {
      // Once the unskipped pool is exhausted, reset skipped cards for a fresh cycle.
      skipped.clear();
      saveSet(SKIPPED_KEY, skipped);
      pool = base.filter((v) => !seen.has(v.id) && !excludeIds.has(v.id));
    }
    if (pool.length < count) pool = base.filter((v) => !seen.has(v.id));
    if (!pool.length) pool = base.slice();

    const shuffled = shuffle(pool);
    const picked = [];
    const usedChannels = new Set();
    const usedSources = new Set();

    // First pass: maximize both source and channel diversity on each screen.
    for (const v of shuffled) {
      if (picked.length >= count) break;
      if (usedChannels.has(v.channel) || usedSources.has(v.source)) continue;
      picked.push(v);
      usedChannels.add(v.channel);
      usedSources.add(v.source);
    }
    // Second pass: allow repeated source if needed, still avoid duplicate channels.
    for (const v of shuffled) {
      if (picked.length >= count) break;
      if (picked.includes(v) || usedChannels.has(v.channel)) continue;
      picked.push(v);
      usedChannels.add(v.channel);
    }
    // Fallback: fill any remaining slots.
    for (const v of shuffled) {
      if (picked.length >= count) break;
      if (!picked.includes(v)) picked.push(v);
    }
    return picked;
  }

  function syncButtons(seen, muted) {
    resetBtn.hidden = seen.size === 0;
    if (muted.size > 0) {
      unmuteBtn.hidden = false;
      unmuteBtn.textContent = `重置已屏蔽频道（${muted.size}）`;
    } else {
      unmuteBtn.hidden = true;
    }
  }

  function formatSourceLabel(v) {
    if (v.source === "HN" && typeof v.hnPoints === "number" && v.hnPoints > 0) {
      return `HN ${v.hnPoints}赞`;
    }
    return SOURCE_LABELS[v.source] || v.source || "";
  }

  function render(batch, state) {
    deckEl.innerHTML = "";
    batch.forEach((v, idx) => {
      const card = document.createElement("article");
      card.className = "card";

      const link = document.createElement("a");
      link.className = "card-link";
      link.href = `https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}`;
      link.target = "_blank";
      link.rel = "noopener noreferrer";

      const dur = formatDuration(v.durationSec);
      link.innerHTML = `
        <div class="thumb-wrap">
          <img src="${v.thumbnail}" alt="" loading="lazy" referrerpolicy="no-referrer" />
          ${dur ? `<span class="duration-badge">${dur}</span>` : ""}
        </div>
        <div class="card-body">
          <div class="card-title"></div>
          <div class="card-summary"></div>
          <div class="card-meta"></div>
        </div>
      `;

      const displayTitle = (v.titleZh || v.title || "").trim();
      const summaryEl = link.querySelector(".card-summary");
      const summary = (v.summaryZh || "").trim();
      link.querySelector(".card-title").textContent = displayTitle;
      if (summary) {
        summaryEl.textContent = summary;
      } else {
        summaryEl.remove();
      }

      const metaParts = [v.channel];
      const sourceLabel = formatSourceLabel(v);
      if (sourceLabel && !v.channel.toLowerCase().includes(sourceLabel.toLowerCase())) {
        metaParts.push(sourceLabel);
      }
      link.querySelector(".card-meta").textContent = metaParts.join(" · ");

      link.addEventListener("click", () => {
        state.seen.add(v.id);
        state.skipped.delete(v.id);
        saveSet(SEEN_KEY, state.seen);
        saveSet(SKIPPED_KEY, state.skipped);
        card.classList.add("card--clicked");
        syncButtons(state.seen, state.muted);
      });

      const muteBtn = document.createElement("button");
      muteBtn.type = "button";
      muteBtn.className = "mute-btn";
      muteBtn.title = `屏蔽频道：${v.channel}`;
      muteBtn.setAttribute("aria-label", `屏蔽频道 ${v.channel}`);
      muteBtn.textContent = "×";
      muteBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        state.muted.add(v.channel);
        saveSet(MUTED_KEY, state.muted);

        const exclude = new Set(state.current.map((item) => item.id));
        const usedChannels = new Set(
          state.current.filter((_, i) => i !== idx).map((item) => item.channel)
        );
        const candidates = state.videos.filter(
          (item) =>
            !state.muted.has(item.channel) &&
            !state.seen.has(item.id) &&
            !state.skipped.has(item.id) &&
            !exclude.has(item.id) &&
            !usedChannels.has(item.channel)
        );
        const replacement =
          (candidates.length
            ? shuffle(candidates)[0]
            : pickBatch(state.videos, state.seen, state.skipped, state.muted, exclude, 1)[0]) || null;

        if (replacement) {
          state.current[idx] = replacement;
        } else {
          state.current.splice(idx, 1);
        }
        syncButtons(state.seen, state.muted);
        render(state.current, state);
      });

      card.appendChild(link);
      card.appendChild(muteBtn);
      deckEl.appendChild(card);
    });
  }

  async function init() {
    let videos = [];
    try {
      const resp = await fetch(`${DATA_URL}?t=${Date.now()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      videos = (await resp.json()).videos || [];
    } catch (err) {
      deckEl.innerHTML = `<p class="status-msg">加载失败（${err.message}）</p>`;
      return;
    }

    const state = {
      videos,
      seen: loadSet(SEEN_KEY),
      skipped: loadSet(SKIPPED_KEY),
      muted: loadSet(MUTED_KEY),
      current: [],
    };
    state.current = pickBatch(state.videos, state.seen, state.skipped, state.muted, new Set());
    render(state.current, state);
    rerollBtn.hidden = false;
    syncButtons(state.seen, state.muted);

    rerollBtn.addEventListener("click", () => {
      // Mark unclicked cards from the current screen as skipped so they don't bounce back immediately.
      for (const item of state.current) {
        if (!state.seen.has(item.id)) {
          state.skipped.add(item.id);
        }
      }
      saveSet(SKIPPED_KEY, state.skipped);
      state.current = pickBatch(
        state.videos,
        state.seen,
        state.skipped,
        state.muted,
        new Set(state.current.map((v) => v.id))
      );
      render(state.current, state);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    resetBtn.addEventListener("click", () => {
      state.seen.clear();
      state.skipped.clear();
      saveSet(SEEN_KEY, state.seen);
      saveSet(SKIPPED_KEY, state.skipped);
      syncButtons(state.seen, state.muted);
      state.current = pickBatch(state.videos, state.seen, state.skipped, state.muted, new Set());
      render(state.current, state);
    });

    unmuteBtn.addEventListener("click", () => {
      state.muted.clear();
      saveSet(MUTED_KEY, state.muted);
      syncButtons(state.seen, state.muted);
      state.current = pickBatch(state.videos, state.seen, state.skipped, state.muted, new Set());
      render(state.current, state);
    });
  }

  init();
})();
