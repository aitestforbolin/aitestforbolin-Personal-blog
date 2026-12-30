(function () {
  "use strict";

  const DATA = window.BOLIN_TOOLKIT_DATA;
  if (!DATA) return;

  const CATALOG_URL = "../data/skills-catalog.json";

  const GROUP_META = {
    local: { label: "本地工具 Skill", icon: "terminal", accent: "#246b47", badgeClass: "is-group-local" },
    global: { label: "跨账号全局 Skill", icon: "sparkles", accent: "#a44f34", badgeClass: "is-group-global" },
    auto: { label: "自动内容生产流", icon: "relay", accent: "#6e6e73", badgeClass: "is-group-auto" }
  };

  const ICONS = {
    "video-dl":
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M10 9.5l5 2.5-5 2.5z"/><path d="M12 19v3m-3-2l3 2 3-2"/></svg>',
    scissors:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="6.5" cy="7.5" r="2.5"/><circle cx="6.5" cy="16.5" r="2.5"/><path d="M8.6 9.1L19 17.5M8.6 14.9L19 6.5"/></svg>',
    mic:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3m-4 0h8"/></svg>',
    gallery:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M21 15l-4.5-4.5L9 18"/></svg>',
    sliders:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M4 12h16M4 17h16"/><circle cx="9" cy="7" r="2" fill="currentColor"/><circle cx="15" cy="12" r="2" fill="currentColor"/><circle cx="10" cy="17" r="2" fill="currentColor"/></svg>',
    sparkles:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z"/><path d="M19 4v3m-1.5-1.5h3"/></svg>',
    cutout:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="11" height="11" rx="2" stroke-dasharray="2.5 2.5"/><rect x="10" y="10" width="11" height="11" rx="2"/><path d="M14 14h3v3"/></svg>',
    pdf:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h8l5 5v13H6z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h4"/></svg>',
    markdown:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 15V9l2.5 3L12 9v6"/><path d="M16.5 9v6m-2-2l2 2 2-2"/></svg>',
    book:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v17H6.5A2.5 2.5 0 0 0 4 22z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20"/></svg>',
    scan:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M7 12h10"/></svg>',
    archive:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M6 4h12a1 1 0 0 1 1 1v16l-7-4-7 4V5a1 1 0 0 1 1-1z"/></svg>',
    rss:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="18" r="1.5" fill="currentColor"/><path d="M5 11a8 8 0 0 1 8 8"/><path d="M5 5a14 14 0 0 1 14 14"/></svg>',
    bot:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="7" width="16" height="12" rx="3"/><path d="M12 3v4"/><circle cx="9.5" cy="13" r="1" fill="currentColor"/><circle cx="14.5" cy="13" r="1" fill="currentColor"/></svg>',
    share:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17l10-10"/><path d="M9 7h8v8"/><rect x="4" y="14" width="6" height="6" rx="1.5"/></svg>',
    terminal:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9l3 3-3 3"/><path d="M12.5 15H17"/></svg>',
    relay:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="18" r="2.5"/><circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="12" r="2.5"/><path d="M6 8.5v7M8.5 6h3.5a3 3 0 0 1 3 3v.5"/></svg>'
  };

  const state = {
    mode: "skills",
    category: "all",
    skillGroup: "all",
    query: "",
    catalog: null,
    catalogStatus: "loading"
  };

  const els = {
    eyebrow: document.getElementById("tk-eyebrow"),
    heroTitle: document.getElementById("tk-hero-title"),
    heroSubtitle: document.getElementById("tk-hero-subtitle"),
    modeSwitch: document.getElementById("tk-mode-switch"),
    modeToolsCount: document.getElementById("tk-mode-tools-count"),
    modeSkillsCount: document.getElementById("tk-mode-skills-count"),
    catTabs: document.getElementById("tk-cat-tabs"),
    search: document.getElementById("tk-search"),
    visibleLabel: document.getElementById("tk-visible-label"),
    grid: document.getElementById("tk-grid"),
    sourceWrap: document.getElementById("tk-source-wrap"),
    backdrop: document.getElementById("tk-modal-backdrop"),
    modalIcon: document.getElementById("tk-modal-icon"),
    modalTitle: document.getElementById("tk-modal-title"),
    modalRisk: document.getElementById("tk-modal-risk"),
    modalTagline: document.getElementById("tk-modal-tagline"),
    modalBody: document.getElementById("tk-modal-body"),
    modalClose: document.getElementById("tk-modal-close")
  };

  function getSkills() {
    return state.catalog && Array.isArray(state.catalog.skills) ? state.catalog.skills : [];
  }

  function getSkillGroups() {
    if (state.catalog && Array.isArray(state.catalog.groups) && state.catalog.groups.length) {
      return state.catalog.groups;
    }
    return [
      { id: "local", label: "本地工具 Skill" },
      { id: "global", label: "跨账号全局 Skill" },
      { id: "auto", label: "自动内容生产流" }
    ];
  }

  function getIconSvg(name) {
    return ICONS[name] || ICONS.sparkles;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getCategoryLabel(catId) {
    const found = DATA.categories.find((c) => c.id === catId);
    return found ? found.label : catId;
  }

  function getGroupLabel(groupId) {
    const found = getSkillGroups().find((g) => g.id === groupId);
    return found ? found.label : groupId;
  }

  function isInvokableSkill(skill) {
    const trigger = String(skill.trigger || "");
    const invoke = String(skill.invoke || "").trim();
    if (!invoke) return false;
    return !trigger.includes("静默") && !trigger.includes("自动");
  }

  function updateCounts() {
    const skills = getSkills();
    if (els.modeToolsCount) els.modeToolsCount.textContent = String(DATA.tools.length);
    if (els.modeSkillsCount) {
      els.modeSkillsCount.textContent = state.catalogStatus === "ready" ? String(skills.length) : "-";
    }
  }

  function renderHeroAndChrome() {
    if (state.mode === "skills") {
      if (els.eyebrow) els.eyebrow.textContent = "Skill Catalog · 自动汇总";
      if (els.heroTitle) els.heroTitle.textContent = "个人武器墙";
      if (els.heroSubtitle) {
        els.heroSubtitle.innerHTML =
          "一屏看清<strong>本地工具</strong>、<strong>跨账号全局</strong>与<strong>自动内容流</strong>三类现役 Skill，由 <code>Skill说明书/</code> 与 <code>.agents/skills/</code> 构建期自动汇总。";
      }
      if (els.search) {
        els.search.placeholder = "按场景或名称搜 Skill：比如 下载推文、决策审议、查社区、周报、巡检...";
      }
    } else {
      if (els.eyebrow) els.eyebrow.textContent = "Local Open-Source Tools · 离线参考";
      if (els.heroTitle) els.heroTitle.textContent = "本地开源工具";
      if (els.heroSubtitle) {
        els.heroSubtitle.textContent =
          "精选免费大牌开源引擎，隐私不出门。点开任意卡片可查看官方主页、安装方式与常用命令。";
      }
      if (els.search) {
        els.search.placeholder = "按场景搜工具：比如 压缩视频、转文字、合 PDF、抠图、防删帖、传文件...";
      }
    }

    if (els.modeSwitch) {
      els.modeSwitch.querySelectorAll("[data-mode]").forEach((btn) => {
        const isActive = btn.getAttribute("data-mode") === state.mode;
        btn.classList.toggle("is-active", isActive);
        btn.setAttribute("aria-selected", String(isActive));
      });
    }
  }

  function renderCategoryTabs() {
    if (state.mode === "skills") {
      const skills = getSkills();
      const tabs = [{ id: "all", label: "全部" }, ...getSkillGroups()];
      els.catTabs.innerHTML = tabs
        .map((group) => {
          const count =
            group.id === "all"
              ? skills.length
              : skills.filter((s) => s.group === group.id).length;
          const active = state.skillGroup === group.id ? " is-active" : "";
          return `
            <button
              type="button"
              class="tk-cat-tab${active}"
              role="tab"
              aria-selected="${state.skillGroup === group.id}"
              data-cat="${escapeHtml(group.id)}"
            >
              <span>${escapeHtml(group.label)}</span>
              <span class="tk-cat-count">${count}</span>
            </button>
          `;
        })
        .join("");
      return;
    }

    els.catTabs.innerHTML = DATA.categories
      .map((cat) => {
        const count =
          cat.id === "all"
            ? DATA.tools.length
            : DATA.tools.filter((t) => t.category === cat.id).length;
        const active = state.category === cat.id ? " is-active" : "";
        return `
          <button
            type="button"
            class="tk-cat-tab${active}"
            role="tab"
            aria-selected="${state.category === cat.id}"
            data-cat="${escapeHtml(cat.id)}"
          >
            <span>${escapeHtml(cat.label)}</span>
            <span class="tk-cat-count">${count}</span>
          </button>
        `;
      })
      .join("");
  }

  function getFilteredSkills() {
    const q = state.query.trim().toLowerCase();
    return getSkills().filter((skill) => {
      if (state.skillGroup !== "all" && skill.group !== state.skillGroup) return false;
      if (!q) return true;
      const haystack = [
        skill.name,
        skill.invoke,
        skill.whenToUse,
        skill.description,
        skill.platform,
        skill.trigger,
        getGroupLabel(skill.group)
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }

  function getFilteredTools() {
    const q = state.query.trim().toLowerCase();
    return DATA.tools.filter((tool) => {
      if (state.category !== "all" && tool.category !== state.category) return false;
      if (!q) return true;
      const haystack = [
        tool.name,
        tool.tagline,
        tool.replaces,
        tool.keywords,
        getCategoryLabel(tool.category)
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }

  function renderSourceFooter() {
    if (!els.sourceWrap) return;
    if (state.mode !== "skills" || state.catalogStatus !== "ready") {
      els.sourceWrap.hidden = true;
      els.sourceWrap.innerHTML = "";
      return;
    }

    const synced = state.catalog && state.catalog.lastSynced ? state.catalog.lastSynced : "-";
    els.sourceWrap.hidden = false;
    els.sourceWrap.innerHTML = `
      <div class="tk-source-foot">
        <span>同步于 ${escapeHtml(synced)} · 来源 <code>Skill说明书/</code> + <code>.agents/skills/</code></span>
        <a href="../pipeline-map/">链路透视 →</a>
      </div>
    `;
  }

  function renderSkillsGrid() {
    if (state.catalogStatus === "loading") {
      els.visibleLabel.textContent = "正在加载 Skill 说明书…";
      els.grid.innerHTML = `<div class="tk-empty">正在读取构建期汇总的 Skill 数据…</div>`;
      renderSourceFooter();
      return;
    }

    if (state.catalogStatus === "error") {
      els.visibleLabel.textContent = "Skill 说明书暂不可读";
      els.grid.innerHTML = `
        <div class="tk-empty">
          未能加载 <code>data/skills-catalog.json</code>（请通过本地服务器或线上 Pages 访问）。你仍可切换到「本地开源工具」。
        </div>
      `;
      renderSourceFooter();
      return;
    }

    const allSkills = getSkills();
    const skills = getFilteredSkills();
    els.visibleLabel.textContent = `显示 ${skills.length} / ${allSkills.length} 个 Skill`;

    if (!skills.length) {
      els.grid.innerHTML = `<div class="tk-empty">没有匹配的 Skill，试试清空搜索词或切回「全部」。</div>`;
      renderSourceFooter();
      return;
    }

    els.grid.innerHTML = skills
      .map((skill) => {
        const meta = GROUP_META[skill.group] || GROUP_META.global;
        const showInvoke = isInvokableSkill(skill);
        return `
          <article class="tk-card is-static">
            <div class="tk-card-top">
              <div class="tk-card-identity">
                <div class="tk-icon-tile" style="--tile-color: ${escapeHtml(meta.accent)};" aria-hidden="true">
                  ${getIconSvg(meta.icon)}
                </div>
                <div class="tk-card-heading">
                  <h2 class="tk-card-title">${escapeHtml(skill.name)}</h2>
                  <span class="tk-card-sub">${escapeHtml(skill.platform || meta.label)}</span>
                </div>
              </div>
              <span class="tk-risk-badge ${escapeHtml(meta.badgeClass)}">${escapeHtml(skill.trigger || meta.label)}</span>
            </div>

            <p class="tk-card-lead">${escapeHtml(skill.whenToUse || skill.description)}</p>
            ${
              skill.whenToUse && skill.description && skill.whenToUse !== skill.description
                ? `<p class="tk-card-desc">${escapeHtml(skill.description)}</p>`
                : ""
            }
            ${
              showInvoke
                ? `<div class="tk-card-foot">呼出：<span>${escapeHtml(skill.invoke)}</span></div>`
                : ""
            }
          </article>
        `;
      })
      .join("");

    renderSourceFooter();
  }

  function renderGrid() {
    if (state.mode === "skills") {
      renderSkillsGrid();
      return;
    }

    renderSourceFooter();
    const tools = getFilteredTools();
    els.visibleLabel.textContent = `显示 ${tools.length} / ${DATA.tools.length} 个本地工具 · 点击卡片查看安装与命令`;

    if (!tools.length) {
      els.grid.innerHTML = `<div class="tk-empty">没有匹配的工具，试试清空搜索词或切回「全部工具」。</div>`;
      return;
    }

    els.grid.innerHTML = tools
      .map((tool) => {
        const risk = DATA.riskMeta[tool.risk];
        return `
          <article class="tk-card is-clickable" data-tool-id="${escapeHtml(tool.id)}" tabindex="0" role="button">
            <div class="tk-card-top">
              <div class="tk-card-identity">
                <div class="tk-icon-tile" style="--tile-color: ${escapeHtml(tool.accent)};" aria-hidden="true">
                  ${getIconSvg(tool.icon)}
                </div>
                <div class="tk-card-heading">
                  <h2 class="tk-card-title">${escapeHtml(tool.name)}</h2>
                  <span class="tk-card-sub">${escapeHtml(getCategoryLabel(tool.category))}</span>
                </div>
              </div>
              <span class="tk-risk-badge is-${escapeHtml(risk.tone)}" title="${escapeHtml(risk.hint)}">
                <span class="tk-dot is-${escapeHtml(risk.tone)}"></span>
                ${escapeHtml(risk.short)}
              </span>
            </div>

            <p class="tk-card-lead">${escapeHtml(tool.tagline)}</p>
            <div class="tk-card-foot">替代：${escapeHtml(tool.replaces)}</div>
          </article>
        `;
      })
      .join("");
  }

  function openToolModal(toolId, pushHash) {
    const tool = DATA.tools.find((t) => t.id === toolId);
    if (!tool) return;

    const risk = DATA.riskMeta[tool.risk];

    els.modalIcon.innerHTML = `
      <div class="tk-icon-tile" style="--tile-color: ${escapeHtml(tool.accent)};">
        ${getIconSvg(tool.icon)}
      </div>
    `;
    els.modalTitle.textContent = tool.name;
    els.modalRisk.className = `tk-risk-badge is-${risk.tone}`;
    els.modalRisk.innerHTML = `<span class="tk-dot is-${escapeHtml(risk.tone)}"></span>${escapeHtml(risk.label)}`;
    els.modalTagline.textContent = tool.tagline;

    const installRows = tool.install
      .map(
        (item) => `
        <div class="tk-cmd-row">
          <span class="tk-cmd-label">${escapeHtml(item.label)}</span>
          <code class="tk-cmd-code">${escapeHtml(item.cmd)}</code>
        </div>
      `
      )
      .join("");

    const stepItems = tool.manualSteps.map((s) => `<li>${escapeHtml(s)}</li>`).join("");

    const cmdRows = tool.commands
      .map(
        (item) => `
        <div class="tk-cmd-row">
          <span class="tk-cmd-label">${escapeHtml(item.label)}</span>
          <code class="tk-cmd-code">${escapeHtml(item.cmd)}</code>
        </div>
      `
      )
      .join("");

    els.modalBody.innerHTML = `
      <div class="tk-risk-box is-${escapeHtml(risk.tone)}">
        <span>${escapeHtml(tool.riskNote)}</span>
        <a class="tk-official-link" href="${escapeHtml(tool.officialUrl)}" target="_blank" rel="noopener noreferrer">官方主页 ↗</a>
      </div>

      <section class="tk-panel">
        <h3>安装方式</h3>
        <div class="tk-cmd-list">${installRows}</div>
      </section>

      <section class="tk-panel">
        <h3>使用步骤</h3>
        <ol class="tk-steps-list">${stepItems}</ol>
      </section>

      <section class="tk-panel">
        <h3>常用命令</h3>
        <div class="tk-cmd-list">${cmdRows}</div>
      </section>
    `;

    els.backdrop.hidden = false;
    document.body.style.overflow = "hidden";
    if (pushHash !== false) {
      history.replaceState(null, "", `#${tool.id}`);
    }
  }

  function closeModal() {
    els.backdrop.hidden = true;
    document.body.style.overflow = "";
    if (state.mode === "tools") {
      history.replaceState(null, "", "#tools");
    } else if (window.location.hash) {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  }

  function switchMode(nextMode, updateHash) {
    if (nextMode !== "tools" && nextMode !== "skills") return;
    state.mode = nextMode;
    state.query = "";
    if (els.search) els.search.value = "";
    updateCounts();
    renderHeroAndChrome();
    renderCategoryTabs();
    renderGrid();
    if (updateHash !== false) {
      if (nextMode === "tools") {
        history.replaceState(null, "", "#tools");
      } else if (window.location.hash) {
        history.replaceState(null, "", window.location.pathname + window.location.search);
      }
    }
  }

  function bindEvents() {
    if (els.modeSwitch) {
      els.modeSwitch.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-mode]");
        if (!btn) return;
        const nextMode = btn.getAttribute("data-mode");
        if (nextMode !== state.mode) {
          switchMode(nextMode, true);
        }
      });
    }

    els.catTabs.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-cat]");
      if (!btn) return;
      const cat = btn.getAttribute("data-cat");
      if (state.mode === "skills") {
        state.skillGroup = cat;
      } else {
        state.category = cat;
      }
      renderCategoryTabs();
      renderGrid();
    });

    els.search.addEventListener("input", () => {
      state.query = els.search.value;
      renderGrid();
    });

    els.grid.addEventListener("click", (e) => {
      const card = e.target.closest(".tk-card[data-tool-id]");
      if (card) {
        openToolModal(card.getAttribute("data-tool-id"));
      }
    });

    els.grid.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const card = e.target.closest(".tk-card[data-tool-id]");
      if (card) {
        e.preventDefault();
        openToolModal(card.getAttribute("data-tool-id"));
      }
    });

    els.modalClose.addEventListener("click", closeModal);
    els.backdrop.addEventListener("click", (e) => {
      if (e.target === els.backdrop) closeModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !els.backdrop.hidden) closeModal();
    });
  }

  async function loadSkillsCatalog() {
    try {
      const resp = await fetch(CATALOG_URL, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = await resp.json();
      if (!payload || !Array.isArray(payload.skills)) {
        throw new Error("Invalid catalog payload");
      }
      state.catalog = payload;
      state.catalogStatus = "ready";
    } catch (_) {
      state.catalogStatus = "error";
    }

    updateCounts();
    if (state.mode === "skills") {
      renderCategoryTabs();
      renderGrid();
    }
  }

  function init() {
    const hashRaw = decodeURIComponent(window.location.hash.replace(/^#/, ""));

    if (hashRaw === "tools" || (hashRaw && DATA.tools.some((t) => t.id === hashRaw))) {
      state.mode = "tools";
    } else {
      state.mode = "skills";
    }

    updateCounts();
    renderHeroAndChrome();
    renderCategoryTabs();
    renderGrid();
    bindEvents();

    if (state.mode === "tools" && hashRaw && DATA.tools.some((t) => t.id === hashRaw)) {
      openToolModal(hashRaw, false);
    }

    loadSkillsCatalog();
  }

  init();
})();
