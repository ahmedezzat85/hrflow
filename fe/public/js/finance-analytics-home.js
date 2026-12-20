/**
 * fe/public/js/finance-analytics-home.js
 * Analytics home (D-069): what needs attention, then one chart card per pinned report with a one-line answer, all for
 * one shared period, comparison and currency. The same choice follows the user into the reports. Each card reads the
 * data its report reads, so the two cannot disagree. Read-only; no new endpoints. A card that cannot load says so and
 * still opens its report; an attention item that cannot load is left out.
 */
window.AnalyticsHome = (() => {
  const NONE = "none";
  const FIRST_YEAR = 2023;
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const SOURCES = [
    { key: "customer_invoices", label: "Customer invoices", cls: "invoices" },
    { key: "direct_other", label: "Direct and other receipts", cls: "direct" },
    { key: "us_company", label: "From the US company", cls: "us" },
    { key: "needs_review", label: "Needs review", cls: "review" },
  ];
  // The one choice every report follows. `seen` is what was last handed to a report, to tell what the user changed there.
  const shared = { grain: "quarter", period: null, compare: null, currency: "USD" };
  const state = { reports: [], ticket: 0, wired: false, tab: null, seen: null };

  const $ = (id) => document.getElementById(id);
  const page = () => window.AnalyticsPage;
  const esc = (v) => FinanceUI.esc(v);
  const pad = (n) => String(n).padStart(2, "0");
  const money = (v, cur) => FinanceUI.moneyHtml(v, cur || shared.currency).replace(/\.00(?!\d)/, "");
  const cents = (list) => list.reduce((s, v) => s + Math.round(Number(v || 0) * 100), 0) / 100;
  const periods = () => page().periodsFor(shared.grain);
  const byKey = (list, key) => list.find((p) => p.key === key);
  const lastDay = (month) => { const [y, m] = month.split("-").map(Number); return `${month}-${pad(new Date(y, m, 0).getDate())}`; };
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
  const range = (p) => ({ date_from: `${p.months[0]}-01`, date_to: lastDay(p.months[p.months.length - 1]) });
  const dayText = (iso) => { const [, m, d] = String(iso).split("-").map(Number); return `${d} ${MON[m - 1]}`; };

  // ---------- the shared choice ----------
  function resolve() {
    const list = periods();
    if (!byKey(list, shared.period)) { shared.period = (list.find((p) => !page().isRunning(p)) || list[0]).key; if (shared.compare !== NONE) shared.compare = null; }
    const period = byKey(list, shared.period);
    if (shared.compare !== NONE && !byKey(list, shared.compare)) shared.compare = (list[list.indexOf(period) + 1] || period).key;
    return { list, period, compare: shared.compare === NONE ? null : byKey(list, shared.compare) };
  }

  // Where each report keeps its choice. Compare and Commissions have controls of their own.
  function reportState(tab) {
    if (tab === "compare" || tab === "commissions") return null;
    if (tab === "income") return AnalyticsIncome.state;
    if (tab === "performance") return AnalyticsPerformance.state;
    if (tab === "revenue") return page().state;
    return AnalyticsMore.state;
  }
  const KEYS = ["grain", "period", "compare", "currency"];

  // Takes back what the user changed in the report they are leaving.
  function pull() {
    const s = state.tab && reportState(state.tab);
    if (s && state.seen) KEYS.forEach((k) => { if (s[k] !== state.seen[k] && s[k] !== null && s[k] !== undefined) shared[k] = s[k]; });
    state.tab = null;
  }

  // Hands the shared choice to a report before it loads. Its own controls are set to match.
  function push(tab) {
    pull();
    const s = reportState(tab);
    state.tab = tab;
    if (!s) return;
    const { period } = resolve();
    const noNone = tab === "revenue" || tab === "performance";
    Object.assign(s, { grain: shared.grain, period: shared.period, compare: noNone && shared.compare === NONE ? null : shared.compare, currency: shared.currency });
    state.seen = { grain: s.grain, period: period.key, compare: s.compare, currency: s.currency };
    const prefix = { income: "income", performance: "sales", revenue: "analytics" }[tab] || "more";
    const mark = (hostId, attr, value, cls) => {
      const host = $(hostId);
      if (host) host.querySelectorAll(`[data-${attr}]`).forEach((b) => { const on = b.getAttribute(`data-${attr}`) === value; b.classList.toggle(cls, on); b.setAttribute("aria-pressed", String(on)); });
    };
    mark(`${prefix}Grain`, "grain", shared.grain, "active");
    mark(`${prefix}Currency`, "currency", shared.currency, "is-active");
  }

  // ---------- data ----------
  // One request per question per visit: cards and the attention row share it.
  let cache = new Map();
  function once(key, fetcher) {
    if (!cache.has(key)) cache.set(key, fetcher());
    return cache.get(key);
  }
  const allYears = () => ({ date_from: `${FIRST_YEAR}-01-01`, date_to: `${page().thisMonth().slice(0, 4)}-12-31` });
  const incomeSeries = () => once("income", () => FinanceApi.getIncomeBySource({ ...allYears(), currency: "ALL", limit: 1 }).then((d) => (d.months || []).map((r) => ({ month: r.month, currency: r.currency, source: r.source, value: r.amount }))));
  const revenueRows = () => once("revenue", () => FinanceApi.getAnalyticsRevenue(allYears()).then((d) => (d.rows || []).filter((r) => r.counted).map((r) => ({ month: r.month, currency: r.currency, value: r.amount }))));
  const salesRows = () => once("sales", () => FinanceApi.getCommissionPerformance().then((d) => d.rows || []));
  const sum = (rows, months, source) => cents(rows.filter((r) => r.currency === shared.currency && months.includes(r.month) && (!source || r.source === source)).map((r) => r.value));

  // ---------- sentences and charts ----------
  function changeWords(now, before, compare) {
    if (!compare) return "";
    if (!before) return now ? `, with nothing in ${esc(compare.label)}` : "";
    const by = ((now - before) / Math.abs(before)) * 100;
    if (Math.abs(by) < 0.5) return `, about the same as ${esc(compare.label)}`;
    return `, ${by > 0 ? "up" : "down"} ${esc(Math.abs(by).toFixed(0))}% on ${esc(compare.label)}`;
  }

  function monthChart(year, period, parts) {
    const months = MON.map((label, i) => ({ label, key: `${year}-${pad(i + 1)}` })).filter((m) => m.key <= page().thisMonth())
      .map((m) => ({ ...m, values: parts.map((p) => sum(p.rows, [m.key], p.source)) }));
    const max = Math.max(0, ...months.map((m) => cents(m.values)));
    if (!max) return `<div class="fv-sub">Nothing to show for ${esc(year)}.</div>`;
    return `<div class="fv-an-months fv-an-months--home" role="list">${months.map((m) => {
      const tip = `${m.label} ${year}: ${FinanceFormat.formatMoney(cents(m.values), shared.currency)}`;
      const segs = parts.map((p, i) => (m.values[i] > 0 ? `<span class="fv-an-seg fv-an-seg--${esc(p.cls)}" style="height:${((m.values[i] / max) * 100).toFixed(2)}%"></span>` : "")).reverse().join("");
      return `<div class="fv-an-month${period.months.includes(m.key) ? " is-selected" : ""}" role="listitem" title="${esc(tip)}" aria-label="${esc(tip)}"><div class="fv-an-month__stack" aria-hidden="true">${segs}</div><span class="fv-an-month__label">${esc(m.label)}</span></div>`;
    }).join("")}</div>`;
  }

  // Running total, month by month: this year against the year before.
  function runningChart(year, now, before) {
    const W = 560, H = 190, left = 8, max = Math.max(1, ...now, ...before);
    const x = (i) => left + (i * (W - left * 2)) / 11;
    const y = (v) => H - 8 - (v / max) * (H - 24);
    const line = (values, cls) => (values.length ? `<polyline class="${esc(cls)}" points="${values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ")}"/>` : "");
    const dot = now.length ? `<circle class="fv-home-line__dot" cx="${x(now.length - 1).toFixed(1)}" cy="${y(now[now.length - 1]).toFixed(1)}" r="4"/>` : "";
    return `<svg class="fv-home-line" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(`Running total ${year} against ${year - 1}`)}">${line(before, "fv-home-line__before")}${line(now, "fv-home-line__now")}${dot}</svg>
      <div class="fv-home-axis" aria-hidden="true">${MON.map((m) => `<span>${esc(m)}</span>`).join("")}</div>
      <div class="fv-an-legend"><span><span class="fv-an-key fv-an-key--invoices" aria-hidden="true"></span>${esc(year)}: ${money(now[now.length - 1] || 0)}</span><span><span class="fv-an-key fv-home-key--before" aria-hidden="true"></span>${esc(year - 1)}${before.length ? `: ${money(before[before.length - 1])} in the full year` : ""}</span></div>`;
  }

  function rankList(rows, cls) {
    const max = Math.max(0, ...rows.map((r) => r.value));
    if (!rows.length || !max) return '<div class="fv-sub">Nothing to show in this period.</div>';
    return `<div class="fv-an-products">${rows.map((r) => `<div class="fv-an-product"><div class="fv-an-product__line"><span class="fv-an-product__name">${esc(r.label)}</span><span class="fv-num">${money(r.value)}</span></div><span class="fv-progress" role="presentation"><span class="fv-progress__fill fv-an-seg--${esc(cls)}" style="width:${((Math.max(0, r.value) / max) * 100).toFixed(2)}%"></span></span></div>`).join("")}</div>`;
  }

  // A report whose figure is one monthly series: revenue, sales and commissions.
  async function seriesCard(rows, subject, period, compare) {
    const now = sum(rows, period.months), before = compare ? sum(rows, compare.months) : 0;
    return {
      headline: `${esc(subject)} ${money(now)} in ${esc(period.label)}${changeWords(now, before, compare)}.`,
      body: monthChart(period.year, period, [{ rows, cls: "invoices" }]),
    };
  }

  const CARDS = {
    async income(period, compare) {
      const rows = await incomeSeries();
      const now = sum(rows, period.months), before = compare ? sum(rows, compare.months) : 0;
      return {
        headline: `Money in was ${money(now)} in ${esc(period.label)}${changeWords(now, before, compare)}.`,
        body: monthChart(period.year, period, SOURCES.map((s) => ({ rows, source: s.key, cls: s.cls })))
          + `<div class="fv-an-legend">${SOURCES.map((s) => `<span><span class="fv-an-key fv-an-key--${esc(s.cls)}" aria-hidden="true"></span>${esc(s.label)}</span>`).join("")}</div>`,
      };
    },
    async running(period) {
      const rows = await incomeSeries();
      const year = period.year, last = period.months[period.months.length - 1];
      const count = Number((last < page().thisMonth() ? last : page().thisMonth()).slice(5));
      const total = (y, n) => Array.from({ length: n }, (_, i) => sum(rows, Array.from({ length: i + 1 }, (__, m) => `${y}-${pad(m + 1)}`)));
      const now = total(year, count), before = total(year - 1, 12);
      const same = before[count - 1] || 0;
      const ahead = Math.round(((now[count - 1] || 0) - same) * 100) / 100;
      const headline = !before[11] ? `${money(now[count - 1] || 0)} so far in ${esc(year)}. Nothing is recorded for ${esc(year - 1)} to compare with.`
        : ahead === 0 ? `Level with ${esc(year - 1)} by ${esc(MON[count - 1])}.`
          : `${money(Math.abs(ahead))} ${ahead > 0 ? "ahead of" : "behind"} ${esc(year - 1)} by ${esc(MON[count - 1])}.`;
      return { headline, body: runningChart(year, now, before[11] ? before : []) };
    },
    async revenue(period, compare) { return seriesCard(await revenueRows(), "Revenue was", period, compare); },
    async compare(period, compare) {
      const rows = await revenueRows();
      const other = compare || period;
      const now = sum(rows, period.months), before = sum(rows, other.months);
      return { headline: `Revenue in ${esc(period.label)} was ${money(now)}${changeWords(now, before, compare)}.`, body: rankList([{ label: period.label, value: now }].concat(compare ? [{ label: compare.label, value: before }] : []), "invoices") };
    },
    async performance(period, compare) { return seriesCard((await salesRows()).map((r) => ({ month: r.month, currency: r.currency, value: r.base_amount })), "Sales collected", period, compare); },
    async commissions(period, compare) { return seriesCard((await salesRows()).map((r) => ({ month: r.month, currency: r.currency, value: r.amount })), "Commissions earned", period, compare); },
    async cash(period) {
      const end = range(period).date_to;
      const asOf = end < today() ? end : today();
      const b = await FinanceApi.getBalancesReport({ as_of_date: asOf, book: "consolidated" });
      const rows = (b.accounts || []).filter((a) => a.currency === shared.currency).map((a) => ({ label: a.account_name, value: Number(a.balance_as_of_date || 0) })).sort((x, y) => y.value - x.value);
      return { headline: `${money(Number((b.currency_totals || {})[shared.currency] || 0))} on hand at ${esc(dayText(asOf))}.`, body: rankList(rows.slice(0, 5), "invoices") };
    },
    async pnl(period, compare) {
      const get = (p) => FinanceApi.getProfitAndLossReport({ ...range(p), currency: shared.currency, basis: "cash", comparison: "none", book: "local" });
      const [now, before] = await Promise.all([get(period), compare ? get(compare) : null]);
      const net = Number(now.net_income || 0);
      return {
        headline: `Net ${net < 0 ? "loss" : "profit"} was ${money(Math.abs(net))} in ${esc(period.label)}${changeWords(net, before ? Number(before.net_income || 0) : 0, compare)}.`,
        body: rankList([{ label: "Revenue", value: Number(now.total_revenue || 0) }, { label: "Expenses", value: Number(now.total_expenses || 0) }], "invoices"),
      };
    },
    async spend(period, compare) {
      const get = (p) => FinanceApi.getCategorySummaryReport({ ...range(p), currency: shared.currency, book: "local" });
      const [now, before] = await Promise.all([get(period), compare ? get(compare) : null]);
      const total = Number(now.total_spent || 0), prior = before ? Number(before.total_spent || 0) : 0;
      const old = new Map(((before && before.categories) || []).map((c) => [c.category_id, Number(c.total_amount || 0)]));
      const cats = (now.categories || []).slice().sort((a, b) => b.total_amount - a.total_amount);
      const rise = compare ? cats.map((c) => ({ name: c.category_name, by: Number(c.total_amount || 0) - (old.get(c.category_id) || 0) })).sort((a, b) => b.by - a.by)[0] : null;
      return {
        headline: `Spending was ${money(total)} in ${esc(period.label)}${changeWords(total, prior, compare)}${rise && rise.by > 0 && total > prior ? `, mostly ${esc(rise.name)}` : ""}.`,
        body: rankList(cats.slice(0, 5).map((c) => ({ label: c.category_name, value: Number(c.total_amount || 0) })), "review"),
      };
    },
    async tax(period) {
      const r = range(period);
      const data = await FinanceApi.getStatutoryRemittedReport({ start_date: r.date_from, end_date: r.date_to, currency: shared.currency });
      const kinds = Object.entries(data.by_obligation_type || {}).map(([k, v]) => ({ label: k.replace(/_/g, " "), value: Number(v || 0) }));
      return { headline: `${money(Number(data.total_remitted || 0))} of tax and insurance was remitted in ${esc(period.label)}.`, body: rankList(kinds, "invoices") };
    },
  };

  // ---------- needs your attention ----------
  const ATTENTION = [
    { permission: "finance.report.read", async find(period) {
      const d = await FinanceApi.getIncomeBySource({ ...range(period), currency: "ALL", limit: 1000 });
      const mine = (d.items || []).filter((i) => i.source === "needs_review" && i.currency === shared.currency);
      return mine.length && { tone: "warn", key: "review", text: `${money(cents(mine.map((i) => i.amount)))} in ${esc(mine.length)} ${mine.length === 1 ? "deposit" : "deposits"} to review`, action: "Review them" };
    } },
    { permission: "finance.report.read", async find() {
      const d = await FinanceApi.getArAgingReport({ currency: shared.currency });
      const t = d.totals || {};
      const overdue = cents([t.days_1_30, t.days_31_60, t.days_61_90, t.days_over_90]);
      return overdue > 0 && { tone: "danger", key: "overdue", text: `${money(overdue)} of invoices overdue`, action: "See who owes us" };
    } },
    { permission: "finance.report.read", async find() {
      const list = await FinanceApi.listStatutoryObligations({});
      const open = (Array.isArray(list) ? list : list.items || [])
        .filter((o) => o.due_date && o.status !== "remitted" && Number(o.remaining_balance ?? o.amount_accrued) > 0)
        .sort((a, b) => a.due_date.localeCompare(b.due_date));
      const o = open[0];
      if (!o) return null;
      const name = String(o.obligation_type || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
      const late = o.due_date < today();
      return { tone: late ? "danger" : "info", key: "statutory", text: `${esc(name)} ${money(o.remaining_balance ?? o.amount_accrued, o.currency || "EGP")}, ${late ? "was due" : "due"} ${esc(dayText(o.due_date))}`, action: "Open the obligations" };
    } },
  ];

  function act(key) {
    if (key === "review") {
      AnalyticsHub.open("income");
      AnalyticsIncome.setView("transactions", "needs_review");
    } else if (key === "overdue" && typeof openReportFromLibrary === "function") {
      Router.navigate("a-finance-reports", "admin");
      openReportFromLibrary("ar-aging");
    } else if (key === "statutory") Router.navigate("a-finance-statutory", "admin");
  }

  async function renderAttention(period, ticket) {
    const host = $("analyticsAttention");
    const mine = ATTENTION.filter((a) => typeof SessionInfo === "undefined" || SessionInfo.hasPermission(a.permission));
    const found = await Promise.all(mine.map((a) => a.find(period).catch((err) => { console.warn("Analytics attention item unavailable:", err); return null; })));
    if (ticket !== state.ticket) return;
    const items = found.filter(Boolean);
    host.style.display = items.length ? "" : "none";
    $("analyticsAttentionList").innerHTML = items.map((i) => `<button type="button" class="fv-card fv-home-todo fv-home-todo--${esc(i.tone)}" data-todo="${esc(i.key)}"><span class="fv-home-todo__dot" aria-hidden="true"></span><span class="fv-home-todo__text">${i.text}</span><span class="fv-home-todo__action">${esc(i.action)} <i class="fa-solid fa-arrow-right" aria-hidden="true"></i></span></button>`).join("");
  }

  // ---------- the page ----------
  function fillControls(choice) {
    const options = choice.list.map((p) => `<option value="${esc(p.key)}">${esc(p.label)}</option>`).join("");
    $("homePeriod").innerHTML = options;
    $("homeCompare").innerHTML = `<option value="${NONE}">No comparison</option>` + choice.list.map((p) => `<option value="${esc(p.key)}">Compare: ${esc(p.label)}</option>`).join("");
    $("homePeriod").value = shared.period;
    $("homeCompare").value = shared.compare;
    $("homeGrain").querySelectorAll("[data-grain]").forEach((b) => { const on = b.dataset.grain === shared.grain; b.classList.toggle("active", on); b.setAttribute("aria-pressed", String(on)); });
    $("homeCurrency").querySelectorAll("[data-currency]").forEach((b) => { const on = b.dataset.currency === shared.currency; b.classList.toggle("is-active", on); b.setAttribute("aria-pressed", String(on)); });
  }

  function cardsFor(reports, period) {
    return reports.flatMap((r) => (r.id === "income"
      ? [{ report: r, kind: "income", title: r.title, note: period.label }, { report: r, kind: "running", title: `${r.title}, year so far`, note: `${period.year} against ${period.year - 1}` }]
      : [{ report: r, kind: r.id, title: r.title, note: period.label }]));
  }

  function render(reports) {
    pull();
    if (reports) state.reports = reports;
    wire();
    cache = new Map();
    const ticket = ++state.ticket;
    const choice = resolve();
    fillControls(choice);
    const cards = cardsFor(state.reports, choice.period);
    $("analyticsHomeCards").innerHTML = cards.map((c) => `<article class="fv-card fv-home-card" data-card="${esc(c.kind)}">
        <div class="fv-an-head"><h2 class="fv-an-title"><button type="button" class="fv-home-card__open" data-open="${esc(c.report.id)}">${esc(c.title)}</button></h2><span class="fv-sub">${esc(c.note)}</span></div>
        <div class="fv-home-card__body"><div class="fv-sub">Loading…</div></div>
      </article>`).join("");
    cards.forEach((c) => {
      const body = $("analyticsHomeCards").querySelector(`[data-card="${c.kind}"] .fv-home-card__body`);
      CARDS[c.kind](choice.period, choice.compare).then((made) => {
        if (ticket === state.ticket) body.innerHTML = `<p class="fv-home-card__headline">${made.headline}</p>${made.body}`;
      }).catch((err) => {
        console.warn("Analytics home card unavailable:", err);
        if (ticket === state.ticket) body.innerHTML = '<div class="fv-sub">These figures could not be loaded. Open the report to try again.</div>';
      });
    });
    renderAttention(choice.period, ticket);
  }

  function wire() {
    if (state.wired) return;
    state.wired = true;
    const pick = (hostId, attr, apply) => $(hostId).addEventListener("click", (ev) => { const b = ev.target.closest(`[data-${attr}]`); if (b) { apply(b.getAttribute(`data-${attr}`)); render(); } });
    const fresh = () => { if (shared.compare !== NONE) shared.compare = null; };
    pick("homeGrain", "grain", (v) => { shared.grain = v; shared.period = null; fresh(); });
    pick("homeCurrency", "currency", (v) => { shared.currency = v; });
    $("homePeriod").addEventListener("change", (e) => { shared.period = e.target.value; fresh(); render(); });
    $("homeCompare").addEventListener("change", (e) => { shared.compare = e.target.value; render(); });
    $("analyticsAttention").addEventListener("click", (ev) => { const b = ev.target.closest("[data-todo]"); if (b) act(b.dataset.todo); });
  }

  return { render, push, shared };
})();
