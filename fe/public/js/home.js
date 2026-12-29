/*
 * public/js/home.js
 * SIGN-6c: the home page. It shows one card per app the person may use: Contracts and Support Desk (on the Support
 * site) and, for HRFlow, one card per area of the strip. The server decides who gets it (/api/auth/me landing, apps,
 * hrflow_areas); this file only follows that. With the link off the server sends no apps, so no cards show.
 * Router: #/home opens it (HomePage.available), and any HRFlow route closes it (router.js).
 * SIGN-6e: each HRFlow card (Finance, Payroll, HR, System) also shows what waits for this person, "Nothing is waiting
 * for you", or "Cannot be checked" with Try again (GET /api/home/waiting, counted on the server). Each time Home opens
 * it asks again. Contracts and Support Desk show no count yet.
 * SIGN-6f (round-0/home.md, D-088): each app is one card with a round icon, and the whole card is one link. A
 * waiting line is text, not a link of its own.
 */
const HomePage = (() => {
  // The line icons of HRFlow's left strip; Contracts and Support Desk use the prototype's document and headset.
  const CARDS = {
    contracts: { title: 'Contracts', sub: 'Client sites, support contracts, renewals', icon: 'M14 3H6v18h12V7zM14 3v4h4M9 13h6M9 17h6' },
    desk: { title: 'Support Desk', sub: 'Tickets and shared faults', icon: 'M4 14v-2a8 8 0 0 1 16 0v2M4 14h4v6H4zM16 14h4v6h-4z' },
    finance: { title: 'Finance', sub: 'Invoices, bills and accounts', icon: 'M3 10l9-6 9 6M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 20h18', href: '#/finance' },
    payroll: { title: 'Payroll', sub: 'Monthly salaries', icon: 'M3 7h18v10H3zM12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5M6 10v4M18 10v4', href: '#/payroll' },
    hr: { title: 'HR', sub: 'Employees, leave and documents', icon: 'M16 20v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 20v-1a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8', href: '#/hr' },
    system: { title: 'System', sub: 'Users and access', icon: 'M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6z', href: '#/system' },
  };
  const NO_APPS_ICON = 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z';
  const ORDER = ['contracts', 'desk', 'finance', 'payroll', 'hr', 'system'];
  const AREAS = ['finance', 'payroll', 'hr', 'system'];
  // What a count means.
  const WAITING = {
    bills_to_approve: { one: 'bill to approve', many: 'bills to approve' },
    payment_details_to_verify: { one: 'vendor payment detail to verify', many: 'vendor payment details to verify' },
    payroll_runs_to_approve: { one: 'payroll run to approve', many: 'payroll runs to approve' },
    requests_to_approve: { one: 'request to approve', many: 'requests to approve' },
  };
  // null while asking; else { none: true } (403: nothing waits for this person), { failed: true } (no usable answer),
  // or { cards } with the server's { area: { state: 'ok' | 'failed', items: [{ id, count }] } }.
  let waiting = null;
  let waitingSeq = 0;        // the newest ask; an older answer is dropped
  let mockWaiting = null;    // ?mock=home3 / home3down: the answer to use instead of the server
  let retryFocus = null;     // the card whose Try again was pressed; focus stays on that card
  let session = null;
  let appsOnly = false;
  let portalLoader = null;   // the deferred admin portal load (session.js openHomeFirst)
  let portalLoad = null;     // its promise, once started

  function setSession(data) { session = data || null; }
  function landing() { return (session && session.landing) || 'portal'; }
  // The server's landing: the home page is the sign-in page, and #/home opens it, only for "home".
  function available() { return landing() === 'home'; }

  function safeUrl(url) { return typeof url === 'string' && url.startsWith('https://') ? url : null; }

  // An app the person may open, by its id, or null
  function appUrl(id) {
    const app = ((session && session.apps) || []).find((a) => a && a.id === id);
    return app ? safeUrl(app.url) : null;
  }

  // The one app of an "app" landing, when its address is a safe https address.
  function directApp() {
    if (landing() !== 'app') return null;
    const app = (session.apps || []).find((a) => a && safeUrl(a.url));
    return app ? { name: app.name, url: app.url } : null;
  }

  function cards() {
    const out = [];
    for (const app of (session && session.apps) || []) {
      if (app && CARDS[app.id] && safeUrl(app.url)) out.push({ id: app.id, href: app.url });
    }
    const areas = (session && session.hrflow_areas) || [];
    for (const area of areas) if (CARDS[area] && CARDS[area].href) out.push({ id: area, href: CARDS[area].href });
    return out.sort((a, b) => ORDER.indexOf(a.id) - ORDER.indexOf(b.id));
  }

  function el(tag, className, textValue) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (textValue !== undefined) node.textContent = textValue;
    return node;
  }

  function lineIcon(path) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    Object.entries({ viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': '1.8',
      'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' }).forEach(([k, v]) => svg.setAttribute(k, v));
    const p = document.createElementNS(ns, 'path');
    p.setAttribute('d', path);
    svg.appendChild(p);
    return svg;
  }

  // One card, one link: the link lies over the whole card, and only Try again sits above it.
  function card({ id, href }) {
    const c = CARDS[id];
    const box = el('div', 'home-card');
    box.dataset.card = id;
    const a = el('a', 'home-card__link');
    a.href = href;
    a.dataset.app = id;
    if (!href.startsWith('#')) a.rel = 'noopener';
    const icon = el('span', 'home-card__icon');
    icon.setAttribute('aria-hidden', 'true');
    icon.appendChild(lineIcon(c.icon));
    const body = el('div', 'home-card__body');
    const title = el('span', 'home-card__title', c.title);
    title.id = `homeTitle-${id}`;
    const sub = el('span', 'home-card__sub', c.sub);
    sub.id = `homeSub-${id}`;
    body.append(title, sub);
    a.setAttribute('aria-labelledby', title.id);
    let describedBy = sub.id;
    if (AREAS.includes(id)) {
      const wait = el('div', 'home-wait');
      wait.id = `homeWait-${id}`;
      wait.dataset.waiting = id;
      wait.setAttribute('aria-live', 'polite');
      fillWaiting(wait, id);
      body.appendChild(wait);
      describedBy += ` ${wait.id}`;
    }
    a.setAttribute('aria-describedby', describedBy);
    const open = el('span', 'home-card__open home-btn', `Open ${c.title}`);
    open.setAttribute('aria-hidden', 'true');
    const arrow = el('i', 'fa-solid fa-arrow-right');
    open.append(' ', arrow);
    box.append(a, icon, body, open);
    return box;
  }

  // A pill for one counted item, or null for a count of 0 or an id this page does not know (a newer server).
  function waitingLine(item) {
    const w = WAITING[item.id];
    const n = item.count;
    if (!w || n === 0) return null;
    const line = el('span', 'home-wait__item');
    line.dataset.item = item.id;
    line.append(el('span', 'home-wait__count', String(n)), ' ', el('span', 'home-wait__label', n === 1 ? w.one : w.many));
    return line;
  }

  function note(cls, textValue) {
    const p = document.createElement('p');
    p.className = cls;
    p.textContent = textValue;
    return p;
  }

  const isItem = (i) => !!i && typeof i === 'object' && typeof i.id === 'string' && Number.isInteger(i.count) && i.count >= 0;

  // What one card shows, from the last answer: { failed, items }. A card missing from a 200 answer, or not in the
  // expected shape, cannot be checked; its well-formed siblings still show.
  function cardOf(area) {
    if (waiting.none) return { failed: false, items: [] };
    if (waiting.failed) return { failed: true, items: [] };
    const card = waiting.cards[area];
    if (!card || typeof card !== 'object' || !['ok', 'failed'].includes(card.state) || !Array.isArray(card.items)) {
      return { failed: true, items: [] };
    }
    const items = card.items.filter(isItem);
    return { failed: card.state === 'failed' || items.length !== card.items.length, items };
  }

  // The waiting part of one HRFlow card, from the last answer.
  function fillWaiting(el, area) {
    if (waiting === null) {
      el.dataset.state = 'loading';
      el.replaceChildren(note('home-wait__note', 'Checking what is waiting...'));
      return;
    }
    const card = cardOf(area);
    const lines = card.items.map(waitingLine).filter(Boolean);
    const out = [...lines];
    if (card.failed) {
      el.dataset.state = 'failed';
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn home-btn home-wait__retry';
      retry.textContent = 'Try again';
      // The button goes away while it asks again, so the focus moves to the card at once.
      retry.addEventListener('click', () => { retryFocus = area; cardLink(area).focus(); refreshWaiting(); });
      out.push(note('home-wait__failed', 'Cannot be checked'), note('home-wait__note', 'Work may be waiting'), retry);
    } else {
      el.dataset.state = lines.length ? 'waiting' : 'none';
      if (!lines.length) out.push(note('home-wait__none', 'Nothing is waiting for you'));
    }
    el.replaceChildren(...out);
  }

  const cardLink = (area) => document.querySelector(`#homeCards a[data-app="${area}"]`);

  function renderWaiting() {
    document.querySelectorAll('#homeCards [data-waiting]').forEach((el) => fillWaiting(el, el.dataset.waiting));
  }

  async function askWaiting() {
    if (mockWaiting) return { cards: mockWaiting };
    if (typeof Api === 'undefined' || typeof Api.getHomeWaiting !== 'function') return { failed: true };
    const { status, data } = await Api.getHomeWaiting();
    // 403: the person holds no key that approves anything, so nothing waits for them.
    if (status === 403) return { none: true };
    const cardsOk = status === 200 && data && data.cards && typeof data.cards === 'object' && !Array.isArray(data.cards);
    return cardsOk ? { cards: data.cards } : { failed: true };
  }

  // Asks for the counts when at least one HRFlow card shows. A newer ask wins over an older one.
  async function refreshWaiting() {
    if (!cards().some((c) => AREAS.includes(c.id))) return;
    const seq = ++waitingSeq;
    waiting = null;
    renderWaiting();
    let answer;
    try { answer = await askWaiting(); } catch (_) { answer = { failed: true }; }
    if (seq !== waitingSeq) return;
    waiting = answer;
    renderWaiting();
    if (retryFocus) {
      const area = retryFocus;
      retryFocus = null;
      // Failed again: back to Try again, unless the person has moved on.
      const again = document.querySelector(`#homeCards [data-waiting="${area}"] .home-wait__retry`);
      if (again && document.activeElement === cardLink(area)) again.focus();
    }
  }

  function greeting(now) {
    const h = now.getHours();
    return h < 12 ? 'Good morning' : (h < 18 ? 'Good afternoon' : 'Good evening');
  }

  function dateLine(now) {
    const day = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(now);
    const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false }).format(now);
    return `${day.replace(',', '')} · ${time}`;
  }

  function render() {
    const now = new Date();
    const name = (session && session.name) || '';
    const first = name.trim().split(/\s+/)[0] || '';
    document.getElementById('homeDate').textContent = dateLine(now);
    document.getElementById('homeUserName').textContent = name;
    document.querySelectorAll('[data-account-initials="home"]').forEach((node) => {
      node.textContent = typeof getInitials === 'function' ? getInitials(name) : '--';
    });
    const hello = document.getElementById('homeGreeting');
    hello.replaceChildren(greeting(now));
    // <bdi>: an Arabic name keeps its own direction inside the English greeting.
    if (first) hello.append(', ', el('bdi', '', first));
    const list = cards();
    const grid = document.getElementById('homeCards');
    grid.dataset.count = String(list.length);
    grid.replaceChildren(...list.map(card));
    grid.hidden = list.length === 0;
    document.getElementById('homeEmpty').hidden = list.length > 0;
  }

  // The portals stay loaded under the home page; they are inert while it shows.
  function setPortalsInert(on) {
    ['admin-app', 'employee-app'].forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.inert = on;
    });
  }

  // opts.appsOnly: true for a person without HRFlow; no HRFlow route closes the page for them.
  function show(opts) {
    if (opts && opts.appsOnly) appsOnly = true;
    // SIGN-6d: Home can open from the phone drawer (the strip logo) or by Back; close the drawer, its backdrop and
    // any open menu first, so nothing of the portal stays above Home.
    if (typeof closeAllSidebars === 'function') closeAllSidebars();
    if (typeof closeTopbarPopovers === 'function') closeTopbarPopovers();
    render();
    const screen = document.getElementById('home-screen');
    if (!screen.hidden) return;
    screen.hidden = false;
    setPortalsInert(true);
    refreshWaiting();
  }

  function hide() {
    if (appsOnly) return;
    const screen = document.getElementById('home-screen');
    if (!screen || screen.hidden) return;
    screen.hidden = true;
    setPortalsInert(false);
    if (typeof closeTopbarPopovers === 'function') closeTopbarPopovers();
  }

  // True while the admin portal waits behind Home: an admin-portal session whose landing is Home, opened with no
  // saved link, before the portal has loaded. Session listeners (admin-nav.js, finance-nav.js) skip their page and
  // badge loads then; loadAdminPortalFromHome runs them when an HRFlow page is opened.
  function holdsPortal(data) {
    if (!data || data.portal !== 'admin' || data.landing !== 'home') return false;
    if (window.Router && Router.openedSavedLink()) return false;
    const admin = document.getElementById('admin-app');
    return !(admin && admin.classList.contains('active'));
  }

  function deferPortal(load) { portalLoader = load; portalLoad = null; }
  function portalPending() { return !!portalLoader; }
  // Runs the deferred portal load once; later calls wait for the same load.
  function loadPortal() {
    if (!portalLoader) return Promise.resolve();
    if (!portalLoad) portalLoad = Promise.resolve(portalLoader()).finally(() => { portalLoader = null; portalLoad = null; });
    return portalLoad;
  }

  function reset() {
    portalLoader = null;
    portalLoad = null;
    appsOnly = false;
    hide();
    session = null;
    waiting = null;
    waitingSeq += 1;
    mockWaiting = null;
    retryFocus = null;
  }

  if (typeof initTopbarPopover === 'function') initTopbarPopover('homeAccountBtn', 'homeAccountPanel');
  const emptyIcon = document.getElementById('homeEmptyIcon');
  if (emptyIcon) emptyIcon.appendChild(lineIcon(NO_APPS_ICON));
  // Loading the page again asks the server again who this person is and which apps are theirs.
  const checkAgain = document.getElementById('homeCheckAgain');
  if (checkAgain) checkAgain.addEventListener('click', () => window.location.reload());

  function setMockWaiting(cardsAnswer) { mockWaiting = cardsAnswer || null; }

  return { setSession, appUrl, setMockWaiting, refreshWaiting, available, holdsPortal, deferPortal, portalPending, loadPortal, directApp, show, hide, reset, cards, isAppsOnly: () => appsOnly };
})();
window.HomePage = HomePage;
