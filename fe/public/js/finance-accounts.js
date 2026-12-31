// ==========================================
// 5. Company Bank & Cash Accounts & Lookups (Phase 0 & 1)
// ==========================================
let _currentFinanceSubTab = "accounts";
let _currentBankAccountFilter = "all";

function switchFinanceAccountsSubTab(tabName, btn) {
  _currentFinanceSubTab = tabName;

  const tabs = document.querySelectorAll("#financeAccountsSubNav .filter-tab");
  tabs.forEach((t) => {
    t.classList.remove("active");
    t.setAttribute("aria-selected", "false");
    t.setAttribute("tabindex", "-1");
  });
  const activeEl = btn || document.getElementById(
    tabName === "accounts" ? "subtabFinanceAccounts" :
    tabName === "ledger" ? "subtabFinanceLedger" :
    tabName === "statements" ? "subtabFinanceStatements" :
    tabName === "cheques" ? "subtabFinanceCheques" :
    tabName === "transfers" ? "subtabFinanceTransfers" :
    tabName === "categories" ? "subtabFinanceCategories" : "subtabFinancePaymentTypes"
  );
  if (activeEl) {
    activeEl.classList.add("active");
    activeEl.setAttribute("aria-selected", "true");
    activeEl.setAttribute("tabindex", "0");
  }

  const paneAccounts = document.getElementById("financeSubPaneAccounts");
  const paneStatements = document.getElementById("financeSubPaneStatements");
  const paneCheques = document.getElementById("financeSubPaneCheques");
  const paneTransfers = document.getElementById("financeSubPaneTransfers");
  const paneCategories = document.getElementById("financeSubPaneCategories");
  const panePaymentTypes = document.getElementById("financeSubPanePaymentTypes");
  const paneLedger = document.getElementById("financeSubPaneLedger");
  const paneWorkspace = document.getElementById("financeSubPaneWorkspace");

  if (paneAccounts) paneAccounts.style.display = tabName === "accounts" ? "block" : "none";
  if (paneStatements) paneStatements.style.display = tabName === "statements" ? "block" : "none";
  if (paneCheques) paneCheques.style.display = tabName === "cheques" ? "block" : "none";
  if (paneTransfers) paneTransfers.style.display = tabName === "transfers" ? "block" : "none";
  if (paneCategories) paneCategories.style.display = tabName === "categories" ? "block" : "none";
  if (panePaymentTypes) panePaymentTypes.style.display = tabName === "payment_types" ? "block" : "none";
  if (paneLedger) paneLedger.style.display = tabName === "ledger" ? "block" : "none";
  if (paneWorkspace) paneWorkspace.style.display = "none";

  // The header actions belong to the active tab (Accounts and Ledger so far)
  document.querySelectorAll("#financeAccountsHead [data-head-for]").forEach((el) => {
    el.style.display = el.dataset.headFor === tabName ? "" : "none";
  });

  if (tabName === "accounts") {
    loadFinanceAccounts();
  } else if (tabName === "statements") {
    loadFinanceStatements();
  } else if (tabName === "cheques") {
    loadFinanceCheques();
  } else if (tabName === "transfers") {
    loadFinanceTransfers();
  } else if (tabName === "categories") {
    loadFinanceCategories();
  } else if (tabName === "payment_types") {
    loadFinancePaymentTypes();
  } else if (tabName === "ledger") {
    const accId = _currentLedgerAccountId || _activeWorkspaceAccountId || (FinanceState.accounts && FinanceState.accounts[0] ? FinanceState.accounts[0].id : 1);
    viewAccountLedger(accId);
  }
}

async function loadFinanceAccounts() {
  const bar = document.getElementById("financeAccountsLoadingBar");
  if (bar) bar.style.display = "block";

  try {
    // The whole list is loaded: the status pills, counts and the currency filter work on the client.
    const items = await FinanceApi.getAccounts();
    FinanceState.accounts = items;
    let cheques = [];
    try { cheques = (await FinanceApi.getCheques()) || []; } catch (_) { /* the cheque card shows zero */ }
    FinanceState.chequesForCards = cheques;
    _fillAccountAsOfSelect();
    // A past year-end is a read-only view; FinanceState.accounts stays the live list the ledger and dialogs use
    FinanceState.accountsView = null;
    if (_accountAsOf) {
      try { FinanceState.accountsView = await FinanceApi.getAccounts({ as_of: _accountAsOf }); }
      catch (e) { toast("Could not load balances for that date: " + (e.message || e), "fa-solid fa-triangle-exclamation"); }
    }
    renderFinanceAccounts(FinanceState.accountsView || items);
  } catch (err) {
    console.error("Failed to load company accounts:", err);
    toast("Failed to load company accounts: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  } finally {
    if (bar) bar.style.display = "none";
  }
}

let _accountCurrencyFilter = "";
let _accountAsOf = ""; // "" = today, else the last day of a past year (YYYY-12-31)

function _accountsForView() { return FinanceState.accountsView || FinanceState.accounts || []; }

// "Balances today" plus the last day of each of the previous years (the current year is "today")
function _fillAccountAsOfSelect() {
  const sel = document.getElementById("financeAccountAsOfSelect");
  if (!sel || sel.options.length > 1) return;
  const current = new Date().getFullYear();
  for (let y = current - 1; y >= current - 6; y--) {
    const opt = document.createElement("option");
    opt.value = `${y}-12-31`;
    opt.textContent = `Balances at end of ${y}`;
    sel.appendChild(opt);
  }
}

function onAccountAsOfChange(value) {
  _accountAsOf = value || "";
  loadFinanceAccounts();
}

// The book switcher only changes what is shown, so it re-renders the loaded list
function refreshFinanceAccountsView() { renderFinanceAccounts(_accountsForView()); }

function filterCompanyBankAccounts(filterType, btn) {
  _currentBankAccountFilter = filterType;
  document.querySelectorAll("#financeAccountStatusPills .fv-pill").forEach((p) => {
    const on = p.dataset.filter === filterType;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });
  renderFinanceAccounts(_accountsForView());
}

function onAccountCurrencyFilterChange(cur) {
  _accountCurrencyFilter = cur || "";
  renderFinanceAccounts(_accountsForView());
}

// Summary cards (doc 21 section 6.8): one per currency present (never mixed), uncleared cheques, statement lines to match.
function _renderAccountCards(all) {
  const host = document.getElementById("financeAccountsCards");
  if (!host) return;
  const cards = [];
  const byCur = {};
  all.filter((a) => a.is_active).forEach((a) => {
    const c = (a.currency || "USD").toUpperCase();
    const row = byCur[c] || (byCur[c] = { total: 0, bank: 0, cash: 0, books: {} });
    const bal = Number(a.book_balance !== undefined ? a.book_balance : a.current_balance || 0);
    row.total += bal;
    const bk = a.book_code === "overseas" ? "overseas" : "local";
    row.books[bk] = (row.books[bk] || 0) + bal;
    if (a.account_type === "cash") row.cash += 1; else row.bank += 1;
  });
  const hues = ["sky", "teal", "violet", "green"];
  Object.entries(byCur).forEach(([cur, row], i) => {
    const parts = [];
    if (row.books.local !== undefined && row.books.overseas !== undefined) {
      // Consolidated: show where the total sits, so the two books are never read as one pot
      parts.push(`Local ${FinanceUI.plainNumber(row.books.local, cur)}`, `Overseas ${FinanceUI.plainNumber(row.books.overseas, cur)}`);
    } else {
      if (row.bank) parts.push(`${row.bank} bank ${row.bank === 1 ? "account" : "accounts"}`);
      if (row.cash) parts.push(`${row.cash} cash ${row.cash === 1 ? "drawer" : "drawers"}`);
    }
    cards.push(`
      <a class="fv-card" href="javascript:void(0)" onclick="document.getElementById('financeAccountCurrencyFilter').value='${cur}'; onAccountCurrencyFilterChange('${cur}')">
        <div class="fv-card__top"><span>${FinanceUI.esc(cur)} accounts</span><span class="fv-tile fv-hue-${hues[i % hues.length]}" aria-hidden="true"><i class="fa-solid fa-building-columns"></i></span></div>
        <div class="fv-card__value">${FinanceUI.moneyHtml(row.total, cur)}</div>
        <div class="fv-card__foot"><span>${parts.join(", ")}</span><span class="fv-card__link">Filter &rsaquo;</span></div>
      </a>`);
  });

  const shownIds = new Set(all.map((a) => a.id));
  const unc = (FinanceState.chequesForCards || []).filter((c) => (c.status === "issued" || c.status === "outstanding") && shownIds.has(c.account_id));
  const uncBy = {};
  unc.forEach((c) => { const k = (c.currency || "USD").toUpperCase(); uncBy[k] = (uncBy[k] || 0) + Number(c.amount || 0); });
  const uncHtml = Object.keys(uncBy).length
    ? Object.entries(uncBy).map(([cur, v]) => FinanceUI.moneyHtml(v, cur)).join(" + ")
    : FinanceUI.moneyHtml(0, Object.keys(byCur)[0] || "USD");
  cards.push(`
      <a class="fv-card" href="javascript:void(0)" onclick="switchFinanceAccountsSubTab('cheques')">
        <div class="fv-card__top"><span>Uncleared cheques</span><span class="fv-tile fv-tile--warning" aria-hidden="true"><i class="fa-solid fa-clock"></i></span></div>
        <div class="fv-card__value">${uncHtml}</div>
        <div class="fv-card__foot"><span>${unc.length} ${unc.length === 1 ? "cheque" : "cheques"} issued</span><span class="fv-card__link">Cheques &rsaquo;</span></div>
      </a>`);

  const withLines = all.filter((a) => Number(a.unreconciled_count) > 0);
  const lines = withLines.reduce((n, a) => n + Number(a.unreconciled_count), 0);
  cards.push(`
      <a class="fv-card" href="javascript:void(0)" onclick="switchFinanceAccountsSubTab('statements')">
        <div class="fv-card__top"><span>Statement lines to match</span><span class="fv-tile fv-hue-violet" aria-hidden="true"><i class="fa-solid fa-square-check"></i></span></div>
        <div class="fv-card__value">${lines}</div>
        <div class="fv-card__foot"><span>${withLines.length ? FinanceUI.esc(withLines[0].bank_name || withLines[0].account_name) : "Nothing to reconcile"}</span><span class="fv-card__link">Reconcile &rsaquo;</span></div>
      </a>`);

  // a grid of four reads best; with more currencies the extra cards wrap
  host.innerHTML = cards.join("");
}

function renderFinanceAccounts(allItems) {
  const tbody = document.getElementById("financeAccountsTableBody");
  const empty = document.getElementById("financeAccountsEmpty");
  const footer = document.getElementById("financeAccountsFooter");
  if (!tbody) return;

  // The book switcher scopes the cards, pill counts, currency list and table together
  const view = (typeof FinanceBookView !== "undefined") ? FinanceBookView.get("accounts") : "consolidated";
  const all = (allItems || []).filter((a) => view === "consolidated" || (a.book_code || "local") === view);
  _renderAccountCards(all);

  // pill counts and the currency list come from the whole list
  const setText = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  const activeCount = all.filter((a) => a.is_active).length;
  setText("accPillCountAll", all.length);
  setText("accPillCountActive", activeCount);
  setText("accPillCountInactive", all.length - activeCount);
  document.querySelectorAll("#financeAccountStatusPills .fv-pill").forEach((p) => {
    p.classList.toggle("fv-pill--zero", !Number((p.querySelector(".fv-pill__count") || {}).textContent || 0));
    const on = p.dataset.filter === _currentBankAccountFilter;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });
  const curSel = document.getElementById("financeAccountCurrencyFilter");
  if (curSel) {
    const currencies = [...new Set(all.map((a) => (a.currency || "USD").toUpperCase()))].sort();
    curSel.innerHTML = `<option value="">All currencies</option>` + currencies.map((c) => `<option value="${c}">${c}</option>`).join("");
    curSel.value = currencies.includes(_accountCurrencyFilter) ? _accountCurrencyFilter : "";
    if (curSel.value === "") _accountCurrencyFilter = "";
  }

  let items = all;
  if (_currentBankAccountFilter === "active") items = items.filter((a) => a.is_active);
  else if (_currentBankAccountFilter === "inactive") items = items.filter((a) => !a.is_active);
  if (_accountCurrencyFilter) items = items.filter((a) => (a.currency || "USD").toUpperCase() === _accountCurrencyFilter);
  // All accounts, grouped by book (Local first); the order inside a book is unchanged
  items = items.map((a, i) => ({ a, i })).sort((x, y) => {
    const bx = x.a.book_code === "overseas" ? 1 : 0;
    const by = y.a.book_code === "overseas" ? 1 : 0;
    return bx - by || x.i - y.i;
  }).map((x) => x.a);

  if (items.length === 0) {
    tbody.innerHTML = "";
    if (empty) empty.style.display = "block";
    if (footer) footer.style.display = "none";
    return;
  }
  if (empty) empty.style.display = "none";
  if (footer) {
    footer.style.display = "";
    footer.innerHTML = `<span>Showing <b>1&ndash;${items.length}</b> of <b>${items.length}</b> accounts &middot; totals are per currency, never mixed</span>`;
  }

  const esc = FinanceUI.esc;
  tbody.innerHTML = items
    .map((acc) => {
      const cur = (acc.currency || "USD").toUpperCase();
      const isCash = acc.account_type === "cash";
      const bookBal = acc.book_balance !== undefined ? acc.book_balance : acc.current_balance;
      const availBal = acc.available_balance !== undefined ? acc.available_balance : acc.current_balance;
      const sub = (acc.bank_name && !isCash ? acc.bank_name : "") + (acc.country ? (acc.bank_name && !isCash ? " · " : "") + acc.country : "");
      const isPartial = acc.visibility === "partial";
      const bookChip = `<span class="fv-book-chip fv-book-chip--${esc(acc.book_code || "local")}" data-book-chip>${esc(acc.book_name || "Local")}${isPartial ? " · Partial" : ""}</span>`;
      const hasCheckpoints = isPartial || acc.checkpoint_enabled === true || String(acc.account_name || "").toLowerCase() === "stripe";
      const cp = acc.latest_checkpoint;
      const cpNote = hasCheckpoints
        ? (cp
          ? `<span class="fv-note fv-note--warn" data-unrecorded>${Number(cp.unrecorded_difference) === 0 ? "Matches checkpoint" : `Unrecorded difference ${esc(FinanceUI.plainNumber(cp.unrecorded_difference, cur))}`} (${esc(FinanceUI.formatDate(cp.date))})</span>`
          : `<span class="fv-note fv-note--warn" data-unrecorded>No checkpoint yet</span>`)
        : "";
      const masked = FinanceFormat.formatMaskedAccountNumber(acc.account_number, isCash);
      const typeText = `${isCash ? "Cash" : "Bank"} · ${masked}`;
      const lines = Number(acc.unreconciled_count || 0);
      const lastStatement = (acc.last_reconciled_date || lines)
        ? `<div class="fv-date"><span>${acc.last_reconciled_date ? esc(FinanceUI.formatDate(acc.last_reconciled_date)) : "–"}</span>${lines ? `<span class="fv-note fv-note--warn">${lines} lines to match</span>` : ""}</div>`
        : "–";
      const availSub = Number(availBal) !== Number(bookBal) ? `Available ${FinanceUI.plainNumber(availBal, cur)}` : "";

      return `
    <tr class="${acc.is_active ? "" : "account-inactive"}">
      <td data-label="Account"><div class="fv-cell-main">${FinanceUI.avatar(acc.account_name, FinanceUI.hueForId(acc.id))}<div class="fv-cell-main__text"><a href="javascript:void(0)" class="fv-name-btn" onclick="openAccountWorkspace(${acc.id})">${esc(acc.account_name)}</a>${sub ? `<span class="fv-sub">${esc(sub)}</span>` : ""}${bookChip}</div></div></td>
      <td data-label="Type">${esc(typeText)}</td>
      <td data-label="Last statement">${lastStatement}</td>
      <td data-label="Balance" class="cell-money fv-num"><div class="fv-amount"><span class="fv-amount__value"><span class="fv-cur">${esc(cur)}</span> ${esc(FinanceUI.plainNumber(bookBal, cur))}</span>${availSub ? `<span class="fv-sub">${esc(availSub)}</span>` : ""}${cpNote}</div></td>
      <td data-label="Actions" class="col-actions">${FinanceUI.rowActions({
        icons: [
          { icon: "fa-pen", label: "Edit Account", onclick: `openEditCompanyBankAccountModal(${acc.id})` },
          { icon: "fa-calendar-check", label: "Yearly opening balances", className: "btn-account-year-openings", onclick: `openAccountYearOpeningsModal(${acc.id})` },
          ...(hasCheckpoints ? [{ icon: "fa-flag-checkered", label: "Balance checkpoints", className: "btn-account-checkpoints", onclick: `openAccountCheckpointModal(${acc.id})` }] : []),
          { icon: acc.is_active ? "fa-power-off" : "fa-check", label: acc.is_active ? "Deactivate Account" : "Reactivate Account", className: acc.is_active ? "fv-icon-btn--danger" : "", onclick: `toggleCompanyBankAccountActive(${acc.id}, ${acc.is_active})` },
        ],
      })}</td>
    </tr>
  `;
    })
    .join("");
}

function onCompanyAccountTypeChange() {
  const sel = document.getElementById("fCompanyAccountType");
  const type = sel ? sel.value : "bank";
  const bankField = document.getElementById("fCompanyBankNameField");
  const accNumLabel = document.getElementById("fCompanyAccountNumberLabel");
  const bankNameInput = document.getElementById("fCompanyBankName");

  if (type === "cash") {
    if (bankField) bankField.style.display = "none";
    if (accNumLabel) accNumLabel.textContent = "Identifier / Tag (Optional)";
    if (bankNameInput) bankNameInput.placeholder = "e.g. Petty Cash Drawer";
  } else {
    if (bankField) bankField.style.display = "block";
    if (accNumLabel) accNumLabel.textContent = "Account Number / IBAN";
    if (bankNameInput) bankNameInput.placeholder = "e.g. JPMorgan Chase or CIB";
  }
}

// Books (X2, D-028): options for the account dialog, cached in FinanceState
async function _fillBookSelect(selectedId) {
  if (!FinanceState.books || !FinanceState.books.length) {
    try { FinanceState.books = await FinanceApi.getBooks(); } catch (_) { FinanceState.books = []; }
  }
  const sel = document.getElementById("fCompanyBook");
  if (!sel) return;
  sel.innerHTML = (FinanceState.books || []).map((b) => `<option value="${b.id}">${FinanceUI.esc(b.name)}${b.is_default ? " (default)" : ""}</option>`).join("");
  const fallback = (FinanceState.books || []).find((b) => b.is_default);
  sel.value = String(selectedId || (fallback && fallback.id) || "");
}

async function openAddCompanyBankAccountModal() {
  await _fillBookSelect(null);
  document.getElementById("fCompanyVisibility").value = "full";
  document.getElementById("fCompanyBook").disabled = false;
  document.getElementById("fCompanyBookWarning").style.display = "none";
  FinanceForm.clearErrors("companyBankAccountModal");
  document.getElementById("companyBankAccountModalTitle").textContent = "Add Company Bank / Cash Account";
  document.getElementById("fCompanyAccountId").value = "";
  document.getElementById("fCompanyAccountName").value = "";
  if (document.getElementById("fCompanyAccountType")) document.getElementById("fCompanyAccountType").value = "bank";
  if (document.getElementById("fCompanyCountry")) document.getElementById("fCompanyCountry").value = "United States";
  document.getElementById("fCompanyBankName").value = "";
  document.getElementById("fCompanyAccountNumber").value = "";
  const currEl = document.getElementById("fCompanyCurrency");
  if (currEl) {
    currEl.value = "USD";
    currEl.disabled = false;
  }
  const currWarn = document.getElementById("fCompanyCurrencyWarning");
  if (currWarn) currWarn.style.display = "none";
  document.getElementById("fCompanyOpeningBalance").value = "0.00";
  document.getElementById("fCompanyOpeningBalanceField").style.display = "block";
  if (document.getElementById("fCompanyOpeningBalanceDate")) {
    document.getElementById("fCompanyOpeningBalanceDate").value = "";
  }
  onCompanyAccountTypeChange();
  openModal("companyBankAccountModal");
}

async function openEditCompanyBankAccountModal(id) {
  FinanceForm.clearErrors("companyBankAccountModal");
  const acc = (FinanceState.accounts || []).find((a) => a.id === id);
  if (!acc) return;
  await _fillBookSelect(acc.book_id);
  document.getElementById("fCompanyVisibility").value = acc.visibility || "full";
  document.getElementById("fCompanyBook").disabled = !!acc.has_postings;
  document.getElementById("fCompanyBookWarning").style.display = acc.has_postings ? "block" : "none";

  document.getElementById("companyBankAccountModalTitle").textContent = "Edit Company Account";
  document.getElementById("fCompanyAccountId").value = acc.id;
  document.getElementById("fCompanyAccountName").value = acc.account_name;
  if (document.getElementById("fCompanyAccountType")) document.getElementById("fCompanyAccountType").value = acc.account_type || "bank";
  if (document.getElementById("fCompanyCountry")) document.getElementById("fCompanyCountry").value = acc.country || "United States";
  document.getElementById("fCompanyBankName").value = acc.bank_name || "";
  document.getElementById("fCompanyAccountNumber").value = "";
  const maskedAccPlaceholder = FinanceFormat.formatMaskedAccountNumber(acc.account_number, acc.account_type === "cash");
  document.getElementById("fCompanyAccountNumber").placeholder = maskedAccPlaceholder + " (leave blank to keep unchanged)";

  const currEl = document.getElementById("fCompanyCurrency");
  const currWarn = document.getElementById("fCompanyCurrencyWarning");
  if (currEl) {
    currEl.value = acc.currency || "USD";
    if (acc.has_postings) {
      currEl.disabled = true;
      if (currWarn) currWarn.style.display = "block";
    } else {
      currEl.disabled = false;
      if (currWarn) currWarn.style.display = "none";
    }
  }

  document.getElementById("fCompanyOpeningBalanceField").style.display = "none";
  if (document.getElementById("fCompanyOpeningBalanceDate")) {
    document.getElementById("fCompanyOpeningBalanceDate").value = acc.opening_balance_date || "";
  }
  onCompanyAccountTypeChange();
  openModal("companyBankAccountModal");
}

async function saveCompanyBankAccount() {
  const idVal = document.getElementById("fCompanyAccountId").value;
  const account_name = document.getElementById("fCompanyAccountName").value.trim();
  const account_type = document.getElementById("fCompanyAccountType")?.value || "bank";
  const country = document.getElementById("fCompanyCountry")?.value.trim() || null;
  const bank_name = document.getElementById("fCompanyBankName").value.trim();
  const account_number = document.getElementById("fCompanyAccountNumber").value.trim();
  const currency = document.getElementById("fCompanyCurrency").value;
  const opening_balance_date = document.getElementById("fCompanyOpeningBalanceDate")?.value || null;

  const rules = [
    { id: "fCompanyAccountName", label: "Account Name" },
  ];
  if (account_type === "bank") {
    rules.push({ id: "fCompanyBankName", label: "Bank Name" });
    if (!idVal) {
      rules.push({ id: "fCompanyAccountNumber", label: "Account Number" });
    }
  }
  const isValid = FinanceForm.validateRequiredFields("companyBankAccountModal", rules);
  if (!isValid) return;

  const saveBtn = document.getElementById("companyBankAccountSaveBtn");
  if (saveBtn) saveBtn.disabled = true;

  try {
    if (idVal) {
      const payload = { account_name, account_type, country, currency, opening_balance_date, visibility: document.getElementById("fCompanyVisibility").value };
      const bookSel = document.getElementById("fCompanyBook");
      if (bookSel && !bookSel.disabled && bookSel.value) payload.book_id = parseInt(bookSel.value, 10);
      if (bank_name || account_type === "cash") payload.bank_name = bank_name || null;
      if (account_number) payload.account_number = account_number;
      await FinanceApi.updateAccount(Number(idVal), payload);
      toast("Account updated successfully", "fa-solid fa-circle-check");
    } else {
      if (!account_number && account_type === "bank") {
        toast("Please provide an Account Number", "fa-solid fa-circle-exclamation");
        if (saveBtn) saveBtn.disabled = false;
        return;
      }
      const finalAccNum = account_number || `CASH-${currency}-${Date.now().toString().slice(-4)}`;
      const opening_balance = parseFloat(document.getElementById("fCompanyOpeningBalance").value) || 0.0;
      const payload = {
        account_name,
        account_type,
        country,
        bank_name: bank_name || (account_type === "cash" ? "Cash Account" : null),
        account_number: finalAccNum,
        currency,
        opening_balance,
        opening_balance_date,
        visibility: document.getElementById("fCompanyVisibility").value,
      };
      const newBookSel = document.getElementById("fCompanyBook");
      if (newBookSel && newBookSel.value) payload.book_id = parseInt(newBookSel.value, 10);
      await FinanceApi.createAccount(payload);
      toast("Account created successfully", "fa-solid fa-circle-check");
    }

    closeModal("companyBankAccountModal");
    await loadFinanceAccounts();
  } catch (err) {
    toast(err.message || "Failed to save account", "fa-solid fa-triangle-exclamation");
  } finally {
    if (saveBtn) saveBtn.disabled = false;
  }
}

async function toggleCompanyBankAccountActive(id, currentActive) {
  const acc = (FinanceState.accounts || []).find((a) => a.id === parseInt(id, 10));
  const action = currentActive ? "deactivate" : "reactivate";

  const result = await FinanceCommand.confirmAction({
    title: `${currentActive ? "Deactivate" : "Reactivate"} company bank account`,
    summary: acc ? `<strong>${escapeHtml(acc.account_name)}</strong> · ${acc.currency} · Balance: ${FinanceFormat.renderMoneyHtml(acc.current_balance || 0, acc.currency)}` : `Account #${id}`,
    consequence: currentActive
      ? "Deactivating this account will prevent new payments, cheques, or transfers from using it. Existing transaction history remains intact."
      : "Reactivating will restore this account to active payment and ledger selections.",
    actionLabel: currentActive ? "Deactivate Account" : "Reactivate Account",
    actionClass: currentActive ? "btn btn-danger" : "btn btn-fill",
    requireReason: false,
    severity: currentActive ? "warning" : "info",
  });
  if (!result.confirmed) return;

  try {
    if (currentActive) {
      await FinanceApi.deleteAccount(id);
      toast("Account deactivated", "fa-solid fa-circle-check");
    } else {
      await FinanceApi.updateAccount(id, { is_active: true });
      toast("Account reactivated", "fa-solid fa-circle-check");
    }
    await loadFinanceAccounts();
  } catch (err) {
    toast(err.message || `Failed to ${action} account`, "fa-solid fa-triangle-exclamation");
  }
}

// ==========================================
// 5.0 Dedicated Account Workspace (Story 5.1)
// ==========================================
let _activeWorkspaceAccountId = null;
let _activeWorkspaceAccount = null;
let _isWorkspaceAccountNumberRevealed = false;
let _workspaceLedgerDirectionFilter = "all";

async function openAccountWorkspace(accountId, initialTab = "activity") {
  _activeWorkspaceAccountId = accountId;
  _isWorkspaceAccountNumberRevealed = false;
  if (window.Router) Router.setParams([accountId], ["a-finance-accounts", "a-finance-banking"]);

  const paneAccounts = document.getElementById("financeSubPaneAccounts");
  const paneStatements = document.getElementById("financeSubPaneStatements");
  const paneCheques = document.getElementById("financeSubPaneCheques");
  const paneTransfers = document.getElementById("financeSubPaneTransfers");
  const paneCategories = document.getElementById("financeSubPaneCategories");
  const panePaymentTypes = document.getElementById("financeSubPanePaymentTypes");
  const paneLedger = document.getElementById("financeSubPaneLedger");
  const paneWorkspace = document.getElementById("financeSubPaneWorkspace");
  const subNav = document.getElementById("financeAccountsHead");

  if (paneAccounts) paneAccounts.style.display = "none";
  if (paneStatements) paneStatements.style.display = "none";
  if (paneCheques) paneCheques.style.display = "none";
  if (paneTransfers) paneTransfers.style.display = "none";
  if (paneCategories) paneCategories.style.display = "none";
  if (panePaymentTypes) panePaymentTypes.style.display = "none";
  if (paneLedger) paneLedger.style.display = "none";
  if (subNav) subNav.style.display = "none";
  if (paneWorkspace) paneWorkspace.style.display = "block";

  try {
    _isWorkspaceAccountNumberRevealed = false;
    const acc = await FinanceApi.getAccount(accountId, { reveal: false });
    if (_activeWorkspaceAccountId !== accountId) return; // a later workspace was opened meanwhile
    _activeWorkspaceAccount = acc;
    renderWorkspaceHeader(acc);
    populateWorkspaceSettings(acc);
    switchWorkspaceTab(initialTab);
  } catch (err) {
    console.error("Failed to open account workspace:", err);
    toast("Failed to load account workspace: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  }
}

function closeAccountWorkspace() {
  if (window.Router) Router.setParams([], ["a-finance-accounts", "a-finance-banking"]);
  _activeWorkspaceAccountId = null;
  _activeWorkspaceAccount = null;
  _isWorkspaceAccountNumberRevealed = false;

  const paneWorkspace = document.getElementById("financeSubPaneWorkspace");
  const paneAccounts = document.getElementById("financeSubPaneAccounts");
  const subNav = document.getElementById("financeAccountsHead");

  if (paneWorkspace) paneWorkspace.style.display = "none";
  if (paneAccounts) paneAccounts.style.display = "block";
  if (subNav) subNav.style.display = "";

  loadFinanceAccounts();
}

function renderWorkspaceHeader(acc) {
  if (!acc) return;

  const nameEl = document.getElementById("workspaceAccountName");
  const typeBadge = document.getElementById("workspaceAccountTypeBadge");
  const statusBadge = document.getElementById("workspaceAccountStatusBadge");
  const instEl = document.getElementById("workspaceAccountInstitution");
  const countryEl = document.getElementById("workspaceAccountCountry");
  const idEl = document.getElementById("workspaceAccountIdentifier");
  const revBtn = document.getElementById("btnRevealAccountNumber");

  if (nameEl) nameEl.textContent = acc.account_name;
  if (typeBadge) {
    typeBadge.textContent = (acc.account_type || "bank").toUpperCase();
    typeBadge.className = `badge ${acc.account_type === "cash" ? "badge-info" : "badge-neutral"}`;
  }
  if (statusBadge) {
    statusBadge.innerHTML = `<span class="led-dot"></span> ${acc.is_active ? "Active" : "Inactive"}`;
    statusBadge.className = `status-led-badge ${acc.is_active ? "status-led-active" : "status-led-inactive"}`;
  }
  if (instEl) {
    instEl.innerHTML = `<i class="fa-solid ${acc.account_type ==="cash" ? "fa-wallet" : "fa-building-columns"}"></i> ${acc.bank_name || (acc.account_type === "cash" ? "Cash Custody" : "Bank")}`;
  }
  if (countryEl) {
    countryEl.innerHTML = `<i class="fa-solid fa-globe"></i> ${acc.country || "Global"}`;
  }
  if (idEl) {
    idEl.textContent = _isWorkspaceAccountNumberRevealed
      ? acc.account_number
      : FinanceFormat.formatMaskedAccountNumber(acc.account_number, acc.account_type === "cash");
  }
  if (revBtn) {
    const canRevealAcc = typeof SessionInfo !== 'undefined' ? SessionInfo.hasPermission('finance.bank_account.reveal') : true;
    revBtn.style.display = canRevealAcc ? '' : 'none';
    revBtn.innerHTML = '<i class="fa-solid fa-eye"></i> Reveal';
  }

  const bookBal = acc.book_balance !== undefined ? acc.book_balance : acc.current_balance;
  const availBal = acc.available_balance !== undefined ? acc.available_balance : acc.current_balance;
  const bankBal = acc.bank_balance !== undefined ? acc.bank_balance : acc.current_balance;
  const recBal = acc.reconciled_balance !== undefined ? acc.reconciled_balance : 0;

  const bookEl = document.getElementById("workspaceBookBalance");
  const bookAsOfEl = document.getElementById("workspaceBookBalanceAsOf");
  const availEl = document.getElementById("workspaceAvailableBalance");
  const availSubEl = document.getElementById("workspaceAvailableBalanceSub");
  const bankEl = document.getElementById("workspaceBankBalance");
  const bankImportEl = document.getElementById("workspaceLastImportStatus");
  const recEl = document.getElementById("workspaceReconciledBalance");
  const recStatusEl = document.getElementById("workspaceLastReconciledStatus");

  if (bookEl) bookEl.innerHTML = FinanceFormat.renderMoneyHtml(bookBal, acc.currency);
  if (bookAsOfEl) bookAsOfEl.textContent = `As of: ${acc.balance_as_of || "Today"}`;

  if (availEl) availEl.innerHTML = FinanceFormat.renderMoneyHtml(availBal, acc.currency);
  if (availSubEl) availSubEl.textContent = (acc.balance_definitions && acc.balance_definitions.available_balance) || "Liquid after uncleared cheques";

  if (bankEl) bankEl.innerHTML = FinanceFormat.renderMoneyHtml(bankBal, acc.currency);
  if (bankImportEl) bankImportEl.textContent = `Last feed: ${acc.last_import_date || "None"}`;

  if (recEl) recEl.innerHTML = FinanceFormat.renderMoneyHtml(recBal, acc.currency);
  if (recStatusEl) recStatusEl.textContent = `Last reconciled: ${acc.last_reconciled_date || "Never"}`;
}

async function revealWorkspaceAccountNumber() {
  if (!_activeWorkspaceAccountId) return;
  const idEl = document.getElementById("workspaceAccountIdentifier");
  const btn = document.getElementById("btnRevealAccountNumber");

  try {
    if (!_isWorkspaceAccountNumberRevealed) {
      const acc = await FinanceApi.getAccount(_activeWorkspaceAccountId, { reveal: true });
      if (idEl) idEl.textContent = acc.account_number;
      if (btn) btn.innerHTML = '<i class="fa-solid fa-eye-slash"></i> Conceal';
      _isWorkspaceAccountNumberRevealed = true;
    } else {
      const acc = await FinanceApi.getAccount(_activeWorkspaceAccountId, { reveal: false });
      if (idEl) idEl.textContent = FinanceFormat.formatMaskedAccountNumber(acc.account_number, acc.account_type === "cash");
      if (btn) btn.innerHTML = '<i class="fa-solid fa-eye"></i> Reveal';
      _isWorkspaceAccountNumberRevealed = false;
    }
  } catch (err) {
    console.error("Reveal error:", err);
    toast(err.message || "Unauthorized to reveal account number", "fa-solid fa-lock");
  }
}

function switchWorkspaceTab(tabName, btn) {
  const tabs = ["activity", "reconcile", "statements", "details"];
  tabs.forEach((t) => {
    const tabBtn = document.getElementById(`tabWs${t.charAt(0).toUpperCase() + t.slice(1)}`);
    if (tabBtn) {
      tabBtn.classList.remove("active");
      tabBtn.setAttribute("aria-selected", "false");
      tabBtn.setAttribute("tabindex", "-1");
    }
    const pane = document.getElementById(`workspacePane${t.charAt(0).toUpperCase() + t.slice(1)}`);
    if (pane) pane.style.display = (t === tabName ? "block" : "none");
  });

  const activeBtn = btn || document.getElementById(`tabWs${tabName.charAt(0).toUpperCase() + tabName.slice(1)}`);
  if (activeBtn) {
    activeBtn.classList.add("active");
    activeBtn.setAttribute("aria-selected", "true");
    activeBtn.setAttribute("tabindex", "0");
  }

  if (tabName === "activity") {
    loadWorkspaceActivity();
  } else if (tabName === "statements") {
    loadWorkspaceStatements();
  } else if (tabName === "reconcile") {
    loadWorkspaceReconcile();
  }
}

function populateWorkspaceSettings(acc) {
  if (!acc) return;
  const nameInput = document.getElementById("wsSettingAccountName");
  const typeSelect = document.getElementById("wsSettingAccountType");
  const countrySelect = document.getElementById("wsSettingCountry");
  const bankInput = document.getElementById("wsSettingBankName");
  const currSelect = document.getElementById("wsSettingCurrency");
  const dateInput = document.getElementById("wsSettingOpeningDate");
  const currLock = document.getElementById("wsSettingCurrencyLockNotice");

  if (nameInput) nameInput.value = acc.account_name || "";
  if (typeSelect) typeSelect.value = acc.account_type || "bank";
  if (countrySelect) countrySelect.value = acc.country || "United States";
  if (bankInput) bankInput.value = acc.bank_name || "";
  if (currSelect) currSelect.value = acc.currency || "USD";
  if (dateInput) dateInput.value = acc.opening_balance_date || "";

  if (acc.has_postings) {
    if (currSelect) currSelect.disabled = true;
    if (currLock) currLock.style.display = "block";
  } else {
    if (currSelect) currSelect.disabled = false;
    if (currLock) currLock.style.display = "none";
  }
}

async function saveWorkspaceAccountSettings() {
  if (!_activeWorkspaceAccountId) return;
  const btn = document.getElementById("btnSaveWsSettings");
  if (btn) btn.disabled = true;

  try {
    const account_name = document.getElementById("wsSettingAccountName").value.trim();
    const account_type = document.getElementById("wsSettingAccountType").value;
    const country = document.getElementById("wsSettingCountry").value;
    const bank_name = document.getElementById("wsSettingBankName").value.trim();
    const currency = document.getElementById("wsSettingCurrency").value;
    const opening_balance_date = document.getElementById("wsSettingOpeningDate").value || null;

    if (!account_name) {
      toast("Account name is required", "fa-solid fa-triangle-exclamation");
      return;
    }

    const payload = {
      account_name,
      account_type,
      country,
      bank_name: bank_name || (account_type === "cash" ? "Cash Account" : null),
      currency,
      opening_balance_date,
    };

    await FinanceApi.updateAccount(_activeWorkspaceAccountId, payload);
    toast("Account settings saved successfully", "fa-solid fa-circle-check");
    await openAccountWorkspace(_activeWorkspaceAccountId, "details");
  } catch (err) {
    console.error("Failed to save account settings:", err);
    toast(err.message || "Failed to save settings", "fa-solid fa-triangle-exclamation");
  } finally {
    if (btn) btn.disabled = false;
  }
}

function workspaceRecordTransaction() {
  if (_activeWorkspaceAccountId) {
    _currentLedgerAccountId = _activeWorkspaceAccountId;
    openAddFinanceTransactionModal();
  }
}

function workspaceTransfer() {
  if (_activeWorkspaceAccountId) {
    openRecordFinanceTransferModal(_activeWorkspaceAccountId);
  } else {
    openRecordFinanceTransferModal();
  }
}

function workspaceImportStatement() {
  if (_activeWorkspaceAccountId) {
    openUploadStatementModal(_activeWorkspaceAccountId);
  } else {
    openUploadStatementModal();
  }
}

async function loadWorkspaceActivity() {
  if (!_activeWorkspaceAccountId) return;
  const bar = document.getElementById("workspaceLedgerLoadingBar");
  if (bar) bar.style.display = "block";

  try {
    await _populateWorkspaceFilterDropdowns();
    const params = {};
    const dateFrom = document.getElementById("workspaceLedgerDateFrom")?.value;
    const dateTo = document.getElementById("workspaceLedgerDateTo")?.value;
    const catId = document.getElementById("workspaceLedgerCategoryFilter")?.value;
    const ptId = document.getElementById("workspaceLedgerPaymentTypeFilter")?.value;

    if (dateFrom) params.date_from = dateFrom;
    if (dateTo) params.date_to = dateTo;
    if (catId) params.category_id = catId;
    if (ptId) params.payment_type_id = ptId;
    if (_workspaceLedgerDirectionFilter && _workspaceLedgerDirectionFilter !== "all") {
      params.direction = _workspaceLedgerDirectionFilter;
    }

    const items = await FinanceApi.getAccountTransactions(_activeWorkspaceAccountId, params);
    FinanceState.ledgerTransactions = items;
    _currentLedgerAccountId = _activeWorkspaceAccountId;
    renderWorkspaceLedger(items);
  } catch (err) {
    console.error("Failed to load workspace ledger activity:", err);
  } finally {
    if (bar) bar.style.display = "none";
  }
}

async function _populateWorkspaceFilterDropdowns() {
  try {
    if (!FinanceState.categories || !FinanceState.categories.length) {
      FinanceState.categories = await FinanceApi.getCategories();
    }
    if (!FinanceState.paymentTypes || !FinanceState.paymentTypes.length) {
      FinanceState.paymentTypes = await FinanceApi.getPaymentTypes();
    }

    const catSel = document.getElementById("workspaceLedgerCategoryFilter");
    if (catSel && catSel.options.length <= 1) {
      catSel.innerHTML = '<option value="">All Categories</option>' +
        (FinanceState.categories || [])
          .map((c) => `<option value="${c.id}">${escapeHtml(c.name)}${c.is_petty ? " (Petty)" : ""}</option>`)
          .join("");
    }

    const ptSel = document.getElementById("workspaceLedgerPaymentTypeFilter");
    if (ptSel && ptSel.options.length <= 1) {
      ptSel.innerHTML = '<option value="">All Payment Types</option>' +
        (FinanceState.paymentTypes || [])
          .map((p) => `<option value="${p.id}">${escapeHtml(p.name)} (${p.code})</option>`)
          .join("");
    }
  } catch (_) {}
}

function filterWorkspaceLedger() {
  loadWorkspaceActivity();
}

function filterWorkspaceLedgerDirection(direction, btn) {
  _workspaceLedgerDirectionFilter = direction;
  document.querySelectorAll("#workspacePaneActivity .fv-pill").forEach((p) => {
    const on = p.dataset.direction === direction;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });
  loadWorkspaceActivity();
}

// One ledger row for the Ledger tab and the account workspace (doc 21 section 6.9):
// direction tile, description with the reference as a link, category dot, payment type, signed amount, balance.
function _ledgerRowHtml(tx, currency) {
  const esc = FinanceUI.esc;
  const isIn = tx.direction === "in";
  const cur = (currency || tx.currency || "USD").toUpperCase();
  const tile = `<span class="fv-tile fv-tile--sm fv-hue-${isIn ? "teal" : "orange"}" aria-hidden="true"><i class="fa-solid ${isIn ? "fa-arrow-down" : "fa-arrow-up"}"></i></span>`;
  const sign = isIn ? "" : "\u2212";
  const isManual = tx.source === "manual";
  const source = isManual ? "" : `<span class="fv-sub" title="System-generated from ${esc(tx.source)}">Posted by ${esc(String(tx.source || "").replace(/_/g, " "))}</span>`;
  // money received without an invoice can carry a product (invoice money is tagged on the invoice)
  const canTag = isIn && !tx.linked_invoice_id && !tx.linked_transfer_id && tx.source !== "transfer" && !String(tx.source || "").endsWith("_reversal");
  const icons = canTag
    ? [{ icon: "fa-tag", label: "Set product", onclick: `openMoneyInProductModal(${tx.id}, ${tx.product_id || null}, ${tx.revenue_source_id || null})` }]
    : [];
  if (isManual) {
    icons.push(
      { icon: "fa-pen", label: "Edit Transaction", onclick: `openEditFinanceTransactionModal(${tx.id})` },
      { icon: "fa-trash", label: "Void / Delete Transaction", className: "fv-icon-btn--danger", onclick: `confirmDeleteFinanceTransaction(${tx.id})` },
    );
  }
  const actions = icons.length ? FinanceUI.rowActions({ icons }) : "";
  return `
        <tr>
          <td data-label="Date">${esc(FinanceUI.formatDate(tx.date))}</td>
          <td data-label="Details"><div class="fv-cell-main">${tile}<div class="fv-cell-main__text"><span class="fv-cell-main__name">${esc(tx.description || tx.reference || "—")}</span>${tx.reference ? `<span class="fv-link">${esc(tx.reference)}</span>` : ""}${source}</div></div></td>
          <td data-label="Category">${FinanceUI.categoryCell(tx.category_name || "Uncategorized")}</td>
          <td data-label="Payment type">${esc(_paymentTypeLabel(tx))}</td>
          <td data-label="Amount" class="cell-money fv-num"><span class="fv-amount__value">${sign}${esc(FinanceUI.plainNumber(tx.amount, cur))}</span></td>
          <td data-label="Balance" class="cell-money fv-num fv-muted">${esc(FinanceUI.plainNumber(tx.running_balance || 0, cur))}</td>
          <td data-label="Actions" class="col-actions">${actions}</td>
        </tr>
      `;
}

function renderWorkspaceLedger(items) {
  const tbody = document.getElementById("workspaceLedgerTableBody");
  const empty = document.getElementById("workspaceLedgerEmpty");
  if (!tbody) return;

  if (!items || items.length === 0) {
    tbody.innerHTML = "";
    if (empty) empty.style.display = "block";
    return;
  }
  if (empty) empty.style.display = "none";

  const acc = _activeWorkspaceAccount;
  tbody.innerHTML = items.map((tx) => _ledgerRowHtml(tx, acc && acc.currency)).join("");
}

async function loadWorkspaceStatements() {
  if (!_activeWorkspaceAccountId) return;
  const tbody = document.getElementById("workspaceStatementsTableBody");
  const empty = document.getElementById("workspaceStatementsEmpty");
  if (!tbody) return;

  try {
    const list = await FinanceApi.listAccountStatements(_activeWorkspaceAccountId);
    if (!list || list.length === 0) {
      tbody.innerHTML = "";
      if (empty) empty.style.display = "block";
      return;
    }
    if (empty) empty.style.display = "none";

    tbody.innerHTML = list
      .map(
        (s) => `
      <tr>
        <td data-label="Period"><strong>${s.period_month || "—"}</strong></td>
        <td data-label="File Name"><i class="fa-regular fa-file-lines" style="color:var(--text3);margin-right:4px;"></i> ${escapeHtml(s.file_name || s.filename || "Statement")}</td>
        <td data-label="Total Lines">${s.lines_count || s.total_lines || 0}</td>
        <td data-label="Matched">${s.matched_lines || s.resolved_lines || 0}</td>
        <td data-label="Status"><span class="badge ${s.status === 'reconciled' ? 'badge-approved' : 'badge-pending'}">${escapeHtml((s.status || 'PENDING').toUpperCase())}</span></td>
        <td data-label="Uploaded At" style="font-size:12px;color:var(--text3);">${s.created_at ? s.created_at.slice(0, 10) : '—'}</td>
        <td data-label="Actions" class="col-actions" style="text-align:center;">
          <button class="btn btn-sm btn-outline" onclick="switchWorkspaceTab('reconcile')">
            <i class="fa-solid fa-scale-balanced"></i> Reconcile
          </button>
        </td>
      </tr>
    `
      )
      .join("");
  } catch (err) {
    console.error("Failed to load workspace statements:", err);
  }
}

async function loadWorkspaceReconcile() {
  if (!_activeWorkspaceAccountId) return;
  const container = document.getElementById("workspaceReconcileContent");
  if (!container) return;

  try {
    const list = await FinanceApi.listAccountStatements(_activeWorkspaceAccountId);
    const pendingStmt = (list || []).find((s) => s.status !== "reconciled");
    if (pendingStmt && typeof openReconciliationForStatement === "function") {
      container.innerHTML = `
        <div style="margin-bottom:14px; padding:12px 16px; background:var(--surface2); border-radius:8px; display:flex; justify-content:space-between; align-items:center;">
          <div>
            <strong>Active Statement Period: ${pendingStmt.period_month}</strong>
            <div style="font-size:12px; color:var(--text3);">${escapeHtml(pendingStmt.file_name || "Bank Statement")} · ${pendingStmt.lines_count || 0} lines</div>
          </div>
          <button class="btn btn-sm btn-fill" onclick="openReconciliationForStatement(${pendingStmt.id})">
            <i class="fa-solid fa-play"></i> Open Matcher
          </button>
        </div>
        <div id="workspaceReconcileRunner"></div>
      `;
    } else {
      container.innerHTML = `
        <div class="empty-state" style="padding:2.5rem 1rem;">
          <i class="fa-solid fa-check-double" style="font-size:2rem; color:var(--success); margin-bottom:10px;"></i>
          <h4>Account In Balance</h4>
          <p style="color:var(--text3); font-size:13px; max-width:480px; margin:0 auto 14px auto;">
            All recent statement lines have been matched with ledger transactions or no pending statements require review.
          </p>
          <button class="btn btn-outline btn-sm" onclick="switchWorkspaceTab('statements')"><i class="fa-solid fa-file-invoice"></i> View Imported Statements</button>
        </div>
      `;
    }
  } catch (err) {
    console.error("Failed to load reconcile view:", err);
  }
}

// ==========================================
// 5.1 Transaction Categories (Phase 0)
// ==========================================
let _currentCategoryStatusFilter = "all";
let _currentCategoryKindFilter = "all";

async function loadFinanceCategories() {
  const bar = document.getElementById("financeCategoriesLoadingBar");
  if (bar) bar.style.display = "block";

  // Hide existing error banners when starting load
  const errBanner = document.getElementById("financeCategoriesError");
  if (errBanner) errBanner.style.display = "none";
  const errBannerAccts = document.getElementById("financeCategoriesErrorAccts");
  if (errBannerAccts) errBannerAccts.style.display = "none";

  try {
    // The whole list is loaded: the status pills, their counts and the kind filter work on the client.
    const items = await FinanceApi.getCategories();
    FinanceState.categories = items;
    FinanceUI.setCategories(items);
    renderFinanceCategories(items);
  } catch (err) {
    console.error("Failed to load categories:", err);
    const errMsg = err.message || String(err);
    toast("Failed to load categories: " + errMsg, "fa-solid fa-triangle-exclamation");

    // Display visible error banner in settings and accounts
    const msgEl = document.getElementById("financeCategoriesErrorMessage");
    if (msgEl) msgEl.textContent = errMsg;
    if (errBanner) errBanner.style.display = "flex";

    const msgElAccts = document.getElementById("financeCategoriesErrorMessageAccts");
    if (msgElAccts) msgElAccts.textContent = errMsg;
    if (errBannerAccts) errBannerAccts.style.display = "flex";

    // Hide empty state and clear table body on error
    const tbody = document.getElementById("financeCategoriesTableBody");
    if (tbody) tbody.innerHTML = "";
    const empty = document.getElementById("financeCategoriesEmpty");
    if (empty) empty.style.display = "none";
  } finally {
    if (bar) bar.style.display = "none";
  }
}

function filterFinanceCategories(filterType, btn) {
  _currentCategoryStatusFilter = filterType;
  renderFinanceCategories(FinanceState.categories || []);
}

function filterFinanceCategoriesByKind(kind) {
  _currentCategoryKindFilter = kind;
  renderFinanceCategories(FinanceState.categories || []);
}

// Payment method shown to people: the type's name, never the raw code (OUTBOUND_TRANS).
function _paymentTypeLabel(tx) {
  const code = tx.payment_type_code || "";
  if (!code) return "—";
  const known = (FinanceState.paymentTypes || []).find((p) => p.code === code);
  if (known && known.name) return known.name;
  if (tx.payment_type_name) return tx.payment_type_name;
  const words = code.replace(/_/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function _categoryKindBadge(kind) {
  switch (kind) {
    case "revenue": return "badge-approved";
    case "cost": return "badge-rejected";
    case "transfer": return "badge-info";
    default: return "badge-pending";
  }
}

function renderFinanceCategories(all) {
  const tbodies = document.querySelectorAll("#financeCategoriesTableBody");
  const empties = document.querySelectorAll("#financeCategoriesEmpty");
  if (!tbodies.length) return;

  const list = all || [];
  // pill counts come from the whole list
  const setText = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  setText("catPillCountAll", list.length);
  setText("catPillCountActive", list.filter((c) => c.is_active).length);
  setText("catPillCountInactive", list.filter((c) => !c.is_active).length);
  setText("catPillCountPetty", list.filter((c) => c.is_petty).length);
  document.querySelectorAll("#financeCategoryStatusPills .fv-pill").forEach((p) => {
    p.classList.toggle("fv-pill--zero", !Number((p.querySelector(".fv-pill__count") || {}).textContent || 0));
    const on = p.dataset.filter === _currentCategoryStatusFilter;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });

  let items = list;
  if (_currentCategoryStatusFilter === "active") items = items.filter((c) => c.is_active);
  else if (_currentCategoryStatusFilter === "inactive") items = items.filter((c) => !c.is_active);
  else if (_currentCategoryStatusFilter === "petty") items = items.filter((c) => c.is_petty);
  if (_currentCategoryKindFilter && _currentCategoryKindFilter !== "all") items = items.filter((c) => c.kind === _currentCategoryKindFilter);

  const footer = document.getElementById("financeCategoriesFooter");
  if (!items || items.length === 0) {
    tbodies.forEach((tb) => (tb.innerHTML = ""));
    empties.forEach((em) => (em.style.display = "block"));
    return;
  }
  empties.forEach((em) => (em.style.display = "none"));

  const esc = FinanceUI.esc;
  const kindText = (kind) => {
    if (kind === "revenue") return `<span class="fv-flow fv-flow--in">Revenue</span>`;
    if (kind === "cost") return `<span class="fv-flow fv-flow--out">Cost</span>`;
    if (kind === "transfer") return `<span>&#x21C4; Transfer</span>`;
    return `<span class="fv-muted">&middot;</span> <span>Other</span>`;
  };

  const rowsHtml = items
    .map(
      (c) => `
    <tr>
      <td><span class="fv-muted">${esc(c.sort_order ?? 0)}</span></td>
      <td><span class="fv-with-dot">${FinanceUI.dot(FinanceUI.hueForCategory(c, FinanceUI._categories))}<strong class="fv-strong-ink">${esc(c.name)}</strong></span></td>
      <td>${kindText(c.kind)}</td>
      <td>${c.is_petty ? "Petty / recurring" : "Standard"}</td>
      <td>${FinanceUI.statusPill(c.is_active ? "active" : "inactive", c.is_active ? "Active" : "Inactive", "", "status-badge-wrap")}</td>
      <td class="col-actions">${FinanceUI.rowActions({
        primary: { label: "Edit", kind: "outline", className: "btn-category-edit", onclick: `openEditFinanceCategoryModal(${c.id})`, attrs: 'title="Edit Category"' },
        icons: [{ icon: c.is_active ? "fa-power-off" : "fa-check", label: c.is_active ? "Deactivate Category" : "Reactivate Category", className: c.is_active ? "fv-icon-btn--danger" : "", onclick: `toggleFinanceCategoryActive(${c.id}, ${c.is_active})` }],
      })}</td>
    </tr>
  `
    )
    .join("");

  tbodies.forEach((tb) => (tb.innerHTML = rowsHtml));
}

// Colour choice: shown only when the API returns a `color` on categories (BE-1, doc 22); hidden otherwise.
function _categoriesHaveColor() {
  return (FinanceState.categories || []).some((c) => c && c.color);
}

function _syncCategoryColorChoice(color) {
  const group = document.getElementById("fFinanceCategoryColorGroup");
  if (!group) return;
  group.style.display = _categoriesHaveColor() ? "" : "none";
  const chosen = color || "";
  group.querySelectorAll("input[name='fFinanceCategoryColor']").forEach((r) => { r.checked = r.value === chosen; });
}

function _selectedCategoryColor() {
  const group = document.getElementById("fFinanceCategoryColorGroup");
  if (!group || group.style.display === "none") return "";
  const r = group.querySelector("input[name='fFinanceCategoryColor']:checked");
  return r ? r.value : "";
}

function openAddFinanceCategoryModal() {
  FinanceForm.clearErrors("financeCategoryModal");
  document.getElementById("financeCategoryModalTitle").textContent = "Add Transaction Category";
  document.getElementById("fFinanceCategoryId").value = "";
  document.getElementById("fFinanceCategoryName").value = "";
  document.getElementById("fFinanceCategoryKind").value = "cost";
  document.getElementById("fFinanceCategorySortOrder").value = "0";
  document.getElementById("fFinanceCategoryIsPetty").checked = false;
  _syncCategoryColorChoice(null);
  openModal("financeCategoryModal");
}

function openEditFinanceCategoryModal(id) {
  FinanceForm.clearErrors("financeCategoryModal");
  const cat = (FinanceState.categories || []).find((c) => c.id === id);
  if (!cat) return;

  document.getElementById("financeCategoryModalTitle").textContent = "Edit Transaction Category";
  document.getElementById("fFinanceCategoryId").value = cat.id;
  document.getElementById("fFinanceCategoryName").value = cat.name;
  document.getElementById("fFinanceCategoryKind").value = cat.kind || "cost";
  document.getElementById("fFinanceCategorySortOrder").value = cat.sort_order ?? 0;
  document.getElementById("fFinanceCategoryIsPetty").checked = Boolean(cat.is_petty);
  _syncCategoryColorChoice(cat.color || null);
  openModal("financeCategoryModal");
}

async function saveFinanceCategory() {
  const idVal = document.getElementById("fFinanceCategoryId").value;
  const name = document.getElementById("fFinanceCategoryName").value.trim();
  const kind = document.getElementById("fFinanceCategoryKind").value;
  const sort_order = parseInt(document.getElementById("fFinanceCategorySortOrder").value, 10) || 0;
  const is_petty = document.getElementById("fFinanceCategoryIsPetty").checked;
  const color = _selectedCategoryColor();

  const isValid = FinanceForm.validateRequiredFields("financeCategoryModal", [
    { id: "fFinanceCategoryName", label: "Category Name" }
  ]);
  if (!isValid) return;

  const saveBtn = document.getElementById("financeCategorySaveBtn");
  if (saveBtn) saveBtn.disabled = true;

  try {
    if (idVal) {
      await FinanceApi.updateCategory(Number(idVal), { name, kind, sort_order, is_petty, ...(color ? { color } : {}) });
      toast("Category updated successfully", "fa-solid fa-circle-check");
    } else {
      await FinanceApi.createCategory({ name, kind, sort_order, is_petty, is_active: true, ...(color ? { color } : {}) });
      toast("Category created successfully", "fa-solid fa-circle-check");
    }
    closeModal("financeCategoryModal");
    await loadFinanceCategories();
  } catch (err) {
    toast(err.message || "Failed to save category", "fa-solid fa-triangle-exclamation");
  } finally {
    if (saveBtn) saveBtn.disabled = false;
  }
}

async function toggleFinanceCategoryActive(id, currentActive) {
  const cat = (FinanceState.categories || []).find((c) => c.id === parseInt(id, 10));
  const action = currentActive ? "deactivate" : "reactivate";

  const result = await FinanceCommand.confirmAction({
    title: `${currentActive ? "Deactivate" : "Reactivate"} Category`,
    summary: cat ? `<strong>${escapeHtml(cat.name)}</strong> (${cat.kind})` : `Category #${id}`,
    consequence: currentActive
      ? "Deactivating this category will hide it from new transaction forms. Deactivated categories remain on historical records."
      : "Reactivating will make this category available again for new transactions.",
    actionLabel: currentActive ? "Deactivate Category" : "Reactivate Category",
    actionClass: currentActive ? "btn btn-danger" : "btn btn-fill",
    requireReason: false,
    severity: currentActive ? "warning" : "info",
  });
  if (!result.confirmed) return;

  try {
    if (currentActive) {
      await FinanceApi.deleteCategory(id);
      toast("Category deactivated", "fa-solid fa-circle-check");
    } else {
      await FinanceApi.updateCategory(id, { is_active: true });
      toast("Category reactivated", "fa-solid fa-circle-check");
    }
    await loadFinanceCategories();
  } catch (err) {
    toast(err.message || `Failed to ${action} category`, "fa-solid fa-triangle-exclamation");
  }
}

// ==========================================
// 5.2 Payment Types (Phase 0)
// ==========================================
let _currentPaymentTypeStatusFilter = "all";

async function loadFinancePaymentTypes() {
  const bar = document.getElementById("financePaymentTypesLoadingBar");
  if (bar) bar.style.display = "block";

  // Hide existing error banners when starting load
  const errBanner = document.getElementById("financePaymentTypesError");
  if (errBanner) errBanner.style.display = "none";
  const errBannerAccts = document.getElementById("financePaymentTypesErrorAccts");
  if (errBannerAccts) errBannerAccts.style.display = "none";

  try {
    // The whole list is loaded: the status pills and their counts work on the client.
    const items = await FinanceApi.getPaymentTypes();
    FinanceState.paymentTypes = items;
    renderFinancePaymentTypes(items);
  } catch (err) {
    console.error("Failed to load payment types:", err);
    const errMsg = err.message || String(err);
    toast("Failed to load payment types: " + errMsg, "fa-solid fa-triangle-exclamation");

    // Display visible error banner in settings and accounts
    const msgEl = document.getElementById("financePaymentTypesErrorMessage");
    if (msgEl) msgEl.textContent = errMsg;
    if (errBanner) errBanner.style.display = "flex";

    const msgElAccts = document.getElementById("financePaymentTypesErrorMessageAccts");
    if (msgElAccts) msgElAccts.textContent = errMsg;
    if (errBannerAccts) errBannerAccts.style.display = "flex";

    // Hide empty state and clear table body on error
    const tbodies = document.querySelectorAll("#financePaymentTypesTableBody");
    tbodies.forEach((tb) => (tb.innerHTML = ""));
    const empties = document.querySelectorAll("#financePaymentTypesEmpty");
    empties.forEach((em) => (em.style.display = "none"));
  } finally {
    if (bar) bar.style.display = "none";
  }
}

function filterFinancePaymentTypes(filterType, btn) {
  _currentPaymentTypeStatusFilter = filterType;
  renderFinancePaymentTypes(FinanceState.paymentTypes || []);
}

function renderFinancePaymentTypes(all) {
  const tbodies = document.querySelectorAll("#financePaymentTypesTableBody");
  const empties = document.querySelectorAll("#financePaymentTypesEmpty");
  if (!tbodies.length) return;

  const list = all || [];
  const setText = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  setText("ptPillCountAll", list.length);
  setText("ptPillCountActive", list.filter((p) => p.is_active).length);
  setText("ptPillCountInactive", list.filter((p) => !p.is_active).length);
  document.querySelectorAll("#financePaymentTypeStatusPills .fv-pill").forEach((p) => {
    p.classList.toggle("fv-pill--zero", !Number((p.querySelector(".fv-pill__count") || {}).textContent || 0));
    const on = p.dataset.filter === _currentPaymentTypeStatusFilter;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });

  let items = list;
  if (_currentPaymentTypeStatusFilter === "active") items = items.filter((p) => p.is_active);
  else if (_currentPaymentTypeStatusFilter === "inactive") items = items.filter((p) => !p.is_active);

  if (!items || items.length === 0) {
    tbodies.forEach((tb) => (tb.innerHTML = ""));
    empties.forEach((em) => (em.style.display = "block"));
    return;
  }
  empties.forEach((em) => (em.style.display = "none"));

  const esc = FinanceUI.esc;
  const rowsHtml = items
    .map(
      (pt) => `
    <tr>
      <td><strong class="fv-strong-ink">${esc(pt.name)}</strong></td>
      <td><span class="fv-muted">${esc(pt.code)}</span></td>
      <td>${pt.requires_cheque_number ? "Cheque #" : `<span class="fv-muted">No</span>`}</td>
      <td>${pt.requires_bank_fee_flag ? "Bank fee" : `<span class="fv-muted">No</span>`}</td>
      <td>${FinanceUI.statusPill(pt.is_active ? "active" : "inactive", pt.is_active ? "Active" : "Inactive", "", "status-badge-wrap")}</td>
      <td class="col-actions">${FinanceUI.rowActions({
        primary: { label: "Edit", kind: "outline", className: "btn-paytype-edit", onclick: `openEditFinancePaymentTypeModal(${pt.id})`, attrs: 'title="Edit Payment Type"' },
        icons: [{ icon: pt.is_active ? "fa-power-off" : "fa-check", label: pt.is_active ? "Deactivate Payment Type" : "Reactivate Payment Type", className: pt.is_active ? "fv-icon-btn--danger" : "", onclick: `toggleFinancePaymentTypeActive(${pt.id}, ${pt.is_active})` }],
      })}</td>
    </tr>
  `
    )
    .join("");

  tbodies.forEach((tb) => (tb.innerHTML = rowsHtml));
}


function openAddFinancePaymentTypeModal() {
  FinanceForm.clearErrors("financePaymentTypeModal");
  document.getElementById("financePaymentTypeModalTitle").textContent = "Add Payment Type";
  document.getElementById("fFinancePaymentTypeId").value = "";
  document.getElementById("fFinancePaymentTypeName").value = "";
  document.getElementById("fFinancePaymentTypeCode").value = "";
  document.getElementById("fFinancePaymentTypeCode").disabled = false;
  document.getElementById("fFinancePaymentTypeReqCheque").checked = false;
  document.getElementById("fFinancePaymentTypeReqBankFee").checked = false;
  openModal("financePaymentTypeModal");
}

function openEditFinancePaymentTypeModal(id) {
  FinanceForm.clearErrors("financePaymentTypeModal");
  const pt = (FinanceState.paymentTypes || []).find((p) => p.id === id);
  if (!pt) return;

  document.getElementById("financePaymentTypeModalTitle").textContent = "Edit Payment Type";
  document.getElementById("fFinancePaymentTypeId").value = pt.id;
  document.getElementById("fFinancePaymentTypeName").value = pt.name;
  document.getElementById("fFinancePaymentTypeCode").value = pt.code;
  document.getElementById("fFinancePaymentTypeReqCheque").checked = Boolean(pt.requires_cheque_number);
  document.getElementById("fFinancePaymentTypeReqBankFee").checked = Boolean(pt.requires_bank_fee_flag);
  openModal("financePaymentTypeModal");
}

async function saveFinancePaymentType() {
  const idVal = document.getElementById("fFinancePaymentTypeId").value;
  const name = document.getElementById("fFinancePaymentTypeName").value.trim();
  const code = document.getElementById("fFinancePaymentTypeCode").value.trim().toUpperCase();
  const requires_cheque_number = document.getElementById("fFinancePaymentTypeReqCheque").checked;
  const requires_bank_fee_flag = document.getElementById("fFinancePaymentTypeReqBankFee").checked;

  const isValid = FinanceForm.validateRequiredFields("financePaymentTypeModal", [
    { id: "fFinancePaymentTypeName", label: "Payment Type Name" },
    { id: "fFinancePaymentTypeCode", label: "Payment Type Code" }
  ]);
  if (!isValid) return;

  const saveBtn = document.getElementById("financePaymentTypeSaveBtn");
  if (saveBtn) saveBtn.disabled = true;

  try {
    if (idVal) {
      await FinanceApi.updatePaymentType(Number(idVal), { name, code, requires_cheque_number, requires_bank_fee_flag });
      toast("Payment type updated successfully", "fa-solid fa-circle-check");
    } else {
      await FinanceApi.createPaymentType({ name, code, requires_cheque_number, requires_bank_fee_flag, is_active: true });
      toast("Payment type created successfully", "fa-solid fa-circle-check");
    }
    closeModal("financePaymentTypeModal");
    await loadFinancePaymentTypes();
  } catch (err) {
    toast(err.message || "Failed to save payment type", "fa-solid fa-triangle-exclamation");
  } finally {
    if (saveBtn) saveBtn.disabled = false;
  }
}

async function toggleFinancePaymentTypeActive(id, currentActive) {
  const pt = (FinanceState.paymentTypes || []).find((p) => p.id === parseInt(id, 10));
  const action = currentActive ? "deactivate" : "reactivate";

  const result = await FinanceCommand.confirmAction({
    title: `${currentActive ? "Deactivate" : "Reactivate"} Payment Type`,
    summary: pt ? `<strong>${escapeHtml(pt.name)}</strong> (${pt.code})` : `Payment Type #${id}`,
    consequence: currentActive
      ? "Deactivating this payment type will hide it from new transaction forms. Historical records are preserved."
      : "Reactivating will restore this payment type to active form dropdowns.",
    actionLabel: currentActive ? "Deactivate Payment Type" : "Reactivate Payment Type",
    actionClass: currentActive ? "btn btn-danger" : "btn btn-fill",
    requireReason: false,
    severity: currentActive ? "warning" : "info",
  });
  if (!result.confirmed) return;

  try {
    if (currentActive) {
      await FinanceApi.deletePaymentType(id);
      toast("Payment type deactivated", "fa-solid fa-circle-check");
    } else {
      await FinanceApi.updatePaymentType(id, { is_active: true });
      toast("Payment type reactivated", "fa-solid fa-circle-check");
    }
    await loadFinancePaymentTypes();
  } catch (err) {
    toast(err.message || `Failed to ${action} payment type`, "fa-solid fa-triangle-exclamation");
  }
}

// ==========================================
// 5.3 Continuous Ledger & Petty Spend (Phase 2)
// ==========================================
let _currentLedgerAccountId = null;
let _currentLedgerDirectionFilter = "all";
let _isPettyLedgerOnly = false;

function _ledgerPeriodRange(period) {
  const now = new Date();
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  if (period === "this_month") return [iso(new Date(now.getFullYear(), now.getMonth(), 1)), iso(new Date(now.getFullYear(), now.getMonth() + 1, 0))];
  if (period === "last_month") return [iso(new Date(now.getFullYear(), now.getMonth() - 1, 1)), iso(new Date(now.getFullYear(), now.getMonth(), 0))];
  return ["", ""];
}

function _ledgerPeriodLabel() {
  const sel = document.getElementById("financeLedgerPeriod");
  const v = sel ? sel.value : "all";
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const now = new Date();
  if (v === "this_month") return `${months[now.getMonth()]} ${now.getFullYear()}`;
  if (v === "last_month") { const d = new Date(now.getFullYear(), now.getMonth() - 1, 1); return `${months[d.getMonth()]} ${d.getFullYear()}`; }
  if (v === "custom") return "custom range";
  return "All time";
}

function onLedgerPeriodChange(period) {
  const custom = document.getElementById("financeLedgerCustomRange");
  const from = document.getElementById("financeLedgerDateFrom");
  const to = document.getElementById("financeLedgerDateTo");
  if (custom) custom.style.display = period === "custom" ? "" : "none";
  if (period !== "custom") {
    const [f, e] = _ledgerPeriodRange(period);
    if (from) from.value = f;
    if (to) to.value = e;
  }
  loadAccountTransactions();
}

function onLedgerAccountSelectChange(value) {
  const id = parseInt(value, 10);
  if (id) viewAccountLedger(id);
}

function _populateLedgerAccountSelect(selectedId) {
  const sel = document.getElementById("financeLedgerAccountSelect");
  if (!sel) return;
  sel.innerHTML = (FinanceState.accounts || [])
    .map((a) => `<option value="${a.id}">${FinanceUI.esc(a.account_name)} &middot; ${FinanceUI.esc(FinanceFormat.formatMaskedAccountNumber(a.account_number, a.account_type === "cash").replace(/^•+\s*/, "••"))}</option>`)
    .join("");
  if (selectedId) sel.value = String(selectedId);
}

async function viewAccountLedger(accountId) {
  _currentLedgerAccountId = accountId;
  _currentLedgerDirectionFilter = "all";
  _isPettyLedgerOnly = false;

  const paneAccounts = document.getElementById("financeSubPaneAccounts");
  const paneCategories = document.getElementById("financeSubPaneCategories");
  const panePaymentTypes = document.getElementById("financeSubPanePaymentTypes");
  const paneLedger = document.getElementById("financeSubPaneLedger");

  if (paneAccounts) paneAccounts.style.display = "none";
  if (paneCategories) paneCategories.style.display = "none";
  if (panePaymentTypes) panePaymentTypes.style.display = "none";
  if (paneLedger) paneLedger.style.display = "block";

  if (!FinanceState.accounts || !FinanceState.accounts.length) {
    try { FinanceState.accounts = await FinanceApi.getAccounts(); } catch (_) { /* header stays generic */ }
  }
  _populateLedgerAccountSelect(accountId);

  // Populate account header details
  const acc = (FinanceState.accounts || []).find((a) => a.id === accountId);
  if (acc) {
    const nameEl = document.getElementById("financeLedgerAccountName");
    const metaEl = document.getElementById("financeLedgerAccountMeta");
    if (nameEl) nameEl.textContent = `${acc.account_name} — Ledger`;
    if (metaEl) metaEl.textContent = `${acc.bank_name || "Cash custody"} · ${acc.currency}`;
  }

  // Populate categories and payment types dropdowns in filter
  await _populateLedgerFilterDropdowns();

  // Reset filter inputs
  const dateFrom = document.getElementById("financeLedgerDateFrom");
  const dateTo = document.getElementById("financeLedgerDateTo");
  const catFilter = document.getElementById("financeLedgerCategoryFilter");
  const ptFilter = document.getElementById("financeLedgerPaymentTypeFilter");
  const period = document.getElementById("financeLedgerPeriod");
  const custom = document.getElementById("financeLedgerCustomRange");
  if (dateFrom) dateFrom.value = "";
  if (dateTo) dateTo.value = "";
  if (catFilter) catFilter.value = "";
  if (ptFilter) ptFilter.value = "";
  if (period) period.value = "all";
  if (custom) custom.style.display = "none";

  document.querySelectorAll("#financeLedgerDirectionPills .fv-pill").forEach((p) => {
    const on = p.dataset.direction === "all";
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });

  const pettyBtn = document.getElementById("btnTogglePettyLedger");
  if (pettyBtn) pettyBtn.checked = false;

  await loadAccountTransactions();
}

function closeAccountLedger() {
  _currentLedgerAccountId = null;
  const paneLedger = document.getElementById("financeSubPaneLedger");
  const paneAccounts = document.getElementById("financeSubPaneAccounts");
  if (paneLedger) paneLedger.style.display = "none";
  if (paneAccounts) paneAccounts.style.display = "block";
  switchFinanceAccountsSubTab("accounts");
}

async function _populateLedgerFilterDropdowns() {
  try {
    if (!FinanceState.categories || !FinanceState.categories.length) {
      FinanceState.categories = await FinanceApi.getCategories();
    }
    if (!FinanceState.paymentTypes || !FinanceState.paymentTypes.length) {
      FinanceState.paymentTypes = await FinanceApi.getPaymentTypes();
    }

    const catSel = document.getElementById("financeLedgerCategoryFilter");
    if (catSel) {
      catSel.innerHTML = '<option value="">All Categories</option>' +
        (FinanceState.categories || [])
          .map((c) => `<option value="${c.id}">${escapeHtml(c.name)}${c.is_petty ? " (Petty)" : ""}</option>`)
          .join("");
    }

    const ptSel = document.getElementById("financeLedgerPaymentTypeFilter");
    if (ptSel) {
      ptSel.innerHTML = '<option value="">All Payment Types</option>' +
        (FinanceState.paymentTypes || [])
          .map((p) => `<option value="${p.id}">${escapeHtml(p.name)} (${p.code})</option>`)
          .join("");
    }
  } catch (_) {}
}

async function loadAccountTransactions() {
  if (!_currentLedgerAccountId) return;

  const bar = document.getElementById("financeLedgerLoadingBar");
  if (bar) bar.style.display = "block";

  try {
    const params = {};
    const dateFrom = document.getElementById("financeLedgerDateFrom")?.value;
    const dateTo = document.getElementById("financeLedgerDateTo")?.value;
    const catId = document.getElementById("financeLedgerCategoryFilter")?.value;
    const ptId = document.getElementById("financeLedgerPaymentTypeFilter")?.value;

    if (dateFrom) params.date_from = dateFrom;
    if (dateTo) params.date_to = dateTo;
    if (catId) params.category_id = catId;
    if (ptId) params.payment_type_id = ptId;
    if (_isPettyLedgerOnly) {
      params.is_petty = true;
    }

    // The direction pills filter on the client so the In and Out cards and counts always cover the period.
    const all = (await FinanceApi.getAccountTransactions(_currentLedgerAccountId, params)) || [];
    const shown = _currentLedgerDirectionFilter === "all" ? all : all.filter((tx) => tx.direction === _currentLedgerDirectionFilter);
    FinanceState.ledgerTransactions = shown;
    renderAccountTransactions(shown, all);

    // If petty rollup active, load petty summary banner
    const banner = document.getElementById("financeLedgerPettyBanner");
    if (_isPettyLedgerOnly) {
      const summary = await FinanceApi.getAccountPettySummary(_currentLedgerAccountId, {
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      if (banner) banner.style.display = "block";
      const totalOutEl = document.getElementById("financeLedgerPettyTotalOut");
      const countEl = document.getElementById("financeLedgerPettyCount");
      const breakdownEl = document.getElementById("financeLedgerPettyBreakdown");

      const acc = (FinanceState.accounts || []).find((a) => a.id === _currentLedgerAccountId);
      const cur = (acc && acc.currency) || "USD";

      if (totalOutEl) totalOutEl.innerHTML = FinanceUI.moneyHtml(summary.total_out || 0, cur);
      if (countEl) countEl.textContent = summary.transactions ? summary.transactions.length : 0;
      if (breakdownEl) {
        const parts = (summary.by_category || []).map((b) => `${b.category_name}: ${FinanceFormat.formatMoney(b.total_out, cur)} (${b.count})`);
        breakdownEl.textContent = parts.length ? parts.join("  |  ") : "No recurring expenses in selected period.";
      }
    } else {
      if (banner) banner.style.display = "none";
    }

    // Balance card from the account's fresh state
    const acc = (FinanceState.accounts || []).find((a) => a.id === _currentLedgerAccountId);
    if (acc) {
      const balEl = document.getElementById("financeLedgerCurrentBalance");
      if (balEl) balEl.innerHTML = FinanceUI.moneyHtml(acc.current_balance || 0, acc.currency);
    }
  } catch (err) {
    console.error("Failed to load transactions:", err);
    toast("Failed to load transactions: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  } finally {
    if (bar) bar.style.display = "none";
  }
}

function filterAccountLedger() {
  loadAccountTransactions();
}

function filterAccountLedgerDirection(direction, btn) {
  _currentLedgerDirectionFilter = direction;
  document.querySelectorAll("#financeLedgerDirectionPills .fv-pill").forEach((p) => {
    const on = p.dataset.direction === direction;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });
  loadAccountTransactions();
}

function togglePettyLedgerView() {
  const box = document.getElementById("btnTogglePettyLedger");
  _isPettyLedgerOnly = box && box.type === "checkbox" ? box.checked : !_isPettyLedgerOnly;
  loadAccountTransactions();
}

function renderAccountTransactions(items, all) {
  const tbody = document.getElementById("financeLedgerTableBody");
  const empty = document.getElementById("financeLedgerEmpty");
  const footer = document.getElementById("financeLedgerFooter");
  if (!tbody) return;

  const acc = (FinanceState.accounts || []).find((a) => a.id === _currentLedgerAccountId);
  const cur = ((acc && acc.currency) || "USD").toUpperCase();
  const pool = all || items || [];

  // cards and pill counts cover the period (before the direction pills)
  const ins = pool.filter((tx) => tx.direction === "in");
  const outs = pool.filter((tx) => tx.direction !== "in");
  const sum = (list) => list.reduce((n, tx) => n + Number(tx.amount || 0), 0);
  const setHtml = (id, v) => { const el = document.getElementById(id); if (el) el.innerHTML = v; };
  const setText = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  const label = _ledgerPeriodLabel();
  setText("financeLedgerInLabel", `In \u00b7 ${label}`);
  setText("financeLedgerOutLabel", `Out \u00b7 ${label}`);
  setHtml("financeLedgerTotalIn", FinanceUI.moneyHtml(sum(ins), cur));
  setHtml("financeLedgerTotalOut", FinanceUI.moneyHtml(sum(outs), cur));
  setText("financeLedgerInCount", `${ins.length} ${ins.length === 1 ? "transaction" : "transactions"}`);
  setText("financeLedgerOutCount", `${outs.length} ${outs.length === 1 ? "transaction" : "transactions"}`);
  setText("ledgerPillCountAll", pool.length);
  setText("ledgerPillCountIn", ins.length);
  setText("ledgerPillCountOut", outs.length);
  document.querySelectorAll("#financeLedgerDirectionPills .fv-pill").forEach((p) => {
    p.classList.toggle("fv-pill--zero", !Number((p.querySelector(".fv-pill__count") || {}).textContent || 0));
  });

  if (!items || items.length === 0) {
    tbody.innerHTML = "";
    if (empty) empty.style.display = "block";
    if (footer) footer.style.display = "none";
    return;
  }
  if (empty) empty.style.display = "none";
  if (footer) {
    footer.style.display = "";
    footer.innerHTML = `<span>Showing <b>1&ndash;${items.length}</b> of <b>${items.length}</b> ${items.length === 1 ? "transaction" : "transactions"} &middot; amounts in ${FinanceUI.esc(cur)}</span>`;
  }

  tbody.innerHTML = items.map((tx) => _ledgerRowHtml(tx, cur)).join("");
}

async function _populateTransactionModalDropdowns() {
  try {
    if (!FinanceState.categories || !FinanceState.categories.length) {
      FinanceState.categories = await FinanceApi.getCategories();
    }
    if (!FinanceState.paymentTypes || !FinanceState.paymentTypes.length) {
      FinanceState.paymentTypes = await FinanceApi.getPaymentTypes();
    }

    const catSel = document.getElementById("fFinanceTxCategory");
    if (catSel) {
      catSel.innerHTML = '<option value="">— Select Category —</option>' +
        (FinanceState.categories || [])
          .filter((c) => c.is_active)
          .map((c) => `<option value="${c.id}">${escapeHtml(c.name)}${c.is_petty ? " [Petty]" : ""}</option>`)
          .join("");
    }

    const ptSel = document.getElementById("fFinanceTxPaymentType");
    if (ptSel) {
      ptSel.innerHTML = '<option value="">— Select Payment Type —</option>' +
        (FinanceState.paymentTypes || [])
          .filter((p) => p.is_active)
          .map((p) => `<option value="${p.id}">${escapeHtml(p.name)} (${p.code})</option>`)
          .join("");
    }

    // If modal is currently in bank_fee mode, apply auto-select
    const activeEntryType = document.getElementById("fFinanceTxEntryType")?.value;
    if (activeEntryType === "bank_fee") {
      if (catSel && FinanceState.categories) {
        const feeCat = FinanceState.categories.find((c) =>
          c.name.toLowerCase().includes("bank fee") || c.name.toLowerCase().includes("bank charge")
        );
        if (feeCat) catSel.value = feeCat.id;
      }
      if (ptSel && FinanceState.paymentTypes) {
        const feePt = FinanceState.paymentTypes.find((p) => p.requires_bank_fee_flag === true);
        if (feePt) ptSel.value = feePt.id;
      }
    }

    // Populate Vendors
    try {
      if (!FinanceState.vendors || !FinanceState.vendors.length) {
        FinanceState.vendors = await FinanceApi.getVendors();
      }
      const vendorSel = document.getElementById("fFinanceTxVendorId");
      if (vendorSel) {
        vendorSel.innerHTML = '<option value="">— Select Vendor —</option>' +
          (FinanceState.vendors || [])
            .filter((v) => v.is_active !== false)
            .map((v) => `<option value="${v.id}">${escapeHtml(v.name)}</option>`)
            .join("");
      }
    } catch (_) {}

    // Populate Employees
    try {
      if (!window.employees || !window.employees.length) {
        if (window.Api && window.Api.getEmployees) {
          window.employees = await Api.getEmployees();
        }
      }
      const empSel = document.getElementById("fFinanceTxEmployeeId");
      if (empSel) {
        const emps = window.employees || [];
        empSel.innerHTML = '<option value="">— Select Employee (or enter name below) —</option>' +
          emps.map((e) => `<option value="${e.id}">${e.name || e.full_name || 'Employee #' + e.id} (${escapeHtml(e.dept || e.department || 'Staff')})</option>`).join("");
      }
    } catch (_) {}

    // Populate Customers
    try {
      if (!FinanceState.customers || !FinanceState.customers.length) {
        FinanceState.customers = await FinanceApi.getCustomers();
      }
      const custSel = document.getElementById("fFinanceTxCustomerId");
      if (custSel) {
        custSel.innerHTML = '<option value="">— Select Customer (or enter name below) —</option>' +
          (FinanceState.customers || [])
            .filter((c) => c.is_active !== false)
            .map((c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`)
            .join("");
      }
    } catch (_) {}
  } catch (_) {}
}

let _lastDuplicateCandidate = null;
let _duplicateWarningDismissed = false;
let _dupSettlementCheckTimer = null;
let _currentOpenBills = [];
let _currentOpenInvoices = [];

// The "Paid to" pills drive the existing payee-type select (same ID and change handler).
function setTxPayeeType(value) {
  const sel = document.getElementById("fFinanceTxPayeeType");
  if (!sel) return;
  sel.value = value;
  onTxPayeeTypeChanged();
}

function _syncTxPayeePills() {
  const sel = document.getElementById("fFinanceTxPayeeType");
  document.querySelectorAll("#fFinanceTxPayeePills .fv-pill").forEach((p) => {
    p.setAttribute("aria-pressed", sel && p.dataset.payee === sel.value ? "true" : "false");
  });
}

function onTxPayeeTypeChanged() {
  _syncTxPayeePills();
  const payeeType = document.getElementById("fFinanceTxPayeeType")?.value || "none";
  const vendorGroup = document.getElementById("fFinanceTxVendorGroup");
  const empGroup = document.getElementById("fFinanceTxEmployeeGroup");
  const custGroup = document.getElementById("fFinanceTxCustomerGroup");
  const linkedBillGroup = document.getElementById("fFinanceTxLinkedBillGroup");
  const linkedInvoiceGroup = document.getElementById("fFinanceTxLinkedInvoiceGroup");
  const cpGroup = document.getElementById("fFinanceTxCounterpartyGroup");
  const cpLabel = document.getElementById("fFinanceTxCounterpartyLabel");
  const cpInput = document.getElementById("fFinanceTxCounterparty");

  if (vendorGroup) vendorGroup.style.display = payeeType === "vendor" ? "block" : "none";
  const billHint = document.getElementById("fFinanceTxVendorBillHint");
  if (billHint) billHint.style.display = payeeType === "vendor" && (document.getElementById("fFinanceTxDirection")?.value || "out") === "out" ? "block" : "none";
  if (empGroup) empGroup.style.display = payeeType === "employee" ? "block" : "none";
  if (custGroup) custGroup.style.display = payeeType === "customer" ? "block" : "none";

  if (payeeType !== "vendor") {
    if (linkedBillGroup) linkedBillGroup.style.display = "none";
    const billSel = document.getElementById("fFinanceTxLinkedBillId");
    if (billSel) billSel.value = "";
  }
  if (payeeType !== "customer") {
    if (linkedInvoiceGroup) linkedInvoiceGroup.style.display = "none";
    const invSel = document.getElementById("fFinanceTxLinkedInvoiceId");
    if (invSel) invSel.value = "";
  }

  if (payeeType === "vendor") {
    if (cpLabel) cpLabel.textContent = "Vendor Name / Memo";
    if (cpInput) cpInput.placeholder = "Vendor name (auto-filled or custom)";
    onTxVendorSelected();
  } else if (payeeType === "customer") {
    if (cpLabel) cpLabel.textContent = "Customer Name / Memo";
    if (cpInput) cpInput.placeholder = "Customer name (auto-filled or free-text)";
    onTxCustomerSelected();
  } else if (payeeType === "employee") {
    if (cpLabel) cpLabel.textContent = "Employee Name / Memo";
    if (cpInput) cpInput.placeholder = "Employee name (auto-filled or free-text)";
  } else {
    if (cpLabel) cpLabel.textContent = "Payee / Vendor";
    if (cpInput) cpInput.placeholder = "e.g. Acme Supplies, John Doe";
  }
  updateTransactionPreview();
  checkTransactionDuplicateSettlement();
}

async function onTxVendorSelected() {
  const vendorId = parseInt(document.getElementById("fFinanceTxVendorId")?.value, 10);
  const linkedBillGroup = document.getElementById("fFinanceTxLinkedBillGroup");
  const billSel = document.getElementById("fFinanceTxLinkedBillId");

  if (vendorId && FinanceState.vendors) {
    const v = FinanceState.vendors.find((item) => item.id === vendorId);
    if (v) {
      const cpInput = document.getElementById("fFinanceTxCounterparty");
      if (cpInput) cpInput.value = v.name;
    }
  }

  if (vendorId) {
    try {
      const bills = await FinanceApi.getBills({ vendor_id: vendorId, queue: "all" });
      const openBills = (bills || []).filter((b) => ["approved", "scheduled", "partially_paid"].includes(b.status));
      _currentOpenBills = openBills;

      if (billSel) {
        if (openBills.length > 0) {
          billSel.innerHTML = '<option value="">No specific bill (general vendor disbursement)</option>' +
            openBills.map((b) => {
              const remaining = Math.max(0, (b.total || 0) - (b.amount_paid || 0));
              return `<option value="${b.id}">${escapeHtml(b.bill_number)} · ${b.currency} ${remaining.toFixed(2)} remaining (Due: ${b.due_date || 'N/A'})</option>`;
            }).join("");
          if (linkedBillGroup) linkedBillGroup.style.display = "block";
        } else {
          billSel.innerHTML = '<option value="">No open bills for this vendor</option>';
          if (linkedBillGroup) linkedBillGroup.style.display = "none";
        }
      }
    } catch (e) {
      console.error("Error fetching vendor bills:", e);
      if (linkedBillGroup) linkedBillGroup.style.display = "none";
    }
  } else {
    _currentOpenBills = [];
    if (billSel) billSel.innerHTML = '<option value="">No specific bill (general vendor disbursement)</option>';
    if (linkedBillGroup) linkedBillGroup.style.display = "none";
  }

  updateTransactionPreview();
  checkTransactionDuplicateSettlement();
}

function onTxLinkedBillSelected() {
  const billId = parseInt(document.getElementById("fFinanceTxLinkedBillId")?.value, 10);
  if (billId && _currentOpenBills && _currentOpenBills.length) {
    const bill = _currentOpenBills.find((b) => b.id === billId);
    if (bill) {
      const remaining = Math.max(0, (bill.total || 0) - (bill.amount_paid || 0));
      const amtInput = document.getElementById("fFinanceTxAmount");
      if (amtInput) amtInput.value = remaining > 0 ? remaining.toFixed(2) : (bill.total || 0).toFixed(2);

      const refInput = document.getElementById("fFinanceTxReference");
      if (refInput && !refInput.value) refInput.value = bill.bill_number;

      const currSel = document.getElementById("fFinanceTxCurrency");
      if (currSel && bill.currency) {
        currSel.value = bill.currency;
        onTxCurrencyChanged();
      }

      dismissDuplicateWarning();
    }
  }
  updateTransactionPreview();
}

async function onTxCustomerSelected() {
  const customerId = parseInt(document.getElementById("fFinanceTxCustomerId")?.value, 10);
  const linkedInvoiceGroup = document.getElementById("fFinanceTxLinkedInvoiceGroup");
  const invSel = document.getElementById("fFinanceTxLinkedInvoiceId");

  if (customerId && FinanceState.customers) {
    const c = FinanceState.customers.find((item) => item.id === customerId);
    if (c) {
      const cpInput = document.getElementById("fFinanceTxCounterparty");
      if (cpInput) cpInput.value = c.name;
    }
  }

  if (customerId) {
    try {
      const invoices = await FinanceApi.getInvoices({ customer_id: customerId, status: "open" });
      const openInvoices = (invoices || []).filter((i) => i.status !== "paid" && i.status !== "void");
      _currentOpenInvoices = openInvoices;

      if (invSel) {
        if (openInvoices.length > 0) {
          invSel.innerHTML = '<option value="">No specific invoice (unallocated customer payment)</option>' +
            openInvoices.map((i) => {
              const bal = i.balance !== undefined ? i.balance : Math.max(0, (i.total || 0) - (i.amount_paid || 0));
              return `<option value="${i.id}">${escapeHtml(i.invoice_number)} · ${i.currency} ${bal.toFixed(2)} remaining (Due: ${i.due_date || 'N/A'})</option>`;
            }).join("");
          if (linkedInvoiceGroup) linkedInvoiceGroup.style.display = "block";
        } else {
          invSel.innerHTML = '<option value="">No open invoices for this customer</option>';
          if (linkedInvoiceGroup) linkedInvoiceGroup.style.display = "none";
        }
      }
    } catch (e) {
      console.error("Error fetching customer invoices:", e);
      if (linkedInvoiceGroup) linkedInvoiceGroup.style.display = "none";
    }
  } else {
    _currentOpenInvoices = [];
    if (invSel) invSel.innerHTML = '<option value="">No specific invoice (unallocated customer payment)</option>';
    if (linkedInvoiceGroup) linkedInvoiceGroup.style.display = "none";
  }

  updateTransactionPreview();
  checkTransactionDuplicateSettlement();
}

function onTxLinkedInvoiceSelected() {
  const invoiceId = parseInt(document.getElementById("fFinanceTxLinkedInvoiceId")?.value, 10);
  if (invoiceId && _currentOpenInvoices && _currentOpenInvoices.length) {
    const inv = _currentOpenInvoices.find((i) => i.id === invoiceId);
    if (inv) {
      const bal = inv.balance !== undefined ? inv.balance : Math.max(0, (inv.total || 0) - (inv.amount_paid || 0));
      const amtInput = document.getElementById("fFinanceTxAmount");
      if (amtInput) amtInput.value = bal > 0 ? bal.toFixed(2) : (inv.total || 0).toFixed(2);

      const refInput = document.getElementById("fFinanceTxReference");
      if (refInput && !refInput.value) refInput.value = inv.invoice_number;

      const currSel = document.getElementById("fFinanceTxCurrency");
      if (currSel && inv.currency) {
        currSel.value = inv.currency;
        onTxCurrencyChanged();
      }

      dismissDuplicateWarning();
    }
  }
  updateTransactionPreview();
}

function onTxEmployeeSelected() {
  const empId = parseInt(document.getElementById("fFinanceTxEmployeeId")?.value, 10);
  const emps = window.employees || [];
  if (empId && emps.length) {
    const e = emps.find((item) => item.id === empId);
    if (e) {
      const cpInput = document.getElementById("fFinanceTxCounterparty");
      if (cpInput) cpInput.value = e.name || e.full_name || "";
    }
  }
  updateTransactionPreview();
}

function checkTransactionDuplicateSettlement() {
  if (_dupSettlementCheckTimer) clearTimeout(_dupSettlementCheckTimer);
  _dupSettlementCheckTimer = setTimeout(async () => {
    if (_duplicateWarningDismissed) return;

    const warnBanner = document.getElementById("fFinanceTxDuplicateWarning");
    const warnText = document.getElementById("fFinanceTxDuplicateWarningText");
    const actionBtn = document.getElementById("fFinanceTxDuplicateActionBtn");

    const entryType = document.getElementById("fFinanceTxEntryType")?.value || "money_out";
    const payeeType = (entryType === "money_out" || entryType === "money_in") ? (document.getElementById("fFinanceTxPayeeType")?.value || "none") : "none";
    const amountVal = parseFloat(document.getElementById("fFinanceTxAmount")?.value || "0");
    const currency = document.getElementById("fFinanceTxCurrency")?.value || "USD";

    // If already linked, don't show warning
    const linkedBill = document.getElementById("fFinanceTxLinkedBillId")?.value;
    const linkedInvoice = document.getElementById("fFinanceTxLinkedInvoiceId")?.value;
    if (linkedBill || linkedInvoice) {
      if (warnBanner) warnBanner.style.display = "none";
      return;
    }

    if (!amountVal || amountVal <= 0) {
      if (warnBanner) warnBanner.style.display = "none";
      return;
    }

    let payeeId = null;
    if (payeeType === "vendor") {
      payeeId = parseInt(document.getElementById("fFinanceTxVendorId")?.value, 10);
    } else if (payeeType === "customer") {
      payeeId = parseInt(document.getElementById("fFinanceTxCustomerId")?.value, 10);
    }

    if (!payeeId) {
      if (warnBanner) warnBanner.style.display = "none";
      return;
    }

    try {
      const check = await FinanceApi.checkDuplicateSettlement({
        payee_type: payeeType,
        payee_id: payeeId,
        amount: amountVal,
        currency: currency,
        direction: entryType === "money_in" ? "in" : "out",
      });

      if (check && check.has_match) {
        _lastDuplicateCandidate = check;
        if (warnText) warnText.textContent = check.message || "Matching open document found.";
        if (actionBtn) actionBtn.textContent = check.match_type === "invoice" ? "Link to Invoice" : "Link to Bill";
        if (warnBanner) warnBanner.style.display = "block";
      } else {
        _lastDuplicateCandidate = null;
        if (warnBanner) warnBanner.style.display = "none";
      }
    } catch (_) {
      if (warnBanner) warnBanner.style.display = "none";
    }
  }, 250);
}

function linkDuplicateCandidate() {
  if (!_lastDuplicateCandidate) return;
  const candidate = _lastDuplicateCandidate;
  if (candidate.match_type === "bill") {
    const billSel = document.getElementById("fFinanceTxLinkedBillId");
    if (billSel) {
      billSel.value = candidate.document_id;
      onTxLinkedBillSelected();
    }
  } else if (candidate.match_type === "invoice") {
    const invSel = document.getElementById("fFinanceTxLinkedInvoiceId");
    if (invSel) {
      invSel.value = candidate.document_id;
      onTxLinkedInvoiceSelected();
    }
  }
  dismissDuplicateWarning();
}

function dismissDuplicateWarning() {
  _duplicateWarningDismissed = true;
  const warnBanner = document.getElementById("fFinanceTxDuplicateWarning");
  if (warnBanner) warnBanner.style.display = "none";
}

let _txPreviewDebounceTimer = null;

function setTransactionEntryType(type, btn) {
  const entryTypeInput = document.getElementById("fFinanceTxEntryType");
  if (entryTypeInput) entryTypeInput.value = type;

  // Update tabs active state
  const typeButtons = document.querySelectorAll("#fFinanceTxTypeSelector button[data-tx-type]");
  typeButtons.forEach((b) => {
    b.classList.toggle("active", b.getAttribute("data-tx-type") === type);
  });

  const counterpartyGroup = document.getElementById("fFinanceTxCounterpartyGroup");
  const counterpartyLabel = document.getElementById("fFinanceTxCounterpartyLabel");
  const counterpartyInput = document.getElementById("fFinanceTxCounterparty");
  const payeeTypeGroup = document.getElementById("fFinanceTxPayeeTypeGroup");
  const payeeTypeSel = document.getElementById("fFinanceTxPayeeType");
  const vendorGroup = document.getElementById("fFinanceTxVendorGroup");
  const empGroup = document.getElementById("fFinanceTxEmployeeGroup");
  const custGroup = document.getElementById("fFinanceTxCustomerGroup");
  const linkedBillGroup = document.getElementById("fFinanceTxLinkedBillGroup");
  const linkedInvoiceGroup = document.getElementById("fFinanceTxLinkedInvoiceGroup");
  const taxGroup = document.getElementById("fFinanceTxTaxGroup");
  const directionGroup = document.getElementById("fFinanceTxDirectionGroup");
  const directionInput = document.getElementById("fFinanceTxDirection");
  const paymentTypeGroup = document.getElementById("fFinanceTxPaymentTypeGroup");
  const reasonGroup = document.getElementById("fFinanceTxReasonGroup");
  const reasonInput = document.getElementById("fFinanceTxReason");
  const catSel = document.getElementById("fFinanceTxCategory");

  const ptSel = document.getElementById("fFinanceTxPaymentType");

  if (type === "money_out") {
    if (payeeTypeGroup) payeeTypeGroup.style.display = "block";
    if (payeeTypeSel && payeeTypeSel.value === "customer") payeeTypeSel.value = "none";
    onTxPayeeTypeChanged();
    if (counterpartyGroup) counterpartyGroup.style.display = "block";
    if (taxGroup) taxGroup.style.display = "block";
    if (directionGroup) directionGroup.style.display = "none";
    if (directionInput) directionInput.value = "out";
    if (paymentTypeGroup) paymentTypeGroup.style.display = "block";
    if (ptSel && FinanceState.paymentTypes) {
      const feePt = FinanceState.paymentTypes.find((p) => p.requires_bank_fee_flag === true);
      if (feePt && ptSel.value === String(feePt.id)) {
        ptSel.value = "";
      }
    }
    if (reasonGroup) reasonGroup.style.display = "none";
    if (reasonInput) reasonInput.required = false;
  } else if (type === "money_in") {
    if (payeeTypeGroup) payeeTypeGroup.style.display = "block";
    if (payeeTypeSel) payeeTypeSel.value = "customer";
    onTxPayeeTypeChanged();
    if (counterpartyGroup) counterpartyGroup.style.display = "block";
    if (counterpartyLabel) counterpartyLabel.textContent = "Customer / Payer";
    if (counterpartyInput) counterpartyInput.placeholder = "e.g. Client Ltd, Customer Name";
    if (taxGroup) taxGroup.style.display = "none";
    if (directionGroup) directionGroup.style.display = "none";
    if (directionInput) directionInput.value = "in";
    if (paymentTypeGroup) paymentTypeGroup.style.display = "block";
    if (ptSel && FinanceState.paymentTypes) {
      const feePt = FinanceState.paymentTypes.find((p) => p.requires_bank_fee_flag === true);
      if (feePt && ptSel.value === String(feePt.id)) {
        ptSel.value = "";
      }
    }
    if (reasonGroup) reasonGroup.style.display = "none";
    if (reasonInput) reasonInput.required = false;
  } else if (type === "bank_fee") {
    if (payeeTypeGroup) payeeTypeGroup.style.display = "none";
    if (vendorGroup) vendorGroup.style.display = "none";
    if (empGroup) empGroup.style.display = "none";
    if (custGroup) custGroup.style.display = "none";
    if (linkedBillGroup) linkedBillGroup.style.display = "none";
    if (linkedInvoiceGroup) linkedInvoiceGroup.style.display = "none";
    if (counterpartyGroup) counterpartyGroup.style.display = "none";
    if (taxGroup) taxGroup.style.display = "none";
    if (directionGroup) directionGroup.style.display = "none";
    if (directionInput) directionInput.value = "out";
    if (paymentTypeGroup) paymentTypeGroup.style.display = "none";
    if (reasonGroup) reasonGroup.style.display = "none";
    if (reasonInput) reasonInput.required = false;
    // Auto-select Bank Fee category if available
    if (catSel && FinanceState.categories) {
      const feeCat = FinanceState.categories.find((c) =>
        c.name.toLowerCase().includes("bank fee") || c.name.toLowerCase().includes("bank charge")
      );
      if (feeCat) catSel.value = feeCat.id;
    }
    // Auto-select Bank Fee payment type if available
    if (ptSel && FinanceState.paymentTypes) {
      const feePt = FinanceState.paymentTypes.find((p) => p.requires_bank_fee_flag === true);
      if (feePt) ptSel.value = feePt.id;
    }
  } else if (type === "adjustment") {
    if (payeeTypeGroup) payeeTypeGroup.style.display = "none";
    if (vendorGroup) vendorGroup.style.display = "none";
    if (empGroup) empGroup.style.display = "none";
    if (custGroup) custGroup.style.display = "none";
    if (linkedBillGroup) linkedBillGroup.style.display = "none";
    if (linkedInvoiceGroup) linkedInvoiceGroup.style.display = "none";
    if (counterpartyGroup) counterpartyGroup.style.display = "none";
    if (taxGroup) taxGroup.style.display = "none";
    if (directionGroup) directionGroup.style.display = "block";
    if (paymentTypeGroup) paymentTypeGroup.style.display = "none";
    if (reasonGroup) reasonGroup.style.display = "block";
    if (reasonInput) reasonInput.required = true;
  }

  updateTransactionPreview();
}

function onTxCurrencyChanged() {
  const accountId = document.getElementById("fFinanceTxAccountId")?.value || _currentLedgerAccountId;
  const acc = (FinanceState.accounts || []).find((a) => a.id === parseInt(accountId, 10));
  const txCurrency = document.getElementById("fFinanceTxCurrency")?.value || "USD";
  const accCurrency = acc ? acc.currency : "USD";
  const warningEl = document.getElementById("fFinanceTxCurrencyWarning");
  const fxLabel = document.getElementById("fFinanceTxFxLabel");
  const fxInput = document.getElementById("fFinanceTxFxRate");

  if (txCurrency !== accCurrency) {
    if (warningEl) warningEl.style.display = "block";
    if (fxLabel) {
      fxLabel.textContent = `(REQUIRED to convert ${txCurrency} to ${accCurrency})`;
      fxLabel.style.color = "var(--danger)";
    }
    if (fxInput) fxInput.required = true;
  } else {
    if (warningEl) warningEl.style.display = "none";
    if (fxLabel) {
      fxLabel.textContent = "(Optional if same currency)";
      fxLabel.style.color = "var(--text3)";
    }
    if (fxInput) fxInput.required = false;
  }
  updateTransactionPreview();
}

function updateTransactionPreview() {
  if (_txPreviewDebounceTimer) clearTimeout(_txPreviewDebounceTimer);
  _txPreviewDebounceTimer = setTimeout(async () => {
    const accountId = document.getElementById("fFinanceTxAccountId")?.value || _currentLedgerAccountId;
    if (!accountId) return;

    const acc = (FinanceState.accounts || []).find((a) => a.id === parseInt(accountId, 10));
    const entryType = document.getElementById("fFinanceTxEntryType")?.value || "money_out";
    const amountVal = parseFloat(document.getElementById("fFinanceTxAmount")?.value || "0");
    const currency = document.getElementById("fFinanceTxCurrency")?.value || (acc ? acc.currency : "USD");
    const direction = document.getElementById("fFinanceTxDirection")?.value || (entryType === "money_in" ? "in" : "out");
    const fxRateVal = parseFloat(document.getElementById("fFinanceTxFxRate")?.value || "0") || null;
    const counterparty = document.getElementById("fFinanceTxCounterparty")?.value || null;
    const taxAmountVal = parseFloat(document.getElementById("fFinanceTxTaxAmount")?.value || "0") || null;
    const reason = document.getElementById("fFinanceTxReason")?.value || null;
    const catId = parseInt(document.getElementById("fFinanceTxCategory")?.value, 10) || null;

    const plainDescEl = document.getElementById("fFinanceTxPlainDesc");
    const badgeEl = document.getElementById("fFinanceTxProjectedBadge");
    const journalWrapper = document.getElementById("fFinanceTxJournalWrapper");
    const journalTbody = document.getElementById("fFinanceTxJournalTbody");

    if (!amountVal || amountVal <= 0) {
      if (plainDescEl) plainDescEl.textContent = "Enter an amount to see projected balance and ledger impact.";
      if (badgeEl) badgeEl.textContent = `Current Book Balance: ${acc ? (window.formatMoney ? window.formatMoney(acc.book_balance, acc.currency) : "$" + (acc.book_balance || 0).toFixed(2)) : "—"}`;
      if (journalWrapper) journalWrapper.style.display = "none";
      return;
    }

    try {
      const payload = {
        amount: amountVal,
        currency: currency,
        direction: direction,
        entry_type: entryType,
        counterparty: counterparty,
        fx_rate: fxRateVal,
        tax_amount: taxAmountVal,
        reason: reason,
        category_id: catId
      };
      const preview = await FinanceApi.previewTransaction(parseInt(accountId, 10), payload);
      if (plainDescEl) plainDescEl.textContent = preview.plain_description || "";
      if (badgeEl) {
        const fmtBal = window.formatMoney ? window.formatMoney(preview.projected_book_balance, acc ? acc.currency : currency) : `$${preview.projected_book_balance.toFixed(2)}`;
        badgeEl.textContent = `Projected: ${fmtBal}`;
      }

      if (journalWrapper && journalTbody) {
        if (preview.journal_preview && preview.journal_preview.length > 0) {
          journalTbody.innerHTML = preview.journal_preview.map((line) => `
            <tr>
              <td style="padding: 4px 6px;">${line.account || "Account"}</td>
              <td style="padding: 4px 6px; text-align: right; font-variant-numeric: tabular-nums;">${line.debit ? (window.formatMoney ? window.formatMoney(line.debit, acc ? acc.currency : currency) : line.debit.toFixed(2)) : "—"}</td>
              <td style="padding: 4px 6px; text-align: right; font-variant-numeric: tabular-nums;">${line.credit ? (window.formatMoney ? window.formatMoney(line.credit, acc ? acc.currency : currency) : line.credit.toFixed(2)) : "—"}</td>
            </tr>
          `).join("");
          journalWrapper.style.display = "block";
        } else {
          journalWrapper.style.display = "none";
        }
      }
    } catch (err) {
      // A failed preview never blocks saving; show plain text, not raw validation JSON.
      const msg = err && err.message ? String(err.message) : "";
      if (plainDescEl) plainDescEl.textContent = msg && !/^\s*[\[{]/.test(msg) ? msg : "Preview unavailable. You can still save the transaction.";
    }
  }, 150);
}

async function openGlobalFinanceTransactionModal(defaultType = "money_out") {
  if (!FinanceState.accounts || !FinanceState.accounts.length) {
    try {
      FinanceState.accounts = await FinanceApi.getAccounts();
    } catch (e) {
      console.error("Failed to load accounts for global transaction modal:", e);
    }
  }
  await openAddFinanceTransactionModal(defaultType, true);
}

function onGlobalTxAccountSelected() {
  const sel = document.getElementById("fFinanceTxAccountSelect");
  const accId = sel ? sel.value : "";
  document.getElementById("fFinanceTxAccountId").value = accId;

  const accNameEl = document.getElementById("fFinanceTxAccountName");
  const accMetaEl = document.getElementById("fFinanceTxAccountMeta");
  const accBalEl = document.getElementById("fFinanceTxAccountBookBalance");
  const currSelect = document.getElementById("fFinanceTxCurrency");

  if (accId) {
    const acc = (FinanceState.accounts || []).find((a) => a.id === parseInt(accId, 10));
    if (acc) {
      if (accNameEl) accNameEl.textContent = acc.account_name || "Account";
      if (accMetaEl) accMetaEl.textContent = `(${acc.currency}) · ${acc.institution_name || ""}`;
      if (accBalEl) accBalEl.textContent = window.formatMoney ? window.formatMoney(acc.book_balance || 0, acc.currency) : `$${(acc.book_balance || 0).toFixed(2)}`;
      if (currSelect) currSelect.value = acc.currency;
    }
  } else {
    if (accNameEl) accNameEl.textContent = "Select Account";
    if (accMetaEl) accMetaEl.textContent = "";
    if (accBalEl) accBalEl.textContent = "—";
  }
  onTxCurrencyChanged();
  updateTransactionPreview();
}

async function openAddFinanceTransactionModal(defaultType = "money_out", isGlobal = false) {
  if (!isGlobal && !_currentLedgerAccountId) return;
  await _populateTransactionModalDropdowns();

  const titleEl = document.getElementById("financeTransactionModalTitle");
  const subtitleEl = document.getElementById("financeTransactionModalSubtitle");
  const acctSelectGroup = document.getElementById("fFinanceTxAccountSelectGroup");
  const saveAndNewBtn = document.getElementById("financeTxSaveAndNewBtn");

  if (saveAndNewBtn) saveAndNewBtn.style.display = "";

  if (isGlobal) {
    if (titleEl) titleEl.textContent = "Quick-Add Transaction";
    if (subtitleEl) subtitleEl.textContent = "Global quick-add transaction entry across any active company bank account.";
    if (acctSelectGroup) acctSelectGroup.style.display = "block";

    if (!FinanceState.accounts || !FinanceState.accounts.length) {
      try {
        FinanceState.accounts = await FinanceApi.getAccounts();
      } catch (e) {
        console.error(e);
      }
    }

    const selectEl = document.getElementById("fFinanceTxAccountSelect");
    if (selectEl) {
      const activeAccounts = (FinanceState.accounts || []).filter((a) => a.is_active !== false);
      selectEl.innerHTML = `
        <option value="">— Select Target Bank / Cash Account —</option>
        ${activeAccounts.map((a) => `
          <option value="${a.id}">${escapeHtml(a.account_name)} (${a.currency}) · ${escapeHtml((a.account_type || "").toUpperCase())}</option>
        `).join("")}
      `;
      if (_currentLedgerAccountId && activeAccounts.some((a) => a.id === parseInt(_currentLedgerAccountId, 10))) {
        selectEl.value = _currentLedgerAccountId;
        onGlobalTxAccountSelected();
      } else {
        selectEl.value = "";
        document.getElementById("fFinanceTxAccountId").value = "";
        const accNameEl = document.getElementById("fFinanceTxAccountName");
        const accMetaEl = document.getElementById("fFinanceTxAccountMeta");
        const accBalEl = document.getElementById("fFinanceTxAccountBookBalance");
        if (accNameEl) accNameEl.textContent = "Select Account";
        if (accMetaEl) accMetaEl.textContent = "";
        if (accBalEl) accBalEl.textContent = "—";
      }
    }
  } else {
    if (titleEl) titleEl.textContent = "Record Transaction";
    if (subtitleEl) subtitleEl.textContent = "Guided continuous ledger entry for the active account.";
    if (acctSelectGroup) acctSelectGroup.style.display = "none";

    document.getElementById("fFinanceTxAccountId").value = _currentLedgerAccountId;
    const acc = (FinanceState.accounts || []).find((a) => a.id === parseInt(_currentLedgerAccountId, 10));

    // Active account context
    const accNameEl = document.getElementById("fFinanceTxAccountName");
    const accMetaEl = document.getElementById("fFinanceTxAccountMeta");
    const accBalEl = document.getElementById("fFinanceTxAccountBookBalance");
    if (acc) {
      if (accNameEl) accNameEl.textContent = acc.account_name || "Account";
      if (accMetaEl) accMetaEl.textContent = `(${acc.currency}) · ${acc.institution_name || ""}`;
      if (accBalEl) accBalEl.textContent = window.formatMoney ? window.formatMoney(acc.book_balance || 0, acc.currency) : `$${(acc.book_balance || 0).toFixed(2)}`;
    }

    // Set currency to match account
    const currSelect = document.getElementById("fFinanceTxCurrency");
    if (currSelect && acc) {
      currSelect.value = acc.currency;
    }
  }

  document.getElementById("fFinanceTxId").value = "";
  document.getElementById("fFinanceTxDate").value = new Date().toISOString().split("T")[0];
  document.getElementById("fFinanceTxAmount").value = "";
  document.getElementById("fFinanceTxFxRate").value = "";
  document.getElementById("fFinanceTxCounterparty").value = "";
  document.getElementById("fFinanceTxTaxAmount").value = "";
  document.getElementById("fFinanceTxCategory").value = "";
  document.getElementById("fFinanceTxPaymentType").value = "";
  document.getElementById("fFinanceTxReference").value = "";
  document.getElementById("fFinanceTxReason").value = "";
  document.getElementById("fFinanceTxDescription").value = "";

  const payeeTypeSel = document.getElementById("fFinanceTxPayeeType");
  if (payeeTypeSel) payeeTypeSel.value = "none";
  const vendorSel = document.getElementById("fFinanceTxVendorId");
  if (vendorSel) vendorSel.value = "";
  const empSel = document.getElementById("fFinanceTxEmployeeId");
  if (empSel) empSel.value = "";
  const custSel = document.getElementById("fFinanceTxCustomerId");
  if (custSel) custSel.value = "";
  const billSel = document.getElementById("fFinanceTxLinkedBillId");
  if (billSel) billSel.value = "";
  const invSel = document.getElementById("fFinanceTxLinkedInvoiceId");
  if (invSel) invSel.value = "";
  _lastDuplicateCandidate = null;
  _duplicateWarningDismissed = false;
  const warnBanner = document.getElementById("fFinanceTxDuplicateWarning");
  if (warnBanner) warnBanner.style.display = "none";

  setTransactionEntryType(defaultType);
  onTxPayeeTypeChanged();
  onTxCurrencyChanged();
  updateTransactionPreview();

  openModal("financeTransactionModal");
}

async function openEditFinanceTransactionModal(txId) {
  if (!FinanceState.accounts || !FinanceState.accounts.length) {
    try {
      FinanceState.accounts = await FinanceApi.getAccounts();
    } catch (_) {}
  }

  let tx = (FinanceState.ledgerTransactions || []).find((t) => t.id === txId);
  if (!tx) {
    try {
      tx = await FinanceApi.getTransaction(txId);
    } catch (err) {
      console.error("Failed to load transaction:", err);
      toast("Could not load transaction details", "fa-solid fa-triangle-exclamation");
      return;
    }
  }
  if (!tx) return;

  _currentLedgerAccountId = tx.account_id;
  await _populateTransactionModalDropdowns();

  const acctSelectGroup = document.getElementById("fFinanceTxAccountSelectGroup");
  if (acctSelectGroup) acctSelectGroup.style.display = "none";
  const saveAndNewBtn = document.getElementById("financeTxSaveAndNewBtn");
  if (saveAndNewBtn) saveAndNewBtn.style.display = "none";

  const acc = (FinanceState.accounts || []).find((a) => a.id === tx.account_id);
  document.getElementById("financeTransactionModalTitle").textContent = "Edit Transaction";
  document.getElementById("fFinanceTxId").value = tx.id;
  document.getElementById("fFinanceTxAccountId").value = tx.account_id;
  if (acc) {
    const accNameEl = document.getElementById("fFinanceTxAccountName");
    const accMetaEl = document.getElementById("fFinanceTxAccountMeta");
    const accBalEl = document.getElementById("fFinanceTxAccountBookBalance");
    if (accNameEl) accNameEl.textContent = acc.account_name || "Account";
    const inst = acc.bank_name || (acc.account_type === "cash" ? "Cash Custody" : "");
    if (accMetaEl) accMetaEl.textContent = `(${acc.currency}) · ${inst}`;
    if (accBalEl) accBalEl.textContent = window.formatMoney ? window.formatMoney(acc.book_balance || 0, acc.currency) : `$${(acc.book_balance || 0).toFixed(2)}`;
  }
  const currSelect = document.getElementById("fFinanceTxCurrency");
  if (currSelect) currSelect.value = tx.currency || (acc ? acc.currency : "USD");

  document.getElementById("fFinanceTxDate").value = tx.date;
  document.getElementById("fFinanceTxDirection").value = tx.direction;
  document.getElementById("fFinanceTxAmount").value = tx.amount;
  document.getElementById("fFinanceTxFxRate").value = tx.fx_rate || "";
  document.getElementById("fFinanceTxCounterparty").value = tx.payee_name || tx.counterparty || "";
  document.getElementById("fFinanceTxTaxAmount").value = tx.tax_amount || "";
  document.getElementById("fFinanceTxCategory").value = tx.category_id || "";
  document.getElementById("fFinanceTxPaymentType").value = tx.payment_type_id || "";
  document.getElementById("fFinanceTxReference").value = tx.reference || "";
  document.getElementById("fFinanceTxReason").value = tx.reason || "";
  document.getElementById("fFinanceTxDescription").value = tx.description || "";

  const payeeTypeSel = document.getElementById("fFinanceTxPayeeType");
  const pType = tx.payee_type || "none";
  if (payeeTypeSel) payeeTypeSel.value = pType;

  const vendorSel = document.getElementById("fFinanceTxVendorId");
  if (vendorSel) vendorSel.value = (pType === "vendor" && tx.payee_id) ? tx.payee_id : "";

  const empSel = document.getElementById("fFinanceTxEmployeeId");
  if (empSel) empSel.value = (pType === "employee" && tx.payee_id) ? tx.payee_id : "";

  const custSel = document.getElementById("fFinanceTxCustomerId");
  if (custSel) custSel.value = (pType === "customer" && tx.payee_id) ? tx.payee_id : "";

  _lastDuplicateCandidate = null;
  _duplicateWarningDismissed = false;
  const editWarnBanner = document.getElementById("fFinanceTxDuplicateWarning");
  if (editWarnBanner) editWarnBanner.style.display = "none";

  setTransactionEntryType(tx.entry_type || (tx.direction === "in" ? "money_in" : "money_out"));
  onTxPayeeTypeChanged();
  onTxCurrencyChanged();
  updateTransactionPreview();

  openModal("financeTransactionModal");
}

async function saveFinanceTransaction(andAddAnother = false) {
  const txId = document.getElementById("fFinanceTxId").value;
  const accountId = document.getElementById("fFinanceTxAccountId").value || _currentLedgerAccountId;

  if (!accountId) {
    toast("Please select a company bank account", "fa-solid fa-circle-exclamation");
    document.getElementById("fFinanceTxAccountSelect")?.focus();
    return;
  }

  const acc = (FinanceState.accounts || []).find((a) => a.id === parseInt(accountId, 10));
  const entryType = document.getElementById("fFinanceTxEntryType").value || "money_out";
  const date = document.getElementById("fFinanceTxDate").value;
  const currency = document.getElementById("fFinanceTxCurrency").value || (acc ? acc.currency : "USD");
  const amount = parseFloat(document.getElementById("fFinanceTxAmount").value);
  const fx_rate_val = document.getElementById("fFinanceTxFxRate").value;
  const fx_rate = fx_rate_val ? parseFloat(fx_rate_val) : null;
  const direction = document.getElementById("fFinanceTxDirection").value || (entryType === "money_in" ? "in" : "out");

  const payeeType = (entryType === "money_out" || entryType === "money_in") ? (document.getElementById("fFinanceTxPayeeType")?.value || "none") : "none";
  let payeeId = null;
  if (payeeType === "vendor") {
    const vVal = document.getElementById("fFinanceTxVendorId")?.value;
    payeeId = vVal ? parseInt(vVal, 10) : null;
  } else if (payeeType === "employee") {
    const eVal = document.getElementById("fFinanceTxEmployeeId")?.value;
    payeeId = eVal ? parseInt(eVal, 10) : null;
  } else if (payeeType === "customer") {
    const cVal = document.getElementById("fFinanceTxCustomerId")?.value;
    payeeId = cVal ? parseInt(cVal, 10) : null;
  }

  const linkedBillVal = document.getElementById("fFinanceTxLinkedBillId")?.value;
  const linked_bill_id = linkedBillVal ? parseInt(linkedBillVal, 10) : null;
  const linkedInvoiceVal = document.getElementById("fFinanceTxLinkedInvoiceId")?.value;
  const linked_invoice_id = linkedInvoiceVal ? parseInt(linkedInvoiceVal, 10) : null;

  const counterparty = document.getElementById("fFinanceTxCounterparty").value.trim() || null;
  const payeeName = counterparty;
  const tax_amount_val = document.getElementById("fFinanceTxTaxAmount").value;
  const tax_amount = tax_amount_val ? parseFloat(tax_amount_val) : null;
  const category_id_val = document.getElementById("fFinanceTxCategory").value;
  const category_id = category_id_val ? parseInt(category_id_val, 10) : null;
  const payment_type_id_val = document.getElementById("fFinanceTxPaymentType").value;
  const payment_type_id = payment_type_id_val ? parseInt(payment_type_id_val, 10) : null;
  const reference = document.getElementById("fFinanceTxReference").value.trim();
  const reason = document.getElementById("fFinanceTxReason").value.trim();
  const description = document.getElementById("fFinanceTxDescription").value.trim();

  if (!date) {
    toast("Please select a transaction date", "fa-solid fa-circle-exclamation");
    return;
  }
  if (!amount || amount <= 0) {
    toast("Please enter a valid amount greater than zero", "fa-solid fa-circle-exclamation");
    return;
  }
  if (acc && currency !== acc.currency) {
    toast(`The transaction currency (${currency}) must match the account currency (${acc.currency}). Use an FX transfer to exchange currencies.`, "fa-solid fa-circle-exclamation");
    return;
  }
  if (payeeType === "vendor" && direction === "out" && !linked_bill_id) {
    toast("A payment to a vendor is recorded as a bill. Use New bill (Already paid) or link this payment to the vendor's bill.", "fa-solid fa-circle-exclamation");
    return;
  }
  if (entryType === "adjustment" && !reason) {
    toast("Adjustment reason is required for direct balance/journal corrections", "fa-solid fa-circle-exclamation");
    return;
  }
  if (!category_id && entryType !== "adjustment") {
    toast("Please select a transaction category", "fa-solid fa-circle-exclamation");
    return;
  }
  if (entryType === "money_out" && payeeType === "vendor" && !payeeId && !payeeName) {
    toast("Please select a vendor or enter a payee name", "fa-solid fa-circle-exclamation");
    return;
  }

  const saveBtn = document.getElementById("financeTxSaveBtn");
  const saveAndNewBtn = document.getElementById("financeTxSaveAndNewBtn");
  if (saveBtn) saveBtn.disabled = true;
  if (saveAndNewBtn) saveAndNewBtn.disabled = true;

  try {
    const payload = {
      date,
      direction,
      amount,
      currency,
      category_id,
      payment_type_id,
      reference,
      description,
      fx_rate,
      entry_type: entryType,
      payee_type: payeeType,
      payee_id: payeeId,
      payee_name: payeeName,
      counterparty,
      tax_amount,
      reason: entryType === "adjustment" ? reason : null,
      linked_bill_id,
      linked_invoice_id,
    };

    if (txId) {
      await FinanceApi.updateTransaction(Number(txId), payload);
      toast("Transaction updated successfully", "fa-solid fa-circle-check");
    } else {
      await FinanceApi.createAccountTransaction(Number(accountId), payload);
      toast("Transaction recorded successfully", "fa-solid fa-circle-check");
    }

    // Reload accounts to update cached balances
    const accounts = await FinanceApi.getAccounts();
    FinanceState.accounts = accounts;

    if (andAddAnother && !txId) {
      // Clear transaction entry fields while retaining account, date, currency, entry_type, payee_type
      document.getElementById("fFinanceTxId").value = "";
      document.getElementById("fFinanceTxAmount").value = "";
      document.getElementById("fFinanceTxFxRate").value = "";
      document.getElementById("fFinanceTxCounterparty").value = "";
      document.getElementById("fFinanceTxTaxAmount").value = "";
      document.getElementById("fFinanceTxReference").value = "";
      document.getElementById("fFinanceTxReason").value = "";
      document.getElementById("fFinanceTxDescription").value = "";
      const bSel = document.getElementById("fFinanceTxLinkedBillId");
      if (bSel) bSel.value = "";
      const iSel = document.getElementById("fFinanceTxLinkedInvoiceId");
      if (iSel) iSel.value = "";
      _lastDuplicateCandidate = null;
      _duplicateWarningDismissed = false;
      const addAnotherWarn = document.getElementById("fFinanceTxDuplicateWarning");
      if (addAnotherWarn) addAnotherWarn.style.display = "none";

      // Refresh balance in context banner
      const updatedAcc = (FinanceState.accounts || []).find((a) => a.id === parseInt(accountId, 10));
      if (updatedAcc) {
        const accBalEl = document.getElementById("fFinanceTxAccountBookBalance");
        if (accBalEl) {
          accBalEl.textContent = window.formatMoney ? window.formatMoney(updatedAcc.book_balance || 0, updatedAcc.currency) : `$${(updatedAcc.book_balance || 0).toFixed(2)}`;
        }
      }

      // Background refresh if workspace or ledger is open
      if (_activeWorkspaceAccountId && _activeWorkspaceAccountId === parseInt(accountId, 10)) {
        await openAccountWorkspace(_activeWorkspaceAccountId, "activity");
      } else if (_currentLedgerAccountId && _currentLedgerAccountId === accountId) {
        await loadAccountTransactions();
      }

      updateTransactionPreview();
      // Focus amount for rapid back-to-back input
      setTimeout(() => {
        document.getElementById("fFinanceTxAmount")?.focus();
      }, 50);
    } else {
      closeModal("financeTransactionModal");
      if (_activeWorkspaceAccountId && _activeWorkspaceAccountId === parseInt(accountId, 10)) {
        await openAccountWorkspace(_activeWorkspaceAccountId, "activity");
      } else {
        await loadAccountTransactions();
      }
    }
  } catch (err) {
    toast(err.message || "Failed to save transaction", "fa-solid fa-triangle-exclamation");
  } finally {
    if (saveBtn) saveBtn.disabled = false;
    if (saveAndNewBtn) saveAndNewBtn.disabled = false;
  }
}

async function confirmDeleteFinanceTransaction(txId) {
  const result = await FinanceCommand.confirmAction({
    title: "Delete Ledger Transaction",
    summary: `Transaction #${txId}`,
    consequence: "Deleting this transaction will permanently remove it and recalculate running balances for all subsequent transactions.",
    actionLabel: "Delete Transaction",
    actionClass: "btn btn-danger",
    requireReason: true,
    severity: "danger",
  });
  if (!result.confirmed) return;

  try {
    await FinanceApi.deleteTransaction(txId, result.reason);
    toast("Transaction deleted successfully", "fa-solid fa-circle-check");
    const accounts = await FinanceApi.getAccounts();
    FinanceState.accounts = accounts;
    if (_activeWorkspaceAccountId) {
      await openAccountWorkspace(_activeWorkspaceAccountId, "activity");
    } else {
      await loadAccountTransactions();
    }
  } catch (err) {
    toast(err.message || "Failed to delete transaction", "fa-solid fa-triangle-exclamation");
  }
}

// ==========================================
// 5.4 Account Transfers (Phase 3)
// ==========================================
let _currentTransferTypeFilter = "all";

async function loadFinanceTransfers() {
  const bar = document.getElementById("financeTransfersLoadingBar");
  if (bar) bar.style.display = "block";

  try {
    // Populate account filter dropdown if empty
    const accFilter = document.getElementById("financeTransferAccountFilter");
    if (accFilter && accFilter.options.length <= 1) {
      if (!FinanceState.accounts || !FinanceState.accounts.length) {
        FinanceState.accounts = await FinanceApi.getAccounts();
      }
      accFilter.innerHTML = '<option value="">All accounts</option>' +
        (FinanceState.accounts || [])
          .map((a) => `<option value="${a.id}">${escapeHtml(a.account_name)} (${a.currency})</option>`)
          .join("");
    }

    const selectedAcc = accFilter ? accFilter.value : "";
    const params = {};
    if (selectedAcc) params.account_id = selectedAcc;

    // The whole list is loaded: the type pills and their counts work on the client.
    const items = await FinanceApi.getTransfers(params);
    FinanceState.transfers = items;
    renderFinanceTransfers(items);
  } catch (err) {
    console.error("Failed to load transfers:", err);
    toast("Failed to load transfers: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  } finally {
    if (bar) bar.style.display = "none";
  }
}

function filterFinanceTransfers() {
  loadFinanceTransfers();
}

function filterFinanceTransferType(type, btn) {
  _currentTransferTypeFilter = type;
  renderFinanceTransfers(FinanceState.transfers || []);
}

// A transfer with only one posted leg is waiting for the second one.
function _transferAwaitingSecondLeg(t) {
  return !!(t.outflow_transaction_id) !== !!(t.inflow_transaction_id);
}

function renderFinanceTransfers(all) {
  const tbody = document.getElementById("financeTransfersTableBody");
  const empty = document.getElementById("financeTransfersEmpty");
  const footer = document.getElementById("financeTransfersFooter");
  if (!tbody) return;

  const list = all || [];
  const setText = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  const n = (type) => list.filter((t) => t.transfer_type === type).length;
  setText("trPillCountAll", list.length);
  setText("trPillCountInternal", n("internal"));
  setText("trPillCountFx", n("same_bank_fx"));
  setText("trPillCountExternal", n("external_linked"));
  setText("trPillCountAwaiting", list.filter(_transferAwaitingSecondLeg).length);
  document.querySelectorAll("#financeTransferTypeTabs .fv-pill").forEach((p) => {
    p.classList.toggle("fv-pill--zero", !Number((p.querySelector(".fv-pill__count") || {}).textContent || 0));
    const on = p.dataset.type === _currentTransferTypeFilter;
    p.classList.toggle("active", on);
    p.setAttribute("aria-pressed", on ? "true" : "false");
  });

  let items = list;
  if (_currentTransferTypeFilter === "awaiting") items = items.filter(_transferAwaitingSecondLeg);
  else if (_currentTransferTypeFilter !== "all") items = items.filter((t) => t.transfer_type === _currentTransferTypeFilter);

  if (items.length === 0) {
    tbody.innerHTML = "";
    if (empty) empty.style.display = "block";
    if (footer) footer.style.display = "none";
    return;
  }
  if (empty) empty.style.display = "none";
  if (footer) {
    footer.style.display = "";
    footer.innerHTML = `<span>Showing <b>1&ndash;${items.length}</b> of <b>${items.length}</b> ${items.length === 1 ? "transfer" : "transfers"}</span>`;
  }

  const esc = FinanceUI.esc;
  const typeLabel = { same_bank_fx: "Same-bank FX", external_linked: "External", internal: "Internal" };
  tbody.innerHTML = items
    .map((t) => {
      const fromName = t.from_account_name || "External";
      const toName = t.to_account_name || "External";
      const awaiting = _transferAwaitingSecondLeg(t);
      let status;
      if (t.outflow_transaction_id && t.inflow_transaction_id) status = FinanceUI.statusPill("settled", "Both legs posted", `title="Dual continuous ledger legs created"`);
      else if (awaiting) status = FinanceUI.statusPill("waiting", "Awaiting second leg", `title="${t.outflow_transaction_id ? "Outflow leg confirmed" : "Inflow leg confirmed"}"`);
      else status = FinanceUI.statusPill("waiting", "Pending");

      const outAmount = FinanceUI.moneyHtml(Math.abs(t.from_amount || 0), t.from_currency);
      const inSub = t.inflow_transaction_id
        ? `In: ${FinanceFormat.formatMoney(Math.abs(t.to_amount || 0), t.to_currency)}${t.fx_rate ? ` @ ${t.fx_rate}` : ""}`
        : "In: not confirmed";
      const ref = t.exchange_reference ? `<span class="fv-link">${esc(t.exchange_reference)}</span>` : `<span class="fv-link">Transfer #${esc(t.id)}</span>`;
      const memo = t.note ? `<span class="fv-sub">${esc(t.note)}</span>` : "";

      return `
        <tr>
          <td data-label="Date">${esc(FinanceUI.formatDate(t.date))}</td>
          <td data-label="From to"><div class="fv-cell-main"><span class="fv-pair">${t.from_account_id ? FinanceUI.avatar(fromName, FinanceUI.hueForId(t.from_account_id)) : FinanceUI.avatar(fromName, "faint")}<span class="fv-pair__arrow" aria-hidden="true">&rarr;</span>${t.to_account_id ? FinanceUI.avatar(toName, FinanceUI.hueForId(t.to_account_id)) : FinanceUI.avatar(toName, "faint")}</span><div class="fv-cell-main__text"><span class="fv-cell-main__name">${esc(fromName)} &rarr; ${esc(toName)}</span>${ref}${memo}</div></div></td>
          <td data-label="Type">${esc(typeLabel[t.transfer_type] || typeLabel.internal)}</td>
          <td data-label="Status">${status}</td>
          <td data-label="Out / in" class="cell-money fv-num"><div class="fv-amount"><span class="fv-amount__value">${outAmount}</span><span class="fv-sub">${esc(inSub)}</span></div></td>
          <td data-label="Actions" class="col-actions">${FinanceUI.rowActions({
            icons: [{ icon: "fa-ban", label: "Void transfer", className: "fv-icon-btn--danger btn-void-transfer", onclick: `voidFinanceTransfer(${t.id})` }],
          })}</td>
        </tr>
      `;
    })
    .join("");
}

async function openRecordFinanceTransferModal(presetFromAccountId = null) {
  FinanceForm.clearErrors("financeTransferModal");
  if (!FinanceState.accounts || !FinanceState.accounts.length) {
    FinanceState.accounts = await FinanceApi.getAccounts({ is_active: true });
  }

  const activeAccounts = (FinanceState.accounts || []).filter((a) => a.is_active !== false);

  const fromSel = document.getElementById("transferFromAccount");
  const toSel = document.getElementById("transferToAccount");

  const accountOptions = '<option value="">-- Select Account --</option>' +
    activeAccounts
      .map((a) => `<option value="${a.id}" data-currency="${a.currency}" data-balance="${a.current_balance}">${escapeHtml(a.account_name)} (${a.currency} • ${a.currency === "EGP" ? "EGP " : "$"}${Number(a.current_balance || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })})</option>`)
      .join("");

  if (fromSel) fromSel.innerHTML = accountOptions;
  if (toSel) toSel.innerHTML = accountOptions;

  // Defaults
  document.getElementById("transferDate").value = new Date().toISOString().split("T")[0];
  const expDate = document.getElementById("transferExpectedDate");
  if (expDate) expDate.value = "";
  document.getElementById("transferFromAmount").value = "";
  document.getElementById("transferToAmount").value = "";
  const fxInput = document.getElementById("transferFxRate");
  if (fxInput) fxInput.value = "";
  const feeInput = document.getElementById("transferFee");
  if (feeInput) feeInput.value = "";
  document.getElementById("transferExchangeRef").value = "";
  document.getElementById("transferNote").value = "";
  document.getElementById("transferFromBalanceHint").textContent = "$0.00";
  document.getElementById("transferToBalanceHint").textContent = "$0.00";
  const fromProj = document.getElementById("transferFromProjectedHint");
  if (fromProj) fromProj.textContent = "—";
  const toProj = document.getElementById("transferToProjectedHint");
  if (toProj) toProj.textContent = "—";
  const sameAlert = document.getElementById("transferSameAccountAlert");
  if (sameAlert) sameAlert.style.display = "none";

  if (presetFromAccountId && fromSel) {
    fromSel.value = String(presetFromAccountId);
    onTransferAccountSelected("from");
  }

  // Reset to Internal Move
  const internalRadio = document.querySelector('input[name="transferTypeRadio"][value="internal"]');
  if (internalRadio) internalRadio.checked = true;
  onTransferTypeChanged("internal");

  openModal("financeTransferModal");
}

function closeFinanceTransferModal() {
  closeModal("financeTransferModal");
}

let _transferPreviewDebounceTimer = null;

function onTransferTypeChanged(type) {
  const fxSection = document.getElementById("transferFxSection");
  const extGroup = document.getElementById("transferExternalGroup");

  if (type === "internal") {
    if (fxSection) fxSection.style.display = "none";
    if (extGroup) extGroup.style.display = "none";
    recalcTransferAmounts("from");
  } else if (type === "same_bank_fx") {
    if (fxSection) fxSection.style.display = "block";
    if (extGroup) extGroup.style.display = "none";
  } else if (type === "external_linked") {
    if (fxSection) fxSection.style.display = "block";
    if (extGroup) extGroup.style.display = "block";
  }
  updateTransferPreview();
}

function onTransferAccountSelected(side) {
  const fromSel = document.getElementById("transferFromAccount");
  const toSel = document.getElementById("transferToAccount");
  const sameAlert = document.getElementById("transferSameAccountAlert");
  const postBtn = document.getElementById("btnSaveFinanceTransfer");

  const fromOpt = fromSel ? fromSel.selectedOptions[0] : null;
  const toOpt = toSel ? toSel.selectedOptions[0] : null;

  const fromCur = fromOpt ? fromOpt.getAttribute("data-currency") : "USD";
  const toCur = toOpt ? toOpt.getAttribute("data-currency") : "USD";

  const fromBal = fromOpt ? fromOpt.getAttribute("data-balance") : null;
  const toBal = toOpt ? toOpt.getAttribute("data-balance") : null;

  const fromBadge = document.getElementById("transferFromCurrencyBadge");
  const toBadge = document.getElementById("transferToCurrencyBadge");
  if (fromBadge && fromCur) fromBadge.textContent = fromCur;
  if (toBadge && toCur) toBadge.textContent = toCur;

  const fromHint = document.getElementById("transferFromBalanceHint");
  const toHint = document.getElementById("transferToBalanceHint");
  if (fromHint && fromBal !== null) fromHint.textContent = window.formatMoney ? window.formatMoney(fromBal, fromCur) : `$${Number(fromBal).toFixed(2)}`;
  if (toHint && toBal !== null) toHint.textContent = window.formatMoney ? window.formatMoney(toBal, toCur) : `$${Number(toBal).toFixed(2)}`;

  // Same account detection (AC 1)
  if (fromSel && toSel && fromSel.value && toSel.value && fromSel.value === toSel.value) {
    if (sameAlert) sameAlert.style.display = "block";
    if (postBtn) postBtn.disabled = true;
    toast("Source and destination accounts cannot be the same", "fa-solid fa-circle-exclamation");
  } else {
    if (sameAlert) sameAlert.style.display = "none";
    if (postBtn) postBtn.disabled = false;
  }

  // Auto-switch transfer type if both accounts selected
  if (fromSel && toSel && fromSel.value && toSel.value && fromSel.value !== toSel.value) {
    const isSameCur = fromCur === toCur;
    const currentType = document.querySelector('input[name="transferTypeRadio"]:checked')?.value;

    if (currentType !== "external_linked") {
      if (!isSameCur) {
        const fxRadio = document.querySelector('input[name="transferTypeRadio"][value="same_bank_fx"]');
        if (fxRadio) fxRadio.checked = true;
        onTransferTypeChanged("same_bank_fx");
      } else {
        const internalRadio = document.querySelector('input[name="transferTypeRadio"][value="internal"]');
        if (internalRadio) internalRadio.checked = true;
        onTransferTypeChanged("internal");
      }
    }
  }

  recalcTransferAmounts("from");
}

function recalcTransferAmounts(source) {
  const type = document.querySelector('input[name="transferTypeRadio"]:checked')?.value || "internal";
  const fromAmtInput = document.getElementById("transferFromAmount");
  const toAmtInput = document.getElementById("transferToAmount");
  const fxRateInput = document.getElementById("transferFxRate");
  const fromSel = document.getElementById("transferFromAccount");
  const toSel = document.getElementById("transferToAccount");

  const fromOpt = fromSel?.selectedOptions[0];
  const toOpt = toSel?.selectedOptions[0];
  const fromCur = fromOpt ? fromOpt.getAttribute("data-currency") : "USD";
  const toCur = toOpt ? toOpt.getAttribute("data-currency") : "USD";

  const fromAmt = parseFloat(fromAmtInput?.value) || 0;
  let toAmt = parseFloat(toAmtInput?.value) || 0;
  let fxRate = parseFloat(fxRateInput?.value) || 0;

  if (type === "internal") {
    if (source === "from") {
      if (toAmtInput) toAmtInput.value = fromAmt > 0 ? fromAmt.toFixed(2) : "";
    } else if (source === "to") {
      if (fromAmtInput) fromAmtInput.value = toAmt > 0 ? toAmt.toFixed(2) : "";
    }
  } else {
    // 3-way conversion computation (AC 2)
    if (source === "from" || source === "fx") {
      if (fromAmt > 0 && fxRate > 0) {
        toAmt = parseFloat((fromAmt * fxRate).toFixed(2));
        if (toAmtInput) toAmtInput.value = toAmt.toFixed(2);
      }
    } else if (source === "to") {
      if (fromAmt > 0 && toAmt > 0) {
        fxRate = parseFloat((toAmt / fromAmt).toFixed(4));
        if (fxRateInput) fxRateInput.value = fxRate.toFixed(4);
      }
    }

    // Inconsistent conversion check
    const mismatchAlert = document.getElementById("transferFxMismatchAlert");
    const mismatchText = document.getElementById("transferFxMismatchText");
    if (fromAmt > 0 && fxRate > 0 && toAmt > 0) {
      const expectedTo = fromAmt * fxRate;
      if (Math.abs(toAmt - expectedTo) > 0.1) {
        if (mismatchAlert) mismatchAlert.style.display = "block";
        if (mismatchText) {
          mismatchText.textContent = `Conversion mismatch: ${fromAmt} @ ${fxRate} = ${expectedTo.toFixed(2)} ${toCur}, but ${toAmt} ${toCur} is entered.`;
        }
      } else {
        if (mismatchAlert) mismatchAlert.style.display = "none";
      }
    } else {
      if (mismatchAlert) mismatchAlert.style.display = "none";
    }

    // Update explicit FX banner
    const fxDirText = document.getElementById("transferFxDirectionText");
    const impliedText = document.getElementById("transferImpliedRateText");
    if (fxDirText) {
      const displayRate = fxRate > 0 ? fxRate.toFixed(4) : (fromAmt > 0 && toAmt > 0 ? (toAmt / fromAmt).toFixed(4) : "—");
      fxDirText.textContent = `Explicit Conversion: 1 ${fromCur} = ${displayRate} ${toCur}`;
    }
    if (impliedText) {
      const implied = (toAmt > 0 && fromAmt > 0) ? (toAmt / fromAmt).toFixed(4) : "—";
      impliedText.textContent = `Implied Rate: ${implied}`;
    }
  }

  updateTransferPreview();
}

function updateTransferPreview() {
  if (_transferPreviewDebounceTimer) clearTimeout(_transferPreviewDebounceTimer);
  _transferPreviewDebounceTimer = setTimeout(async () => {
    const fromSel = document.getElementById("transferFromAccount");
    const toSel = document.getElementById("transferToAccount");
    const type = document.querySelector('input[name="transferTypeRadio"]:checked')?.value || "internal";
    const fromAmount = parseFloat(document.getElementById("transferFromAmount")?.value || "0");
    const toAmountVal = document.getElementById("transferToAmount")?.value;
    const toAmount = toAmountVal ? parseFloat(toAmountVal) : null;
    const fxRate = parseFloat(document.getElementById("transferFxRate")?.value || "0") || null;
    const fee = parseFloat(document.getElementById("transferFee")?.value || "0") || 0;
    const date = document.getElementById("transferDate")?.value;
    const confirmedLeg = type === "external_linked" ? (document.getElementById("transferConfirmedLeg")?.value || "both") : "both";

    const fromProjHint = document.getElementById("transferFromProjectedHint");
    const toProjHint = document.getElementById("transferToProjectedHint");
    const settlementBadge = document.getElementById("transferSettlementBadge");
    const plainDesc = document.getElementById("transferPlainDesc");
    const journalWrapper = document.getElementById("transferJournalWrapper");
    const journalTbody = document.getElementById("transferJournalTbody");

    if (!fromAmount || fromAmount <= 0) {
      if (fromProjHint) fromProjHint.textContent = "—";
      if (toProjHint) toProjHint.textContent = "—";
      if (plainDesc) plainDesc.textContent = "Select accounts and enter an amount to preview continuous ledger effect.";
      if (journalWrapper) journalWrapper.style.display = "none";
      return;
    }

    try {
      const payload = {
        transfer_type: type,
        from_account_id: fromSel?.value ? parseInt(fromSel.value, 10) : null,
        to_account_id: toSel?.value ? parseInt(toSel.value, 10) : null,
        from_amount: fromAmount,
        to_amount: toAmount,
        fx_rate: fxRate,
        fee: fee,
        date: date,
        confirmed_leg: confirmedLeg,
      };

      const preview = await FinanceApi.previewTransfer(payload);

      if (fromProjHint) {
        fromProjHint.textContent = window.formatMoney ? window.formatMoney(preview.from_projected_balance, preview.from_currency) : `$${preview.from_projected_balance.toFixed(2)}`;
      }
      if (toProjHint && preview.to_projected_balance !== null) {
        toProjHint.textContent = window.formatMoney ? window.formatMoney(preview.to_projected_balance, preview.to_currency) : `$${preview.to_projected_balance.toFixed(2)}`;
      }
      if (settlementBadge) {
        if (preview.settlement_status === "in_transit") {
          settlementBadge.className = "badge badge-warning";
          settlementBadge.textContent = "In Transit (Awaiting Match)";
        } else if (preview.settlement_status === "awaiting_match") {
          settlementBadge.className = "badge badge-warning";
          settlementBadge.textContent = "Awaiting Match (Inbound)";
        } else {
          settlementBadge.className = "badge badge-info";
          settlementBadge.textContent = "Settled (Dual Leg)";
        }
      }
      if (plainDesc) {
        plainDesc.textContent = preview.plain_description || "";
      }

      if (journalWrapper && journalTbody) {
        if (preview.journal_preview && preview.journal_preview.length > 0) {
          journalTbody.innerHTML = preview.journal_preview.map((line) => `
            <tr>
              <td style="padding: 4px 6px;">${line.account}</td>
              <td style="padding: 4px 6px; text-align: right; font-variant-numeric: tabular-nums;">${line.debit ? (window.formatMoney ? window.formatMoney(line.debit, line.currency) : line.debit.toFixed(2)) : "—"}</td>
              <td style="padding: 4px 6px; text-align: right; font-variant-numeric: tabular-nums;">${line.credit ? (window.formatMoney ? window.formatMoney(line.credit, line.currency) : line.credit.toFixed(2)) : "—"}</td>
            </tr>
          `).join("");
          journalWrapper.style.display = "block";
        } else {
          journalWrapper.style.display = "none";
        }
      }
    } catch (err) {
      if (plainDesc) plainDesc.textContent = err.message || "Failed to calculate preview";
    }
  }, 150);
}

async function saveFinanceTransfer() {
  const date = document.getElementById("transferDate").value;
  const type = document.querySelector('input[name="transferTypeRadio"]:checked')?.value || "internal";
  const fromAccountIdVal = document.getElementById("transferFromAccount").value;
  const toAccountIdVal = document.getElementById("transferToAccount").value;
  const fromAmount = parseFloat(document.getElementById("transferFromAmount").value);
  const toAmountVal = document.getElementById("transferToAmount").value;
  const toAmount = toAmountVal ? parseFloat(toAmountVal) : fromAmount;
  const fxRateVal = document.getElementById("transferFxRate")?.value;
  const fxRate = fxRateVal ? parseFloat(fxRateVal) : null;
  const feeVal = document.getElementById("transferFee")?.value;
  const fee = feeVal ? parseFloat(feeVal) : 0.0;
  const expectedDate = document.getElementById("transferExpectedDate")?.value || null;
  const exchangeRef = document.getElementById("transferExchangeRef").value.trim();
  const note = document.getElementById("transferNote").value.trim();
  const confirmedLeg = document.getElementById("transferConfirmedLeg")?.value || "both";

  if (!date) {
    toast("Please select a transfer date", "fa-solid fa-circle-exclamation");
    return;
  }
  if (!fromAmount || fromAmount <= 0) {
    toast("Please enter a valid outflow amount greater than 0", "fa-solid fa-circle-exclamation");
    return;
  }
  if (!fromAccountIdVal && !toAccountIdVal) {
    toast("Please select at least one account for the transfer", "fa-solid fa-circle-exclamation");
    return;
  }
  if (fromAccountIdVal && toAccountIdVal && fromAccountIdVal === toAccountIdVal) {
    toast("Source and destination accounts cannot be the same", "fa-solid fa-circle-exclamation");
    return;
  }
  if ((type === "internal" || type === "same_bank_fx") && (!fromAccountIdVal || !toAccountIdVal)) {
    toast("Both source and destination accounts must be selected for internal transfers", "fa-solid fa-circle-exclamation");
    return;
  }
  if (type === "same_bank_fx" && (!fxRate || fxRate <= 0)) {
    toast("Please provide a valid exchange rate greater than 0", "fa-solid fa-circle-exclamation");
    return;
  }

  const btn = document.getElementById("btnSaveFinanceTransfer");
  if (btn) btn.disabled = true;

  const payload = {
    date,
    transfer_type: type,
    from_account_id: fromAccountIdVal ? parseInt(fromAccountIdVal, 10) : null,
    to_account_id: toAccountIdVal ? parseInt(toAccountIdVal, 10) : null,
    from_amount: fromAmount,
    to_amount: toAmount,
    fx_rate: fxRate,
    fee: fee,
    expected_date: expectedDate,
    exchange_reference: exchangeRef || null,
    confirmed_leg: type === "external_linked" ? confirmedLeg : "both",
    note,
  };

  try {
    await FinanceApi.createTransfer(payload);
    toast("Transfer posted successfully! Continuous ledger legs updated.", "fa-solid fa-circle-check");
    closeFinanceTransferModal();

    // Reload accounts to update balances across all views
    FinanceState.accounts = await FinanceApi.getAccounts();
    if (_activeWorkspaceAccountId) {
      await openAccountWorkspace(_activeWorkspaceAccountId, "activity");
    } else if (_currentFinanceSubTab === "transfers") {
      await loadFinanceTransfers();
    } else if (_currentFinanceSubTab === "accounts") {
      renderFinanceAccounts(FinanceState.accounts);
    }
  } catch (err) {
    console.error("Failed to save transfer:", err);
    toast("Failed to save transfer: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function matchInTransitTransfer(transferId) {
  const transfer = (FinanceState.transfers || []).find((t) => t.id === transferId);
  if (!transfer) return;

  const candidates = (FinanceState.accounts || []).filter((a) => a.is_active !== false && (!transfer.to_currency || a.currency === transfer.to_currency));
  const matchResult = await FinanceCommand.confirmAction({
    title: "Match in-transit transfer",
    consequence: `Match in-transit transfer #${transferId} (${transfer.from_amount} ${transfer.from_currency}) to a destination company bank account.`,
    actionLabel: "Match transfer",
    severity: "warning",
    actionClass: "btn btn-fill",
    summary: `<label for="matchTransferTargetAccount" style="display:block;margin-bottom:6px;">Destination company bank account</label>` +
      `<select id="matchTransferTargetAccount" class="form-control">` +
      candidates.map((a) => `<option value="${escapeHtml(a.id)}">${escapeHtml(a.account_name)} (${escapeHtml(a.currency)})</option>`).join("") +
      `</select>`,
  });
  if (!matchResult.confirmed) return;
  const targetAccountId = (document.getElementById("matchTransferTargetAccount") || {}).value;
  if (!targetAccountId) return;

  try {
    await FinanceApi.matchTransfer(transferId, {
      target_account_id: parseInt(targetAccountId, 10),
      received_amount: transfer.to_amount,
      note: "Matched from transfer register",
    });
    toast("In-transit transfer matched and settled successfully!", "fa-solid fa-circle-check");
    FinanceState.accounts = await FinanceApi.getAccounts();
    await loadFinanceTransfers();
  } catch (err) {
    toast("Failed to match transfer: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  }
}


// A wrong transfer is voided, never edited (D-054): one action removes the outflow, inflow and fee rows and restores both balances.
async function voidFinanceTransfer(transferId) {
  const transfer = (FinanceState.transfers || []).find((t) => t.id === transferId);
  if (!transfer) return;
  const fromName = transfer.from_account_name || "External";
  const toName = transfer.to_account_name || "External";
  const result = await FinanceCommand.confirmAction({
    title: "Void this transfer?",
    consequence: `Removes every ledger entry of this transfer (both accounts and any fee) and restores the balances. The transfer is then hidden from the list and cannot be matched or reused. To correct it, enter the right transfer afterwards.`,
    summary: `<strong>${escapeHtml(fromName)} &rarr; ${escapeHtml(toName)}</strong><br>${escapeHtml(FinanceFormat.formatMoney(Math.abs(transfer.from_amount || 0), transfer.from_currency))} on ${escapeHtml(transfer.date)}`,
    actionLabel: "Void transfer",
    requireReason: true,
  });
  if (!result.confirmed) return;
  try {
    await FinanceApi.voidTransfer(transferId, result.reason);
    toast("Transfer voided. Both account balances were restored.", "fa-solid fa-circle-check");
    FinanceState.accounts = await FinanceApi.getAccounts();
    if (_activeWorkspaceAccountId) {
      await openAccountWorkspace(_activeWorkspaceAccountId, "activity");
    }
    await loadFinanceTransfers();
  } catch (err) {
    toast("Could not void the transfer: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  }
}
window.voidFinanceTransfer = voidFinanceTransfer;

// Window exports for Accounts, Categories, Payment Types, Ledger, Transfers
window.switchFinanceAccountsSubTab = switchFinanceAccountsSubTab;
window.loadFinanceAccounts = loadFinanceAccounts;
window.filterCompanyBankAccounts = filterCompanyBankAccounts;
window.onCompanyAccountTypeChange = onCompanyAccountTypeChange;
window.openAddCompanyBankAccountModal = openAddCompanyBankAccountModal;
window.openEditCompanyBankAccountModal = openEditCompanyBankAccountModal;
window.saveCompanyBankAccount = saveCompanyBankAccount;
window.toggleCompanyBankAccountActive = toggleCompanyBankAccountActive;
window.loadFinanceCategories = loadFinanceCategories;
window.filterFinanceCategories = filterFinanceCategories;
window.filterFinanceCategoriesByKind = filterFinanceCategoriesByKind;
window.openAddFinanceCategoryModal = openAddFinanceCategoryModal;
window.openEditFinanceCategoryModal = openEditFinanceCategoryModal;
window.saveFinanceCategory = saveFinanceCategory;
window.toggleFinanceCategoryActive = toggleFinanceCategoryActive;
window.loadFinancePaymentTypes = loadFinancePaymentTypes;
window.filterFinancePaymentTypes = filterFinancePaymentTypes;
window.openAddFinancePaymentTypeModal = openAddFinancePaymentTypeModal;
window.openEditFinancePaymentTypeModal = openEditFinancePaymentTypeModal;
window.saveFinancePaymentType = saveFinancePaymentType;
window.toggleFinancePaymentTypeActive = toggleFinancePaymentTypeActive;
window.viewAccountLedger = viewAccountLedger;
window.closeAccountLedger = closeAccountLedger;
window.loadAccountTransactions = loadAccountTransactions;
window.filterAccountLedger = filterAccountLedger;
window.setTxPayeeType = setTxPayeeType;
window.onLedgerPeriodChange = onLedgerPeriodChange;
window.onLedgerAccountSelectChange = onLedgerAccountSelectChange;
window.onAccountCurrencyFilterChange = onAccountCurrencyFilterChange;
window.filterAccountLedgerDirection = filterAccountLedgerDirection;
window.togglePettyLedgerView = togglePettyLedgerView;
window.openAddFinanceTransactionModal = openAddFinanceTransactionModal;
window.openEditFinanceTransactionModal = openEditFinanceTransactionModal;
window.saveFinanceTransaction = saveFinanceTransaction;
window.confirmDeleteFinanceTransaction = confirmDeleteFinanceTransaction;
window.loadFinanceTransfers = loadFinanceTransfers;
window.filterFinanceTransfers = filterFinanceTransfers;
window.filterFinanceTransferType = filterFinanceTransferType;
window.openRecordFinanceTransferModal = openRecordFinanceTransferModal;
window.closeFinanceTransferModal = closeFinanceTransferModal;
window.onTransferTypeChanged = onTransferTypeChanged;
window.onTransferAccountSelected = onTransferAccountSelected;
window.recalcTransferAmounts = recalcTransferAmounts;
window.saveFinanceTransfer = saveFinanceTransfer;
window.openAccountWorkspace = openAccountWorkspace;
window.closeAccountWorkspace = closeAccountWorkspace;
window.revealWorkspaceAccountNumber = revealWorkspaceAccountNumber;
window.switchWorkspaceTab = switchWorkspaceTab;
window.saveWorkspaceAccountSettings = saveWorkspaceAccountSettings;
window.workspaceRecordTransaction = workspaceRecordTransaction;
window.workspaceTransfer = workspaceTransfer;
window.workspaceImportStatement = workspaceImportStatement;
window.setTransactionEntryType = setTransactionEntryType;
window.onTxCurrencyChanged = onTxCurrencyChanged;
window.updateTransactionPreview = updateTransactionPreview;
window.updateTransferPreview = updateTransferPreview;
window.matchInTransitTransfer = matchInTransitTransfer;
window.filterWorkspaceLedger = filterWorkspaceLedger;
window.filterWorkspaceLedgerDirection = filterWorkspaceLedgerDirection;
window.onTxPayeeTypeChanged = onTxPayeeTypeChanged;
window.onTxVendorSelected = onTxVendorSelected;
window.onTxEmployeeSelected = onTxEmployeeSelected;
window.onTxCustomerSelected = onTxCustomerSelected;
window.onTxLinkedBillSelected = onTxLinkedBillSelected;
window.onTxLinkedInvoiceSelected = onTxLinkedInvoiceSelected;
window.checkTransactionDuplicateSettlement = checkTransactionDuplicateSettlement;
window.linkDuplicateCandidate = linkDuplicateCandidate;
window.dismissDuplicateWarning = dismissDuplicateWarning;
window.openGlobalFinanceTransactionModal = openGlobalFinanceTransactionModal;
window.onGlobalTxAccountSelected = onGlobalTxAccountSelected;

// ==========================================
// Balance checkpoints for partial-visibility accounts (X2, D-028)
// ==========================================
async function openAccountCheckpointModal(accountId) {
  document.getElementById("fCheckpointAccountId").value = accountId;
  const acc = (FinanceState.accounts || []).find((a) => a.id === Number(accountId));
  document.getElementById("accountCheckpointModalSubtitle").textContent = acc
    ? `${acc.account_name}: record the balance you can see at the bank. The difference from the ledger is shown, never posted.`
    : "Record the balance you can see at the bank.";
  document.getElementById("fCheckpointDate").value = new Date().toISOString().split("T")[0];
  document.getElementById("fCheckpointBalance").value = "";
  document.getElementById("fCheckpointNote").value = "";
  openModal("accountCheckpointModal");
  await _renderAccountCheckpoints(accountId);
}

async function _renderAccountCheckpoints(accountId) {
  const list = document.getElementById("accountCheckpointList");
  if (!list) return;
  try {
    const items = await FinanceApi.getAccountCheckpoints(accountId);
    const acc = (FinanceState.accounts || []).find((a) => a.id === Number(accountId));
    const cur = acc ? (acc.currency || "USD") : "USD";
    list.innerHTML = items.map((c) => `<li class="fv-scan-item" data-checkpoint-id="${c.id}"><span class="fv-scan-item__name">${FinanceUI.esc(FinanceUI.formatDate(c.date))} &middot; ${FinanceUI.esc(FinanceUI.plainNumber(c.balance, cur))}${c.note ? ` &middot; ${FinanceUI.esc(c.note)}` : ""}</span><span class="fv-scan-item__size">${Number(c.unrecorded_difference) === 0 ? "No difference" : `Unrecorded ${FinanceUI.esc(FinanceUI.plainNumber(c.unrecorded_difference, cur))}`}</span></li>`).join("");
  } catch (err) {
    toast("Failed to load checkpoints: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  }
}

async function saveAccountCheckpoint() {
  const accountId = document.getElementById("fCheckpointAccountId").value;
  const ok = FinanceForm.validateRequiredFields("accountCheckpointModal", [
    { id: "fCheckpointDate", label: "Date" },
    { id: "fCheckpointBalance", label: "Observed balance" },
  ]);
  if (!ok) return;
  const btn = document.getElementById("accountCheckpointSaveBtn");
  if (btn) btn.disabled = true;
  try {
    await FinanceApi.createAccountCheckpoint(accountId, {
      date: document.getElementById("fCheckpointDate").value,
      balance: parseFloat(document.getElementById("fCheckpointBalance").value),
      note: document.getElementById("fCheckpointNote").value.trim() || null,
    });
    toast("Checkpoint recorded. No ledger entry was posted.", "fa-solid fa-circle-check");
    await _renderAccountCheckpoints(accountId);
    FinanceState.accounts = await FinanceApi.getAccounts();
    renderFinanceAccounts(FinanceState.accounts);
  } catch (err) {
    toast(err.message || "Failed to record checkpoint", "fa-solid fa-triangle-exclamation");
  } finally {
    if (btn) btn.disabled = false;
  }
}

window.openAccountCheckpointModal = openAccountCheckpointModal;
window.saveAccountCheckpoint = saveAccountCheckpoint;

// ==========================================
// Yearly opening balances (BI-1, D-043): owner-entered opening per account and fiscal year
// ==========================================
function _canWriteYearOpenings() {
  return typeof SessionInfo === "undefined" || SessionInfo.hasPermission("finance.account.write");
}

async function openAccountYearOpeningsModal(accountId) {
  document.getElementById("fYearOpeningAccountId").value = accountId;
  const acc = (FinanceState.accounts || []).find((a) => a.id === Number(accountId));
  document.getElementById("accountYearOpeningsModalSubtitle").textContent = acc
    ? `${acc.account_name} (${acc.currency || "USD"}): enter the balance at the start of January 1 for each year. It is compared with the previous year's calculated closing.`
    : "Enter the balance at the start of January 1 for each year.";
  cancelAccountYearOpeningEdit();
  openModal("accountYearOpeningsModal");
  await _renderAccountYearOpenings(accountId);
}

async function _renderAccountYearOpenings(accountId) {
  const body = document.getElementById("accountYearOpeningsBody");
  if (!body) return;
  try {
    const data = await FinanceApi.getAccountYearOpenings(accountId);
    const cur = data.currency || "USD";
    const canWrite = _canWriteYearOpenings();
    const esc = FinanceUI.esc;
    const money = (v) => esc(FinanceUI.plainNumber(v, cur));
    body.innerHTML = [...(data.items || [])].sort((a, b) => b.fiscal_year - a.fiscal_year).map((i) => {
      const differs = i.entered && i.variance !== null && Math.abs(Number(i.variance)) > 0.005;
      const sourceLabel = i.entered ? "" : (i.source === "carried_forward" ? "Carried forward" : "From account opening");
      const diffCell = !i.entered
        ? "–"
        : differs
          ? `<span class="fv-note fv-note--warn" data-year-opening-diff>${Number(i.variance) > 0 ? "+" : ""}${money(i.variance)}</span><div class="helper">Differs from the previous year's closing by ${money(Math.abs(i.variance))}. Add a note to explain it (optional).</div>`
          : `<span class="fv-note" data-year-opening-diff>${money(0)}</span>`;
      const actions = canWrite
        ? (i.entered
          ? `<button type="button" class="btn btn-sm btn-year-opening-edit" onclick="editAccountYearOpening(${i.fiscal_year})">Edit</button> <button type="button" class="btn btn-sm btn-year-opening-remove" onclick="removeAccountYearOpening(${i.fiscal_year})">Remove</button>`
          : `<button type="button" class="btn btn-sm btn-year-opening-set" onclick="editAccountYearOpening(${i.fiscal_year})">Set opening</button>`)
        : "";
      return `<tr data-year="${i.fiscal_year}" data-entered="${i.entered}" class="${i.entered ? "" : "fv-row--muted"}">
        <td data-label="Year"><strong>${i.fiscal_year}</strong>${sourceLabel ? `<div class="helper">${esc(sourceLabel)}</div>` : ""}</td>
        <td class="cell-money" data-label="Opening">${money(i.opening)}</td>
        <td class="cell-money" data-label="Calculated from previous year">${money(i.previous_closing)}</td>
        <td class="cell-money" data-label="Difference">${diffCell}</td>
        <td data-label="Note">${esc(i.note || "")}</td>
        <td data-label="Actions">${actions}</td>
      </tr>`;
    }).join("");
    const before = document.getElementById("accountYearOpeningsBeforeBase");
    if (before) {
      const n = Number(data.transactions_before_first_base || 0);
      before.style.display = n ? "" : "none";
      before.textContent = n ? `${n} transaction(s) are dated before the first opening.` : "";
    }
    body._items = data.items || [];
  } catch (err) {
    toast("Failed to load yearly opening balances: " + (err.message || err), "fa-solid fa-triangle-exclamation");
  }
}

function editAccountYearOpening(year) {
  const body = document.getElementById("accountYearOpeningsBody");
  const item = ((body && body._items) || []).find((i) => i.fiscal_year === Number(year));
  document.getElementById("fYearOpeningYear").value = year;
  document.getElementById("fYearOpeningBalance").value = item ? Number(item.opening).toFixed(2) : "";
  document.getElementById("fYearOpeningNote").value = item && item.entered ? (item.note || "") : "";
  document.getElementById("fYearOpeningBalanceLabel").innerHTML = `Opening balance ${year} <span class="req">*</span>`;
  document.getElementById("accountYearOpeningEditor").style.display = "";
  document.getElementById("accountYearOpeningSaveBtn").style.display = "";
  document.getElementById("accountYearOpeningCancelBtn").style.display = "";
  document.getElementById("fYearOpeningBalance").focus();
}

function cancelAccountYearOpeningEdit() {
  ["accountYearOpeningEditor", "accountYearOpeningSaveBtn", "accountYearOpeningCancelBtn"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.style.display = "none";
  });
}

async function saveAccountYearOpening() {
  const accountId = document.getElementById("fYearOpeningAccountId").value;
  const year = document.getElementById("fYearOpeningYear").value;
  const ok = FinanceForm.validateRequiredFields("accountYearOpeningsModal", [{ id: "fYearOpeningBalance", label: "Opening balance" }]);
  if (!ok) return;
  const btn = document.getElementById("accountYearOpeningSaveBtn");
  if (btn) btn.disabled = true;
  try {
    await FinanceApi.setAccountYearOpening(accountId, year, {
      opening_balance: parseFloat(document.getElementById("fYearOpeningBalance").value),
      note: document.getElementById("fYearOpeningNote").value.trim() || null,
    });
    toast(`Opening balance for ${year} saved.`, "fa-solid fa-circle-check");
    cancelAccountYearOpeningEdit();
    await _renderAccountYearOpenings(accountId);
    FinanceState.accounts = await FinanceApi.getAccounts();
    renderFinanceAccounts(FinanceState.accounts);
  } catch (err) {
    toast(err.message || "Failed to save the opening balance", "fa-solid fa-triangle-exclamation");
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function removeAccountYearOpening(year) {
  const accountId = document.getElementById("fYearOpeningAccountId").value;
  const result = await FinanceCommand.confirmAction({
    title: `Remove the ${year} opening balance`,
    summary: `Year ${year}`,
    consequence: "The year goes back to the previous year's calculated closing (carried forward). Transactions are not changed.",
    actionLabel: "Remove opening",
    actionClass: "btn btn-danger",
    requireReason: false,
    severity: "warning",
  });
  if (!result.confirmed) return;
  try {
    await FinanceApi.deleteAccountYearOpening(accountId, year);
    toast(`Opening balance for ${year} removed.`, "fa-solid fa-circle-check");
    cancelAccountYearOpeningEdit();
    await _renderAccountYearOpenings(accountId);
    FinanceState.accounts = await FinanceApi.getAccounts();
    renderFinanceAccounts(FinanceState.accounts);
  } catch (err) {
    toast(err.message || "Failed to remove the opening balance", "fa-solid fa-triangle-exclamation");
  }
}

window.openAccountYearOpeningsModal = openAccountYearOpeningsModal;
window.editAccountYearOpening = editAccountYearOpening;
window.cancelAccountYearOpeningEdit = cancelAccountYearOpeningEdit;
window.saveAccountYearOpening = saveAccountYearOpening;
window.removeAccountYearOpening = removeAccountYearOpening;

