(function () {
  "use strict";

  const DATA = window.BOLIN_TOOLKIT_DATA;
  if (!DATA) return;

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
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17l10-10"/><path d="M9 7h8v8"/><rect x="4" y="14" width="6" height="6" rx="1.5"/></svg>'
  };

  const state = {
    category: "all",
    risk: "all",
    query: "",
    activeToolId: null,
    notes: loadNotes()
  };

  const els = {
    totalCount: document.getElementById("tk-total-count"),
    notesCount: document.getElementById("tk-notes-count"),
    guardrails: document.getElementById("tk-guardrails"),
    catTabs: document.getElementById("tk-cat-tabs"),
    riskFilters: document.getElementById("tk-risk-filters"),
    search: document.getElementById("tk-search"),
    visibleLabel: document.getElementById("tk-visible-label"),
    grid: document.getElementById("tk-grid"),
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
    try {
      window.localStorage.setItem(NOTES_STORAGE_KEY, JSON.stringify(state.notes));
    } catch (_) {
      showToast("浏览器本地存储不可用，建议直接复制备份笔记");
    }
    updateSummary();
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
    els.totalCount.textContent = String(DATA.tools.length);
    const notedCount = Object.values(state.notes).filter((v) => String(v || "").trim().length > 0).length;
    els.notesCount.textContent = String(notedCount);
  }

  function renderGuardrails() {
    els.guardrails.innerHTML = DATA.safetyRules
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

  function renderGrid() {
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

  function openToolModal(toolId, pushHash) {
    const tool = DATA.tools.find((t) => t.id === toolId);
    if (!tool) return;

    state.activeToolId = toolId;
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
          <span id="tk-note-status">${savedNote.trim() ? "已自动保存在本地浏览器" : "输入后自动保存（仅存在本机，不上传公开仓库）"}</span>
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

    const noteEl = document.getElementById("tk-note-textarea");
    const statusEl = document.getElementById("tk-note-status");
    if (noteEl) {
      noteEl.addEventListener("input", () => {
        const val = noteEl.value;
        if (val.trim()) {
          state.notes[tool.id] = val;
        } else {
          delete state.notes[tool.id];
        }
        saveNotes();
        renderGrid();
        if (statusEl) {
          statusEl.textContent = val.trim() ? "已自动保存 ✓" : "已清空";
        }
      });
    }

    const singleNoteCopyBtn = document.getElementById("tk-copy-single-note");
    if (singleNoteCopyBtn) {
      singleNoteCopyBtn.addEventListener("click", () => {
        const currentText = (state.notes[tool.id] || "").trim();
        if (!currentText) {
          showToast("这条工具还没有写笔记");
          return;
        }
        copyText(`## ${tool.name} 实战流程\n\n${currentText}\n`, singleNoteCopyBtn, "✓ 已复制");
      });
    }
  }

  function closeToolModal() {
    els.backdrop.hidden = true;
    document.body.style.overflow = "";
    state.activeToolId = null;
    if (window.location.hash) {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  }

  function exportAllNotes() {
    const entries = DATA.tools
      .map((tool) => ({ tool, note: (state.notes[tool.id] || "").trim() }))
      .filter((item) => item.note.length > 0);

    if (!entries.length) {
      showToast("还没有记录个人流程笔记，点开任意工具卡片即可开始记录");
      return;
    }

    const lines = [
      "# 个人本地工具箱 · 实战流程笔记",
      "",
      `导出日期：${new Date().toISOString().slice(0, 10)}`,
      ""
    ];
    entries.forEach(({ tool, note }) => {
      lines.push(`## ${tool.name}（${getCategoryLabel(tool.category)}）`, "", note, "");
    });

    const md = lines.join("\n");
    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `local-toolkit-notes-${new Date().toISOString().slice(0, 10)}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    showToast(`已导出 ${entries.length} 条工具流程笔记`);
  }

  function bindEvents() {
    els.catTabs.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-cat]");
      if (!btn) return;
      state.category = btn.getAttribute("data-cat");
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
        openToolModal(card.getAttribute("data-tool-id"));
      }
    });

    els.grid.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const card = e.target.closest(".tk-card");
      if (!card || e.target !== card) return;
      e.preventDefault();
      openToolModal(card.getAttribute("data-tool-id"));
    });

    els.modalClose.addEventListener("click", closeToolModal);
    els.backdrop.addEventListener("click", (e) => {
      if (e.target === els.backdrop) closeToolModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !els.backdrop.hidden) closeToolModal();
    });

    if (els.exportBtn) {
      els.exportBtn.addEventListener("click", exportAllNotes);
    }
  }

  function init() {
    updateSummary();
    renderGuardrails();
    renderCategoryTabs();
    renderGrid();
    bindEvents();

    const hashId = decodeURIComponent(window.location.hash.replace(/^#/, ""));
    if (hashId && DATA.tools.some((t) => t.id === hashId)) {
      openToolModal(hashId, false);
    }
  }

  init();
})();
