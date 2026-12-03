/**
 * fe/public/js/finance-analytics-performance.js
 * Analytics page, Sales performance tab (D-068): the team ranked, or one salesperson. "Sales collected" is the
 * commission base (invoice before VAT, on the date it was fully paid), so every figure ties to the commission rows.
 * One currency at a time. No targets or quotas.
 */
window.AnalyticsPerformance = (() => {
  const state = { grain: "quarter", period: null, compare: null, currency: "USD", rep: "", rows: [], people: [], ready: false, ticket: 0 };
  const $ = (id) => document.getElementById(id);
  const page = () => window.AnalyticsPage;
  const esc = (v) => FinanceUI.esc(v);
  const money = (v) => FinanceUI.moneyHtml(v, state.currency);

  // Summed in cents so totals add up exactly. `base_amount` is sales collected, `amount` is commission.
  const sum = (rows, key) => rows.reduce((s, r) => s + Math.round(Number(r[key] || 0) * 100), 0) / 100;
  const sales = (rows) => sum(rows, "base_amount");
  const commission = (rows) => sum(rows, "amount");
  const changeHtml = (now, before) => page().changeHtml(page().change(now, before));
  const share = (part, whole) => (whole > 0 ? `${((part / whole) * 100).toFixed(1)}%` : "—");

  function periods() {
    const list = page().periodsFor(state.grain);
    const find = (key) => list.find((p) => p.key === key);
    if (!find(state.period)) {
      state.period = (list.find((p) => !page().isRunning(p)) || list[0]).key;
      state.compare = null;
    }
    const period = find(state.period);
    if (!find(state.compare)) {
      const lastYear = list.find((p) => p.year === period.year - 1 && p.index === period.index);
      state.compare = (lastYear || list[list.indexOf(period) + 1] || period).key;
    }
    [["salesPeriod", state.period], ["salesCompare", state.compare]].forEach(([id, value]) => {
      const el = $(id);
      el.innerHTML = list.map((p) => `<option value="${esc(p.key)}">${esc(p.label)}</option>`).join("");
      el.value = value;
    });
    return { period, compare: find(state.compare) };
  }

  function card(id, title, icon, valueHtml, footHtml, extraClass) {
    return `<div class="fv-card${extraClass ? ` ${esc(extraClass)}` : ""}" id="${esc(id)}">
      <div class="fv-card__top"><span>${esc(title)}</span><span class="fv-tile" aria-hidden="true"><i class="fa-solid ${esc(icon)}"></i></span></div>
      <div class="fv-card__value">${valueHtml}</div>
      <div class="fv-card__foot"><span>${footHtml}</span></div>
    </div>`;
  }

  // Groups of both periods by `key`, biggest now first.
  function compared(rows, period, compare, key) {
    const p = page();
    const now = p.groupBy(p.inPeriod(rows, period), key);
    const before = p.groupBy(p.inPeriod(rows, compare), key);
    return [...new Set([...now.keys(), ...before.keys()])]
      .map((name) => {
        const current = now.get(name) || [];
        const earlier = before.get(name) || [];
        return { name, now: sales(current), before: sales(earlier), commission: commission(current) };
      })
      .sort((a, b) => b.now - a.now || b.before - a.before || String(a.name).localeCompare(String(b.name)));
  }

  // The team in rank order, including salespeople with nothing in either period.
  function ranking(rows, period, compare) {
    const p = page();
    return state.people.map((person) => {
      const own = rows.filter((r) => r.salesperson_id === person.id);
      const current = p.inPeriod(own, period);
      return { id: person.id, name: person.name, now: sales(current), before: sales(p.inPeriod(own, compare)), commission: commission(current) };
    }).sort((a, b) => b.now - a.now || b.before - a.before || a.name.localeCompare(b.name));
  }

  function renderCards(mine, team, period, compare) {
    const p = page();
    const current = p.inPeriod(mine, period);
    const earlier = p.inPeriod(mine, compare);
    const versusHtml = (value, before) => `${changeHtml(value, before)} vs ${esc(compare.label)}`;
    const customers = new Set(current.map((r) => r.customer_id)).size;
    let thirdHtml;
    if (state.rep) {
      thirdHtml = card("salesCardShare", "Share of team", "fa-chart-pie", esc(share(sales(current), sales(p.inPeriod(team, period)))), `Of sales collected in ${esc(period.label)}`);
    } else {
      const top = ranking(team, period, compare).find((r) => r.now > 0);
      thirdHtml = card("salesCardTop", "Top salesperson", "fa-trophy", top ? `<span class="fv-an-name">${esc(top.name)}</span>` : "—", top ? money(top.now) : "Nothing collected in this period");
    }
    $("salesCards").innerHTML = card("salesCardCollected", "Sales collected", "fa-coins", money(sales(current)), versusHtml(sales(current), sales(earlier)), "fv-card--hero")
      + card("salesCardCommission", "Commission earned", "fa-hand-holding-dollar", money(commission(current)), versusHtml(commission(current), commission(earlier)))
      + thirdHtml
      + card("salesCardCustomers", "Customers who paid", "fa-users", esc(customers), esc(period.label));
  }

  // The eight quarters ending with the chosen period; the quarters it covers are highlighted.
  function renderTrend(mine, period) {
    const p = page();
    const quarters = p.periodsFor("quarter");
    const last = period.months[period.months.length - 1] < p.thisMonth() ? period.months[period.months.length - 1] : p.thisMonth();
    const at = Math.max(0, quarters.findIndex((q) => q.months.includes(last)));
    const shown = quarters.slice(at, at + 8).reverse().map((q) => ({ ...q, value: sales(p.inPeriod(mine, q)) }));
    const max = Math.max(0, ...shown.map((q) => q.value));
    $("salesTrend").innerHTML = shown.map((q) => {
      const tip = `${q.label}: ${FinanceFormat.formatMoney(q.value, state.currency)}`;
      const selected = q.months.some((m) => period.months.includes(m));
      return `<div class="fv-an-month${selected ? " is-selected" : ""}" role="listitem" data-quarter="${esc(q.key)}" title="${esc(tip)}" aria-label="${esc(tip)}">
        <div class="fv-an-month__stack" aria-hidden="true"><span class="fv-an-seg fv-an-seg--local" style="height:${max > 0 ? Math.max(0, (q.value / max) * 100).toFixed(2) : 0}%"></span></div>
        <span class="fv-an-month__label">${esc(`Q${q.index + 1} ${String(q.year).slice(2)}`)}</span>
      </div>`;
    }).join("");
  }

  function renderProducts(mine, period, compare) {
    const list = compared(mine, period, compare, "product_name");
    const max = Math.max(0, ...list.map((x) => x.now));
    $("salesProducts").innerHTML = list.length ? list.map((x) => `
      <div class="fv-an-product" data-product="${esc(x.name)}">
        <div class="fv-an-product__line"><span class="fv-an-product__name">${esc(x.name)}</span><span class="fv-num">${money(x.now)}</span></div>
        <div class="fv-an-product__line">
          <span class="fv-progress" role="presentation"><span class="fv-progress__fill" style="width:${max > 0 ? Math.max(0, (x.now / max) * 100).toFixed(2) : 0}%"></span></span>
          ${changeHtml(x.now, x.before)}
        </div>
      </div>`).join("") : '<div class="fv-sub">Nothing collected in these periods.</div>';
  }

  function renderTable(mine, team, period, compare) {
    const person = Boolean(state.rep);
    const list = person ? compared(mine, period, compare, "customer_name") : ranking(team, period, compare);
    const teamNow = sales(page().inPeriod(team, period));
    const shareHead = person ? "" : '<th scope="col" class="fv-num">Share</th>';
    $("salesHead").innerHTML = `<tr><th scope="col">${person ? "Customer" : "Salesperson"}</th><th scope="col" class="fv-num">${esc(compare.label)}</th><th scope="col" class="fv-num">${esc(period.label)}</th><th scope="col" class="fv-num">Change</th><th scope="col" class="fv-num">Commission</th>${shareHead}</tr>`;
    $("salesBody").innerHTML = list.length ? list.map((x, i) => {
      const nameHtml = person
        ? `<span class="fv-with-dot">${FinanceUI.avatar(x.name, FinanceUI.hueForId(i + 1))}<span>${esc(x.name)}</span></span>`
        : `<button type="button" class="fv-an-link fv-with-dot" data-open-rep="${esc(x.id)}">${FinanceUI.avatar(x.name, FinanceUI.hueForId(x.id))}<span>${esc(x.name)}</span></button>`;
      const shareHtml = person ? "" : `<td class="fv-num">${esc(share(x.now, teamNow))}</td>`;
      return `<tr data-row="${esc(x.name)}"><td>${nameHtml}</td><td class="fv-num">${money(x.before)}</td><td class="fv-num">${money(x.now)}</td><td class="fv-num">${changeHtml(x.now, x.before)}</td><td class="fv-num">${money(x.commission)}</td>${shareHtml}</tr>`;
    }).join("") : `<tr><td colspan="${person ? 5 : 6}" class="fv-an-empty">Nothing collected in these periods.</td></tr>`;
    const current = page().inPeriod(mine, period);
    const earlier = page().inPeriod(mine, compare);
    const shareFootHtml = person ? "" : `<td class="fv-num">${esc(share(sales(current), teamNow))}</td>`;
    $("salesFoot").innerHTML = list.length ? `<tr class="fv-total-row"><td><strong>Total</strong></td><td class="fv-num"><strong>${money(sales(earlier))}</strong></td><td class="fv-num"><strong>${money(sales(current))}</strong></td><td class="fv-num">${changeHtml(sales(current), sales(earlier))}</td><td class="fv-num"><strong>${money(commission(current))}</strong></td>${shareFootHtml}</tr>` : "";
  }

  function render() {
    if (!state.ready) return;
    const { period, compare } = periods();
    if (!state.people.some((x) => String(x.id) === state.rep)) state.rep = "";
    $("salesTeam").innerHTML = [{ id: "", name: "Whole team" }, ...[...state.people].sort((a, b) => a.name.localeCompare(b.name))]
      .map((x) => {
        const on = String(x.id) === state.rep;
        return `<button type="button" class="filter-tab fv-pill${on ? " active" : ""}" data-rep="${esc(x.id)}" aria-pressed="${on}">${esc(x.name)}</button>`;
      }).join("");

    const team = state.rows.filter((r) => r.currency === state.currency);
    const mine = state.rep ? team.filter((r) => String(r.salesperson_id) === state.rep) : team;
    const running = [period, compare].filter(page().isRunning).map((x) => x.label);
    $("salesNote").textContent = running.length ? `${running.join(" and ")} is not finished yet, so the periods may not be like for like.` : "";
    $("salesNote").style.display = running.length ? "" : "none";
    $("salesOpenCommissions").style.display = state.rep ? "" : "none";
    renderCards(mine, team, period, compare);
    renderTrend(mine, period);
    renderProducts(mine, period, compare);
    renderTable(mine, team, period, compare);
  }

  async function load() {
    const ticket = ++state.ticket;
    try {
      const data = await FinanceApi.getCommissionPerformance();
      if (ticket !== state.ticket) return;
      state.rows = data.rows || [];
      state.people = data.salespeople || [];
      state.ready = true;
      $("salesError").style.display = "none";
      $("salesContent").style.display = "";
      render();
    } catch (err) {
      if (ticket !== state.ticket) return;
      console.error("Failed to load sales performance:", err);
      state.ready = false;
      $("salesErrorText").textContent = describeLoadFailure("Sales performance", err);
      $("salesError").style.display = "";
      $("salesContent").style.display = "none";
    }
  }

  // Opens the Commissions tab on this salesperson, in the year of the chosen period when they earned in it.
  function openCommissions() {
    const { period } = periods();
    const earned = state.rows.some((r) => String(r.salesperson_id) === state.rep && r.month.startsWith(`${period.year}-`));
    AnalyticsCommissions.preset(state.rep, earned ? period.year : null);
    document.querySelector('#analyticsTabs [data-analytics-tab="commissions"]').click();
  }

  function wire(segmented) {
    segmented("salesGrain", "grain", (v) => { state.grain = v; state.period = null; render(); }, "active");
    segmented("salesCurrency", "currency", (v) => { state.currency = v; render(); }, "is-active");
    $("salesPeriod").addEventListener("change", (e) => { state.period = e.target.value; state.compare = null; render(); });
    $("salesCompare").addEventListener("change", (e) => { state.compare = e.target.value; render(); });
    $("salesTeam").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-rep]");
      if (!btn) return;
      state.rep = btn.dataset.rep;
      render();
      $("salesTeam").querySelector(`[data-rep="${CSS.escape(state.rep)}"]`)?.focus();
    });
    $("salesBody").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-open-rep]");
      if (!btn) return;
      state.rep = btn.dataset.openRep;
      render();
    });
    $("salesOpenCommissions").addEventListener("click", openCommissions);
    $("salesRetry").addEventListener("click", () => load());
  }

  return { load, wire };
})();
