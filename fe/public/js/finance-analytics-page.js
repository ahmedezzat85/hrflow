/**
 * fe/public/js/finance-analytics-page.js
 * Analytics page (D-068): the tabs, the shared figures and filters, and the Revenue tab. The other tabs have their own files.
 * One currency at a time. Only rows the server marks `counted` are revenue; the rest is shown as needing review.
 */
(() => {
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const FIRST_YEAR = 2023;
  const COMPANIES = { local: "Egypt", overseas: "US" };
  const SIZES = { month: 1, quarter: 3, half: 6, year: 12 };

  const state = { tab: "revenue", grain: "quarter", period: null, compare: null, company: "all", currency: "USD", product: "", customer: "", rows: [], ready: false, ticket: 0, wired: false };
  const $ = (id) => document.getElementById(id);
  const esc = (v) => FinanceUI.esc(v);
  const money = (v) => FinanceUI.moneyHtml(v, state.currency);

  // ---- periods ---------------------------------------------------------------------------------------------
  const pad = (n) => String(n).padStart(2, "0");

  function makePeriod(grain, year, index) {
    const size = SIZES[grain];
    const first = index * size + 1;
    const months = Array.from({ length: size }, (_, i) => `${year}-${pad(first + i)}`);
    const key = grain === "year" ? `${year}` : `${year}-${grain[0].toUpperCase()}${index + 1}`;
    const label = grain === "year" ? `${year}`
      : grain === "month" ? `${MONTHS[index]} ${year}`
      : `${grain === "quarter" ? "Q" : "H"}${index + 1} ${year}`;
    return { key, label, year, index, months };
  }

  const thisMonth = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}`; };

  // Every period that has started, newest first.
  function periodsFor(grain) {
    const now = thisMonth();
    const list = [];
    for (let year = Number(now.slice(0, 4)); year >= FIRST_YEAR; year -= 1) {
      for (let i = 12 / SIZES[grain] - 1; i >= 0; i -= 1) {
        const p = makePeriod(grain, year, i);
        if (p.months[0] <= now) list.push(p);
      }
    }
    return list;
  }

  const isRunning = (p) => p.months[p.months.length - 1] >= thisMonth();
  const find = (list, key) => list.find((p) => p.key === key);

  // The same period one year earlier, else the one before it.
  function defaultCompare(list, period) {
    return list.find((p) => p.year === period.year - 1 && p.index === period.index) || list[list.indexOf(period) + 1] || period;
  }

  // ---- sums (in cents so totals add up exactly) -------------------------------------------------------------
  const cents = (rows) => rows.reduce((s, r) => s + Math.round(Number(r.amount || 0) * 100), 0);
  const total = (rows) => cents(rows) / 100;
  const inPeriod = (rows, p) => rows.filter((r) => p.months.includes(r.month));

  function groupBy(rows, key) {
    const groups = new Map();
    rows.forEach((r) => {
      const k = r[key];
      if (!groups.has(k)) groups.set(k, []);
      groups.get(k).push(r);
    });
    return groups;
  }

  // Counted rows of the chosen currency, narrowed by the product and customer filters.
  function filtered() {
    return state.rows.filter((r) => r.counted && r.currency === state.currency
      && (!state.product || r.product_name === state.product)
      && (!state.customer || r.customer_name === state.customer));
  }

  const ofCompany = (rows) => (state.company === "all" ? rows : rows.filter((r) => r.book_code === state.company));

  // No US receipt of any kind in a year the period touches: say so instead of showing zero.
  const usMissing = (p) => !state.rows.some((r) => r.counted && r.book_code === "overseas" && r.month.startsWith(`${p.year}-`));

  function change(now, before) {
    if (!before && !now) return { text: "—", tone: "none" };
    if (!before) return { text: "New", tone: "up" };
    const pct = ((now - before) / Math.abs(before)) * 100;
    if (Math.abs(pct) < 0.05) return { text: "0%", tone: "none" };
    return { text: `${pct > 0 ? "▲" : "▼"} ${Math.abs(pct).toFixed(1)}%`, tone: pct > 0 ? "up" : "down" };
  }

  const changeHtml = (c) => `<span class="fv-an-change fv-an-change--${c.tone}">${esc(c.text)}</span>`;

  // ---- rendering --------------------------------------------------------------------------------------------
  function card(id, title, icon, value, foot, extraClass) {
    return `<div class="fv-card${extraClass ? ` ${extraClass}` : ""}" id="${id}">
      <div class="fv-card__top"><span>${esc(title)}</span><span class="fv-tile" aria-hidden="true"><i class="fa-solid ${icon}"></i></span></div>
      <div class="fv-card__value">${value}</div>
      <div class="fv-card__foot"><span>${foot}</span></div>
    </div>`;
  }

  function companyCard(book, icon, rows, period, compare) {
    const id = `analyticsCard-${book}`;
    const title = `${COMPANIES[book]} revenue`;
    const own = rows.filter((r) => r.book_code === book);
    if (book === "overseas" && usMissing(period)) {
      return card(id, title, icon, '<span class="fv-an-missing">No US revenue recorded</span>', esc(`Nothing entered for ${period.year}`));
    }
    const now = total(inPeriod(own, period));
    const foot = book === "overseas" && usMissing(compare)
      ? esc(`No US revenue recorded for ${compare.year}`)
      : `${changeHtml(change(now, total(inPeriod(own, compare))))} vs ${esc(compare.label)}`;
    return card(id, title, icon, money(now), foot);
  }

  function renderCards(all, period, compare) {
    const scoped = ofCompany(all);
    const now = total(inPeriod(scoped, period));
    const heroTitle = state.company === "all" ? "Total revenue" : `${COMPANIES[state.company]} total`;
    const hero = state.company === "overseas" && usMissing(period)
      ? card("analyticsCard-total", heroTitle, "fa-coins", '<span class="fv-an-missing">No US revenue recorded</span>', esc(`Nothing entered for ${period.year}`), "fv-card--hero")
      : card("analyticsCard-total", heroTitle, "fa-coins", money(now),
        state.company === "overseas" && usMissing(compare)
          ? esc(`No US revenue recorded for ${compare.year}`)
          : `${changeHtml(change(now, total(inPeriod(scoped, compare))))} vs ${esc(compare.label)}`,
        "fv-card--hero");

    const top = [...groupBy(inPeriod(scoped, period), "product_name")]
      .map(([name, rows]) => ({ name, amount: total(rows) }))
      .filter((g) => g.amount > 0)
      .sort((a, b) => b.amount - a.amount)[0];

    $("analyticsCards").innerHTML = hero
      + companyCard("local", "fa-building", all, period, compare)
      + companyCard("overseas", "fa-globe", all, period, compare)
      + card("analyticsCard-product", "Top product", "fa-box", top ? `<span class="fv-an-name">${esc(top.name)}</span>` : "—", top ? money(top.amount) : "No revenue in this period");
  }

  function renderMonths(all, period) {
    const rows = ofCompany(all);
    const year = period.year;
    const months = MONTHS.map((label, i) => {
      const key = `${year}-${pad(i + 1)}`;
      const of = rows.filter((r) => r.month === key);
      return { label, key, local: total(of.filter((r) => r.book_code === "local")), overseas: total(of.filter((r) => r.book_code === "overseas")) };
    });
    const max = Math.max(0, ...months.map((m) => m.local + m.overseas));
    const height = (v) => (max > 0 ? Math.max(0, (v / max) * 100).toFixed(2) : 0);
    $("analyticsMonthsTitle").textContent = `Revenue by month, ${year}`;
    $("analyticsMonths").innerHTML = months.map((m) => {
      const tip = `${m.label} ${year}: Egypt ${FinanceFormat.formatMoney(m.local, state.currency)}, US ${FinanceFormat.formatMoney(m.overseas, state.currency)}`;
      return `<div class="fv-an-month${period.months.includes(m.key) ? " is-selected" : ""}" role="listitem" data-month="${m.key}" title="${esc(tip)}" aria-label="${esc(tip)}">
        <div class="fv-an-month__stack" aria-hidden="true">
          <span class="fv-an-seg fv-an-seg--overseas" style="height:${height(m.overseas)}%"></span>
          <span class="fv-an-seg fv-an-seg--local" style="height:${height(m.local)}%"></span>
        </div>
        <span class="fv-an-month__label">${esc(m.label)}</span>
      </div>`;
    }).join("");
  }

  function comparisonRows(rows, period, compare, key) {
    const now = groupBy(inPeriod(rows, period), key);
    const before = groupBy(inPeriod(rows, compare), key);
    return [...new Set([...now.keys(), ...before.keys()])]
      .map((name) => ({ name, now: total(now.get(name) || []), before: total(before.get(name) || []) }))
      .sort((a, b) => b.now - a.now || b.before - a.before || String(a.name).localeCompare(String(b.name)));
  }

  // A US comparison against a year with nothing recorded has no meaningful percentage.
  const noPercent = (period, compare) => state.company === "overseas" && (usMissing(period) || usMissing(compare));

  function renderProducts(all, period, compare) {
    const list = comparisonRows(ofCompany(all), period, compare, "product_name");
    const max = Math.max(0, ...list.map((p) => p.now));
    $("analyticsProducts").innerHTML = list.length ? list.map((p) => `
      <div class="fv-an-product" data-product="${esc(p.name)}">
        <div class="fv-an-product__line"><span class="fv-an-product__name">${esc(p.name)}</span><span class="fv-num">${money(p.now)}</span></div>
        <div class="fv-an-product__line">
          <span class="fv-progress" role="presentation"><span class="fv-progress__fill" style="width:${max > 0 ? Math.max(0, (p.now / max) * 100).toFixed(2) : 0}%"></span></span>
          ${noPercent(period, compare) ? changeHtml({ text: "—", tone: "none" }) : changeHtml(change(p.now, p.before))}
        </div>
      </div>`).join("") : '<div class="fv-sub">No revenue in these periods.</div>';
  }

  function renderCustomers(all, period, compare) {
    const rows = ofCompany(all);
    const list = comparisonRows(rows, period, compare, "customer_name");
    const cell = (c) => (noPercent(period, compare) ? changeHtml({ text: "—", tone: "none" }) : changeHtml(c));
    $("analyticsCompareHead").textContent = compare.label;
    $("analyticsPeriodHead").textContent = period.label;
    $("analyticsCustomersBody").innerHTML = list.length ? list.map((c, i) => `
      <tr data-customer="${esc(c.name)}">
        <td><span class="fv-with-dot">${FinanceUI.avatar(c.name, FinanceUI.hueForId(i + 1))}<span>${esc(c.name)}</span></span></td>
        <td class="fv-num">${money(c.before)}</td>
        <td class="fv-num">${money(c.now)}</td>
        <td class="fv-num">${cell(change(c.now, c.before))}</td>
      </tr>`).join("") : '<tr><td colspan="4" class="fv-an-empty">No revenue in these periods.</td></tr>';
    const now = total(inPeriod(rows, period));
    const before = total(inPeriod(rows, compare));
    $("analyticsCustomersFoot").innerHTML = list.length ? `
      <tr class="fv-total-row"><td><strong>Total</strong></td><td class="fv-num"><strong>${money(before)}</strong></td><td class="fv-num"><strong>${money(now)}</strong></td><td class="fv-num">${cell(change(now, before))}</td></tr>` : "";
  }

  // Money the page does not count: no company or filter narrows it, so nothing disappears silently.
  function reviewNote(months, label) {
    const review = state.rows.filter((r) => !r.counted && r.currency === state.currency && months.includes(r.month));
    return review.length ? `<span id="analyticsNotCounted">Not counted, needs review: ${money(total(review))} came in during ${esc(label)} with no invoice, revenue receipt or revenue category.</span>` : "";
  }

  function missingUsNote(periods) {
    const missing = [...new Set(periods.filter(usMissing).map((p) => p.year))];
    return missing.length && state.company !== "local" ? `No US revenue is recorded for ${esc(missing.join(" and "))}. US and total figures are not like for like.` : "";
  }

  // `notes` are ready HTML: every value in them is escaped where it is built.
  function showNotes(notes) {
    const list = notes.filter(Boolean);
    const el = $("analyticsNotes");
    el.innerHTML = list.map((n) => `<div>${n}</div>`).join("");
    el.style.display = list.length ? "" : "none";
  }

  function revenueNotes(period, compare) {
    const notes = [];
    const running = [period, compare].filter(isRunning).map((p) => p.label);
    if (running.length) notes.push(`${esc(running.join(" and "))} is not finished yet, so the periods may not be like for like.`);
    notes.push(missingUsNote([period, compare]), reviewNote(period.months, period.label));
    return notes;
  }

  function fillFilter(id, allLabel, key, selected) {
    const names = [...new Set(state.rows.filter((r) => r.counted).map((r) => r[key]))].sort((a, b) => String(a).localeCompare(String(b)));
    const el = $(id);
    el.innerHTML = `<option value="">${esc(allLabel)}</option>` + names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
    el.value = names.includes(selected) ? selected : "";
    return el.value;
  }

  function render() {
    if (!state.ready || !usesRevenue()) return;
    state.product = fillFilter("analyticsProduct", "All products", "product_name", state.product);
    state.customer = fillFilter("analyticsCustomer", "All customers", "customer_name", state.customer);
    const compareTab = state.tab === "compare";
    $("analyticsRevenuePane").style.display = compareTab ? "none" : "";
    $("analyticsComparePane").style.display = compareTab ? "" : "none";
    if (compareTab) AnalyticsCompare.render();
    else renderRevenue();
  }

  function renderRevenue() {
    const list = periodsFor(state.grain);
    const period = find(list, state.period);
    const compare = find(list, state.compare);
    const all = filtered();
    showNotes(revenueNotes(period, compare));
    renderCards(all, period, compare);
    renderMonths(all, period);
    renderProducts(all, period, compare);
    renderCustomers(all, period, compare);
  }

  // ---- loading and wiring -----------------------------------------------------------------------------------
  function fillPeriods() {
    const list = periodsFor(state.grain);
    if (!find(list, state.period)) {
      // Open on the latest finished period.
      state.period = (list.find((p) => !isRunning(p)) || list[0]).key;
      state.compare = null;
    }
    if (!find(list, state.compare)) state.compare = defaultCompare(list, find(list, state.period)).key;
    const options = list.map((p) => `<option value="${esc(p.key)}">${esc(p.label)}</option>`).join("");
    [["analyticsPeriod", state.period], ["analyticsCompare", state.compare]].forEach(([id, value]) => {
      const el = $(id);
      el.innerHTML = options;
      el.value = value;
    });
  }

  // Loads every year the page can show: Compare needs them all, and switching periods then needs no request.
  async function load() {
    const range = { date_from: `${FIRST_YEAR}-01-01`, date_to: `${thisMonth().slice(0, 4)}-12-31` };
    const ticket = ++state.ticket;
    try {
      const data = await FinanceApi.getAnalyticsRevenue(range);
      if (ticket !== state.ticket) return;
      state.rows = data.rows || [];
      state.ready = true;
      state.failed = false;
      showPanes();
      render();
    } catch (err) {
      if (ticket !== state.ticket) return;
      console.error("Failed to load analytics:", err);
      state.ready = false;
      state.failed = true;
      $("analyticsErrorText").textContent = describeLoadFailure("Analytics", err);
      showPanes();
    }
  }

  // Revenue and Compare read the revenue report; the sales tabs need the commission permission (D-068).
  const TAB_PERMISSIONS = { income: "finance.report.read", revenue: "finance.report.read", compare: "finance.report.read", commissions: "finance.commission.read", performance: "finance.commission.read", cash: "finance.report.read", pnl: "finance.report.read", spend: "finance.report.read", tax: "finance.report.read" };
  const allowed = (tab) => typeof SessionInfo === "undefined" || SessionInfo.hasPermission(TAB_PERMISSIONS[tab]);

  const usesRevenue = () => state.tab === "revenue" || state.tab === "compare";

  function showPanes() {
    const revenue = usesRevenue();
    $("analyticsFilters").style.display = revenue ? "" : "none";
    $("analyticsBody").style.display = revenue && !state.failed ? "" : "none";
    $("analyticsError").style.display = revenue && state.failed ? "" : "none";
    $("analyticsCommissionsPane").style.display = state.tab === "commissions" ? "" : "none";
    $("analyticsPerformancePane").style.display = state.tab === "performance" ? "" : "none";
    $("analyticsIncomePane").style.display = state.tab === "income" ? "" : "none";
    $("analyticsMorePane").style.display = AnalyticsMore.ids.includes(state.tab) ? "" : "none";
  }

  function selectTab(tab) {
    const wanted = TAB_PERMISSIONS[tab] ? tab : "revenue";
    state.tab = allowed(wanted) ? wanted : Object.keys(TAB_PERMISSIONS).find(allowed) || "revenue";
    AnalyticsHome.push(state.tab);
    if (state.tab === "revenue") fillPeriods();
    showPanes();
    if (state.tab === "commissions") return AnalyticsCommissions.load();
    if (state.tab === "performance") return AnalyticsPerformance.load();
    if (state.tab === "income") return AnalyticsIncome.load();
    if (AnalyticsMore.ids.includes(state.tab)) return AnalyticsMore.open(state.tab);
    if (!state.ready) return load();
    render();
    return Promise.resolve();
  }

  function segmented(hostId, attr, apply, activeClass) {
    const prop = attr.replace(/-(\w)/g, (_, c) => c.toUpperCase());
    $(hostId).addEventListener("click", (ev) => {
      const btn = ev.target.closest(`[data-${attr}]`);
      if (!btn) return;
      $(hostId).querySelectorAll(`[data-${attr}]`).forEach((b) => {
        b.classList.toggle(activeClass, b === btn);
        b.setAttribute("aria-pressed", String(b === btn));
      });
      apply(btn.dataset[prop]);
    });
  }

  function wire() {
    if (state.wired) return;
    state.wired = true;
    segmented("analyticsGrain", "grain", (v) => { state.grain = v; state.period = null; fillPeriods(); render(); }, "active");
    segmented("analyticsCompany", "company", (v) => { state.company = v; render(); }, "is-active");
    segmented("analyticsCurrency", "currency", (v) => { state.currency = v; render(); }, "is-active");
    $("analyticsPeriod").addEventListener("change", (e) => { state.period = e.target.value; state.compare = null; fillPeriods(); render(); });
    $("analyticsCompare").addEventListener("change", (e) => { state.compare = e.target.value; render(); });
    $("analyticsProduct").addEventListener("change", (e) => { state.product = e.target.value; render(); });
    $("analyticsCustomer").addEventListener("change", (e) => { state.customer = e.target.value; render(); });
    $("analyticsRetry").addEventListener("click", () => load());
    AnalyticsCompare.wire(segmented);
    AnalyticsCommissions.wire(segmented);
    AnalyticsPerformance.wire(segmented);
    AnalyticsIncome.wire(segmented);
    AnalyticsMore.wire(segmented);
    AnalyticsHub.wire();
  }

  window.AnalyticsPage = { selectTab, state, MONTHS, SIZES, COMPANIES, esc, money, periodsFor, thisMonth, isRunning, total, groupBy, inPeriod, filtered, ofCompany, usMissing, change, changeHtml, reviewNote, missingUsNote, showNotes };
  window.openAnalyticsTab = (id) => AnalyticsHub.open(id);

  // The sidebar opens the gallery; a link with a report in it opens that report after the load (router.js).
  window.loadFinanceAnalyticsPage = function loadFinanceAnalyticsPage() {
    wire();
    fillPeriods();
    state.ready = false;
    state.failed = false;
    return AnalyticsHub.home();
  };
})();
