// ==========================================
// 7. Subscriptions & Charges: the list, one page per subscription (#/finance/subscriptions/<id>), Settle and Files
// ==========================================
let _subscriptionsFilterStatus = "active";
let _subscriptionsSearchQuery = "";

const SUB_PAGE = "a-finance-subscriptions";
let _subPage = null; // { id, year, status, q, charges, pushed } while one subscription is open
let _subPageSeq = 0; // an answer for a page that was left is dropped

function _subscriptionBookView() {
  return typeof FinanceBookView !== "undefined" ? FinanceBookView.get("spend") : "consolidated";
}

function _todayIso() {
  return new Date().toLocaleDateString("en-CA");
}

function _findSubscription(id) {
  return (FinanceState.subscriptions || []).find((s) => s.id === Number(id)) || null;
}

function _routeSubscriptionId() {
  const cur = window.Router ? Router.current() : null;
  if (cur && cur.pageId === SUB_PAGE) return Number(cur.params[0]) || null;
  return _subPage ? _subPage.id : null;
}

async function loadFinanceSubscriptions() {
  const bar = document.getElementById("financeSubscriptionsLoadingBar");
  if (bar) bar.style.display = "block";
  const openId = _routeSubscriptionId();
  if (!openId) _subPage = null;
  _showSubscriptionView(!!openId);

  try {
    // Opening the page generates any due expected charges on the server (idempotent)
    const subs = await FinanceApi.getSubscriptions();
    FinanceState.subscriptions = subs || [];
    FinanceState.subChargesExpected = (await FinanceApi.getSubscriptionChargesV2({ status: "expected", book: _subscriptionBookView() })) || [];
    renderFinanceSubscriptionsTable();
    if (_subPage) await loadSubscriptionPage();
  } catch (err) {
    console.error("Failed to load finance subscriptions:", err);
    showToast("Error loading subscriptions: " + (err.message || err), "error");
  } finally {
    if (bar) bar.style.display = "none";
  }
}

function _showSubscriptionView(detail) {
  const list = document.getElementById("subListView");
  const page = document.getElementById("subDetailView");
  if (list) list.style.display = detail ? "none" : "";
  if (page) page.style.display = detail ? "" : "none";
}

function filterFinanceSubscriptions(query) {
  _subscriptionsSearchQuery = (query || "").toLowerCase();
  renderFinanceSubscriptionsTable();
}

function filterFinanceSubscriptionsStatus(status) {
  _subscriptionsFilterStatus = status;
  renderFinanceSubscriptionsTable();
}

// Monthly run rate per currency, only when every shown subscription has a monthly equivalent
// (monthly_equivalent_amount, or its amount when it is billed monthly); otherwise nothing is claimed.
function _subscriptionRunRate(items) {
  const totals = {};
  for (const s of items) {
    const monthly = s.monthly_equivalent_amount != null
      ? Number(s.monthly_equivalent_amount)
      : ((s.billing_cycle || "monthly") === "monthly" ? Number(s.amount) : null);
    if (monthly == null || isNaN(monthly)) return "";
    const cur = s.currency || "USD";
    totals[cur] = (totals[cur] || 0) + monthly;
  }
  const parts = Object.entries(totals).map(([cur, v]) => `<span class="fv-foot__total">${FinanceUI.moneyHtml(v, cur)}</span>`);
  return parts.length ? ` &middot; monthly run rate ${parts.join(" + ")}` : "";
}

// The charges of one subscription that wait to be settled, oldest first
function _waitingCharges(subId) {
  const source = _subPage && _subPage.id === Number(subId) ? _subPage.charges : (FinanceState.subChargesExpected || []);
  return source.filter((c) => c.subscription_id === Number(subId) && c.status === "expected")
    .sort((a, b) => a.billing_date.localeCompare(b.billing_date));
}

const _SUB_FILTERS = {
  all: () => true,
  active: (s) => s.is_active,
  inactive: (s) => !s.is_active,
  to_settle: (s) => _waitingCharges(s.id).length > 0,
  proofs_missing: (s) => s.proofs_missing_count > 0,
};

function _paidFromCell(s) {
  if (!s.payment_account_name) return '<span class="fv-muted">Not set</span>';
  const overseas = s.book_code === "overseas";
  return `<div class="fv-date"><span>${FinanceUI.esc(s.payment_account_name)}</span><span class="fv-book-chip fv-book-chip--${overseas ? "overseas" : "local"}" data-book-chip>${overseas ? "Overseas" : "Local"}</span></div>`;
}

function _cycleLabel(s) {
  const cycle = s.billing_cycle || "monthly";
  return cycle.charAt(0).toUpperCase() + cycle.slice(1);
}

function renderFinanceSubscriptionsTable() {
  const tbody = document.getElementById("financeSubscriptionsTableBody");
  const empty = document.getElementById("financeSubscriptionsEmpty");
  const footer = document.getElementById("financeSubscriptionsFooter");
  if (!tbody) return;

  const bookView = _subscriptionBookView();
  const all = [...(FinanceState.subscriptions || [])].filter((s) => bookView === "consolidated" || (s.book_code || "local") === bookView);

  // pill counts come from the whole list and count subscriptions, not charges
  const counts = { all: "subPillCountAll", active: "subPillCountActive", inactive: "subPillCountInactive", to_settle: "subPillCountToSettle", proofs_missing: "subPillCountProofs" };
  document.querySelectorAll("#financeSubscriptionStatusPills .fv-pill").forEach((p) => {
    const key = p.dataset.filter;
    const n = all.filter(_SUB_FILTERS[key]).length;
    document.getElementById(counts[key]).textContent = n;
    const on = key === _subscriptionsFilterStatus;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
    p.classList.toggle("fv-pill--zero", !n);
  });

  let items = all.filter(_SUB_FILTERS[_subscriptionsFilterStatus] || _SUB_FILTERS.all);
  if (_subscriptionsSearchQuery) {
    items = items.filter((s) => [s.name, s.vendor_name, s.owner, s.department].some((v) => (v || "").toLowerCase().includes(_subscriptionsSearchQuery)));
  }

  if (!items.length) {
    tbody.innerHTML = "";
    if (empty) empty.style.display = "block";
    if (footer) footer.style.display = "none";
    return;
  }
  if (empty) empty.style.display = "none";
  if (footer) {
    footer.style.display = "";
    footer.innerHTML = `<span>Showing <b>1&ndash;${items.length}</b> of <b>${items.length}</b> subscriptions${_subscriptionRunRate(items)}</span>`;
  }

  const esc = FinanceUI.esc;
  const today = _todayIso();
  tbody.innerHTML = items.map((s) => {
    const cur = s.currency || "USD";
    const waiting = _waitingCharges(s.id);
    const first = waiting[0];
    const owner = s.owner
      ? `<div class="fv-date"><span>${esc(s.owner)}</span>${s.department ? `<span class="fv-sub">${esc(s.department)}</span>` : ""}</div>`
      : '<span class="fv-note fv-note--warn">No owner</span>';
    const monthlyEquiv = s.monthly_equivalent_amount && s.billing_cycle !== "monthly"
      ? `~${FinanceFormat.formatMoney(s.monthly_equivalent_amount, cur)}/mo`
      : "";
    let renewal = s.is_active ? FinanceUI.dateCell(s.next_renewal_date) : '<span class="fv-muted">&ndash;</span>';
    if (first) {
      const late = first.billing_date < today;
      const more = waiting.length > 1 ? ` +${waiting.length - 1} more` : "";
      renewal = FinanceUI.dateCell(first.billing_date, `${late ? "Late" : "Due"}, not settled${more}`, late ? "late" : "warn");
    }
    const missing = s.proofs_missing_count
      ? `<button type="button" class="fv-note fv-note--warn fv-note--btn btn-sub-missing" onclick="openSubscriptionPage(${s.id}, { year: 'all', status: 'missing' })">${s.proofs_missing_count} ${s.proofs_missing_count === 1 ? "proof" : "proofs"} missing</button>`
      : "";

    return `
      <tr data-sub-id="${s.id}">
        <td><div class="fv-cell-main">${FinanceUI.avatar(s.vendor_name || s.name, FinanceUI.hueForId(s.vendor_id || s.id))}<div class="fv-cell-main__text"><button type="button" class="fv-cell-main__name fv-name-btn btn-sub-open" onclick="openSubscriptionPage(${s.id})">${esc(s.name)}</button><span class="fv-sub">${s.vendor_name ? esc(s.vendor_name) : "&ndash;"}</span>${missing}</div></div></td>
        <td data-label="Owner">${owner}</td>
        <td data-label="Next renewal">${renewal}</td>
        <td data-label="Billing">${esc(_cycleLabel(s))}</td>
        <td data-label="Paid from">${_paidFromCell(s)}</td>
        <td data-label="Status">${FinanceUI.statusPill(s.is_active ? "active" : "inactive", s.is_active ? "Active" : "Inactive")}</td>
        <td data-label="Rate" class="cell-money fv-num">${FinanceUI.amountCell(s.amount, cur, monthlyEquiv)}</td>
        <td class="col-actions">${FinanceUI.rowActions({
          primary: first ? { label: "Settle", kind: "fill", className: "btn-charge-settle", onclick: `openSubscriptionSettleModal(${s.id}, ${first.id})` } : null,
          icons: [
            first ? { icon: "fa-forward", label: "Skip the waiting charge", className: "btn-charge-skip", onclick: `skipSubscriptionCharge(${first.id})` } : { slot: true },
            { icon: "fa-pen", label: "Edit Subscription", className: "btn-sub-edit", onclick: `openEditSubscriptionModal(${s.id})` },
          ],
        })}</td>
      </tr>`;
  }).join("");
}

// ---------- One subscription ----------
async function openSubscriptionPage(id, options) {
  const o = options || {};
  if (!_findSubscription(id)) return;
  _subPage = {
    id: Number(id), year: o.year || _todayIso().slice(0, 4), status: o.status || "all", q: "", charges: [],
    pushed: !o.restored, // opened from the list, so Back is the browser's back and keeps the list as it was
  };
  document.getElementById("subChargeSearch").value = "";
  _clearSubscriptionPage();
  if (window.Router) Router.setParams([id], [SUB_PAGE], true);
  _showSubscriptionView(true);
  await loadSubscriptionPage();
}

function _clearSubscriptionPage() {
  ["subDetailTitle", "subDetailFacts", "subDetailActions", "subDetailKpis", "subDetailInfo", "subYearPills", "subChargesBody", "subChargesFooter"]
    .forEach((id) => { document.getElementById(id).innerHTML = ""; });
  ["subContractNotice", "subChargesEmpty"].forEach((id) => { document.getElementById(id).style.display = "none"; });
}

function closeSubscriptionPage() {
  const pushed = _subPage && _subPage.pushed;
  _subPage = null;
  if (pushed && window.Router) {
    history.back();
  } else {
    if (window.Router) Router.setParams([], [SUB_PAGE]);
    _showSubscriptionView(false);
    renderFinanceSubscriptionsTable();
  }
}

async function loadSubscriptionPage() {
  if (!_subPage) return;
  const page = _subPage;
  const seq = ++_subPageSeq;
  try {
    const charges = await FinanceApi.getSubscriptionChargesV2({ subscription_id: page.id });
    if (seq !== _subPageSeq || _subPage !== page) return;
    page.charges = charges || [];
  } catch (err) {
    showToast("Failed to load charges: " + (err.message || err), "error");
    return;
  }
  renderSubscriptionPage();
}

// Proof states of a charge: only where a proof is expected and the charge was not skipped
function _proofMissing(c) {
  return c.proof_expected && c.proof_status === "pending" && c.status !== "skipped";
}

function _proofUnavailable(c) {
  return c.proof_expected && c.proof_status === "unavailable" && c.status !== "skipped";
}

function _paidByCurrency(charges, year) {
  const totals = {};
  charges.filter((c) => c.status === "settled" && c.billing_date.startsWith(year)).forEach((c) => {
    totals[c.currency] = (totals[c.currency] || 0) + Number(c.amount);
  });
  return totals;
}

function _totalsText(totals, currency) {
  const entries = Object.entries(totals);
  if (!entries.length) return FinanceUI.moneyHtml(0, currency);
  return entries.map(([cur, v]) => FinanceUI.moneyHtml(v, cur)).join(" + ");
}

function renderSubscriptionPage() {
  const sub = _subPage && _findSubscription(_subPage.id);
  if (!sub) return;
  const esc = FinanceUI.esc;
  const charges = _subPage.charges;
  const thisYear = _todayIso().slice(0, 4);
  const fact = (label, value) => `<div><dt>${esc(label)}</dt><dd>${value}</dd></div>`;

  document.getElementById("subDetailTitle").innerHTML = `${FinanceUI.avatar(sub.vendor_name || sub.name, FinanceUI.hueForId(sub.vendor_id || sub.id), "lg")}<div class="fv-cell-main__text"><h2 class="fv-cell-main__name" id="subDetailName">${esc(sub.name)}</h2><span class="fv-sub">${esc(sub.vendor_name || "")}</span></div>${FinanceUI.statusPill(sub.is_active ? "active" : "inactive", sub.is_active ? "Active" : "Inactive")}`;
  document.getElementById("subDetailFacts").innerHTML =
    fact("Rate", `${FinanceUI.moneyHtml(sub.amount, sub.currency)} &middot; ${_cycleLabel(sub)}`) +
    fact("Next renewal", sub.is_active ? esc(FinanceUI.formatDate(sub.next_renewal_date)) : "&ndash;") +
    fact("Paid from", esc(sub.payment_account_name || "Not set"));
  document.getElementById("subDetailActions").innerHTML = `
    <button type="button" class="btn btn-fill" id="subDetailSettleBtn" onclick="openSubscriptionSettleModal(${sub.id})">Settle</button>
    <button type="button" class="btn btn-outline" id="subDetailEditBtn" onclick="openEditSubscriptionModal(${sub.id})">Edit</button>
    ${sub.is_active
      ? `<button type="button" class="btn btn-danger-outline" id="subCancelBtn" onclick="cancelSubscription(${sub.id})">Cancel subscription</button>`
      : `<button type="button" class="btn btn-outline" id="subReactivateBtn" onclick="reactivateSubscription(${sub.id})">Reactivate</button>`}`;

  // An end date saved earlier stops the expected charges, and the form no longer shows it
  const ended = _contractEnded(sub);
  document.getElementById("subContractNotice").style.display = ended ? "" : "none";
  if (ended) document.getElementById("subContractNoticeText").textContent = `No more charges are expected after ${FinanceUI.formatDate(sub.contract_end_date)}, an end date saved earlier. Keeping them starts again from ${FinanceUI.formatDate(_nextRenewalFrom(sub, charges))}.`;

  const missingCount = charges.filter(_proofMissing).length;
  const card = (label, value, id) => `<div class="fv-card"><div class="fv-card__top"><span>${esc(label)}</span></div><div class="fv-card__value" id="${id}">${value}</div></div>`;
  document.getElementById("subDetailKpis").innerHTML =
    card("Paid this year", _totalsText(_paidByCurrency(charges, thisYear), sub.currency), "subPaidThisYear") +
    card("Paid last year", _totalsText(_paidByCurrency(charges, String(Number(thisYear) - 1)), sub.currency), "subPaidLastYear") +
    card("Proofs missing, all years", missingCount, "subProofsMissing");

  document.getElementById("subDetailInfo").innerHTML =
    fact("Owner", esc(sub.owner || "No owner")) +
    fact("Department", esc(sub.department || "Not set")) +
    fact("Billing email", esc(sub.billing_email || "Not set")) +
    fact("Proof comes from", esc({ email_inbox: "Email inbox", vendor_portal: "Vendor portal", bank_only: "Bank statement only" }[sub.proof_source] || "No proof source")) +
    fact("Proof expected", sub.proof_expected ? "Yes" : "No") +
    fact("Seats", sub.seats_count ? esc(sub.seats_count) : "Not set");

  renderSubscriptionChargeRows();
}

function _chargeMatches(c, query) {
  if (!query) return true;
  const amount = Number(c.amount);
  return [c.billing_date, FinanceUI.formatDate(c.billing_date), amount.toFixed(2), FinanceFormat.formatMoney(amount, c.currency),
    c.linked_bill_id ? "bill " + c.linked_bill_id : "", c.variance_reason, c.skipped_reason, c.proof_note,
    ...(c.attachments || []).map((a) => a.file_name)]
    .some((v) => String(v || "").toLowerCase().includes(query));
}

function renderSubscriptionChargeRows() {
  const body = document.getElementById("subChargesBody");
  if (!body || !_subPage) return;
  const esc = FinanceUI.esc;
  const charges = _subPage.charges;
  const thisYear = _todayIso().slice(0, 4);

  const years = [...new Set([thisYear, ...charges.map((c) => c.billing_date.slice(0, 4))])].sort((a, b) => b.localeCompare(a));
  document.getElementById("subYearPills").innerHTML = [...years, "all"].map((y) => {
    const n = y === "all" ? charges.length : charges.filter((c) => c.billing_date.startsWith(y)).length;
    const on = _subPage.year === y;
    return `<button type="button" class="filter-tab fv-pill${on ? " active" : ""}${n ? "" : " fv-pill--zero"}" data-year="${esc(y)}" aria-pressed="${on}" onclick="setSubscriptionChargeYear('${y}')">${esc(y === "all" ? "All" : y)} <span class="fv-pill__count">${n}</span></button>`;
  }).join("");
  document.getElementById("subChargeStatus").value = _subPage.status;

  const status = _subPage.status;
  const rows = charges.filter((c) => (_subPage.year === "all" || c.billing_date.startsWith(_subPage.year))
    && (status === "all" || (status === "missing" ? _proofMissing(c) : status === "unavailable" ? _proofUnavailable(c) : c.status === status))
    && _chargeMatches(c, _subPage.q));

  const empty = document.getElementById("subChargesEmpty");
  const footer = document.getElementById("subChargesFooter");
  empty.style.display = rows.length ? "none" : "block";
  footer.style.display = rows.length ? "" : "none";
  document.getElementById("subChargesEmptyText").textContent = charges.length ? "No charges match." : "No charges recorded yet.";
  document.getElementById("subShowAllBtn").style.display = charges.length ? "" : "none";
  const totals = {};
  rows.filter((c) => c.status === "settled").forEach((c) => { totals[c.currency] = (totals[c.currency] || 0) + Number(c.amount); });
  const sub = _findSubscription(_subPage.id);
  footer.innerHTML = `<span><b>${rows.length}</b> ${rows.length === 1 ? "charge" : "charges"} &middot; total settled <span class="fv-foot__total">${_totalsText(totals, sub ? sub.currency : "USD")}</span></span>`;

  const today = _todayIso();
  const statusPills = { expected: ["waiting", "Expected"], settled: ["settled", "Settled"], skipped: ["closed", "Skipped"] };
  body.innerHTML = rows.map((c) => {
    const [group, label] = statusPills[c.status] || statusPills.settled;
    const open = c.status === "expected";
    const proofLine = _proofMissing(c) ? '<span class="fv-note fv-note--warn" data-proof-status>Proof missing</span>'
      : _proofUnavailable(c) ? `<span class="fv-sub" data-proof-status>Proof unavailable${c.proof_note ? `: ${esc(c.proof_note)}` : ""}</span>` : "";
    const reason = c.status === "skipped" ? c.skipped_reason : c.variance_reason;
    const diff = c.status === "settled" && Math.abs(Number(c.variance_amount || 0)) > 0.009
      ? `<span class="fv-sub">${c.variance_amount > 0 ? "+" : "-"}${esc(FinanceFormat.formatMoney(Math.abs(c.variance_amount), c.currency))}</span>` : "";
    const recorded = [c.linked_transaction_id ? "Payment" : "", c.linked_bill_id ? "Bill" : ""].filter(Boolean).join(" + ");
    const files = (c.attachments || []).length;
    const when = FinanceUI.formatDate(c.billing_date);
    return `
    <tr data-charge-id="${c.id}">
      <td data-label="Date">${FinanceUI.dateCell(c.billing_date, open && c.billing_date < today ? "Late" : "", "late")}</td>
      <td data-label="Amount" class="cell-money fv-num">${FinanceUI.amountCell(c.amount, c.currency, "")}${diff}</td>
      <td data-label="Status"><div class="fv-date">${FinanceUI.statusPill(group, label)}${proofLine}${reason ? `<span class="fv-sub">${esc(reason)}</span>` : ""}</div></td>
      <td data-label="Recorded as">${recorded || '<span class="fv-muted">&ndash;</span>'}</td>
      <td data-label="Files"><button type="button" class="btn btn-sm btn-outline btn-charge-files" title="Files" aria-label="Files of ${esc(when)}: ${files}" onclick="openSubscriptionFilesModal(${c.id})"><i class="fa-solid ${files ? "fa-paperclip" : "fa-plus"}" aria-hidden="true"></i>${files ? ` ${files}` : ""}</button></td>
      <td class="col-actions">${FinanceUI.rowActions({
        primary: open ? { label: "Settle", kind: "fill", className: "btn-charge-settle", onclick: `openSubscriptionSettleModal(${_subPage.id}, ${c.id})` } : null,
        icons: [
          ...(open ? [{ icon: "fa-forward", label: "Skip this charge", className: "btn-charge-skip", onclick: `skipSubscriptionCharge(${c.id})` }] : []),
          ...(_proofMissing(c) ? [{ icon: "fa-ban", label: "Mark proof unavailable", className: "btn-charge-unavailable", onclick: `markSubscriptionProofUnavailable(${c.id})` }] : []),
        ],
      })}</td>
    </tr>`;
  }).join("");
}

function setSubscriptionChargeYear(year) {
  if (!_subPage) return;
  _subPage.year = year;
  renderSubscriptionChargeRows();
}

function setSubscriptionChargeStatus(status) {
  if (!_subPage) return;
  _subPage.status = status;
  renderSubscriptionChargeRows();
}

function searchSubscriptionCharges(query) {
  if (!_subPage) return;
  _subPage.q = (query || "").trim().toLowerCase();
  renderSubscriptionChargeRows();
}

function showAllSubscriptionCharges() {
  if (!_subPage) return;
  Object.assign(_subPage, { year: "all", status: "all", q: "" });
  document.getElementById("subChargeSearch").value = "";
  renderSubscriptionChargeRows();
}

async function _updateSubscription(id, payload, done) {
  try {
    await FinanceApi.updateSubscription(id, payload);
    showToast(done, "success");
    await loadFinanceSubscriptions();
  } catch (err) {
    showToast("Error saving subscription: " + (err.message || err), "error");
  }
}

function _contractEnded(sub) {
  return !!(sub.is_active && sub.contract_end_date && sub.contract_end_date < sub.next_renewal_date);
}

// Starts again after today, so the months since the end date are not all expected at once
function clearSubscriptionEndDate() {
  const sub = _subPage && _findSubscription(_subPage.id);
  if (sub) _updateSubscription(sub.id, { contract_end_date: null, next_renewal_date: _nextRenewalFrom(sub, _subPage.charges) }, "Charges will be expected again.");
}

async function cancelSubscription(id) {
  const sub = _findSubscription(id);
  if (!sub) return;
  const open = _waitingCharges(id).map((c) => FinanceUI.formatDate(c.billing_date));
  const result = await FinanceCommand.confirmAction({
    title: "Cancel subscription",
    summary: `<strong>${FinanceUI.esc(sub.name)}</strong>`,
    consequence: "No more charges will be expected for this subscription. Its history and files stay, and you can reactivate it later."
      + (open.length ? ` The charge already waiting (${open.join(", ")}) stays until you settle or skip it.` : ""),
    actionLabel: "Cancel subscription",
    severity: "warning",
  });
  if (result.confirmed) await _updateSubscription(id, { is_active: false }, `${sub.name} cancelled. It is now inactive.`);
}

// The real billing day, as the server finds it: a date on a short month's last day may stand for a later one (31 on 30 April)
function _anchorDay(date, charges) {
  const isMonthEnd = (iso) => new Date(Date.parse(iso) + 86400000).getUTCDate() === 1;
  let day = Number(date.slice(8, 10));
  if (!isMonthEnd(date)) return day;
  const recent = charges.filter((c) => c.expected_amount != null && c.billing_date <= date).map((c) => c.billing_date).sort().reverse().slice(0, 4);
  for (const past of recent) {
    day = Math.max(day, Number(past.slice(8, 10)));
    if (!isMonthEnd(past)) break;
  }
  return day;
}

// The first renewal after today, on the same day of the month, so reactivating expects nothing for the months it was off
function _nextRenewalFrom(sub, charges) {
  const date = sub.next_renewal_date;
  const [y, m, d] = date.split("-").map(Number);
  const step = { monthly: 1, quarterly: 3, yearly: 12 }[sub.billing_cycle] || 1;
  const today = _todayIso();
  const day = _anchorDay(date, charges || []);
  let next = date;
  for (let n = 1; next <= today; n += 1) {
    const month = m - 1 + step * n;
    const last = new Date(Date.UTC(y, month + 1, 0)).getUTCDate();
    next = new Date(Date.UTC(y, month, Math.min(day, last))).toISOString().slice(0, 10);
  }
  return next;
}

async function reactivateSubscription(id) {
  const sub = _findSubscription(id);
  if (!sub) return;
  const next = _nextRenewalFrom(sub, _subPage && _subPage.id === sub.id ? _subPage.charges : []);
  const result = await FinanceCommand.confirmAction({
    title: "Reactivate subscription",
    summary: `<strong>${FinanceUI.esc(sub.name)}</strong>`,
    consequence: `Charges will be expected again. The next renewal is ${FinanceUI.formatDate(next)}.`,
    actionLabel: "Reactivate",
    actionClass: "btn btn-fill",
    severity: "warning",
  });
  if (result.confirmed) await _updateSubscription(id, { is_active: true, next_renewal_date: next }, `${sub.name} reactivated.`);
}

async function _populateSubscriptionAccountDropdown(selectedId = null) {
  if (!FinanceState.accounts || !FinanceState.accounts.length) {
    try { FinanceState.accounts = await FinanceApi.getAccounts(); } catch (_) { FinanceState.accounts = []; }
  }
  const sel = document.getElementById("subPaymentAccount");
  if (!sel) return;
  const esc = FinanceUI.esc;
  sel.innerHTML = '<option value="">No account set</option>' + (FinanceState.accounts || []).filter((a) => a.is_active)
    .map((a) => `<option value="${a.id}">${esc(a.account_name)} (${esc(a.currency)}${a.book_name ? ` · ${esc(a.book_name)}` : ""})</option>`).join("");
  sel.value = selectedId ? String(selectedId) : "";
}

async function _populateSubscriptionVendorDropdown(selectedId = null) {
  const sel = document.getElementById("subVendorId");
  if (!sel) return;
  try {
    const vendors = await FinanceApi.getVendors({ is_active: true });
    sel.innerHTML = '<option value="">— Select vendor —</option>' +
      (vendors || []).map((v) => `<option value="${v.id}">${escapeHtml(v.name)} (${escapeHtml(v.category || "General")})</option>`).join("");
    if (selectedId) sel.value = String(selectedId);
  } catch (_) {}
}

async function openAddSubscriptionModal() {
  FinanceForm.clearErrors("subscriptionModal");
  document.getElementById("subId").value = "";
  document.getElementById("subModalTitle").textContent = "New Subscription";
  ["subName", "subAmount", "subOwner", "subSeats", "subBillingEmail"].forEach((id) => { document.getElementById(id).value = ""; });
  document.getElementById("subCurrency").value = "USD";
  document.getElementById("subBillingCycle").value = "monthly";
  document.getElementById("subDepartment").value = "Engineering";
  const next = new Date();
  next.setMonth(next.getMonth() + 1);
  document.getElementById("subNextRenewal").value = next.toISOString().split("T")[0];
  document.getElementById("subProofSource").value = "none";
  document.getElementById("subProofExpected").checked = true;
  await _populateSubscriptionAccountDropdown(null);
  await _populateSubscriptionVendorDropdown();
  openModal("subscriptionModal");
}

async function openEditSubscriptionModal(id) {
  FinanceForm.clearErrors("subscriptionModal");
  const s = _findSubscription(id);
  if (!s) return;

  document.getElementById("subId").value = s.id;
  document.getElementById("subModalTitle").textContent = "Edit Subscription: " + s.name;
  document.getElementById("subName").value = s.name;
  document.getElementById("subAmount").value = s.amount;
  document.getElementById("subCurrency").value = s.currency || "USD";
  document.getElementById("subBillingCycle").value = s.billing_cycle || "monthly";
  document.getElementById("subNextRenewal").value = s.next_renewal_date || "";
  document.getElementById("subOwner").value = s.owner || "";
  document.getElementById("subDepartment").value = s.department || "Engineering";
  document.getElementById("subSeats").value = s.seats_count || "";
  document.getElementById("subBillingEmail").value = s.billing_email || "";
  document.getElementById("subProofSource").value = s.proof_source || "none";
  document.getElementById("subProofExpected").checked = !!s.proof_expected;
  await _populateSubscriptionAccountDropdown(s.payment_account_id);
  await _populateSubscriptionVendorDropdown(s.vendor_id);
  openModal("subscriptionModal");
}

// Contract dates, the notice period and auto-billing are not sent: what a subscription already holds stays as it is
async function saveSubscription() {
  const id = document.getElementById("subId").value;
  const value = (field) => document.getElementById(field).value;
  const isValid = FinanceForm.validateRequiredFields("subscriptionModal", [
    { id: "subName", label: "Service Name" },
    { id: "subVendorId", label: "Vendor" },
    { id: "subAmount", label: "Recurring Amount", check: (v) => !isNaN(parseFloat(v)) && parseFloat(v) >= 0, message: "Enter a valid recurring amount." },
    { id: "subNextRenewal", label: "Next Renewal Date" },
  ]);
  if (!isValid) return;

  const payload = {
    vendor_id: parseInt(value("subVendorId"), 10),
    name: value("subName").trim(),
    amount: parseFloat(value("subAmount")),
    currency: value("subCurrency"),
    billing_cycle: value("subBillingCycle"),
    next_renewal_date: value("subNextRenewal"),
    owner: value("subOwner").trim() || null,
    department: value("subDepartment") || null,
    seats_count: value("subSeats") ? parseInt(value("subSeats"), 10) : null,
    payment_account_id: value("subPaymentAccount") ? parseInt(value("subPaymentAccount"), 10) : null,
    billing_email: value("subBillingEmail").trim() || null,
    proof_source: value("subProofSource"),
    proof_expected: document.getElementById("subProofExpected").checked,
  };

  const btn = document.getElementById("btnSaveSubscription");
  if (btn) btn.disabled = true;
  try {
    if (id) {
      await FinanceApi.updateSubscription(id, payload);
      showToast("Subscription updated successfully", "success");
    } else {
      await FinanceApi.createSubscription(payload);
      showToast("Subscription created successfully", "success");
    }
    closeModal("subscriptionModal");
    await loadFinanceSubscriptions();
  } catch (err) {
    showToast("Error saving subscription: " + (err.message || err), "error");
  } finally {
    if (btn) btn.disabled = false;
  }
}

// ---------- Settle ----------
// The payment the server found already recorded, waiting for the user's choice
let _subRecordedPayment = null;
let _subDuplicateVersion = 0; // moves on with every change of the form

function clearSubDuplicate() {
  _subDuplicateVersion += 1;
  _subRecordedPayment = null;
  const box = document.getElementById("subSettleDuplicate");
  if (box) box.style.display = "none";
}

// Shows the server's question when the error is one. `asked` is the form as it was sent: an answer about figures the user
// has changed since must not be offered, as "Record a second payment" would send the new ones unchecked.
function _showSubDuplicate(err, asked) {
  const d = err.detail;
  if (!d || !["possible_duplicate_payment", "charge_already_logged", "paid_bill_exists"].includes(d.code)) return false;
  if (asked !== _subDuplicateVersion) {
    showToast("The details changed while the charge was being checked. Nothing was recorded; save it again.", "warning");
    return true;
  }
  const tx = d.transaction || null;
  _subRecordedPayment = tx;
  const what = tx && tx.description ? ` (${tx.description})` : "";
  document.getElementById("subSettleDuplicateText").textContent = tx
    ? `A payment of ${FinanceFormat.formatMoney(tx.amount, tx.currency)} on ${FinanceUI.formatDate(tx.date)}${what} is already recorded. Is it this charge?`
    : d.message;
  document.getElementById("subSettleUseRecordedBtn").style.display = tx ? "" : "none";
  document.getElementById("subSettleDoNotRecordBtn").style.display = tx ? "none" : "";
  document.getElementById("subSettleRecordAnywayBtn").textContent = tx ? "Record a second payment" : "Record it again";
  const box = document.getElementById("subSettleDuplicate");
  box.style.display = "";
  box.scrollIntoView({ block: "nearest" });
  return true;
}

// The account a subscription payment starts on: the subscription's own account, else the US (Overseas book) bank
// account, always in the charge's currency. Empty when neither fits, so the user has to choose.
function _defaultPaidFrom(accounts, ownAccountId) {
  const own = accounts.find((a) => a.id === Number(ownAccountId));
  if (own) return String(own.id);
  const overseas = accounts.find((a) => a.book_code === "overseas" && a.account_type !== "cash");
  return overseas ? String(overseas.id) : "";
}

async function _accountsInCurrency(currency) {
  if (!FinanceState.accounts || !FinanceState.accounts.length) FinanceState.accounts = await FinanceApi.getAccounts();
  return (FinanceState.accounts || []).filter((a) => a.is_active && a.currency === currency);
}

let _subSettle = null; // { sub, waiting, expected, currency } of the open Settle dialog

// chargeId: the waiting charge of the row. Without it, the oldest waiting one, else the next renewal, else another charge.
async function openSubscriptionSettleModal(subId, chargeId) {
  const sub = _findSubscription(subId);
  if (!sub) return;
  FinanceForm.clearErrors("subSettleModal");
  let charges;
  try {
    charges = (await FinanceApi.getSubscriptionChargesV2({ subscription_id: sub.id })) || [];
  } catch (err) {
    toast(err.message || "Could not load the charges", "fa-solid fa-triangle-exclamation");
    return;
  }
  const waiting = charges.filter((c) => c.status === "expected").sort((a, b) => a.billing_date.localeCompare(b.billing_date));
  _subSettle = { sub, waiting };
  document.getElementById("subSettleSubId").value = sub.id;
  document.getElementById("subSettleTitle").textContent = `Settle: ${sub.name}`;
  document.getElementById("subSettleSub").textContent = `${sub.vendor_name || ""} \u00b7 usual amount ${FinanceFormat.formatMoney(sub.amount, sub.currency)}`;
  const early = sub.next_renewal_date > _todayIso();
  const options = waiting.map((c) => [String(c.id), `Charge waiting since ${FinanceUI.formatDate(c.billing_date)}`]);
  // no next renewal once an end date stopped the charges, or when that date already has one
  if (sub.is_active && !_contractEnded(sub) && !charges.some((c) => c.billing_date === sub.next_renewal_date)) options.push(["next", early ? `Next renewal, ${FinanceUI.formatDate(sub.next_renewal_date)} (paid early)` : `Renewal due ${FinanceUI.formatDate(sub.next_renewal_date)}`]);
  options.push(["other", "Another charge (renewal date stays)"]);
  const target = document.getElementById("subSettleTarget");
  target.innerHTML = options.map(([v, label]) => `<option value="${v}">${FinanceUI.esc(label)}</option>`).join("");
  target.value = chargeId ? String(chargeId) : options[0][0];
  document.getElementById("subSettleFile").value = "";
  if (await onSubSettleTargetChange()) openModal("subSettleModal");
}

// Each target has its own currency, amount and date. Returns false when the accounts cannot be read.
async function onSubSettleTargetChange() {
  const { sub, waiting } = _subSettle;
  const value = document.getElementById("subSettleTarget").value;
  const charge = waiting.find((c) => String(c.id) === value) || null;
  const expected = Number(charge ? (charge.expected_amount != null ? charge.expected_amount : charge.amount) : sub.amount);
  const currency = charge ? charge.currency : sub.currency;
  Object.assign(_subSettle, { expected, currency });
  const today = _todayIso();
  document.getElementById("subSettleAmountLabel").innerHTML = `Full amount charged (${FinanceUI.esc(currency)}) <span class="req">*</span>`;
  document.getElementById("subSettleAmount").value = expected || "";
  document.getElementById("subSettleDate").max = today;
  document.getElementById("subSettleDate").value = charge && charge.billing_date < today ? charge.billing_date : today;
  document.getElementById("subSettleVarianceReason").value = "";
  onSubSettleAmountInput();
  let accounts = [];
  try {
    accounts = await _accountsInCurrency(currency);
  } catch (err) {
    toast(err.message || "Could not load the accounts", "fa-solid fa-triangle-exclamation");
    return false;
  }
  const sel = document.getElementById("subSettleAccount");
  sel.innerHTML = `<option value="">${accounts.length ? "Choose the account" : `No ${FinanceUI.esc(currency)} account`}</option>` +
    accounts.map((a) => `<option value="${a.id}">${FinanceUI.esc(a.account_name)}</option>`).join("");
  sel.value = _defaultPaidFrom(accounts, charge ? charge.payment_account_id : sub.payment_account_id);
  return true;
}

// The reason is asked for only when the amount differs from the expected one
function onSubSettleAmountInput() {
  const amount = parseFloat(document.getElementById("subSettleAmount").value);
  const differs = !!_subSettle && _subSettle.expected > 0 && !isNaN(amount) && Math.abs(amount - _subSettle.expected) > 0.009;
  document.getElementById("subSettleVarianceGroup").style.display = differs ? "" : "none";
  if (!differs) document.getElementById("subSettleVarianceReason").value = "";
  clearSubDuplicate();
}

// Sends the payment to the endpoint of the chosen target. Returns the settled charge.
function _sendSettle(target, choice) {
  const { sub, currency } = _subSettle;
  const account = parseInt(document.getElementById("subSettleAccount").value, 10);
  const amount = parseFloat(document.getElementById("subSettleAmount").value);
  const date = document.getElementById("subSettleDate").value;
  const reason = document.getElementById("subSettleVarianceReason").value.trim() || null;
  const recorded = choice === "use_recorded" ? _subRecordedPayment : null;

  if (target === "other") {
    const form = new FormData();
    form.append("amount", String(amount));
    form.append("billing_date", date);
    form.append("currency", currency);
    form.append("bank_account_id", String(account));
    form.append("create_bill", "true");
    form.append("settle_expected", "false");
    if (reason) form.append("variance_reason", reason);
    if (recorded) form.append("ledger_transaction_id", String(recorded.id));
    if (choice === "record_anyway") form.append("confirm_duplicate", "true");
    return FinanceApi.logSubscriptionCharge(sub.id, form);
  }
  const payload = recorded
    ? { mode: "link_ledger", ledger_transaction_id: recorded.id, variance_reason: reason }
    : { mode: "already_paid_bill", bank_account_id: account, amount, payment_date: date, confirm_duplicate: choice === "record_anyway", variance_reason: reason };
  if (target === "next") return FinanceApi.settleNextSubscriptionCharge(sub.id, { ...payload, billing_date: sub.next_renewal_date });
  return FinanceApi.settleSubscriptionCharge(Number(target), payload);
}

// choice: undefined (Settle charge), "use_recorded" (link the payment found) or "record_anyway"
async function saveSubscriptionSettle(choice) {
  const isValid = FinanceForm.validateRequiredFields("subSettleModal", [
    { id: "subSettleAccount", label: "Paid from" },
    { id: "subSettleAmount", label: "Full amount charged", check: (v) => parseFloat(v) > 0, message: "Enter an amount greater than 0." },
    { id: "subSettleDate", label: "Payment date", check: (v) => !!v && v <= _todayIso(), message: "Enter a payment date that is not after today." },
  ]);
  if (!isValid) return;
  const files = Array.from(document.getElementById("subSettleFile").files);
  const asked = _subDuplicateVersion;
  const buttons = ["subSettleSaveBtn", "subSettleUseRecordedBtn", "subSettleRecordAnywayBtn"].map((b) => document.getElementById(b));
  buttons.forEach((b) => { b.disabled = true; });
  try {
    const charge = await _sendSettle(document.getElementById("subSettleTarget").value, choice);
    // The charge is settled from here on: a failed upload must not read as a failed settlement, nor invite a second one
    const failed = await _uploadChargeFiles(charge.id, files);
    closeModal("subSettleModal");
    await loadFinanceSubscriptions();
    if (failed) {
      await openSubscriptionFilesModal(charge.id, charge);
      toast(`The charge is settled, but ${failed.count} ${failed.count === 1 ? "file was" : "files were"} not attached: ${failed.error.message || "upload failed"}. Try adding it again here.`, "fa-solid fa-triangle-exclamation");
    } else {
      toast(files.length ? `Charge settled and ${files.length} ${files.length === 1 ? "file" : "files"} attached.` : "Charge settled.", "fa-solid fa-circle-check");
    }
  } catch (err) {
    if (!_showSubDuplicate(err, asked)) toast(err.message || "Could not settle the charge", "fa-solid fa-triangle-exclamation");
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

// One file per request. Returns { count, error } for the ones not attached instead of throwing.
async function _uploadChargeFiles(chargeId, files) {
  let failed = null;
  for (const file of files) {
    try {
      await FinanceApi.uploadSubscriptionChargeProof(chargeId, file);
    } catch (error) {
      failed = { count: failed ? failed.count + 1 : 1, error };
    }
  }
  return failed;
}

function _knownCharge(chargeId) {
  const lists = [_subPage ? _subPage.charges : [], FinanceState.subChargesExpected || []];
  for (const list of lists) {
    const found = list.find((c) => c.id === Number(chargeId));
    if (found) return found;
  }
  return null;
}

async function skipSubscriptionCharge(chargeId) {
  const c = _knownCharge(chargeId);
  const sub = c && _findSubscription(c.subscription_id);
  const result = await FinanceCommand.confirmAction({
    title: "Skip this charge",
    summary: c ? `<strong>${FinanceUI.esc(sub ? sub.name : c.subscription_name)}</strong> \u00b7 ${FinanceUI.esc(FinanceUI.formatDate(c.billing_date))}` : `Charge #${chargeId}`,
    consequence: "The charge will not be expected any more and the next renewal moves forward one cycle.",
    actionLabel: "Skip charge",
    actionClass: "btn btn-fill",
    requireReason: true,
    severity: "info",
  });
  if (!result.confirmed) return;
  try {
    await FinanceApi.skipSubscriptionCharge(Number(chargeId), { reason: result.reason });
    toast("Charge skipped.", "fa-solid fa-circle-check");
    await loadFinanceSubscriptions();
  } catch (err) {
    toast(err.message || "Could not skip the charge", "fa-solid fa-triangle-exclamation");
  }
}

// ---------- Files of a charge ----------
let _subFiles = null; // the charge shown in the Files dialog

async function openSubscriptionFilesModal(chargeId, charge) {
  _subFiles = _knownCharge(chargeId) || charge || null;
  if (!_subFiles) return;
  document.getElementById("subFilesChargeId").value = chargeId;
  document.getElementById("subFilesInput").value = "";
  await _refreshChargeFiles();
  openModal("subFilesModal");
}

// Reads the charge again after a change, so the dialog shows what the server holds
async function _refreshChargeFiles() {
  try {
    const all = await FinanceApi.getSubscriptionChargesV2({ subscription_id: _subFiles.subscription_id });
    _subFiles = (all || []).find((c) => c.id === _subFiles.id) || _subFiles;
  } catch (_) { /* the charge as last seen */ }
  _renderChargeFiles();
}

function _fileSize(bytes) {
  if (!bytes) return "";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function _renderChargeFiles() {
  const c = _subFiles;
  const esc = FinanceUI.esc;
  const sub = _findSubscription(c.subscription_id);
  const files = c.attachments || [];
  document.getElementById("subFilesTitle").textContent = `Files: ${sub ? sub.name : c.subscription_name || ""}`;
  document.getElementById("subFilesSub").textContent = `Charge of ${FinanceUI.formatDate(c.billing_date)} \u00b7 ${FinanceFormat.formatMoney(c.amount, c.currency)}`;
  document.getElementById("subFilesList").innerHTML = files.map((a) => {
    const image = /\.(png|jpe?g|gif|webp)$/i.test(a.file_name || "");
    const meta = [_fileSize(a.file_size), a.uploaded_at ? "added " + FinanceUI.formatDate(a.uploaded_at) : ""].filter(Boolean).join(" \u00b7 ");
    return `<li data-attachment-id="${a.id}">
      <span class="fv-tile" aria-hidden="true"><i class="fa-solid ${image ? "fa-file-image" : "fa-file-pdf"}"></i></span>
      <span class="fv-file-list__meta"><button type="button" class="fv-name-btn btn-sub-proof-preview" title="Open ${esc(a.file_name)}" onclick="previewSubscriptionProof(${a.id})">${esc(a.file_name)}</button><span class="fv-sub">${esc(meta)}</span></span>
      <button type="button" class="fv-icon-btn btn-sub-proof-download" title="Download" aria-label="Download ${esc(a.file_name)}" onclick="downloadSubscriptionProof(${a.id})"><i class="fa-solid fa-download" aria-hidden="true"></i></button>
      <button type="button" class="fv-icon-btn fv-icon-btn--danger btn-sub-proof-remove" title="Remove" aria-label="Remove ${esc(a.file_name)}" onclick="removeSubscriptionProof(${a.id})"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
    </li>`;
  }).join("");
  const state = document.getElementById("subFilesState");
  state.textContent = files.length ? ""
    : _proofMissing(c) ? "No file yet. The proof is missing."
      : _proofUnavailable(c) ? `Proof unavailable${c.proof_note ? `: ${c.proof_note}` : ""}` : "No file attached.";
  document.getElementById("subFilesUnavailableBtn").style.display = _proofMissing(c) ? "" : "none";
}

async function addSubscriptionFiles() {
  const input = document.getElementById("subFilesInput");
  const files = Array.from(input.files);
  if (!files.length || !_subFiles) return;
  input.disabled = true;
  const failed = await _uploadChargeFiles(_subFiles.id, files);
  input.value = "";
  input.disabled = false;
  if (failed) toast(failed.error.message || "Could not attach the file", "fa-solid fa-triangle-exclamation");
  else toast(files.length === 1 ? "File attached." : `${files.length} files attached.`, "fa-solid fa-circle-check");
  await _refreshChargeFiles();
  await loadFinanceSubscriptions();
}

// The download name says which subscription and charge the file belongs to
function _subProofName(attId) {
  const c = _subFiles || {};
  const files = c.attachments || [];
  const index = files.findIndex((x) => x.id === attId);
  const att = files[index] || {};
  const ext = (/\.[A-Za-z0-9]{1,5}$/.exec(att.file_name || "") || [".pdf"])[0].toLowerCase();
  const sub = _findSubscription(c.subscription_id);
  const base = `${(sub && sub.name) || c.subscription_name || "Subscription"} ${c.billing_date || attId}${index > 0 ? ` ${index + 1}` : ""}`.replace(/[\/:*?"<>|]+/g, " ").trim();
  return `${base}${ext}`;
}

async function removeSubscriptionProof(attId) {
  const c = _subFiles;
  const att = c && (c.attachments || []).find((a) => a.id === attId);
  if (!att) return;
  const last = c.attachments.length === 1 && c.status === "settled" && c.proof_expected;
  const result = await FinanceCommand.confirmAction({
    title: "Remove file",
    summary: `<strong>${FinanceUI.esc(att.file_name)}</strong>`,
    consequence: `The file is deleted from this charge${c.linked_bill_id ? " and its bill" : ""}. This cannot be undone.` + (last ? ' It is the last file, so the charge goes back to "Proof missing".' : ""),
    actionLabel: "Remove file",
    severity: "warning",
  });
  if (!result.confirmed) return;
  try {
    await FinanceApi.deleteSubscriptionAttachment(c.id, attId);
    toast("File removed.", "fa-solid fa-circle-check");
    await _refreshChargeFiles();
    await loadFinanceSubscriptions();
  } catch (err) {
    toast(err.message || "Could not remove the file", "fa-solid fa-triangle-exclamation");
  }
}

// From the Files dialog (no argument) or from a row of the subscription page
async function markSubscriptionProofUnavailable(chargeId) {
  const c = chargeId ? _knownCharge(chargeId) : _subFiles;
  if (!c) return;
  const result = await FinanceCommand.confirmAction({
    title: "Mark proof unavailable",
    summary: `Charge of ${FinanceUI.esc(FinanceUI.formatDate(c.billing_date))}`,
    consequence: "Say why there is no receipt. A file added later clears this.",
    actionLabel: "Mark unavailable",
    actionClass: "btn btn-fill",
    requireReason: true,
    severity: "info",
  });
  if (!result.confirmed) return;
  try {
    await FinanceApi.setSubscriptionChargeProof(c.id, { proof_status: "unavailable", proof_note: result.reason });
    toast("Proof marked unavailable.", "fa-solid fa-circle-check");
    if (!chargeId) closeModal("subFilesModal");
    await loadFinanceSubscriptions();
  } catch (err) {
    toast(err.message || "Could not update the proof", "fa-solid fa-triangle-exclamation");
  }
}

async function previewSubscriptionProof(attId) {
  const modal = document.getElementById("documentPreviewModal");
  const container = document.getElementById("docPreviewContainer");
  if (!modal || !container) { showToast("Preview is not available here.", "error"); return; }
  const fileName = _subProofName(attId);
  const title = document.getElementById("docPreviewTitle");
  if (title) title.textContent = fileName;
  container.innerHTML = '<div style="color:var(--text3); padding:20px; font-size:14px;"><i class="fa-solid fa-spinner fa-spin"></i> Loading preview...</div>';
  openModal("documentPreviewModal");
  try {
    const url = await FinanceApi.getSubscriptionAttachmentBlobUrl(attId);
    const dl = document.getElementById("docPreviewDownloadBtn");
    if (dl) { dl.href = url; dl.download = fileName; }
    if (!modal.classList.contains("active")) { URL.revokeObjectURL(url); return; }
    if (/\.pdf$/i.test(fileName)) {
      container.innerHTML = `<iframe src="${url}" title="${escapeHtml(fileName)}" style="width:100%; height:75vh; border:none; background:var(--surface);"></iframe>`;
    } else {
      container.innerHTML = `<img src="${url}" alt="${escapeHtml(fileName)}" style="max-width:100%; max-height:75vh; object-fit:contain;">`;
    }
  } catch (err) {
    closeModal("documentPreviewModal");
    showToast("Preview failed: " + (err.message || err), "error");
  }
}

async function downloadSubscriptionProof(attId) {
  try {
    const url = await FinanceApi.getSubscriptionAttachmentBlobUrl(attId);
    const a = document.createElement("a");
    a.href = url;
    a.download = _subProofName(attId);
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (err) {
    showToast("Download failed: " + (err.message || err), "error");
  }
}

window.loadFinanceSubscriptions = loadFinanceSubscriptions;
window.filterFinanceSubscriptions = filterFinanceSubscriptions;
window.filterFinanceSubscriptionsStatus = filterFinanceSubscriptionsStatus;
window.renderFinanceSubscriptionsTable = renderFinanceSubscriptionsTable;
window.openSubscriptionPage = openSubscriptionPage;
window.closeSubscriptionPage = closeSubscriptionPage;
window.setSubscriptionChargeYear = setSubscriptionChargeYear;
window.setSubscriptionChargeStatus = setSubscriptionChargeStatus;
window.searchSubscriptionCharges = searchSubscriptionCharges;
window.showAllSubscriptionCharges = showAllSubscriptionCharges;
window.clearSubscriptionEndDate = clearSubscriptionEndDate;
window.cancelSubscription = cancelSubscription;
window.reactivateSubscription = reactivateSubscription;
window.openAddSubscriptionModal = openAddSubscriptionModal;
window.openEditSubscriptionModal = openEditSubscriptionModal;
window.saveSubscription = saveSubscription;
window.openSubscriptionSettleModal = openSubscriptionSettleModal;
window.onSubSettleTargetChange = onSubSettleTargetChange;
window.onSubSettleAmountInput = onSubSettleAmountInput;
window.saveSubscriptionSettle = saveSubscriptionSettle;
window.clearSubDuplicate = clearSubDuplicate;
window.skipSubscriptionCharge = skipSubscriptionCharge;
window.openSubscriptionFilesModal = openSubscriptionFilesModal;
window.addSubscriptionFiles = addSubscriptionFiles;
window.removeSubscriptionProof = removeSubscriptionProof;
window.markSubscriptionProofUnavailable = markSubscriptionProofUnavailable;
window.previewSubscriptionProof = previewSubscriptionProof;
window.downloadSubscriptionProof = downloadSubscriptionProof;
