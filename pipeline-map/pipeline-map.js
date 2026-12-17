(() => {
  const CATEGORY_LABELS = {
    content: "内容生产",
    market: "市场行情",
    macro: "宏观与事件",
    infra: "运维与工具",
  };

  const TRIGGER_LABELS = {
    hybrid: "混合协同",
    actions: "GitHub Actions",
    agent: "云端 Agent",
    manual: "手动 / 请求",
    worker: "Cloudflare Worker",
  };

  const ROLE_LABELS = {
    trigger: "1 · 触发",
    collect: "采集",
    agent: "Agent / Skill",
    transform: "校验与转换",
    publish: "发布",
    output: "产出与触达",
  };

  const state = {
    registry: null,
    statuses: new Map(),
    selectedId: null,
    category: "all",
    trigger: "all",
    query: "",
  };

  const els = {
    statPipelines: document.getElementById("stat-pipelines"),
    statWorkflows: document.getElementById("stat-workflows"),
    statScripts: document.getElementById("stat-scripts"),
    statSkills: document.getElementById("stat-skills"),
    search: document.getElementById("pm-search"),
    categoryFilters: document.getElementById("category-filters"),
    triggerFilters: document.getElementById("trigger-filters"),
    visibleCount: document.getElementById("pm-visible-count"),
    list: document.getElementById("pm-pipeline-list"),
    detail: document.getElementById("pm-detail-pane"),
    refreshBtn: document.getElementById("pm-refresh-btn"),
    lensBtn: document.getElementById("pm-lens-btn"),
    lastRefresh: document.getElementById("pm-last-refresh"),
  };

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatTimestamp(raw) {
    if (!raw) return "";
    const d = new Date(raw);
    if (Number.isNaN(d.getTime())) return String(raw);
    return d.toLocaleString("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }) + " BJT";
  }

  function buildGithubUrl(relPath) {
    const clean = relPath.split("#")[0];
    const repo = (state.registry?.repoUrl || "").replace(/\/$/, "");
    const branch = state.registry?.defaultBranch || "main";
    if (clean.endsWith("/")) {
      return `${repo}/tree/${branch}/${clean}`;
    }
    return `${repo}/blob/${branch}/${clean}`;
  }

  function buildSiteUrl(pagePath) {
    return `../${pagePath}`;
  }

  function collectUniqueAssets(pipelines, key) {
    const set = new Set();
    for (const p of pipelines) {
      for (const item of p[key] || []) set.add(item);
    }
    return set;
  }

  function parseStatusPayload(source, payload) {
    if (!payload || typeof payload !== "object") {
      return { tone: "neutral", label: "无回执", detail: "" };
    }

    if (source.type === "receipt-v2") {
      const result = String(payload.result || "unknown").toLowerCase();
      const ts =
        payload.timestamps?.completedAt ||
        payload.timestamps?.publishedAt ||
        payload.timestamps?.startedAt;
      const timeLabel = formatTimestamp(ts);
      const errMsg =
        payload.stages?.collection?.details?.message ||
        payload.stages?.validation?.details?.message ||
        "";
      if (result === "success" || result === "published") {
        return {
          tone: "ok",
          label: "最近成功",
          detail: `${timeLabel} · runId: ${payload.runId || "-"}`,
        };
      }
      if (result === "unchanged") {
        return {
          tone: "warn",
          label: "源无更新",
          detail: `${timeLabel} · 已检查并保持最新`,
        };
      }
      if (result === "failed" || result === "error") {
        return {
          tone: "fail",
          label: "最近失败",
          detail: `${timeLabel}${errMsg ? ` · ${errMsg}` : ""}`,
        };
      }
      return { tone: "neutral", label: result, detail: timeLabel };
    }

    if (source.type === "run-status") {
      const status = String(payload.status || "unknown").toLowerCase();
      const ts = formatTimestamp(payload.updatedAt);
      const reason = payload.reasonCode ? ` · ${payload.reasonCode}` : "";
      if (status === "success") {
        return {
          tone: "ok",
          label: `成功 (${payload.asOf || payload.runDate || ""})`,
          detail: `${ts}${reason}`,
        };
      }
      if (status === "failed") {
        return { tone: "fail", label: "最近失败", detail: `${ts}${reason}` };
      }
      return { tone: "neutral", label: status, detail: ts };
    }

    // data-timestamp fallback (supports camelCase and snake_case fields across repo JSONs)
    const rawTs =
      payload.publishedAt ||
      payload.updatedAt ||
      payload.checked_at ||
      payload.updated_at ||
      payload.generatedAt ||
      payload.fetchedAt ||
      payload.asOf ||
      payload.reportDate ||
      payload.lastUpdated ||
      payload.latest?.date ||
      payload.meta?.updatedAt ||
      payload.meta?.generatedAt ||
      "";
    if (rawTs) {
      const dateTag = payload.reportDate || payload.latest?.date || payload.asOf || "";
      const label = dateTag ? `已更新 (${dateTag})` : "数据就绪";
      return {
        tone: "ok",
        label,
        detail: `最近更新：${formatTimestamp(rawTs)}`,
      };
    }
    return { tone: "neutral", label: "静态数据", detail: source.path };
  }

  async function fetchLiveStatuses(pipelines, cacheBust = "") {
    const suffix = cacheBust ? `?t=${encodeURIComponent(cacheBust)}` : "";
    await Promise.all(
      pipelines.map(async (p) => {
        if (!p.statusSource?.path) return;
        try {
          const resp = await fetch(`../${p.statusSource.path}${suffix}`, {
            cache: "no-store",
          });
          if (!resp.ok) return;
          const json = await resp.json();
          state.statuses.set(p.id, parseStatusPayload(p.statusSource, json));
        } catch {
          // Ignore network errors when viewing offline/file://
        }
      })
    );
  }

  function pipelineMatches(p) {
    if (state.category !== "all" && p.category !== state.category) return false;
    if (state.trigger !== "all" && p.triggerMode !== state.trigger) return false;
    const q = state.query.trim().toLowerCase();
    if (!q) return true;
    const haystack = [
      p.id,
      p.name,
      p.summary,
      p.schedule,
      ...(p.workflows || []),
      ...(p.skills || []),
      ...(p.scripts || []),
      ...(p.dataFiles || []),
      ...(p.branches || []),
      ...(p.pages || []),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  }

  function renderStats() {
    const pipelines = state.registry.pipelines;
    els.statPipelines.textContent = String(pipelines.length);
    els.statWorkflows.textContent = String(
      collectUniqueAssets(pipelines, "workflows").size
    );
    els.statScripts.textContent = String(
      collectUniqueAssets(pipelines, "scripts").size
    );
    els.statSkills.textContent = String(
      collectUniqueAssets(pipelines, "skills").size
    );
  }

  function renderList() {
    const visible = state.registry.pipelines.filter(pipelineMatches);
    els.visibleCount.textContent = `${visible.length} / ${state.registry.pipelines.length}`;

    if (!visible.length) {
      els.list.innerHTML =
        '<p class="pm-empty">没有匹配的链路，试试清空筛选条件或换个文件名关键词。</p>';
      els.detail.innerHTML =
        '<p class="pm-empty">当前筛选条件下无匹配链路。</p>';
      return;
    }

    if (!visible.some((p) => p.id === state.selectedId)) {
      state.selectedId = visible[0].id;
    }

    els.list.innerHTML = visible
      .map((p) => {
        const st = state.statuses.get(p.id);
        const statusBadge = st
          ? `<span class="pm-badge pm-badge-${st.tone}">${escapeHtml(st.label)}</span>`
          : `<span class="pm-badge pm-badge-neutral">${escapeHtml(TRIGGER_LABELS[p.triggerMode] || p.triggerMode)}</span>`;
        const selectedClass = p.id === state.selectedId ? " is-selected" : "";
        return `
          <button type="button" class="pm-item${selectedClass}" data-id="${escapeHtml(p.id)}">
            <div class="pm-item-top">
              <span class="pm-item-title">${escapeHtml(p.name)}</span>
              ${statusBadge}
            </div>
            <div class="pm-item-meta">
              <span>${escapeHtml(CATEGORY_LABELS[p.category] || p.category)}</span>
              <span>·</span>
              <span>${p.workflows.length} yml</span>
              <span>·</span>
              <span>${p.scripts.length} 脚本</span>
              ${p.skills.length ? `<span>· ${p.skills.length} skill</span>` : ""}
            </div>
          </button>
        `;
      })
      .join("");

    els.list.querySelectorAll(".pm-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedId = btn.dataset.id;
        renderList();
        renderDetail();
      });
    });

    renderDetail();
  }

  function renderFileChip(path, isPage = false) {
    const q = state.query.trim().toLowerCase();
    const isMatch = q && path.toLowerCase().includes(q);
    const href = isPage ? buildSiteUrl(path) : buildGithubUrl(path);
    const label = isPage ? `↗ ${path}` : path.split("/").slice(-1)[0] || path;
    const title = isPage ? `打开站内页面：${path}` : `在 GitHub 查看：${path}`;
    return `<a class="pm-file-link${isMatch ? " is-match" : ""}" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(title)}">${escapeHtml(label)}</a>`;
  }

  function renderDetail() {
    const p = state.registry.pipelines.find((x) => x.id === state.selectedId);
    if (!p) return;

    const st = state.statuses.get(p.id);
    const statusHtml = st
      ? `
        <div class="pm-status-box${st.tone === "fail" ? " is-fail" : ""}">
          <div>
            <span class="pm-badge pm-badge-${st.tone}">${escapeHtml(st.label)}</span>
            <span style="margin-left:8px;font-weight:600;">实时运行状态</span>
          </div>
          <div class="pm-status-detail">${escapeHtml(st.detail || p.statusSource?.path || "")}</div>
        </div>
      `
      : "";

    const flowHtml = (p.stages || [])
      .map((stage, idx) => {
        const arrow = idx > 0 ? '<div class="pm-stage-arrow" aria-hidden="true">→</div>' : "";
        const branchPill = stage.branch
          ? `<span class="pm-branch-pill">branch: ${escapeHtml(stage.branch)}</span>`
          : "";
        const filesHtml = (stage.files || [])
          .map((f) => renderFileChip(f, false))
          .join("");
        return `
          ${arrow}
          <article class="pm-stage" data-role="${escapeHtml(stage.role || "output")}">
            <span class="pm-stage-role">${escapeHtml(ROLE_LABELS[stage.role] || stage.role || "阶段")}</span>
            <strong class="pm-stage-label">${escapeHtml(stage.label)}</strong>
            <p class="pm-stage-detail">${escapeHtml(stage.detail)}</p>
            ${branchPill}
            <div class="pm-file-list">${filesHtml}</div>
          </article>
        `;
      })
      .join("");

    const primaryWorkflow = (p.workflows || [])[0];
    const runActionHtml = primaryWorkflow
      ? `<a class="pm-run-btn" href="${escapeHtml(state.registry.repoUrl)}/actions/workflows/${escapeHtml(primaryWorkflow.split("/").pop())}" target="_blank" rel="noopener noreferrer" title="打开该链路的 GitHub Actions 页面以手动触发运行">▶ 去 Actions 手动运行</a>`
      : "";

    els.detail.innerHTML = `
      <div class="pm-detail-header">
        <div>
          <p class="pm-eyebrow">${escapeHtml(p.id)} · ${escapeHtml(CATEGORY_LABELS[p.category] || p.category)}</p>
          <h2>${escapeHtml(p.name)}</h2>
          <p class="pm-detail-summary">${escapeHtml(p.summary)}</p>
          <div class="pm-schedule-line">调度：${escapeHtml(p.schedule)}</div>
        </div>
        <div class="pm-header-actions">
          ${runActionHtml}
          <span class="pm-badge pm-badge-neutral">${escapeHtml(TRIGGER_LABELS[p.triggerMode] || p.triggerMode)}</span>
        </div>
      </div>

      ${statusHtml}

      <div>
        <h3 class="pm-section-title">端到端执行链路（点击文件直达 GitHub）</h3>
        <div class="pm-flow">${flowHtml}</div>
      </div>
    `;
  }

  function syncFilterChips() {
    els.categoryFilters.querySelectorAll(".pm-chip").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.category === state.category);
    });
    els.triggerFilters.querySelectorAll(".pm-chip").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.trigger === state.trigger);
    });
  }

  function updateRefreshStamp() {
    if (!els.lastRefresh) return;
    const now = new Date().toLocaleTimeString("zh-CN", {
      timeZone: "Asia/Shanghai",
      hour12: false,
    });
    els.lastRefresh.textContent = `已同步 ${now} BJT`;
  }

  async function refreshAll(isManual = false) {
    if (els.refreshBtn) {
      els.refreshBtn.disabled = true;
      els.refreshBtn.textContent = "↻ 刷新中...";
    }
    const bust = String(Date.now());
    try {
      const resp = await fetch(`../data/pipeline-registry.json?t=${bust}`, {
        cache: "no-store",
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.registry = await resp.json();
      renderStats();
      if (!isManual) {
        renderList();
      }
      await fetchLiveStatuses(state.registry.pipelines, bust);
      renderList();
      updateRefreshStamp();
    } catch (err) {
      els.list.innerHTML = `<p class="pm-empty">加载 pipeline-registry.json 失败：${escapeHtml(err.message)}</p>`;
    } finally {
      if (els.refreshBtn) {
        els.refreshBtn.disabled = false;
        els.refreshBtn.textContent = "↻ 刷新状态";
      }
    }
  }

  let lensResetTimer = null;

  function buildLensPrompt() {
    const pipelines = state.registry?.pipelines || [];
    const current = pipelines.find((p) => p.id === state.selectedId);
    if (current) {
      const workflows = Array.from(new Set(current.workflows || []));
      const skills = Array.from(new Set(current.skills || []));
      const scripts = Array.from(new Set(current.scripts || []));
      const groups = [];
      if (workflows.length > 0) groups.push(`Workflow：${workflows.join("、")}`);
      if (skills.length > 0) groups.push(`Skill：${skills.join("、")}`);
      if (scripts.length > 0) groups.push(`脚本：${scripts.join("、")}`);

      let fileHint = "";
      if (groups.length > 0) {
        fileHint = `（${groups.join("；")}）`;
      } else {
        const stageFiles = Array.from(
          new Set((current.stages || []).flatMap((s) => s.files || []))
        );
        if (stageFiles.length > 0) {
          fileHint = `（相关文件：${stageFiles.join("、")}）`;
        }
      }
      return `请使用 code-business-lens（代码业务透视仪）透视「${current.name}」这条链路的业务逻辑、可调旋钮与潜在隐患${fileHint}。`;
    }
    return "请使用 code-business-lens（代码业务透视仪）帮我分析这段代码/文件的业务逻辑、可调旋钮与潜在隐患：";
  }

  async function copyTextToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    if (!ok) {
      throw new Error("copy failed");
    }
  }

  async function handleLensCopy() {
    if (!els.lensBtn) return;
    const promptText = buildLensPrompt();
    try {
      await copyTextToClipboard(promptText);
      els.lensBtn.classList.add("is-copied");
      els.lensBtn.textContent = "✓ 已复制透视口令";
    } catch {
      window.prompt("请手动复制以下透视口令：", promptText);
      return;
    }
    if (lensResetTimer) clearTimeout(lensResetTimer);
    lensResetTimer = setTimeout(() => {
      if (!els.lensBtn) return;
      els.lensBtn.classList.remove("is-copied");
      els.lensBtn.textContent = "代码业务透视仪";
    }, 2000);
  }

  function bindEvents() {
    if (els.lensBtn) {
      els.lensBtn.addEventListener("click", () => {
        handleLensCopy();
      });
    }

    if (els.refreshBtn) {
      els.refreshBtn.addEventListener("click", () => {
        refreshAll(true);
      });
    }

    els.search.addEventListener("input", (e) => {
      state.query = e.target.value;
      renderList();
    });

    els.categoryFilters.addEventListener("click", (e) => {
      const btn = e.target.closest(".pm-chip");
      if (!btn) return;
      state.category = btn.dataset.category;
      syncFilterChips();
      renderList();
    });

    els.triggerFilters.addEventListener("click", (e) => {
      const btn = e.target.closest(".pm-chip");
      if (!btn) return;
      state.trigger = btn.dataset.trigger;
      syncFilterChips();
      renderList();
    });
  }

  async function init() {
    bindEvents();
    await refreshAll(false);
  }

  init();
})();
