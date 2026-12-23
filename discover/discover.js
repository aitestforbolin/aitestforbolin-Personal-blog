(() => {
  const DATA_URL = "../data/youtube-discovery.json";
  const SEEN_KEY = "bolin_yt_seen_v2";
  const COUNT = 4;

  const deckEl = document.getElementById("cardDeck");
  const rerollBtn = document.getElementById("rerollBtn");
  const resetBtn = document.getElementById("resetBtn");

  function loadSeen() {
    try {
      const arr = JSON.parse(localStorage.getItem(SEEN_KEY) || "[]");
      return new Set(Array.isArray(arr) ? arr : []);
    } catch (_) {
      return new Set();
    }
  }

  function saveSeen(seen) {
    try {
      localStorage.setItem(SEEN_KEY, JSON.stringify([...seen]));
    } catch (_) {}
  }

  function formatDuration(sec) {
    if (typeof sec !== "number" || sec <= 0) return "";
    return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
  }

  function pickBatch(videos, seen, excludeIds) {
    let pool = videos.filter((v) => !seen.has(v.id) && !excludeIds.has(v.id));
    if (pool.length < COUNT) pool = videos.filter((v) => !seen.has(v.id));
    if (!pool.length) pool = videos.slice();

    // Fisher-Yates shuffle
    for (let i = pool.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [pool[i], pool[j]] = [pool[j], pool[i]];
    }

    const picked = [];
    const usedChannels = new Set();
    for (const v of pool) {
      if (picked.length >= COUNT) break;
      if (usedChannels.has(v.channel)) continue;
      picked.push(v);
      usedChannels.add(v.channel);
    }
    for (const v of pool) {
      if (picked.length >= COUNT) break;
      if (!picked.includes(v)) picked.push(v);
    }
    return picked;
  }

  function render(batch, seen) {
    deckEl.innerHTML = "";
    batch.forEach((v) => {
      const a = document.createElement("a");
      a.className = "card";
      a.href = `https://www.youtube.com/watch?v=${encodeURIComponent(v.id)}`;
      a.target = "_blank";
      a.rel = "noopener noreferrer";

      const dur = formatDuration(v.durationSec);
      a.innerHTML = `
        <div class="thumb-wrap">
          <img src="${v.thumbnail}" alt="" loading="lazy" referrerpolicy="no-referrer" />
          ${dur ? `<span class="duration-badge">${dur}</span>` : ""}
        </div>
        <div class="card-body">
          <div class="card-title"></div>
          <div class="channel-name"></div>
        </div>
      `;
      a.querySelector(".card-title").textContent = v.title;
      a.querySelector(".channel-name").textContent = v.channel;

      a.addEventListener("click", () => {
        seen.add(v.id);
        saveSeen(seen);
        a.classList.add("card--clicked");
        resetBtn.hidden = false;
      });
      deckEl.appendChild(a);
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

    const seen = loadSeen();
    let current = pickBatch(videos, seen, new Set());
    render(current, seen);
    rerollBtn.hidden = false;
    resetBtn.hidden = seen.size === 0;

    rerollBtn.addEventListener("click", () => {
      current = pickBatch(videos, seen, new Set(current.map((v) => v.id)));
      render(current, seen);
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    resetBtn.addEventListener("click", () => {
      seen.clear();
      saveSeen(seen);
      resetBtn.hidden = true;
      current = pickBatch(videos, seen, new Set());
      render(current, seen);
    });
  }

  init();
})();
