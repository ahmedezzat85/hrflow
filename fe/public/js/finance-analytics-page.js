/**
 * fe/public/js/finance-analytics-page.js
 * Analytics page, Revenue (D-068): money received per period, company, product and customer.
 * One currency at a time. Only rows the server marks `counted` are revenue; the rest is shown as needing review.
 */
(() => {
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const FIRST_YEAR = 2023;
  const COMPANIES = { local: "Egypt", overseas: "US" };
  const SIZES = { month: 1, quarter: 3, half: 6, year: 12 };

  const state = { grain: "quarter", period: null, compare: null, company: "all", currency: "USD", product: "", customer: "", rows: [], loaded: "", ticket: 0, wired: false };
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

  function renderNotes(period, compare) {
    const notes = [];
    const running = [period, compare].filter(isRunning).map((p) => p.label);
    if (running.length) notes.push(`${esc(running.join(" and "))} is not finished yet, so the periods may not be like for like.`);
    const missing = [...new Set([period, compare].filter(usMissing).map((p) => p.year))];
    if (missing.length && state.company !== "local") {
      notes.push(`No US revenue is recorded for ${esc(missing.join(" and "))}. US and total figures are not like for like.`);
    }
    // Money the page does not count: no company or filter narrows it, so nothing disappears silently.
    const review = inPeriod(state.rows.filter((r) => !r.counted && r.currency === state.currency), period);
    if (review.length) {
      notes.push(`<span id="analyticsNotCounted">Not counted, needs review: ${money(total(review))} came in during ${esc(period.label)} with no invoice, revenue receipt or revenue category.</span>`);
    }
    const el = $("analyticsNotes");
    el.innerHTML = notes.map((n) => `<div>${n}</div>`).join("");
    el.style.display = notes.length ? "" : "none";
  }

  function fillFilter(id, allLabel, key, selected) {
    const names = [...new Set(state.rows.filter((r) => r.counted).map((r) => r[key]))].sort((a, b) => String(a).localeCompare(String(b)));
    const el = $(id);
    el.innerHTML = `<option value="">${esc(allLabel)}</option>` + names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
    el.value = names.includes(selected) ? selected : "";
    return el.value;
  }

  function render() {
    const list = periodsFor(state.grain);
    const period = find(list, state.period);
    const compare = find(list, state.compare);
    state.product = fillFilter("analyticsProduct", "All products", "product_name", state.product);
    state.customer = fillFilter("analyticsCustomer", "All customers", "customer_name", state.customer);
    const all = filtered();
    renderNotes(period, compare);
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

  // Loads the whole years both periods touch, so the month chart and the "not recorded" check have what they need.
  async function load(force) {
    const list = periodsFor(state.grain);
    const years = [find(list, state.period).year, find(list, state.compare).year];
    const range = { date_from: `${Math.min(...years)}-01-01`, date_to: `${Math.max(...years)}-12-31` };
    const key = `${range.date_from}:${range.date_to}`;
    const ticket = ++state.ticket;
    try {
      if (force || state.loaded !== key) {
        const data = await FinanceApi.getAnalyticsRevenue(range);
        if (ticket !== state.ticket) return;
        state.rows = data.rows || [];
        state.loaded = key;
      }
      $("analyticsError").style.display = "none";
      $("analyticsBody").style.display = "";
      render();
    } catch (err) {
      if (ticket !== state.ticket) return;
      console.error("Failed to load analytics:", err);
      state.loaded = "";
      $("analyticsErrorText").textContent = describeLoadFailure("Analytics", err);
      $("analyticsError").style.display = "";
      $("analyticsBody").style.display = "none";
    }
  }

  function segmented(hostId, attr, apply, activeClass) {
    $(hostId).addEventListener("click", (ev) => {
      const btn = ev.target.closest(`[data-${attr}]`);
      if (!btn) return;
      $(hostId).querySelectorAll(`[data-${attr}]`).forEach((b) => {
        b.classList.toggle(activeClass, b === btn);
        b.setAttribute("aria-pressed", String(b === btn));
      });
      apply(btn.dataset[attr]);
    });
  }

  function wire() {
    if (state.wired) return;
    state.wired = true;
    segmented("analyticsGrain", "grain", (v) => { state.grain = v; state.period = null; fillPeriods(); load(); }, "active");
    segmented("analyticsCompany", "company", (v) => { state.company = v; render(); }, "is-active");
    segmented("analyticsCurrency", "currency", (v) => { state.currency = v; render(); }, "is-active");
    $("analyticsPeriod").addEventListener("change", (e) => { state.period = e.target.value; state.compare = null; fillPeriods(); load(); });
    $("analyticsCompare").addEventListener("change", (e) => { state.compare = e.target.value; load(); });
    $("analyticsProduct").addEventListener("change", (e) => { state.product = e.target.value; render(); });
    $("analyticsCustomer").addEventListener("change", (e) => { state.customer = e.target.value; render(); });
    $("analyticsRetry").addEventListener("click", () => load(true));
  }

  window.loadFinanceAnalyticsPage = function loadFinanceAnalyticsPage() {
    wire();
    fillPeriods();
    return load(true);
  };
})();
