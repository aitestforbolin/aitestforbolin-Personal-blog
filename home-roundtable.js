(() => {
  const bar = document.getElementById("homeRoundtableBar");
  if (!bar) return;

  const playBtn = document.getElementById("homeRtPlayBtn");
  const titleEl = document.getElementById("homeRtTitle");
  const metaEl = document.getElementById("homeRtMeta");
  const timeEl = document.getElementById("homeRtTime");
  const audio = document.getElementById("homeRtAudio");

  function fmt(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }

  let totalLabel = "--:--";

  playBtn.addEventListener("click", () => {
    if (!audio.src) return;
    if (audio.paused) {
      playBtn.textContent = "⏳ 加载中…";
      audio.play().catch(() => {
        playBtn.textContent = "▶ 重试播放";
      });
    } else {
      audio.pause();
    }
  });

  audio.addEventListener("waiting", () => {
    playBtn.textContent = "⏳ 缓冲中…";
  });

  audio.addEventListener("playing", () => {
    playBtn.textContent = "⏸ 暂停收听";
  });

  audio.addEventListener("pause", () => {
    playBtn.textContent = "▶ 继续收听";
  });

  audio.addEventListener("error", () => {
    playBtn.textContent = "⚠ 音频加载失败";
  });

  audio.addEventListener("timeupdate", () => {
    timeEl.textContent = `${fmt(audio.currentTime)} / ${totalLabel}`;
  });

  fetch(`data/roundtable.json?t=${Date.now()}`)
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      const ep = data && Array.isArray(data.episodes) ? data.episodes[0] : null;
      if (!ep) return;
      totalLabel = ep.durationLabel || "--:--";
      metaEl.textContent = `三人圆桌 · ${ep.date} ${ep.slotLabel || ""}`;
      titleEl.textContent = ep.title;
      timeEl.textContent = `00:00 / ${totalLabel}`;
      audio.preload = "metadata";
      audio.src = ep.audioUrl;
      bar.hidden = false;
    })
    .catch(() => {});
})();
