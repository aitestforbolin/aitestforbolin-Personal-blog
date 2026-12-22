(() => {
  const DATA_URL = "../data/youtube-discovery.json";
  const STORAGE_KEY = "bolin_yt_discover_v1";
  const HAND_SIZE = 4;
  const MAX_REROLLS_PER_DAY = 2;
  const DAY_MS = 86400 * 1000;
  const CLICK_COOLDOWN_DAYS = 180;
  const SHOWN_COOLDOWN_DAYS = 30;
  const CHANNEL_COOLDOWN_DAYS = 3;

  const deckEl = document.getElementById("cardDeck");
  const rerollBtn = document.getElementById("rerollBtn");
  const poolMetaEl = document.getElementById("poolMeta");
  const dateLabelEl = document.getElementById("dateLabel");
  const resetBtn = document.getElementById("resetBtn");

  function todayKey() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        return {
          clicked: parsed.clicked || {},
          shown: parsed.shown || {},
          channelShown: parsed.channelShown || {},
          daily: parsed.daily || null,
        };
      }
    } catch (_) {}
    return { clicked: {}, shown: {}, channelShown: {}, daily: null };
  }

  function saveState(state) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (_) {}
  }

  function formatDuration(sec) {
    if (typeof sec !== "number" || !Number.isFinite(sec) || sec <= 0) return "";
    const mins = Math.floor(sec / 60);
    const rem = sec % 60;
    return `${mins}:${String(rem).padStart(2, "0")}`;
  }

  function shuffle(arr) {
    const copy = arr.slice();
    for (let i = copy.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [copy[i], copy[j]] = [copy[j], copy[i]];
    }
    return copy;
  }

  function dealHand(videos, state, excludeIds = new Set()) {
    const now = Date.now();
    const isClicked = (v) => {
      const ts = state.clicked[v.id];
      return ts && now - ts < CLICK_COOLDOWN_DAYS * DAY_MS;
    };
    const isRecentlyShown = (v) => {
      const ts = state.shown[v.id];
      return ts && now - ts < SHOWN_COOLDOWN_DAYS * DAY_MS;
    };
    const isChannelCooling = (v) => {
      const ts = state.channelShown[v.channelId || v.channel];
      return ts && now - ts < CHANNEL_COOLDOWN_DAYS * DAY_MS;
    };

    const chosen = [];
    const chosenIds = new Set(excludeIds);
    const chosenChannels = new Set();
    const chosenCats = new Set();

    function pickOne(predicate, relaxLevel) {
      const pool = shuffle(videos).filter((v) => {
        if (chosenIds.has(v.id)) return false;
        if (!predicate(v)) return false;
        if (isClicked(v)) return false;
        if (relaxLevel < 3 && isRecentlyShown(v)) return false;
        if (relaxLevel < 2 && chosenChannels.has(v.channelId || v.channel)) return false;
        if (relaxLevel < 1 && isChannelCooling(v)) return false;
        if (relaxLevel < 2 && !v.isWindow && chosenCats.has(v.category)) return false;
        return true;
      });
      return pool[0] || null;
    }

    function addCard(predicate) {
      for (let relax = 0; relax <= 3; relax++) {
        const hit = pickOne(predicate, relax);
        if (hit) {
          chosen.push(hit);
          chosenIds.add(hit.id);
          chosenChannels.add(hit.channelId || hit.channel);
          chosenCats.add(hit.category);
          return;
        }
      }
    }

    // Slot 1: Reliable entertainment, prefer crisp 4–10 min if durations are known
    const hasShort = videos.some(
      (v) => !v.isWindow && typeof v.durationSec === "number" && v.durationSec <= 600 && !isClicked(v)
    );
    if (hasShort) {
      addCard((v) => !v.isWindow && typeof v.durationSec === "number" && v.durationSec <= 600);
    } else {
      addCard((v) => !v.isWindow);
    }

    // Slots 2 & 3: Reliable entertainment from distinct experience categories
    addCard((v) => !v.isWindow);
    addCard((v) => !v.isWindow);

    // Slot 4: Discovery window (Omeleto / Short of the Week / cross-creator)
    addCard((v) => Boolean(v.isWindow));

    // Backfill up to HAND_SIZE if any slot couldn't match
    while (chosen.length < HAND_SIZE) {
      const before = chosen.length;
      addCard(() => true);
      if (chosen.length === before) break;
    }

    const markTs = Date.now();
    for (const v of chosen) {
      state.shown[v.id] = markTs;
      state.channelShown[v.channelId || v.channel] = markTs;
    }
    return chosen;
  }

  function renderDeck(hand, catMap, state) {
    deckEl.innerHTML = "";
    if (!hand.length) {
      deckEl.innerHTML = '<p class="status-msg">暂无可展示的视频，请稍后再试。</p>';
      return;
    }

    hand.forEach((v, idx) => {
      const a = document.createElement("a");
      a.className = "card";
      if (idx === 0) a.classList.add("card--featured");
      if (v.isWindow) a.classList.add("card--window");
      if (state.clicked[v.id]) a.classList.add("card--clicked");
      a.href = v.url || `https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}`;
      a.target = "_blank";
      a.rel = "noopener noreferrer";

      const cat = catMap.get(v.category);
      const catText = cat ? `${cat.emoji} ${cat.label}` : v.category;
      const durText = formatDuration(v.durationSec);

      a.innerHTML = `
        <div class="thumb-wrap">
          <img src="${v.thumbnail}" alt="" loading="${idx === 0 ? "eager" : "lazy"}" referrerpolicy="no-referrer" />
          ${v.isWindow ? '<span class="window-badge">✨ 意外发现窗</span>' : ""}
          ${durText ? `<span class="duration-badge">${durText}</span>` : ""}
        </div>
        <div class="card-body">
          <div class="card-title"></div>
          <div class="card-meta">
            <span class="channel-name"></span>
            <span class="cat-pill"></span>
          </div>
        </div>
      `;

      a.querySelector(".card-title").textContent = v.title;
      a.querySelector(".channel-name").textContent = v.channel;
      a.querySelector(".cat-pill").textContent = catText;

      a.addEventListener("click", () => {
        state.clicked[v.id] = Date.now();
        saveState(state);
        a.classList.add("card--clicked");
      });

      deckEl.appendChild(a);
    });
  }

  function updateRerollButton(rerollsUsed) {
    const left = Math.max(0, MAX_REROLLS_PER_DAY - rerollsUsed);
    rerollBtn.hidden = false;
    if (left > 0) {
      rerollBtn.disabled = false;
      rerollBtn.textContent = `换一批 · 今日剩余 ${left} 次`;
    } else {
      rerollBtn.disabled = true;
      rerollBtn.textContent = "今日牌已发完 · 明天见";
    }
  }

  async function init() {
    const today = todayKey();
    dateLabelEl.textContent = `TONIGHT · ${today}`;

    let payload;
    try {
      const resp = await fetch(`${DATA_URL}?t=${today}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      payload = await resp.json();
    } catch (err) {
      deckEl.innerHTML = `<p class="status-msg">加载视频池失败（${err.message}）。</p>`;
      return;
    }

    const videos = payload.videos || [];
    const byId = new Map(videos.map((v) => [v.id, v]));
    const catMap = new Map((payload.categories || []).map((c) => [c.id, c]));
    const state = loadState();

    let hand = [];
    if (state.daily && state.daily.date === today && Array.isArray(state.daily.ids)) {
      hand = state.daily.ids.map((id) => byId.get(id)).filter(Boolean);
    }
    if (!hand.length) {
      hand = dealHand(videos, state);
      state.daily = { date: today, ids: hand.map((v) => v.id), rerolls: 0 };
      saveState(state);
    }

    renderDeck(hand, catMap, state);
    updateRerollButton(state.daily.rerolls || 0);

    const updated = (payload.updatedAt || "").slice(0, 10);
    poolMetaEl.textContent = `库存 ${videos.length} 条 · 更新于 ${updated || "刚刚"}`;

    rerollBtn.addEventListener("click", () => {
      const used = state.daily?.rerolls || 0;
      if (used >= MAX_REROLLS_PER_DAY) return;
      const exclude = new Set(state.daily?.ids || []);
      const nextHand = dealHand(videos, state, exclude);
      state.daily = {
        date: today,
        ids: nextHand.map((v) => v.id),
        rerolls: used + 1,
      };
      saveState(state);
      renderDeck(nextHand, catMap, state);
      updateRerollButton(state.daily.rerolls);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    resetBtn.addEventListener("click", () => {
      localStorage.removeItem(STORAGE_KEY);
      window.location.reload();
    });
  }

  init();
})();
