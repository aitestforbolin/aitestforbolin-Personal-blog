(() => {
  const target = document.querySelector("[data-new-findings]");
  const script = document.currentScript;
  if (!target || !script) return;

  const itemsContainer = target.querySelector("[data-nf-items]");
  const status = target.querySelector("[data-nf-status]");
  const dataUrl = new URL("../data/new-findings.json", script.src);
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
    (item.details || []).forEach(d => parts.push(d));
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

    // Optional update lineage
    if (item.update_of && item.what_changed) {
      const note = make("p", "", "nf-update-note");
      note.append(
        make("span", `追踪更新：${item.what_changed} `),
        link("查看前一次记录", editionHref(item.update_of, item.id), "nf-link")
      );
      article.append(note);
    }

    // Body: structured sections (preferred) or legacy details array
    const body = make("div", "", "nf-body");
    if (Array.isArray(item.sections) && item.sections.length) {
      item.sections.forEach(sec => {
        const block = make("section", "", "nf-section");
        if (sec.heading) block.append(make("h4", sec.heading));
        (sec.paragraphs || []).forEach(text => block.append(make("p", text)));
        body.append(block);
      });
    } else if (Array.isArray(item.details) && item.details.length) {
      item.details.forEach(detail => body.append(make("p", detail)));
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

  function renderHome(editions) {
    const edition = editions[0];
    const lead = edition.items[0];
    itemsContainer.append(renderEssay(edition, lead, { linkTitle: true }));

    const meta = target.querySelector("[data-nf-meta]");
    if (meta) {
      const countText = editions.length > 1 ? ` · 共归档 ${editions.length} 期` : " · 每日一题";
      meta.textContent = `${edition.date}${countText}`;
    }
  }

  function renderReader(editions) {
    const archive = target.querySelector("[data-nf-archive]");
    const requested = new URLSearchParams(window.location.search).get("edition");
    const edition = requested ? editions.find(entry => entry.id === requested) : editions[0];

    if (archive && editions.length) {
      archive.append(make("p", `全部期次（${editions.length}）`, "nf-archive-heading"));
      const list = make("div", "", "nf-archive-list");
      editions.forEach(entry => {
        const leadTitle = entry.items[0]?.title || entry.id;
        const a = make("a", "", "nf-archive-link");
        a.href = editionHref(entry.id);
        if (entry === edition) a.setAttribute("aria-current", "page");
        a.append(
          make("span", entry.date, "nf-archive-date"),
          make("span", leadTitle, "nf-archive-title")
        );
        list.append(a);
      });
      archive.append(list);
    }

    if (!edition) {
      status.textContent = "找不到这一期，可以从上方期次列表选择其他文章。";
      return false;
    }

    edition.items.forEach(item => {
      itemsContainer.append(renderEssay(edition, item, { linkTitle: false }));
    });

    if (window.location.hash) {
      document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
    }
    return true;
  }

  fetch(dataUrl, { cache: "no-cache" })
    .then(response => {
      if (!response.ok) throw new Error("Cannot load New Findings");
      return response.json();
    })
    .then(({ editions }) => {
      if (!Array.isArray(editions) || !editions.length) {
        status.textContent = "首期正在整理，发布后将在这里显示。";
        return;
      }
      if (target.dataset.newFindings === "home") {
        renderHome(editions);
        status.hidden = true;
      } else if (renderReader(editions)) {
        status.hidden = true;
      }
    })
    .catch(() => {
      status.textContent = "本期暂时无法载入，请稍后刷新。";
    });
})();
