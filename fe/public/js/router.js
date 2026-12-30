/**
 * public/js/router.js
 * Hash routing for the whole app: #/<module>/<page>[/<id>][/<step>]
 *
 *   #/hr/employees            #/hr/employee-detail/12
 *   #/finance/invoices        #/finance/accounts/5        #/finance/reports/profit-and-loss
 *   #/payroll/payroll-runs/17/4   (run 17, screen 4)      #/system/roles     #/me/salary
 *
 * showSection() is the single navigation primitive and records the route here.
 * popstate/hashchange restore module, page and the open record. Hashes that do not
 * start with "#/" (e.g. the finance drawer's "#detail=bill:5") are left alone.
 */
const Router = (() => {
  const DEFAULT_PAGE = {
    hr: 'a-dashboard',
    finance: 'a-finance-dashboard',
    payroll: 'a-finance-payroll-runs',
    system: 'a-system-roles',
    me: 'e-dashboard',
  };
  const MODULE_PREFIX = { hr: 'a-', finance: 'a-finance-', payroll: 'a-finance-', system: 'a-system-', me: 'e-' };
  const state = { applying: false, current: { pageId: null, portal: null, params: [] }, seq: 0, lastHash: '' };
  // The address the page was opened with, before any data load writes its own page: the first boot opens it, so a
  // saved link survives a load that shows another page first (for example the Finance overview for a person without
  // HR), and only a link the person opened counts as saved for the home page (SIGN-6c).
  let entryHash = location.hash;
  let restoreSeq = 0;      // SIGN-6c: the newest restore(); an older one that waited on the portal load stops

  function moduleOfPage(pageId, portal) {
    if (portal === 'employee') return 'me';
    if (window.AdminNav && typeof window.AdminNav.moduleOf === 'function') {
      const mod = window.AdminNav.moduleOf(pageId) || 'hr';
      return mod === 'analytics' ? 'finance' : mod; // Analytics keeps its #/finance/analytics address, so saved links still work
    }
    return 'hr';
  }

  function slugOf(pageId, mod) {
    const prefix = MODULE_PREFIX[mod] || 'a-';
    return pageId.startsWith(prefix) ? pageId.slice(prefix.length) : pageId.replace(/^[ae]-/, '');
  }

  function build(pageId, portal, params) {
    const mod = moduleOfPage(pageId, portal);
    const tail = (params || []).filter((p) => p !== undefined && p !== null && p !== '').map((p) => encodeURIComponent(String(p)));
    return '#/' + [mod, slugOf(pageId, mod), ...tail].join('/');
  }

  function parse(hash) {
    if (!hash || !hash.startsWith('#/')) return null;
    const segs = hash.slice(2).split('/').filter(Boolean).map((s) => decodeURIComponent(s));
    if (segs.length < 2) return segs.length === 1 ? { module: segs[0], page: '', params: [] } : null;
    return { module: segs[0], page: segs[1], params: segs.slice(2) };
  }

  function resolvePage(mod, page) {
    if (!MODULE_PREFIX[mod]) return null;
    if (!page) return DEFAULT_PAGE[mod];
    const id = MODULE_PREFIX[mod] + page;
    return typeof titles !== 'undefined' && titles[id] ? id : null;
  }

  function write(hash, mode) {
    if (location.hash === hash) { state.lastHash = hash; return; }
    try {
      if (mode === 'push') history.pushState(null, '', hash);
      else history.replaceState(null, '', hash);
    } catch (e) { location.hash = hash; }
    state.lastHash = location.hash;
  }

  // Called by showSection for every navigation.
  function record(pageId, portal, params) {
    const prev = state.current;
    state.current = { pageId, portal, params: params || [] };
    state.seq += 1;
    if (state.applying) { state.lastHash = location.hash; return; }
    const hash = build(pageId, portal, params);
    const samePage = prev.pageId === pageId && prev.portal === portal;
    write(hash, samePage ? 'replace' : 'push');
  }

  // Called by record openers (employee profile, account workspace, report, payroll run/step).
  function setParams(params, onlyPages, forcePush) {
    const cur = state.current;
    if (!cur.pageId) return;
    if (onlyPages && !onlyPages.includes(cur.pageId)) return;
    const hadParams = cur.params.length > 0;
    state.current = { ...cur, params: params || [] };
    if (state.applying) return;
    const changed = (params || []).join('/') !== cur.params.join('/');
    write(build(cur.pageId, cur.portal, params), (!hadParams && (params || []).length > 0) || (forcePush && changed) ? 'push' : 'replace');
  }

  // Navigation entry for user clicks and restores: showSection plus the domain loader, exactly once.
  function navigate(pageId, portal, params, opts) {
    showSection(pageId, portal, params);
    if (portal === 'admin' && typeof window.runFinanceLoader === 'function') return window.runFinanceLoader(pageId, opts);
    if (pageId === 'e-payslips' && typeof window.runFinanceLoader === 'function') return window.runFinanceLoader(pageId);
    return undefined;
  }

  function canSee(mod) {
    if (mod === 'me') return true;
    if (window.AdminNav && typeof window.AdminNav.canSeeModule === 'function') return window.AdminNav.canSeeModule(mod);
    return true;
  }

  function fallback(reason) {
    const portal = typeof currentPortal !== 'undefined' && currentPortal === 'employee' ? 'employee' : 'admin';
    let pageId = DEFAULT_PAGE.me;
    if (portal === 'admin') {
      const mod = ['hr', 'finance', 'payroll', 'system'].find((m) => canSee(m)) || 'hr';
      pageId = DEFAULT_PAGE[mod];
    }
    state.applying = true;
    try { navigate(pageId, portal); } finally { state.applying = false; }
    write(build(pageId, portal, []), 'replace');
    const t = titles[pageId];
    toast(reason === 'forbidden'
      ? `You do not have access to that page. Showing ${t ? t[0] : 'your home page'}.`
      : `That page was not found. Showing ${t ? t[0] : 'your home page'}.`, 'fa-solid fa-circle-info');
    return true;
  }

  async function openEntity(pageId, params) {
    if (!params.length) return;
    if (pageId === 'a-employee-detail' && typeof viewProfile === 'function') {
      await viewProfile(params[0], params[1]);
    } else if ((pageId === 'a-finance-accounts' || pageId === 'a-finance-banking') && typeof openAccountWorkspace === 'function' && /^\d+$/.test(params[0])) {
      await openAccountWorkspace(parseInt(params[0], 10));
    } else if (pageId === 'a-finance-subscriptions' && typeof openSubscriptionPage === 'function' && /^\d+$/.test(params[0])) {
      await openSubscriptionPage(parseInt(params[0], 10), { restored: true });
    } else if (pageId === 'a-finance-analytics' && typeof openAnalyticsTab === 'function') {
      openAnalyticsTab(params[0]);
    } else if (pageId === 'a-finance-reports' && typeof openReportFromLibrary === 'function') {
      await openReportFromLibrary(params[0]);
    } else if ((pageId === 'a-finance-payroll-runs' || pageId === 'a-finance-payroll') && window.PayrollApp) {
      await window.PayrollApp.openRun(params[0]);
      const step = parseInt(params[1], 10);
      if (!isNaN(step)) await window.PayrollApp.setStep(step - 1);
    }
  }

  // Restore the page described by a hash. Returns false when the hash is not an app route.
  async function restore(hash) {
    const seq = ++restoreSeq;
    // SIGN-6c: a person without HRFlow has only the home page, so no route applies.
    if (window.HomePage && HomePage.isAppsOnly()) return false;
    // SIGN-6c: #/home is the home page, for people who have one (window.HomePage); for others it is no route.
    if (hash === '#/home') {
      if (!window.HomePage || !HomePage.available()) return false;
      HomePage.show();
      state.lastHash = location.hash;
      return true;
    }
    const route = parse(hash);
    if (!route) return false;
    // SIGN-6c: a person who signed in to Home loads the portal with the first HRFlow page they open. The load's own
    // page does not write the address (applying), so the page they asked for opens.
    if (window.HomePage && HomePage.portalPending()) {
      state.applying = true;
      try { await HomePage.loadPortal(); } finally { state.applying = false; }
      // A later address (Back to #/home, another link) took over while the portal loaded; that one applies.
      if (seq !== restoreSeq) return true;
    }
    if (window.HomePage) HomePage.hide();
    const portal = route.module === 'me' ? 'employee' : 'admin';
    const activePortal = typeof currentPortal !== 'undefined' ? currentPortal : portal;
    const pageId = resolvePage(route.module, route.page);
    if (!pageId) return fallback('unknown');
    if (portal !== activePortal || !canSee(route.module)) return fallback('forbidden');
    // SIGN-6e: for a person who signed in to Home, #/finance/bills/bills and #/finance/bills/vendors (Home's lines)
    // open that tab of the Bills page, and only that tab's list loads: a person who may verify vendor payment details
    // but not read bills gets a page they can use. Without Home, the address opens the page as today.
    const opts = {};
    if (pageId === 'a-finance-bills' && ['bills', 'vendors'].includes(route.params[0])
        && window.HomePage && HomePage.available()) opts.billsTab = route.params[0];
    state.applying = true;
    try {
      const loaded = navigate(pageId, portal, undefined, opts);
      if (loaded && typeof loaded.then === 'function') await loaded.catch(() => {});
      await openEntity(pageId, route.params);
    } finally {
      state.applying = false;
    }
    state.lastHash = location.hash;
    return true;
  }

  // SIGN-6c: an HRFlow page address; #/home is the home page, not a saved HRFlow page.
  function isPageRoute(hash) { return hash !== '#/home' && !!parse(hash); }

  // First route after sign-in or reload, once data is loaded.
  async function boot() {
    // A saved link opens its page as today; without one, a person whose landing is the home page gets it.
    const opened = entryHash !== null ? entryHash : location.hash;
    entryHash = null;
    if (!isPageRoute(opened) && window.HomePage && HomePage.available()) {
      write('#/home', 'replace');
      HomePage.show();
      return;
    }
    if (parse(opened) && opened !== location.hash) write(opened, 'replace');
    const handled = await restore(location.hash);
    if (!handled) {
      const portal = typeof currentPortal !== 'undefined' && currentPortal === 'employee' ? 'employee' : 'admin';
      const active = document.querySelector((portal === 'admin' ? '#admin-app' : '#employee-app') + ' .page-section.active');
      if (active) write(build(active.id, portal, []), 'replace');
    }
  }

  function onNavigate() {
    if (location.hash === state.lastHash) return;
    state.lastHash = location.hash;
    restore(location.hash);
  }

  function hrefFor(pageId, portal) { return build(pageId, portal, []); }

  // Real, copyable links on every sidebar item
  function decorateLinks() {
    document.querySelectorAll('#admin-app .nav-item[data-page]').forEach((el) => { el.setAttribute('href', hrefFor(el.dataset.page, 'admin')); });
    document.querySelectorAll('#employee-app .nav-item[data-page]').forEach((el) => { el.setAttribute('href', hrefFor(el.dataset.page, 'employee')); });
  }

  window.addEventListener('popstate', onNavigate);
  window.addEventListener('hashchange', onNavigate);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', decorateLinks);
  else decorateLinks();

  // SIGN-6c: whether the page was opened with an HRFlow address (a saved link), before the first boot.
  function openedSavedLink() { return entryHash !== null && isPageRoute(entryHash); }

  return { record, setParams, navigate, restore, boot, build, parse, hrefFor, openedSavedLink, getSeq: () => state.seq, current: () => state.current };
})();
window.Router = Router;
