(function () {
  "use strict";

  const DATA = window.BOLIN_TOOLKIT_DATA;
  if (!DATA) return;

  const SKILL_KIT = DATA.skillKit || { guardrails: [], categories: [], manualSkills: [], autoSkills: [] };
  const NOTES_STORAGE_KEY = "bolin_toolkit_personal_notes_v1";

  const ICONS = {
    folder:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    shield:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l7 3v5c0 4.6-3 8.5-7 10-4-1.5-7-5.4-7-10V6l7-3z"/><path d="M9 12l2 2 4-4"/></svg>',
    browser:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/><circle cx="7" cy="6.5" r="0.6" fill="currentColor"/><circle cx="10" cy="6.5" r="0.6" fill="currentColor"/></svg>',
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
    sparkle:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.2 5.8L20 11l-5.8 2.2L12 19l-2.2-5.8L4 11l5.8-2.2z"/><path d="M19 4v3m-1.5-1.5h3"/></svg>',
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
    fusion:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="7" cy="7" r="3"/><circle cx="17" cy="7" r="3"/><circle cx="12" cy="17" r="3"/><path d="M9.6 8.5L11 14.2M14.4 8.5L13 14.2M10 7h4"/></svg>',
    lens:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/><path d="M9 11h4M11 9v4"/></svg>',
    review:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6h16M4 12h10M4 18h7"/><path d="M15 16l2 2 4-4"/></svg>',
    relay:
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="18" r="2.5"/><circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="12" r="2.5"/><path d="M6 8.5v7M8.5 6h3.5a3 3 0 0 1 3 3v.5"/></svg>'
  };

  const state = {
    mode: "tools",
    category: "all",
    skillCategory: "all",
    risk: "all",
    query: "",
    activeId: null,
    activeKind: null,
    notes: loadNotes()
  };

  const els = {
    eyebrow: document.getElementById("tk-eyebrow"),
    heroTitle: document.getElementById("tk-hero-title"),
    heroSubtitle: document.getElementById("tk-hero-subtitle"),
    totalCount: document.getElementById("tk-total-count"),
    totalLabel: document.getElementById("tk-total-label"),
    notesCount: document.getElementById("tk-notes-count"),
    modeSwitch: document.getElementById("tk-mode-switch"),
    modeToolsCount: document.getElementById("tk-mode-tools-count"),
    modeSkillsCount: document.getElementById("tk-mode-skills-count"),
    guardrails: document.getElementById("tk-guardrails"),
    catTabs: document.getElementById("tk-cat-tabs"),
    riskFilters: document.getElementById("tk-risk-filters"),
    search: document.getElementById("tk-search"),
    visibleLabel: document.getElementById("tk-visible-label"),
    gridTip: document.getElementById("tk-grid-tip"),
    grid: document.getElementById("tk-grid"),
    autoSkillsWrap: document.getElementById("tk-auto-skills-wrap"),
    backdrop: document.getElementById("tk-modal-backdrop"),
    modalIcon: document.getElementById("tk-modal-icon"),
    modalTitle: document.getElementById("tk-modal-title"),
    modalRisk: document.getElementById("tk-modal-risk"),
    modalTagline: document.getElementById("tk-modal-tagline"),
    modalBody: document.getElementById("tk-modal-body"),
    modalClose: document.getElementById("tk-modal-close"),
    exportBtn: document.getElementById("tk-export-notes-btn"),
    toast: document.getElementById("tk-toast")
  };

  let toastTimer = null;
  const unsavedNoteKeys = new Set();

  function noteStatusText(noteKey, savedNote) {
    if (unsavedNoteKeys.has(noteKey)) return "未保存（本地存储不可用，请复制备份）";
    return savedNote.trim() ? "已自动保存在本地浏览器" : "输入后自动保存（仅存在本机，不上传公开仓库）";
  }

  function loadNotes() {
    try {
      const raw = window.localStorage.getItem(NOTES_STORAGE_KEY);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (_) {
      return {};
    }
  }

  function saveNotes() {
    let ok = true;
    try {
      window.localStorage.setItem(NOTES_STORAGE_KEY, JSON.stringify(state.notes));
    } catch (_) {
      ok = false;
      showToast("浏览器本地存储不可用，建议直接复制备份笔记");
    }
    updateSummary();
    return ok;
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

  function getSkillCategoryLabel(catId) {
    const found = SKILL_KIT.categories.find((c) => c.id === catId);
    return found ? found.label : catId;
  }

  function getSkillNoteKey(skillId) {
    return `skill:${skillId}`;
  }

  function showToast(message) {
    if (!els.toast) return;
    els.toast.textContent = message;
    els.toast.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      els.toast.hidden = true;
    }, 2200);
  }

  async function copyText(text, triggerBtn, copiedLabel) {
    let ok = false;
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        ok = true;
      } catch (_) {
        ok = false;
      }
    }
    if (!ok) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        ok = document.execCommand("copy");
      } catch (_) {
        ok = false;
      }
      document.body.removeChild(ta);
    }

    if (ok && triggerBtn) {
      const prev = triggerBtn.dataset.origText || triggerBtn.textContent;
      triggerBtn.dataset.origText = prev;
      triggerBtn.textContent = copiedLabel || "✓ 已复制";
      triggerBtn.classList.add("is-copied");
      window.setTimeout(() => {
        triggerBtn.textContent = prev;
        triggerBtn.classList.remove("is-copied");
      }, 1600);
    }
    showToast(ok ? "已复制到剪贴板" : "复制失败，请手动选中复制");
  }

  function updateSummary() {
    if (els.modeToolsCount) els.modeToolsCount.textContent = String(DATA.tools.length);
    if (els.modeSkillsCount) els.modeSkillsCount.textContent = String(SKILL_KIT.manualSkills.length);

    if (state.mode === "skills") {
      els.totalCount.textContent = String(SKILL_KIT.manualSkills.length);
      if (els.totalLabel) els.totalLabel.textContent = "主动 AI Skill";
    } else {
      els.totalCount.textContent = String(DATA.tools.length);
      if (els.totalLabel) els.totalLabel.textContent = "精选大牌工具";
    }

    const notedCount = Object.values(state.notes).filter((v) => String(v || "").trim().length > 0).length;
    els.notesCount.textContent = String(notedCount);
  }

  function renderHeroAndChrome() {
    if (state.mode === "skills") {
      if (els.eyebrow) els.eyebrow.textContent = "AI Skill Kit · 按卡点呼出 · 不再遗忘";
      if (els.heroTitle) els.heroTitle.textContent = "AI Skill 武器库";
      if (els.heroSubtitle) {
        els.heroSubtitle.innerHTML =
          "解决「明明建过好用的 Skill，真遇到问题却想不起来用」的痛点。这里只放需要你<strong>主动呼出的核心武器</strong>，按卡点一眼定位并<strong>一键复制呼出口令</strong>；定时自动跑的栏目发布 Skill 收在页面底部备查。";
      }
      if (els.search) {
        els.search.placeholder = "按卡点搜 Skill：比如 决策纠结、多模型、看懂代码、周复盘、403 自动发布...";
      }
      if (els.riskFilters) els.riskFilters.hidden = true;
      if (els.gridTip) els.gridTip.textContent = "点击任意卡片可查看适用时机、快捷变体口令与个人使用笔记";
    } else {
      if (els.eyebrow) els.eyebrow.textContent = "Local Open-Source Engines · 免会员 · 隐私不出门";
      if (els.heroTitle) els.heroTitle.textContent = "个人本地工具箱";
      if (els.heroSubtitle) {
        els.heroSubtitle.innerHTML =
          "不用背命令，也不用懂代码——先看这面图标墙，记住你电脑里能调用哪些免费大牌工具。平时点一下<strong>「复制 AI 口令」</strong>让桌面 AI 替你执行；点开卡片也留好了<strong>离线人工兜底步骤</strong>与<strong>个人流程笔记</strong>，即使没有 AI 也能照着做。";
      }
      if (els.search) {
        els.search.placeholder = "按场景搜：比如 压缩视频、转文字、合 PDF、抠图、防删帖、抓原图、传文件...";
      }
      if (els.riskFilters) els.riskFilters.hidden = false;
      if (els.gridTip) els.gridTip.textContent = "点击任意卡片可展开离线人工手册与个人笔记";
    }

    if (els.modeSwitch) {
      els.modeSwitch.querySelectorAll("[data-mode]").forEach((btn) => {
        const isActive = btn.getAttribute("data-mode") === state.mode;
        btn.classList.toggle("is-active", isActive);
        btn.setAttribute("aria-selected", String(isActive));
      });
    }
  }

  function renderGuardrails() {
    const rules = state.mode === "skills" ? SKILL_KIT.guardrails : DATA.safetyRules;
    els.guardrails.innerHTML = rules
      .map(
        (rule) => `
        <article class="tk-rule-card">
          <div class="tk-rule-icon" aria-hidden="true">${ICONS[rule.icon] || ICONS.shield}</div>
          <div>
            <strong>${escapeHtml(rule.title)}</strong>
            <p>${escapeHtml(rule.desc)}</p>
          </div>
        </article>
      `
      )
      .join("");
  }

  function renderCategoryTabs() {
    if (state.mode === "skills") {
      els.catTabs.innerHTML = SKILL_KIT.categories
        .map((cat) => {
          const count =
            cat.id === "all"
              ? SKILL_KIT.manualSkills.length
              : SKILL_KIT.manualSkills.filter((s) => s.category === cat.id).length;
          const active = state.skillCategory === cat.id ? " is-active" : "";
          return `
            <button
              type="button"
              class="tk-cat-tab${active}"
              role="tab"
              aria-selected="${state.skillCategory === cat.id}"
              data-cat="${escapeHtml(cat.id)}"
            >
              <span>${escapeHtml(cat.label)}</span>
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

  function getFilteredTools() {
    const q = state.query.trim().toLowerCase();
    return DATA.tools.filter((tool) => {
      if (state.category !== "all" && tool.category !== state.category) return false;
      if (state.risk !== "all" && tool.risk !== state.risk) return false;
      if (!q) return true;
      const userNote = state.notes[tool.id] || "";
      const haystack = [
        tool.name,
        tool.tagline,
        tool.replaces,
        tool.keywords,
        getCategoryLabel(tool.category),
        userNote
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }

  function getFilteredSkills() {
    const q = state.query.trim().toLowerCase();
    return SKILL_KIT.manualSkills.filter((skill) => {
      if (state.skillCategory !== "all" && skill.category !== state.skillCategory) return false;
      if (!q) return true;
      const userNote = state.notes[getSkillNoteKey(skill.id)] || "";
      const haystack = [
        skill.name,
        skill.title,
        skill.whenToUse,
        skill.tagline,
        skill.keywords,
        skill.platform,
        getSkillCategoryLabel(skill.category),
        userNote
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }

  function renderAutoSkills() {
    if (!els.autoSkillsWrap) return;
    if (state.mode !== "skills" || !SKILL_KIT.autoSkills.length) {
      els.autoSkillsWrap.hidden = true;
      els.autoSkillsWrap.innerHTML = "";
      return;
    }

    els.autoSkillsWrap.hidden = false;
    els.autoSkillsWrap.innerHTML = `
      <details class="tk-auto-skills">
        <summary>
          <span>后台自动运行的 Skill（${SKILL_KIT.autoSkills.length} 个 · 无需手动呼出，点击展开备查）</span>
          <span>展开 / 收起 ▾</span>
        </summary>
        <div class="tk-auto-skills-list">
          ${SKILL_KIT.autoSkills
            .map(
              (item) => `
              <div class="tk-auto-skill-item">
                <div class="tk-auto-skill-head">
                  <code>${escapeHtml(item.name)}</code>
                  <span class="tk-auto-skill-trigger">${escapeHtml(item.trigger)}</span>
                </div>
                <p>${escapeHtml(item.role)}</p>
              </div>
            `
            )
            .join("")}
        </div>
      </details>
    `;
  }

  function renderSkillsGrid() {
    const skills = getFilteredSkills();
    els.visibleLabel.textContent = `当前显示 ${skills.length} / ${SKILL_KIT.manualSkills.length} 个主动 AI Skill`;

    if (!skills.length) {
      els.grid.innerHTML = `
        <div class="tk-empty">
          没有匹配到主动 Skill。试试清空搜索词，或切回「全部主动 Skill」。
        </div>
      `;
      return;
    }

    els.grid.innerHTML = skills
      .map((skill) => {
        const hasNote = Boolean((state.notes[getSkillNoteKey(skill.id)] || "").trim());
        return `
          <article class="tk-card" data-skill-id="${escapeHtml(skill.id)}">
            <div class="tk-card-top">
              <div class="tk-card-identity">
                <div class="tk-icon-tile" style="--tile-color: ${escapeHtml(skill.accent)};" aria-hidden="true">
                  ${ICONS[skill.icon] || ICONS.sparkles}
                </div>
                <div>
                  <h2 class="tk-card-title">${escapeHtml(skill.title)}</h2>
                  <span class="tk-skill-id">${escapeHtml(skill.name)}</span>
                </div>
              </div>
              <span class="tk-risk-badge is-skill">${escapeHtml(skill.platform)}</span>
            </div>

            <p class="tk-skill-when">
              <strong>什么时候想起我：</strong>${escapeHtml(skill.whenToUse)}
            </p>

            <p class="tk-card-tagline">${escapeHtml(skill.tagline)}</p>

            <div class="tk-card-actions">
              <button type="button" class="tk-btn-ai" data-action="copy-skill" data-skill-id="${escapeHtml(skill.id)}">
                复制呼出口令
              </button>
              <button type="button" class="tk-btn-manual${hasNote ? " has-note" : ""}" data-action="open-skill" data-skill-id="${escapeHtml(skill.id)}">
                ${hasNote ? "详情 · 有笔记" : "用法与笔记"}
              </button>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function renderGrid() {
    if (state.mode === "skills") {
      renderSkillsGrid();
      renderAutoSkills();
      return;
    }

    renderAutoSkills();
    const tools = getFilteredTools();
    els.visibleLabel.textContent = `当前显示 ${tools.length} / ${DATA.tools.length} 个工具`;

    if (!tools.length) {
      els.grid.innerHTML = `
        <div class="tk-empty">
          没有匹配到工具。试试清空搜索词，或切回「全部工具」。
        </div>
      `;
      return;
    }

    els.grid.innerHTML = tools
      .map((tool) => {
        const risk = DATA.riskMeta[tool.risk];
        const hasNote = Boolean((state.notes[tool.id] || "").trim());
        return `
          <article class="tk-card" data-tool-id="${escapeHtml(tool.id)}">
            <div class="tk-card-top">
              <div class="tk-card-identity">
                <div class="tk-icon-tile" style="--tile-color: ${escapeHtml(tool.accent)};" aria-hidden="true">
                  ${ICONS[tool.icon] || ICONS.folder}
                </div>
                <div>
                  <h2 class="tk-card-title">${escapeHtml(tool.name)}</h2>
                  <span class="tk-card-cat">${escapeHtml(getCategoryLabel(tool.category))}</span>
                </div>
              </div>
              <span class="tk-risk-badge is-${escapeHtml(risk.tone)}" title="${escapeHtml(risk.hint)}">
                <span class="tk-dot is-${escapeHtml(risk.tone)}"></span>
                ${escapeHtml(risk.short)}
              </span>
            </div>

            <p class="tk-card-tagline">${escapeHtml(tool.tagline)}</p>

            <p class="tk-card-replaces">
              <strong>替代：</strong>${escapeHtml(tool.replaces)}
            </p>

            <div class="tk-card-actions">
              <button type="button" class="tk-btn-ai" data-action="copy-ai" data-tool-id="${escapeHtml(tool.id)}">
                复制 AI 派单口令
              </button>
              <button type="button" class="tk-btn-manual${hasNote ? " has-note" : ""}" data-action="open-manual" data-tool-id="${escapeHtml(tool.id)}">
                ${hasNote ? "手册 · 有笔记" : "离线手册"}
              </button>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function bindModalNote(noteKey, titleLabel) {
    const noteEl = document.getElementById("tk-note-textarea");
    const statusEl = document.getElementById("tk-note-status");
    if (noteEl) {
      noteEl.addEventListener("input", () => {
        const val = noteEl.value;
        if (val.trim()) {
          state.notes[noteKey] = val;
        } else {
          delete state.notes[noteKey];
        }
        const saved = saveNotes();
        if (saved) {
          unsavedNoteKeys.delete(noteKey);
        } else {
          unsavedNoteKeys.add(noteKey);
        }
        renderGrid();
        if (statusEl) {
          if (!saved) {
            statusEl.textContent = "未保存（本地存储不可用，请复制备份）";
          } else {
            statusEl.textContent = val.trim() ? "已自动保存 ✓" : "已清空";
          }
        }
      });
    }

    const singleNoteCopyBtn = document.getElementById("tk-copy-single-note");
    if (singleNoteCopyBtn) {
      singleNoteCopyBtn.addEventListener("click", () => {
        const currentText = (state.notes[noteKey] || "").trim();
        if (!currentText) {
          showToast("这条卡片还没有写笔记");
          return;
        }
        copyText(`## ${titleLabel} 实战流程\n\n${currentText}\n`, singleNoteCopyBtn, "✓ 已复制");
      });
    }
  }

  function openToolModal(toolId, pushHash) {
    const tool = DATA.tools.find((t) => t.id === toolId);
    if (!tool) return;

    state.activeId = toolId;
    state.activeKind = "tool";
    const risk = DATA.riskMeta[tool.risk];
    const savedNote = state.notes[tool.id] || "";

    els.modalIcon.innerHTML = `
      <div class="tk-icon-tile" style="--tile-color: ${escapeHtml(tool.accent)};">
        ${ICONS[tool.icon] || ICONS.folder}
      </div>
    `;
    els.modalTitle.textContent = tool.name;
    els.modalRisk.className = `tk-risk-badge is-${risk.tone}`;
    els.modalRisk.innerHTML = `<span class="tk-dot is-${escapeHtml(risk.tone)}"></span>${escapeHtml(risk.label)}`;
    els.modalTagline.textContent = tool.tagline;

    const installRows = tool.install
      .map(
        (item, idx) => `
        <div class="tk-cmd-row">
          <div class="tk-cmd-info">
            <span class="tk-cmd-label">${escapeHtml(item.label)}</span>
            <code class="tk-cmd-code">${escapeHtml(item.cmd)}</code>
          </div>
          <button type="button" class="tk-inline-copy" data-copy-install="${idx}">复制</button>
        </div>
      `
      )
      .join("");

    const stepItems = tool.manualSteps.map((s) => `<li>${escapeHtml(s)}</li>`).join("");

    const cmdRows = tool.commands
      .map(
        (item, idx) => `
        <div class="tk-cmd-row">
          <div class="tk-cmd-info">
            <span class="tk-cmd-label">${escapeHtml(item.label)}</span>
            <code class="tk-cmd-code">${escapeHtml(item.cmd)}</code>
          </div>
          <button type="button" class="tk-inline-copy" data-copy-cmd="${idx}">复制</button>
        </div>
      `
      )
      .join("");

    els.modalBody.innerHTML = `
      <div class="tk-risk-box is-${escapeHtml(risk.tone)}">
        <span><strong>安全与隔离提示：</strong>${escapeHtml(tool.riskNote)}</span>
        <a class="tk-official-link" href="${escapeHtml(tool.officialUrl)}" target="_blank" rel="noopener noreferrer">官方项目主页 ↗</a>
      </div>

      <section class="tk-panel is-ai">
        <div class="tk-panel-head">
          <h3>交给桌面 AI 执行（日常首选）</h3>
          <button type="button" class="tk-inline-copy is-primary" id="tk-modal-copy-ai">一键复制派单口令</button>
        </div>
        <p class="tk-panel-sub">把下面口令发给桌面 AI，补上文件名或链接即可，无需自己敲命令。</p>
        <pre class="tk-prompt-box">${escapeHtml(tool.aiPrompt)}</pre>
      </section>

      <section class="tk-panel">
        <div class="tk-panel-head">
          <h3>离线人工兜底手册（没有 AI 时照着做）</h3>
        </div>
        <p class="tk-panel-sub"><strong>1. 官方安全安装（装过一次即可）</strong></p>
        <div class="tk-cmd-list">${installRows}</div>

        <p class="tk-panel-sub" style="margin-top:6px;"><strong>2. 人工执行步骤</strong></p>
        <ol class="tk-steps-list">${stepItems}</ol>

        <p class="tk-panel-sub" style="margin-top:6px;"><strong>3. 高频现成命令</strong></p>
        <div class="tk-cmd-list">${cmdRows}</div>
      </section>

      <section class="tk-panel">
        <div class="tk-panel-head">
          <h3>我的实战流程笔记</h3>
          <button type="button" class="tk-inline-copy" id="tk-copy-single-note">复制本条笔记</button>
        </div>
        <p class="tk-panel-sub">记录你自己跑通的具体步骤、常用参数或踩过的坑，自动保存在当前浏览器。</p>
        <textarea
          id="tk-note-textarea"
          class="tk-note-input"
          placeholder="例如：\n1. 先把文件复制到桌面「加工区」\n2. 我的常用输出规格 / 遇到的坑与解法..."
        >${escapeHtml(savedNote)}</textarea>
        <div class="tk-note-foot">
          <span id="tk-note-status">${noteStatusText(tool.id, savedNote)}</span>
          <span>可点顶部「导出我的流程笔记」做 Markdown 备份</span>
        </div>
      </section>
    `;

    els.backdrop.hidden = false;
    document.body.style.overflow = "hidden";
    if (pushHash !== false) {
      history.replaceState(null, "", `#${tool.id}`);
    }

    const aiCopyBtn = document.getElementById("tk-modal-copy-ai");
    if (aiCopyBtn) {
      aiCopyBtn.addEventListener("click", () => copyText(tool.aiPrompt, aiCopyBtn, "✓ 口令已复制"));
    }

    els.modalBody.querySelectorAll("[data-copy-install]").forEach((btn) => {
      const idx = Number(btn.getAttribute("data-copy-install"));
      btn.addEventListener("click", () => copyText(tool.install[idx].cmd, btn, "✓ 已复制"));
    });

    els.modalBody.querySelectorAll("[data-copy-cmd]").forEach((btn) => {
      const idx = Number(btn.getAttribute("data-copy-cmd"));
      btn.addEventListener("click", () => copyText(tool.commands[idx].cmd, btn, "✓ 已复制"));
    });

    bindModalNote(tool.id, tool.name);
  }

  function openSkillModal(skillId, pushHash) {
    const skill = SKILL_KIT.manualSkills.find((s) => s.id === skillId);
    if (!skill) return;

    state.activeId = skillId;
    state.activeKind = "skill";
    const noteKey = getSkillNoteKey(skill.id);
    const savedNote = state.notes[noteKey] || "";

    els.modalIcon.innerHTML = `
      <div class="tk-icon-tile" style="--tile-color: ${escapeHtml(skill.accent)};">
        ${ICONS[skill.icon] || ICONS.sparkles}
      </div>
    `;
    els.modalTitle.textContent = `${skill.title} (${skill.name})`;
    els.modalRisk.className = "tk-risk-badge is-skill";
    els.modalRisk.textContent = skill.platform;
    els.modalTagline.textContent = skill.tagline;

    const tipItems = (skill.tips || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("");
    const quickRows = (skill.quickPrompts || [])
      .map(
        (item, idx) => `
        <div class="tk-cmd-row">
          <div class="tk-cmd-info">
            <span class="tk-cmd-label">${escapeHtml(item.label)}</span>
            <code class="tk-cmd-code">${escapeHtml(item.cmd)}</code>
          </div>
          <button type="button" class="tk-inline-copy" data-copy-skill-quick="${idx}">复制</button>
        </div>
      `
      )
      .join("");

    els.modalBody.innerHTML = `
      <div class="tk-risk-box is-isolated">
        <span><strong>什么时候想起我：</strong>${escapeHtml(skill.whenToUse)}</span>
        <span class="tk-skill-id">${escapeHtml(skill.where)}</span>
      </div>

      <section class="tk-panel is-ai">
        <div class="tk-panel-head">
          <h3>标准呼出口令（复制发给 AI）</h3>
          <button type="button" class="tk-inline-copy is-primary" id="tk-modal-copy-skill">一键复制呼出口令</button>
        </div>
        <p class="tk-panel-sub">把口令发给支持该 Skill 的对话，补上你的具体问题或路径即可启动。</p>
        <pre class="tk-prompt-box">${escapeHtml(skill.invokePrompt)}</pre>
      </section>

      <section class="tk-panel">
        <div class="tk-panel-head">
          <h3>使用要点与快捷变体</h3>
        </div>
        <ol class="tk-steps-list">${tipItems}</ol>
        ${quickRows ? `<div class="tk-cmd-list" style="margin-top:8px;">${quickRows}</div>` : ""}
      </section>

      <section class="tk-panel">
        <div class="tk-panel-head">
          <h3>我的 Skill 使用笔记</h3>
          <button type="button" class="tk-inline-copy" id="tk-copy-single-note">复制本条笔记</button>
        </div>
        <p class="tk-panel-sub">记录这个 Skill 最顺手的问法、实测花费或踩过的坑，自动保存在当前浏览器。</p>
        <textarea
          id="tk-note-textarea"
          class="tk-note-input"
          placeholder="例如：\n1. 我最常用来审议哪类问题\n2. 哪类问题不适合用它..."
        >${escapeHtml(savedNote)}</textarea>
        <div class="tk-note-foot">
          <span id="tk-note-status">${noteStatusText(noteKey, savedNote)}</span>
          <span>可点顶部「导出我的流程笔记」做 Markdown 备份</span>
        </div>
      </section>
    `;

    els.backdrop.hidden = false;
    document.body.style.overflow = "hidden";
    if (pushHash !== false) {
      history.replaceState(null, "", `#skill:${skill.id}`);
    }

    const copyBtn = document.getElementById("tk-modal-copy-skill");
    if (copyBtn) {
      copyBtn.addEventListener("click", () => copyText(skill.invokePrompt, copyBtn, "✓ 口令已复制"));
    }

    els.modalBody.querySelectorAll("[data-copy-skill-quick]").forEach((btn) => {
      const idx = Number(btn.getAttribute("data-copy-skill-quick"));
      btn.addEventListener("click", () => copyText(skill.quickPrompts[idx].cmd, btn, "✓ 已复制"));
    });

    bindModalNote(noteKey, `${skill.title} (${skill.name})`);
  }

  function closeModal() {
    els.backdrop.hidden = true;
    document.body.style.overflow = "";
    state.activeId = null;
    state.activeKind = null;
    if (state.mode === "skills") {
      history.replaceState(null, "", "#skills");
    } else if (window.location.hash) {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  }

  function switchMode(nextMode, updateHash) {
    if (nextMode !== "tools" && nextMode !== "skills") return;
    state.mode = nextMode;
    state.query = "";
    if (els.search) els.search.value = "";
    updateSummary();
    renderHeroAndChrome();
    renderGuardrails();
    renderCategoryTabs();
    renderGrid();
    if (updateHash !== false) {
      if (nextMode === "skills") {
        history.replaceState(null, "", "#skills");
      } else if (window.location.hash) {
        history.replaceState(null, "", window.location.pathname + window.location.search);
      }
    }
  }

  function exportAllNotes() {
    const toolEntries = DATA.tools
      .map((tool) => ({ label: `${tool.name}（${getCategoryLabel(tool.category)}）`, note: (state.notes[tool.id] || "").trim() }))
      .filter((item) => item.note.length > 0);

    const skillEntries = SKILL_KIT.manualSkills
      .map((skill) => ({
        label: `AI Skill · ${skill.title} (${skill.name})`,
        note: (state.notes[getSkillNoteKey(skill.id)] || "").trim()
      }))
      .filter((item) => item.note.length > 0);

    const total = toolEntries.length + skillEntries.length;
    if (!total) {
      showToast("还没有记录个人流程笔记，点开任意卡片即可开始记录");
      return;
    }

    const lines = [
      "# 个人武器墙 · 实战流程笔记（Toolkit & Skill Kit）",
      "",
      `导出日期：${new Date().toISOString().slice(0, 10)}`,
      ""
    ];
    toolEntries.forEach(({ label, note }) => {
      lines.push(`## ${label}`, "", note, "");
    });
    skillEntries.forEach(({ label, note }) => {
      lines.push(`## ${label}`, "", note, "");
    });

    const md = lines.join("\n");
    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `bolin-toolkit-skillkit-notes-${new Date().toISOString().slice(0, 10)}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast(`已导出 ${total} 条实战流程笔记`);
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
        state.skillCategory = cat;
      } else {
        state.category = cat;
      }
      renderCategoryTabs();
      renderGrid();
    });

    els.riskFilters.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-risk]");
      if (!btn) return;
      state.risk = btn.getAttribute("data-risk");
      els.riskFilters.querySelectorAll(".tk-risk-chip").forEach((el) => {
        el.classList.toggle("is-active", el === btn);
      });
      renderGrid();
    });

    els.search.addEventListener("input", () => {
      state.query = els.search.value;
      renderGrid();
    });

    els.grid.addEventListener("click", (e) => {
      const copySkillBtn = e.target.closest('[data-action="copy-skill"]');
      if (copySkillBtn) {
        e.stopPropagation();
        const id = copySkillBtn.getAttribute("data-skill-id");
        const skill = SKILL_KIT.manualSkills.find((s) => s.id === id);
        if (skill) copyText(skill.invokePrompt, copySkillBtn, "✓ 口令已复制");
        return;
      }

      const openSkillBtn = e.target.closest('[data-action="open-skill"]');
      if (openSkillBtn) {
        e.stopPropagation();
        openSkillModal(openSkillBtn.getAttribute("data-skill-id"));
        return;
      }

      const copyBtn = e.target.closest('[data-action="copy-ai"]');
      if (copyBtn) {
        e.stopPropagation();
        const id = copyBtn.getAttribute("data-tool-id");
        const tool = DATA.tools.find((t) => t.id === id);
        if (tool) copyText(tool.aiPrompt, copyBtn, "✓ 口令已复制");
        return;
      }

      const manualBtn = e.target.closest('[data-action="open-manual"]');
      if (manualBtn) {
        e.stopPropagation();
        openToolModal(manualBtn.getAttribute("data-tool-id"));
        return;
      }

      const card = e.target.closest(".tk-card");
      if (card) {
        if (card.hasAttribute("data-skill-id")) {
          openSkillModal(card.getAttribute("data-skill-id"));
        } else if (card.hasAttribute("data-tool-id")) {
          openToolModal(card.getAttribute("data-tool-id"));
        }
      }
    });

    els.grid.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const card = e.target.closest(".tk-card");
      if (!card || e.target !== card) return;
      e.preventDefault();
      if (card.hasAttribute("data-skill-id")) {
        openSkillModal(card.getAttribute("data-skill-id"));
      } else if (card.hasAttribute("data-tool-id")) {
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

    if (els.exportBtn) {
      els.exportBtn.addEventListener("click", exportAllNotes);
    }
  }

  function init() {
    const hashRaw = decodeURIComponent(window.location.hash.replace(/^#/, ""));
    if (hashRaw === "skills" || hashRaw.startsWith("skill:")) {
      state.mode = "skills";
    }

    updateSummary();
    renderHeroAndChrome();
    renderGuardrails();
    renderCategoryTabs();
    renderGrid();
    bindEvents();

    if (hashRaw.startsWith("skill:")) {
      const skillId = hashRaw.slice(6);
      if (SKILL_KIT.manualSkills.some((s) => s.id === skillId)) {
        openSkillModal(skillId, false);
      }
    } else if (hashRaw && DATA.tools.some((t) => t.id === hashRaw)) {
      openToolModal(hashRaw, false);
    }
  }

  init();
})();
