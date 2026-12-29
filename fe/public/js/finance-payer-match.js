// ==========================================
// Sales invoices: payers of Contracts that wait for a customer (BIL-7)
// ==========================================
// Shown only when the platform link is on (in mock mode: &contracts=1) and the person reads customers.
// Matching needs finance.customer.write; without it the window only shows, and the server refuses a save.
const FinancePayers = (() => {
  const REASONS = {
    matched_before: "Matched before",
    tax_number: "Same tax number",
    arabic_name: "Same Arabic name",
    name: "Same name",
    similar_name: "Similar name",
  };
  const NEW = "new";
  const SURE = ["matched_before", "tax_number", "arabic_name", "name"];
  let matches = [];
  let waitingRows = [];
  let view = null; // the open window: what the server sent, and the other customers searched in
  let saving = false;
  let duplicateTimer = null;

  const el = (id) => document.getElementById(id);
  const esc = (v) => FinanceUI.esc(v);
  const can = (key) => typeof SessionInfo === "undefined" || SessionInfo.hasPermission(key);

  function isOn() {
    const query = window.location.search;
    const linked = query.includes("mock=")
      ? new URLSearchParams(query).get("contracts") === "1"
      : typeof SessionInfo !== "undefined" && SessionInfo.isPlatformLinked();
    return linked && can("finance.customer.read");
  }

  const money = (row) => FinanceFormat.formatMoney(Number(row.amount_before_tax), row.currency);
  const who = (row) => [row.asked_by, row.asked_at ? FinanceUI.formatDate(row.asked_at.slice(0, 10)) : ""].filter(Boolean).join(", ");

  async function load() {
    const button = el("financeMatchedPayersBtn");
    const template = el("financeWaitingTemplate");
    if (!button || !template) return;
    if (!isOn()) {
      el("financeWaitingPayers")?.remove();
      button.style.display = "none";
      return;
    }
    if (!el("financeWaitingPayers")) template.before(template.content.cloneNode(true));
    try {
      const [waiting, found] = await Promise.all([FinanceApi.getWaitingPayers(), FinanceApi.getPayerMatches()]);
      matches = found || [];
      renderWaiting(waiting || []);
      button.style.display = matches.length ? "" : "none";
    } catch (err) {
      console.error("Failed to load waiting payers:", err);
      showToast(describeLoadFailure("requests from Contracts", err), "error");
    }
  }

  function renderWaiting(rows) {
    waitingRows = rows;
    el("financeWaitingPayers").style.display = rows.length ? "" : "none";
    if (!rows.length) return;
    el("financeWaitingCount").textContent = rows.length === 1
      ? "1 request from Contracts waits for a customer."
      : `${rows.length} requests from Contracts wait for a customer.`;
    const write = can("finance.customer.write");
    el("financeWaitingTableBody").innerHTML = rows.map((row) => {
      const matched = row.matched_customer;
      const inactive = matched && !matched.is_active;
      const sub = matched
        ? `<span class="fv-note fv-note--warn">Matched to ${esc(matched.name)}${inactive ? ", which is inactive" : ""}; the draft was not made</span>`
        : `<span class="fv-sub">${row.tax_number ? `Tax number ${esc(row.tax_number)}` : "No tax number"}</span>`;
      const again = write && matched && !inactive; // an inactive match opens the window, to choose another
      const label = !write ? "View" : again ? "Make draft" : "Match";
      const action = again ? `FinancePayers.retry(${row.request_id}, ${matched.id}, this)` : `FinancePayers.open(${row.request_id})`;
      const cancelled = row.cancelled
        ? `<span class="fv-note fv-note--warn">Contract cancelled: ${esc(row.cancelled.reason)}</span>` : "";
      const refuse = can("finance.invoice.write")
        ? `<button type="button" class="btn btn-outline btn-refuse-request" onclick="FinancePayers.refuse(${row.request_id})" aria-label="Refuse ${esc(row.payer_name)}, ${esc(row.agreement_number)}">Refuse</button> ` : "";
      return `
      <tr data-request-id="${row.request_id}">
        <td data-label="Payer"><div class="fv-cell-main__text"><span class="fv-strong"><bdi>${esc(row.payer_name)}</bdi></span>${sub}${cancelled}</div></td>
        <td data-label="Contract">${esc(row.agreement_number)}</td>
        <td data-label="Asked">${esc(who(row))}</td>
        <td data-label="Amount before tax" class="cell-money fv-num">${esc(money(row))}</td>
        <td>${refuse}<button type="button" class="btn ${write ? "btn-fill" : "btn-outline"} btn-match-payer" onclick="${action}" aria-label="${esc(label)} ${esc(row.payer_name)}, ${esc(row.agreement_number)}">${esc(label)}</button></td>
      </tr>`;
    }).join("");
  }

  function refuse(requestId) {
    const row = waitingRows.find((r) => r.request_id === requestId);
    if (row) FinanceContracts.openRefusal(requestId, `${row.payer_name} · ${row.agreement_number} · ${money(row)} before tax`, row.cancelled);
  }

  function done(result) {
    const n = result.drafted.length;
    if (result.failed) {
      showToast(`Payer matched. ${result.failed} draft${result.failed === 1 ? " was" : "s were"} not made; the request stays in the list.`, "error");
    } else {
      showToast(n ? `Payer matched. ${n} draft invoice${n === 1 ? "" : "s"} made.` : "Payer matched.", "success");
    }
    loadFinanceInvoices();
  }

  async function retry(requestId, customerId, button) {
    button.disabled = true;
    try {
      done(await FinanceApi.matchPayer(requestId, { customer_id: customerId, expected_customer_id: customerId }));
    } catch (err) {
      showToast(err.message || "The draft was not made.", "error");
      button.disabled = false;
      loadFinanceInvoices(); // the match or the customer may have changed
    }
  }

  // --- the matching window -------------------------------------------------------------------------------------------

  async function open(requestId) {
    try {
      const data = await FinanceApi.getRequestPayer(requestId);
      view = { ...data, others: [] };
    } catch (err) {
      showToast(err.message || "The request could not be opened.", "error");
      return;
    }
    closeModal("payerMatchesModal");
    const write = can("finance.customer.write");
    const payer = view.payer;
    el("payerMatchSubtitle").textContent = `${view.agreement_number} · ${money(view)} before tax`;
    el("payerMatchSent").innerHTML = [
      ["Name", payer.name], ["Arabic name", payer.name_ar], ["Legal name", payer.legal_name],
      ["Tax number", payer.tax_number], ["Address", [payer.address, payer.city].filter(Boolean).join(", ")],
    ].filter(([, value]) => value).map(([label, value]) => `<dt>${esc(label)}</dt><dd><bdi>${esc(value)}</bdi></dd>`).join("");
    el("payerMatchError").style.display = "none";
    el("payerMatchReadOnly").style.display = write ? "none" : "";
    el("payerMatchRemember").style.display = write ? "" : "none";
    el("payerMatchSearchBtn").style.display = write ? "" : "none";
    el("payerMatchSaveBtn").style.display = write ? "" : "none";
    el("payerMatchSearchField").style.display = "none";
    el("payerMatchSearch").innerHTML = '<option value=""></option>';
    el("payerMatchSearch").value = "";
    el("payerNewName").value = payer.name || "";
    el("payerNewLegalName").value = payer.legal_name || (payer.name_ar !== payer.name ? payer.name_ar || "" : "");
    el("payerNewTaxId").value = payer.tax_number || "";
    el("payerNewAddress").value = [payer.address, payer.city].filter(Boolean).join(", ");
    el("payerNewDuplicate").style.display = "none";
    renderChoices(preselected());
    openModal("payerMatchModal");
  }

  // The present match, or the one candidate that is clearly first. A similar name is a guess and two equal candidates
  // are a choice: both are left to the accountant.
  function preselected() {
    const [top, next] = view.candidates;
    if (view.match) {
      const current = view.candidates.find((c) => c.id === view.match.customer_id);
      return current && current.is_active ? String(current.id) : "";
    }
    const sure = top && top.is_active && SURE.includes(top.reason) && !(next && next.reason === top.reason);
    return sure ? String(top.id) : "";
  }

  function choiceHtml(value, title, sub, tag, selected, disabled) {
    return `
      <label class="fv-pick">
        <input type="radio" name="payerChoice" value="${value}" ${selected ? "checked" : ""} ${disabled ? "disabled" : ""} onchange="FinancePayers.choose(this.value)">
        <span class="fv-pick__text"><span class="fv-strong"><bdi>${esc(title)}</bdi></span><span class="fv-sub">${esc(sub)}</span></span>
        ${tag || ""}
      </label>`;
  }

  function renderChoices(selected) {
    const write = can("finance.customer.write");
    const current = view.match ? view.match.customer_id : null;
    const rows = [...view.candidates, ...view.others].map((c) => {
      const about = [
        c.tax_id ? `Tax number ${c.tax_id}` : c.legal_name ? `Legal name ${c.legal_name}` : "",
        c.invoice_count === undefined ? "" : c.invoice_count ? `${c.invoice_count} invoice${c.invoice_count === 1 ? "" : "s"}` : "no invoices yet",
        c.is_active ? "" : "inactive, activate it under Customers",
      ].filter(Boolean).join(" · ");
      const label = c.id === current ? "Current match" : REASONS[c.reason];
      const tone = c.reason === "similar_name" && c.id !== current ? "pill-warning" : "pill-info";
      const tag = label ? `<span class="badge-pill ${esc(tone)}">${esc(label)}</span>` : "";
      return choiceHtml(c.id, c.name, about, tag, String(c.id) === selected, !write || !c.is_active);
    });
    if (write) {
      rows.push(choiceHtml(NEW, "Create a new customer", "Filled from the details above; you can correct them before saving", "", selected === NEW, false));
    } else if (!rows.length) {
      rows.push('<p class="fv-sub">No customer looks like this payer.</p>');
    }
    el("payerMatchChoices").innerHTML = rows.join("");
    choose(selected);
  }

  const chosen = () => (document.querySelector('input[name="payerChoice"]:checked') || {}).value || "";

  function choose(value) {
    el("payerNewFields").style.display = value === NEW ? "" : "none";
    el("payerMatchSaveBtn").disabled = !value;
    el("payerMatchSaveBtn").textContent = value === NEW ? "Create and use" : "Use this customer";
    if (value === NEW) checkDuplicate();
  }

  // The warning of the Customers page, for the customer about to be created
  function checkDuplicate() {
    clearTimeout(duplicateTimer);
    duplicateTimer = setTimeout(async () => {
      const banner = el("payerNewDuplicate");
      try {
        const res = await FinanceApi.checkDuplicateCustomers({
          name: el("payerNewName").value.trim(),
          legal_name: el("payerNewLegalName").value.trim(),
          tax_id: el("payerNewTaxId").value.trim(),
        });
        const found = Array.isArray(res) ? res : (res && res.candidates) || [];
        banner.style.display = found.length ? "" : "none";
        if (found.length) {
          banner.textContent = `Possible duplicate: "${found[0].name}" matches on ${String(found[0].matched_field).replace("_", " ")}.`;
        }
      } catch (err) {
        console.warn("Failed duplicate check:", err);
      }
    }, 250);
  }

  async function search() {
    el("payerMatchSearchBtn").style.display = "none";
    el("payerMatchSearchField").style.display = "";
    const select = el("payerMatchSearch");
    select.dataset.hvState = "loading";
    try {
      const customers = await FinanceApi.getCustomers({ is_active: true });
      delete select.dataset.hvState;
      view.customers = customers;
      select.innerHTML = '<option value=""></option>' + customers.map(_invoiceCustomerOptionHtml).join("");
      const field = el("payerMatchSearchSearch");
      if (field) field.focus();
    } catch (_) {
      select.dataset.hvState = "error";
    }
  }

  function pickSearched(value) {
    const found = (view.customers || []).find((c) => String(c.id) === value);
    if (!found) return;
    if (![...view.candidates, ...view.others].some((c) => c.id === found.id)) {
      view.others.push({ id: found.id, name: found.name, legal_name: found.legal_name, tax_id: found.tax_id, is_active: true });
    }
    renderChoices(value);
  }

  async function save() {
    const value = chosen();
    if (!value || saving) return;
    const body = { expected_customer_id: view.match ? view.match.customer_id : null };
    if (value === NEW) {
      const name = el("payerNewName").value.trim();
      if (!name) return showError("Enter the customer's name.");
      body.new_customer = {
        name,
        legal_name: el("payerNewLegalName").value.trim() || null,
        tax_id: el("payerNewTaxId").value.trim() || null,
        billing_address: el("payerNewAddress").value.trim() || null,
        default_currency: view.currency,
      };
    } else {
      body.customer_id = Number(value);
    }
    saving = true;
    el("payerMatchSaveBtn").disabled = true;
    try {
      const result = await FinanceApi.matchPayer(view.request_id, body);
      closeModal("payerMatchModal");
      done(result);
    } catch (err) {
      if (err.status === 409) { // someone else matched it: show the list and the window as they are now
        loadFinanceInvoices();
        await open(view.request_id);
      } else {
        el("payerMatchSaveBtn").disabled = false;
      }
      showError(err.message || "The payer was not matched.");
    } finally {
      saving = false;
    }
  }

  function showError(message) {
    const box = el("payerMatchError");
    box.textContent = message;
    box.style.display = "";
    box.scrollIntoView({ block: "nearest" });
  }

  // --- remembered payers ---------------------------------------------------------------------------------------------

  function openMatches() {
    const write = can("finance.customer.write");
    el("payerMatchesTableBody").innerHTML = matches.map((m) => `
      <tr>
        <td data-label="Payer"><span class="fv-strong"><bdi>${esc(m.payer_name || "—")}</bdi></span></td>
        <td data-label="Customer"><bdi>${esc(m.customer_name)}</bdi></td>
        <td>${m.request_id && write ? `<button type="button" class="btn btn-outline btn-change-match" onclick="FinancePayers.open(${m.request_id})" aria-label="Change the customer of ${esc(m.payer_name)}">Change</button>` : ""}</td>
      </tr>`).join("");
    openModal("payerMatchesModal");
  }

  return { refuse, load, open, retry, choose, checkDuplicate, search, pickSearched, save, openMatches };
})();
window.FinancePayers = FinancePayers;
