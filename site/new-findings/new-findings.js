(() => {
  const target = document.querySelector("[data-new-findings]");
  const script = document.currentScript;
  if (!target || !script) return;

  const itemsContainer = target.querySelector("[data-nf-items]");
  const status = target.querySelector("[data-nf-status]");
  const dataUrl = new URL("../data/new-findings.json", script.src);
  const indexUrl = new URL("../data/new-findings/index.json", script.src);
  const archiveBaseUrl = new URL("../data/new-findings/", script.src);
  const readerUrl = new URL("./", script.src);

  function make(tag, value = "", style = "") {
    const el = document.createElement(tag);
    if (value) el.textContent = value;
    if (style) el.className = style;
    return el;
  }

  function link(text, href, style = "", external = false) {
    const el = make("a", text, style);
    el.href = href;
    if (external) {
      el.target = "_blank";
      el.rel = "noopener noreferrer";
    }
    return el;
  }

  function editionHref(id, itemId) {
    const url = new URL(readerUrl);
    url.searchParams.set("edition", id);
    if (itemId) url.hash = "finding-" + itemId;
    return url.href;
  }

  function safeUrl(value) {
    try {
      const url = new URL(value);
      return ["https:", "http:"].includes(url.protocol) ? url.href : null;
    } catch {
      return null;
    }
  }

  function estimateMinutes(item) {
    if (Number.isInteger(item.reading_minutes) && item.reading_minutes > 0) {
      return item.reading_minutes;
    }
    const parts = [item.title, item.summary];
    (item.sections || []).forEach(sec => {
      parts.push(sec.heading || "");
      (sec.paragraphs || []).forEach(p => parts.push(p));
    });
    (item.caveats || []).forEach(c => parts.push(c));
    (item.next_step || []).forEach(s => parts.push(s));
    const chars = parts.join("").replace(/\s+/g, "").length;
    return Math.max(1, Math.round(chars / 350));
  }

  function renderEssay(edition, item, { linkTitle = false } = {}) {
    const article = make("article", "", "nf-essay");
    article.id = "finding-" + item.id;

    // Kicker row: category tag · evidence · reading time
    const kicker = make("div", "", "nf-kicker-row");
    kicker.append(make("span", item.category, "nf-tag"));
    if (item.evidence) {
      kicker.append(make("span", "·", "nf-kicker-sep"));
      kicker.append(make("span", item.evidence, "nf-kicker-note"));
    }
    const minutes = estimateMinutes(item);
    kicker.append(make("span", "·", "nf-kicker-sep"));
    kicker.append(make("span", `预计阅读 ${minutes} 分钟`, "nf-kicker-note"));
    article.append(kicker);

    // Title
    const titleTag = linkTitle ? "h3" : "h2";
    const heading = make(titleTag, "", "nf-essay-title");
    if (linkTitle) {
      heading.append(link(item.title, editionHref(edition.id, item.id)));
    } else {
      heading.textContent = item.title;
    }
    article.append(heading);

    // Deck / summary
    article.append(make("p", item.summary, "nf-deck"));

    // Body: structured sections
    const body = make("div", "", "nf-body");
    if (Array.isArray(item.sections) && item.sections.length) {
      item.sections.forEach(sec => {
        const block = make("section", "", "nf-section");
        if (sec.heading) block.append(make("h4", sec.heading));
        (sec.paragraphs || []).forEach(text => block.append(make("p", text)));
        body.append(block);
      });
    }
    if (body.childElementCount) article.append(body);

    // Callouts: caveats & 10-min minimal verification
    const hasCaveats = Array.isArray(item.caveats) && item.caveats.length > 0;
    const hasNext = Array.isArray(item.next_step) && item.next_step.length > 0;
    if (hasCaveats || hasNext) {
      const callouts = make("div", "", "nf-callouts");
      if (!(hasCaveats && hasNext)) callouts.classList.add("nf-callouts--single");

      if (hasCaveats) {
        const box = make("aside", "", "nf-box nf-box--caveat");
        box.append(make("p", "冷静泼冷水 · 适用边界", "nf-box-title"));
        const ul = make("ul");
        item.caveats.forEach(line => ul.append(make("li", line)));
        box.append(ul);
        callouts.append(box);
      }

      if (hasNext) {
        const box = make("aside", "", "nf-box nf-box--action");
        box.append(make("p", "10 分钟最小验证", "nf-box-title"));
        const ol = make("ol");
        item.next_step.forEach(step => ol.append(make("li", step)));
        box.append(ol);
        callouts.append(box);
      }

      article.append(callouts);
    }

    // Verified primary sources
    const validSources = (item.sources || [])
      .map(src => ({ title: src.title, url: safeUrl(src.url) }))
      .filter(src => src.title && src.url);

    if (validSources.length) {
      const wrap = make("div", "", "nf-sources-wrap");
      wrap.append(make("p", "一手核实来源", "nf-sources-label"));
      const ul = make("ul", "", "nf-source-list");
      validSources.forEach(src => {
        const li = make("li");
        li.append(link(src.title, src.url, "", true));
        ul.append(li);
      });
      wrap.append(ul);
      article.append(wrap);
    }

    return article;
  }

  async function fetchJson(url) {
    const res = await fetch(url, { cache: "no-cache" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function buildIndexFromAll(editions) {
    return editions.map(ed => {
      const lead = ed.items[0] || {};
      return {
        id: ed.id,
        date: ed.date,
        slug: lead.id || "",
        category: lead.category || "",
        title: lead.title || ed.id,
        summary: lead.summary || "",
        evidence: lead.evidence || "",
        reading_minutes: lead.reading_minutes || null,
        path: null,
      };
    });
  }

  async function loadArchiveState() {
    try {
      const indexData = await fetchJson(indexUrl);
      if (Array.isArray(indexData.editions) && indexData.editions.length) {
        return { index: indexData.editions, allEditions: null };
      }
    } catch {
      // Fallback to single data/new-findings.json below
    }
    const bundle = await fetchJson(dataUrl);
    const editions = Array.isArray(bundle.editions) ? bundle.editions : [];
    return { index: buildIndexFromAll(editions), allEditions: editions };
  }

  async function loadEditionByMeta(meta, allEditions) {
    if (!meta) return null;
    if (allEditions) {
      return allEditions.find(entry => entry.id === meta.id) || null;
    }
    if (meta.path) {
      try {
        return await fetchJson(new URL(meta.path, archiveBaseUrl));
      } catch {
        // Fallback to monolithic bundle
      }
    }
    const bundle = await fetchJson(dataUrl);
    return (bundle.editions || []).find(entry => entry.id === meta.id) || null;
  }

  function renderHomeSummary(edition, item) {
    const card = make("article", "", "nf-summary");
    card.id = "finding-" + item.id;
    const href = editionHref(edition.id, item.id);

    const kicker = make("div", "", "nf-kicker-row");
    kicker.append(make("span", item.category, "nf-tag"));
    if (item.evidence) {
      kicker.append(make("span", "·", "nf-kicker-sep"));
      kicker.append(make("span", item.evidence, "nf-kicker-note"));
    }
    const minutes = estimateMinutes(item);
    kicker.append(make("span", "·", "nf-kicker-sep"));
    kicker.append(make("span", `预计阅读 ${minutes} 分钟`, "nf-kicker-note"));
    card.append(kicker);

    const heading = make("h3", "", "nf-summary-title");
    heading.append(link(item.title, href));
    card.append(heading);

    if (item.summary) {
      card.append(make("p", item.summary, "nf-deck nf-summary-deck"));
    }

    const headings = (item.sections || [])
      .map(sec => sec.heading)
      .filter(Boolean);
    const validSourcesCount = (item.sources || []).filter(src => src.title && safeUrl(src.url)).length;

    if (headings.length || validSourcesCount) {
      const outline = make("div", "", "nf-summary-outline");
      headings.forEach(text => outline.append(make("span", text, "nf-outline-chip")));
      if (validSourcesCount) {
        outline.append(make("span", `一手核实来源 ${validSourcesCount} 条`, "nf-outline-chip nf-outline-chip--muted"));
      }
      card.append(outline);
    }

    return card;
  }

  async function initHome() {
    const { index, allEditions } = await loadArchiveState();
    if (!index.length) {
      status.textContent = "首期正在整理，发布后将在这里显示。";
      return;
    }

    const latestMeta = index[0];
    const edition = await loadEditionByMeta(latestMeta, allEditions);
    if (!edition || !edition.items?.length) {
      status.textContent = "本期暂时无法载入，请稍后刷新。";
      return;
    }

    const lead = edition.items[0];
    itemsContainer.append(renderHomeSummary(edition, lead));

    const meta = target.querySelector("[data-nf-meta]");
    if (meta) {
      meta.textContent = `${edition.date} · 每日一题`;
    }

    target.querySelectorAll("[data-nf-archive-count]").forEach(badge => {
      badge.textContent = `${index.length} 篇`;
    });

    const footerBtn = target.querySelector("[data-nf-reader-btn]");
    if (footerBtn) {
      footerBtn.href = editionHref(edition.id, lead.id);
    }

    status.hidden = true;
  }

  async function initReader() {
    const { index, allEditions } = await loadArchiveState();
    if (!index.length) {
      status.textContent = "首期正在整理，发布后将在这里显示。";
      return;
    }

    const archiveEl = target.querySelector("[data-nf-archive]");
    const requestedId = new URLSearchParams(window.location.search).get("edition");
    const activeIndex = requestedId ? index.findIndex(entry => entry.id === requestedId) : 0;
    const activeMeta = activeIndex >= 0 ? index[activeIndex] : null;

    if (archiveEl) {
      renderArchivePanel(archiveEl, index, activeMeta?.id || "");
    }

    if (!activeMeta) {
      status.textContent = "找不到这一期，可以从上方归档列表选择其他文章。";
      return;
    }

    const edition = await loadEditionByMeta(activeMeta, allEditions);
    if (!edition || !edition.items?.length) {
      status.textContent = "该期归档文件读取失败，请稍后刷新。";
      return;
    }

    edition.items.forEach(item => {
      itemsContainer.append(renderEssay(edition, item, { linkTitle: false }));
    });

    // Prev (newer) / Next (older) navigation
    const newerMeta = activeIndex > 0 ? index[activeIndex - 1] : null;
    const olderMeta = activeIndex >= 0 && activeIndex < index.length - 1 ? index[activeIndex + 1] : null;
    if (newerMeta || olderMeta) {
      const pager = make("nav", "", "nf-pager");
      pager.setAttribute("aria-label", "上下期切换");
      if (newerMeta) {
        const prev = make("a", "", "nf-pager-link");
        prev.href = editionHref(newerMeta.id);
        prev.append(
          make("span", `← 较新一期 · ${newerMeta.date}`, "nf-pager-label"),
          make("span", newerMeta.title, "nf-pager-title")
        );
        pager.append(prev);
      } else {
        pager.append(make("span"));
      }
      if (olderMeta) {
        const next = make("a", "", "nf-pager-link nf-pager-link--next");
        next.href = editionHref(olderMeta.id);
        next.append(
          make("span", `较早一期 · ${olderMeta.date} →`, "nf-pager-label"),
          make("span", olderMeta.title, "nf-pager-title")
        );
        pager.append(next);
      }
      itemsContainer.append(pager);
    }

    status.hidden = true;
    if (window.location.hash) {
      document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
    }
  }

  function renderArchivePanel(archiveEl, index, activeId) {
    let selectedCategory = "全部";
    let keyword = "";

    const topRow = make("div", "", "nf-archive-top");
    const heading = make("p", `往期归档（共 ${index.length} 篇）`, "nf-archive-heading");
    const searchInput = make("input", "", "nf-archive-search");
    searchInput.type = "search";
    searchInput.placeholder = "按标题、分类或关键词检索…";
    searchInput.setAttribute("aria-label", "搜索新发现归档");
    topRow.append(heading, searchInput);

    // Count categories
    const counts = new Map();
    index.forEach(entry => {
      const cat = entry.category || "其他";
      counts.set(cat, (counts.get(cat) || 0) + 1);
    });

    const filterBar = make("div", "", "nf-filter-bar");
    const categories = ["全部", ...counts.keys()];
    const pills = [];

    const listEl = make("div", "", "nf-archive-list");
    const emptyEl = make("p", "没有匹配的归档文章，试试清空关键词或切换分类。", "nf-archive-empty");
    emptyEl.hidden = true;

    function updateList() {
      listEl.innerHTML = "";
      const q = keyword.trim().toLowerCase();
      const filtered = index.filter(entry => {
        const cat = entry.category || "其他";
        if (selectedCategory !== "全部" && cat !== selectedCategory) return false;
        if (!q) return true;
        return [entry.date, cat, entry.title, entry.summary]
          .join(" ")
          .toLowerCase()
          .includes(q);
      });

      emptyEl.hidden = filtered.length > 0;
      filtered.forEach(entry => {
        const a = make("a", "", "nf-archive-link");
        a.href = editionHref(entry.id);
        if (entry.id === activeId) a.setAttribute("aria-current", "page");
        a.append(make("span", entry.date, "nf-archive-date"));
        if (entry.category) {
          a.append(make("span", entry.category, "nf-archive-cat"));
        }
        a.append(make("span", entry.title, "nf-archive-title"));
        listEl.append(a);
      });
    }

    categories.forEach(cat => {
      const count = cat === "全部" ? index.length : counts.get(cat);
      const btn = make("button", `${cat} (${count})`, "nf-filter-pill");
      btn.type = "button";
      btn.setAttribute("aria-pressed", cat === selectedCategory ? "true" : "false");
      btn.addEventListener("click", () => {
        selectedCategory = cat;
        pills.forEach(p => p.setAttribute("aria-pressed", p.dataset.cat === selectedCategory ? "true" : "false"));
        updateList();
      });
      btn.dataset.cat = cat;
      pills.push(btn);
      filterBar.append(btn);
    });

    searchInput.addEventListener("input", () => {
      keyword = searchInput.value;
      updateList();
    });

    archiveEl.append(topRow, filterBar, listEl, emptyEl);
    updateList();
  }

  const runner = target.dataset.newFindings === "home" ? initHome : initReader;
  runner().catch(() => {
    status.textContent = "本期暂时无法载入，请稍后刷新。";
  });
})();
