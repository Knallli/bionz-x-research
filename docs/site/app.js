(() => {
  "use strict";

  document.documentElement.classList.add("js");

  let DATA = null;
  const state = {
    labTab: "tasks",
    taskMode: "tracks",
    skill: "ALL",
    offlineOnly: true,
    frontierState: "ACTIVE",
    frontierArea: "ALL",
    activeShardTarget: "viewunified2",
    activeShardDomain: null,
    activeLayer: "soc-mmio",
    kmTab: "areas",
    socFilter: "ALL",
    osTab: "powershell",
    homeOs: "unix",
    modalSelectedIdx: 0,
    modalItems: [],
  };

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function ghBlob(path) {
    const clean = String(path || "").replace(/^\/+/, "");
    return `${DATA.meta.repo_url}/blob/main/${clean}`;
  }

  function stateBadgeClass(st) {
    if (st === "done" || st === "verified" || st === "COMPLETE") return "badge-green";
    if (st === "open" || st === "not-started" || st === "reference") return "badge-amber";
    if (st === "in-progress" || st === "research-qemu") return "badge-cyan";
    if (st === "blocked-on-user-go") return "badge-red";
    return "badge-muted";
  }

  async function copyText(text, btn) {
    try {
      await navigator.clipboard.writeText(text);
      const old = btn.textContent;
      btn.textContent = "Copied";
      setTimeout(() => { btn.textContent = old; }, 1400);
    } catch {
      btn.textContent = "Press Ctrl+C";
    }
  }

  function bindCopyButtons(root = document) {
    root.querySelectorAll("[data-copy]").forEach((btn) => {
      if (btn.dataset.copyBound) return;
      btn.dataset.copyBound = "1";
      btn.addEventListener("click", () => copyText(btn.getAttribute("data-copy"), btn));
    });
  }

  /* ---- Home: Pick Your Path + Drawer ---- */
  function openPathDrawer(pathId) {
    const item = (DATA.paths || []).find((p) => p.id === pathId);
    const backdrop = $("#path-drawer-backdrop");
    if (!item || !backdrop) return;
    const idx = (DATA.paths || []).indexOf(item);
    $("#drawer-icon").textContent = `Path ${String(idx + 1).padStart(2, "0")}`;
    $("#drawer-title").textContent = item.title;
    $("#drawer-tagline").textContent = item.tagline;
    $("#drawer-what").textContent = item.what;
    $("#drawer-cmd").textContent = item.command;
    $("#drawer-copy-btn").setAttribute("data-copy", item.command);
    $("#drawer-start-link").href = ghBlob(item.start_doc);
    backdrop.classList.remove("hidden");
    $("#drawer-close-btn").focus();
  }

  function closePathDrawer() {
    const backdrop = $("#path-drawer-backdrop");
    if (backdrop) backdrop.classList.add("hidden");
  }

  function renderPaths() {
    const grid = $("#paths-grid");
    if (!grid) return;
    grid.innerHTML = (DATA.paths || []).map((p, i) => `
      <button type="button" class="path-card" data-path-id="${esc(p.id)}">
        <span class="path-tag" aria-hidden="true">${String(i + 1).padStart(2, "0")}</span>
        <h3>${esc(p.title)}</h3>
        <p>${esc(p.tagline)}</p>
        <span class="path-go" aria-hidden="true">First step &rarr;</span>
      </button>
    `).join("");

    $$("#paths-grid .path-card").forEach((btn) => {
      btn.addEventListener("click", () => openPathDrawer(btn.getAttribute("data-path-id")));
    });

    $("#drawer-close-btn")?.addEventListener("click", closePathDrawer);
    $("#path-drawer-backdrop")?.addEventListener("click", (e) => {
      if (e.target.id === "path-drawer-backdrop") closePathDrawer();
    });
    bindCopyButtons($("#path-drawer"));
  }

  /* ---- Shared chrome: theme toggle + shortcut label ---- */
  function initChrome() {
    const root = document.documentElement;
    const toggle = $("#theme-toggle");
    if (toggle) {
      toggle.addEventListener("click", () => {
        const current = root.getAttribute("data-theme")
          || (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
        const next = current === "dark" ? "light" : "dark";
        root.setAttribute("data-theme", next);
        try { localStorage.setItem("bx-theme", next); } catch { /* storage unavailable */ }
      });
    }
    const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
    $$("[data-kbd]").forEach((k) => { k.textContent = isMac ? "⌘K" : "Ctrl K"; });
  }

  /* ---- Home: Start in 2 minutes + Scroll Reveal ---- */
  function initHomeExtras() {
    const setupPre = $("#home-setup-code");
    const copyBtn = $("#home-copy-btn");
    if (setupPre && copyBtn) {
      const snippets = {
        unix: "git clone https://github.com/ivica00/bionz-x-research.git\ncd bionz-x-research\npip install -r requirements.txt\npython -m unittest discover -s tests -q",
        win: "git clone https://github.com/ivica00/bionz-x-research.git\ncd bionz-x-research\npython -m pip install -r requirements.txt\npython -m unittest discover -s tests -q",
      };
      $$("[data-home-os]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.homeOs = btn.getAttribute("data-home-os");
          $$("[data-home-os]").forEach((b) => {
            const active = b === btn;
            b.classList.toggle("active", active);
            b.setAttribute("aria-selected", active ? "true" : "false");
          });
          const code = snippets[state.homeOs];
          setupPre.querySelector("code").textContent = code;
          copyBtn.setAttribute("data-copy", code);
        });
      });
      bindCopyButtons($("#start"));
    }

    const reveals = $$(".reveal");
    if (!reveals.length) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced || !("IntersectionObserver" in window)) {
      reveals.forEach((el) => el.classList.add("in"));
      return;
    }
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("in");
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0, rootMargin: "0px 0px -8% 0px" });
    reveals.forEach((el) => io.observe(el));
  }

  /* ---- Lab: Tabs ---- */
  function setLabTab(tabName) {
    if (!$("#lab-tabs")) return;
    state.labTab = tabName;
    $$("#lab-tabs .lab-tab").forEach((b) => {
      const active = b.getAttribute("data-lab-tab") === tabName;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", active ? "true" : "false");
    });
    $$(".tab-panel").forEach((p) => {
      p.classList.toggle("hidden", p.getAttribute("data-tab") !== tabName);
    });
  }

  function hydrateHero() {
    if (!$("#latest-milestone-box")) return;
    const lat = DATA.meta.latest;
    if ($("#latest-tier")) $("#latest-tier").textContent = lat.tier;
    if ($("#latest-title")) {
      $("#latest-title").innerHTML = `<a href="${esc(ghBlob(lat.path))}" target="_blank" rel="noopener">${esc(lat.evidence_id)}</a>: ${esc(lat.title)}`;
    }
    if ($("#latest-demonstrated")) $("#latest-demonstrated").textContent = lat.demonstrated;
    if ($("#latest-boundary")) $("#latest-boundary").textContent = lat.boundary;
    if ($("#frontiers-count-badge")) $("#frontiers-count-badge").textContent = String(DATA.meta.summary_counts.frontiers_total);

    const areaSel = $("#frontier-area-filter");
    if (areaSel && areaSel.options.length <= 1) {
      DATA.areas.forEach((a) => {
        const opt = document.createElement("option");
        opt.value = a.name;
        opt.textContent = `${a.name} (${a.evidence_records} E-IDs)`;
        areaSel.appendChild(opt);
      });
    }
  }

  function renderTasks() {
    const container = $("#tasks-container");
    if (!container) return;
    const isFrontiers = state.taskMode === "frontiers";
    $("#frontier-state-filter").classList.toggle("hidden", !isFrontiers);
    $("#frontier-area-filter").classList.toggle("hidden", !isFrontiers);
    $("#offline-toggle-wrap").classList.toggle("hidden", isFrontiers);
    $("#skill-pills").classList.toggle("hidden", isFrontiers);

    if (!isFrontiers) {
      const tracks = DATA.tracks.filter((t) => {
        if (state.offlineOnly && !t.offline_capable) return false;
        if (state.skill !== "ALL" && !t.skills.includes(state.skill)) return false;
        return true;
      });
      if (!tracks.length) {
        container.innerHTML = `<p class="muted">No curated tracks match this filter. Try selecting "All Skills".</p>`;
        return;
      }
      container.innerHTML = tracks.map((t) => {
        const skills = t.skills.map((s) => `<span class="badge badge-info">${esc(s)}</span>`).join("");
        const files = t.files.map((f) => `<a class="file-chip" href="${esc(ghBlob(f))}" target="_blank" rel="noopener">${esc(f)}</a>`).join("");
        return `
          <article class="task-card">
            <div class="task-card-top">
              <h3>${esc(t.title)}</h3>
              <span class="badge ${t.difficulty === "starter" ? "badge-green" : (t.difficulty === "intermediate" ? "badge-cyan" : "badge-amber")}">${esc(t.difficulty)}</span>
            </div>
            <p class="small">${esc(t.summary)}</p>
            <div class="tag-row">
              ${t.offline_capable ? `<span class="badge badge-green">100% Offline</span>` : ""}
              ${skills}
            </div>
            <details class="card-details">
              <summary>Details</summary>
              <div class="card-details-body">
                <div class="task-boundary"><strong>Open boundary:</strong> ${esc(t.boundary)}</div>
                <div class="file-links">${files}</div>
                <div class="cmd-box">
                  <span>${esc(t.command)}</span>
                  <button type="button" class="copy-btn" data-copy="${esc(t.command)}">Copy</button>
                </div>
              </div>
            </details>
          </article>
        `;
      }).join("");
      bindCopyButtons(container);
      return;
    }

    const activeStates = new Set(["open", "not-started", "in-progress"]);
    const frontiers = DATA.frontiers.filter((f) => {
      if (state.frontierState === "ACTIVE" && !activeStates.has(f.state)) return false;
      if (state.frontierState !== "ACTIVE" && state.frontierState !== "ALL" && f.state !== state.frontierState) return false;
      if (state.frontierArea !== "ALL" && f.area !== state.frontierArea) return false;
      return true;
    });

    if (!frontiers.length) {
      container.innerHTML = `<p class="muted">No frontiers match the selected state and area.</p>`;
      return;
    }
    container.innerHTML = frontiers.map((f) => {
      const evs = (f.evidence || []).slice(0, 4).map((e) => `<span class="badge badge-muted">${esc(e)}</span>`).join("");
      const areaLink = `${DATA.meta.repo_url}/blob/main/docs/map/${esc(f.area)}.md`;
      return `
        <article class="task-card">
          <div class="task-card-top">
            <h3><span class="mono text-cyan">${esc(f.area)}:${esc(f.id)}</span> &mdash; ${esc(f.title)}</h3>
            <span class="badge ${stateBadgeClass(f.state)}">${esc(f.state)}</span>
          </div>
          <details class="card-details">
            <summary>Details</summary>
            <div class="card-details-body">
              ${f.next ? `<div class="task-boundary"><strong>Next step:</strong> ${esc(f.next)}</div>` : ""}
              <div class="tag-row">${evs}</div>
              <div class="file-links">
                <a class="file-chip" href="${areaLink}" target="_blank" rel="noopener">docs/map/${esc(f.area)}.md</a>
              </div>
            </div>
          </details>
        </article>
      `;
    }).join("");
  }

  function renderShards() {
    if (!$("#shard-overview")) return;
    const target = DATA.shard_targets.find((t) => t.id === state.activeShardTarget) || DATA.shard_targets[0];
    if (!target) return;
    $$("#shard-tabs .shard-tab").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-shard") === target.id);
    });

    const metricHtml = target.metrics.map((m) => `
      <div class="metric-item">
        <div class="metric-item-top">
          <strong>${esc(m.label)}</strong>
          <span class="mono">${m.maturity_pct.toFixed(2)}% (w=${m.weight_pct}%)</span>
        </div>
        <div class="bar-track" title="Maturity: ${m.maturity_pct.toFixed(2)}%">
          <div class="bar-fill bar-spec" style="width:${Math.min(100, m.maturity_pct)}%"></div>
        </div>
        <div class="metric-n mono">n = ${m.denominator.toLocaleString()}</div>
      </div>
    `).join("");

    $("#shard-overview").innerHTML = `
      <div class="shard-overview-head">
        <div>
          <h3>${esc(target.name)}</h3>
          <p class="muted small">${esc(target.subtitle)}</p>
          <p class="mono muted small">sha256:${esc(target.image_sha256.slice(0, 16))}&hellip; &middot; ${target.image_bytes.toLocaleString()} B &middot; <a href="${esc(ghBlob(target.research_map_doc))}" target="_blank" rel="noopener">${esc(target.research_map_doc)}</a></p>
        </div>
        <div class="shard-big-pct">${target.overall_pct.toFixed(2)}%</div>
      </div>
      <div class="metric-rows">${metricHtml}</div>
    `;

    if (!state.activeShardDomain || !target.domains.some((d) => d.id === state.activeShardDomain)) {
      state.activeShardDomain = target.domains[0]?.id || null;
    }

    $("#shard-domains").innerHTML = target.domains.map((d) => {
      const fn = d.function_states || {};
      const tot = d.functions_total || 1;
      const specW = fn.SPEC_READY ? (fn.SPEC_READY / tot) * 100 : d.maturity_pct;
      const decW = fn.DECOMPILED ? (fn.DECOMPILED / tot) * 100 : 0;
      const locW = fn.LOCATED ? (fn.LOCATED / tot) * 100 : 0;
      const activeCls = d.id === state.activeShardDomain ? "active" : "";
      return `
        <button type="button" class="shard-row ${activeCls}" data-domain="${esc(d.id)}">
          <span class="mono text-cyan"><strong>${esc(d.id)}</strong></span>
          <span>${esc(d.title)}</span>
          <span class="bar-track">
            <span class="bar-fill bar-spec" style="width:${specW}%"></span>
            <span class="bar-fill bar-dec" style="width:${decW}%"></span>
            <span class="bar-fill bar-loc" style="width:${locW}%"></span>
          </span>
          <span class="pct">${d.maturity_pct.toFixed(1)}%</span>
        </button>
      `;
    }).join("");

    $$("#shard-domains .shard-row").forEach((row) => {
      row.addEventListener("click", () => {
        state.activeShardDomain = row.getAttribute("data-domain");
        renderShards();
      });
    });

    const dom = target.domains.find((d) => d.id === state.activeShardDomain) || target.domains[0];
    if (dom) {
      const counts = Object.entries(dom.summary_counts || {})
        .map(([k, v]) => `<div><span>${esc(k)}</span><strong>${Number(v).toLocaleString()}</strong></div>`)
        .join("");
      const fnHtml = Object.keys(dom.function_states || {}).length
        ? `<div class="inspector-block">
            <strong>Function states</strong>
            <div class="inspector-list">
              ${Object.entries(dom.function_states).map(([k, v]) => `<div><span class="mono">${esc(k)}</span><strong>${Number(v).toLocaleString()}</strong></div>`).join("")}
            </div>
          </div>`
        : "";
      $("#shard-inspector").innerHTML = `
        <span class="badge badge-cyan">Domain ${esc(dom.id)} &middot; Phase ${esc(dom.phase)} (${esc(dom.milestone)})</span>
        <h3 class="inspector-title">${esc(dom.title)}</h3>
        <p class="inspector-big">${dom.maturity_pct.toFixed(2)}% <span class="muted small">maturity</span></p>
        <div class="inspector-list">${counts}</div>
        ${fnHtml}
        <div class="file-links inspector-block">
          <a class="file-chip" href="${esc(ghBlob(dom.shard_path))}" target="_blank" rel="noopener">${esc(dom.shard_path)}</a>
          <a class="file-chip" href="${esc(ghBlob(target.research_map_doc))}" target="_blank" rel="noopener">Research map guide</a>
        </div>
      `;
    }
  }

  function renderArchitecture() {
    if (!$("#arch-inspector")) return;
    const layer = DATA.architecture_layers.find((l) => l.id === state.activeLayer) || DATA.architecture_layers[0];
    if (!layer) return;
    $$("#arch-svg .arch-node").forEach((n) => {
      n.classList.toggle("active", n.getAttribute("data-layer") === layer.id);
    });
    const paths = layer.paths.map((p) => `<a class="file-chip" href="${esc(ghBlob(p))}" target="_blank" rel="noopener">${esc(p)}</a>`).join("");
    const areas = layer.linked_areas.map((a) => `<a class="badge badge-info" href="${esc(ghBlob(`docs/map/${a}.md`))}" target="_blank" rel="noopener">${esc(a)}</a>`).join("");
    $("#arch-inspector").innerHTML = `
      <span class="badge badge-accent">Stack layer</span>
      <h3 class="inspector-title">${esc(layer.title)}</h3>
      <p class="mono muted small">${esc(layer.subtitle)}</p>
      <div class="inspector-block">
        <strong>QEMU machine</strong>
        <p>${esc(layer.qemu_status)}</p>
      </div>
      <div class="inspector-block">
        <strong>Unicorn engine</strong>
        <p>${esc(layer.unicorn_status)}</p>
      </div>
      <div class="inspector-block">
        <strong>Source &amp; documentation</strong>
        <div class="file-links">${paths}</div>
      </div>
      <div class="inspector-block">
        <strong>Knowledge map areas</strong>
        <div class="tag-row">${areas}</div>
      </div>
    `;
  }

  function searchKnowledgeBase(query) {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    const results = [];

    for (const h of DATA.hazards) {
      const hay = `${h.id} ${h.area} ${h.title} ${h.effect} ${h.rule}`.toLowerCase();
      if (hay.includes(q)) {
        results.push({ type: "HAZARD", badge: "badge-red", title: `${h.area}:${h.id} — ${h.title}`, sub: h.rule, url: ghBlob(`docs/map/${h.area}.md`) });
      }
    }
    for (const f of DATA.frontiers) {
      const hay = `${f.id} ${f.area} ${f.title} ${f.next} ${f.evidence.join(" ")}`.toLowerCase();
      if (hay.includes(q)) {
        results.push({ type: `FRONTIER (${f.state})`, badge: stateBadgeClass(f.state), title: `${f.area}:${f.id} — ${f.title}`, sub: f.next || f.area_title, url: ghBlob(`docs/map/${f.area}.md`) });
      }
    }
    for (const e of DATA.entities) {
      const hay = `${e.id} ${e.name} ${e.address || ""} ${e.aliases.join(" ")} ${e.area}`.toLowerCase();
      if (hay.includes(q)) {
        results.push({ type: `ENTITY (${e.kind})`, badge: "badge-cyan", title: `${e.name}${e.address ? ` [${e.address}]` : ""}`, sub: `${e.id} in ${e.area} (${e.active_count} active claims)`, url: ghBlob(e.doc.split("#")[0]) });
      }
    }
    for (const r of DATA.evidence_records) {
      const hay = `${r.id} ${r.file} ${r.areas.join(" ")}`.toLowerCase();
      if (hay.includes(q)) {
        results.push({ type: "EVIDENCE", badge: "badge-info", title: `${r.id} — ${r.file}`, sub: `Areas: ${r.areas.join(", ")}`, url: ghBlob(r.path) });
      }
    }
    return results.slice(0, 40);
  }

  function renderKnowledge() {
    if (!$("#km-panel-areas")) return;
    $$("[data-km-tab]").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-km-tab") === state.kmTab);
    });
    ["areas", "hazards", "search", "retracted"].forEach((t) => {
      $(`#km-panel-${t}`).classList.toggle("hidden", state.kmTab !== t);
    });

    $("#km-panel-areas").innerHTML = `<div class="areas-grid">${DATA.areas.map((a) => `
      <article class="area-card">
        <div class="task-card-top">
          <a href="${esc(ghBlob(a.doc))}" target="_blank" rel="noopener"><strong>${esc(a.name)}</strong></a>
          <span class="mono muted small">${a.evidence_records} E-IDs</span>
        </div>
        <p>${esc(a.title)}</p>
        <div class="tag-row">
          <span class="badge badge-info">${a.entities} entities</span>
          <span class="badge badge-green">${a.active_claims} claims</span>
          ${a.hazards ? `<span class="badge badge-red">${a.hazards} hazards</span>` : ""}
        </div>
        <div class="muted small mono">Deep reviewed: ${a.deep_reviewed}/${a.evidence_records} &middot; ${esc(a.reviewed)}</div>
      </article>
    `).join("")}</div>`;

    $("#km-panel-hazards").innerHTML = `<div class="hazards-list">${DATA.hazards.map((h) => `
      <article class="hazard-card">
        <div class="task-card-top">
          <strong><span class="mono text-red">${esc(h.area)}:${esc(h.id)}</span> &mdash; ${esc(h.title)}</strong>
          <a class="file-chip" href="${esc(ghBlob(`docs/map/${h.area}.md`))}" target="_blank" rel="noopener">${esc(h.area)}</a>
        </div>
        <p><strong>Observed effect:</strong> ${esc(h.effect)}</p>
        <p class="rule"><strong>Mandatory rule:</strong> ${esc(h.rule)}</p>
      </article>
    `).join("")}</div>`;

    $("#km-panel-retracted").innerHTML = `<div class="hazards-list">${DATA.inactive_claims.map((c) => `
      <article class="retracted-card">
        <div class="task-card-top">
          <span class="mono">${esc(c.area)}:${esc(c.id)}</span>
          <span class="badge badge-red">${esc(c.status)}</span>
        </div>
        <p class="retracted-text">${esc(c.text)}</p>
        ${c.superseded_by ? `<div class="small">Superseded by: <strong class="mono">${esc(c.superseded_by)}</strong></div>` : ""}
      </article>
    `).join("")}</div>`;
  }

  function renderTargetsAndTelemetry() {
    if (!$("#targets-grid")) return;
    const filtered = DATA.targets.filter((t) => state.socFilter === "ALL" || t.soc === state.socFilter);
    $("#targets-grid").innerHTML = filtered.map((t) => `
      <article class="target-card">
        <div class="task-card-top">
          <h3>${esc(t.model_name)}</h3>
          <span class="badge ${stateBadgeClass(t.status)}">${esc(t.status)}</span>
        </div>
        <div class="tag-row">
          <span class="badge">${esc(t.soc)}</span>
          <span class="mono muted small">FW ${esc(t.firmware_version)}</span>
        </div>
        <div class="kv"><strong>Kernel</strong> <span class="mono">${esc(t.kernel_version)}</span></div>
        <div class="kv"><strong>USB</strong> <span class="mono">${esc(t.usb_summary)}</span></div>
        ${t.boundaries.length ? `<div class="task-boundary">${esc(t.boundaries[0])}</div>` : ""}
        <div class="file-links">
          <a class="file-chip" href="${esc(ghBlob(t.profile_source))}" target="_blank" rel="noopener">${esc(t.profile_source)}</a>
        </div>
      </article>
    `).join("");

    const pts = DATA.test_history;
    if (pts.length && $("#test-chart-wrap")) {
      const w = 540, h = 190, padL = 44, padR = 16, padT = 16, padB = 28;
      const maxT = Math.max(...pts.map((p) => p.total), 100);
      const xAt = (i) => padL + (i / Math.max(1, pts.length - 1)) * (w - padL - padR);
      const yAt = (v) => h - padB - (v / maxT) * (h - padT - padB);
      const poly = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.total).toFixed(1)}`).join(" ");
      const dots = pts.map((p, i) => `
        <circle class="chart-dot" cx="${xAt(i).toFixed(1)}" cy="${yAt(p.total).toFixed(1)}" r="3.5" data-idx="${i}" />
      `).join("");
      const base = h - padB;
      const area = `${xAt(0).toFixed(1)},${base} ${poly} ${xAt(pts.length - 1).toFixed(1)},${base}`;
      const midY = yAt(maxT / 2).toFixed(1);
      $("#test-chart-wrap").innerHTML = `
        <svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Offline test suite growth chart">
          <line x1="${padL}" y1="${padT}" x2="${w - padR}" y2="${padT}" class="chart-grid" />
          <line x1="${padL}" y1="${midY}" x2="${w - padR}" y2="${midY}" class="chart-grid" />
          <line x1="${padL}" y1="${base}" x2="${w - padR}" y2="${base}" class="chart-axis" />
          <text x="${padL - 6}" y="${padT + 3}" text-anchor="end" class="chart-label">${maxT.toLocaleString()}</text>
          <text x="${padL - 6}" y="${base + 3}" text-anchor="end" class="chart-label">0</text>
          <text x="${padL}" y="${h - 8}" class="chart-label">${esc(pts[0].date)}</text>
          <text x="${w - padR}" y="${h - 8}" text-anchor="end" class="chart-label">${esc(pts[pts.length - 1].date)}</text>
          <polygon class="chart-area" points="${area}" />
          <polyline class="chart-line" points="${poly}" />
          ${dots}
        </svg>
      `;
      $$("#test-chart-wrap .chart-dot").forEach((dot) => {
        const show = () => {
          const p = pts[Number(dot.getAttribute("data-idx"))];
          $$("#test-chart-wrap .chart-dot").forEach((d) => d.classList.toggle("active", d === dot));
          $("#test-chart-tooltip").innerHTML = `<strong class="mono">${esc(p.date)}</strong> &middot; <strong class="mono">${p.total.toLocaleString()}</strong> tests (+${p.delta}) &middot; <span class="mono">${esc(p.evidence_id)}</span> &mdash; ${esc(p.milestone)}`;
        };
        dot.addEventListener("mouseenter", show);
        dot.addEventListener("click", show);
      });
    }

    if ($("#inventory-bars")) {
      $("#inventory-bars").innerHTML = DATA.inventories.map((inv) => {
        const mapped = inv.verified + inv.decoded + inv.boundary;
        const pct = inv.total > 0 ? (mapped / inv.total) * 100 : 0;
        return `
          <div>
            <div class="inv-row-top">
              <span>${esc(inv.title)}</span>
              <span class="mono">${mapped}/${inv.total.toLocaleString()} (${pct.toFixed(1)}%)</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill bar-spec" style="width:${inv.total ? (inv.verified / inv.total) * 100 : 0}%"></div>
              <div class="bar-fill bar-dec" style="width:${inv.total ? (inv.decoded / inv.total) * 100 : 0}%"></div>
              <div class="bar-fill bar-loc" style="width:${inv.total ? (inv.boundary / inv.total) * 100 : 0}%"></div>
            </div>
          </div>
        `;
      }).join("");
    }
  }

  function renderRecipes() {
    if (!$("#recipes-grid")) return;
    $("#recipes-grid").innerHTML = DATA.onboarding_recipes.map((r) => {
      const code = state.osTab === "powershell" ? r.powershell : r.bash;
      return `
        <article class="recipe-card">
          <div class="task-card-top">
            <h3>${esc(r.title)}</h3>
            <button type="button" class="copy-btn" data-copy="${esc(code)}">Copy</button>
          </div>
          <p class="small muted">${esc(r.description)}</p>
          <pre class="recipe-pre"><code>${esc(code)}</code></pre>
        </article>
      `;
    }).join("");
    bindCopyButtons($("#recipes-grid"));
  }

  function renderModalResults(query) {
    const box = $("#modal-search-results");
    if (!box) return;
    const items = query.trim() ? searchKnowledgeBase(query) : DATA.frontiers.slice(0, 12).map((f) => ({
      type: `FRONTIER (${f.state})`,
      badge: stateBadgeClass(f.state),
      title: `${f.area}:${f.id} — ${f.title}`,
      sub: f.next || f.area_title,
      url: ghBlob(`docs/map/${f.area}.md`),
    }));
    state.modalItems = items;
    state.modalSelectedIdx = 0;
    if (!items.length) {
      box.innerHTML = `<p class="empty-note">No matching entities, addresses, frontiers, hazards, or evidence records.</p>`;
      return;
    }
    box.innerHTML = items.map((it, idx) => `
      <a class="search-hit ${idx === 0 ? "selected" : ""}" href="${esc(it.url)}" target="_blank" rel="noopener">
        <div class="hit-top">
          <strong>${esc(it.title)}</strong>
          <span class="badge ${it.badge}">${esc(it.type)}</span>
        </div>
        <span class="small muted">${esc(it.sub)}</span>
      </a>
    `).join("");
  }

  function openSearchModal() {
    const modal = $("#search-modal");
    if (!modal) return;
    modal.classList.remove("hidden");
    const input = $("#modal-search-input");
    input.focus();
    renderModalResults(input.value);
  }

  function closeSearchModal() {
    $("#search-modal")?.classList.add("hidden");
  }

  function applyHash() {
    const hash = window.location.hash.replace(/^#/, "");
    if (!hash) return;
    if (hash.startsWith("tab=")) {
      const tab = hash.slice(4);
      if (["tasks", "shards", "architecture", "knowledge", "platforms", "setup"].includes(tab)) {
        setLabTab(tab);
      }
    } else if (hash.startsWith("shard=")) {
      const target = hash.slice(6);
      setLabTab("shards");
      if (DATA.shard_targets.some((t) => t.id === target)) {
        state.activeShardTarget = target;
        renderShards();
      }
    } else if (hash.startsWith("arch=")) {
      const layer = hash.slice(5);
      setLabTab("architecture");
      if (DATA.architecture_layers.some((l) => l.id === layer)) {
        state.activeLayer = layer;
        renderArchitecture();
      }
    }
  }

  function wireEvents() {
    $$("#lab-tabs .lab-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tab = btn.getAttribute("data-lab-tab");
        setLabTab(tab);
        window.history.replaceState(null, "", `#tab=${tab}`);
      });
    });

    $$("[data-task-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.taskMode = btn.getAttribute("data-task-mode");
        $$("[data-task-mode]").forEach((b) => b.classList.toggle("active", b === btn));
        renderTasks();
      });
    });
    $$("#skill-pills .pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.skill = btn.getAttribute("data-skill");
        $$("#skill-pills .pill-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderTasks();
      });
    });
    $("#offline-only-toggle")?.addEventListener("change", (e) => {
      state.offlineOnly = e.target.checked;
      renderTasks();
    });
    $("#frontier-state-filter")?.addEventListener("change", (e) => {
      state.frontierState = e.target.value;
      renderTasks();
    });
    $("#frontier-area-filter")?.addEventListener("change", (e) => {
      state.frontierArea = e.target.value;
      renderTasks();
    });

    $$("#shard-tabs .shard-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeShardTarget = btn.getAttribute("data-shard");
        state.activeShardDomain = null;
        window.history.replaceState(null, "", `#shard=${state.activeShardTarget}`);
        renderShards();
      });
    });

    $$("#arch-svg .arch-node").forEach((node) => {
      const select = () => {
        state.activeLayer = node.getAttribute("data-layer");
        renderArchitecture();
      };
      node.addEventListener("click", select);
      node.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(); }
      });
    });

    $$("[data-km-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.kmTab = btn.getAttribute("data-km-tab");
        renderKnowledge();
      });
    });
    $("#km-inline-input")?.addEventListener("input", (e) => {
      const items = searchKnowledgeBase(e.target.value);
      const out = $("#km-inline-results");
      if (!e.target.value.trim()) {
        out.innerHTML = `<p class="muted small">Type an address (e.g. <code>0x602b253c</code>), E-ID (<code>E9315</code>), symbol, or keyword.</p>`;
        return;
      }
      out.innerHTML = items.length ? items.map((it) => `
        <a class="search-hit" href="${esc(it.url)}" target="_blank" rel="noopener">
          <div class="hit-top">
            <strong>${esc(it.title)}</strong>
            <span class="badge ${it.badge}">${esc(it.type)}</span>
          </div>
          <span class="small muted">${esc(it.sub)}</span>
        </a>
      `).join("") : `<p class="muted small">No matches found.</p>`;
    });

    $$("#soc-filters .pill-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.socFilter = btn.getAttribute("data-soc");
        $$("#soc-filters .pill-btn").forEach((b) => b.classList.toggle("active", b === btn));
        renderTargetsAndTelemetry();
      });
    });

    $$("[data-os]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.osTab = btn.getAttribute("data-os");
        $$("[data-os]").forEach((b) => b.classList.toggle("active", b === btn));
        renderRecipes();
      });
    });

    $("#open-search-btn")?.addEventListener("click", openSearchModal);
    $("#close-search-btn")?.addEventListener("click", closeSearchModal);
    $("#search-modal")?.addEventListener("click", (e) => {
      if (e.target.id === "search-modal") closeSearchModal();
    });
    $("#modal-search-input")?.addEventListener("input", (e) => renderModalResults(e.target.value));

    document.addEventListener("keydown", (e) => {
      const modalOpen = $("#search-modal") && !$("#search-modal").classList.contains("hidden");
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        modalOpen ? closeSearchModal() : openSearchModal();
      } else if (e.key === "/" && !modalOpen && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
        e.preventDefault();
        openSearchModal();
      } else if (e.key === "Escape") {
        if (modalOpen) closeSearchModal();
        closePathDrawer();
      } else if (modalOpen && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault();
        const hits = $$("#modal-search-results .search-hit");
        if (!hits.length) return;
        state.modalSelectedIdx = (state.modalSelectedIdx + (e.key === "ArrowDown" ? 1 : -1) + hits.length) % hits.length;
        hits.forEach((el, i) => el.classList.toggle("selected", i === state.modalSelectedIdx));
        hits[state.modalSelectedIdx].scrollIntoView({ block: "nearest" });
      } else if (modalOpen && e.key === "Enter") {
        const hits = $$("#modal-search-results .search-hit");
        if (hits[state.modalSelectedIdx]) hits[state.modalSelectedIdx].click();
      }
    });

    window.addEventListener("hashchange", applyHash);
  }

  async function init() {
    initChrome();
    initHomeExtras();
    try {
      const res = await fetch("./site-data.json");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      DATA = await res.json();
      renderPaths();
      hydrateHero();
      renderTasks();
      renderShards();
      renderArchitecture();
      renderKnowledge();
      renderTargetsAndTelemetry();
      renderRecipes();
      wireEvents();
      applyHash();
    } catch (err) {
      if ($("#tasks-container")) {
        $("#tasks-container").innerHTML = `<p class="text-red">Failed to load site-data.json (${esc(err.message)}).</p>`;
      }
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
