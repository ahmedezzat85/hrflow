// Analytics hub (D-069): the gallery home, the report list, search and Customize.
// Every report is registered once below; the gallery, the list, search and Customize all read this list.
// What the user switched on, pinned and moved is kept in this browser only. Hiding a report here is not
// security: each report's endpoint keeps its own permission check.
(function () {
  "use strict";

  // To add a report: add an entry here, add its page section, and teach AnalyticsPage.selectTab to open it.
  const REPORTS = [
    { id: "income", title: "Egypt income", group: "Money in", icon: "fa-hand-holding-dollar", permission: "finance.report.read", defaultOn: true, scope: "Egypt entity only",
      desc: "Every source of money into the Egypt entity, tied to the Local profit and loss." },
    { id: "revenue", title: "Revenue", group: "Money in", icon: "fa-chart-column", permission: "finance.report.read", defaultOn: true,
      desc: "Money received by period, product and customer." },
    { id: "compare", title: "Compare", group: "Money in", icon: "fa-scale-balanced", permission: "finance.report.read", defaultOn: true,
      desc: "Any two periods side by side." },
    { id: "performance", title: "Sales performance", group: "Sales team", icon: "fa-trophy", permission: "finance.commission.read", defaultOn: true,
      desc: "Who collected what, and how it splits across the team." },
    { id: "commissions", title: "Commissions", group: "Sales team", icon: "fa-file-invoice-dollar", permission: "finance.commission.read", defaultOn: true,
      desc: "Monthly and quarterly statements, owed and paid." },
  ];
  const GROUP_ORDER = ["Money in", "Sales team"];
  const STORE_KEY = "hrflow.analytics.hub.v1";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => (window.AnalyticsPage ? window.AnalyticsPage.esc(v) : String(v ?? ""));
  const byId = (id) => REPORTS.find((r) => r.id === id);
  const canOpen = (r) => typeof SessionInfo === "undefined" || SessionInfo.hasPermission(r.permission);

  const state = { prefs: null, active: null, wired: false, found: [], cursor: 0 };

  // ---------- preferences ----------
  function blank() { return { enabled: {}, pinned: [], group: {}, order: [], folded: {} }; }
  function loadPrefs() {
    if (state.prefs) return state.prefs;
    let p = null;
    try { p = JSON.parse(localStorage.getItem(STORE_KEY) || "null"); } catch (e) { p = null; }
    state.prefs = Object.assign(blank(), p && typeof p === "object" ? p : {});
    return state.prefs;
  }
  function savePrefs() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(state.prefs)); } catch (e) { /* private mode: keep working in memory */ }
  }
  const isOn = (r) => (r.id in loadPrefs().enabled ? !!loadPrefs().enabled[r.id] : r.defaultOn);
  const groupOf = (r) => loadPrefs().group[r.id] || r.group;
  const isPinned = (r) => loadPrefs().pinned.includes(r.id);

  function ordered() {
    const order = loadPrefs().order;
    const rank = (r) => { const i = order.indexOf(r.id); return i < 0 ? order.length + REPORTS.indexOf(r) : i; };
    return REPORTS.filter(canOpen).sort((a, b) => rank(a) - rank(b));
  }
  function groupNames(list) {
    const seen = [];
    GROUP_ORDER.concat(list.map(groupOf)).forEach((g) => { if (!seen.includes(g)) seen.push(g); });
    return seen.filter((g) => list.some((r) => groupOf(r) === g));
  }

  // ---------- gallery ----------
  function card(r, opts) {
    const off = opts && opts.off;
    const action = off
      ? `<button type="button" class="btn btn-outline btn-sm" data-switch-on="${esc(r.id)}"><i class="fa-solid fa-plus" aria-hidden="true"></i> Switch on</button>`
      : `<span class="fv-hub-card__open">Open <i class="fa-solid fa-arrow-right" aria-hidden="true"></i></span>`;
    const pin = !off && isPinned(r) ? `<i class="fa-solid fa-thumbtack fv-hub-card__pin" aria-label="Pinned"></i>` : "";
    const tag = off ? "div" : "button";
    const attrs = off ? "" : ` type="button" data-report="${esc(r.id)}"`;
    return `<${tag} class="fv-card fv-hub-card${off ? " is-off" : ""}"${attrs}>
      <span class="fv-hub-card__top"><span class="fv-hub-card__icon"><i class="fa-solid ${esc(r.icon)}" aria-hidden="true"></i></span><span class="fv-hub-card__name">${esc(r.title)}</span>${pin}</span>
      <span class="fv-hub-card__desc">${esc(r.desc)}</span>
      ${off ? "" : `<span class="fv-hub-preview" data-preview="${esc(r.id)}" aria-hidden="true"><span class="fv-hub-preview__wait"></span></span>`}
      <span class="fv-hub-card__foot">${action}</span>
    </${tag}>`;
  }
  function section(title, hint, cards) {
    return `<section class="fv-hub-group"><div class="fv-hub-group__head"><h2 class="fv-an-title">${esc(title)}</h2><span class="fv-sub">${esc(hint)}</span></div><div class="fv-hub-cards">${cards}</div></section>`;
  }
  function renderHome() {
    const all = ordered();
    const on = all.filter(isOn);
    const off = all.filter((r) => !isOn(r));
    let html = "";
    const pinned = on.filter(isPinned);
    if (pinned.length) html += section("Pinned", "Your daily reports", pinned.map((r) => card(r)).join(""));
    const rest = on.filter((r) => !isPinned(r));
    groupNames(rest).forEach((g) => {
      const rows = rest.filter((r) => groupOf(r) === g);
      html += section(g, `${rows.length} ${rows.length === 1 ? "report" : "reports"}`, rows.map((r) => card(r)).join(""));
    });
    if (!on.length) {
      html += `<div class="fv-callout fv-callout--info"><span>Nothing is switched on yet. Open Customize to choose your reports.</span></div>`;
    }
    if (off.length) html += section("Available to add", "Hidden until you switch them on", off.map((r) => card(r, { off: true })).join(""));
    $("analyticsHomeBody").innerHTML = html;
    if (window.AnalyticsPreviews) window.AnalyticsPreviews.fill($("analyticsHomeBody"));
  }

  // ---------- report list ----------
  function renderRail() {
    const on = ordered().filter(isOn);
    const rail = $("analyticsRail");
    const filter = (rail.querySelector("#analyticsRailFind") || {}).value || "";
    const q = filter.trim().toLowerCase();
    const shown = q ? on.filter((r) => (r.title + " " + r.desc + " " + groupOf(r)).toLowerCase().includes(q)) : on;
    const item = (r) => `<button type="button" class="fv-hub-rail__item${r.id === state.active ? " is-active" : ""}" data-report="${esc(r.id)}"${r.id === state.active ? ' aria-current="page"' : ""}><i class="fa-solid ${esc(r.icon)}" aria-hidden="true"></i><span>${esc(r.title)}</span></button>`;
    let groups = "";
    const pinned = shown.filter(isPinned);
    const block = (name, rows, key) => {
      const folded = !q && !!loadPrefs().folded[key];
      return `<div class="fv-hub-rail__group"><button type="button" class="fv-hub-rail__label" data-fold="${esc(key)}" aria-expanded="${!folded}"><i class="fa-solid ${folded ? "fa-chevron-right" : "fa-chevron-down"}" aria-hidden="true"></i>${esc(name)}</button>${folded ? "" : rows.map(item).join("")}</div>`;
    };
    if (pinned.length) groups += block("Pinned", pinned, "~pinned");
    const rest = shown.filter((r) => !isPinned(r));
    groupNames(rest).forEach((g) => { groups += block(g, rest.filter((r) => groupOf(r) === g), g); });
    if (!shown.length) groups = `<p class="fv-sub fv-hub-rail__none">No report matches.</p>`;
    rail.innerHTML = `<button type="button" class="fv-hub-rail__home" id="analyticsRailHome"><i class="fa-solid fa-table-cells-large" aria-hidden="true"></i>All reports</button>
      <label class="fv-hub-rail__find"><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i><input id="analyticsRailFind" type="search" placeholder="Find a report" aria-label="Find a report" value="${esc(filter)}"></label>
      ${groups}
      <button type="button" class="fv-hub-rail__custom" data-open-customize><i class="fa-solid fa-sliders" aria-hidden="true"></i>Customize</button>`;
    if (filter) { const f = rail.querySelector("#analyticsRailFind"); f.focus(); f.setSelectionRange(filter.length, filter.length); }
  }

  function renderHeader() {
    const r = byId(state.active);
    if (!r) return;
    $("analyticsReportTitle").innerHTML = `${esc(r.title)}${r.scope ? ` <span class="badge-pill pill-info fv-hub-scope">${esc(r.scope)}</span>` : ""}`;
    $("analyticsCrumb").innerHTML = `<button type="button" class="fv-hub-crumb__link" id="analyticsCrumbHome">Analytics</button><i class="fa-solid fa-chevron-right" aria-hidden="true"></i><span>${esc(groupOf(r))}</span><i class="fa-solid fa-chevron-right" aria-hidden="true"></i><strong>${esc(r.title)}</strong>`;
    const pinned = isPinned(r);
    const pin = $("analyticsPinBtn");
    pin.setAttribute("aria-pressed", String(pinned));
    pin.classList.toggle("btn-fill", pinned);
    pin.classList.toggle("btn-outline", !pinned);
    pin.querySelector("span").textContent = pinned ? "Pinned" : "Pin";
  }

  // ---------- views ----------
  function setParams(list) { if (window.Router && typeof Router.setParams === "function") Router.setParams(list, ["a-finance-analytics"], true); }
  function show(report) {
    $("analyticsHome").style.display = report ? "none" : "";
    $("analyticsReport").style.display = report ? "" : "none";
  }
  function home() {
    state.active = null;
    show(false);
    renderHome();
    setParams([]);
    return Promise.resolve();
  }
  function open(id) {
    const r = byId(id);
    if (!r || !canOpen(r)) return home();
    state.active = r.id;
    show(true);
    $("analyticsRail").classList.remove("is-open");
    $("analyticsRailToggle").setAttribute("aria-expanded", "false");
    renderRail();
    renderHeader();
    setParams([r.id]);
    return window.AnalyticsPage.selectTab(r.id);
  }
  function refresh() {
    if (state.active) { renderRail(); renderHeader(); } else renderHome();
  }

  // ---------- search (Ctrl K) ----------
  function renderFound() {
    const q = ($("analyticsSearchInput").value || "").trim().toLowerCase();
    const on = ordered().filter(isOn);
    state.found = q ? on.filter((r) => (r.title + " " + r.desc + " " + groupOf(r)).toLowerCase().includes(q)) : on;
    state.cursor = Math.min(state.cursor, Math.max(0, state.found.length - 1));
    $("analyticsSearchList").innerHTML = state.found.length
      ? state.found.map((r, i) => `<button type="button" role="option" class="fv-hub-palette__row${i === state.cursor ? " is-active" : ""}" aria-selected="${i === state.cursor}" data-found="${esc(r.id)}"><i class="fa-solid ${esc(r.icon)}" aria-hidden="true"></i><span class="fv-hub-palette__title">${esc(r.title)}</span><span class="fv-sub">${esc(r.desc)}</span><span class="fv-hub-palette__group">${esc(groupOf(r))}</span></button>`).join("")
      : `<p class="fv-sub fv-hub-palette__none">No report matches.</p>`;
  }
  function openSearch() {
    $("analyticsSearchInput").value = "";
    state.cursor = 0;
    renderFound();
    openModal("analyticsSearchModal");
    setTimeout(() => $("analyticsSearchInput").focus(), 120);
  }
  function pick(id) { closeModal("analyticsSearchModal"); open(id); }

  // ---------- Customize ----------
  function renderCustomize() {
    const all = ordered();
    const groups = groupNames(all.concat([]));
    $("analyticsCustomizeList").innerHTML = groupNames(all).map((g) => {
      const rows = all.filter((r) => groupOf(r) === g);
      return `<div class="fv-hub-custom__group"><div class="fv-hub-custom__label">${esc(g)}</div>${rows.map((r, i) => `
        <div class="fv-hub-custom__row" data-row="${esc(r.id)}">
          <span class="fv-hub-card__icon"><i class="fa-solid ${esc(r.icon)}" aria-hidden="true"></i></span>
          <span class="fv-hub-custom__text"><strong>${esc(r.title)}</strong><span class="fv-sub">${esc(r.desc)}</span></span>
          <span class="fv-hub-custom__ctl"><select class="fv-select" data-group-of="${esc(r.id)}" aria-label="Group for ${esc(r.title)}">${groups.map((n) => `<option${n === g ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>
          <button type="button" class="btn btn-outline btn-sm" data-move="${esc(r.id)}" data-dir="-1" aria-label="Move ${esc(r.title)} up"${i === 0 ? " disabled" : ""}><i class="fa-solid fa-arrow-up" aria-hidden="true"></i></button>
          <button type="button" class="btn btn-outline btn-sm" data-move="${esc(r.id)}" data-dir="1" aria-label="Move ${esc(r.title)} down"${i === rows.length - 1 ? " disabled" : ""}><i class="fa-solid fa-arrow-down" aria-hidden="true"></i></button>
          <button type="button" class="btn btn-outline btn-sm${isPinned(r) ? " is-pinned" : ""}" data-pin="${esc(r.id)}" aria-pressed="${isPinned(r)}" aria-label="Pin ${esc(r.title)}"><i class="fa-solid fa-thumbtack" aria-hidden="true"></i></button>
          <label class="fv-hub-switch"><input type="checkbox" role="switch" data-enable="${esc(r.id)}"${isOn(r) ? " checked" : ""} aria-label="Show ${esc(r.title)}"><span aria-hidden="true"></span></label></span>
        </div>`).join("")}</div>`;
    }).join("");
  }
  function openCustomize() { renderCustomize(); openModal("analyticsCustomizeModal"); }

  function setOrder(id, dir) {
    const p = loadPrefs();
    const all = ordered();
    const r = byId(id);
    const peers = all.filter((x) => groupOf(x) === groupOf(r));
    const i = peers.indexOf(r);
    const other = peers[i + dir];
    if (!other) return;
    const ids = all.map((x) => x.id);
    const a = ids.indexOf(r.id), b = ids.indexOf(other.id);
    ids[a] = other.id; ids[b] = r.id;
    p.order = ids;
  }

  // ---------- wiring ----------
  function wire() {
    if (state.wired) return;
    state.wired = true;
    const root = $("a-finance-analytics");
    root.addEventListener("click", (ev) => {
      const t = ev.target;
      const on = t.closest("[data-switch-on]");
      if (on) { loadPrefs().enabled[on.dataset.switchOn] = true; savePrefs(); renderHome(); return; }
      const rep = t.closest("[data-report]");
      if (rep) { open(rep.dataset.report); return; }
      const fold = t.closest("[data-fold]");
      if (fold) { const p = loadPrefs(); p.folded[fold.dataset.fold] = !p.folded[fold.dataset.fold]; savePrefs(); renderRail(); return; }
      if (t.closest("#analyticsRailHome") || t.closest("#analyticsCrumbHome")) { home(); return; }
      if (t.closest("[data-open-customize]") || t.closest("#analyticsCustomizeBtn")) { openCustomize(); return; }
      if (t.closest("#analyticsSearchBtn")) { openSearch(); return; }
      if (t.closest("#analyticsRailToggle")) {
        const rail = $("analyticsRail");
        const next = !rail.classList.contains("is-open");
        rail.classList.toggle("is-open", next);
        $("analyticsRailToggle").setAttribute("aria-expanded", String(next));
        return;
      }
      if (t.closest("#analyticsPinBtn") && state.active) {
        const p = loadPrefs();
        p.pinned = isPinned(byId(state.active)) ? p.pinned.filter((x) => x !== state.active) : p.pinned.concat(state.active);
        savePrefs(); renderHeader(); renderRail();
      }
    });
    root.addEventListener("input", (ev) => { if (ev.target.id === "analyticsRailFind") renderRail(); });

    $("analyticsSearchInput").addEventListener("input", () => { state.cursor = 0; renderFound(); });
    $("analyticsSearchInput").addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        const n = state.found.length;
        if (n) state.cursor = (state.cursor + (ev.key === "ArrowDown" ? 1 : n - 1)) % n;
        renderFound();
      } else if (ev.key === "Enter" && state.found[state.cursor]) { ev.preventDefault(); pick(state.found[state.cursor].id); }
    });
    $("analyticsSearchList").addEventListener("click", (ev) => { const b = ev.target.closest("[data-found]"); if (b) pick(b.dataset.found); });

    const list = $("analyticsCustomizeList");
    list.addEventListener("change", (ev) => {
      const p = loadPrefs();
      if (ev.target.dataset.enable) p.enabled[ev.target.dataset.enable] = ev.target.checked;
      else if (ev.target.dataset.groupOf) p.group[ev.target.dataset.groupOf] = ev.target.value;
      else return;
      savePrefs(); renderCustomize(); refresh();
    });
    list.addEventListener("click", (ev) => {
      const p = loadPrefs();
      const mv = ev.target.closest("[data-move]");
      const pin = ev.target.closest("[data-pin]");
      if (mv) setOrder(mv.dataset.move, Number(mv.dataset.dir));
      else if (pin) p.pinned = p.pinned.includes(pin.dataset.pin) ? p.pinned.filter((x) => x !== pin.dataset.pin) : p.pinned.concat(pin.dataset.pin);
      else return;
      savePrefs(); renderCustomize(); refresh();
    });
    $("analyticsCustomizeReset").addEventListener("click", () => { state.prefs = blank(); savePrefs(); renderCustomize(); refresh(); });

    // On this page Ctrl K searches reports. Capture and stop, or the app's general search opens on top of it.
    window.addEventListener("keydown", (ev) => {
      if (!(ev.ctrlKey || ev.metaKey) || ev.key.toLowerCase() !== "k") return;
      if (!root.classList.contains("active")) return;
      ev.preventDefault();
      ev.stopImmediatePropagation();
      openSearch();
    }, true);
  }

  window.AnalyticsHub = { REPORTS, open, home, wire, refresh, isOn };
})();
