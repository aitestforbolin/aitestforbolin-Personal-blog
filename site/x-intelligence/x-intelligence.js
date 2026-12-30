(function () {
  "use strict";

  const root = document.querySelector("[data-x-intelligence-page]");
  if (!root) return;

  const DATA_URL = "../data/x-intelligence.json";
  const RAW_URL = "https://raw.githubusercontent.com/aitestforbolin/aitestforbolin-Personal-blog/main/data/x-intelligence.json";
  const ARCHIVE_BASE_URL = "../data/x-intelligence/archive/";
  const RAW_ARCHIVE_BASE_URL = "https://raw.githubusercontent.com/aitestforbolin/aitestforbolin-Personal-blog/main/data/x-intelligence/archive/";

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function fetchJson(value) {
    const url = new URL(value, window.location.href);
    url.searchParams.set("_", String(Date.now()));
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    return await response.json();
  }

  async function loadFrom(values) {
    let lastError = null;
    for (const value of values) {
      try {
        return await fetchJson(value);
      } catch (error) {
        lastError = error;
      }
    }
    throw lastError || new Error("No data");
  }

  function loadLatest() {
    return loadFrom([DATA_URL, RAW_URL]);
  }

  function loadArchive(date) {
    const filename = encodeURIComponent(date) + ".json";
    return loadFrom([ARCHIVE_BASE_URL + filename, RAW_ARCHIVE_BASE_URL + filename]);
  }

  function formatDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "等待首次生成";
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false
    }).format(date);
  }

  function links(urls) {
    if (!Array.isArray(urls) || !urls.length) return "";
    return '<div class="x-topic-sources">' + urls.slice(0, 8).map(function (url, index) {
      return '<a href="' + escapeHtml(url) + '" target="_blank" rel="noreferrer">原帖 ' + (index + 1) + ' ↗</a>';
    }).join("") + '</div>';
  }

  const CATEGORY_LABELS = {
    crypto: { name: "币圈 / Web3", eyebrow: "Crypto" },
    ai: { name: "AI / 科技", eyebrow: "AI & Tech" },
    macro: { name: "宏观 / 美股", eyebrow: "Macro & US Stocks" },
    other: { name: "其他值得看", eyebrow: "Other" }
  };

  // 旧版（schemaVersion 1）存档没有 categories，将 topics / watchlist 转成同样的阅读结构。
  function normalizeCategories(payload) {
    if (Array.isArray(payload.categories)) return payload.categories;
    const toItem = function (item) {
      return { title: item.title || item.signal || "", summary: item.summary || item.reason || "", sourceUrls: item.sourceUrls };
    };
    const legacy = [];
    if (Array.isArray(payload.topics) && payload.topics.length) {
      legacy.push({ id: "legacy-topics", name: "主要话题", eyebrow: "Topics (旧版)", items: payload.topics.map(toItem) });
    }
    if (Array.isArray(payload.watchlist) && payload.watchlist.length) {
      legacy.push({ id: "legacy-watch", name: "继续观察", eyebrow: "Watchlist (旧版)", items: payload.watchlist.map(toItem) });
    }
    return legacy;
  }

  function countItems(categories) {
    return categories.reduce(function (sum, category) {
      return sum + (Array.isArray(category.items) ? category.items.length : 0);
    }, 0);
  }

  function renderActions(items, isLegacy) {
    const node = root.querySelector("[data-x-actions]");
    if (!Array.isArray(items) || !items.length) {
      node.innerHTML = '<p class="x-empty">' + (isLegacy ? "旧版存档没有单独整理可参与机会。" : "今天列表里没有发现可参与的机会。") + '</p>';
      return;
    }
    node.innerHTML = items.map(function (item) {
      return '<article class="x-action-card">' +
        '<div class="x-action-head">' +
          '<span class="x-action-type">' + escapeHtml(item.type || "机会") + '</span>' +
          '<h3>' + escapeHtml(item.title || item.project || "") + '</h3>' +
        '</div>' +
        (item.detail ? '<p>' + escapeHtml(item.detail) + '</p>' : '') +
        (item.deadline ? '<p class="x-action-deadline">⏰ ' + escapeHtml(item.deadline) + '</p>' : '') +
        links(item.sourceUrls) +
      '</article>';
    }).join("");
  }

  function renderCategories(categories) {
    const node = root.querySelector("[data-x-categories]");
    const visible = categories.filter(function (category) {
      if (category.id === "other") {
        return Array.isArray(category.items) && category.items.length > 0;
      }
      return true;
    });
    node.innerHTML = visible.map(function (category, index) {
      const label = CATEGORY_LABELS[category.id] || {};
      const items = Array.isArray(category.items) ? category.items : [];
      const titleId = "x-category-" + escapeHtml(category.id || String(index));
      const body = items.length
        ? '<ol class="x-item-list">' + items.map(function (item) {
            return '<li class="x-item">' +
              '<h3>' + escapeHtml(item.title || "") + '</h3>' +
              (item.summary ? '<p>' + escapeHtml(item.summary) + '</p>' : '') +
              links(item.sourceUrls) +
            '</li>';
          }).join("") + '</ol>'
        : '<p class="x-empty">今天这一类没有值得整理的内容。</p>';
      return '<section class="x-intelligence-section" aria-labelledby="' + titleId + '">' +
        '<div class="x-section-number" aria-hidden="true">' + String(index + 2).padStart(2, "0") + '</div>' +
        '<div class="x-section-body">' +
          '<p class="eyebrow">' + escapeHtml(category.eyebrow || label.eyebrow || "") + '</p>' +
          '<h2 id="' + titleId + '">' + escapeHtml(category.name || label.name || "") +
            ' <span class="x-category-count">' + items.length + '</span></h2>' +
          body +
        '</div>' +
      '</section>';
    }).join("");
  }

  const archiveInput = root.querySelector("[data-x-archive-date]");
  const archiveStatus = root.querySelector("[data-x-archive-status]");

  function renderPayload(payload) {
    const categories = normalizeCategories(payload || {});
    const isLegacy = !Array.isArray(payload.categories);
    const actions = Array.isArray(payload.actionItems) ? payload.actionItems : [];
    root.querySelector("[data-x-date]").textContent = formatDate(payload.generatedAt);
    root.querySelector("[data-x-stats]").textContent = payload.status === "success"
      ? "扫描 " + Number(payload.sourcePostCount || 0) + " 条帖子 · " + countItems(categories) + " 条整理" +
        (isLegacy ? "" : " · " + actions.length + " 个机会")
      : "等待 ChatGPT Brief";
    root.querySelector("[data-x-overview]").textContent = payload.overview || "X Intelligence 尚未首次生成。";
    renderActions(actions, isLegacy);
    renderCategories(categories);
    if (archiveInput && !archiveInput.value && payload.reportDate) archiveInput.value = payload.reportDate;
  }

  async function showLatest() {
    const payload = await loadLatest();
    renderPayload(payload);
    if (archiveStatus) archiveStatus.textContent = "当前显示最新一期";
  }

  root.querySelector("[data-x-load-date]")?.addEventListener("click", async function () {
    const date = archiveInput?.value;
    if (!date) return;
    if (archiveStatus) archiveStatus.textContent = "正在读取 " + date + "…";
    try {
      const payload = await loadArchive(date);
      renderPayload(payload);
      if (archiveStatus) archiveStatus.textContent = "已载入 " + date + " 存档";
    } catch (error) {
      console.error(error);
      if (archiveStatus) archiveStatus.textContent = date + " 没有可读取的存档";
    }
  });

  root.querySelector("[data-x-latest]")?.addEventListener("click", function () {
    showLatest().catch(function (error) {
      console.error(error);
      if (archiveStatus) archiveStatus.textContent = "最新一期暂时无法载入";
    });
  });

  showLatest().catch(function (error) {
    console.error(error);
    root.querySelector("[data-x-date]").textContent = "数据暂时无法载入";
    root.querySelector("[data-x-stats]").textContent = "";
    root.querySelector("[data-x-overview]").textContent = "X Intelligence 暂时无法载入。";
    renderActions([], false);
    renderCategories([]);
    if (archiveStatus) archiveStatus.textContent = "最新一期暂时无法载入";
  });
})();
