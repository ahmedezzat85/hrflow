/**
 * fe/public/js/finance-analytics-commissions.js
 * Analytics page, Commissions tab (D-068): what each salesperson earned per month or quarter, what is due, and the
 * statement panel (mark as paid, undo, print, Excel). Amounts are per currency and never converted. The server
 * enforces the permissions and refuses a period that has not ended; this only hides what would be refused.
 */
window.AnalyticsCommissions = (() => {
  const STATUS = {
    to_pay: { label: "To pay", group: "waiting" },
    paid: { label: "Paid", group: "settled" },
    in_progress: { label: "In progress", group: "open" },
  };
  const state = { year: null, status: "all", rep: "", data: null, pending: [], open: null, ticket: 0 };
  const $ = (id) => document.getElementById(id);
  const esc = (v) => FinanceUI.esc(v);
  const money = (v, currency) => FinanceUI.moneyHtml(v, currency);
  const date = (v) => esc(FinanceUI.formatDate(v));
  const totals = (list) => ((list || []).length ? list.map((t) => money(t.amount, t.currency)).join(" + ") : "None");
  const canWrite = () => typeof SessionInfo === "undefined" || SessionInfo.hasPermission("finance.commission.write");
  const keyOf = (p) => `${p.salesperson_id}|${p.period_start}`;
  const opened = () => (state.data ? state.data.periods.find((p) => keyOf(p) === state.open) : null);
  const localToday = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };

  // ---- list ------------------------------------------------------------------------------------------------
  function card(id, title, icon, value, foot, extraClass) {
    return `<div class="fv-card${extraClass ? ` ${esc(extraClass)}` : ""}" id="${esc(id)}">
      <div class="fv-card__top"><span>${esc(title)}</span><span class="fv-tile" aria-hidden="true"><i class="fa-solid ${esc(icon)}"></i></span></div>
      <div class="fv-card__value fv-an-money">${value}</div>
      <div class="fv-card__foot"><span>${esc(foot)}</span></div>
    </div>`;
  }

  function fillSelect(id, options, selected) {
    const el = $(id);
    el.innerHTML = options.map(([value, label]) => `<option value="${esc(value)}">${esc(label)}</option>`).join("");
    el.value = selected;
    return el.value;
  }

  function render() {
    const data = state.data;
    const people = new Map();
    [...data.periods, ...state.pending].forEach((p) => people.set(String(p.salesperson_id), p.salesperson_name));
    if (!people.has(state.rep)) state.rep = "";
    fillSelect("commissionRep", [["", "All salespeople"], ...[...people].sort((a, b) => a[1].localeCompare(b[1]))], state.rep);
    fillSelect("commissionYear", data.years.map((y) => [String(y), String(y)]), String(data.year));

    $("commissionCards").innerHTML = card("commissionCardDue", "To pay now", "fa-hand-holding-dollar", totals(data.to_pay), "Ended periods not yet marked as paid", "fv-card--hero")
      + card("commissionCardPaid", `Paid in ${data.year}`, "fa-circle-check", totals(data.paid_in_year), "By the date paid")
      + card("commissionCardRunning", "Earned so far", "fa-hourglass-half", totals(data.in_progress), "Periods still running");

    const mine = data.periods.filter((p) => !state.rep || String(p.salesperson_id) === state.rep);
    $("commissionStatus").querySelectorAll("[data-status]").forEach((b) => {
      const key = b.dataset.status;
      b.querySelector(".fv-pill__count").textContent = key === "all" ? mine.length : mine.filter((p) => p.status === key).length;
      b.classList.toggle("active", key === state.status);
      b.setAttribute("aria-pressed", String(key === state.status));
    });
    const rows = mine.filter((p) => state.status === "all" || p.status === state.status);
    $("commissionRows").innerHTML = rows.length ? rows.map((p) => `
      <tr data-period="${esc(keyOf(p))}">
        <td><span class="fv-with-dot">${FinanceUI.avatar(p.salesperson_name, FinanceUI.hueForId(p.salesperson_id))}<span>${esc(p.salesperson_name)}</span></span></td>
        <td>${esc(p.label)}</td>
        <td>${FinanceUI.statusPill(STATUS[p.status].group, STATUS[p.status].label)}</td>
        <td class="fv-num">${p.lines.length}</td>
        <td class="fv-num">${totals(p.totals)}</td>
        <td class="col-actions">${FinanceUI.rowActions({ primary: { label: p.status === "to_pay" ? "Review" : "View", kind: p.status === "to_pay" ? "fill" : "outline", className: "btn-commission-open", attrs: `data-open="${esc(keyOf(p))}"` } })}</td>
      </tr>`).join("") : '<tr><td colspan="6" class="fv-an-empty">No commissions to show.</td></tr>';

    const pending = state.pending.filter((p) => !state.rep || String(p.salesperson_id) === state.rep);
    $("commissionPendingRows").innerHTML = pending.length ? pending.map((p) => `
      <tr>
        <td>${esc(p.invoice_number)}</td>
        <td>${esc(p.customer_name)}</td>
        <td>${esc(p.salesperson_name)}</td>
        <td>${date(p.issue_date)}</td>
        <td class="fv-num">${money(p.base_amount, p.currency)}</td>
        <td class="fv-num">${money(p.expected_amount, p.currency)}</td>
      </tr>`).join("") : '<tr><td colspan="6" class="fv-an-empty">No open invoices waiting.</td></tr>';
  }

  // ---- statement panel -------------------------------------------------------------------------------------
  function renderPanel() {
    const p = opened();
    if (!p) return;
    const write = canWrite();
    $("analyticsStatementTitle").textContent = p.salesperson_name;
    $("analyticsStatementSub").textContent = `Commission statement, ${p.label} (${FinanceUI.formatDate(p.period_start)} to ${FinanceUI.formatDate(p.period_end)})`;
    const settlements = p.settlements.map((s) => `
      <div class="fv-callout fv-callout--row" data-settlement="${esc(s.id)}">
        <span>Paid on ${date(s.settled_date)}${s.reference ? `, reference ${esc(s.reference)}` : ""}</span>
        ${write ? `<button type="button" class="btn btn-outline btn-sm btn-commission-revert" data-undo="${esc(s.id)}">Undo</button>` : ""}
      </div>`).join("");
    $("analyticsStatementBody").innerHTML = `
      <div class="fv-an-totals">
        ${FinanceUI.statusPill(STATUS[p.status].group, STATUS[p.status].label)}
        <strong class="fv-an-statement__total" id="analyticsStatementTotal">${totals(p.totals)}</strong>
        ${p.status === "to_pay" && p.settlements.length ? `<span>Still due: ${totals(p.due)}</span>` : ""}
      </div>
      <div class="fv-table-card"><div class="fv-table-scroll"><table class="fv-table">
        <thead><tr><th scope="col">Invoice</th><th scope="col">Customer</th><th scope="col">Fully paid</th><th scope="col" class="fv-num">Net before VAT</th><th scope="col" class="fv-num">Rate</th><th scope="col" class="fv-num">Commission</th></tr></thead>
        <tbody>${p.lines.map((l) => `<tr><td>${esc(l.invoice_number)}</td><td>${esc(l.customer_name)}</td><td>${date(l.earned_date)}</td><td class="fv-num">${money(l.base_amount, l.currency)}</td><td class="fv-num">${esc(l.rate)}%</td><td class="fv-num">${money(l.amount, l.currency)}</td></tr>`).join("")}</tbody>
      </table></div></div>
      ${settlements}
      ${p.status === "in_progress" ? `<div class="fv-sub" id="analyticsStatementWait">This period is still running. It can be marked as paid after ${date(p.period_end)}.</div>` : ""}`;
    const payable = p.status === "to_pay" && write;
    $("analyticsStatementPay").style.display = payable ? "" : "none";
    $("analyticsStatementPayBtn").style.display = payable ? "" : "none";
  }

  function openPanel(key) {
    state.open = key;
    $("analyticsPaidDate").value = localToday();
    $("analyticsPaidReference").value = "";
    renderPanel();
    openModal("analyticsStatementModal");
  }

  async function pay() {
    const p = opened();
    if (!p) return;
    if (!$("analyticsPaidDate").value) {
      showToast("Enter the date paid.", "error");
      return;
    }
    const button = $("analyticsStatementPayBtn");
    button.disabled = true;
    try {
      await FinanceApi.settleCommissions({
        salesperson_id: p.salesperson_id,
        period_start: p.period_start,
        period_end: p.period_end,
        settled_date: $("analyticsPaidDate").value,
        reference: $("analyticsPaidReference").value.trim() || null,
        notes: null,
      });
      showToast("Marked as paid.", "success");
      await load();
    } catch (err) {
      showToast(err.message || "Could not mark the period as paid", "error");
    } finally {
      button.disabled = false;
    }
  }

  async function undo(id) {
    const result = await FinanceCommand.confirmAction({
      title: "Undo payment record",
      summary: `Settlement #${id}`,
      consequence: "The commissions go back to unpaid. Their receipts can then be reversed again.",
      actionLabel: "Undo",
      actionClass: "btn btn-danger",
      requireReason: false,
      severity: "warning",
    });
    if (!result.confirmed) return;
    try {
      await FinanceApi.undoCommissionSettlement(id);
      showToast("Payment record undone.", "success");
      await load();
    } catch (err) {
      showToast(err.message || "Could not undo", "error");
    }
  }

  async function download() {
    const p = opened();
    if (!p) return;
    const button = $("analyticsStatementExcelBtn");
    button.disabled = true;
    try {
      await FinanceApi.downloadCommissionStatement({ salesperson_id: p.salesperson_id, period_start: p.period_start, period_end: p.period_end });
    } catch (err) {
      showToast(err.message || "Could not download the statement", "error");
    } finally {
      button.disabled = false;
    }
  }

  // Prints the panel alone, in light colours (browsers drop dark backgrounds, which would hide light text).
  function print() {
    const root = document.documentElement;
    const theme = root.getAttribute("data-theme");
    root.setAttribute("data-theme", "light");
    document.body.classList.add("fv-an-printing");
    const restore = () => {
      document.body.classList.remove("fv-an-printing");
      if (theme) root.setAttribute("data-theme", theme);
      else root.removeAttribute("data-theme");
    };
    window.addEventListener("afterprint", restore, { once: true });
    window.print();
  }

  // ---- loading and wiring ----------------------------------------------------------------------------------
  async function load() {
    const ticket = ++state.ticket;
    try {
      const [data, pending] = await Promise.all([
        FinanceApi.getCommissionPeriods(state.year || new Date().getFullYear()),
        FinanceApi.getCommissionPendingInvoices(),
      ]);
      if (ticket !== state.ticket) return;
      state.data = data;
      state.year = data.year;
      state.pending = pending || [];
      $("commissionError").style.display = "none";
      $("commissionContent").style.display = "";
      render();
      renderPanel();
    } catch (err) {
      if (ticket !== state.ticket) return;
      console.error("Failed to load commissions:", err);
      $("commissionErrorText").textContent = describeLoadFailure("Commissions", err);
      $("commissionError").style.display = "";
      $("commissionContent").style.display = "none";
    }
  }

  function wire(segmented) {
    segmented("commissionStatus", "status", (v) => { state.status = v; render(); }, "active");
    $("commissionRep").addEventListener("change", (e) => { state.rep = e.target.value; render(); });
    $("commissionYear").addEventListener("change", (e) => { state.year = Number(e.target.value); load(); });
    $("commissionRetry").addEventListener("click", () => load());
    $("commissionRows").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-open]");
      if (btn) openPanel(btn.dataset.open);
    });
    $("analyticsStatementBody").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-undo]");
      if (btn) undo(Number(btn.dataset.undo));
    });
    $("analyticsStatementPayBtn").addEventListener("click", pay);
    $("analyticsStatementExcelBtn").addEventListener("click", download);
    $("analyticsStatementPrintBtn").addEventListener("click", print);
  }

  // Used by Sales performance before it opens this tab on one salesperson.
  function preset(rep, year) {
    state.rep = String(rep);
    state.status = "all";
    if (year) state.year = year;
    state.data = null;
  }

  return { load, wire, preset };
})();
