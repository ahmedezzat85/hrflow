// Analytics hub (D-069): the home page, the report list in the navigation panel, search and Customize.
// Every report is registered once below; the gallery, the list, search and Customize all read this list.
// What the user switched on, pinned and moved is kept in this browser only. Hiding a report here is not
// security: each report's endpoint keeps its own permission check.
(function () {
  "use strict";

  // To add a report: add an entry here, add its page section, and teach AnalyticsPage.selectTab to open it.
  const REPORTS = [
    { id: "income", title: "Egypt income", group: "Money in", icon: "fa-download", permission: "finance.report.read", defaultOn: true, scope: "Egypt entity only", badge: "Egypt", isNew: true,
      desc: "Every source of money into the Egypt entity, tied to the Local profit and loss.", short: "Money in by source, Egypt entity" },
    { id: "revenue", title: "Revenue", group: "Money in", icon: "fa-chart-column", permission: "finance.report.read", defaultOn: true,
      desc: "Counted revenue by period, product and customer.", short: "Counted revenue" },
    { id: "compare", title: "Compare", group: "Money in", icon: "fa-arrows-up-down", permission: "finance.report.read", defaultOn: true,
      desc: "Any two periods, side by side.", short: "Two periods side by side" },
    { id: "performance", title: "Sales performance", group: "Sales team", icon: "fa-users", permission: "finance.commission.read", defaultOn: true, tint: "violet",
      desc: "Who collected what, and how it splits across the team.", short: "Who collected what" },
    { id: "commissions", title: "Commissions", group: "Sales team", icon: "fa-coins", permission: "finance.commission.read", defaultOn: true, tint: "violet",
      desc: "Monthly and quarterly statements, owed and paid.", short: "Statements, owed and paid" },
    { id: "cash", title: "Cash position", group: "Cash and profit", icon: "fa-wallet", permission: "finance.report.read", defaultOn: false, scope: "All accounts",
      desc: "Cash on hand by account, and the money in and out.", short: "Cash on hand, in and out" },
    { id: "pnl", title: "Profit and loss summary", group: "Cash and profit", icon: "fa-scale-balanced", permission: "finance.report.read", defaultOn: false, scope: "Egypt entity only",
      desc: "Revenue, expenses and profit for the Egypt entity.", short: "Revenue, expenses, profit" },
    { id: "spend", title: "Spend by category", group: "Spend and tax", icon: "fa-chart-pie", permission: "finance.report.read", defaultOn: false, scope: "Egypt entity only",
      desc: "Where the money went, by category, against another period.", short: "Where the money went" },
    { id: "tax", title: "Tax and statutory", group: "Spend and tax", icon: "fa-landmark", permission: "finance.report.read", defaultOn: false, scope: "Egypt entity only",
      desc: "Income tax and social insurance remitted, and what is still open.", short: "Remitted and still to pay" },
  ];
  const GROUP_ORDER = ["Money in", "Cash and profit", "Spend and tax", "Sales team"];
  const STORE_KEY = "hrflow.analytics.hub.v1";
  const DEFAULT_PINS = ["income", "revenue", "commissions"];
  const RAIL_PINS_FROM = 7; // with a handful of reports a Pinned group in the list only repeats them

  const $ = (id) => document.getElementById(id);
  const esc = (v) => (window.AnalyticsPage ? window.AnalyticsPage.esc(v) : String(v ?? ""));
  const byId = (id) => REPORTS.find((r) => r.id === id);
  const canOpen = (r) => typeof SessionInfo === "undefined" || SessionInfo.hasPermission(r.permission);

  const state = { prefs: null, active: null, customizing: false, dragged: null, wired: false, found: [], cursor: 0 };

  // ---------- preferences ----------
  function blank() { return { enabled: {}, pinned: DEFAULT_PINS.slice(), group: {}, order: [], folded: {} }; }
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
  const tile = (r) => `<span class="fv-hub-card__icon${r.tint ? ` fv-hub-card__icon--${r.tint}` : ""}"><i class="fa-solid ${esc(r.icon)}" aria-hidden="true"></i></span>`;
  function card(r, opts) {
    const off = opts && opts.off;
    const badge = !off && r.isNew ? '<span class="badge-pill pill-info fv-hub-card__new">New</span>' : "";
    const pin = !off && isPinned(r) ? `<i class="fa-solid fa-thumbtack fv-hub-card__pin${badge ? "" : " fv-hub-card__pin--end"}" aria-label="Pinned"></i>` : "";
    const foot = off
      ? `<button type="button" class="btn btn-outline btn-sm" data-switch-on="${esc(r.id)}"><i class="fa-solid fa-plus" aria-hidden="true"></i> Switch on</button>`
      : `<span class="fv-hub-preview${r.tint ? ` fv-hub-preview--${esc(r.tint)}` : ""}" data-preview="${esc(r.id)}" aria-hidden="true"></span><span class="fv-hub-card__open">Open</span>`;
    const tag = off ? "div" : "button";
    const attrs = off ? "" : ` type="button" data-report="${esc(r.id)}"`;
    return `<${tag} class="fv-card fv-hub-card${off ? " is-off" : ""}"${attrs}>
      <span class="fv-hub-card__top">${tile(r)}<span class="fv-hub-card__name">${esc(r.title)}</span>${badge}${pin}</span>
      <span class="fv-hub-card__desc">${esc(r.desc)}</span>
      <span class="fv-hub-card__foot">${foot}</span>
    </${tag}>`;
  }
  const headline = (r, i) => `<button type="button" class="fv-card fv-hub-stat${i === 0 ? " fv-card--hero" : ""}" data-open="${esc(r.id)}" data-headline="${esc(r.id)}"><span class="fv-hub-stat__title">${esc(r.title)}</span><span class="fv-hub-stat__foot"><span>Open the report</span></span></button>`;
  function section(title, hint, cards, gridClass) {
    return `<section class="fv-hub-group"><div class="fv-hub-group__head"><h2 class="fv-an-title">${esc(title)}</h2><span class="fv-sub">${esc(hint)}</span></div><div class="${gridClass || "fv-hub-cards"}">${cards}</div></section>`;
  }
  function renderHome() {
    const all = ordered();
    const on = all.filter(isOn);
    const off = all.filter((r) => !isOn(r));
    let html = "";
    const pinned = on.filter(isPinned);
    if (pinned.length) html += section("Pinned", "Your daily numbers", pinned.map(headline).join(""), "fv-hub-stats");
    groupNames(on).forEach((g) => {
      const rows = on.filter((r) => groupOf(r) === g);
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
    const item = (r) => `<button type="button" class="fv-hub-rail__item${r.id === state.active ? " is-active" : ""}" data-report="${esc(r.id)}"${r.id === state.active ? ' aria-current="page"' : ""}><i class="fa-solid ${esc(r.icon)}" aria-hidden="true"></i><span>${esc(r.title)}</span>${r.badge ? `<span class="badge-pill pill-info fv-hub-rail__badge">${esc(r.badge)}</span>` : ""}</button>`;
    let groups = "";
    const pinned = on.length >= RAIL_PINS_FROM ? shown.filter(isPinned) : [];
    const block = (name, rows, key) => {
      const folded = !q && !!loadPrefs().folded[key];
      return `<div class="fv-hub-rail__group"><button type="button" class="fv-hub-rail__label" data-fold="${esc(key)}" aria-expanded="${!folded}"><i class="fa-solid ${folded ? "fa-chevron-right" : "fa-chevron-down"}" aria-hidden="true"></i>${esc(name)}</button>${folded ? "" : rows.map(item).join("")}</div>`;
    };
    if (pinned.length) groups += block("Pinned", pinned, "~pinned");
    const rest = shown.filter((r) => !pinned.includes(r));
    groupNames(rest).forEach((g) => { groups += block(g, rest.filter((r) => groupOf(r) === g), g); });
    if (!shown.length) groups = `<p class="fv-sub fv-hub-rail__none">No report matches.</p>`;
    rail.innerHTML = `<label class="fv-hub-rail__find"><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i><input id="analyticsRailFind" type="search" placeholder="Find a report" aria-label="Find a report" value="${esc(filter)}"></label>
      ${groups}
      <button type="button" class="fv-hub-rail__custom" data-open-customize><i class="fa-solid fa-plus" aria-hidden="true"></i>Add a report</button>`;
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
    $("incomeExportBtn").style.display = r.id === "income" ? "" : "none";
  }

  // ---------- views ----------
  function setParams(list) { if (window.Router && typeof Router.setParams === "function") Router.setParams(list, ["a-finance-analytics"], true); }
  function show(view) {
    state.customizing = view === "customize";
    $("analyticsHome").style.display = view === "home" ? "" : "none";
    $("analyticsReport").style.display = view === "report" ? "" : "none";
    $("analyticsCustomize").style.display = view === "customize" ? "" : "none";
    $("analyticsRailHome").classList.toggle("active", view === "home");
  }
  // setParams is declared above and records the address.
  function home() {
    state.active = null;
    show("home");
    renderRail();
    renderHome();
    setParams([]);
    return Promise.resolve();
  }
  function open(id) {
    const r = byId(id);
    if (!r || !canOpen(r)) return home();
    state.active = r.id;
    show("report");
    renderRail();
    renderHeader();
    setParams([r.id]);
    return window.AnalyticsPage.selectTab(r.id);
  }
  function refresh() {
    renderRail();
    if (state.customizing) renderCustomize();
    else if (state.active) renderHeader(); else renderHome();
  }

  // ---------- the report list in the navigation panel ----------
  // It is wired at start-up, not on the first visit: on a phone the panel can be opened from another page.
  const onPage = () => $("a-finance-analytics").classList.contains("active");
  function goToPage() {
    if (!onPage() && window.Router) Router.navigate("a-finance-analytics", "admin");
    if (typeof window.closeAllSidebars === "function") window.closeAllSidebars();
  }
  function mountRail() {
    const group = $("adminAnalyticsNavGroup");
    group.addEventListener("click", (ev) => {
      const t = ev.target;
      const rep = t.closest("[data-report]");
      if (rep) { goToPage(); open(rep.dataset.report); return; }
      const fold = t.closest("[data-fold]");
      if (fold) { const p = loadPrefs(); p.folded[fold.dataset.fold] = !p.folded[fold.dataset.fold]; savePrefs(); renderRail(); return; }
      if (t.closest("[data-open-customize]")) { goToPage(); openCustomize(); return; }
      // Home on the page itself goes through the hub, so the report just left stays in the browser history.
      if (t.closest("#analyticsRailHome") && onPage()) { ev.preventDefault(); ev.stopPropagation(); goToPage(); home(); }
    });
    group.addEventListener("input", (ev) => { if (ev.target.id === "analyticsRailFind") renderRail(); });
    window.addEventListener("hrflow:session-changed", renderRail);
    renderRail();
  }
  document.addEventListener("DOMContentLoaded", mountRail);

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
    const groups = groupNames(all);
    $("analyticsCustomizeList").innerHTML = all.map((r) => `
      <div class="fv-hub-custom__row" data-row="${esc(r.id)}">
        <button type="button" class="fv-hub-custom__grip" data-grip="${esc(r.id)}" draggable="true" aria-label="Move ${esc(r.title)}: drag, or use the up and down arrow keys"><i class="fa-solid fa-grip-vertical" aria-hidden="true"></i></button>
        ${tile(r)}
        <span class="fv-hub-custom__text"><strong>${esc(r.title)}</strong><span class="fv-sub">${esc(r.short)}</span></span>
        <span class="fv-hub-custom__ctl"><select class="fv-select" data-group-of="${esc(r.id)}" aria-label="Group for ${esc(r.title)}">${groups.map((n) => `<option${n === groupOf(r) ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>
        <button type="button" class="fv-hub-custom__pin${isPinned(r) ? " is-pinned" : ""}" data-pin="${esc(r.id)}" aria-pressed="${isPinned(r)}" aria-label="Pin ${esc(r.title)}"><i class="fa-solid fa-thumbtack" aria-hidden="true"></i></button>
        <label class="fv-hub-switch"><input type="checkbox" role="switch" data-enable="${esc(r.id)}"${isOn(r) ? " checked" : ""} aria-label="Show ${esc(r.title)}"><span aria-hidden="true"></span></label></span>
      </div>`).join("");
  }
  function openCustomize() { show("customize"); renderCustomize(); }
  function closeCustomize() { return state.active ? open(state.active) : home(); }

  // Puts `id` where `target` is; the rest keep their order.
  function moveTo(id, target) {
    const ids = ordered().map((x) => x.id);
    const from = ids.indexOf(id), to = ids.indexOf(target);
    if (from < 0 || to < 0 || from === to) return;
    ids.splice(to, 0, ids.splice(from, 1)[0]);
    loadPrefs().order = ids;
    savePrefs();
    renderCustomize();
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
      const rep = t.closest("[data-report], [data-open]");
      if (rep) { open(rep.dataset.report || rep.dataset.open); return; }
      const fold = t.closest("[data-fold]");
      if (t.closest("#analyticsCrumbHome")) { home(); return; }
      if (t.closest("[data-open-customize]") || t.closest("#analyticsCustomizeBtn")) { openCustomize(); return; }
      if (t.closest("#analyticsCustomizeDone")) { closeCustomize(); return; }
      if (t.closest("#analyticsSearchBtn")) { openSearch(); return; }
      if (t.closest("#analyticsPinBtn") && state.active) {
        const p = loadPrefs();
        p.pinned = isPinned(byId(state.active)) ? p.pinned.filter((x) => x !== state.active) : p.pinned.concat(state.active);
        savePrefs(); renderHeader(); renderRail();
      }
    });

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
      savePrefs(); renderCustomize();
    });
    list.addEventListener("click", (ev) => {
      const pin = ev.target.closest("[data-pin]");
      if (!pin) return;
      const p = loadPrefs();
      p.pinned = p.pinned.includes(pin.dataset.pin) ? p.pinned.filter((x) => x !== pin.dataset.pin) : p.pinned.concat(pin.dataset.pin);
      savePrefs(); renderCustomize();
    });
    list.addEventListener("keydown", (ev) => {
      const grip = ev.target.closest("[data-grip]");
      if (!grip || (ev.key !== "ArrowUp" && ev.key !== "ArrowDown")) return;
      ev.preventDefault();
      const id = grip.dataset.grip;
      const ids = ordered().map((x) => x.id);
      const other = ids[ids.indexOf(id) + (ev.key === "ArrowUp" ? -1 : 1)];
      if (!other) return;
      moveTo(id, other);
      list.querySelector(`[data-grip="${id}"]`).focus();
    });
    list.addEventListener("dragstart", (ev) => {
      const grip = ev.target.closest("[data-grip]");
      if (!grip) return;
      state.dragged = grip.dataset.grip;
      ev.dataTransfer.effectAllowed = "move";
      ev.dataTransfer.setData("text/plain", state.dragged);
    });
    list.addEventListener("dragover", (ev) => { if (state.dragged && ev.target.closest("[data-row]")) ev.preventDefault(); });
    list.addEventListener("drop", (ev) => {
      const row = ev.target.closest("[data-row]");
      if (!state.dragged || !row) return;
      ev.preventDefault();
      moveTo(state.dragged, row.dataset.row);
      state.dragged = null;
    });
    $("analyticsCustomizeReset").addEventListener("click", () => { state.prefs = blank(); savePrefs(); renderCustomize(); });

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
