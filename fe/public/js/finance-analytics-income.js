/**
 * fe/public/js/finance-analytics-income.js
 * Analytics, Egypt income (D-070): all money received by the Egyptian entity (Local book) in four sources, tied to the
 * Local profit and loss. Read-only. The server decides every classification and the reconciliation; this file only
 * shows them. One currency at a time; money from the US company is listed with what was sent and what was credited.
 */
window.AnalyticsIncome = (() => {
  const SOURCES = [
    { key: "customer_invoices", label: "Customer invoices", cls: "invoices" },
    { key: "direct_other", label: "Direct and other receipts", cls: "direct" },
    { key: "us_company", label: "From the US company", cls: "us" },
    { key: "needs_review", label: "Needs review", cls: "review" },
  ];
  const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const FIRST_YEAR = 2023;
  const state = { grain: "quarter", period: null, compare: null, currency: "USD", view: "overview", filter: "all", find: "", series: [], detail: null, ticket: 0, ready: false, watching: false };
  const $ = (id) => document.getElementById(id);
  const page = () => window.AnalyticsPage;
  const esc = (v) => FinanceUI.esc(v);
  const money = (v, cur) => FinanceUI.moneyHtml(v, cur || state.currency);
  const plain = (v, cur) => FinanceFormat.formatMoney(v, cur || state.currency);
  const label = (key) => (SOURCES.find((s) => s.key === key) || {}).label || key;
  const cents = (list) => list.reduce((s, v) => s + Math.round(Number(v || 0) * 100), 0) / 100;

  // ---- periods and figures ---------------------------------------------------------------------------------
  const periods = () => page().periodsFor(state.grain);
  const byKey = (list, key) => list.find((p) => p.key === key);
  const lastDay = (month) => { const [y, m] = month.split("-").map(Number); return `${month}-${String(new Date(y, m, 0).getDate()).padStart(2, "0")}`; };
  const range = (p) => ({ date_from: `${p.months[0]}-01`, date_to: lastDay(p.months[p.months.length - 1]) });
  // The period just before this one (the list is newest first).
  const defaultCompare = (list, p) => list[list.indexOf(p) + 1] || p;
  const NONE = "none"; // the Compare choice for a plain figure with no change shown
  // Headline figures drop a ".00"; anything with cents keeps it. Tables and the tie-out always show cents.
  const whole = (v, cur) => money(v, cur).replace(/\.00(?!\d)/, "");
  const wholeText = (v, cur) => plain(v, cur).replace(/\.00(?!\d)/, "");

  // Money of one source (or all) over some months, in the chosen currency, from the monthly series.
  function sum(months, source) {
    return cents(state.series.filter((r) => r.currency === state.currency && months.includes(r.month) && (!source || r.source === source)).map((r) => r.amount));
  }

  function fillPeriods() {
    const list = periods();
    if (!state.period || !byKey(list, state.period)) { state.period = (list.find((p) => !page().isRunning(p)) || list[0]).key; if (state.compare !== NONE) state.compare = null; }
    const period = byKey(list, state.period);
    if (state.compare !== NONE && (!state.compare || !byKey(list, state.compare))) state.compare = defaultCompare(list, period).key;
    $("incomePeriod").innerHTML = list.map((p) => `<option value="${esc(p.key)}">${esc(p.label)}</option>`).join("");
    $("incomeCompare").innerHTML = `<option value="${NONE}">No comparison</option>` + list.map((p) => `<option value="${esc(p.key)}">Compare: ${esc(p.label)}</option>`).join("");
    $("incomePeriod").value = state.period;
    $("incomeCompare").value = state.compare;
  }

  // ---- loading ---------------------------------------------------------------------------------------------
  async function load() {
    const ticket = ++state.ticket;
    $("incomeError").style.display = "none";
    const list = periods();
    const period = byKey(list, state.period) || list[0];
    try {
      const nowYear = Number(page().thisMonth().slice(0, 4));
      const [series, detail] = await Promise.all([
        FinanceApi.getIncomeBySource({ date_from: `${FIRST_YEAR}-01-01`, date_to: `${nowYear}-12-31`, currency: "ALL", limit: 1 }),
        FinanceApi.getIncomeBySource({ ...range(period), currency: "ALL", limit: 1000 }),
      ]);
      if (ticket !== state.ticket) return;
      state.series = series.months || [];
      state.detail = detail;
      state.ready = true;
      render();
    } catch (err) {
      if (ticket !== state.ticket) return;
      console.error("Failed to load income by source:", err);
      state.ready = false;
      $("incomeContent").style.display = "none";
      $("incomeError").style.display = "";
      $("incomeErrorText").textContent = typeof describeLoadFailure === "function" ? describeLoadFailure("Egypt income", err) : "Egypt income could not be loaded.";
    }
  }

  // ---- rendering -------------------------------------------------------------------------------------------
  function card(id, title, key, value, foot, extra) {
    const mark = key ? `<span class="fv-an-key fv-an-key--${esc(key)}" aria-hidden="true"></span>` : "";
    return `<div class="fv-card${extra ? ` ${extra}` : ""}" id="${id}"><div class="fv-card__top"><span class="fv-inc-source">${mark}${esc(title)}</span></div><div class="fv-card__value">${value}</div><div class="fv-card__foot"><span>${foot}</span></div></div>`;
  }
  const vs = (now, before, compare, period) => (compare ? `${page().changeHtml(page().change(now, before))} vs ${esc(compare.label)}` : esc(period.label));

  // US-company money sent in USD but credited in another currency sits in that currency's figures.
  function convertedSent(detail) {
    return cents((detail.transfers || []).filter((t) => t.counted && t.from_currency === "USD" && t.to_currency !== "USD").map((t) => t.from_amount));
  }

  function renderCards(period, compare, detail) {
    const now = sum(period.months);
    const before = compare ? sum(compare.months) : 0;
    const us = sum(period.months, "us_company");
    const usTransfers = (detail.transfers || []).filter((t) => t.counted && t.to_currency === state.currency).length;
    const sentElsewhere = state.currency === "USD" ? convertedSent(detail) : 0;
    const usFoot = state.currency === "EGP"
      ? `${esc(String(usTransfers))} ${usTransfers === 1 ? "transfer" : "transfers"} credited, ${esc(wholeText(cents((detail.transfers || []).filter((t) => t.counted && t.to_currency === "EGP").map((t) => t.from_amount)), "USD"))} sent`
      : `${esc(String(usTransfers))} ${usTransfers === 1 ? "transfer" : "transfers"} received in USD${sentElsewhere ? `. ${esc(wholeText(sentElsewhere, "USD"))} more was credited in EGP` : ""}`;
    const pct = (v) => (now > 0 ? `${((v / now) * 100).toFixed(1)}% of money in` : "No money in");
    const share = (key) => esc(pct(sum(period.months, key)));
    $("incomeCards").innerHTML = card("incomeCard-total", "Money in", "", whole(now), vs(now, before, compare, period), "fv-card--hero")
      + card("incomeCard-invoices", "Customer invoices", "invoices", whole(sum(period.months, "customer_invoices")), share("customer_invoices"))
      + card("incomeCard-direct", "Direct and other receipts", "direct", whole(sum(period.months, "direct_other")), share("direct_other"))
      + card("incomeCard-us", "From the US company", "us", whole(us), usFoot);
    const review = (detail.items || []).filter((i) => i.source === "needs_review" && i.currency === state.currency);
    const box = $("incomeReview");
    box.style.display = review.length ? "" : "none";
    $("incomeReviewText").textContent = review.length
      ? `${wholeText(cents(review.map((i) => i.amount)))} needs review. ${review.length} ${review.length === 1 ? "deposit has" : "deposits have"} no invoice, receipt or category. ${review.length === 1 ? "It is" : "They are"} still counted in the profit and loss.`
      : "";
  }

  function renderLegend() {
    $("incomeLegend").innerHTML = SOURCES.map((s) => `<span><span class="fv-an-key fv-an-key--${s.cls}" aria-hidden="true"></span>${esc(s.label)}</span>`).join("");
  }

  function renderMonths(period) {
    const year = period.year;
    const started = page().thisMonth();
    const months = MONTH_NAMES.map((name, i) => {
      const key = `${year}-${String(i + 1).padStart(2, "0")}`;
      return { key, short: name.slice(0, 3), parts: SOURCES.map((s) => sum([key], s.key)) };
    }).filter((m) => m.key <= started);
    const max = Math.max(0, ...months.map((m) => cents(m.parts)));
    const h = (v) => (max > 0 ? Math.max(0, (v / max) * 100).toFixed(2) : 0);
    $("incomeMonths").innerHTML = months.map((m) => {
      const tip = `${m.short} ${year}: ${plain(cents(m.parts))}`;
      const segs = SOURCES.map((s, i) => (m.parts[i] > 0 ? `<span class="fv-an-seg fv-an-seg--${s.cls}" style="height:${h(m.parts[i])}%"></span>` : "")).reverse().join("");
      return `<div class="fv-an-month${period.months.includes(m.key) ? " is-selected" : ""}" role="listitem" data-month="${m.key}" title="${esc(tip)}" aria-label="${esc(tip)}"><div class="fv-an-month__stack" aria-hidden="true">${segs}</div><span class="fv-an-month__label">${esc(m.short)}</span></div>`;
    }).join("");
  }

  function renderSources(period) {
    const total = sum(period.months);
    $("incomeSources").innerHTML = SOURCES.map((s) => {
      const v = sum(period.months, s.key);
      const pctNum = total > 0 ? (v / total) * 100 : 0;
      return `<div class="fv-an-product" data-source="${s.key}"><div class="fv-an-product__line"><span class="fv-inc-source"><span class="fv-an-key fv-an-key--${s.cls}" aria-hidden="true"></span>${esc(s.label)}</span><span class="fv-num">${whole(v)}</span></div><span class="fv-progress fv-progress--${s.cls}" role="presentation"><span class="fv-progress__fill" style="width:${pctNum.toFixed(2)}%"></span></span></div>`;
    }).join("");
  }

  function renderMonthCards(period, compared) {
    const now = page().thisMonth();
    const shown = period.months.filter((m) => m <= now);
    $("incomeMonthCards").innerHTML = shown.map((m) => {
      const [y, mm] = m.split("-").map(Number);
      const prev = mm === 1 ? `${y - 1}-12` : `${y}-${String(mm - 1).padStart(2, "0")}`;
      const parts = SOURCES.map((s) => sum([m], s.key));
      const totalNow = cents(parts);
      const before = sum([prev]);
      const bar = totalNow > 0 ? parts.map((v, i) => (v > 0 ? `<span class="fv-inc-bar__seg fv-an-seg--${SOURCES[i].cls}" style="width:${((v / totalNow) * 100).toFixed(2)}%"></span>` : "")).join("") : "";
      return `<div class="fv-card fv-inc-month" data-month-card="${m}"><div class="fv-card__top"><span>${esc(MONTH_NAMES[mm - 1])}</span>${compared ? page().changeHtml(page().change(totalNow, before)) : ""}</div><div class="fv-card__value">${whole(totalNow)}</div><div class="fv-inc-bar" aria-hidden="true">${bar}</div></div>`;
    }).join("");
  }

  // Sources flow into the profit and loss revenue: ribbons sized by amount, with the figure they land in beside them.
  function renderFlow(period, detail) {
    $("incomeFlowPeriod").textContent = period.label;
    const parts = SOURCES.map((s) => ({ ...s, v: Math.max(0, sum(period.months, s.key)) })).filter((s) => s.v > 0);
    const total = cents(parts.map((p) => p.v));
    const rec = (detail.reconciliation || []).find((r) => r.currency === state.currency);
    if (!total) { $("incomeFlow").innerHTML = '<div class="fv-sub">No money came in during this period.</div>'; return; }
    const H = 200, gap = 8;
    const usable = H - gap * (parts.length - 1);
    let y = 0, ry = gap;
    let rib = "", bars = "";
    parts.forEach((p) => {
      const h = Math.max(3, (p.v / total) * usable);
      const rh = (p.v / total) * (H - 2 * gap);
      rib += `<path class="fv-inc-ribbon fv-inc-ribbon--${p.cls}" d="M8,${y} C164,${y} 164,${ry} 320,${ry} L320,${ry + rh} C164,${ry + rh} 164,${y + h} 8,${y + h} Z"/>`;
      bars += `<rect class="fv-inc-node fv-inc-node--${p.cls}" x="0" y="${y}" width="8" height="${h}" rx="2"/>`;
      y += h + gap;
      ry += rh;
    });
    const revenue = rec ? rec.profit_and_loss_revenue : total;
    const tied = !rec || Math.abs(rec.difference) < 0.005;
    const notIncome = ((detail.totals_by_currency || {})[state.currency] || {}).not_income || 0;
    const spoken = parts.map((p) => `${p.label} ${plain(p.v)}`).join(", ");
    $("incomeFlow").innerHTML = `<svg class="fv-inc-flow__svg" viewBox="0 0 320 ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(`${spoken}, into Local profit and loss revenue of ${plain(revenue)}`)}">${rib}${bars}</svg>
      <div class="fv-inc-flow__land">
        <div class="fv-card fv-card--hero"><div class="fv-card__top"><span>Local profit and loss, revenue</span></div><div class="fv-card__value">${whole(revenue)}</div></div>
        <div class="fv-inc-match${tied ? "" : " is-off"}"><i class="fa-solid ${tied ? "fa-check" : "fa-triangle-exclamation"}" aria-hidden="true"></i><span>${tied ? "Matches" : "Does not match"}. Difference ${esc(plain(rec ? rec.difference : 0))}</span></div>
        ${notIncome ? `<div class="fv-inc-note">Not income: ${esc(wholeText(notIncome))} moved between own accounts</div>` : ""}
      </div>`;
  }

  // ---- transfers -------------------------------------------------------------------------------------------
  const FLAG_TEXT = { no_reference: "No reference", not_settled: "Not settled", possible_duplicate: "May be recorded twice" };
  const statusPillArgs = (t) => [t.settlement_status === "settled" && t.confirmed_leg === "both" ? "settled" : "waiting", t.settlement_status === "settled" ? "Settled" : String(t.settlement_status || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())];
  const flagPills = (t) => (t.flags || []).filter((f) => f !== "not_settled").map((f) => FinanceUI.statusPill("waiting", FLAG_TEXT[f] || f)).join(" ");
  const received = (t) => (t.to_currency === t.from_currency ? `${money(t.to_amount, t.to_currency)} <span class="fv-sub">received</span>` : `${money(t.to_amount, t.to_currency)} <span class="fv-sub">credited</span>`);

  const shortDate = (iso) => { const [, m, d] = String(iso).split("-").map(Number); return `${d} ${MONTH_NAMES[m - 1].slice(0, 3)}`; };

  function renderTransfers(detail) {
    const list = detail.transfers || [];
    const empty = (cols) => `<tr><td colspan="${cols}" class="fv-an-empty">No transfers from the US company in this period.</td></tr>`;
    $("incomeTransfersCount").textContent = `${list.length} ${list.length === 1 ? "transfer" : "transfers"}`;
    $("incomeTransfersShortHead").innerHTML = '<tr><th scope="col">Date</th><th scope="col">Reference</th><th scope="col">Received as</th><th scope="col" class="fv-num">USD sent</th><th scope="col" class="fv-num">EGP credited</th><th scope="col">Status</th></tr>';
    $("incomeTransfersShortBody").innerHTML = list.length ? list.slice(0, 5).map((t) => `<tr data-transfer="${t.id}"><td>${esc(shortDate(t.date))}</td><td><strong>${esc(t.reference || "No reference")}</strong></td><td>${esc(t.to_currency)} ${t.to_currency === t.from_currency ? "received" : "credited"}</td><td class="fv-num">${money(t.from_amount, t.from_currency)}</td><td class="fv-num">${t.to_currency === t.from_currency ? `<span class="fv-sub">${esc(t.to_currency)} only</span>` : money(t.to_amount, t.to_currency)}</td><td>${FinanceUI.statusPill(...statusPillArgs(t))} ${flagPills(t)}</td></tr>`).join("") : empty(6);
    $("incomeTransfersHead").innerHTML = "<tr><th scope=\"col\">Date</th><th scope=\"col\">Reference</th><th scope=\"col\" class=\"fv-num\">Sent</th><th scope=\"col\" class=\"fv-num\">Received</th><th scope=\"col\" class=\"fv-num\">Rate</th><th scope=\"col\" class=\"fv-num\">Fee</th><th scope=\"col\">From</th><th scope=\"col\">To</th><th scope=\"col\">Status</th></tr>";
    $("incomeTransfersBody").innerHTML = list.length ? list.map((t) => `<tr data-transfer="${t.id}"><td>${esc(t.date)}</td><td>${esc(t.reference || "No reference")}</td><td class="fv-num">${money(t.from_amount, t.from_currency)}</td><td class="fv-num">${received(t)}</td><td class="fv-num">${t.fx_rate ? esc(String(t.fx_rate)) : "&mdash;"}</td><td class="fv-num">${t.fee ? money(t.fee, t.from_currency) : "&mdash;"}</td><td>${esc(t.from_account)}</td><td>${esc(t.to_account)}</td><td>${FinanceUI.statusPill(...statusPillArgs(t))} ${flagPills(t)}</td></tr>`).join("") : empty(9);
  }

  // ---- transactions ----------------------------------------------------------------------------------------
  function visibleItems(detail) {
    const q = state.find.trim().toLowerCase();
    return (detail.items || []).filter((i) => i.currency === state.currency
      && (state.filter === "all" || i.source === state.filter)
      && (!q || [i.from, i.reference, i.date, String(i.amount)].some((v) => String(v || "").toLowerCase().includes(q))));
  }

  function renderTransactions(detail) {
    const mine = (detail.items || []).filter((i) => i.currency === state.currency);
    $("incomeSourceFilter").innerHTML = [{ key: "all", label: "All", n: mine.length }].concat(SOURCES.map((s) => ({ key: s.key, label: s.label, n: mine.filter((i) => i.source === s.key).length })))
      .map((f) => `<button type="button" class="filter-tab fv-pill${state.filter === f.key ? " active" : ""}" data-source-filter="${f.key}" aria-pressed="${state.filter === f.key}">${esc(f.label)} <span class="fv-pill__count">${f.n}</span></button>`).join("");
    const rows = visibleItems(detail);
    $("incomeRows").innerHTML = rows.length ? rows.map((i) => {
      const s = SOURCES.find((x) => x.key === i.source);
      const action = i.source === "needs_review"
        ? `<button type="button" class="btn btn-outline btn-sm" data-classify="${i.id}">Classify</button>`
        : FinanceUI.statusPill("settled", "Counted");
      return `<tr data-item="${i.id}"><td>${esc(i.date)}</td><td><span class="fv-inc-source"><span class="fv-an-key fv-an-key--${s.cls}" aria-hidden="true"></span>${esc(s.label)}</span></td><td>${esc(i.from)}</td><td>${esc(i.reference || "No reference")}</td><td class="fv-num">${money(i.amount)}</td><td>${action}</td></tr>`;
    }).join("") : '<tr><td colspan="6" class="fv-an-empty">No transactions match.</td></tr>';
    const more = detail.item_count > (detail.items || []).length ? ` The latest ${(detail.items || []).length} of ${detail.item_count} are loaded.` : "";
    $("incomeFoot").innerHTML = `<tr class="fv-total-row"><td colspan="4"><strong>Showing ${rows.length} of ${mine.length}.${esc(more)}</strong></td><td class="fv-num"><strong>${money(cents(rows.map((i) => i.amount)))}</strong></td><td></td></tr>`;
  }

  // ---- reconciliation --------------------------------------------------------------------------------------
  function renderRecon(detail) {
    const rec = (detail.reconciliation || []).find((r) => r.currency === state.currency);
    const box = $("incomeRecon");
    const mark = (ok) => `<span class="fv-inc-recon__mark${ok ? "" : " is-off"}" aria-hidden="true"><i class="fa-solid ${ok ? "fa-check" : "fa-triangle-exclamation"}"></i></span>`;
    if (!rec) {
      box.innerHTML = `${mark(true)}<span class="fv-inc-recon__text">Nothing came in for ${esc(state.currency)} in this period, and the Local profit and loss shows ${esc(plain(0))} revenue.</span>`;
      return;
    }
    const tied = Math.abs(rec.difference) < 0.005;
    const notIncome = ((detail.totals_by_currency || {})[state.currency] || {}).not_income || 0;
    box.innerHTML = `${mark(tied)}<span class="fv-inc-recon__text"><strong>${tied ? "Ties to the Local profit and loss." : "Does not tie to the Local profit and loss."}</strong><span class="fv-sub">${esc(plain(rec.counted))} counted + ${esc(plain(rec.needs_review))} needing review = ${esc(plain(rec.total))}; profit and loss revenue ${esc(plain(rec.profit_and_loss_revenue))}. Difference ${esc(plain(rec.difference))}.</span></span>${notIncome ? `<span class="fv-inc-note">Not income: ${esc(plain(notIncome))} moved between own accounts</span>` : ""}`;
  }

  function render() {
    if (!state.ready) return;
    const list = periods();
    const period = byKey(list, state.period) || list[0];
    const compare = state.compare === NONE ? null : (byKey(list, state.compare) || defaultCompare(list, period));
    const detail = state.detail;
    $("incomeContent").style.display = "";
    renderCards(period, compare, detail);
    renderLegend();
    renderMonths(period);
    renderSources(period);
    renderMonthCards(period, Boolean(compare));
    renderFlow(period, detail);
    renderTransfers(detail);
    renderTransactions(detail);
    renderRecon(detail);
    showView();
  }

  function showView() {
    $("incomeOverview").style.display = state.view === "overview" ? "" : "none";
    $("incomeTransactions").style.display = state.view === "transactions" ? "" : "none";
    $("incomeTransfers").style.display = state.view === "transfers" ? "" : "none";
    $("incomeViews").querySelectorAll("[data-view]").forEach((b) => {
      const on = b.dataset.view === state.view;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", String(on));
    });
  }

  function setView(view, filter) {
    state.view = view;
    if (filter) state.filter = filter;
    if (state.ready) { renderTransactions(state.detail); showView(); }
  }

  // Classify uses the existing transaction editor; the report reloads once it closes.
  function watchEditor() {
    if (state.watching) return;
    const overlay = document.getElementById("financeTransactionModal");
    if (!overlay || typeof MutationObserver === "undefined") return;
    state.watching = true;
    let wasOpen = false;
    new MutationObserver(() => {
      const open = overlay.classList.contains("active");
      if (wasOpen && !open && $("analyticsIncomePane").style.display !== "none") load();
      wasOpen = open;
    }).observe(overlay, { attributes: true, attributeFilter: ["class"] });
  }

  // Opens the Local profit and loss for the period and currency on screen, so the tie-out can be checked there.
  async function openLocalPnl() {
    const period = byKey(periods(), state.period);
    if (!period || typeof openReportFromLibrary !== "function") return;
    const r = range(period);
    if (window.FinanceBookView) FinanceBookView.set("reports", "local");
    await Router.navigate("a-finance-reports", "admin");
    await openReportFromLibrary("profit-and-loss");
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
    set("reportShellPeriodPreset", "custom");
    set("reportShellDateFrom", r.date_from);
    set("reportShellDateTo", r.date_to);
    set("reportShellCurrency", state.currency);
    if (typeof onReportShellFilterChanged === "function") onReportShellFilterChanged();
  }

  function wire(segmented) {
    segmented("incomeGrain", "grain", (v) => { state.grain = v; state.period = null; if (state.compare !== NONE) state.compare = null; fillPeriods(); load(); }, "active");
    segmented("incomeCurrency", "currency", (v) => { state.currency = v; state.filter = "all"; render(); }, "is-active");
    segmented("incomeViews", "view", (v) => setView(v), "is-active");
    $("incomePeriod").addEventListener("change", (e) => { state.period = e.target.value; if (state.compare !== NONE) state.compare = null; fillPeriods(); load(); });
    $("incomeCompare").addEventListener("change", (e) => { state.compare = e.target.value; render(); });
    $("incomeRetry").addEventListener("click", () => load());
    $("incomeExportBtn").addEventListener("click", async () => {
      const btn = $("incomeExportBtn");
      const period = byKey(periods(), state.period);
      if (!period) return;
      btn.disabled = true;
      try {
        await FinanceApi.downloadIncomeBySource(range(period));
        if (typeof showToast === "function") showToast("Egypt income exported", "success");
      } catch (err) {
        if (typeof showToast === "function") showToast(err.message || "Failed to export Egypt income", "error");
      } finally {
        btn.disabled = false;
      }
    });
    $("incomePnlLink").addEventListener("click", openLocalPnl);
    $("incomeReviewBtn").addEventListener("click", () => setView("transactions", "needs_review"));
    $("incomeAllTransactions").addEventListener("click", () => setView("transactions", "all"));
    $("incomeSourceFilter").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-source-filter]");
      if (b) { state.filter = b.dataset.sourceFilter; renderTransactions(state.detail); }
    });
    $("incomeFind").addEventListener("input", (e) => { state.find = e.target.value; renderTransactions(state.detail); });
    $("incomeRows").addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-classify]");
      if (b && typeof window.openEditFinanceTransactionModal === "function") { watchEditor(); window.openEditFinanceTransactionModal(Number(b.dataset.classify)); }
    });
  }

  return { wire, load: () => { fillPeriods(); return load(); }, setView, state };
})();
