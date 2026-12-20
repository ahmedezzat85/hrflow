/**
 * fe/public/js/finance-analytics-more.js
 * Analytics, four report pages that read the existing finance reports (no new endpoints): Cash position, Profit and loss
 * summary, Spend by category, Tax and statutory. They share one page shell (period, comparison, currency, headline
 * cards, two lists, a table, a link to the full report). Read-only; the server decides every figure.
 * The profit and loss, spend and tax reports are the Egyptian entity (Local book), like Egypt income.
 */
window.AnalyticsMore = (() => {
  const NONE = "none"; // the Compare choice for a plain figure with no change shown
  const state = { id: null, grain: "quarter", period: null, compare: null, currency: "USD", ticket: 0, wired: false };
  const $ = (id) => document.getElementById(id);
  const page = () => window.AnalyticsPage;
  const esc = (v) => FinanceUI.esc(v);
  const money = (v) => FinanceUI.moneyHtml(v, state.currency).replace(/\.00(?!\d)/, "");
  const plain = (v) => FinanceFormat.formatMoney(v, state.currency);
  const cents = (list) => list.reduce((s, v) => s + Math.round(Number(v || 0) * 100), 0) / 100;
  const pct = (v) => `${Number(v || 0).toFixed(1)}%`;

  const periods = () => page().periodsFor(state.grain);
  const byKey = (list, key) => list.find((p) => p.key === key);
  const lastDay = (month) => { const [y, m] = month.split("-").map(Number); return `${month}-${String(new Date(y, m, 0).getDate()).padStart(2, "0")}`; };
  const range = (p) => ({ date_from: `${p.months[0]}-01`, date_to: lastDay(p.months[p.months.length - 1]) });
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const defaultCompare = (list, p) => list[list.indexOf(p) + 1] || p;

  // ---- small building blocks -------------------------------------------------------------------------------
  const change = (now, before) => page().changeHtml(page().change(now, before));
  const vs = (now, before, compare, period) => (compare ? `${change(now, before)} vs ${esc(compare.label)}` : esc(period.label));
  function card(title, value, foot, extra, key) {
    const mark = key ? `<span class="fv-an-key fv-an-key--${esc(key)}" aria-hidden="true"></span>` : "";
    return `<div class="fv-card${extra ? ` ${extra}` : ""}"><div class="fv-card__top"><span class="fv-inc-source">${mark}${esc(title)}</span></div><div class="fv-card__value">${value}</div><div class="fv-card__foot"><span>${foot}</span></div></div>`;
  }
  // One row of a list: label, amount, a bar sized against the largest row, and an optional note.
  function bars(rows, colour) {
    const max = Math.max(0, ...rows.map((r) => r.value));
    if (!rows.length || !max) return '<div class="fv-sub">Nothing to show in this period.</div>';
    return rows.map((r) => `<div class="fv-an-product"><div class="fv-an-product__line"><span class="fv-inc-source">${esc(r.label)}</span><span class="fv-num">${money(r.value)}</span></div><span class="fv-progress fv-progress--${colour}" role="presentation"><span class="fv-progress__fill" style="width:${((r.value / max) * 100).toFixed(2)}%"></span></span>${r.noteHtml ? `<span class="fv-sub">${r.noteHtml}</span>` : ""}</div>`).join("");
  }
  const panel = (title, body, cls) => `<div class="fv-card ${cls || "fv-inc-split__sources"}"><h2 class="fv-an-title">${esc(title)}</h2><div class="fv-an-products">${body}</div></div>`;
  function table(title, head, rows, empty) {
    $("moreTableTitle").textContent = title;
    $("moreTableHead").innerHTML = `<tr>${head.map((h) => `<th scope="col"${h.num ? ' class="fv-num"' : ""}>${esc(h.text)}</th>`).join("")}</tr>`;
    $("moreTableBody").innerHTML = rows.length ? rows.join("") : `<tr><td colspan="${head.length}" class="fv-an-empty">${esc(empty)}</td></tr>`;
    $("moreTableCard").style.display = "";
  }
  const td = (v, num) => `<td${num ? ' class="fv-num"' : ""}>${v}</td>`;

  // ---- cash: month ends and how long the money lasts ----------------------------------------------------------
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const outflows = (f) => -cents([].concat(f.operating_activities || [], f.investing_activities || [], f.financing_activities || []).map((a) => Number(a.amount || 0)).filter((v) => v < 0));
  // Cash on hand at each month end of the period's year, up to the end of the period (today for a running month).
  async function monthEnds(period, currency) {
    const last = period.months[period.months.length - 1];
    const months = MON.map((label, i) => ({ label, key: `${period.year}-${String(i + 1).padStart(2, "0")}` })).filter((m) => m.key <= last && m.key <= page().thisMonth());
    return Promise.all(months.map(async (m) => {
      const end = lastDay(m.key);
      const b = await FinanceApi.getBalancesReport({ as_of_date: end < today() ? end : today(), book: "consolidated" });
      return { ...m, value: Number((b.currency_totals || {})[currency] || 0) };
    }));
  }
  // Cash on hand divided by the average money paid out per month of the period. Null when nothing was paid out.
  function monthsOfCover(onHand, spent, period) {
    const count = period.months.filter((m) => m <= page().thisMonth()).length;
    const average = count ? spent / count : 0;
    return average > 0 && onHand > 0 ? { months: Math.floor(onHand / average), average: Math.round(average) } : null;
  }
  const coverWords = (cover) => (cover ? `about ${cover.months} ${cover.months === 1 ? "month" : "months"} of spending` : "");
  const moneyIn = (v, currency) => FinanceUI.moneyHtml(v, currency).replace(/\.00(?!\d)/, "");
  function cashLine(points, currency) {
    if (points.length < 2) return '<div class="fv-sub">The line needs at least two month ends.</div>';
    const W = 560, H = 170, max = Math.max(1, ...points.map((p) => p.value)), min = Math.min(0, ...points.map((p) => p.value));
    const x = (i) => 6 + (i * (W - 12)) / (points.length - 1);
    const y = (v) => H - 6 - ((v - min) / (max - min)) * (H - 18);
    const line = points.map((p, i) => `${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
    const spoken = points.map((p) => `${p.label} ${FinanceFormat.formatMoney(p.value, currency)}`).join(", ");
    const end = points[points.length - 1];
    return `<svg class="fv-home-line" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(`Cash at each month end: ${spoken}`)}"><polygon class="fv-home-line__area" points="${x(0)},${H - 6} ${line} ${x(points.length - 1)},${H - 6}"/><polyline class="fv-home-line__now" points="${line}"/><path class="fv-home-line__dot" d="M${x(points.length - 1).toFixed(1)},${y(end.value).toFixed(1)}h0"/></svg>
      <div class="fv-home-axis" aria-hidden="true">${points.map((p) => `<span>${esc(p.label)}</span>`).join("")}</div>
      <div class="fv-home-ends"><span>${esc(points[0].label)}: ${moneyIn(points[0].value, currency)}</span><span>${esc(end.label)}: ${moneyIn(end.value, currency)}</span></div>`;
  }

  // ---- the four reports ------------------------------------------------------------------------------------
  const REPORTS = {
    cash: {
      title: "Cash position",
      link: { key: "cash-flow", label: "Open the cash flow report" },
      foot: "Balances are every bank and cash account in this currency. Money in and out come from the cash flow report.",
      async load(period, compare) {
        const asOf = (p) => { const end = range(p).date_to; return end < today() ? end : today(); };
        const flow = (p) => FinanceApi.getCashFlowReport({ ...range(p), currency: state.currency, book: "consolidated" });
        const bal = (p) => FinanceApi.getBalancesReport({ as_of_date: asOf(p), book: "consolidated" });
        const [balances, flows, balancesBefore, flowsBefore, ends] = await Promise.all([bal(period), flow(period), compare ? bal(compare) : null, compare ? flow(compare) : null, monthEnds(period, state.currency)]);
        return { balances, flows, balancesBefore, flowsBefore, ends };
      },
      render(d, period, compare) {
        const onHand = (b) => Number(((b && b.currency_totals) || {})[state.currency] || 0);
        const parts = (f) => (f ? [].concat(f.operating_activities || [], f.investing_activities || [], f.financing_activities || []).map((a) => Number(a.amount || 0)) : []);
        const inn = (f) => cents(parts(f).filter((v) => v > 0));
        const out = (f) => -cents(parts(f).filter((v) => v < 0));
        const net = (f) => (f ? Number(f.net_change_in_cash || 0) : 0);
        const cover = monthsOfCover(onHand(d.balances), out(d.flows), period);
        const against = (now, before) => (compare ? `${change(now, before)} vs ${esc(compare.label)}` : esc(period.label));
        $("moreAnswer").innerHTML = `<p class="fv-inc-answer__headline">${money(onHand(d.balances))} on hand${cover ? `, ${coverWords(cover)}` : ""}.</p><p class="fv-sub">Cash ${net(d.flows) < 0 ? "fell" : "rose"} ${money(Math.abs(net(d.flows)))} in ${esc(period.label)}.${cover ? " Months of cover is cash divided by the average money paid out each month of the period. It is a guide, not a forecast." : ""}</p>`;
        $("moreAnswer").style.display = "";
        $("moreCards").innerHTML = card("Cash on hand", money(onHand(d.balances)), vs(onHand(d.balances), onHand(d.balancesBefore), compare, period), "fv-card--hero")
          + card("Money in", money(inn(d.flows)), against(inn(d.flows), inn(d.flowsBefore)), "", "invoices")
          + card("Money out", money(out(d.flows)), against(out(d.flows), out(d.flowsBefore)), "", "review")
          + card("Months of cover", cover ? esc(String(cover.months)) : "—", cover ? `at ${money(cover.average)} a month` : "Nothing was paid out", "", "direct");
        $("moreTrend").innerHTML = `<div class="fv-an-head"><h2 class="fv-an-title">Cash at each month end</h2><span class="fv-sub">${esc(period.year)}</span></div>${cashLine(d.ends, state.currency)}`;
        $("moreTrend").style.display = "";
        const accounts = (d.balances.accounts || []).filter((a) => a.currency === state.currency).map((a) => ({ label: `${a.account_name}${a.bank_name && a.bank_name !== "—" ? `, ${a.bank_name}` : ""}`, value: Math.max(0, Number(a.balance_as_of_date || 0)) })).sort((x, y) => y.value - x.value);
        const countries = Object.entries(d.balances.country_totals || {}).map(([label, by]) => ({ label, value: Math.max(0, Number((by || {})[state.currency] || 0)) })).filter((r) => r.value > 0).sort((x, y) => y.value - x.value);
        $("moreSplit").innerHTML = panel("Cash by account", bars(accounts, "invoices"), "fv-inc-split__chart") + panel("Where it sits", bars(countries, "us"));
        $("moreTableCard").style.display = "none";
      },
    },

    pnl: {
      title: "Profit and loss summary",
      link: { key: "profit-and-loss", label: "Open the Local profit and loss" },
      foot: "Cash basis, Local book. The full statement has every line and the accrual view.",
      load(period, compare) {
        const get = (p) => FinanceApi.getProfitAndLossReport({ ...range(p), currency: state.currency, basis: "cash", comparison: "none", book: "local" });
        return Promise.all([get(period), compare ? get(compare) : null]).then(([now, before]) => ({ now, before }));
      },
      render(d, period, compare) {
        const n = d.now, b = d.before || {};
        const note = (cmp, cur, before) => (compare ? `${change(cur, before)} vs ${esc(compare.label)}` : esc(period.label));
        $("moreCards").innerHTML = card("Revenue", money(n.total_revenue), note(compare, n.total_revenue, b.total_revenue), "fv-card--hero")
          + card("Expenses", money(n.total_expenses), note(compare, n.total_expenses, b.total_expenses), "", "review")
          + card("Net profit", money(n.net_income), note(compare, n.net_income, b.net_income), "", "invoices")
          + card("Net margin", pct(n.net_margin_pct), compare ? `${esc(pct(b.net_margin_pct))} in ${esc(compare.label)}` : esc(period.label), "", "direct");
        const rows = (items) => (items || []).map((i) => ({ label: i.category_name, value: Math.max(0, Number(i.amount || 0)), noteHtml: `${esc(pct(i.percentage))} of the total` }));
        $("moreSplit").innerHTML = panel("Revenue", bars(rows(n.revenue_items), "invoices"), "fv-inc-split__chart") + panel("Expenses", bars(rows(n.expense_items), "review"));
        $("moreTableCard").style.display = "none";
        if (n.basis_note) $("moreFoot").textContent = `${n.basis_note}. ${REPORTS.pnl.foot}`;
      },
    },

    spend: {
      title: "Spend by category",
      link: { key: "category-summary", label: "Open the category summary" },
      foot: "Money paid out of Local book accounts, grouped by category. Internal transfers between own accounts are not spending.",
      load(period, compare) {
        const get = (p) => FinanceApi.getCategorySummaryReport({ ...range(p), currency: state.currency, book: "local" });
        return Promise.all([get(period), compare ? get(compare) : null]).then(([now, before]) => ({ now, before }));
      },
      render(d, period, compare) {
        const cats = (d.now.categories || []).slice().sort((x, y) => y.total_amount - x.total_amount);
        const before = new Map(((d.before && d.before.categories) || []).map((c) => [c.category_id, Number(c.total_amount || 0)]));
        const total = Number(d.now.total_spent || 0);
        const prior = d.before ? Number(d.before.total_spent || 0) : 0;
        const top = cats[0];
        const top3 = cents(cats.slice(0, 3).map((c) => c.total_amount));
        const rise = compare ? cats.map((c) => ({ c, by: Number(c.total_amount || 0) - (before.get(c.category_id) || 0) })).sort((x, y) => y.by - x.by)[0] : null;
        $("moreCards").innerHTML = card("Total spent", money(total), vs(total, prior, compare, period), "fv-card--hero")
          + card("Largest category", top ? money(top.total_amount) : money(0), top ? `${esc(top.category_name)}, ${esc(pct(top.percentage))}` : "No spending", "", "review")
          + card("Top three", total > 0 ? esc(pct((top3 / total) * 100)) : "—", `${esc(String(cats.length))} ${cats.length === 1 ? "category" : "categories"} in all`, "", "direct")
          + (rise && rise.by > 0 ? card("Biggest increase", money(rise.by), esc(rise.c.category_name), "", "us") : "");
        const rows = cats.slice(0, 8).map((c) => ({ label: c.category_name, value: Math.max(0, Number(c.total_amount || 0)), noteHtml: compare ? `${change(c.total_amount, before.get(c.category_id) || 0)} vs ${esc(compare.label)}` : `${esc(pct(c.percentage))} of the total` }));
        $("moreSplit").innerHTML = panel("Top categories", bars(rows, "review"), "fv-inc-split__chart");
        table("All categories", [{ text: "Category" }, { text: "Payments", num: true }, { text: "Amount", num: true }, { text: "Share", num: true }].concat(compare ? [{ text: `vs ${compare.label}`, num: true }] : []),
          cats.map((c) => {
            const cells = td(esc(c.category_name)) + td(esc(String(c.transaction_count)), true) + td(FinanceUI.moneyHtml(c.total_amount, state.currency), true) + td(esc(pct(c.percentage)), true)
              + (compare ? td(change(c.total_amount, before.get(c.category_id) || 0), true) : "");
            return `<tr>${cells}</tr>`;
          }),
          "No spending in this period.");
      },
    },

    tax: {
      title: "Tax and statutory",
      link: { key: "statutory-remitted", label: "Open the statutory report" },
      foot: "Shows what was recorded. HRFlow never works out tax; the accountant does.",
      async load(period, compare) {
        const span = (p) => { const r = range(p); return { start_date: r.date_from, end_date: r.date_to, currency: state.currency }; };
        const [now, before, withheld] = await Promise.all([FinanceApi.getStatutoryRemittedReport(span(period)), compare ? FinanceApi.getStatutoryRemittedReport(span(compare)) : null, FinanceApi.getWithholdingCreditsReport(span(period))]);
        return { now, before, withheld };
      },
      render(d, period, compare) {
        const n = d.now, items = n.items || [];
        const type = (r, k) => Number(((r && r.by_obligation_type) || {})[k] || 0);
        const social = (r) => type(r, "social_insurance_employee") + type(r, "social_insurance_employer");
        const open = items.filter((i) => Number(i.amount_accrued || 0) - Number(i.amount_remitted || 0) > 0.005);
        const owed = cents(open.map((i) => Number(i.amount_accrued || 0) - Number(i.amount_remitted || 0)));
        const foot = (cur, before) => (compare ? `${change(cur, before)} vs ${esc(compare.label)}` : esc(period.label));
        $("moreCards").innerHTML = card("Remitted", money(n.total_remitted), foot(Number(n.total_remitted || 0), d.before ? Number(d.before.total_remitted || 0) : 0), "fv-card--hero")
          + card("Income tax", money(type(n, "income_tax")), foot(type(n, "income_tax"), type(d.before, "income_tax")), "", "invoices")
          + card("Social insurance", money(social(n)), foot(social(n), social(d.before)), "", "direct")
          + card("Still to pay", money(owed), `${esc(String(open.length))} ${open.length === 1 ? "obligation is" : "obligations are"} open`, "", "review")
          + card("Withheld by customers", money(d.withheld.total_withheld), "Recorded on receipts", "", "us");
        const label = (k) => ({ income_tax: "Income tax", social_insurance_employee: "Social insurance, employee", social_insurance_employer: "Social insurance, employer", vat: "VAT", withholding_tax: "Withholding tax" })[k] || String(k).replace(/_/g, " ");
        const kinds = Object.entries(n.by_obligation_type || {}).map(([k, v]) => ({ label: label(k), value: Math.max(0, Number(v || 0)) })).sort((x, y) => y.value - x.value);
        const months = Object.entries(n.by_period || {}).map(([k, v]) => ({ label: k, value: Math.max(0, Number(v || 0)) })).sort((x, y) => (x.label < y.label ? 1 : -1));
        $("moreSplit").innerHTML = panel("By kind", bars(kinds, "invoices"), "fv-inc-split__chart") + panel("By period", bars(months, "direct"));
        table("Obligations", [{ text: "Period" }, { text: "Kind" }, { text: "Due" }, { text: "Accrued", num: true }, { text: "Remitted", num: true }, { text: "Status" }],
          items.map((i) => {
            const toneClass = i.status === "remitted" ? "pill-success" : "pill-warning";
            const cells = td(esc(i.period)) + td(esc(label(i.obligation_type))) + td(esc(i.due_date || "—")) + td(FinanceUI.moneyHtml(i.amount_accrued, state.currency), true)
              + td(FinanceUI.moneyHtml(i.amount_remitted, state.currency), true) + td(`<span class="badge-pill ${toneClass}">${esc(String(i.status).replace(/_/g, " "))}</span>`);
            return `<tr>${cells}</tr>`;
          }),
          "No obligations in this period.");
      },
    },
  };

  // ---- loading ---------------------------------------------------------------------------------------------
  function fillPeriods() {
    const list = periods();
    if (!state.period || !byKey(list, state.period)) { state.period = (list.find((p) => !page().isRunning(p)) || list[0]).key; if (state.compare !== NONE) state.compare = null; }
    if (state.compare !== NONE && (!state.compare || !byKey(list, state.compare))) state.compare = defaultCompare(list, byKey(list, state.period)).key;
    $("morePeriod").innerHTML = list.map((p) => `<option value="${esc(p.key)}">${esc(p.label)}</option>`).join("");
    $("moreCompare").innerHTML = `<option value="${NONE}">No comparison</option>` + list.map((p) => `<option value="${esc(p.key)}">Compare: ${esc(p.label)}</option>`).join("");
    $("morePeriod").value = state.period;
    $("moreCompare").value = state.compare;
  }

  async function load() {
    const def = REPORTS[state.id];
    if (!def) return;
    const ticket = ++state.ticket;
    const list = periods();
    const period = byKey(list, state.period);
    const compare = state.compare === NONE ? null : (byKey(list, state.compare) || defaultCompare(list, period));
    $("moreError").style.display = "none";
    $("moreAnswer").style.display = "none";
    $("moreTrend").style.display = "none";
    try {
      const data = await def.load(period, compare);
      if (ticket !== state.ticket) return; // a newer choice is already loading
      $("moreFoot").textContent = def.foot;
      def.render(data, period, compare);
    } catch (err) {
      if (ticket !== state.ticket) return;
      $("moreErrorText").textContent = `${def.title} could not load. ${err && err.message ? err.message : ""}`.trim();
      $("moreError").style.display = "";
    }
  }

  async function openLink() {
    const def = REPORTS[state.id];
    const period = byKey(periods(), state.period);
    if (!def || !period || typeof openReportFromLibrary !== "function") return;
    const r = range(period);
    if (window.FinanceBookView) FinanceBookView.set("reports", state.id === "cash" ? "consolidated" : "local");
    await Router.navigate("a-finance-reports", "admin");
    await openReportFromLibrary(def.link.key);
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
    set("reportShellPeriodPreset", "custom");
    set("reportShellDateFrom", r.date_from);
    set("reportShellDateTo", r.date_to);
    set("reportShellCurrency", state.currency);
    if (typeof onReportShellFilterChanged === "function") onReportShellFilterChanged();
  }

  function open(id) {
    state.id = id;
    $("moreLink").querySelector("span").textContent = REPORTS[id].link.label;
    $("moreTableCard").style.display = "none";
    fillPeriods();
    return load();
  }

  function wire(segmented) {
    if (state.wired) return;
    state.wired = true;
    segmented("moreGrain", "grain", (v) => { state.grain = v; state.period = null; if (state.compare !== NONE) state.compare = null; fillPeriods(); load(); }, "active");
    segmented("moreCurrency", "currency", (v) => { state.currency = v; load(); }, "is-active");
    $("morePeriod").addEventListener("change", (e) => { state.period = e.target.value; if (state.compare !== NONE) state.compare = null; fillPeriods(); load(); });
    $("moreCompare").addEventListener("change", (e) => { state.compare = e.target.value; load(); });
    $("moreRetry").addEventListener("click", () => load());
    $("moreLink").addEventListener("click", openLink);
  }

  return { wire, open, monthEnds, monthsOfCover, coverWords, cashLine, outflows, ids: Object.keys(REPORTS), titles: Object.fromEntries(Object.entries(REPORTS).map(([k, v]) => [k, v.title])), state };
})();
