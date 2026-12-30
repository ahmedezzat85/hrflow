/**
 * fe/api/finance/billing-api.js
 * Finance API - Billing from Contracts (BIL-7: matching a payer to a customer; BIL-2a: refusing; BIL-5: reissuing; BIL-3d: linking; BIL-6: the daily check), with its mock.
 * In mock mode Contracts is off, as with the platform link off; `&contracts=1` turns it on with made-up requests.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  // The same spelling rules as be/finance/name_match.py
  const _fold = (text) => String(text || "").toLowerCase().normalize("NFKD")
    .replace(/[\u0300-\u036f\u0640\u064b-\u065f\u0670]/g, "")
    .replace(/\u0671/g, "\u0627").replace(/[\u0649\u06cc]/g, "\u064a").replace(/\u0629/g, "\u0647").replace(/\u06a9/g, "\u0643")
    .replace(/[\u0660-\u0669\u06f0-\u06f9]/g, (d) => String(d.charCodeAt(0) & 15));
  const _letters = (text) => text.replace(/[^\p{L}\p{N}]/gu, "");
  const _nameKey = (name) => _letters(_fold(name).replace(/\b(inc|llc|corp|corporation|ltd|limited|co|partners)\b/g, ""));
  const _similar = (a, b) => Math.min(a.length, b.length) >= 5 && (a.includes(b) || b.includes(a));
  // Whole, Latin part alone and Arabic part alone: a bilingual name is found by either half
  const _nameKeys = (name) => {
    const folded = _fold(name).replace(/\b(inc|llc|corp|corporation|ltd|limited|co|partners)\b/g, "");
    const latin = folded.replace(/[^a-z0-9]/g, "");
    const arabic = folded.replace(/[^\u0621-\u064a\u0671-\u06d3]/g, "");
    return [_letters(folded), /^\d*$/.test(latin) ? "" : latin, arabic].filter(Boolean);
  };
  root.FinanceNameKeys = _nameKeys; // the duplicate check's mock uses it too

  const _seed = () => {
    if (FinanceMockState.billingRequests) return;
    const today = new Date().toISOString().slice(0, 10);
    const request = (id, number, payer, amount) => ({
      id, agreement_number: number, state: "waiting_payer", currency: "EGP", amount, client_name: "Example Hospital",
      asked_by: "Dina Sami", asked_at: `${today}T09:30:00Z`,
      payer: { name: "", name_ar: null, legal_name: null, tax_number: null, address: null, city: null, ...payer },
    });
    FinanceMockState.billingRequests = [
      request(1, "AGR-2026-0323", { id: "payer-atlas", name: "Atlas Health Trade", tax_number: "300-112-455" }, "41000.00"),
      request(2, "AGR-2026-0326", { id: "payer-nour", name: "مركز النور للأشعة", address: "14 Example Street, Giza" }, "18000.00"),
      request(3, "AGR-2026-0329", { id: "payer-nour", name: "مركز النور للأشعة", address: "14 Example Street, Giza" }, "2500.00"),
    ];
    FinanceMockState.payerMatches = {};
    const customer = (id, fields) => ({
      id, legal_name: null, contact_email: null, contact_phone: null, tax_id: null, billing_address: null,
      country: "Egypt", default_currency: "EGP", payment_terms_days: 30, is_active: true, ...fields,
    });
    FinanceMockState.customers.push(
      customer(101, { name: "مركز النور للاشعه", tax_id: "300-778-120" }),
      customer(102, { name: "Al Nour Imaging", legal_name: "مركز النور" }),
    );
  };

  const _can = (key) => typeof SessionInfo === "undefined" || SessionInfo.hasPermission(key);
  const _require = (key) => {
    if (!_can(key)) {
      const e = new Error(`Permission denied: '${key}' required`);
      e.status = 403;
      throw e;
    }
  };
  const _request = (id) => {
    const found = (FinanceMockState.billingRequests || []).find((r) => r.id === Number(id));
    if (!found) throw new Error("Billing request not found");
    return found;
  };
  const _customer = (id) => FinanceMockState.customers.find((c) => c.id === Number(id));
  const _summary = (r) => ({
    request_id: r.id, agreement_number: r.agreement_number, client_name: r.client_name, payer_name: r.payer.name,
    tax_number: r.payer.tax_number, asked_by: r.asked_by, asked_at: r.asked_at, amount_before_tax: r.amount,
    currency: r.currency, cancelled: r.cancelled || null,
  });
  const _matched = (payerId) => {
    const match = FinanceMockState.payerMatches[payerId];
    if (!match) return null;
    const customer = _customer(match.customer_id);
    return { id: customer.id, name: customer.name, is_active: customer.is_active !== false };
  };

  const _candidates = (payer, include) => {
    const order = ["tax_number", "arabic_name", "name", "similar_name", null];
    const tax = _letters(_fold(payer.tax_number));
    const values = [payer.name, payer.name_ar, payer.legal_name].filter(Boolean);
    const keys = values.flatMap(_nameKeys);
    const names = values.map(_nameKey).filter(Boolean);
    const found = [];
    FinanceMockState.customers.forEach((c) => {
      const theirs = [_nameKey(c.name), _nameKey(c.legal_name)].filter(Boolean);
      const same = names.filter((n) => theirs.includes(n)); // whole names
      let reason;
      if (tax && tax === _letters(_fold(c.tax_id))) reason = "tax_number";
      else if (same.length) reason = same.some((k) => /[\u0600-\u06ff]/.test(k)) ? "arabic_name" : "name";
      // one half of a bilingual name, or a near one: a guess
      else if ([c.name, c.legal_name].flatMap(_nameKeys).some((k) => keys.includes(k))
        || names.some((n) => theirs.some((t) => _similar(n, t)))) reason = "similar_name";
      else if (c.id === include) reason = null;
      else return;
      const issued = (FinanceMockState.invoices || []).filter((i) => i.customer_id === c.id && !["draft", "void"].includes(i.status));
      found.push({ id: c.id, name: c.name, legal_name: c.legal_name, tax_id: c.tax_id, is_active: c.is_active !== false, invoice_count: issued.length, reason });
    });
    return found.sort((a, b) => order.indexOf(a.reason) - order.indexOf(b.reason));
  };

  // FinanceMockState.failDraftFor: request ids whose draft fails, so the "draft was not made" states can be seen
  const _draft = (r, customer) => {
    if ((FinanceMockState.failDraftFor || []).includes(r.id)) throw new Error("Draft not made");
    const id = Math.max(0, ...FinanceMockState.invoices.map((i) => i.id)) + 1;
    const issued = new Date().toISOString().slice(0, 10);
    const amount = Number(r.amount);
    const tax = r.currency === "EGP" ? Math.round(amount * 14) / 100 : 0;
    const invoice = {
      id, customer_id: customer.id, customer_name: customer.name, invoice_number: `DRAFT-${r.id}`,
      issue_date: issued, due_date: issued, status: "draft", currency: r.currency, subtotal: amount, vat_rate: tax ? 14 : 0,
      tax_amount: tax, total: amount + tax, amount_paid: 0, balance: amount + tax, withholding_tax_rate: 0,
      contract: { request_id: r.id, agreement_number: r.agreement_number, client_name: r.client_name, asked_by: r.asked_by, asked_at: r.asked_at, state: "drafted", cancelled: r.cancelled || null, reissuable: true },
      lines: [{ id, invoice_id: id, description: `Support, ${r.client_name}`, quantity: 1, unit_price: amount, line_total: amount }],
    };
    FinanceMockState.invoices.push(invoice);
    r.state = "drafted";
    return invoice.invoice_number;
  };

  // The daily check (BIL-6). `&contractsDown=1`: a check cannot read Contracts. A difference that was sent again agrees
  // at the next check.
  const _differences = () => {
    if (FinanceMockState.billingDifferences) return FinanceMockState.billingDifferences;
    const ago = (days) => new Date(Date.now() - days * 86400000).toISOString();
    const side = (status, total) => ({ status, number: null, total: total || null, currency: total ? "EGP" : null });
    const row = (id, kind, what, number, client, contracts, finance, days) => ({
      id, kind, what, agreement_number: number, client_name: client, contracts, finance, since: ago(days), can_send: true,
    });
    const at = new Date();
    at.setHours(6, 0, 0, 0);
    return (FinanceMockState.billingDifferences = {
      differences: [
        row(1, "missing_in_finance", null, "AGR-2026-0324", "Harbor Line Hospital", side("asked", "54000.00"), side(null), 1),
        row(2, "state_differs", "payment_not_shown", "AGR-2026-0323", "Sunfield Scan Center", side("sent"), side("paid"), 0),
        row(3, "message_parked", null, "AGR-2026-0287", "Cedar Gate Hospital", side("sent"), side("void"), 2),
      ],
      last_good_check: at.toISOString(),
      last_check: { ok: true, at: at.toISOString(), error: null },
      sent: [],
    });
  };
  const _listed = () => {
    const { differences, last_good_check, last_check } = _differences();
    return { differences: differences.map((d) => ({ ...d })), last_good_check, last_check: { ...last_check } };
  };

  // BIL-3d: imported contracts that ask to be linked. Each names an invoice by its number.
  const _seedLinks = () => {
    _seed();
    if (FinanceMockState.linkRequests) return;
    const today = new Date().toISOString().slice(0, 10);
    const sent = (FinanceMockState.invoices || []).find((i) => i.status === "sent" && !i.contract);
    const ask = (id, number, invoiceNumber, payer, currency) => ({
      id, agreement_number: number, client_name: "Example Scan Center", payer_name: payer, invoice_number: invoiceNumber,
      currency, amount_before_tax: null, asked_by: "Dina Sami", asked_at: `${today}T09:30:00Z`, cancelled: null, state: "waiting_link",
    });
    FinanceMockState.linkRequests = [
      ask(51, "AGR-2026-0311", sent.invoice_number, sent.customer_name, sent.currency),
      ask(52, "AGR-2026-0312", "INV-EXAMPLE-404", "Example Imaging", "EGP"),
    ];
  };
  const _linkRequest = (id) => (FinanceMockState.linkRequests || []).find((r) => r.id === Number(id));
  const _linkSummary = (r) => ({
    request_id: r.id, agreement_number: r.agreement_number, client_name: r.client_name, payer_name: r.payer_name,
    invoice_number: r.invoice_number, currency: r.currency, amount_before_tax: r.amount_before_tax, asked_by: r.asked_by,
    asked_at: r.asked_at, cancelled: r.cancelled,
  });

  const FinanceBillingApi = {
    async getBillingDifferences() {
      if (_isMock()) {
        _seed();
        _require("finance.invoice.read");
        return _listed();
      }
      return apiRequest("GET", "/api/finance/billing/differences");
    },
    async checkBillingNow() {
      if (_isMock()) {
        _seed();
        _require("finance.invoice.write");
        const state = _differences();
        const now = new Date().toISOString();
        if (new URLSearchParams(window.location.search).get("contractsDown") === "1") {
          state.last_check = { ok: false, at: now, error: "Contracts could not be reached." };
        } else {
          state.differences = state.differences.filter((d) => !state.sent.includes(d.id));
          state.last_good_check = now;
          state.last_check = { ok: true, at: now, error: null };
        }
        return _listed();
      }
      return apiRequest("POST", "/api/finance/billing/differences/check");
    },
    async sendBillingDifferenceAgain(id) {
      if (_isMock()) {
        _seed();
        _require("finance.invoice.write");
        _differences().sent.push(Number(id));
        return { sent: true };
      }
      return apiRequest("POST", `/api/finance/billing/differences/${id}/send-again`);
    },
    async getWaitingLinks() {
      if (_isMock()) {
        _seedLinks();
        return FinanceMockState.linkRequests.filter((r) => r.state === "waiting_link").map(_linkSummary);
      }
      return apiRequest("GET", "/api/finance/billing/links");
    },
    async getRequestLink(requestId) {
      if (_isMock()) {
        _seedLinks();
        const r = _linkRequest(requestId);
        const found = FinanceMockState.invoices.find((i) => i.invoice_number.toLowerCase() === r.invoice_number.toLowerCase());
        const code = !found ? "unknown_number" : ["draft", "void"].includes(found.status) ? found.status : null;
        const messages = { unknown_number: "Finance has no invoice with this number.", void: "This invoice is void.", draft: "This invoice is still a draft. Issue it first." };
        const warnings = [];
        if (found && found.currency !== r.currency) warnings.push("currency");
        if (found && found.customer_name !== r.payer_name) warnings.push("payer");
        return {
          ..._linkSummary(r), problem: code ? { code, message: messages[code] } : null, warnings, matched_customer: null,
          also_linked: [],
          invoice: found ? { id: found.id, number: found.invoice_number, customer_name: found.customer_name,
            currency: found.currency, total: String(found.total), status: found.status } : null,
        };
      }
      return apiRequest("GET", `/api/finance/billing/requests/${requestId}/link`);
    },
    async linkBillingRequest(requestId, invoiceId, acceptedWarnings = []) {
      if (_isMock()) {
        _seedLinks();
        _require("finance.invoice.write");
        const seen = await this.getRequestLink(requestId);
        const r = _linkRequest(requestId);
        const refuse = (message) => { const error = new Error(message); error.status = 409; throw error; };
        if (r.state !== "waiting_link") refuse("This request no longer waits to be linked.");
        if (seen.problem) refuse(seen.problem.message);
        if (!seen.invoice || seen.invoice.id !== Number(invoiceId)) refuse("This request changed. Open it again.");
        if (seen.warnings.some((w) => !acceptedWarnings.includes(w))) refuse("Check what differs and confirm it. Open the request again.");
        const invoice = FinanceMockState.invoices.find((i) => i.id === Number(invoiceId));
        r.state = "drafted";
        invoice.contract = { request_id: r.id, agreement_number: r.agreement_number, client_name: r.client_name,
          asked_by: r.asked_by, asked_at: r.asked_at, state: "drafted", cancelled: null, reissuable: false, linked: true, also: [] };
        return { request_id: r.id, invoice_id: invoice.id, invoice_number: invoice.invoice_number,
          agreement_number: r.agreement_number, payer_matched: true };
      }
      return apiRequest("POST", `/api/finance/billing/requests/${requestId}/link`,
        { invoice_id: invoiceId, accepted_warnings: acceptedWarnings });
    },
    async getWaitingPayers() {
      if (_isMock()) {
        _seed();
        return FinanceMockState.billingRequests.filter((r) => r.state === "waiting_payer")
          .map((r) => ({ ..._summary(r), matched_customer: _matched(r.payer.id) }));
      }
      return apiRequest("GET", "/api/finance/billing/waiting");
    },
    async getPayerMatches() {
      if (_isMock()) {
        _seed();
        return Object.entries(FinanceMockState.payerMatches).map(([payerId, match]) => {
          const r = [...FinanceMockState.billingRequests].reverse().find((x) => x.payer.id === payerId);
          return { request_id: r.id, payer_name: r.payer.name, tax_number: r.payer.tax_number, customer_id: match.customer_id,
            customer_name: _customer(match.customer_id).name, matched_by: match.matched_by, matched_at: match.matched_at };
        });
      }
      return apiRequest("GET", "/api/finance/billing/matches");
    },
    async getRequestPayer(requestId) {
      if (_isMock()) {
        _seed();
        const r = _request(requestId);
        const match = FinanceMockState.payerMatches[r.payer.id];
        return {
          ..._summary(r), payer: { ...r.payer },
          match: match ? { customer_id: match.customer_id, customer_name: _customer(match.customer_id).name } : null,
          candidates: _candidates(r.payer, match ? match.customer_id : null),
        };
      }
      return apiRequest("GET", `/api/finance/billing/requests/${requestId}/payer`);
    },
    async refuseBillingRequest(requestId, reason) {
      if (_isMock()) {
        _seed();
        _require("finance.invoice.write");
        const r = _linkRequest(requestId) || _request(requestId);
        const invoice = (FinanceMockState.invoices || []).find((i) => i.contract && i.contract.request_id === r.id);
        const fail = (code, message) => { const e = new Error(message); e.status = 409; e.detail = { code, message }; throw e; };
        if (!String(reason || "").trim()) throw new Error("Say what Contracts should change.");
        if (r.state === "refused") fail("already_refused", "This request has already been refused.");
        if (invoice && invoice.status !== "draft" && invoice.status !== "void") fail("invoice_issued", "An issued invoice cannot be refused. Void it instead.");
        if (invoice) {
          Object.assign(invoice, { status: "void", void_reason: reason.trim(), balance: invoice.total });
          Object.assign(invoice.contract, { state: "refused", reissuable: false });
        }
        r.state = "refused";
        return { request_id: r.id, state: r.state, invoice_id: invoice ? invoice.id : null, agreement_number: r.agreement_number };
      }
      return apiRequest("POST", `/api/finance/billing/requests/${requestId}/refuse`, { reason });
    },
    async reissueBillingRequest(requestId, invoiceId) {
      if (_isMock()) {
        _seed();
        _require("finance.invoice.write");
        const fail = (code, message) => { const e = new Error(message); e.status = 409; e.detail = { code, message }; throw e; };
        const mine = FinanceMockState.invoices.filter((i) => i.contract && i.contract.request_id === Number(requestId));
        const old = mine.find((i) => i.id === Number(invoiceId));
        if (mine.length && old !== mine[mine.length - 1]) fail("already_reissued", "This invoice has already been replaced. Reload the list.");
        if (!old || !old.contract.reissuable) fail("not_reissuable", "This request has no invoice that can be made again.");
        if (old.status !== "void") fail("not_void", "Only a voided invoice can be reissued.");
        const customer = _customer(old.customer_id);
        if (customer && customer.is_active === false) fail("customer_inactive", `Customer '${customer.name}' is inactive. Activate it first.`);
        const account = (FinanceMockState.accounts || []).find((a) => a.id === old.expected_bank_account_id && a.is_active !== false);
        const id = Math.max(...FinanceMockState.invoices.map((i) => i.id)) + 1;
        const issued = new Date().toISOString().slice(0, 10);
        const invoice = {
          ...old, id, invoice_number: `DRAFT-${id}`, status: "draft", issue_date: issued, due_date: issued,
          amount_paid: 0, balance: old.total, void_reason: null, voided_by: null, voided_at: null, sent_at: null,
          payment_link: null, notes: "", next_action: "Review & Send to Customer",
          revenue_channel: old.revenue_channel || null, expected_bank_account_id: account ? account.id : null,
          expected_bank_account_name: account ? account.account_name : null, has_bank_discrepancy: false,
          withheld_total: 0, payment_status: "unpaid", is_overdue: false, days_overdue: 0, sent_by: null,
          attachment_count: 0, has_scan: false, import_batch_id: null, vat_obligation_notice: null,
          created_at: new Date().toISOString(), created_by: "Sami Fathy",
          contract: { ...old.contract, voided_by_name: "" },
          lines: old.lines.map((ln) => ({ ...ln, invoice_id: id })),
        };
        old.contract = null; // the request points at the new invoice
        FinanceMockState.invoices.push(invoice);
        return { request_id: Number(requestId), invoice_id: id, invoice_number: invoice.invoice_number,
          previous_number: old.invoice_number };
      }
      return apiRequest("POST", `/api/finance/billing/requests/${requestId}/reissue`, { invoice_id: invoiceId });
    },
    async matchPayer(requestId, body) {
      if (_isMock()) {
        _seed();
        _require("finance.customer.write");
        const r = _request(requestId);
        const match = FinanceMockState.payerMatches[r.payer.id];
        const current = match ? match.customer_id : null;
        const repeat = current !== null && current === body.customer_id;
        if (!repeat && current !== (body.expected_customer_id ?? null)) {
          const e = new Error(match ? `This payer is already matched to '${_customer(current).name}'.` : "The match of this payer changed. Open it again.");
          e.status = 409;
          e.detail = { code: "payer_already_matched", message: e.message };
          throw e;
        }
        let customer;
        if (body.new_customer) {
          const name = String(body.new_customer.name || "").trim();
          if (!name) throw new Error("Enter the customer's name.");
          if (FinanceMockState.customers.some((c) => c.name.toLowerCase() === name.toLowerCase())) {
            throw new Error(`A customer with name '${name}' already exists`);
          }
          customer = { ...body.new_customer, name, id: Math.max(...FinanceMockState.customers.map((c) => c.id)) + 1, is_active: true };
          FinanceMockState.customers.push(customer);
        } else {
          customer = _customer(body.customer_id);
          if (!customer) throw new Error("Customer not found");
          if (customer.is_active === false) throw new Error(`Customer '${customer.name}' is inactive. Activate it first.`);
        }
        FinanceMockState.payerMatches[r.payer.id] = { customer_id: customer.id, matched_by: "Sami Fathy", matched_at: new Date().toISOString() };
        const drafted = [];
        let failed = 0;
        FinanceMockState.billingRequests.filter((x) => x.payer.id === r.payer.id && x.state === "waiting_payer").forEach((x) => {
          try { drafted.push(_draft(x, customer)); } catch (_) { failed += 1; }
        });
        return { customer_id: customer.id, customer_name: customer.name, drafted, failed };
      }
      return apiRequest("POST", `/api/finance/billing/requests/${requestId}/match`, body);
    },
  };

  root.FinanceBillingApi = FinanceBillingApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceBillingApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceBillingApi;
  }
})(typeof window !== "undefined" ? window : globalThis);
