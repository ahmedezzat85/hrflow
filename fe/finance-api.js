/**
 * fe/finance-api.js
 *
 * Aggregated Finance API client bundled from domain modules in fe/api/finance/:
 *   - fe/api/finance/core.js
 *   - fe/api/finance/invoices-api.js
 *   - fe/api/finance/products-api.js
 *   - fe/api/finance/commissions-api.js
 *   - fe/api/finance/revenue-api.js
 *   - fe/api/finance/bills-api.js
 *   - fe/api/finance/accounts-api.js
 *   - fe/api/finance/cheques-api.js
 *   - fe/api/finance/subscriptions-api.js
 *   - fe/api/finance/statements-api.js
 *   - fe/api/finance/reports-api.js
 *   - fe/api/finance/dashboard-api.js
 *   - fe/api/finance/payroll-api.js
 *   - fe/api/finance/statutory-api.js
 *   - fe/api/finance/imports-api.js
 *   - fe/api/finance/billing-api.js
 *
 * DO NOT EDIT THIS BUNDLED FILE DIRECTLY.
 * Make changes inside the corresponding domain file in fe/api/finance/.
 */

/**
 * fe/api/finance/core.js
 * Finance API - Core configuration, shared helpers, base mock state and observability.
 */
(function (root) {
  const _isMock = () => typeof window !== "undefined" && window.location && window.location.search.includes("mock=");
  root._isMock = _isMock;

  // List endpoints cap one response (limit default 50 to 100, max 100 to 500), and the pages filter, sort and
  // paginate on the client. Reading only the first response silently dropped every row after the cap.
  // This follows limit/offset until a short page. A caller that sets its own limit or offset gets exactly that page.
  async function _getAllPages(path, params, pageSize) {
    const base = { ...(params || {}) };
    const urlFor = (p) => { const qs = new URLSearchParams(p).toString(); return qs ? `${path}?${qs}` : path; };
    if (base.limit !== undefined || base.offset !== undefined) return apiRequest("GET", urlFor(base));
    const all = [];
    for (let page = 0; page < 200; page++) { // 200 pages is a runaway guard, far above any real list
      const rows = await apiRequest("GET", urlFor({ ...base, limit: pageSize, offset: page * pageSize }));
      if (!Array.isArray(rows)) return rows;
      all.push(...rows);
      if (rows.length < pageSize) break;
    }
    return all;
  }
  root._getAllPages = _getAllPages;

  function round(val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  }
  root.round = round;

  function _getIdempHeaders(explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  }
  root._getIdempHeaders = _getIdempHeaders;

  // Money-moving requests carry an Idempotency-Key (audit 2026-11, M-4). The same request repeated within 30 seconds
  // (a double submit, a retry after a timeout) reuses its key, so the server returns the first result instead of
  // posting twice; an identical entry made on purpose after that gets a new key.
  const _intentKeys = new Map();
  function _intentHeaders(path, payload) {
    const now = Date.now();
    for (const [k, v] of _intentKeys) if (now - v.at > 30000) _intentKeys.delete(k);
    const id = `${path}|${JSON.stringify(payload === undefined ? null : payload)}`;
    let hit = _intentKeys.get(id);
    if (!hit) {
      const key = (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function")
        ? crypto.randomUUID()
        : `idemp-${now}-${Math.random().toString(36).slice(2, 11)}`;
      hit = { key, at: now };
      _intentKeys.set(id, hit);
    }
    return { "Idempotency-Key": hit.key };
  }
  root._intentHeaders = _intentHeaders;

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});
  if (!FinanceMockState.featureFlags) {
    FinanceMockState.featureFlags = {
    phase1_navigation: true,
    phase2_dashboard_kpis: true,
    phase3_sales_invoicing: true,
    phase4_vendor_payables: true,
    phase5_banking_workspace: true,
    phase6_reconciliation: true,
    phase7_financial_reports: true,
    phase8_guided_payroll: true,
    mobile_priority_ui: true,
  };
  }

  const CoreApi = {
async getFeatureFlags() {
    if (_isMock()) {
      const flags = FinanceMockState.featureFlags || {};
      return {
        status: "success",
        flags: { ...flags },
        rollout_stage: Object.values(flags).every(Boolean) ? "general_availability" : "pilot",
        active_count: Object.values(flags).filter(Boolean).length,
        total_count: Object.keys(flags).length,
      };
    }
    return apiRequest("GET", "/api/finance/feature-flags");
  },

  async updateFeatureFlags(flags) {
    if (_isMock()) {
      FinanceMockState.featureFlags = { ...(FinanceMockState.featureFlags || {}), ...flags };
      return {
        status: "success",
        flags: { ...FinanceMockState.featureFlags },
        message: `Updated ${Object.keys(flags).length} feature flag(s) safely`,
      };
    }
    return apiRequest("PATCH", "/api/finance/feature-flags", { flags });
  },

  async isFeatureEnabled(flagKey) {
    try {
      const res = await this.getFeatureFlags();
      return !!(res && res.flags && res.flags[flagKey]);
    } catch (_) {
      return true;
    }
  },

  async getObservabilityMetrics() {
    if (_isMock()) {
      return {
        status: "success",
        uptime_seconds: 3600.0,
        total_commands: 42,
        failed_commands: 0,
        idempotency_hits: 5,
        avg_latency_ms: 18.5,
        reconciliation_throughput_items_per_sec: 120.0,
        timestamp: new Date().toISOString(),
      };
    }
    return apiRequest("GET", "/api/finance/observability/metrics");
  }
  };

  root.FinanceCoreApi = CoreApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, CoreApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = CoreApi;
  }
})(typeof window !== "undefined" ? window : globalThis);

// Adds the page's book view (X2, D-028) to report params; an explicit params.book wins.
function _withBook(params, page) {
  const p = Object.assign({}, params || {});
  if (!p.book && typeof FinanceBookView !== "undefined") p.book = FinanceBookView.get(page);
  return p;
}
if (typeof window !== "undefined") window._withBook = _withBook;



/**
 * fe/api/finance/invoices-api.js
 * Finance API - Invoices & Receivables domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});
  const _mockProductName = (id) => { const p = id ? (FinanceMockState.products || []).find((x) => x.id === Number(id)) : null; return p ? p.name : null; };

  // D-060: mock of the backend's VAT -> sales-tax obligation sync (one row per issue month and currency, due at quarter end)
  const _mockQuarterEnd = (period) => {
    const y = Number(period.slice(0, 4));
    const endMonth = Math.ceil(Number(period.slice(5, 7)) / 3) * 3;
    return `${y}-${String(endMonth).padStart(2, "0")}-${String(new Date(y, endMonth, 0).getDate()).padStart(2, "0")}`;
  };
  const _mockSyncVat = (inv) => {
    const period = String(inv.issue_date || "").slice(0, 7);
    const currency = String(inv.currency || "").toUpperCase();
    if (period.length !== 7 || !currency) return null;
    const list = FinanceMockState.statutoryObligations || (FinanceMockState.statutoryObligations = []);
    const withVat = (FinanceMockState.invoices || []).filter((i) => i.currency === currency && ["sent", "partially_paid", "paid"].includes(i.status) && String(i.issue_date || "").slice(0, 7) === period && (i.tax_amount || 0) > 0);
    const total = round(withVat.reduce((s, i) => s + (i.tax_amount || 0), 0), 2);
    const note = `VAT from ${withVat.length} ${currency} invoice(s) issued in ${period}`;
    const existing = list.find((o) => o.obligation_type === "sales_tax" && o.period === period && o.source_type === "invoice_tax_line" && o.currency === currency);
    if (!existing) {
      if (total <= 0) return null;
      list.push({
        id: Math.max(0, ...list.map((o) => o.id)) + 1, obligation_type: "sales_tax", period, amount_estimated: total, amount_accrued: total,
        amount_remitted: 0.0, remaining_balance: total, variance_amount: 0.0, variance_note: null, currency, status: "estimated",
        due_date: _mockQuarterEnd(period), source_type: "invoice_tax_line", source_id: null, notes: note,
        created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
      });
      return null;
    }
    if (existing.status !== "estimated") {
      if (round(existing.amount_accrued, 2) === total) return null;
      return `The ${period} sales tax obligation is already ${existing.status} at ${Number(existing.amount_accrued).toFixed(2)} ${currency}, while this month's invoices now carry ${total.toFixed(2)} ${currency} VAT. It was left unchanged: adjust it in the Statutory tracker.`;
    }
    if (total <= 0) {
      list.splice(list.indexOf(existing), 1);
    } else {
      Object.assign(existing, { amount_estimated: total, amount_accrued: total, remaining_balance: total, variance_amount: 0.0, notes: note, updated_at: new Date().toISOString() });
    }
    return null;
  };

  // D-024: withholding is on the net subtotal; received plus withheld settles the invoice
  const _refreshWithholding = (inv) => {
    inv.withholding_tax_rate = Number(inv.withholding_tax_rate || 0);
    inv.withholding_amount = round((inv.subtotal || 0) * inv.withholding_tax_rate / 100, 2);
    inv.expected_to_receive = round((inv.total || 0) - inv.withholding_amount, 2);
  };
  const _liveReceipts = (invId) => FinanceMockState.payments.filter((p) => p.related_invoice_id === invId && !p.is_reversed);
  const _refreshSettlement = (inv) => {
    const live = _liveReceipts(inv.id);
    const cash = live.reduce((s, p) => s + (p.amount || 0), 0);
    const withheld = live.reduce((s, p) => s + (p.withheld_amount || 0), 0);
    inv.amount_paid = round(cash, 2);
    inv.withheld_total = round(withheld, 2);
    inv.balance = Math.max(0, round((inv.total || 0) - cash - withheld, 2));
    return { cash, withheld, settled: cash + withheld };
  };

  if (!FinanceMockState.customers) {
    FinanceMockState.customers = [
    { id: 1, name: "Apex Health Partners", legal_name: "Apex Healthcare Systems LLC", contact_email: "billing@apexhealth.com", contact_phone: "+1 555-0120", tax_id: "US-88992211", billing_address: "100 Medical Center Blvd", country: "United States", default_currency: "USD", payment_terms_days: 30, owner: "Sarah Connor", notes: "Enterprise client", is_active: true },
    { id: 2, name: "BioCare Diagnostics", legal_name: "BioCare International Inc", contact_email: "ap@biocare.org", contact_phone: "+1 555-0144", tax_id: "US-33441199", billing_address: "450 Lab Parkway", country: "United States", default_currency: "USD", payment_terms_days: 30, owner: "Sarah Connor", notes: "Monthly billing", is_active: true },
    { id: 3, name: "CareFirst Health", legal_name: "CareFirst Regional Health Corp", contact_email: "ap@carefirst.org", contact_phone: "+1 555-0199", tax_id: "US-77889900", billing_address: "770 Care Ave", country: "United States", default_currency: "USD", payment_terms_days: 15, owner: "Sarah Connor", notes: "Overdue account", is_active: true },
    { id: 4, name: "Delta Medical", legal_name: "Delta Medical Equipment Ltd", contact_email: "finance@deltamed.com", contact_phone: "+1 555-0177", tax_id: "US-55443322", billing_address: "12 Nile St, Maadi", country: "Egypt", default_currency: "USD", payment_terms_days: 45, owner: "Sarah Connor", notes: "Consulting client", is_active: true },
    { id: 5, name: "Echo Clinics", legal_name: "Echo Clinics Network SAE", contact_email: "billing@echoclinics.com", contact_phone: "+1 555-0155", tax_id: "EG-11223344", billing_address: "5 Tahrir Sq, Cairo", country: "Egypt", default_currency: "USD", payment_terms_days: 30, owner: "Sarah Connor", notes: "Clinical partner", is_active: true },
    { id: 6, name: "Frontier Labs", legal_name: "Frontier Diagnostics Research", contact_email: "info@frontierlabs.com", contact_phone: "+1 555-0111", tax_id: "US-99887766", billing_address: "88 Science Park", country: "United States", default_currency: "USD", payment_terms_days: 60, owner: "Sarah Connor", notes: "Research lab", is_active: true },
  ];
  }

  if (!FinanceMockState.invoices) {
    FinanceMockState.invoices = [
    { id: 1, customer_id: 1, customer_name: "Apex Health Partners", invoice_number: "INV-2026-001", issue_date: "2026-09-01", due_date: "2026-09-30", status: "sent", currency: "USD", expected_bank_account_id: 1, expected_bank_account_name: "Voyance Operating USD", revenue_channel: "overseas_usd", has_bank_discrepancy: false, subtotal: 12500.0, tax_amount: 0.0, total: 12500.0, amount_paid: 0.0, balance: 12500.0, is_overdue: false, days_overdue: 0, next_action: "Awaiting Due Date / Payment", notes: "Q3 PACS Integration Services", created_at: "2026-09-01T08:00:00", lines: [{ id: 1, invoice_id: 1, description: "PACS Integration", quantity: 1, unit_price: 12500.0, line_total: 12500.0 }] },
    { id: 2, customer_id: 2, customer_name: "BioCare Diagnostics", invoice_number: "INV-2026-002", issue_date: "2026-09-05", due_date: "2026-10-05", status: "draft", currency: "USD", expected_bank_account_id: 2, expected_bank_account_name: "Voyance Treasury Reserve", revenue_channel: "intercompany_transfer_us", has_bank_discrepancy: false, subtotal: 8400.0, tax_amount: 0.0, total: 8400.0, amount_paid: 0.0, balance: 8400.0, is_overdue: false, days_overdue: 0, next_action: "Review & Send to Customer", notes: "Monthly DICOM utility SaaS", created_at: "2026-09-05T09:00:00", lines: [{ id: 2, invoice_id: 2, description: "DICOM SaaS", quantity: 6, unit_price: 1400.0, line_total: 8400.0 }] },
    { id: 3, customer_id: 3, customer_name: "CareFirst Health", invoice_number: "INV-2026-003", issue_date: "2026-08-01", due_date: "2026-08-15", status: "sent", currency: "USD", expected_bank_account_id: 1, expected_bank_account_name: "Voyance Operating USD", revenue_channel: "overseas_usd", has_bank_discrepancy: false, subtotal: 10000.0, tax_amount: 0.0, total: 10000.0, amount_paid: 0.0, balance: 10000.0, is_overdue: true, days_overdue: 29, next_action: "Send Payment Reminder (29d overdue)", notes: "Prior cycle maintenance", created_at: "2026-08-01T08:00:00", lines: [{ id: 3, invoice_id: 3, description: "System Maintenance", quantity: 1, unit_price: 10000.0, line_total: 10000.0 }] },
    { id: 4, customer_id: 4, customer_name: "Delta Medical", invoice_number: "INV-2026-004", issue_date: "2026-09-02", due_date: "2026-09-25", status: "partially_paid", currency: "USD", expected_bank_account_id: 1, expected_bank_account_name: "Voyance Operating USD", revenue_channel: "intercompany_transfer_us", has_bank_discrepancy: false, subtotal: 11000.0, tax_amount: 0.0, total: 11000.0, amount_paid: 4000.0, balance: 7000.0, is_overdue: false, days_overdue: 0, next_action: "Collect Remaining Balance", notes: "Consulting Retainer Q3", created_at: "2026-09-02T09:00:00", lines: [{ id: 4, invoice_id: 4, description: "Consulting Hours", quantity: 10, unit_price: 1100.0, line_total: 11000.0 }] },
    { id: 5, customer_id: 5, customer_name: "Echo Clinics", invoice_number: "INV-2026-005", issue_date: "2026-08-10", due_date: "2026-09-10", status: "paid", currency: "USD", expected_bank_account_id: 1, expected_bank_account_name: "Voyance Operating USD", revenue_channel: "overseas_usd", has_bank_discrepancy: false, subtotal: 20000.0, tax_amount: 0.0, total: 20000.0, amount_paid: 20000.0, balance: 0.0, is_overdue: false, days_overdue: 0, next_action: "Completed (Paid in Full)", notes: "Setup & Onboarding", created_at: "2026-08-10T10:00:00", lines: [{ id: 5, invoice_id: 5, description: "Setup Fee", quantity: 1, unit_price: 20000.0, line_total: 20000.0 }] },
    { id: 6, customer_id: 6, customer_name: "Frontier Labs", invoice_number: "INV-2026-006", issue_date: "2026-08-20", due_date: "2026-09-20", status: "void", currency: "USD", expected_bank_account_id: 2, expected_bank_account_name: "Voyance Treasury Reserve", revenue_channel: "other", has_bank_discrepancy: false, subtotal: 25000.0, tax_amount: 0.0, total: 25000.0, amount_paid: 0.0, balance: 0.0, is_overdue: false, days_overdue: 0, next_action: "Archived (Voided)", notes: "Canceled service request", created_at: "2026-08-20T11:00:00", lines: [{ id: 6, invoice_id: 6, description: "Canceled item", quantity: 1, unit_price: 25000.0, line_total: 25000.0 }] },
  ];
  }

  if (!FinanceMockState.payments) {
    FinanceMockState.payments = [];
  }

  // BE-2 (doc 22): open receivables per currency (sent and partially paid invoices).
  const _withReceivables = (c) => {
    const byCurrency = {};
    (FinanceMockState.invoices || []).filter((i) => i.customer_id === c.id && ["sent", "partially_paid"].includes(i.status)).forEach((i) => {
      const cur = i.currency || "USD";
      const row = byCurrency[cur] || (byCurrency[cur] = { currency: cur, open_amount: 0, open_count: 0, overdue_count: 0, max_days_overdue: 0 });
      const balance = i.balance !== undefined ? i.balance : Math.max(0, (i.total || 0) - (i.amount_paid || 0));
      row.open_amount = Math.round((row.open_amount + balance) * 100) / 100;
      row.open_count += 1;
      if (i.is_overdue) {
        row.overdue_count += 1;
        row.max_days_overdue = Math.max(row.max_days_overdue, i.days_overdue || 0);
      }
    });
    // BIL-8: latest issue date over issued invoices (drafts and voids do not count)
    const last = (FinanceMockState.invoices || [])
      .filter((i) => i.customer_id === c.id && !["draft", "void"].includes(i.status))
      .reduce((max, i) => (!max || i.issue_date > max ? i.issue_date : max), null);
    return { ...c, receivables: Object.values(byCurrency), last_invoiced_on: last };
  };

  const FinanceInvoicesApi = {
// Customers
  async getCustomers(params) {
    if (_isMock()) {
      let list = [...(FinanceMockState.customers || [])];
      if (params && params.is_active !== undefined) {
        list = list.filter((c) => c.is_active === params.is_active);
      }
      if (params && params.search) {
        const s = params.search.toLowerCase();
        list = list.filter((c) => (c.name && c.name.toLowerCase().includes(s)) || (c.contact_email && c.contact_email.toLowerCase().includes(s)));
      }
      return list;
    }
    return _getAllPages("/api/finance/customers", params, 100);
  },

  // Invoices
  async getInvoices(params) {
    if (_isMock()) {
      let list = [...FinanceMockState.invoices];
      if (params && params.status) {
        const st = params.status.toLowerCase().trim();
        if (st === "open") {
          list = list.filter((i) => i.status !== "paid" && i.status !== "void");
        } else if (st === "awaiting_payment") {
          list = list.filter((i) => (i.status === "sent" || i.status === "partially_paid") && !i.is_overdue);
        } else if (st === "overdue") {
          list = list.filter((i) => (i.status === "sent" || i.status === "partially_paid") && i.is_overdue);
        } else if (st !== "all") {
          list = list.filter((i) => i.status === st);
        }
      }
      if (params && params.customer_id) list = list.filter((i) => i.customer_id === parseInt(params.customer_id, 10));
      if (params && params.search) {
        const s = params.search.toLowerCase();
        list = list.filter((i) => i.invoice_number.toLowerCase().includes(s) || (i.customer_name || "").toLowerCase().includes(s));
      }
      return list;
    }
    return _getAllPages("/api/finance/invoices", params, 100);
  },
  async getInvoice(id) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      return inv;
    }
    return apiRequest("GET", `/api/finance/invoices/${id}`);
  },
  async getInvoiceAttachments(id) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      return [...(inv.attachments || [])];
    }
    return apiRequest("GET", `/api/finance/invoices/${id}/attachments`);
  },
  async uploadInvoiceAttachments(id, files) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      if (inv.status === "void") throw new Error("Cannot change the files of a voided invoice");
      const created = Array.from(files || []).map((f) => ({
        id: Date.now() + Math.floor(Math.random() * 1000000), invoice_id: inv.id, file_name: f.name, file_size: f.size || 0,
        mime_type: f.type || "application/pdf", uploaded_at: new Date().toISOString(), uploaded_by: "mock.admin@hrflow.test",
      }));
      inv.attachments = [...(inv.attachments || []), ...created];
      inv.attachment_count = inv.attachments.length;
      inv.has_scan = true;
      return created;
    }
    const formData = new FormData();
    Array.from(files || []).forEach((f) => formData.append("files", f));
    return apiRequest("POST", `/api/finance/invoices/${id}/attachments`, formData);
  },
  async deleteInvoiceAttachment(id, attachmentId) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      if (inv.status === "void") throw new Error("Cannot change the files of a voided invoice");
      inv.attachments = (inv.attachments || []).filter((a) => a.id !== parseInt(attachmentId, 10));
      inv.attachment_count = inv.attachments.length;
      inv.has_scan = inv.attachment_count > 0;
      return null;
    }
    return apiRequest("DELETE", `/api/finance/invoices/${id}/attachments/${attachmentId}`);
  },
  async getInvoiceAttachmentBlobUrl(id, attachmentId) {
    if (_isMock()) {
      const blob = new Blob([`%PDF-1.4\n% Mock invoice file ${attachmentId} of invoice ${id}\n%%EOF`], { type: "application/pdf" });
      return URL.createObjectURL(blob);
    }
    const token = typeof TokenStore !== "undefined" ? TokenStore.get() : null;
    const headers = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`/api/finance/invoices/${id}/attachments/${attachmentId}/download`, { headers, credentials: "include" });
    if (!res.ok) throw new Error(`Failed to load the file: ${res.statusText}`);
    return URL.createObjectURL(await res.blob());
  },
  async createInvoice(payload) {
    if (_isMock()) {
      if (payload && "status" in payload) throw new Error("status cannot be set by the client; set by the server through invoice actions");
      const customers = FinanceMockState.customers;
      const cust = customers.find((c) => c.id === parseInt(payload.customer_id, 10));
      const bank = payload.expected_bank_account_id ? (FinanceMockState.accounts || []).find((b) => b.id === parseInt(payload.expected_bank_account_id, 10)) : null;
      const lines = (payload.lines || []).map((ln, i) => ({
        id: Date.now() + i, invoice_id: FinanceMockState.invoices.length + 1,
        ...ln, line_total: ln.line_total || (ln.quantity * ln.unit_price),
        product_id: ln.product_id || null, product_name: _mockProductName(ln.product_id),
      }));
      const subtotal = lines.reduce((s, l) => s + l.line_total, 0);
      const vatRate = payload.vat_rate !== undefined && payload.vat_rate !== null ? Number(payload.vat_rate) : (String(payload.currency || "USD").toUpperCase() === "EGP" ? 14 : 0);
      const taxAmount = round(subtotal * vatRate / 100, 2);
      const newInv = {
        id: FinanceMockState.invoices.length + 1,
        ...payload,
        status: "draft",
        amount_paid: 0, balance: subtotal, is_overdue: false, days_overdue: 0,
        next_action: "Review & Send to Customer",
        customer_name: cust ? cust.name : null,
        expected_bank_account_name: bank ? bank.account_name : null,
        has_bank_discrepancy: false,
        subtotal, vat_rate: vatRate, tax_amount: taxAmount, total: round(subtotal + taxAmount, 4),
        balance: round(subtotal + taxAmount, 4), withheld_total: 0,
        withholding_tax_rate: payload.withholding_tax_rate !== undefined && payload.withholding_tax_rate !== null
          ? Number(payload.withholding_tax_rate)
          : Number((cust && cust.withholding_tax_rate) || 0),
        created_at: new Date().toISOString(),
        lines,
      };
      _refreshWithholding(newInv);
      FinanceMockState.invoices.push(newInv);
      return newInv;
    }
    return apiRequest("POST", "/api/finance/invoices", payload);
  },
  async updateInvoice(id, payload) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      if (payload && "status" in payload) throw new Error("status cannot be set by the client; set by the server through invoice actions");
      if (inv.status === "void") throw new Error("invoice_void: Cannot update a voided invoice");
      if (inv.status !== "draft") {
        // D-022: customer, currency, lines and number are locked once issued; unchanged values may be resent
        const changed = [];
        if (payload.customer_id !== undefined && parseInt(payload.customer_id, 10) !== inv.customer_id) changed.push("customer_id");
        if (payload.currency !== undefined && payload.currency !== inv.currency) changed.push("currency");
        if (payload.invoice_number !== undefined && payload.invoice_number !== inv.invoice_number) changed.push("invoice_number");
        if (payload.issue_date !== undefined && payload.issue_date !== inv.issue_date) changed.push("issue_date");
        if (payload.vat_rate !== undefined && Number(payload.vat_rate) !== Number(inv.vat_rate || 0)) changed.push("vat_rate");
        if (payload.withholding_tax_rate !== undefined && Number(payload.withholding_tax_rate) !== Number(inv.withholding_tax_rate || 0)) changed.push("withholding_tax_rate");
        if (payload.lines) {
          const norm = (rows) => JSON.stringify((rows || []).map((l) => [String(l.description).trim(), Number(l.quantity), Number(l.unit_price), l.product_id || 0]).sort());
          if (norm(payload.lines) !== norm(inv.lines)) changed.push("lines");
        }
        if (changed.length) throw new Error(`invoice_locked: ${changed.join(", ")} cannot be changed once an invoice is issued. Void and reissue to correct.`);
        payload = { ...payload };
        ["customer_id", "currency", "invoice_number", "issue_date", "vat_rate", "withholding_tax_rate", "lines"].forEach((k) => delete payload[k]);
      }
      // BIL-2a: a payment link is https only; a draft from Contracts keeps its customer, currency and lines
      if (payload.payment_link) payload = { ...payload, payment_link: payload.payment_link.replace(/^https:/i, "https:") };
      if (payload.payment_link && !/^https:\/\/[^\s@\\]+$/.test(payload.payment_link)) throw new Error("The payment link must be an https:// address of at most 500 characters");
      if (inv.contract && inv.status === "draft") {
        const norm = (rows) => JSON.stringify((rows || []).map((l) => [String(l.description).trim(), Number(l.quantity), Number(l.unit_price), l.product_id || 0, Number(l.line_total || l.quantity * l.unit_price)]).sort());
        if ((payload.customer_id !== undefined && Number(payload.customer_id) !== inv.customer_id)
          || (payload.currency !== undefined && payload.currency !== inv.currency)
          || (payload.lines && norm(payload.lines) !== norm(inv.lines))) {
          throw new Error("These come from the contract and cannot be changed. Refuse the request to change them.");
        }
        payload = { ...payload };
        delete payload.lines;
      }
      Object.assign(inv, payload);
      if (payload.lines) inv.lines = payload.lines.map((ln, i) => ({ id: Date.now() + i, invoice_id: inv.id, ...ln, product_id: ln.product_id || null, product_name: _mockProductName(ln.product_id) }));
      if (payload.expected_bank_account_id !== undefined) {
        const bank = payload.expected_bank_account_id ? (FinanceMockState.accounts || []).find((b) => b.id === parseInt(payload.expected_bank_account_id, 10)) : null;
        inv.expected_bank_account_name = bank ? bank.account_name : null;
      }
      if (payload.lines || payload.vat_rate !== undefined) {
        if (payload.lines) inv.subtotal = payload.lines.reduce((s, l) => s + (l.line_total || l.quantity * l.unit_price), 0);
        inv.tax_amount = round(inv.subtotal * Number(inv.vat_rate || 0) / 100, 2);
        inv.total = round(inv.subtotal + inv.tax_amount, 4);
        inv.balance = inv.total;
      }
      _refreshWithholding(inv);
      return inv;
    }
    return apiRequest("PUT", `/api/finance/invoices/${id}`, payload);
  },
  async setInvoiceProducts(id, lines) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      if (inv.status === "void") throw new Error("Cannot update a voided invoice");
      lines.forEach((item) => {
        const line = (inv.lines || []).find((l) => l.id === item.line_id);
        if (!line) throw new Error("Line is not on this invoice");
        line.product_id = item.product_id;
        line.product_name = _mockProductName(item.product_id);
      });
      return inv;
    }
    return apiRequest("PUT", `/api/finance/invoices/${id}/products`, { lines });
  },
  async bulkSetInvoiceProduct(payload) {
    if (_isMock()) {
      const found = [];
      (FinanceMockState.invoices || [])
        .filter((i) => i.customer_id === payload.customer_id && i.status !== "void")
        .forEach((inv) => {
          const lines = (inv.lines || []).filter((l) => l.product_id !== payload.product_id && (!l.product_id || !payload.only_untagged));
          if (!lines.length) return;
          found.push({ invoice_id: inv.id, invoice_number: inv.invoice_number, issue_date: inv.issue_date, status: inv.status, currency: inv.currency,
            line_count: lines.length, amount: lines.reduce((s, l) => s + Number(l.line_total || 0), 0) });
          if (payload.apply) lines.forEach((l) => { l.product_id = payload.product_id; l.product_name = _mockProductName(payload.product_id); });
        });
      return { applied: !!payload.apply, invoice_count: found.length, line_count: found.reduce((s, i) => s + i.line_count, 0), invoices: found };
    }
    return apiRequest("POST", "/api/finance/invoices/bulk-product", payload);
  },
  async sendInvoice(id) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      if (inv.status !== "draft") throw new Error(`invalid_transition: Cannot send an invoice in '${inv.status}' status`);
      if (/^draft-/i.test(String(inv.invoice_number).trim())) throw new Error("Give the invoice its own number before you send it: a DRAFT- number cannot be issued.");
      inv.status = "sent";
      inv.next_action = "Awaiting Due Date / Payment";
      inv.vat_obligation_notice = _mockSyncVat(inv);
      return inv;
    }
    return apiRequest("POST", `/api/finance/invoices/${id}/send`);
  },
  async voidInvoice(id, reason = null) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(id, 10));
      if (!inv) throw new Error("Invoice not found");
      const live = FinanceMockState.payments.filter((p) => p.related_invoice_id === inv.id && !p.is_reversed);
      if (live.length > 0 || inv.status === "paid" || inv.status === "partially_paid") {
        throw new Error("has_unreversed_receipts: Cannot void an invoice that has unreversed receipts. Reverse the receipts first.");
      }
      if (inv.status === "void") throw new Error("invalid_transition: Cannot void an invoice in 'void' status");
      inv.status = "void";
      inv.void_reason = reason || null;
      inv.voided_by = "mock.admin@hrflow.test";
      inv.voided_at = new Date().toISOString();
      if (inv.contract) inv.contract.voided_by_name = "Sami Fathy";
      inv.vat_obligation_notice = _mockSyncVat(inv);
      inv.is_overdue = false;
      inv.next_action = "Archived (Voided)";
      return inv;
    }
    const q = reason ? `?reason=${encodeURIComponent(reason)}` : "";
    return apiRequest("DELETE", `/api/finance/invoices/${id}${q}`, null, true, _getIdempHeaders());
  },
  async getInvoicePayments(invoiceId) {
    if (_isMock()) return FinanceMockState.payments.filter((p) => p.related_invoice_id === parseInt(invoiceId, 10));
    return apiRequest("GET", `/api/finance/invoices/${invoiceId}/payments`);
  },
  async recordInvoicePayment(invoiceId, payload) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(invoiceId, 10));
      let account_discrepancy = false;
      let exp_id = null;
      let exp_name = null;
      const bankId = parseInt(payload.bank_account_id, 10);

      if (inv && inv.status !== "sent" && inv.status !== "partially_paid") {
        throw new Error(`invalid_transition: Cannot receive an invoice in '${inv.status}' status`);
      }
      const recvAccount = (FinanceMockState.accounts || []).find((b) => b.id === bankId);
      if (inv && recvAccount && (recvAccount.currency || "").toUpperCase() !== (inv.currency || "").toUpperCase()) {
        throw new Error(`currency_mismatch: Account currency (${recvAccount.currency}) differs from the invoice currency (${inv.currency}). Receive into a ${inv.currency} account.`);
      }

      // Duplicate reference check
      if (payload.reference && payload.reference.trim()) {
        const refTrim = payload.reference.trim();
        const dup = FinanceMockState.payments.find((p) => p.reference === refTrim && !p.is_reversed);
        if (dup) throw new Error(`Duplicate payment reference '${refTrim}' detected. Please review.`);
      }

      // BIL-3c: how it was paid and the Stripe fee (mirrors the server's refusals)
      const paidBy = payload.paid_by || null;
      const fee = Math.round(Number(payload.stripe_fee || 0) * 100) / 100;
      const refuse = (code, message) => { const e = new Error(message); e.detail = { code, message }; throw e; };
      if (paidBy && paidBy !== "bank_transfer" && paidBy !== "stripe_link") refuse("paid_by_invalid", "Paid by must be 'bank_transfer' or 'stripe_link'");
      if (fee < 0) refuse("fee_invalid", "The Stripe fee cannot be negative");
      if (fee && paidBy !== "stripe_link") refuse("fee_needs_stripe_link", "A Stripe fee can only be recorded on a receipt paid by Stripe link");
      if (fee && fee >= payload.amount) refuse("fee_too_large", "The Stripe fee must be less than the amount received");
      if (paidBy && recvAccount && (recvAccount.account_type || "bank").toLowerCase() === "cash") refuse("paid_by_not_allowed", "A receipt into a cash account is neither a bank transfer nor a Stripe link");

      // Overpayment check: received plus withheld may not exceed the open balance
      const withheldNow = Number(payload.withheld_amount || 0);
      if (inv) {
        _refreshWithholding(inv);
        const { withheld: withheldSoFar, settled } = _refreshSettlement(inv);
        const remaining = Math.max(0, (inv.total || 0) - settled);
        if (payload.amount + withheldNow > remaining + 0.001) {
          throw new Error(`Payment amount (${payload.amount + withheldNow}) exceeds remaining balance (${remaining}). Overpayment is prevented.`);
        }
        if (withheldNow > 0 && withheldSoFar + withheldNow > inv.withholding_amount + 0.01) {
          throw new Error(`withheld_exceeds_expected: Withheld tax (${withheldSoFar + withheldNow}) exceeds the withholding expected on this invoice (${inv.withholding_amount}).`);
        }
      }

      if (inv && inv.expected_bank_account_id) {
        exp_id = inv.expected_bank_account_id;
        exp_name = inv.expected_bank_account_name;
        if (bankId && bankId !== exp_id) {
          account_discrepancy = true;
          inv.has_bank_discrepancy = true;
        }
      }
      const bank = (FinanceMockState.accounts || []).find((b) => b.id === bankId);
      const newPayment = {
        id: FinanceMockState.payments.length + 1,
        ...payload,
        paid_by: paidBy,
        stripe_fee: fee || null,
        withheld_amount: withheldNow,
        bank_account_id: bankId,
        bank_account_name: bank ? bank.account_name : null,
        account_discrepancy,
        expected_bank_account_id: exp_id,
        expected_bank_account_name: exp_name,
        related_invoice_id: parseInt(invoiceId, 10),
        is_reversed: false,
        created_at: new Date().toISOString(),
      };
      FinanceMockState.payments.push(newPayment);
      if (inv) {
        const { settled: totalPaid } = _refreshSettlement(inv);
        inv.status = totalPaid >= inv.total - 0.001 ? "paid" : "partially_paid";
        inv.is_overdue = inv.status === "partially_paid" && !!inv.due_date && inv.due_date < new Date().toISOString().slice(0, 10);
      }
      return newPayment;
    }
    return apiRequest("POST", `/api/finance/invoices/${invoiceId}/payments`, payload, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/invoices/${invoiceId}/payments`, payload) : {}));
  },
  // reversalDate (YYYY-MM-DD, default today) and kind ("refund" | "correction", default correction) are optional (INV-REFUND-1)
  async reverseInvoicePayment(invoiceId, paymentId, reason = null, reversalDate = null, kind = null) {
    if (_isMock()) {
      const payment = FinanceMockState.payments.find((p) => p.id === parseInt(paymentId, 10));
      if (!payment) throw new Error("Payment not found");
      if (payment.is_reversed) throw new Error("Payment already reversed");
      const today = new Date().toISOString().slice(0, 10);
      const date = reversalDate || today;
      const fail = (code, message) => { const e = new Error(message); e.detail = { code, message }; throw e; };
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || Number.isNaN(Date.parse(date))) fail("reversal_date_invalid", "The reversal date must be a date in the form YYYY-MM-DD");
      if (date > today) fail("reversal_date_future", "The reversal date cannot be in the future");
      if (date < payment.payment_date) fail("reversal_date_before_receipt", `The reversal date cannot be before the receipt date (${payment.payment_date})`);
      if (kind && kind !== "refund" && kind !== "correction") fail("reversal_kind_invalid", "The reversal kind must be 'refund' or 'correction'");
      payment.is_reversed = true;
      payment.reversed_at = new Date().toISOString();
      payment.reversal_reason = reason || null;
      payment.reversal_date = date;
      payment.reversal_kind = kind || "correction";
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(invoiceId, 10));
      if (inv) {
        const { settled: totalPaid } = _refreshSettlement(inv);
        if (inv.status !== "void") {
          inv.status = totalPaid >= inv.total - 0.001 ? "paid" : (totalPaid > 0.001 ? "partially_paid" : "sent");
          inv.is_overdue = (inv.status === "sent" || inv.status === "partially_paid") && !!inv.due_date && inv.due_date < new Date().toISOString().slice(0, 10);
        }
      }
      return payment;
    }
    const params = new URLSearchParams();
    if (reason) params.set("reason", reason);
    if (reversalDate) params.set("reversal_date", reversalDate);
    if (kind) params.set("kind", kind);
    const qs = params.toString();
    return apiRequest("POST", `/api/finance/invoices/${invoiceId}/payments/${paymentId}/reverse${qs ? `?${qs}` : ""}`, null, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/invoices/${invoiceId}/payments/${paymentId}/reverse${qs ? `?${qs}` : ""}`, null) : {}));
  },
  async sendInvoiceReminder(invoiceId) {
    if (_isMock()) {
      const inv = FinanceMockState.invoices.find((i) => i.id === parseInt(invoiceId, 10));
      if (!inv) throw new Error("Invoice not found");
      if (inv.status !== "sent" && inv.status !== "partially_paid") {
        throw new Error(`Cannot send reminder for an invoice in '${inv.status}' status`);
      }
      const cust = (FinanceMockState.customers || []).find((c) => c.id === inv.customer_id);
      const email = (cust && cust.contact_email) || inv.customer_email || "";
      if (!email.trim()) {
        throw new Error("Customer has no contact email address on file. Please add an email address to the customer record before sending reminders.");
      }
      return {
        success: true,
        message: `Payment reminder successfully dispatched to ${email.trim()}`,
        recipient: email.trim(),
        invoice_number: inv.invoice_number,
      };
    }
    return apiRequest("POST", `/api/finance/invoices/${invoiceId}/remind`);
  },

// Customers
  async getCustomers(params) {
    if (_isMock()) {
      let list = [...FinanceMockState.customers];
      if (params && params.is_active !== undefined) {
        list = list.filter((c) => c.is_active === (params.is_active === "true" || params.is_active === true));
      }
      return list.map(_withReceivables);
    }
    return _getAllPages("/api/finance/customers", params, 100);
  },
  async getCustomer(id) {
    if (_isMock()) {
      const cust = FinanceMockState.customers.find((c) => c.id === parseInt(id, 10));
      if (!cust) throw new Error("Customer not found");
      return _withReceivables(cust);
    }
    return apiRequest("GET", `/api/finance/customers/${id}`);
  },
  async createCustomer(payload) {
    if (_isMock()) {
      const newCust = {
        id: FinanceMockState.customers.length + 1,
        ...payload,
        salesperson_name: root.FinanceCommissionsApi ? root.FinanceCommissionsApi._salespersonName(payload.salesperson_id) : null,
        is_active: true,
      };
      FinanceMockState.customers.push(newCust);
      return newCust;
    }
    return apiRequest("POST", "/api/finance/customers", payload);
  },
  async updateCustomer(id, payload) {
    if (_isMock()) {
      const cust = FinanceMockState.customers.find((c) => c.id === parseInt(id, 10));
      if (!cust) throw new Error("Customer not found");
      Object.assign(cust, payload);
      if ("salesperson_id" in payload) cust.salesperson_name = root.FinanceCommissionsApi ? root.FinanceCommissionsApi._salespersonName(payload.salesperson_id) : null;
      return cust;
    }
    return apiRequest("PUT", `/api/finance/customers/${id}`, payload);
  },
  async deleteCustomer(id) {
    if (_isMock()) {
      const cust = FinanceMockState.customers.find((c) => c.id === parseInt(id, 10));
      if (!cust) throw new Error("Customer not found");
      cust.is_active = false;
      return cust;
    }
    return apiRequest("DELETE", `/api/finance/customers/${id}`);
  },
  async checkDuplicateCustomers(payload) {
    if (_isMock()) {
      // Arabic names and spelling variants count as the same, as on the server (billing-api.js)
      const keys = (v) => root.FinanceNameKeys(v);
      const shares = (a, b) => a.some((k) => b.includes(k));
      const cleanTax = (v) => String(v || "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
      const normName = keys(payload.name);
      const normLegal = keys(payload.legal_name);
      const normTax = cleanTax(payload.tax_id);
      const normEmail = (payload.contact_email || "").toLowerCase().trim();

      const candidates = [];
      const seen = new Set();
      for (const c of FinanceMockState.customers) {
        if (payload.exclude_id && c.id === parseInt(payload.exclude_id, 10)) continue;
        const cName = keys(c.name);
        const cLegal = keys(c.legal_name);
        const cTax = cleanTax(c.tax_id);
        const cEmail = (c.contact_email || "").toLowerCase().trim();

        let matched_field = null;
        if (shares(normName, [...cName, ...cLegal])) matched_field = "name";
        else if (shares(normLegal, [...cLegal, ...cName])) matched_field = "legal_name";
        else if (normTax && cTax && normTax === cTax) matched_field = "tax_id";
        else if (normEmail && cEmail && normEmail === cEmail) matched_field = "contact_email";

        if (matched_field && !seen.has(c.id)) {
          seen.add(c.id);
          candidates.push({
            id: c.id,
            name: c.name,
            legal_name: c.legal_name,
            tax_id: c.tax_id,
            contact_email: c.contact_email,
            matched_field,
            is_active: c.is_active,
          });
        }
      }
      return { candidates };
    }
    return apiRequest("POST", "/api/finance/customers/check-duplicate", payload);
  },
  async getCustomer360(id) {
    if (_isMock()) {
      const cust = FinanceMockState.customers.find((c) => c.id === parseInt(id, 10));
      if (!cust) throw new Error("Customer not found");

      const invoices = (FinanceMockState.invoices || []).filter((i) => i.customer_id === cust.id);
      let total_invoiced = 0.0;
      let total_paid = 0.0;
      let outstanding_balance = 0.0;
      let overdue_balance = 0.0;
      let open_invoices_count = 0;
      let overdue_invoices_count = 0;
      const today = new Date().toISOString().slice(0, 10);
      const daysToPay = [];
      const invList = [];
      const timeline = [];

      for (const inv of invoices) {
        const isVoid = inv.status === "void";
        const payments = (FinanceMockState.payments || []).filter((p) => p.related_invoice_id === inv.id && !p.is_reversed);
        const paid = payments.reduce((s, p) => s + (p.amount || 0), 0);
        const bal = isVoid ? 0 : Math.max(0, (inv.total || 0) - paid);
        const isOverdue = !isVoid && bal > 0.001 && inv.due_date && inv.due_date < today;

        if (!isVoid) {
          total_invoiced += (inv.total || 0);
          total_paid += paid;
          outstanding_balance += bal;
          if (isOverdue) {
            overdue_balance += bal;
            overdue_invoices_count++;
          }
          if (bal > 0.001) open_invoices_count++;
          if (bal <= 0.001 && paid > 0 && payments.length > 0) {
            const lastP = payments[payments.length - 1];
            if (lastP.payment_date && inv.issue_date) {
              const diff = Math.round((new Date(lastP.payment_date) - new Date(inv.issue_date)) / (86400000));
              if (diff >= 0) daysToPay.push(diff);
            }
          }
        }

        const derivedStatus = isVoid ? "void" : (bal <= 0.001 && inv.total > 0 ? "paid" : (inv.status || "sent"));
        invList.push({
          id: inv.id,
          invoice_number: inv.invoice_number,
          issue_date: inv.issue_date,
          due_date: inv.due_date,
          currency: inv.currency || "USD",
          total: inv.total,
          amount_paid: paid,
          balance: bal,
          status: derivedStatus,
          is_overdue: isOverdue,
        });

        timeline.push({
          event_type: "invoice_created",
          date: inv.issue_date || inv.created_at,
          description: `Invoice ${inv.invoice_number} created for ${inv.currency || "USD"} ${(inv.total || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })}`,
          invoice_id: inv.id,
        });

        for (const p of payments) {
          timeline.push({
            event_type: "payment_received",
            date: p.payment_date || p.created_at,
            description: `Payment of ${p.currency || "USD"} ${(p.amount || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} recorded (Ref: ${p.reference || "N/A"})`,
            invoice_id: inv.id,
          });
        }
      }

      timeline.sort((a, b) => (b.date || "").localeCompare(a.date || ""));
      const avgDays = daysToPay.length > 0 ? Math.round((daysToPay.reduce((s, d) => s + d, 0) / daysToPay.length) * 10) / 10 : null;

      return {
        customer: cust,
        total_invoiced,
        total_paid,
        outstanding_balance,
        overdue_balance,
        open_invoices_count,
        overdue_invoices_count,
        average_days_to_pay: avgDays,
        invoices: invList,
        timeline,
      };
    }
    return apiRequest("GET", `/api/finance/customers/${id}/360`);
  }
  };

  root.FinanceInvoicesApi = FinanceInvoicesApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceInvoicesApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceInvoicesApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/products-api.js
 * Finance API - Product catalog domain client and mock handlers (X3, D-030).
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.products) {
    FinanceMockState.products = [
      { id: 1, name: "HRFlow Cloud (SaaS)", code: "SAAS-CLOUD", product_type: "saas_subscription", default_currency: "USD", default_price: 1200.0, default_receiving_account_id: 1, default_receiving_account_name: "Voyance Operating USD", is_active: true },
      { id: 2, name: "Implementation Services", code: "IMPL-SVC", product_type: "implementation_service", default_currency: "EGP", default_price: null, default_receiving_account_id: null, default_receiving_account_name: null, is_active: true },
      { id: 3, name: "Legacy On-prem Licence", code: "LIC-LEGACY", product_type: "license", default_currency: "USD", default_price: 5000.0, default_receiving_account_id: null, default_receiving_account_name: null, is_active: false },
    ];
  }

  const PRODUCT_TYPES = ["saas_subscription", "license", "implementation_service", "support", "other"];
  root.FINANCE_PRODUCT_TYPES = PRODUCT_TYPES;

  const _validateProduct = (payload, currentId) => {
    const list = FinanceMockState.products;
    if (payload.product_type && !PRODUCT_TYPES.includes(payload.product_type)) throw new Error("Invalid product_type.");
    if (payload.code) {
      const code = String(payload.code).trim().toUpperCase();
      if (list.some((p) => p.code === code && p.id !== currentId)) throw new Error(`Product code '${code}' already exists`);
    }
    if (payload.default_receiving_account_id) {
      const acc = (FinanceMockState.accounts || []).find((a) => a.id === parseInt(payload.default_receiving_account_id, 10));
      if (!acc) throw new Error("Receiving account not found");
      const cur = String(payload.default_currency || "").toUpperCase();
      if (cur && acc.currency !== cur) throw new Error(`The default receiving account is in ${acc.currency}, but the product currency is ${cur}.`);
    }
  };

  const _accName = (id) => {
    const acc = (FinanceMockState.accounts || []).find((a) => a.id === parseInt(id, 10));
    return acc ? acc.account_name : null;
  };

  const FinanceProductsApi = {
    async getProducts(params) {
      if (_isMock()) {
        let list = [...FinanceMockState.products];
        if (params && params.is_active !== undefined && params.is_active !== "") {
          const want = params.is_active === true || params.is_active === "true";
          list = list.filter((p) => p.is_active === want);
        }
        return list.sort((a, b) => a.name.localeCompare(b.name));
      }
      let url = "/api/finance/products";
      if (params) {
        const qs = new URLSearchParams(params).toString();
        if (qs) url += `?${qs}`;
      }
      return apiRequest("GET", url);
    },
    async createProduct(payload) {
      if (_isMock()) {
        _validateProduct(payload, null);
        const p = {
          id: Math.max(0, ...FinanceMockState.products.map((x) => x.id)) + 1,
          name: String(payload.name).trim(),
          code: String(payload.code).trim().toUpperCase(),
          product_type: payload.product_type || "other",
          default_currency: (payload.default_currency || "USD").toUpperCase(),
          default_price: payload.default_price == null ? null : Number(payload.default_price),
          default_receiving_account_id: payload.default_receiving_account_id || null,
          default_receiving_account_name: _accName(payload.default_receiving_account_id),
          is_active: payload.is_active !== false,
        };
        FinanceMockState.products.push(p);
        return p;
      }
      return apiRequest("POST", "/api/finance/products", payload);
    },
    async updateProduct(id, payload) {
      if (_isMock()) {
        const p = FinanceMockState.products.find((x) => x.id === parseInt(id, 10));
        if (!p) throw new Error("Product not found");
        _validateProduct({ ...payload, default_currency: payload.default_currency || p.default_currency, default_receiving_account_id: "default_receiving_account_id" in payload ? payload.default_receiving_account_id : p.default_receiving_account_id }, p.id);
        Object.assign(p, payload);
        if (payload.code) p.code = String(payload.code).trim().toUpperCase();
        p.default_receiving_account_name = _accName(p.default_receiving_account_id);
        return p;
      }
      return apiRequest("PATCH", `/api/finance/products/${id}`, payload);
    },
  };

  root.FinanceProductsApi = FinanceProductsApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceProductsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceProductsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/commissions-api.js
 * Finance API - Sales commissions: salespeople and the quarterly commission report, with mock handlers.
 * Mock mode reproduces the visible states (list, create, update, validation, a quarter report); it does not
 * validate backend-only behaviour (accrual on a paid invoice, reversal voiding), which backend tests cover.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.salespeople) {
    FinanceMockState.salespeople = [
      { id: 1, name: "Sarah Connor", email: "sarah@example.com", employee_id: null, employee_name: null, notes: null, settlement_frequency: "quarterly", is_active: true, customer_count: 2 },
      { id: 2, name: "Omar Khaled", email: null, employee_id: 7, employee_name: "Omar Khaled", notes: "On staff", settlement_frequency: "monthly", is_active: true, customer_count: 1 },
      { id: 3, name: "Retired Rep", email: null, employee_id: null, employee_name: null, notes: null, settlement_frequency: "quarterly", is_active: false, customer_count: 0 },
    ];
  }
  if (!FinanceMockState.commissions) {
    FinanceMockState.commissions = [
      { id: 1, salesperson_id: 1, salesperson_name: "Sarah Connor", customer_id: 1, customer_name: "Apex Health Partners", invoice_id: 101, invoice_number: "INV-2026-101", currency: "USD", base_amount: 10000, rate: 5, amount: 500, earned_date: "2026-08-20", status: "accrued", void_reason: null },
      { id: 2, salesperson_id: 1, salesperson_name: "Sarah Connor", customer_id: 2, customer_name: "Nile Diagnostics", invoice_id: 102, invoice_number: "INV-2026-102", currency: "EGP", base_amount: 200000, rate: 3, amount: 6000, earned_date: "2026-09-02", status: "accrued", void_reason: null },
      { id: 3, salesperson_id: 2, salesperson_name: "Omar Khaled", customer_id: 3, customer_name: "Delta Imaging", invoice_id: 103, invoice_number: "INV-2026-103", currency: "USD", base_amount: 4000, rate: 2.5, amount: 100, earned_date: "2026-07-15", status: "accrued", void_reason: null },
    ];
  }

  if (!FinanceMockState.commissionSettlements) FinanceMockState.commissionSettlements = [];

  const _round = (n) => Math.round(n * 100) / 100;
  const _name = (id) => { const s = id ? FinanceMockState.salespeople.find((x) => x.id === Number(id)) : null; return s ? s.name : null; };

  const _quarterBounds = (year, quarter) => {
    if (![1, 2, 3, 4].includes(quarter)) throw new Error("quarter must be 1, 2, 3 or 4");
    const m1 = (quarter - 1) * 3 + 1;
    const lastDay = new Date(Date.UTC(year, m1 + 2, 0)).getUTCDate();
    const pad = (n) => String(n).padStart(2, "0");
    return [`${year}-${pad(m1)}-01`, `${year}-${pad(m1 + 2)}-${pad(lastDay)}`];
  };

  const _totals = (lines) => {
    const acc = {};
    lines.forEach((l) => {
      const t = acc[l.currency] || (acc[l.currency] = { currency: l.currency, count: 0, base_amount: 0, amount: 0 });
      t.count += 1; t.base_amount = _round(t.base_amount + l.base_amount); t.amount = _round(t.amount + l.amount);
    });
    return Object.values(acc).sort((a, b) => a.currency.localeCompare(b.currency));
  };

  const _today = () => {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };

  const _periodOf = (frequency, earned) => {
    const year = Number(earned.slice(0, 4)), month = Number(earned.slice(5, 7));
    if (frequency !== "monthly") {
      const quarter = Math.floor((month - 1) / 3) + 1;
      const [start, end] = _quarterBounds(year, quarter);
      return { start, end, label: `Q${quarter} ${year}` };
    }
    const mm = earned.slice(5, 7);
    return { start: `${year}-${mm}-01`, end: `${year}-${mm}-${String(new Date(Date.UTC(year, month, 0)).getUTCDate()).padStart(2, "0")}`, label: `${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][month - 1]} ${year}` };
  };

  // Open invoices of commissioned customers (Analytics, "Not earned yet")
  if (!FinanceMockState.commissionPending) {
    FinanceMockState.commissionPending = [
      { invoice_id: 201, invoice_number: "INV-2026-201", customer_name: "Apex Health Partners", salesperson_id: 1, salesperson_name: "Sarah Connor", issue_date: "2026-08-05", due_date: "2026-09-05", status: "sent", currency: "USD", base_amount: 8000, rate: 5, expected_amount: 400 },
    ];
  }

  // Mirrors the backend: periods per salesperson with their status, earlier unpaid ones included
  const _mockPeriods = (year) => {
    const groups = {};
    FinanceMockState.commissions.filter((c) => c.status === "accrued").forEach((c) => {
      const freq = (FinanceMockState.salespeople.find((s) => s.id === c.salesperson_id) || {}).settlement_frequency || "quarterly";
      const period = _periodOf(freq, c.earned_date);
      const key = `${c.salesperson_id}|${period.start}`;
      (groups[key] || (groups[key] = { freq, period, lines: [] })).lines.push(c);
    });
    const now = _today();
    const every = Object.values(groups).map(({ freq, period, lines }) => {
      const unsettled = lines.filter((l) => !l.settlement_id);
      const ids = [...new Set(lines.map((l) => l.settlement_id).filter(Boolean))];
      return {
        salesperson_id: lines[0].salesperson_id, salesperson_name: lines[0].salesperson_name, settlement_frequency: freq,
        period_start: period.start, period_end: period.end, label: period.label,
        status: !unsettled.length ? "paid" : period.end >= now ? "in_progress" : "to_pay",
        totals: _totals(lines), due: _totals(unsettled), unsettled_count: unsettled.length, lines,
        settlements: FinanceMockState.commissionSettlements.filter((s) => ids.includes(s.id)),
      };
    }).sort((a, b) => b.period_end.localeCompare(a.period_end) || a.salesperson_name.localeCompare(b.salesperson_name));
    const dueOf = (status) => _totals(every.filter((p) => p.status === status).flatMap((p) => p.lines.filter((l) => !l.settlement_id)));
    const paidIds = FinanceMockState.commissionSettlements.filter((s) => s.status === "settled" && s.settled_date.startsWith(`${year}-`)).map((s) => s.id);
    return {
      year,
      years: [...new Set([...every.map((p) => Number(p.period_start.slice(0, 4))), new Date().getFullYear()])].sort((a, b) => b - a),
      periods: every.filter((p) => Number(p.period_start.slice(0, 4)) === year || (p.unsettled_count && Number(p.period_start.slice(0, 4)) < year)),
      to_pay: dueOf("to_pay"),
      paid_in_year: _totals(every.flatMap((p) => p.lines.filter((l) => paidIds.includes(l.settlement_id)))),
      in_progress: dueOf("in_progress"),
    };
  };

  // Products of the mock invoices' lines, by share of the invoice (the backend splits by line total)
  const _mockInvoiceProducts = {
    "INV-2026-101": [["HRFlow Cloud", 0.6], ["VoyanceX", 0.4]],
    "INV-2026-102": [["Support", 1]],
  };

  const _mockPerformance = () => ({
    salespeople: FinanceMockState.salespeople
      .filter((s) => s.is_active || FinanceMockState.commissions.some((c) => c.salesperson_id === s.id && c.status === "accrued"))
      .map((s) => ({ id: s.id, name: s.name, is_active: s.is_active })),
    rows: FinanceMockState.commissions.filter((c) => c.status === "accrued").flatMap((c) =>
      (_mockInvoiceProducts[c.invoice_number] || [["Untagged revenue", 1]]).map(([product, part]) => ({
        salesperson_id: c.salesperson_id, salesperson_name: c.salesperson_name, customer_id: c.customer_id, customer_name: c.customer_name,
        product_id: null, product_name: product, month: c.earned_date.slice(0, 7), currency: c.currency,
        base_amount: _round(c.base_amount * part), amount: _round(c.amount * part),
      }))),
  });

  // Mock of subscription commission (REV-S5): the settings and their validation; earning is covered by backend tests
  const _subscription = () => FinanceMockState.subscriptionCommission || (FinanceMockState.subscriptionCommission = { start_date: null, rates: [], waiting: [] });

  const FinanceCommissionsApi = {
    async getSubscriptionCommission() {
      if (_isMock()) return JSON.parse(JSON.stringify(_subscription()));
      return apiRequest("GET", "/api/finance/commissions/subscriptions");
    },
    async setSubscriptionCommissionStart(startDate) {
      if (_isMock()) {
        _subscription().start_date = startDate || null;
        return this.getSubscriptionCommission();
      }
      return apiRequest("PUT", "/api/finance/commissions/subscriptions/start-date", { start_date: startDate || null });
    },
    async setSubscriptionCommissionRate(payload) {
      if (_isMock()) {
        if (payload.rate !== null && !(payload.rate > 0 && payload.rate <= 100)) throw new Error("The rate must be between 0 and 100");
        const state = _subscription();
        state.rates = state.rates.filter((r) => !(r.salesperson_id === payload.salesperson_id && r.product_id === payload.product_id));
        if (payload.rate !== null) {
          const product = (FinanceMockState.products || []).find((p) => p.id === payload.product_id);
          state.rates.push({ ...payload, salesperson_name: _name(payload.salesperson_id), product_name: product ? product.name : "" });
        }
        return this.getSubscriptionCommission();
      }
      return apiRequest("PUT", "/api/finance/commissions/subscriptions/rates", payload);
    },
    async getCommissionPerformance() {
      if (_isMock()) return _mockPerformance();
      return apiRequest("GET", "/api/finance/commissions/performance");
    },
    async getCommissionPeriods(year) {
      if (_isMock()) return _mockPeriods(Number(year));
      return apiRequest("GET", `/api/finance/commissions/periods?year=${encodeURIComponent(year)}`);
    },
    async getCommissionPendingInvoices() {
      if (_isMock()) return [...FinanceMockState.commissionPending];
      return apiRequest("GET", "/api/finance/commissions/pending-invoices");
    },
    async downloadCommissionStatement(params) {
      const fallbackName = `commission-statement-${params.salesperson_id}-${params.period_start}.xlsx`;
      const save = (blob, fileName) => {
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = fileName;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
      };
      if (_isMock()) return save(new Blob(["HRFlow Mock Binary Export Content"]), fallbackName);
      const res = await fetch(`${API_BASE_URL}/api/finance/commissions/statement.xlsx?${new URLSearchParams(params).toString()}`, { credentials: "include" });
      if (res.status === 401) {
        if (typeof forceSessionExpiredLogout === "function") forceSessionExpiredLogout();
        throw new Error("Session expired. Please sign in again.");
      }
      if (!res.ok) throw new Error(`Export failed (${res.status})`);
      const match = (res.headers.get("Content-Disposition") || "").match(/filename="?([^"]+)"?/);
      return save(await res.blob(), match ? match[1] : fallbackName);
    },
    async getSalespeople(params) {
      if (_isMock()) {
        let list = [...FinanceMockState.salespeople];
        if (params && params.is_active !== undefined && params.is_active !== "") {
          const want = params.is_active === true || params.is_active === "true";
          list = list.filter((s) => s.is_active === want);
        }
        return list.sort((a, b) => a.name.localeCompare(b.name));
      }
      let url = "/api/finance/salespeople";
      if (params) {
        const qs = new URLSearchParams(params).toString();
        if (qs) url += `?${qs}`;
      }
      return apiRequest("GET", url);
    },
    async _mockRates(salespersonId, rates) {
      for (const r of rates || []) await this.setSubscriptionCommissionRate({ salesperson_id: salespersonId, product_id: r.product_id, rate: r.rate });
    },
    async createSalesperson(payload) {
      if (_isMock()) {
        const name = String(payload.name || "").trim();
        if (FinanceMockState.salespeople.some((s) => s.name.toLowerCase() === name.toLowerCase())) throw new Error(`A salesperson named '${name}' already exists`);
        const s = { id: Math.max(0, ...FinanceMockState.salespeople.map((x) => x.id)) + 1, name, email: payload.email || null, employee_id: payload.employee_id || null, employee_name: null, notes: payload.notes || null, settlement_frequency: payload.settlement_frequency || (payload.employee_id ? "monthly" : "quarterly"), is_active: true, customer_count: 0 };
        FinanceMockState.salespeople.push(s);
        await this._mockRates(s.id, payload.rates);
        return s;
      }
      return apiRequest("POST", "/api/finance/salespeople", payload);
    },
    async updateSalesperson(id, payload) {
      if (_isMock()) {
        const s = FinanceMockState.salespeople.find((x) => x.id === parseInt(id, 10));
        if (!s) throw new Error("Salesperson not found");
        if (payload.name && FinanceMockState.salespeople.some((x) => x.id !== s.id && x.name.toLowerCase() === String(payload.name).trim().toLowerCase())) throw new Error(`A salesperson named '${payload.name}' already exists`);
        const { rates, ...details } = payload;
        Object.assign(s, details);
        await this._mockRates(s.id, rates);
        return s;
      }
      return apiRequest("PATCH", `/api/finance/salespeople/${id}`, payload);
    },
    async getCommissionReport(params = {}) {
      if (_isMock()) {
        const year = Number(params.year) || new Date().getFullYear();
        const quarter = Number(params.quarter) || Math.floor(new Date().getMonth() / 3) + 1;
        const [start, end] = _quarterBounds(year, quarter);
        const lines = FinanceMockState.commissions
          .filter((c) => c.status === "accrued" && c.earned_date >= start && c.earned_date <= end)
          .filter((c) => !params.salesperson_id || c.salesperson_id === Number(params.salesperson_id))
          .sort((a, b) => a.salesperson_name.localeCompare(b.salesperson_name) || a.earned_date.localeCompare(b.earned_date));
        const grouped = {};
        lines.forEach((l) => { (grouped[l.salesperson_id] || (grouped[l.salesperson_id] = [])).push(l); });
        const salespeople = Object.values(grouped).map((g) => {
          const sid = g[0].salesperson_id;
          const freq = (FinanceMockState.salespeople.find((s) => s.id === sid) || {}).settlement_frequency || "quarterly";
          const byPeriod = {};
          g.forEach((l) => {
            const key = freq === "monthly" ? l.earned_date.slice(0, 7) : "q";
            (byPeriod[key] || (byPeriod[key] = [])).push(l);
          });
          const periods = Object.keys(byPeriod).sort().map((key) => {
            const plines = byPeriod[key];
            let ps = start, pe = end, label = `Q${quarter} ${year}`;
            if (freq === "monthly") {
              const y = Number(key.slice(0, 4)), m = Number(key.slice(5, 7));
              ps = `${key}-01`; pe = `${key}-${String(new Date(Date.UTC(y, m, 0)).getUTCDate()).padStart(2, "0")}`;
              label = `${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m - 1]} ${y}`;
            }
            const sts = FinanceMockState.commissionSettlements.filter((s) => s.status === "settled" && s.salesperson_id === sid && s.period_start === ps && s.period_end === pe);
            return { period_start: ps, period_end: pe, label, totals: _totals(plines), lines: plines, unsettled_count: plines.filter((l) => !l.settlement_id).length, settlements: sts };
          });
          return { salesperson_id: sid, salesperson_name: g[0].salesperson_name, settlement_frequency: freq, totals: _totals(g), lines: g, periods };
        });
        return { year, quarter, period_start: start, period_end: end, salespeople, grand_totals: _totals(lines) };
      }
      const qs = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""))).toString();
      return apiRequest("GET", `/api/finance/commissions/report${qs ? "?" + qs : ""}`);
    },
    async settleCommissions(payload) {
      if (_isMock()) {
        const sp = FinanceMockState.salespeople.find((s) => s.id === Number(payload.salesperson_id));
        if (!sp) throw new Error("Salesperson not found");
        if (payload.period_end >= _today()) throw new Error(`This period has not ended yet: it can be marked as paid after ${payload.period_end}`);
        const lines = FinanceMockState.commissions.filter((c) => c.salesperson_id === sp.id && c.status === "accrued" && !c.settlement_id && c.earned_date >= payload.period_start && c.earned_date <= payload.period_end);
        if (!lines.length) throw new Error("Nothing to settle: no unsettled commissions in this period");
        const st = { id: Math.max(0, ...FinanceMockState.commissionSettlements.map((x) => x.id)) + 1, salesperson_id: sp.id, period_start: payload.period_start, period_end: payload.period_end, settled_date: payload.settled_date, reference: payload.reference || null, notes: payload.notes || null, settled_by: "admin@hrflow.test", status: "settled", line_count: lines.length, totals: _totals(lines) };
        FinanceMockState.commissionSettlements.push(st);
        lines.forEach((l) => { l.settlement_id = st.id; });
        return st;
      }
      return apiRequest("POST", "/api/finance/commissions/settlements", payload, true, (root._intentHeaders ? root._intentHeaders("/api/finance/commissions/settlements", payload) : {}));
    },
    async undoCommissionSettlement(id) {
      if (_isMock()) {
        const st = FinanceMockState.commissionSettlements.find((x) => x.id === Number(id));
        if (!st) throw new Error("Settlement not found");
        if (st.status !== "settled") throw new Error("This settlement was already undone");
        st.status = "undone";
        FinanceMockState.commissions.forEach((l) => { if (l.settlement_id === st.id) l.settlement_id = null; });
        return st;
      }
      return apiRequest("POST", `/api/finance/commissions/settlements/${id}/undo`, null, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/commissions/settlements/${id}/undo`, null) : {}));
    },
    _salespersonName: _name,
  };

  root.FinanceCommissionsApi = FinanceCommissionsApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceCommissionsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceCommissionsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/revenue-api.js
 * Finance API - Revenue sources, revenue receipts and the revenue breakdown (X4, D-029/D-030).
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.revenueSources) {
    FinanceMockState.revenueSources = [
      { id: 1, code: "invoice", name: "Invoice", sort_order: 1, is_active: true, is_system: true },
      { id: 2, code: "stripe_payout", name: "Stripe payout", sort_order: 2, is_active: true, is_system: false },
      { id: 3, code: "direct_transfer", name: "Direct transfer", sort_order: 3, is_active: true, is_system: false },
      { id: 4, code: "cash", name: "Cash", sort_order: 4, is_active: true, is_system: false },
      { id: 5, code: "other", name: "Other", sort_order: 5, is_active: true, is_system: false },
    ];
  }
  if (!FinanceMockState.revenueReceipts) {
    FinanceMockState.revenueReceipts = [
      { id: 9001, account_id: 5, account_name: "Voyance Overseas USD", book_code: "overseas", date: "2026-09-12", amount: 4000.0, currency: "USD", direction: "in", revenue_source_id: 2, revenue_source_name: "Stripe payout", product_id: 1, product_name: "HRFlow Cloud (SaaS)", customer_id: null, customer_name: null, period_start: "2026-09-01", period_end: "2026-09-30", memo_gross_amount: 4150.0, memo_fee_amount: 150.0, reference: "po_9001", description: "Revenue receipt: Stripe payout", is_reversal: false, has_attachment: false, attachment_name: null },
      { id: 9002, account_id: 5, account_name: "Voyance Overseas USD", book_code: "overseas", date: "2026-09-20", amount: 10000.0, currency: "USD", direction: "in", revenue_source_id: 3, revenue_source_name: "Direct transfer", product_id: 2, product_name: "Implementation Services", customer_id: null, customer_name: null, period_start: null, period_end: null, memo_gross_amount: null, memo_fee_amount: null, reference: "WIRE-77", description: "Revenue receipt: Direct transfer", is_reversal: false, has_attachment: false, attachment_name: null },
    ];
  }
  // Sample receipts for the Analytics page: 2025 has no US revenue, 2026 has both companies and one uncounted deposit
  const _mockAnalyticsRows = () => {
    if (FinanceMockState.analyticsRevenueRows) return FinanceMockState.analyticsRevenueRows;
    const rows = [];
    const add = (month, book_code, product_name, customer_name, currency, amount, counted = true) =>
      rows.push({ month, book_code, source: counted ? "Invoice" : "Unspecified", product_name, customer_name, currency, amount, counted });
    for (let m = 1; m <= 12; m += 1) {
      const mm = String(m).padStart(2, "0");
      add(`2025-${mm}`, "local", "Cloud", "Apex Health Partners", "USD", 1000);
      add(`2025-${mm}`, "local", "VoyanceX", "BioCare Diagnostics", "USD", 500);
    }
    add("2025-02", "local", "Support", "Delta Medical", "EGP", 40000);
    for (let m = 1; m <= 11; m += 1) {
      const mm = String(m).padStart(2, "0");
      add(`2026-${mm}`, "local", "Cloud", "Apex Health Partners", "USD", 1500);
      add(`2026-${mm}`, "overseas", "VoyanceX", "CareFirst Health", "USD", 2000);
    }
    add("2026-02", "local", "Support", "Delta Medical", "EGP", 60000);
    add("2026-03", "local", "Untagged revenue", "Echo Clinics", "USD", 300);
    add("2026-03", "local", "Untagged revenue", "No customer", "USD", 750, false);
    FinanceMockState.analyticsRevenueRows = rows;
    return rows;
  };

  const _mockSource = (id) => FinanceMockState.revenueSources.find((s) => s.id === Number(id));

  const FinanceRevenueApi = {
    async getRevenueSources(params) {
      if (_isMock()) {
        let list = [...FinanceMockState.revenueSources];
        if (params && params.is_active !== undefined && params.is_active !== "") list = list.filter((s) => s.is_active === (params.is_active === true || params.is_active === "true"));
        return list.sort((a, b) => a.sort_order - b.sort_order);
      }
      let url = "/api/finance/revenue-sources";
      if (params) { const qs = new URLSearchParams(params).toString(); if (qs) url += `?${qs}`; }
      return apiRequest("GET", url);
    },
    async createRevenueSource(payload) {
      if (_isMock()) {
        const code = String(payload.code).trim().toLowerCase().replace(/ /g, "_");
        if (FinanceMockState.revenueSources.some((s) => s.code === code)) throw new Error(`Revenue source code '${code}' already exists`);
        const s = { id: Math.max(0, ...FinanceMockState.revenueSources.map((x) => x.id)) + 1, code, name: String(payload.name).trim(), sort_order: payload.sort_order || 0, is_active: payload.is_active !== false, is_system: false };
        FinanceMockState.revenueSources.push(s);
        return s;
      }
      return apiRequest("POST", "/api/finance/revenue-sources", payload);
    },
    async updateRevenueSource(id, payload) {
      if (_isMock()) {
        const s = _mockSource(id);
        if (!s) throw new Error("Revenue source not found");
        if (s.is_system && payload.is_active === false) throw new Error("The Invoice source is used by invoice receipts and cannot be deactivated");
        Object.assign(s, payload);
        return s;
      }
      return apiRequest("PATCH", `/api/finance/revenue-sources/${id}`, payload);
    },
    async getRevenueReceipts(params) {
      if (_isMock()) {
        let list = [...FinanceMockState.revenueReceipts];
        if (params && params.book && params.book !== "consolidated") list = list.filter((r) => r.book_code === params.book);
        return list.sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
      }
      return _getAllPages("/api/finance/revenue-receipts", params, 500);
    },
    async setMoneyInProduct(transactionId, payload) {
      if (_isMock()) {
        const id = parseInt(transactionId, 10);
        const rows = [].concat(FinanceMockState.transactions || [], FinanceMockState.revenueReceipts || []).filter((t) => t.id === id);
        if (!rows.length) throw new Error("Transaction not found");
        const product = (FinanceMockState.products || []).find((p) => p.id === payload.product_id);
        rows.forEach((t) => Object.assign(t, payload, { product_name: product ? product.name : null }));
        return { id, ...payload };
      }
      return apiRequest("PUT", `/api/finance/money-in/${transactionId}/product`, payload);
    },
    async createRevenueReceipt(payload) {
      if (_isMock()) {
        const acc = (FinanceMockState.accounts || []).find((a) => a.id === Number(payload.account_id));
        if (!acc) throw new Error("Account not found");
        if (String(payload.currency || "").toUpperCase() !== acc.currency) throw new Error(`The receipt currency (${String(payload.currency).toUpperCase()}) must match the account currency (${acc.currency}). Use an FX transfer to exchange currencies.`);
        const src = _mockSource(payload.revenue_source_id);
        if (!src) throw new Error("Revenue source not found");
        if (src.code === "invoice") throw new Error("Invoice receipts are recorded against the invoice, not as a revenue receipt");
        if (payload.period_start && payload.period_end && payload.period_end < payload.period_start) throw new Error("period_end cannot precede period_start");
        const prod = payload.product_id ? (FinanceMockState.products || []).find((p) => p.id === Number(payload.product_id)) : null;
        acc.current_balance = Math.round((Number(acc.current_balance || 0) + Number(payload.amount)) * 100) / 100;
        const r = {
          id: Math.max(9000, ...FinanceMockState.revenueReceipts.map((x) => x.id)) + 1, account_id: acc.id, account_name: acc.account_name, book_code: acc.book_code,
          date: payload.date, amount: Number(payload.amount), currency: acc.currency, direction: "in", revenue_source_id: src.id, revenue_source_name: src.name,
          product_id: prod ? prod.id : null, product_name: prod ? prod.name : null, customer_id: payload.customer_id || null, customer_name: null,
          period_start: payload.period_start || null, period_end: payload.period_end || null, memo_gross_amount: payload.memo_gross_amount ?? null,
          memo_fee_amount: payload.memo_fee_amount ?? null, reference: payload.reference || "", description: payload.description || `Revenue receipt: ${src.name}`,
          is_reversal: false, has_attachment: false, attachment_name: null,
        };
        FinanceMockState.revenueReceipts.push(r);
        return r;
      }
      return apiRequest("POST", "/api/finance/revenue-receipts", payload, true, (root._intentHeaders ? root._intentHeaders("/api/finance/revenue-receipts", payload) : {}));
    },
    async reverseRevenueReceipt(id, payload) {
      if (_isMock()) {
        const orig = FinanceMockState.revenueReceipts.find((r) => r.id === Number(id));
        if (!orig) throw new Error("Revenue receipt not found");
        if (orig.is_reversal) throw new Error("A reversal cannot be reversed");
        if (FinanceMockState.revenueReceipts.some((r) => r.reference === `REV-${orig.id}`)) throw new Error("This receipt has already been reversed");
        const today = new Date().toISOString().slice(0, 10);
        const revDate = (payload && payload.reversal_date) || today;
        if (!/^\d{4}-\d{2}-\d{2}$/.test(revDate)) throw new Error("The reversal date must be a date in the form YYYY-MM-DD");
        if (revDate > today) throw new Error("The reversal date cannot be in the future");
        if (orig.date && revDate < orig.date) throw new Error(`The reversal date cannot be before the receipt date (${orig.date})`);
        const acc = (FinanceMockState.accounts || []).find((a) => a.id === orig.account_id);
        if (acc) acc.current_balance = Math.round((Number(acc.current_balance || 0) - orig.amount) * 100) / 100;
        const rev = { ...orig, id: Math.max(9000, ...FinanceMockState.revenueReceipts.map((x) => x.id)) + 1, direction: "out", is_reversal: true, date: revDate, reference: `REV-${orig.id}`, description: `Reversal of revenue receipt #${orig.id}: ${payload.reason}` };
        FinanceMockState.revenueReceipts.push(rev);
        return rev;
      }
      return apiRequest("POST", `/api/finance/revenue-receipts/${id}/reverse`, payload, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/revenue-receipts/${id}/reverse`, payload) : {}));
    },
    async uploadRevenueReceiptAttachment(id, file) {
      if (_isMock()) {
        const r = FinanceMockState.revenueReceipts.find((x) => x.id === Number(id));
        if (!r) throw new Error("Revenue receipt not found");
        r.has_attachment = true;
        r.attachment_name = (file && file.name) || "receipt.pdf";
        return r;
      }
      const formData = new FormData();
      formData.append("file", file);
      return apiRequest("POST", `/api/finance/revenue-receipts/${id}/attachment`, formData);
    },
    // Analytics page (D-068): consolidated rows of every currency, split by the book of the receiving account
    async getAnalyticsRevenue(range = {}) {
      const params = { ...range, currency: "ALL", book: "consolidated" };
      if (_isMock()) {
        const from = (params.date_from || "").slice(0, 7);
        const to = (params.date_to || "9999-12").slice(0, 7);
        return { rows: _mockAnalyticsRows().filter((r) => r.month >= from && r.month <= to) };
      }
      return apiRequest("GET", `/api/finance/reports/revenue-breakdown?${new URLSearchParams(params).toString()}`);
    },
    async getRevenueBreakdown(params = {}) {
      params = _withBook(params, "revenue");
      if (_isMock()) {
        // Mirrors the backend: revenue receipts grouped by month, book, source, product and customer, per currency
        const rows = {};
        const add = (r, signed) => {
          if (params.book && params.book !== "consolidated" && r.book_code !== params.book) return;
          if (params.currency && String(params.currency).toUpperCase() !== "ALL" && r.currency !== String(params.currency).toUpperCase()) return;
          const product = r.product_name || "Untagged revenue";
          const key = [r.date.slice(0, 7), r.book_code, r.revenue_source_name, product, r.currency].join("|");
          rows[key] = rows[key] || { month: r.date.slice(0, 7), book_code: r.book_code, source: r.revenue_source_name, product_id: r.product_id, product_name: product, customer_name: r.customer_name || "No customer", currency: r.currency, amount: 0 };
          rows[key].amount = Math.round((rows[key].amount + signed) * 100) / 100;
        };
        FinanceMockState.revenueReceipts.forEach((r) => add(r, r.direction === "out" ? -r.amount : r.amount));
        // Invoice receipts from the sales invoices that are paid or partly paid (Local book, source Invoice)
        (FinanceMockState.invoices || []).filter((i) => Number(i.amount_paid || 0) > 0).forEach((i) => {
          const acc = (FinanceMockState.accounts || []).find((a) => a.id === i.expected_bank_account_id);
          const book = acc ? acc.book_code : "local";
          const lines = i.lines || [];
          const total = lines.reduce((s, l) => s + Number(l.line_total || 0), 0) || 1;
          if (lines.length) {
            lines.forEach((l) => add({ date: i.issue_date, book_code: book, revenue_source_name: "Invoice", product_id: l.product_id || null, product_name: l.product_name || null, customer_name: i.customer_name, currency: i.currency }, Number(i.amount_paid) * (Number(l.line_total || 0) / total)));
          }
        });
        const out = Object.values(rows).sort((a, b) => a.month.localeCompare(b.month) || a.book_code.localeCompare(b.book_code) || a.source.localeCompare(b.source) || a.product_name.localeCompare(b.product_name));
        const totals = {};
        const untagged = {};
        out.forEach((r) => {
          totals[r.currency] = Math.round(((totals[r.currency] || 0) + r.amount) * 100) / 100;
          if (r.product_name === "Untagged revenue") untagged[r.currency] = Math.round(((untagged[r.currency] || 0) + r.amount) * 100) / 100;
        });
        const untagged_items = FinanceMockState.revenueReceipts
          .filter((r) => r.direction !== "out" && !r.product_id && !r.reversed && (!params.book || params.book === "consolidated" || r.book_code === params.book))
          .map((r) => ({ kind: "transaction", id: r.id, label: r.description || r.reference || `#${r.id}`, date: r.date, currency: r.currency, amount: r.amount, customer_id: r.customer_id || null, customer_name: r.customer_name || null, revenue_source_id: r.revenue_source_id || null }));
        (FinanceMockState.invoices || []).filter((i) => Number(i.amount_paid || 0) > 0 && (i.lines || []).some((l) => !l.product_id)).forEach((i) => {
          const total = i.lines.reduce((s, l) => s + Number(l.line_total || 0), 0) || 1;
          const share = i.lines.filter((l) => !l.product_id).reduce((s, l) => s + Number(l.line_total || 0), 0) / total;
          untagged_items.push({ kind: "invoice", id: i.id, label: i.invoice_number, date: i.issue_date, currency: i.currency, amount: Math.round(Number(i.amount_paid) * share * 100) / 100, customer_id: i.customer_id || null, customer_name: i.customer_name || null, revenue_source_id: null });
        });
        return { untagged_items, book: params.book || null, date_from: params.date_from || null, date_to: params.date_to || null, currency: (params.currency || "ALL").toUpperCase(), rows: out, totals_by_currency: totals, untagged_by_currency: untagged, conversion_policy: "One figure per currency. Currencies are never added together and no converted total is shown." };
      }
      const qs = new URLSearchParams(params).toString();
      return apiRequest("GET", `/api/finance/reports/revenue-breakdown${qs ? "?" + qs : ""}`);
    },
  };

  root.FinanceRevenueApi = FinanceRevenueApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceRevenueApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceRevenueApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/bills-api.js
 * Finance API - Bills & Payables domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});
  // YYYY-MM-DD for today plus n days (mock data that must stay "recent" for the Bills page cards)
  const _mockIsoDay = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };

  // Vendor Bill Workflow v2 (D-016): mirrors be/finance/bill_status.py
  const BILL_STATUSES = ["draft", "pending_approval", "rejected", "approved", "scheduled", "partially_paid", "paid", "void"];
  const BILL_OPEN_STATUSES = ["approved", "scheduled", "partially_paid"];
  const BILL_TRANSITIONS = {
    submit: { draft: "pending_approval", rejected: "pending_approval" },
    send_back: { approved: "pending_approval", scheduled: "pending_approval" },
    withdraw: { pending_approval: "draft" },
    approve: { pending_approval: "approved" },
    reject: { pending_approval: "rejected" },
    schedule: { approved: "scheduled" },
    unschedule: { scheduled: "approved" },
    pay: { approved: "partially_paid", scheduled: "partially_paid", partially_paid: "partially_paid" },
    reverse_payment: { paid: "approved", partially_paid: "approved" },
    void: { draft: "void", pending_approval: "void", rejected: "void", approved: "void", scheduled: "void" },
  };
  const _billAllowedActions = (status) => Object.keys(BILL_TRANSITIONS).filter((a) => BILL_TRANSITIONS[a][status]);
  const _can = (key) => typeof SessionInfo === "undefined" || typeof SessionInfo.hasPermission !== "function" || SessionInfo.hasPermission(key);
  const _forbid = (key) => {
    const err = new Error(`Permission denied: '${key}' required`);
    err.status = 403;
    return err;
  };
  const SERVER_OWNED = ["status", "approval_status", "approved_by", "approved_at", "approval_comment", "requires_approval", "created_by", "voucher_number", "amount_paid", "is_reviewed", "scheduled_payment_date"];
  const _refuseServerOwned = (payload) => {
    const sent = SERVER_OWNED.filter((k) => k in payload);
    if (sent.length) {
      const err = new Error(`${sent.join(", ")} cannot be set by the client; set by the server through bill actions`);
      err.status = 422;
      throw err;
    }
  };
  // Mirrors be/finance/bill_payment_rules.py and settlement_service.settle_bill (D-018)
  const BILL_PAYMENT_TYPES = { cash: ["CASH"], bank: ["OUTBOUND_TRANS", "CHK", "DEBIT_CARD"] };
  const BILL_PAYMENT_METHOD = { CASH: "cash", OUTBOUND_TRANS: "bank_transfer", CHK: "cheque", DEBIT_CARD: "card" };
  const _paymentError = (code, message) => {
    const err = new Error(message);
    err.status = 400;
    err.detail = { code, message };
    return err;
  };
  const _checkBillPayment = (bill, payload, paidSoFar) => {
    const account = (FinanceMockState.accounts || []).find((a) => a.id === parseInt(payload.bank_account_id, 10));
    if (!account) throw new Error(`Bank account ${payload.bank_account_id} not found`);
    const pt = (FinanceMockState.paymentTypes || []).find((t) => t.id === parseInt(payload.payment_type_id, 10));
    const allowed = BILL_PAYMENT_TYPES[(account.account_type || "bank").toLowerCase()] || [];
    if (!pt || !pt.is_active || !allowed.includes(pt.code)) {
      throw _paymentError("payment_type_not_allowed", `Payment type '${pt ? pt.name : payload.payment_type_id}' cannot be used to pay a bill from a ${account.account_type} account.`);
    }
    if (pt.code === "CHK" && !String(payload.cheque_number || "").trim()) {
      throw _paymentError("cheque_number_required", "A cheque number is required for a cheque payment.");
    }
    if (String(account.currency || "").toUpperCase() !== String(bill.currency || "").toUpperCase()) {
      throw _paymentError("currency_mismatch", `Account currency (${account.currency}) differs from the bill currency (${bill.currency}). Transfer funds into a ${bill.currency} account first.`);
    }
    const pAmt = parseFloat(payload.amount);
    const remaining = round(bill.total - paidSoFar, 2);
    const wht = round(bill.withholding_amount || 0, 2);
    if (wht > 0) {
      // One payment of total - withholding settles a bill with withholding
      const cashDue = round(bill.total - wht, 2);
      if (paidSoFar > 0.001 || Math.abs(pAmt - cashDue) > 0.01) {
        throw _paymentError("withholding_payment_mismatch", `This bill has ${wht.toFixed(2)} withholding tax: one payment of ${cashDue.toFixed(2)} (the total minus the withholding) settles it.`);
      }
    } else if (pAmt > remaining + 0.01) {
      throw new Error(`Payment amount ($${pAmt.toFixed(2)}) exceeds remaining balance ($${remaining.toFixed(2)}).`);
    }
    if (round(account.current_balance || 0, 4) + 0.0001 < pAmt) {
      throw _paymentError("insufficient_balance", `Account '${account.account_name}' balance (${Number(account.current_balance).toFixed(2)} ${account.currency}) is below the payment (${pAmt.toFixed(2)}).`);
    }
    return { account, pt, pAmt };
  };
  // DOC-ID-1: the company's bill ID is BILL-<YYYY>-<nnnn>, assigned when a bill leaves Draft (highest of the year + 1)
  const _mockNextBillNumber = (year) => {
    const y = Number(year) || new Date().getFullYear();
    let max = 0;
    for (const b of FinanceMockState.bills) {
      const m = /^BILL-(\d{4})-(\d+)$/.exec(b.bill_number || "");
      if (m && Number(m[1]) === y) max = Math.max(max, Number(m[2]));
    }
    return `BILL-${y}-${String(max + 1).padStart(4, "0")}`;
  };
  // The paper number of an approval, YYNNNN, one sequence per year (as the server does); overseas SUB- bills get none
  const _mockAssignVoucher = (bill) => {
    if (bill.voucher_number || String(bill.bill_number || "").toUpperCase().startsWith("SUB-")) return;
    const yy = String(new Date().getFullYear()).slice(2);
    let max = 0;
    for (const b of FinanceMockState.bills) {
      const v = String(b.voucher_number || "");
      if (v.startsWith(yy)) max = Math.max(max, Number(v.slice(2)));
    }
    bill.voucher_number = `${yy}${String(max + 1).padStart(4, "0")}`;
  };
  const _mockAssignBillNumber = (bill) => {
    if (!bill.bill_number) bill.bill_number = _mockNextBillNumber(String(bill.issue_date || "").slice(0, 4));
  };
  // A bill ID typed by the user: BILL-<year>-<n> for the fixed year, padded, not used by another bill (as the server does)
  const _mockCleanBillNumber = (requested, issueDate, frozenYear, excludeId) => {
    const m = /^BILL-(\d{4})-(\d{1,6})$/.exec(String(requested || "").trim().toUpperCase());
    if (!m) throw new Error("Bill ID must look like BILL-2026-0001");
    const year = frozenYear || String(issueDate || "").slice(0, 4);
    if (year && m[1] !== String(year)) throw new Error(`The year of a bill ID is fixed: it must start with BILL-${year}-`);
    const id = `BILL-${m[1]}-${m[2].padStart(4, "0")}`;
    // seeds may hold unpadded numbers (BILL-2026-001): compare by year and number
    const same = (n) => { const x = /^BILL-(\d{4})-(\d+)$/.exec(n || ""); return x && x[1] === m[1] && Number(x[2]) === Number(m[2]); };
    if (FinanceMockState.bills.some((b) => b.id !== excludeId && same(b.bill_number))) throw new Error(`Bill ID '${id}' is already in use`);
    return id;
  };
  const _missingToLeaveDraft = (b) => {
    const errors = [];
    const need = (field, value, msg) => { if (value === null || value === undefined || String(value).trim() === "") errors.push({ loc: ["body", field], msg, type: "missing_field" }); };
    need("vendor_id", b.vendor_id, "Vendor is required");
    need("issue_date", b.issue_date, "Issue date is required");
    need("due_date", b.due_date, "Due date is required");
    if (!b.category_id && !String(b.category || "").trim()) errors.push({ loc: ["body", "category"], msg: "Category is required", type: "missing_field" });
    return errors;
  };
  // Tax status (D-065), as the server does: a label from the bill, else the vendor's default
  const _mockVendorTaxDefault = (vendorId) => {
    const v = (FinanceMockState.vendors || []).find((x) => x.id === parseInt(vendorId, 10));
    return (v && v.default_tax_status) || null;
  };
  const _mockTaxApplies = (currency) => String(currency || "EGP").toUpperCase() === "EGP";
  const _mockRequireTaxStatus = (errors, b) => {
    if (!_mockTaxApplies(b.currency) || b.tax_status || String(b.bill_number || "").toUpperCase().startsWith("SUB-")) return errors;
    errors.push({ loc: ["body", "tax_status"], msg: "Tax status is required (Taxable or Non-taxable)", type: "missing_field" });
    return errors;
  };
  const _validationError = (errors) => {
    const err = new Error(errors.map((e) => e.msg).join("; "));
    err.status = 422;
    err.detail = errors;
    return err;
  };
  // Where a bill sits for the Bills page (mirrors be/finance/books.py bill_placements, Bills redesign D1):
  // paid -> the paying account's book; unpaid -> the vendor's most recent payment's book; else the default (Local) book.
  const _billPlacement = (b) => {
    const accounts = FinanceMockState.accounts || [];
    const payments = FinanceMockState.billPayments || [];
    const bills = FinanceMockState.bills || [];
    const place = (source, p) => {
      const acc = p ? accounts.find((a) => a.id === p.bank_account_id) : null;
      return { book: (acc && acc.book_code) || "local", book_source: source, paid_from_account_name: acc ? acc.account_name : null };
    };
    const own = payments.filter((p) => p.related_bill_id === b.id).sort((x, y) => x.id - y.id);
    if (own.length) return place("paid", own[0]);
    const vendorPays = payments
      .filter((p) => { const pb = bills.find((x) => x.id === p.related_bill_id); return pb && pb.vendor_id === b.vendor_id; })
      .sort((x, y) => y.id - x.id);
    if (vendorPays.length) return place("inferred", vendorPays[0]);
    return { book: "local", book_source: "default", paid_from_account_name: null };
  };
  const _withFlags = (b) => ({ ...b, ..._billPlacement(b), is_subscription: !!b.subscription_name, is_overdue: _billIsOverdue(b), allowed_actions: _billAllowedActions(b.status) });
  const _billInAttention = (b) => ["draft", "pending_approval", "rejected"].includes(b.status) || _billIsOverdue(b);
  const _billRemaining = (b) => Math.max(0, round((b.total || 0) - (b.amount_paid || 0), 2));
  const _sumByCurrency = (items) => {
    const totals = {};
    items.forEach(([cur, amt]) => { totals[cur] = round((totals[cur] || 0) + amt, 2); });
    return Object.keys(totals).sort().map((currency) => ({ currency, amount: totals[currency] }));
  };
  const _billNext = (action, bill) => {
    const target = (BILL_TRANSITIONS[action] || {})[bill.status];
    if (!target) {
      const err = new Error(`Cannot ${action.replace("_", " ")} a bill in '${bill.status}' status`);
      err.status = 409;
      err.detail = { code: "invalid_transition", message: err.message, action, current_status: bill.status, allowed_actions: _billAllowedActions(bill.status) };
      throw err;
    }
    return target;
  };
  const _billIsOverdue = (b) => {
    if (!BILL_OPEN_STATUSES.includes(b.status) || !b.due_date) return false;
    return b.due_date < new Date().toISOString().slice(0, 10);
  };
  const _billDerivePaymentStatus = (bill) => {
    if (["draft", "pending_approval", "rejected", "void"].includes(bill.status)) return bill.status;
    const paid = round(bill.amount_paid || 0, 2);
    if (paid > 0.001) return paid >= bill.total - 0.01 ? "paid" : "partially_paid";
    return bill.scheduled_payment_date ? "scheduled" : "approved";
  };
  root.FinanceBillStatus = { BILL_STATUSES, BILL_OPEN_STATUSES, BILL_TRANSITIONS, derivePaymentStatus: _billDerivePaymentStatus };

  if (!FinanceMockState.vendors) {
    FinanceMockState.vendors = [
    { id: 1, name: "Amazon Web Services", legal_name: "Amazon Web Services Inc", category: "Infrastructure", default_category_id: 8, contact_name: "AWS Accounts Team", contact_email: "aws-receivables@amazon.com", contact_phone: "+1 800-555-0199", tax_id: "VAT-1294819", remit_address: "410 Terry Ave N, Seattle WA", country: "United States", payment_terms_days: 30, default_currency: "USD", default_department: "Engineering", tax_treatment: "standard", default_tax_status: "taxable", onboarding_status: "active", notes: "Hosting & compute", is_active: true },
    { id: 2, name: "Slack Technologies", legal_name: "Slack Technologies LLC", category: "SaaS", default_category_id: 9, contact_name: "Sales Billing", contact_email: "billing@slack.com", contact_phone: "+1 800-555-0188", tax_id: "VAT-9988112", remit_address: "500 Howard St, San Francisco CA", country: "United States", payment_terms_days: 15, default_currency: "USD", default_department: "Operations", tax_treatment: "standard", default_tax_status: "non_taxable", onboarding_status: "active", notes: "Team communication", is_active: true },
    { id: 3, name: "Google Workspace", legal_name: "Google LLC", category: "Software", default_category_id: null, contact_name: "Google Cloud Sales", contact_email: "billing@google.com", contact_phone: "+1 800-555-0100", tax_id: "VAT-5544332", remit_address: "1600 Amphitheatre Pkwy, Mountain View CA", country: "United States", payment_terms_days: 30, default_currency: "USD", default_department: "Engineering", tax_treatment: "standard", default_tax_status: null, onboarding_status: "active", notes: "Productivity suite", is_active: true },
  ];
  }

  if (!FinanceMockState.vendorPaymentInstructions) {
    FinanceMockState.vendorPaymentInstructions = [
    { id: 1, vendor_id: 1, payment_method: "bank_transfer", bank_name: "JPMorgan Chase Bank", account_holder_name: "Amazon Web Services Inc", account_number: "98765432104821", routing_number: "021000021", swift_code: "CHASUS33", iban: "US99CHAS021000021987654321", verification_status: "verified", verified_by: "admin@hrflow.test", verified_at: "2026-09-01T10:00:00", is_active: true, effective_date: "2026-01-01", notes: "Direct ACH Wire Instructions" },
    { id: 2, vendor_id: 2, payment_method: "bank_transfer", bank_name: "Silicon Valley Bank", account_holder_name: "Slack Technologies LLC", account_number: "12345678901122", routing_number: "121140399", swift_code: "SVBKUS6S", iban: "US44SVBK121140399123456789", verification_status: "unverified", verified_by: null, verified_at: null, is_active: true, effective_date: "2026-01-01", notes: "Pending vendor bank verification" },
  ];
  }

  if (!FinanceMockState.bills) {
    FinanceMockState.bills = [
    { id: 1, vendor_id: 1, vendor_name: "Amazon Web Services", bill_number: "BILL-2026-001", vendor_reference: "AWS-INV-001", category_id: 8, category: "Infrastructure", department: "Engineering", legal_entity: "Voyance Health Inc", issue_date: "2026-09-01", due_date: "2026-09-30", status: "approved", currency: "USD", subtotal: 4200.0, tax_amount: 0.0, total: 4200.0, amount_paid: 0.0, requires_approval: false, capture_source: "manual", extraction_confidence: 1.0, is_reviewed: true, notes: "September cloud hosting", created_at: "2026-09-01T08:00:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 1, bill_id: 1, description: "EC2 + S3 usage", quantity: 1, unit_price: 4200.0, line_total: 4200.0 }] },
    { id: 2, vendor_id: 2, vendor_name: "Slack Technologies", bill_number: "BILL-2026-002", category_id: 9, category: "SaaS", department: "Operations", legal_entity: "Voyance Health Inc", issue_date: "2026-09-03", due_date: "2026-09-18", status: "paid", currency: "USD", subtotal: 320.0, tax_amount: 0.0, total: 320.0, amount_paid: 320.0, requires_approval: false, capture_source: "manual", extraction_confidence: 1.0, is_reviewed: true, notes: "Team plan renewal", created_at: "2026-09-03T09:00:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 2, bill_id: 2, description: "Slack Business+ (40 seats)", quantity: 40, unit_price: 8.0, line_total: 320.0 }] },
    { id: 3, vendor_id: 1, vendor_name: "Amazon Web Services", bill_number: "BILL-2026-003", category_id: null, category: "", department: "", legal_entity: "Voyance Health Inc", issue_date: "2026-09-08", due_date: "2026-10-08", status: "draft", currency: "USD", subtotal: 1850.0, tax_amount: 0.0, total: 1850.0, amount_paid: 0.0, requires_approval: false, capture_source: "upload", extraction_confidence: 0.82, missing_fields: "category,department", is_reviewed: false, file_fingerprint: "sha256-aws-oct", attachment_name: "aws_september_invoice.pdf", attachment_url: "/api/finance/bills/3/attachment", notes: "Scanned PDF invoice awaiting coding", created_at: "2026-09-08T11:00:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 3, bill_id: 3, description: "Database Aurora Serverless", quantity: 1, unit_price: 1850.0, line_total: 1850.0 }] },
    { id: 4, vendor_id: 2, vendor_name: "Slack Technologies", bill_number: "BILL-2026-004", category_id: 9, category: "SaaS", department: "Engineering", legal_entity: "Voyance Health Inc", issue_date: "2026-09-05", due_date: "2026-09-25", status: "draft", currency: "USD", subtotal: 750.0, tax_amount: 0.0, total: 750.0, amount_paid: 0.0, requires_approval: false, capture_source: "upload", extraction_confidence: 0.94, missing_fields: "cost_center", is_reviewed: false, notes: "Needs cost center assignment", created_at: "2026-09-05T09:30:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 4, bill_id: 4, description: "Slack Enterprise Grid Add-on", quantity: 1, unit_price: 750.0, line_total: 750.0 }] },
    { id: 5, vendor_id: 1, vendor_name: "Amazon Web Services", bill_number: "BILL-2026-005", category_id: 8, category: "Infrastructure", department: "Engineering", legal_entity: "Voyance Health Inc", issue_date: "2026-09-09", due_date: "2026-10-09", status: "pending_approval", currency: "USD", subtotal: 8900.0, tax_amount: 0.0, total: 8900.0, amount_paid: 0.0, requires_approval: true, approval_status: "pending", capture_source: "manual", extraction_confidence: 1.0, is_reviewed: true, notes: "Requires VP approval for >$5k", created_at: "2026-09-09T14:00:00", created_by: "mock.creator@hrflow.test", lines: [{ id: 5, bill_id: 5, description: "Direct Connect 10G link", quantity: 1, unit_price: 8900.0, line_total: 8900.0 }] },
    { id: 6, vendor_id: 2, vendor_name: "Slack Technologies", bill_number: "BILL-2026-006", category_id: 9, category: "SaaS", department: "Operations", legal_entity: "Voyance Health Inc", issue_date: "2026-09-03", due_date: "2026-09-18", status: "rejected", currency: "USD", subtotal: 320.0, tax_amount: 0.0, total: 320.0, amount_paid: 0.0, requires_approval: false, capture_source: "upload", extraction_confidence: 0.70, file_fingerprint: "sha256-slack-dup-10", attachment_name: "slack_renewal_receipt.pdf", attachment_url: "/api/finance/bills/6/attachment", is_reviewed: false, approval_status: "rejected", approval_comment: "Duplicate of BILL-2026-002", notes: "Suspected duplicate of BILL-2026-002", created_at: "2026-09-03T10:00:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 6, bill_id: 6, description: "Slack duplicate upload", quantity: 1, unit_price: 320.0, line_total: 320.0 }] },
    { id: 7, vendor_id: 1, vendor_name: "Amazon Web Services", bill_number: "BILL-2026-007", category_id: 8, category: "Infrastructure", department: "Engineering", legal_entity: "Voyance Health Inc", issue_date: "2026-09-20", due_date: _mockIsoDay(30), status: "scheduled", scheduled_payment_date: _mockIsoDay(25), currency: "USD", subtotal: 640.0, tax_amount: 0.0, total: 640.0, amount_paid: 0.0, approval_status: "approved", capture_source: "manual", extraction_confidence: 1.0, is_reviewed: true, notes: "Scheduled support plan", created_at: "2026-09-20T09:00:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 7, bill_id: 7, description: "Support plan", quantity: 1, unit_price: 640.0, line_total: 640.0 }] },
    { id: 8, vendor_id: 2, vendor_name: "Slack Technologies", bill_number: "BILL-2026-008", category_id: 9, category: "SaaS", department: "Operations", legal_entity: "Voyance Health Inc", issue_date: "2026-09-02", due_date: "2026-09-30", status: "void", void_reason: "Duplicate", voided_by: "mock.admin@hrflow.test", currency: "USD", subtotal: 99.0, tax_amount: 0.0, total: 99.0, amount_paid: 0.0, capture_source: "manual", extraction_confidence: 1.0, is_reviewed: true, notes: "Cancelled add-on", created_at: "2026-09-02T09:00:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 8, bill_id: 8, description: "Add-on", quantity: 1, unit_price: 99.0, line_total: 99.0 }] },
    // Overseas book demo (Bills redesign): a subscription bill paid from the Overseas account, and a later unpaid bill of the same vendor that inherits that book
    { id: 9, vendor_id: 3, vendor_name: "Google Workspace", bill_number: "SUB-3-Google_Workspace-" + _mockIsoDay(-12).replace(/-/g, ""), category_id: 9, category: "SaaS", department: "Operations", legal_entity: "Voyance Health Inc", issue_date: _mockIsoDay(-12), due_date: _mockIsoDay(-2), status: "paid", currency: "USD", subtotal: 412.6, tax_amount: 0.0, total: 412.6, amount_paid: 412.6, requires_approval: false, capture_source: "manual", extraction_confidence: 1.0, is_reviewed: true, subscription_name: "Google Workspace", notes: "Monthly workspace charge", created_at: "2026-09-12T09:00:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 9, bill_id: 9, description: "Workspace Business Plus", quantity: 1, unit_price: 412.6, line_total: 412.6 }] },
    { id: 10, vendor_id: 3, vendor_name: "Google Workspace", bill_number: "SUB-3-Google_Workspace-" + _mockIsoDay(-40).replace(/-/g, ""), category_id: 9, category: "SaaS", department: "Operations", legal_entity: "Voyance Health Inc", issue_date: _mockIsoDay(-40), due_date: _mockIsoDay(-6), status: "approved", currency: "USD", subtotal: 398.2, tax_amount: 0.0, total: 398.2, amount_paid: 0.0, requires_approval: false, approval_status: "approved", capture_source: "manual", extraction_confidence: 1.0, is_reviewed: true, subscription_name: "Google Workspace", notes: "Awaiting payment", created_at: "2026-09-12T09:30:00", created_by: "mock.ap@hrflow.test", lines: [{ id: 10, bill_id: 10, description: "Workspace Business Plus", quantity: 1, unit_price: 398.2, line_total: 398.2 }] },
  ];
  }

  if (!FinanceMockState.billPayments) {
    FinanceMockState.billPayments = [
    { id: 1, related_bill_id: 2, amount: 320.0, currency: "USD", payment_date: "2026-09-04", bank_account_id: 1, method: "bank_transfer", reference: "ACH-SLACK-01", is_reversed: false, created_at: "2026-09-04T10:00:00" },
    { id: 2, related_bill_id: 9, amount: 412.6, currency: "USD", payment_date: _mockIsoDay(0), bank_account_id: 5, method: "bank_transfer", reference: "WIRE-GW-01", is_reversed: false, created_at: "2026-09-12T10:00:00" },
  ];
  }

  const FinanceBillsApi = {
// Vendor Bills
  async getBills(params) {
    if (_isMock()) {
      let list = FinanceMockState.bills.map((b) => _withFlags(b));
      if (params && params.queue) {
        const q = params.queue.toLowerCase().trim();
        if (BILL_STATUSES.includes(q)) list = list.filter((b) => b.status === q);
        else if (q === "all") list = list.filter((b) => b.status !== "void");
        else if (q === "to_pay") list = list.filter((b) => BILL_OPEN_STATUSES.includes(b.status));
        else if (q === "overdue") list = list.filter((b) => b.is_overdue);
        else if (q === "attention") list = list.filter((b) => _billInAttention(b));
      } else if (params && params.status) {
        list = list.filter((b) => b.status === params.status);
      }
      if (params && params.book && params.book !== "consolidated") list = list.filter((b) => b.book === params.book);
      if (params && params.kind === "subscription") list = list.filter((b) => b.is_subscription);
      if (params && params.kind === "one_off") list = list.filter((b) => !b.is_subscription);
      if (params && params.tax_status) list = list.filter((b) => params.tax_status === "missing" ? !b.tax_status && b.currency === "EGP" : b.tax_status === params.tax_status);
      if (params && String(params.overdue) === "true") list = list.filter((b) => b.is_overdue);
      if (params && params.vendor_id) list = list.filter((b) => b.vendor_id === parseInt(params.vendor_id, 10));
      if (params && params.has_attachment !== undefined && params.has_attachment !== null && params.has_attachment !== "") {
        const hasAtt = String(params.has_attachment).toLowerCase() === "true" || params.has_attachment === true;
        list = list.filter((b) => hasAtt ? !!(b.attachment_name || b.attachment_url) : !(b.attachment_name || b.attachment_url));
      }
      if (params && params.search) {
        const s = params.search.toLowerCase();
        list = list.filter((b) => (b.bill_number && b.bill_number.toLowerCase().includes(s)) || (b.vendor_name || "").toLowerCase().includes(s) || (b.department || "").toLowerCase().includes(s) || (b.category || "").toLowerCase().includes(s));
      }
      return list;
    }
    return _getAllPages("/api/finance/bills", params, 100);
  },
  async getBillQueueCounts(params) {
    if (_isMock()) {
      let list = FinanceMockState.bills || [];
      if (params && params.vendor_id) list = list.filter((b) => b.vendor_id === parseInt(params.vendor_id, 10));
      if (params && params.book && params.book !== "consolidated") list = list.filter((b) => _billPlacement(b).book === params.book);
      const counts = { overdue: 0, all: 0, attention: 0, to_pay: 0 };
      BILL_STATUSES.forEach((st) => { counts[st] = 0; });
      for (const b of list) {
        const st = (b.status || "").toLowerCase();
        if (!(st in counts)) continue;
        counts[st]++;
        if (st === "void") continue;
        counts.all++;
        if (_billIsOverdue(b)) counts.overdue++;
        if (BILL_OPEN_STATUSES.includes(st)) counts.to_pay++;
        if (_billInAttention(b)) counts.attention++;
      }
      return counts;
    }
    let url = "/api/finance/bills/queue-counts";
    if (params) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },
  // Cards on the Bills page: money per currency (never added across currencies), plus bills awaiting approval
  async getBillsSummary(params) {
    if (_isMock()) {
      const book = params && params.book && params.book !== "consolidated" ? params.book : null;
      const scoped = (FinanceMockState.bills || []).filter((b) => !book || _billPlacement(b).book === book);
      const open = scoped.filter((b) => BILL_OPEN_STATUSES.includes(b.status));
      const late = open.filter((b) => _billIsOverdue(b));
      const month = new Date().toISOString().slice(0, 7);
      const paid = (FinanceMockState.billPayments || []).filter((p) => !p.is_reversed && String(p.payment_date || "").startsWith(month) && scoped.some((b) => b.id === p.related_bill_id));
      const bucket = (rows) => ({ count: rows.length, totals: _sumByCurrency(rows) });
      return {
        book: book || "consolidated",
        to_pay: bucket(open.map((b) => [b.currency, _billRemaining(b)])),
        overdue: bucket(late.map((b) => [b.currency, _billRemaining(b)])),
        paid_this_month: bucket(paid.map((p) => [p.currency, Number(p.amount || 0)])),
        awaiting_approval: scoped.filter((b) => b.status === "pending_approval").length,
      };
    }
    let url = "/api/finance/bills/summary";
    if (params) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },
  async getNextBillNumber(year) {
    if (_isMock()) {
      const y = Number(year) || new Date().getFullYear();
      return { year: y, bill_number: _mockNextBillNumber(y), prefix: `BILL-${y}-` };
    }
    return apiRequest("GET", `/api/finance/bills/next-number${year ? `?year=${encodeURIComponent(year)}` : ""}`);
  },
  async checkDuplicateBills(payload) {
    if (_isMock()) {
      const candidates = [];
      const cleanNum = (v) => (!v ? "" : String(v).toLowerCase().replace(/[^a-z0-9]/g, ""));
      const normNum = cleanNum(payload.vendor_reference);
      const targetVend = payload.vendor_id ? parseInt(payload.vendor_id, 10) : null;
      const targetTotal = payload.total !== undefined && payload.total !== null ? parseFloat(payload.total) : null;

      for (const b of FinanceMockState.bills) {
        if (payload.exclude_id && b.id === parseInt(payload.exclude_id, 10)) continue;
        if (b.status === "void") continue;

        let matched_field = null;
        let matching_val = "";

        if (payload.file_fingerprint && b.file_fingerprint && payload.file_fingerprint === b.file_fingerprint) {
          matched_field = "file_fingerprint";
          matching_val = payload.file_fingerprint.slice(0, 16) + "...";
        } else if (targetVend && b.vendor_id === targetVend && normNum && normNum === cleanNum(b.vendor_reference)) {
          matched_field = "vendor_reference";
          matching_val = b.vendor_reference;
        } else if (targetVend && b.vendor_id === targetVend && targetTotal !== null && Math.abs((b.total || 0) - targetTotal) < 0.01 && payload.issue_date && b.issue_date === payload.issue_date) {
          matched_field = "amount_and_date";
          matching_val = `$${b.total.toFixed(2)} on ${b.issue_date}`;
        }

        if (matched_field) {
          candidates.push({
            id: b.id,
            bill_number: b.bill_number,
            vendor_reference: b.vendor_reference || null,
            vendor_id: b.vendor_id,
            vendor_name: b.vendor_name,
            issue_date: b.issue_date,
            total: b.total,
            status: b.status,
            matched_field,
            matching_value: matching_val,
            match_reason: matched_field === "vendor_reference" ? "Same vendor invoice number for vendor" : (matched_field === "file_fingerprint" ? "Exact file content match" : "Same vendor, total, and issue date"),
          });
        }
      }
      return { has_duplicate: candidates.length > 0, candidates };
    }
    return apiRequest("POST", "/api/finance/bills/check-duplicate", payload);
  },
  async getBill(id) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(id, 10));
      if (!bill) throw new Error("Bill not found");
      return _withFlags(bill);
    }
    return apiRequest("GET", `/api/finance/bills/${id}`);
  },
  async getBillCategoryQualityReport() {
    if (_isMock()) {
      const unmatched = FinanceMockState.bills
        .filter((b) => !b.category_id || b.category === "Other")
        .map((b) => ({
          id: b.id,
          bill_number: b.bill_number,
          vendor_name: b.vendor_name,
          category_string: b.category || null,
          issue_date: b.issue_date,
          total: b.total,
          status: b.status,
        }));
      return {
        unmatched_count: unmatched.length,
        unmatched_bills: unmatched,
      };
    }
    return apiRequest("GET", "/api/finance/bills/category-quality-report");
  },
  async getCompanyDefaults() {
    if (_isMock()) {
      return {
        legal_entities: [
          { value: "Voyance Health Inc", label: "Voyance Health Inc (US)" },
          { value: "Voyance Egypt LLC", label: "Voyance Egypt LLC (EG)" },
        ],
        default_bill_legal_entity: "Voyance Health Inc",
        default_import_legal_entity: "Voyance Egypt LLC",
        default_country: "Egypt",
        default_payment_terms_days: 30,
        default_customer_currency: "USD",
        default_vendor_currency: "EGP",
      };
    }
    return apiRequest("GET", "/api/finance/company-defaults");
  },

  async createBill(payload) {
    if (_isMock()) {
      const vend = FinanceMockState.vendors.find((v) => v.id === parseInt(payload.vendor_id, 10));
      const lines = (payload.lines || []).map((ln, i) => ({
        id: Date.now() + i, bill_id: FinanceMockState.bills.length + 1,
        ...ln, line_total: ln.line_total || (ln.quantity * ln.unit_price),
      }));
      const subtotal = lines.reduce((s, l) => s + l.line_total, 0);

      _refuseServerOwned(payload);
      if (Number(payload.withholding_amount || 0) < 0) throw _validationError([{ loc: ["body", "withholding_amount"], msg: "Withholding cannot be negative", type: "value_error" }]);
      if (round(Number(payload.withholding_amount || 0), 2) > round(subtotal, 2) + 0.001) throw new Error("The withholding amount cannot exceed the bill total.");
      if (payload.save_as_draft && payload.is_paid_now) throw new Error("A draft cannot be recorded as already paid");
      const autoApproved = _can("finance.bill.approve") && !payload.save_as_draft;

      const taxStatus = _mockTaxApplies(payload.currency) ? payload.tax_status || _mockVendorTaxDefault(payload.vendor_id) : null;
      if (autoApproved || payload.is_paid_now) {
        // Leaving Draft (here: born Approved) runs the full checks
        const missing = _mockRequireTaxStatus(_missingToLeaveDraft(payload), { ...payload, tax_status: taxStatus });
        if (missing.length) throw _validationError(missing);
        const dupRes = await this.checkDuplicateBills({
          vendor_id: payload.vendor_id,
          vendor_reference: payload.vendor_reference,
          issue_date: payload.issue_date,
          total: subtotal,
          file_fingerprint: payload.file_fingerprint,
        });
        const candidates = dupRes?.candidates || [];
        if (candidates.length > 0 && !payload.is_duplicate_override) {
          throw new Error(`Potential duplicate bill detected (${candidates[0].matched_field}: ${candidates[0].matching_value}). Authorized override required.`);
        }
        if (payload.is_duplicate_override && !payload.duplicate_override_reason?.trim()) {
          throw new Error("A valid reason is required when overriding a duplicate bill detection.");
        }
      } else if (!payload.vendor_id && !payload.attachment_name) {
        throw _validationError([{ loc: ["body", "vendor_id"], msg: "A draft needs a vendor or an attachment", type: "missing_field" }]);
      }


      if (payload.is_paid_now) {
        if (!payload.payment) {
          throw new Error("Payment details (bank account, payment date) are required when 'is_paid_now' is True.");
        }
        if (!_can("finance.bill.pay") || !_can("finance.bill.approve")) throw _forbid("finance.bill.pay");
      }

      // An approver's bill is Approved on save (auto-approved) unless saved as a draft.
      const st = autoApproved ? "approved" : "draft";
      const isRev = !["upload", "ocr", "import"].includes(payload.capture_source);

      if (payload.is_paid_now) {
        const subtotalNow = (payload.lines || []).reduce((sum, ln) => sum + (ln.line_total || ln.quantity * ln.unit_price), 0);
        const whtNow = round(Number(payload.withholding_amount || 0), 2);
        const payAmt = payload.payment.amount !== null && payload.payment.amount !== undefined ? payload.payment.amount : round(subtotalNow - whtNow, 2);
        // A refused payment leaves no bill behind
        _checkBillPayment({ currency: payload.currency || "EGP", total: subtotalNow, withholding_amount: whtNow }, { ...payload.payment, amount: payAmt }, 0);
      }

      const newBill = {
        id: FinanceMockState.bills.length + 1,
        ...payload,
        status: st,
        tax_status: taxStatus,
        save_as_draft: undefined,
        amount_paid: 0.0,
        is_reviewed: isRev,
        created_by: "mock.admin@hrflow.test",
        approval_status: autoApproved ? "auto" : null,
        approved_by: autoApproved ? "mock.admin@hrflow.test" : null,
        vendor_name: vend ? vend.name : null,
        subtotal, tax_amount: 0, total: subtotal,
        withholding_amount: round(Number(payload.withholding_amount || 0), 2),
        net_payable: round(subtotal - Number(payload.withholding_amount || 0), 2),
        created_at: new Date().toISOString(),
        lines,
      };
      newBill.bill_number = newBill.bill_number ? _mockCleanBillNumber(newBill.bill_number, newBill.issue_date, null, null) : null;
      if (st !== "draft") _mockAssignBillNumber(newBill);
      if (autoApproved) _mockAssignVoucher(newBill);
      FinanceMockState.bills.push(newBill);

      // FUX-408: Record settlement if is_paid_now is True
      if (payload.is_paid_now && payload.payment) {
        await this.recordBillPayment(newBill.id, {
          bank_account_id: payload.payment.bank_account_id,
          payment_type_id: payload.payment.payment_type_id,
          payment_date: payload.payment.payment_date,
          amount: payload.payment.amount !== null && payload.payment.amount !== undefined ? payload.payment.amount : newBill.net_payable,
          reference: payload.payment.reference || "",
          details: payload.payment.details || null,
          cheque_number: payload.payment.cheque_number || null,
        });
      }

      return newBill;
    }
    return apiRequest("POST", "/api/finance/bills", payload, true, (root._intentHeaders ? root._intentHeaders("/api/finance/bills", payload) : {}));
  },
  async updateBill(id, payload) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(id, 10));
      if (!bill) throw new Error("Bill not found");

      _refuseServerOwned(payload);
      if (bill.status === "void") throw new Error("Cannot update a voided bill");

      // A material edit (vendor, currency, lines) by a user who cannot approve sends an Approved/Scheduled bill back.
      const oldLines = JSON.stringify((bill.lines || []).map((l) => [String(l.description || "").trim(), Number(l.quantity), Number(l.unit_price)]).sort());
      const newLines = payload.lines ? JSON.stringify(payload.lines.map((l) => [String(l.description || "").trim(), Number(l.quantity ?? 1), Number(l.unit_price ?? 0)]).sort()) : oldLines;
      const material = (payload.vendor_id !== undefined && parseInt(payload.vendor_id, 10) !== bill.vendor_id)
        || (payload.currency !== undefined && payload.currency !== bill.currency)
        || oldLines !== newLines;
      const sendBack = material && ["approved", "scheduled"].includes(bill.status) && !_can("finance.bill.approve");

      const newTotal = payload.lines ? payload.lines.reduce((s, l) => s + (l.line_total || l.quantity * l.unit_price), 0) : bill.total;
      const newWht = payload.withholding_amount !== undefined && payload.withholding_amount !== null ? round(Number(payload.withholding_amount), 2) : round(bill.withholding_amount || 0, 2);
      if (newWht > round(newTotal, 2) + 0.001) throw new Error("The withholding amount cannot exceed the bill total.");
      const hasLivePayments = (FinanceMockState.billPayments || []).some((p) => p.related_bill_id === bill.id && !p.is_reversed);
      if (hasLivePayments && newWht !== round(bill.withholding_amount || 0, 2)) {
        const err = new Error("The withholding amount cannot change once the bill has a payment; reverse the payment first.");
        err.status = 409;
        throw err;
      }

      const changes = { ...payload };
      const taxed = _mockTaxApplies(changes.currency || bill.currency);
      if (changes.tax_status && !taxed) throw new Error("Only EGP bills have a tax status.");
      if (!taxed) {
        changes.tax_status = null;
      } else if ("tax_status" in changes && !changes.tax_status) {
        if (bill.tax_status && bill.status !== "draft") throw new Error("The tax status can be changed but not removed once the bill has left Draft.");
      } else if (!("tax_status" in changes) && !bill.tax_status && changes.vendor_id !== undefined && parseInt(changes.vendor_id, 10) !== bill.vendor_id) {
        changes.tax_status = _mockVendorTaxDefault(changes.vendor_id);
      }
      if ("bill_number" in changes) {
        const asked = String(changes.bill_number || "").trim().toUpperCase();
        if (!asked || asked === String(bill.bill_number || "").toUpperCase()) delete changes.bill_number;
        else {
          const frozen = (/^BILL-(\d{4})-/.exec(bill.bill_number || "") || [])[1] || null;
          changes.bill_number = _mockCleanBillNumber(asked, changes.issue_date || bill.issue_date, frozen, bill.id);
        }
      }
      Object.assign(bill, changes);
      if (payload.lines) {
        bill.subtotal = payload.lines.reduce((s, l) => s + (l.line_total || l.quantity * l.unit_price), 0);
        bill.total = bill.subtotal;
      }
      bill.withholding_amount = newWht;
      bill.net_payable = round(bill.total - newWht, 2);
      if (sendBack) {
        bill.status = _billNext("send_back", bill);
        bill.scheduled_payment_date = null;
        bill.approval_status = "pending";
        bill.approved_by = null;
        bill.approved_at = null;
        bill.approval_comment = null;
      }
      return bill;
    }
    return apiRequest("PUT", `/api/finance/bills/${id}`, payload);
  },
  async voidBill(id, reason = null) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(id, 10));
      if (!bill) throw new Error("Bill not found");
      const target = _billNext("void", bill);
      const hasPayments = (FinanceMockState.billPayments || []).some((p) => p.related_bill_id === bill.id && !p.is_reversed);
      if (hasPayments || (bill.amount_paid || 0) > 0.001) {
        const err = new Error("Cannot void a bill that has unreversed payments. Reverse the payments first.");
        err.status = 409;
        err.detail = { code: "has_unreversed_payments", message: err.message, current_status: bill.status, allowed_actions: _billAllowedActions(bill.status) };
        throw err;
      }
      bill.status = target;
      bill.void_reason = reason && reason.trim() ? reason.trim() : null;
      bill.voided_by = "mock.admin@hrflow.test";
      bill.voided_at = new Date().toISOString();
      return bill;
    }
    return apiRequest("POST", `/api/finance/bills/${id}/void`, { reason: reason || null }, true, _getIdempHeaders());
  },
  // Discard a Draft: permanent delete. Every other bill is kept; cancelling is Void.
  async discardBill(id) {
    if (_isMock()) {
      const idx = FinanceMockState.bills.findIndex((b) => b.id === parseInt(id, 10));
      if (idx < 0) throw new Error("Bill not found");
      const bill = FinanceMockState.bills[idx];
      if (bill.status !== "draft") {
        const err = new Error("Only a draft can be discarded. Use Void to cancel any other bill.");
        err.status = 409;
        err.detail = { code: "delete_not_allowed", message: err.message, current_status: bill.status, allowed_actions: _billAllowedActions(bill.status) };
        throw err;
      }
      FinanceMockState.bills.splice(idx, 1);
      return bill;
    }
    return apiRequest("DELETE", `/api/finance/bills/${id}`, null, true, _getIdempHeaders());
  },
  // Several PDFs or photos at once: each file becomes its own Draft with its own vendor match
  async uploadBillFiles(files) {
    if (_isMock()) {
      const results = [];
      for (const file of files) {
        const name = file.name || "upload.pdf";
        const base = name.replace(/\.[^.]+$/, "");
        const vendor = (FinanceMockState.vendors || []).find((v) => base.toLowerCase().includes(v.name.toLowerCase().split(" ")[0]));
        const id = Math.max(0, ...FinanceMockState.bills.map((b) => b.id)) + 1;
        const bill = {
          id, vendor_id: vendor ? vendor.id : null, vendor_name: vendor ? vendor.name : null,
          vendor_to_confirm: !vendor, suggested_vendor_name: vendor ? null : base,
          bill_number: null, vendor_reference: null, issue_date: null, due_date: null, status: "draft", currency: "EGP",
          tax_status: _mockVendorTaxDefault(vendor && vendor.id),
          subtotal: 0, tax_amount: 0, total: 0, amount_paid: 0, capture_source: "upload", is_reviewed: false,
          attachment_name: name, attachment_url: `/api/finance/bills/${id}/attachment`,
          file_fingerprint: `sha256-mock-${name}-${id}`, created_by: "mock.admin@hrflow.test", created_at: new Date().toISOString(), lines: [],
        };
        FinanceMockState.bills.push(bill);
        results.push({ filename: name, bill, error: null, duplicate_of: null });
      }
      return results;
    }
    const results = [];
    const formData = new FormData();
    files.forEach((f) => formData.append("files", f));
    const body = await apiRequest("POST", "/api/finance/bills/upload", formData);
    return (body && body.results) || results;
  },
  async submitBill(id) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(id, 10));
      if (!bill) throw new Error("Bill not found");
      const target = _billNext("submit", bill);
      const taxStatus = _mockTaxApplies(bill.currency) ? bill.tax_status || _mockVendorTaxDefault(bill.vendor_id) : null;
      const missing = _mockRequireTaxStatus(_missingToLeaveDraft(bill), { ...bill, tax_status: taxStatus });
      if (missing.length) throw _validationError(missing);
      bill.tax_status = taxStatus;
      _mockAssignBillNumber(bill);
      bill.status = target;
      bill.approval_status = "pending";
      bill.approved_by = null;
      bill.approved_at = null;
      bill.approval_comment = null;
      return bill;
    }
    return apiRequest("POST", `/api/finance/bills/${id}/submit`, {});
  },
  async withdrawBill(id) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(id, 10));
      if (!bill) throw new Error("Bill not found");
      bill.status = _billNext("withdraw", bill);
      bill.approval_status = null;
      return bill;
    }
    return apiRequest("POST", `/api/finance/bills/${id}/withdraw`, {});
  },
  async getBillPayments(billId) {
    if (_isMock()) return FinanceMockState.billPayments.filter((p) => p.related_bill_id === parseInt(billId, 10));
    return apiRequest("GET", `/api/finance/bills/${billId}/payments`);
  },
  async approveBill(id, payload) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(id, 10));
      if (!bill) throw new Error("Bill not found");
      if (!_can("finance.bill.approve")) throw _forbid("finance.bill.approve");
      const decision = payload.decision || "approve";
      if (decision !== "approve" && decision !== "reject") throw new Error(`Invalid decision '${decision}'. Must be 'approve' or 'reject'.`);
      const target = _billNext(decision, bill);
      const approverEmail = payload.approver_email || "mock.admin@hrflow.test";
      const isSuper = typeof SessionInfo !== "undefined" && (SessionInfo.getRoles() || []).includes("Super-Admin");
      if (bill.created_by && bill.created_by.toLowerCase() === approverEmail.toLowerCase() && !isSuper) {
        throw new Error("Self-approval is prohibited by segregation of duties policy.");
      }
      if (payload.approver_limit !== undefined && payload.approver_limit !== null && bill.total > payload.approver_limit) {
        throw new Error(`Bill total ($${bill.total.toFixed(2)}) exceeds approver authorization limit ($${payload.approver_limit.toFixed(2)}). Escalation required.`);
      }
      if (decision === "reject" && !(payload.comment || "").trim()) {
        throw new Error("A comment or reason is required when rejecting a bill.");
      }
      bill.approval_status = decision === "approve" ? "approved" : "rejected";
      bill.approved_by = approverEmail;
      bill.approved_at = new Date().toISOString();
      bill.approval_comment = decision === "approve" ? (payload.comment || null) : payload.comment.trim();
      bill.status = target;
      if (decision === "approve") _mockAssignVoucher(bill);
      return bill;
    }
    return apiRequest("POST", `/api/finance/bills/${id}/approve`, payload);
  },
  async scheduleBill(id, payload) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(id, 10));
      if (!bill) throw new Error("Bill not found");
      const target = _billNext("schedule", bill);
      bill.scheduled_payment_date = payload.scheduled_payment_date;
      if (payload.notes) {
        bill.notes = `${bill.notes || ""}\n[Scheduled: ${payload.scheduled_payment_date} - ${payload.notes}]`.trim();
      }
      bill.status = target;
      return bill;
    }
    return apiRequest("POST", `/api/finance/bills/${id}/schedule`, payload);
  },
  async recordBillPayment(billId, payload) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(billId, 10));
      if (!bill) throw new Error("Bill not found");
      if (!_can("finance.bill.pay")) throw _forbid("finance.bill.pay");
      _billNext("pay", bill);
      const existingPayments = (FinanceMockState.billPayments || []).filter(
        (p) => p.related_bill_id === bill.id && !p.is_reversed
      );
      const paidSoFar = existingPayments.reduce((sum, p) => sum + (p.amount || 0) + (p.withheld_amount || 0), 0);
      const { account, pt, pAmt } = _checkBillPayment(bill, payload, paidSoFar);
      const withheld = round(bill.withholding_amount || 0, 2);
      const newPayment = {
        id: FinanceMockState.billPayments.length + 1,
        direction: "outgoing",
        related_bill_id: parseInt(billId, 10),
        amount: pAmt,
        withheld_amount: withheld,
        currency: bill.currency,
        payment_date: payload.payment_date,
        bank_account_id: account.id,
        method: BILL_PAYMENT_METHOD[pt.code] || "other",
        reference: payload.reference || "",
        is_reversed: false,
        created_at: new Date().toISOString(),
      };
      FinanceMockState.billPayments.push(newPayment);
      account.current_balance = round(account.current_balance - pAmt, 2);
      bill.amount_paid = round(paidSoFar + pAmt + withheld, 2); // settled: cash plus withheld
      bill.status = _billDerivePaymentStatus(bill);
      return newPayment;
    }
    return apiRequest("POST", `/api/finance/bills/${billId}/payments`, payload, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/bills/${billId}/payments`, payload) : {}));
  },
  async reverseBillPayment(billId, paymentId, payload) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(billId, 10));
      if (!bill) throw new Error("Bill not found");
      if (!_can("finance.bill.pay")) throw _forbid("finance.bill.pay");
      const payment = (FinanceMockState.billPayments || []).find(
        (p) => p.id === parseInt(paymentId, 10) && p.related_bill_id === bill.id
      );
      if (!payment) throw new Error("Payment not found");
      if (payment.is_reversed) throw new Error("Payment has already been reversed");
      const payAccount = (FinanceMockState.accounts || []).find((a) => a.id === payment.bank_account_id);
      if (payAccount) payAccount.current_balance = round(payAccount.current_balance + payment.amount, 2);
      payment.is_reversed = true;
      payment.reversed_at = new Date().toISOString();
      payment.reversed_by = "mock.admin@hrflow.test";
      payment.reversal_reason = (payload.reason || "").trim();

      const remainingPayments = (FinanceMockState.billPayments || []).filter(
        (p) => p.related_bill_id === bill.id && !p.is_reversed
      );
      const remainingPaid = remainingPayments.reduce((s, p) => s + (p.amount || 0) + (p.withheld_amount || 0), 0);
      bill.amount_paid = round(remainingPaid, 2);
      if (bill.amount_paid <= 0.001) bill.amount_paid = 0.0;
      bill.status = _billDerivePaymentStatus(bill);
      return payment;
    }
    return apiRequest("POST", `/api/finance/bills/${billId}/payments/${paymentId}/reverse`, payload, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/bills/${billId}/payments/${paymentId}/reverse`, payload) : {}));
  },

  async uploadBillAttachment(billId, file) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(billId, 10));
      if (!bill) throw new Error("Bill not found");
      const filename = file?.name || "uploaded_bill.pdf";
      bill.attachment_name = filename;
      bill.attachment_url = `/api/finance/bills/${bill.id}/attachment`;
      bill.file_fingerprint = "sha256-mock-" + Date.now();
      return bill;
    }
    const formData = new FormData();
    formData.append("file", file);
    return apiRequest("POST", `/api/finance/bills/${billId}/attachment`, formData);
  },

  async deleteBillAttachment(billId) {
    if (_isMock()) {
      const bill = FinanceMockState.bills.find((b) => b.id === parseInt(billId, 10));
      if (!bill) throw new Error("Bill not found");
      bill.attachment_name = null;
      bill.attachment_url = null;
      bill.file_fingerprint = null;
      return bill;
    }
    return apiRequest("DELETE", `/api/finance/bills/${billId}/attachment`);
  },

  async getBillAttachmentBlobUrl(billId) {
    if (_isMock()) {
      // Create a mock sample text/pdf blob URL
      const sampleContent = `%PDF-1.4\n% Mock bill attachment document for bill #${billId}\n1 0 obj\n<< /Title (Bill ${billId}) >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF`;
      const blob = new Blob([sampleContent], { type: "application/pdf" });
      return URL.createObjectURL(blob);
    }
    const token = typeof TokenStore !== "undefined" ? TokenStore.get() : null;
    const headers = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`/api/finance/bills/${billId}/attachment`, { headers, credentials: "include" });
    if (!res.ok) throw new Error(`Failed to load attachment: ${res.statusText}`);
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  async extractBillDocument(file) {
    if (!file) throw new Error("A file is required for extraction");
    if (_isMock()) {
      const fileName = file.name || "document.pdf";
      const isUnreadable =
        fileName.toLowerCase().includes("unreadable") ||
        fileName.toLowerCase().includes("scanned") ||
        fileName.toLowerCase().includes("blank") ||
        fileName.toLowerCase().includes("raster");

      if (fileName.toLowerCase().includes("corrupt")) {
        throw new Error("Invalid or corrupted PDF document");
      }

      if (isUnreadable) {
        return {
          is_readable: false,
          unreadable_reason: "No machine-readable text layer was detected in this file (scanned image or raster PDF). Manual entry required.",
          extraction_confidence: 0.0,
          field_confidence: {},
          missing_fields: ["vendor", "vendor_reference", "issue_date", "due_date", "total", "line_items", "department", "category"],
          vendor_id: null,
          vendor_name: null,
          vendor_reference: null,
          issue_date: null,
          due_date: null,
          currency: "USD",
          subtotal: null,
          tax_amount: null,
          total: null,
          lines: [],
          file_fingerprint: "sha256-mock-unreadable-" + Date.now(),
          raw_text_snippet: null,
        };
      }

      // Try reading text if available (e.g. from Blob or text file created in tests)
      let textContent = "";
      try {
        if (typeof file.text === "function") {
          textContent = await file.text();
        }
      } catch (_) {}

      let vendorName = null;
      let vendorId = null;
      let billNumber = null;
      let issueDate = null;
      let dueDate = null;
      let total = null;
      let currency = "USD";
      const lines = [];

      if (textContent && textContent.length > 20) {
        const vMatch = textContent.match(/(?:Vendor|From|Supplier):\s*([^\r\n]+)/i);
        if (vMatch) {
          vendorName = vMatch[1].trim();
          const matchV = (FinanceMockState.vendors || []).find((v) =>
            v.name.toLowerCase().includes(vendorName.toLowerCase()) || vendorName.toLowerCase().includes(v.name.toLowerCase())
          );
          if (matchV) {
            vendorId = matchV.id;
            vendorName = matchV.name;
          }
        }
        const bMatch = textContent.match(/(?:Invoice\s*Number|Bill\s*#?|Invoice\s*#?):\s*([A-Za-z0-9\-_]+)/i);
        if (bMatch) billNumber = bMatch[1].trim();
        const dMatch = textContent.match(/(?:Date|Issue\s*Date):\s*(\d{4}-\d{2}-\d{2})/i);
        if (dMatch) issueDate = dMatch[1];
        const ddMatch = textContent.match(/(?:Due\s*Date):\s*(\d{4}-\d{2}-\d{2})/i);
        if (ddMatch) dueDate = ddMatch[1];
        const tMatch = textContent.match(/(?:Total):\s*(?:[$€\u00a3])?\s*([\d,]+(?:\.\d{2})?)/i);
        if (tMatch) total = parseFloat(tMatch[1].replace(/,/g, ""));
      }

      if (!vendorName && !vendorId) {
        vendorId = 1;
        vendorName = "Amazon Web Services";
      }
      if (!billNumber) {
        billNumber = "INV-2026-991";
      }
      if (!issueDate) {
        issueDate = "2026-09-10";
      }
      if (!dueDate) {
        dueDate = "2026-10-10";
      }
      if (!total) {
        total = 450.0;
      }
      if (lines.length === 0) {
        lines.push({
          description: "Cloud Hosting & Compute Services",
          quantity: 1,
          unit_price: total,
          line_total: total,
        });
      }

      const isLow = fileName.toLowerCase().includes("blur") || fileName.toLowerCase().includes("low");
      const confidence = isLow ? 0.68 : 0.94;

      return {
        is_readable: true,
        unreadable_reason: null,
        extraction_confidence: confidence,
        field_confidence: {
          vendor: 0.95,
          vendor_reference: 0.95,
          issue_date: 0.90,
          due_date: 0.85,
          total: 0.95,
        },
        missing_fields: ["category", "department"],
        vendor_id: vendorId,
        vendor_name: vendorName,
        vendor_reference: billNumber,
        issue_date: issueDate,
        due_date: dueDate,
        currency: currency,
        subtotal: total,
        tax_amount: 0.0,
        total: total,
        lines: lines,
        file_fingerprint: "sha256-mock-" + Date.now(),
        raw_text_snippet: textContent.slice(0, 300) || "Sample readable PDF invoice text...",
      };
    }

    const formData = new FormData();
    formData.append("file", file);
    return apiRequest("POST", "/api/finance/bills/extract", formData);
  },

  getPayrollRuns() {
    return _getAllPages("/api/finance/payroll/runs", undefined, 100);
  },
  getMyPayslips() {
    return apiRequest("GET", "/api/finance/payroll/payslips/my");
  },
  getSubscriptions() {
    return apiRequest("GET", "/api/finance/subscriptions");
  },

// Vendors
  async getVendors(params) {
    if (_isMock()) {
      let list = [...FinanceMockState.vendors];
      if (params && params.is_active !== undefined) {
        list = list.filter((v) => v.is_active === (params.is_active === "true" || params.is_active === true));
      }
      // BE-3 (doc 22): open payables per currency (pending_approval, approved, scheduled, partially_paid).
      const OPEN = ["pending_approval", "approved", "scheduled", "partially_paid"];
      return list.map((v) => {
        const byCurrency = {};
        FinanceMockState.bills.filter((b) => b.vendor_id === v.id && OPEN.includes(b.status)).forEach((b) => {
          const cur = b.currency || "USD";
          const row = byCurrency[cur] || (byCurrency[cur] = { currency: cur, open_amount: 0, open_count: 0, overdue_count: 0 });
          row.open_amount = round(row.open_amount + (b.total - (b.amount_paid || 0)), 2);
          row.open_count += 1;
          if (_billIsOverdue(b)) row.overdue_count += 1;
        });
        return { ...v, payables: Object.values(byCurrency) };
      });
    }
    return _getAllPages("/api/finance/vendors", params, 100);
  },
  async getVendor(id) {
    if (_isMock()) {
      const vend = FinanceMockState.vendors.find((v) => v.id === parseInt(id, 10));
      if (!vend) throw new Error("Vendor not found");
      return vend;
    }
    return apiRequest("GET", `/api/finance/vendors/${id}`);
  },
  async createVendor(payload) {
    if (_isMock()) {
      const newVend = {
        id: FinanceMockState.vendors.length + 1,
        ...payload,
        is_active: true,
      };
      FinanceMockState.vendors.push(newVend);
      return newVend;
    }
    return apiRequest("POST", "/api/finance/vendors", payload);
  },
  async updateVendor(id, payload) {
    if (_isMock()) {
      const vend = FinanceMockState.vendors.find((v) => v.id === parseInt(id, 10));
      if (!vend) throw new Error("Vendor not found");
      Object.assign(vend, payload);
      return vend;
    }
    return apiRequest("PUT", `/api/finance/vendors/${id}`, payload);
  },
  async deleteVendor(id) {
    if (_isMock()) {
      const vend = FinanceMockState.vendors.find((v) => v.id === parseInt(id, 10));
      if (!vend) throw new Error("Vendor not found");
      vend.is_active = false;
      return vend;
    }
    return apiRequest("DELETE", `/api/finance/vendors/${id}`);
  },
  async checkVendorDuplicate(payload) {
    if (_isMock()) {
      const results = [];
      const norm = (s) => (s || "").toLowerCase().replace(/^(the\s+)/, "").replace(/[\s,.-]+(llc|inc|corp|corporation|ltd|limited|co|company)$/, "").replace(/[^a-z0-9]/g, "");
      const normName = payload.name ? norm(payload.name) : "";
      const normTax = payload.tax_id ? norm(payload.tax_id) : "";
      const email = (payload.contact_email || "").trim().toLowerCase();

      for (const v of FinanceMockState.vendors) {
        if (normName && norm(v.name) === normName) {
          results.push({ id: v.id, name: v.name, tax_id: v.tax_id, contact_email: v.contact_email, matched_field: "name", confidence: 0.95 });
        } else if (normTax && v.tax_id && norm(v.tax_id) === normTax) {
          results.push({ id: v.id, name: v.name, tax_id: v.tax_id, contact_email: v.contact_email, matched_field: "tax_id", confidence: 1.0 });
        } else if (email && v.contact_email && v.contact_email.toLowerCase() === email) {
          results.push({ id: v.id, name: v.name, tax_id: v.tax_id, contact_email: v.contact_email, matched_field: "contact_email", confidence: 0.9 });
        }
      }
      return results;
    }
    return apiRequest("POST", "/api/finance/vendors/check-duplicate", payload);
  },
  async getVendor360(id, reveal = false) {
    if (_isMock()) {
      const vend = FinanceMockState.vendors.find((v) => v.id === parseInt(id, 10));
      if (!vend) throw new Error("Vendor not found");
      const instructions = (FinanceMockState.vendorPaymentInstructions || []).filter((pi) => pi.vendor_id === vend.id).map((pi) => {
        if (!reveal && pi.account_number && pi.account_number.length > 4) {
          return { ...pi, account_number: "******" + pi.account_number.slice(-4), iban: pi.iban ? "******" + pi.iban.slice(-4) : null };
        }
        return { ...pi };
      });
      const bills = (FinanceMockState.bills || []).filter((b) => b.vendor_id === vend.id);
      const paidBills = bills.filter((b) => b.status === "paid");
      const totalSpend = paidBills.reduce((acc, b) => acc + (b.total || 0), 0);
      const openBills = bills.filter((b) => b.status !== "paid" && b.status !== "void");
      const openTotal = openBills.reduce((acc, b) => acc + (b.total || 0), 0);
      return {
        vendor: vend,
        payment_instructions: instructions,
        metrics: {
          total_spend: totalSpend,
          open_bills_count: openBills.length,
          open_bills_total: openTotal,
          last_payment_date: paidBills.length ? paidBills[0].due_date : null,
          last_payment_amount: paidBills.length ? paidBills[0].total : null,
          active_subscriptions_count: 1,
        },
        recent_bills: bills.slice(0, 10),
      };
    }
    return apiRequest("GET", `/api/finance/vendors/${id}/360${reveal ? "?reveal=true" : ""}`);
  },
  async getVendorPaymentInstructions(vendorId, reveal = false) {
    if (_isMock()) {
      const list = (FinanceMockState.vendorPaymentInstructions || []).filter((pi) => pi.vendor_id === parseInt(vendorId, 10));
      return list.map((pi) => {
        if (!reveal && pi.account_number && pi.account_number.length > 4) {
          return { ...pi, account_number: "******" + pi.account_number.slice(-4), iban: pi.iban ? "******" + pi.iban.slice(-4) : null };
        }
        return { ...pi };
      });
    }
    return apiRequest("GET", `/api/finance/vendors/${vendorId}/payment-instructions${reveal ? "?reveal=true" : ""}`);
  },
  async createVendorPaymentInstruction(vendorId, payload) {
    if (_isMock()) {
      const newInst = {
        id: (FinanceMockState.vendorPaymentInstructions || []).length + 1,
        vendor_id: parseInt(vendorId, 10),
        ...payload,
        verification_status: "unverified",
        verified_by: null,
        verified_at: null,
        is_active: true,
      };
      FinanceMockState.vendorPaymentInstructions.push(newInst);
      return { ...newInst, account_number: "******" + (newInst.account_number ? newInst.account_number.slice(-4) : "0000") };
    }
    return apiRequest("POST", `/api/finance/vendors/${vendorId}/payment-instructions`, payload);
  },
  async updateVendorPaymentInstruction(vendorId, instructionId, payload) {
    if (_isMock()) {
      const inst = (FinanceMockState.vendorPaymentInstructions || []).find((pi) => pi.id === parseInt(instructionId, 10));
      if (!inst) throw new Error("Payment instruction not found");
      Object.assign(inst, payload);
      inst.verification_status = "unverified";
      inst.verified_by = null;
      inst.verified_at = null;
      return { ...inst, account_number: "******" + (inst.account_number ? inst.account_number.slice(-4) : "0000") };
    }
    return apiRequest("PUT", `/api/finance/vendors/${vendorId}/payment-instructions/${instructionId}`, payload);
  },
  async verifyVendorPaymentInstruction(vendorId, instructionId, payload) {
    if (_isMock()) {
      const inst = (FinanceMockState.vendorPaymentInstructions || []).find((pi) => pi.id === parseInt(instructionId, 10));
      if (!inst) throw new Error("Payment instruction not found");
      inst.verification_status = payload.decision || "verified";
      inst.verified_by = "admin@hrflow.test";
      inst.verified_at = new Date().toISOString();
      return { ...inst, account_number: "******" + (inst.account_number ? inst.account_number.slice(-4) : "0000") };
    }
    return apiRequest("POST", `/api/finance/vendors/${vendorId}/payment-instructions/${instructionId}/verify`, payload);
  }
  };

  root.FinanceBillsApi = FinanceBillsApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceBillsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceBillsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/accounts-api.js
 * Finance API - Accounts & Banking domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.accounts) {
    FinanceMockState.accounts = [
    { id: 1, account_name: "Voyance Operating USD", account_type: "bank", bank_name: "JPMorgan Chase", account_number: "******4821", raw_account_number: "12345678904821", country: "United States", currency: "USD", opening_balance: 150000.0, opening_balance_date: "2025-01-01", current_balance: 145800.0, is_active: true },
    { id: 2, account_name: "Voyance Treasury Reserve", account_type: "bank", bank_name: "Silicon Valley Bank", account_number: "******9102", raw_account_number: "98765432109102", country: "United States", currency: "USD", opening_balance: 500000.0, opening_balance_date: "2025-01-01", current_balance: 500000.0, is_active: true },
    { id: 3, account_name: "CIB EGP Operating", account_type: "bank", bank_name: "Commercial International Bank", account_number: "******3319", raw_account_number: "55443322113319", country: "Egypt", currency: "EGP", opening_balance: 450000.0, opening_balance_date: "2025-01-01", current_balance: 450000.0, is_active: true },
    { id: 4, account_name: "Cairo Office Petty Cash Drawer", account_type: "cash", bank_name: null, account_number: "CASH-CAIRO-01", raw_account_number: "CASH-CAIRO-01", country: "Egypt", currency: "EGP", opening_balance: 20000.0, opening_balance_date: "2025-01-01", current_balance: 20000.0, is_active: true },
    // Overseas book (X2, D-028): a USD account whose movements are only partly recorded
    { id: 5, account_name: "Voyance Overseas USD", account_type: "bank", bank_name: "Mercury", account_number: "******7744", raw_account_number: "40001122337744", country: "United States", currency: "USD", opening_balance: 30000.0, opening_balance_date: "2026-01-01", current_balance: 30000.0, is_active: true, book_id: 2, book_code: "overseas", book_name: "Overseas", visibility: "partial" },
  ];
    FinanceMockState.accounts.forEach((a) => {
      if (!a.book_id) Object.assign(a, { book_id: 1, book_code: "local", book_name: "Local", visibility: "full" });
    });
  }

  if (!FinanceMockState.books) {
    FinanceMockState.books = [
      { id: 1, code: "local", name: "Local", is_default: true },
      { id: 2, code: "overseas", name: "Overseas", is_default: false },
    ];
  }
  if (!FinanceMockState.accountCheckpoints) {
    FinanceMockState.accountCheckpoints = [
      { id: 1, account_id: 5, date: "2026-09-30", balance: 31250.0, note: "From the overseas bank portal", has_attachment: false, attachment_name: null, created_by: "mock.admin@hrflow.test" },
    ];
  }
  // Fiscal-year opening balances (BI-1, D-043). The mock has no ledger: every mock year moves the balance by a fixed
  // amount (in 3600, out 2400), so previous closings and carried-forward openings are deterministic.
  const MOCK_YEAR_IN = 3600.0;
  const MOCK_YEAR_OUT = 2400.0;
  const MOCK_FIRST_YEAR = 2023;
  if (!FinanceMockState.accountYearOpenings) {
    FinanceMockState.accountYearOpenings = [
      { account_id: 1, fiscal_year: new Date().getFullYear(), opening_balance: 120000.0, note: "From the January bank statement", updated_by: "mock.admin@hrflow.test", updated_at: "2026-10-26T09:00:00Z" },
    ];
  }
  const _yearOpeningItems = (acc) => {
    const rows = (FinanceMockState.accountYearOpenings || []).filter((r) => r.account_id === acc.id);
    const currentYear = new Date().getFullYear();
    const items = [];
    let previousClosing = Number(acc.opening_balance || 0);
    let seenEntered = false;
    for (let y = MOCK_FIRST_YEAR; y <= currentYear; y++) {
      const row = rows.find((r) => r.fiscal_year === y);
      if (row) seenEntered = true;
      const opening = row ? Number(row.opening_balance) : previousClosing;
      items.push({
        fiscal_year: y,
        entered: !!row,
        opening,
        source: row ? "entered" : (seenEntered ? "carried_forward" : "account_opening"),
        previous_closing: previousClosing,
        variance: row ? round(opening - previousClosing) : null,
        note: row ? (row.note || "") : null,
        updated_by: row ? row.updated_by : null,
        updated_at: row ? row.updated_at : null,
        closed_reconciliation_months: 0,
      });
      previousClosing = opening + MOCK_YEAR_IN - MOCK_YEAR_OUT;
    }
    return items;
  };
  FinanceMockState._yearOpeningItems = _yearOpeningItems;
  FinanceMockState.MOCK_YEAR_FLOWS = { money_in: MOCK_YEAR_IN, money_out: MOCK_YEAR_OUT };

  const _checkpointView = (cp) => {
    const acc = FinanceMockState.accounts.find((a) => a.id === cp.account_id);
    const computed = acc ? Number(acc.current_balance || 0) : 0;
    return { ...cp, computed_balance: computed, unrecorded_difference: Math.round((Number(cp.balance) - computed) * 100) / 100 };
  };

  if (!FinanceMockState.categories) {
    FinanceMockState.categories = [
    { id: 1, name: "Revenue", kind: "revenue", is_active: true, sort_order: 1, color: "teal", is_petty: false },
    { id: 2, name: "Salaries", kind: "cost", is_active: true, sort_order: 2, color: "blue", is_petty: false },
    { id: 3, name: "Medical Insurance", kind: "cost", is_active: true, sort_order: 3, color: "pink", is_petty: false },
    { id: 4, name: "Kitchen Supplies", kind: "cost", is_active: true, sort_order: 4, color: "ochre", is_petty: true },
    { id: 5, name: "Transportation", kind: "cost", is_active: true, sort_order: 5, color: "green", is_petty: true },
    { id: 6, name: "Rent", kind: "cost", is_active: true, sort_order: 6, color: "orange", is_petty: false },
    { id: 7, name: "Bank Fees", kind: "cost", is_active: true, sort_order: 7, color: "violet", is_petty: false },
    { id: 8, name: "Infrastructure", kind: "cost", is_active: true, sort_order: 8, color: "sky", is_petty: false },
    { id: 9, name: "SaaS", kind: "cost", is_active: true, sort_order: 9, color: "violet", is_petty: false },
    { id: 10, name: "Facilities & Maintenance", kind: "cost", is_active: true, sort_order: 10, color: "green", is_petty: false },
    { id: 11, name: "Electricity", kind: "cost", is_active: true, sort_order: 11, color: "ochre", is_petty: false },
    { id: 12, name: "Internet", kind: "cost", is_active: true, sort_order: 12, color: "sky", is_petty: false },
    { id: 13, name: "Operating Expense", kind: "cost", is_active: true, sort_order: 13, color: "blue", is_petty: false },
    { id: 14, name: "Other", kind: "other", is_active: true, sort_order: 99, is_petty: false },
  ];
  }

  if (!FinanceMockState.paymentTypes) {
    FinanceMockState.paymentTypes = [
    { id: 1, name: "Cash Payment", code: "CASH", requires_cheque_number: false, requires_bank_fee_flag: false, is_active: true },
    { id: 2, name: "ATM Withdrawal", code: "CASHWITHDRAW", requires_cheque_number: false, requires_bank_fee_flag: false, is_active: true },
    { id: 3, name: "Check Payment", code: "CHK", requires_cheque_number: true, requires_bank_fee_flag: false, is_active: true },
    { id: 4, name: "Internal Transfer", code: "INTTRANS", requires_cheque_number: false, requires_bank_fee_flag: false, is_active: true },
    { id: 5, name: "Incoming Transfer", code: "INBOUND_TRANS", requires_cheque_number: false, requires_bank_fee_flag: false, is_active: true },
    { id: 6, name: "Outgoing Transfer", code: "OUTBOUND_TRANS", requires_cheque_number: false, requires_bank_fee_flag: false, is_active: true },
    { id: 7, name: "Currency Exchange", code: "USDTOEGP", requires_cheque_number: false, requires_bank_fee_flag: false, is_active: true },
    { id: 8, name: "Debit Card Payment", code: "DEBIT_CARD", requires_cheque_number: false, requires_bank_fee_flag: false, is_active: true },
    { id: 9, name: "Bank Fee", code: "BANK_FEES", requires_cheque_number: false, requires_bank_fee_flag: true, is_active: true },
  ];
  }

  if (!FinanceMockState.transactions) {
    FinanceMockState.transactions = [
    {
      id: 1,
      account_id: 1,
      date: "2026-09-02",
      direction: "out",
      amount: 4200.0,
      currency: "USD",
      category_id: 2,
      category_name: "Infrastructure",
      payment_type_id: 3,
      payment_type_code: "OUTBOUND_TRANS",
      payment_type_name: "Outbound Transfer",
      reference: "AWS-SEPT-01",
      description: "Payment for AWS Cloud Hosting",
      source: "manual",
      running_balance: 145800.0,
      created_at: "2026-09-02T10:00:00"
    },
    {
      id: 2,
      account_id: 4,
      date: "2026-09-03",
      direction: "out",
      amount: 150.0,
      currency: "EGP",
      category_id: 4,
      category_name: "Kitchen Supplies",
      payment_type_id: 1,
      payment_type_code: "CASH",
      payment_type_name: "Cash Payment",
      reference: "CSH-001",
      description: "Office coffee and tea supplies",
      source: "manual",
      running_balance: 19850.0,
      created_at: "2026-09-03T11:00:00"
    }
  ];
  }

  if (!FinanceMockState.transfers) {
    FinanceMockState.transfers = [];
  }

  const FinanceAccountsApi = {
// Bank Accounts
  async getAccounts(params) {
    if (_isMock()) {
      let list = [...FinanceMockState.accounts]
        .filter((a) => !(params && params.book) || params.book === "consolidated" || a.book_code === params.book)
        .map((a) => {
        let book = Number(a.current_balance || a.opening_balance || 0);
        if (params && params.as_of) {
          // balance on that date = today's balance minus the movements after it
          book = (FinanceMockState.transactions || [])
            .filter((t) => t.account_id === a.id && String(t.date || t.transaction_date || "") > params.as_of)
            .reduce((bal, t) => bal - (t.direction === "in" ? 1 : -1) * Number(t.amount || 0), book);
        }
        const hasPostings = (FinanceMockState.transactions || []).some((t) => t.account_id === a.id) || (FinanceMockState.cheques || []).some((c) => c.account_id === a.id);
        const uncleared = (FinanceMockState.cheques || [])
          .filter((c) => c.account_id === a.id && (c.status === "issued" || c.status === "outstanding"))
          .reduce((sum, c) => sum + Number(c.amount || 0), 0);
        const available = book;
        const cps = (FinanceMockState.accountCheckpoints || []).filter((c) => c.account_id === a.id).sort((x, y) => (y.date.localeCompare(x.date)) || (y.id - x.id));
        return {
          ...a,
          latest_checkpoint: a.visibility === "partial" && cps.length ? _checkpointView(cps[0]) : null,
          book_balance: book,
          bank_balance: Math.round((book + uncleared) * 100) / 100,
          available_balance: available,
          reconciled_balance: book,
          unreconciled_count: a.id === 1 ? 2 : 0,
          last_reconciled_date: "2026-09-01",
          last_import_date: "2026-09-05",
          has_postings: hasPostings,
          balance_definitions: {
            book_balance: "Current posted ledger balance reflecting all recorded accounting inflows and outflows.",
            bank_balance: "Reported bank statement balance as of the latest statement upload or sync.",
            available_balance: "Liquid balance immediately available for disbursement (Book balance minus uncleared issued cheques).",
            reconciled_balance: "Portion of the ledger verified and reconciled against official bank statements."
          },
          balance_as_of: new Date().toISOString().replace("T", " ").slice(0, 16) + " UTC"
        };
      });
      if (params && params.is_active !== undefined) {
        list = list.filter((a) => a.is_active === (params.is_active === "true" || params.is_active === true));
      }
      return list;
    }
    return _getAllPages("/api/finance/accounts", params, 100);
  },
  async listAccounts(params) {
    return this.getAccounts(params);
  },
  async getAccount(id, params) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(id, 10));
      if (!acc) throw new Error("Account not found");
      const isReveal = params && (params.reveal === true || params.reveal === "true");
      let acctNum = acc.account_number;
      if (!isReveal) {
        acctNum = `******${(acc.account_number || "").slice(-4)}`;
      } else {
        acctNum = acc.raw_account_number || acc.account_number.replace(/\*/g, "9");
      }
      const book = Number(acc.current_balance || acc.opening_balance || 0);
      const hasPostings = (FinanceMockState.transactions || []).some((t) => t.account_id === acc.id) || (FinanceMockState.cheques || []).some((c) => c.account_id === acc.id);
      const uncleared = (FinanceMockState.cheques || [])
        .filter((c) => c.account_id === acc.id && (c.status === "issued" || c.status === "outstanding"))
        .reduce((sum, c) => sum + Number(c.amount || 0), 0);
      return {
        ...acc,
        account_number: acctNum,
        book_balance: book,
        bank_balance: Math.round((book + uncleared) * 100) / 100,
        available_balance: book,
        reconciled_balance: book,
        unreconciled_count: 0,
        last_reconciled_date: "2026-09-01",
        last_import_date: "2026-09-05",
        has_postings: hasPostings,
        balance_definitions: {
          book_balance: "Current posted ledger balance reflecting all recorded accounting inflows and outflows.",
          bank_balance: "Reported bank statement balance as of the latest statement upload or sync.",
          available_balance: "Liquid balance immediately available for disbursement (Book balance minus uncleared issued cheques).",
          reconciled_balance: "Portion of the ledger verified and reconciled against official bank statements."
        },
        balance_as_of: new Date().toISOString().replace("T", " ").slice(0, 16) + " UTC"
      };
    }
    const q = params ? `?${new URLSearchParams(params).toString()}` : "";
    return apiRequest("GET", `/api/finance/accounts/${id}${q}`);
  },
  async createAccount(payload) {
    if (_isMock()) {
      const rawNum = payload.account_number || "";
      const bk = FinanceMockState.books.find((b) => b.id === Number(payload.book_id)) || FinanceMockState.books.find((b) => b.is_default);
      const newAcc = {
        id: Math.max(0, ...FinanceMockState.accounts.map((a) => a.id)) + 1,
        ...payload,
        book_id: bk.id, book_code: bk.code, book_name: bk.name, visibility: payload.visibility || "full",
        current_balance: payload.opening_balance || 0,
        raw_account_number: rawNum,
        account_number: `******${rawNum.slice(-4)}`,
        country: payload.country || "Egypt",
        opening_balance_date: payload.opening_balance_date || null,
        is_active: true,
      };
      FinanceMockState.accounts.push(newAcc);
      return newAcc;
    }
    return apiRequest("POST", "/api/finance/accounts", payload);
  },
  async updateAccount(id, payload) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(id, 10));
      if (!acc) throw new Error("Account not found");
      if (payload.currency && payload.currency.toUpperCase() !== (acc.currency || "").toUpperCase()) {
        const hasPostings = (FinanceMockState.transactions || []).some((t) => t.account_id === acc.id) || (FinanceMockState.cheques || []).some((c) => c.account_id === acc.id);
        if (hasPostings) {
          throw new Error("Currency cannot be modified after transactions have been posted to this account.");
        }
      }
      if (payload.book_id && payload.book_id !== acc.book_id) {
        const hasPostings = (FinanceMockState.transactions || []).some((t) => t.account_id === acc.id) || (FinanceMockState.cheques || []).some((c) => c.account_id === acc.id);
        if (hasPostings) throw new Error("The book cannot be changed after transactions have been posted to this account.");
        const bk = FinanceMockState.books.find((b) => b.id === Number(payload.book_id));
        if (bk) Object.assign(acc, { book_id: bk.id, book_code: bk.code, book_name: bk.name });
      }
      const { book_id: _b, ...rest } = payload;
      Object.assign(acc, rest);
      return acc;
    }
    return apiRequest("PUT", `/api/finance/accounts/${id}`, payload);
  },
  async getBooks() {
    if (_isMock()) return [...FinanceMockState.books];
    return apiRequest("GET", "/api/finance/accounts/books");
  },
  async getAccountCheckpoints(accountId) {
    if (_isMock()) {
      return (FinanceMockState.accountCheckpoints || [])
        .filter((c) => c.account_id === parseInt(accountId, 10))
        .sort((x, y) => (y.date.localeCompare(x.date)) || (y.id - x.id))
        .map(_checkpointView);
    }
    return apiRequest("GET", `/api/finance/accounts/${accountId}/checkpoints`);
  },
  async createAccountCheckpoint(accountId, payload) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(accountId, 10));
      if (!acc) throw new Error("Account not found");
      if (acc.visibility !== "partial") throw new Error("Balance checkpoints are for partial-visibility accounts. Set the account visibility to partial first.");
      const cp = { id: Math.max(0, ...FinanceMockState.accountCheckpoints.map((c) => c.id)) + 1, account_id: acc.id, date: payload.date, balance: Number(payload.balance), note: payload.note || null, has_attachment: false, attachment_name: null, created_by: "mock.admin@hrflow.test" };
      FinanceMockState.accountCheckpoints.push(cp);
      return _checkpointView(cp);
    }
    return apiRequest("POST", `/api/finance/accounts/${accountId}/checkpoints`, payload);
  },
  async getAccountYearOpenings(accountId) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(accountId, 10));
      if (!acc) throw new Error("Account not found");
      return { account_id: acc.id, currency: acc.currency, transactions_before_first_base: 0, items: _yearOpeningItems(acc) };
    }
    return apiRequest("GET", `/api/finance/accounts/${accountId}/year-openings`);
  },
  async setAccountYearOpening(accountId, year, payload) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(accountId, 10));
      if (!acc) throw new Error("Account not found");
      const y = parseInt(year, 10);
      if (y < 2000 || y > new Date().getFullYear() + 1) throw new Error(`fiscal_year must be between 2000 and ${new Date().getFullYear() + 1}`);
      const rows = FinanceMockState.accountYearOpenings;
      const existing = rows.find((r) => r.account_id === acc.id && r.fiscal_year === y);
      const row = existing || { account_id: acc.id, fiscal_year: y };
      Object.assign(row, { opening_balance: Number(payload.opening_balance), note: (payload.note || "").trim(), updated_by: "mock.admin@hrflow.test", updated_at: new Date().toISOString() });
      if (!existing) rows.push(row);
      return _yearOpeningItems(acc).find((i) => i.fiscal_year === y) || { fiscal_year: y, entered: true, opening: row.opening_balance, source: "entered", previous_closing: 0, variance: row.opening_balance, note: row.note };
    }
    return apiRequest("PUT", `/api/finance/accounts/${accountId}/year-openings/${year}`, payload);
  },
  async deleteAccountYearOpening(accountId, year) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(accountId, 10));
      if (!acc) throw new Error("Account not found");
      const y = parseInt(year, 10);
      const idx = FinanceMockState.accountYearOpenings.findIndex((r) => r.account_id === acc.id && r.fiscal_year === y);
      if (idx < 0) throw new Error(`No entered opening balance for ${y}`);
      FinanceMockState.accountYearOpenings.splice(idx, 1);
      return _yearOpeningItems(acc).find((i) => i.fiscal_year === y);
    }
    return apiRequest("DELETE", `/api/finance/accounts/${accountId}/year-openings/${year}`);
  },
  async deleteAccount(id) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(id, 10));
      if (!acc) throw new Error("Account not found");
      acc.is_active = false;
      return acc;
    }
    return apiRequest("DELETE", `/api/finance/accounts/${id}`);
  },

// Categories (Phase 0)
  async getCategories(params) {
    if (_isMock()) {
      let list = [...FinanceMockState.categories];
      if (params && params.kind) list = list.filter((c) => c.kind === params.kind);
      if (params && params.is_active !== undefined) {
        list = list.filter((c) => c.is_active === (params.is_active === "true" || params.is_active === true));
      }
      return list.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0));
    }
    let url = "/api/finance/categories";
    if (params) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },
  async getCategory(id) {
    if (_isMock()) {
      const cat = FinanceMockState.categories.find((c) => c.id === parseInt(id, 10));
      if (!cat) throw new Error("Category not found");
      return cat;
    }
    return apiRequest("GET", `/api/finance/categories/${id}`);
  },
  async createCategory(payload) {
    if (_isMock()) {
      const newCat = {
        id: FinanceMockState.categories.length + 1,
        ...payload,
        is_active: payload.is_active !== undefined ? payload.is_active : true,
        sort_order: payload.sort_order || 0,
        is_petty: Boolean(payload.is_petty),
      };
      FinanceMockState.categories.push(newCat);
      return newCat;
    }
    return apiRequest("POST", "/api/finance/categories", payload);
  },
  async updateCategory(id, payload) {
    if (_isMock()) {
      const cat = FinanceMockState.categories.find((c) => c.id === parseInt(id, 10));
      if (!cat) throw new Error("Category not found");
      Object.assign(cat, payload);
      return cat;
    }
    return apiRequest("PATCH", `/api/finance/categories/${id}`, payload);
  },
  async deleteCategory(id) {
    if (_isMock()) {
      const cat = FinanceMockState.categories.find((c) => c.id === parseInt(id, 10));
      if (!cat) throw new Error("Category not found");
      cat.is_active = false;
      return cat;
    }
    return apiRequest("DELETE", `/api/finance/categories/${id}`);
  },

  // Payment Types (Phase 0)
  async getPaymentTypes(params) {
    if (_isMock()) {
      let list = [...FinanceMockState.paymentTypes];
      if (params && params.is_active !== undefined) {
        list = list.filter((p) => p.is_active === (params.is_active === "true" || params.is_active === true));
      }
      if (params && params.usage === "bill_payment") {
        // Mirrors be/finance/bill_payment_rules.py
        const byAccountType = { cash: ["CASH"], bank: ["OUTBOUND_TRANS", "CHK", "DEBIT_CARD"] };
        const allowed = params.account_type ? (byAccountType[String(params.account_type).toLowerCase()] || []) : [].concat(...Object.values(byAccountType));
        list = list.filter((p) => p.is_active && allowed.includes(p.code));
      }
      return list;
    }
    let url = "/api/finance/payment-types";
    if (params) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },
  async getPaymentType(id) {
    if (_isMock()) {
      const pt = FinanceMockState.paymentTypes.find((p) => p.id === parseInt(id, 10));
      if (!pt) throw new Error("Payment type not found");
      return pt;
    }
    return apiRequest("GET", `/api/finance/payment-types/${id}`);
  },
  async createPaymentType(payload) {
    if (_isMock()) {
      const newPt = {
        id: FinanceMockState.paymentTypes.length + 1,
        ...payload,
        code: payload.code.toUpperCase(),
        is_active: payload.is_active !== undefined ? payload.is_active : true,
      };
      FinanceMockState.paymentTypes.push(newPt);
      return newPt;
    }
    return apiRequest("POST", "/api/finance/payment-types", payload);
  },
  async updatePaymentType(id, payload) {
    if (_isMock()) {
      const pt = FinanceMockState.paymentTypes.find((p) => p.id === parseInt(id, 10));
      if (!pt) throw new Error("Payment type not found");
      Object.assign(pt, payload);
      return pt;
    }
    return apiRequest("PATCH", `/api/finance/payment-types/${id}`, payload);
  },
  async deletePaymentType(id) {
    if (_isMock()) {
      const pt = FinanceMockState.paymentTypes.find((p) => p.id === parseInt(id, 10));
      if (!pt) throw new Error("Payment type not found");
      pt.is_active = false;
      return pt;
    }
    return apiRequest("DELETE", `/api/finance/payment-types/${id}`);
  },

// Transactions & Continuous Ledger (Phase 2)
  async getAccountTransactions(accountId, params) {
    if (_isMock()) {
      let list = (FinanceMockState.transactions || []).filter((t) => t.account_id === parseInt(accountId, 10));
      if (params && params.direction) list = list.filter((t) => t.direction === params.direction);
      if (params && params.category_id) list = list.filter((t) => t.category_id === parseInt(params.category_id, 10));
      if (params && params.payment_type_id) list = list.filter((t) => t.payment_type_id === parseInt(params.payment_type_id, 10));
      if (params && params.date_from) list = list.filter((t) => t.date >= params.date_from);
      if (params && params.date_to) list = list.filter((t) => t.date <= params.date_to);
      if (params && params.is_petty !== undefined) {
        const pettyCatIds = new Set(FinanceMockState.categories.filter((c) => c.is_petty).map((c) => c.id));
        const wantPetty = params.is_petty === true || params.is_petty === "true";
        list = list.filter((t) => pettyCatIds.has(t.category_id) === wantPetty);
      }
      return list.sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
    }
    return _getAllPages(`/api/finance/accounts/${accountId}/transactions`, params, 500);
  },

  async createTransaction(accountId, payload) {
    return this.createAccountTransaction(accountId, payload);
  },

  async createAccountTransaction(accountId, payload) {
    if (_isMock()) {
      if (!FinanceMockState.transactions) FinanceMockState.transactions = [];
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(accountId, 10));
      const amount = parseFloat(payload.amount);
      const entryType = (payload.entry_type || "standard").toLowerCase();
      let direction = payload.direction;
      if (entryType === "bank_fee") direction = "out";

      const txCurr = (payload.currency || (acc ? acc.currency : "USD")).toUpperCase();
      const acctCurr = (acc ? acc.currency : "USD").toUpperCase();

      // D-020: manual entries are in the account currency, with no exchange rate
      if (payload.fx_rate || payload.base_amount) {
        const err = new Error("fx_rate, base_amount is not accepted on a manual entry; use an FX transfer to exchange currencies");
        err.status = 422;
        throw err;
      }
      if (txCurr !== acctCurr) {
        throw new Error(`The transaction currency (${txCurr}) must match the account currency (${acctCurr}). Use an FX transfer to exchange currencies.`);
      }
      if (payload.direction === "out" && payload.payee_type === "vendor" && !payload.linked_bill_id) {
        throw new Error("A payment to a vendor is recorded as a bill. Use New bill (Already paid) or link this payment to the vendor's bill.");
      }

      if (entryType === "adjustment") {
        if (!payload.reason || !payload.reason.trim()) {
          throw new Error("A specific reason is required when recording an adjustment.");
        }
      }

      const effectiveAmt = txCurr !== acctCurr && payload.fx_rate ? amount / parseFloat(payload.fx_rate) : amount;

      if (acc) {
        if (direction === "in") acc.current_balance = round(acc.current_balance + effectiveAmt, 2);
        else acc.current_balance = round(acc.current_balance - effectiveAmt, 2);
      }

      const cat = FinanceMockState.categories.find((c) => c.id === parseInt(payload.category_id, 10));
      const pt = FinanceMockState.paymentTypes.find((p) => p.id === parseInt(payload.payment_type_id, 10));

      const newTx = {
        id: FinanceMockState.transactions.length + 1,
        account_id: parseInt(accountId, 10),
        date: payload.date,
        amount,
        direction,
        currency: txCurr,
        entry_type: entryType,
        counterparty: payload.counterparty || null,
        tax_amount: parseFloat(payload.tax_amount || 0.0),
        base_amount: txCurr !== acctCurr && payload.fx_rate ? round(effectiveAmt, 2) : null,
        reason: payload.reason || null,
        category_id: payload.category_id ? parseInt(payload.category_id, 10) : null,
        payment_type_id: payload.payment_type_id ? parseInt(payload.payment_type_id, 10) : null,
        category_name: cat ? cat.name : null,
        payment_type_code: pt ? pt.code : null,
        payment_type_name: pt ? pt.name : null,
        reference: payload.reference || "",
        description: payload.description || "",
        fx_rate: payload.fx_rate ? parseFloat(payload.fx_rate) : null,
        fx_equivalent: payload.fx_rate ? round(effectiveAmt, 2) : null,
        destination_cash_account_id: payload.destination_cash_account_id ? parseInt(payload.destination_cash_account_id, 10) : null,
        cheque_number: payload.cheque_number || null,
        source: payload.linked_bill_id ? "bill_payment" : (payload.linked_invoice_id ? "invoice_payment" : "manual"),
        linked_bill_id: payload.linked_bill_id ? parseInt(payload.linked_bill_id, 10) : null,
        linked_invoice_id: payload.linked_invoice_id ? parseInt(payload.linked_invoice_id, 10) : null,
        running_balance: acc ? acc.current_balance : amount,
        created_at: new Date().toISOString(),
      };

      if (payload.linked_bill_id) {
        const bill = (FinanceMockState.bills || []).find((b) => b.id === newTx.linked_bill_id);
        if (bill) {
          bill.amount_paid = round((bill.amount_paid || 0) + amount, 2);
          if (bill.amount_paid >= (bill.total || 0) - 0.01) {
            bill.status = "paid";
          } else {
            bill.status = "partially_paid";
          }
          if (!FinanceMockState.billPayments) FinanceMockState.billPayments = [];
          FinanceMockState.billPayments.push({
            id: Date.now(),
            related_bill_id: bill.id,
            amount,
            currency: txCurr,
            payment_date: payload.date,
            bank_account_id: parseInt(accountId, 10),
            reference: payload.reference || bill.bill_number,
            method: "bank_transfer",
            is_reversed: false,
          });
        }
      } else if (payload.linked_invoice_id) {
        const inv = (FinanceMockState.invoices || []).find((i) => i.id === newTx.linked_invoice_id);
        if (inv) {
          const prevPaid = (FinanceMockState.payments || [])
            .filter((p) => p.related_invoice_id === inv.id && !p.is_reversed)
            .reduce((s, p) => s + (p.amount || 0), 0);
          if (prevPaid + amount >= (inv.total || 0) - 0.01) {
            inv.status = "paid";
          } else {
            inv.status = "partially_paid";
          }
          if (!FinanceMockState.payments) FinanceMockState.payments = [];
          FinanceMockState.payments.push({
            id: Date.now(),
            related_invoice_id: inv.id,
            amount,
            currency: txCurr,
            payment_date: payload.date,
            bank_account_id: parseInt(accountId, 10),
            reference: payload.reference || inv.invoice_number,
            method: "bank_transfer",
            is_reversed: false,
          });
        }
      }

      FinanceMockState.transactions.unshift(newTx);

      if (payload.destination_cash_account_id && direction === "out") {
        const destCash = FinanceMockState.accounts.find((a) => a.id === parseInt(payload.destination_cash_account_id, 10));
        if (destCash) {
          destCash.current_balance = round(destCash.current_balance + amount, 2);
          const pairedInflow = {
            id: FinanceMockState.transactions.length + 1,
            account_id: destCash.id,
            date: payload.date,
            amount,
            direction: "in",
            currency: destCash.currency,
            entry_type: "standard",
            category_id: payload.category_id ? parseInt(payload.category_id, 10) : null,
            payment_type_id: payload.payment_type_id ? parseInt(payload.payment_type_id, 10) : null,
            category_name: cat ? cat.name : null,
            payment_type_code: pt ? pt.code : "CASHWITHDRAW",
            payment_type_name: pt ? pt.name : "Cash Withdrawal",
            reference: payload.reference || "",
            description: `Cash deposit from teller withdrawal (${acc ? acc.account_name : 'Bank'})`,
            source: "transfer",
            running_balance: destCash.current_balance,
            created_at: new Date().toISOString(),
          };
          FinanceMockState.transactions.unshift(pairedInflow);
        }
      }

      return newTx;
    }
    return apiRequest("POST", `/api/finance/accounts/${accountId}/transactions`, payload, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/accounts/${accountId}/transactions`, payload) : {}));
  },

  async checkDuplicateSettlement(params) {
    if (_isMock()) {
      const pType = (params.payee_type || "").toLowerCase();
      const pId = parseInt(params.payee_id, 10);
      const amt = parseFloat(params.amount || 0);

      if (pType === "vendor" && pId) {
        const bills = (FinanceMockState.bills || []).filter((b) => b.vendor_id === pId && b.status !== "paid" && b.status !== "void");
        for (const bill of bills) {
          const paid = (bill.amount_paid || 0);
          const remaining = Math.max(0, (bill.total || 0) - paid);
          const tol = Math.max(1.0, remaining * 0.05);
          if (Math.abs(remaining - amt) <= tol || Math.abs(bill.total - amt) <= tol) {
            return {
              has_match: true,
              match_type: "bill",
              document_id: bill.id,
              document_number: bill.bill_number,
              document_total: bill.total,
              remaining_balance: remaining,
              currency: bill.currency,
              due_date: bill.due_date,
              message: `Matching open bill #${bill.bill_number} found with remaining balance of ${bill.currency} ${remaining.toFixed(2)} (Due: ${bill.due_date}).`,
            };
          }
        }
      } else if (pType === "customer" && pId) {
        const invoices = (FinanceMockState.invoices || []).filter((i) => i.customer_id === pId && i.status !== "paid" && i.status !== "void");
        for (const inv of invoices) {
          const prevPaid = (FinanceMockState.payments || [])
            .filter((p) => p.related_invoice_id === inv.id && !p.is_reversed)
            .reduce((s, p) => s + (p.amount || 0), 0);
          const remaining = Math.max(0, (inv.total || 0) - prevPaid);
          const tol = Math.max(1.0, remaining * 0.05);
          if (Math.abs(remaining - amt) <= tol || Math.abs(inv.total - amt) <= tol) {
            return {
              has_match: true,
              match_type: "invoice",
              document_id: inv.id,
              document_number: inv.invoice_number,
              document_total: inv.total,
              remaining_balance: remaining,
              currency: inv.currency,
              due_date: inv.due_date,
              message: `Matching open invoice #${inv.invoice_number} found with remaining balance of ${inv.currency} ${remaining.toFixed(2)} (Due: ${inv.due_date}).`,
            };
          }
        }
      }
      return { has_match: false };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/transactions/duplicate-settlement-check?${qs}`);
  },

  async getUnlinkedSettlementCandidates(limit = 20) {
    if (_isMock()) {
      return [];
    }
    return apiRequest("GET", `/api/finance/transactions/unlinked-settlement-candidates?limit=${limit}`);
  },

  async previewTransaction(accountId, payload) {
    if (_isMock()) {
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(accountId, 10));
      if (!acc) throw new Error("Account not found");

      const amount = parseFloat(payload.amount || 0);
      const txCurr = (payload.currency || acc.currency || "USD").toUpperCase();
      const acctCurr = (acc.currency || "USD").toUpperCase();
      const fxRate = payload.fx_rate ? parseFloat(payload.fx_rate) : null;

      if (txCurr !== acctCurr) {
        if (!fxRate || fxRate <= 0) {
          throw new Error(`Currency mismatch between transaction (${txCurr}) and account (${acctCurr}). An exchange rate (fx_rate) is required.`);
        }
      }

      const effectiveAmt = txCurr !== acctCurr && fxRate ? round(amount / fxRate, 2) : amount;
      const curBal = Number(acc.current_balance || 0);
      const direction = payload.entry_type === "bank_fee" ? "out" : (payload.direction || "out");
      const projBal = direction === "in" ? round(curBal + effectiveAmt, 2) : round(curBal - effectiveAmt, 2);
      const effectWord = direction === "in" ? "increase" : "decrease";

      const sym = txCurr === "USD" ? "$" : (txCurr === "EGP" ? "EGP " : txCurr);
      const acctSym = acctCurr === "USD" ? "$" : (acctCurr === "EGP" ? "EGP " : acctCurr);

      let plain = `This will ${effectWord} the Book Balance of ${acc.account_name} by ${sym}${amount.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${txCurr}.`;
      if (txCurr !== acctCurr) {
        plain += ` (Converted @ ${fxRate}: ${acctSym}${effectiveAmt.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${acctCurr}).`;
      }
      plain += ` Projected Book Balance: ${acctSym}${projBal.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${acctCurr}.`;

      const journal = [];
      const acctLabel = `Cash / Bank: ${acc.account_name}`;
      if (direction === "in") {
        journal.append ? journal.append({}) : journal.push({ type: "debit", account: acctLabel, amount: effectiveAmt, currency: acctCurr });
        const offsetLabel = payload.entry_type === "money_in" ? "Revenue / Accounts Receivable" : "Retained Earnings (Adjustment)";
        journal.push({ type: "credit", account: offsetLabel, amount: effectiveAmt, currency: acctCurr });
      } else {
        const offsetLabel = payload.entry_type === "bank_fee" ? "Bank & Financing Fees Expense" : (payload.entry_type === "adjustment" ? "Retained Earnings / Variance Adjustment" : "Expense / Accounts Payable");
        journal.push({ type: "debit", account: offsetLabel, amount: effectiveAmt, currency: acctCurr });
        journal.push({ type: "credit", account: acctLabel, amount: effectiveAmt, currency: acctCurr });
      }

      return {
        account_id: acc.id,
        account_name: acc.account_name,
        account_currency: acctCurr,
        entry_type: payload.entry_type || "standard",
        direction,
        transaction_amount: amount,
        transaction_currency: txCurr,
        fx_rate: fxRate,
        converted_amount: effectiveAmt,
        current_book_balance: curBal,
        projected_book_balance: projBal,
        plain_description: plain,
        journal_preview: journal,
      };
    }
    // The request schema also requires account_id in the body (the URL id is the one the server uses).
    return apiRequest("POST", `/api/finance/accounts/${accountId}/transactions/preview`, { ...payload, account_id: parseInt(accountId, 10) });
  },

  async getTransaction(id) {
    if (_isMock()) {
      const tx = (FinanceMockState.transactions || []).find((t) => t.id === parseInt(id, 10));
      if (!tx) throw new Error("Transaction not found");
      return tx;
    }
    return apiRequest("GET", `/api/finance/transactions/${id}`);
  },

  async updateTransaction(id, payload) {
    if (_isMock()) {
      const tx = (FinanceMockState.transactions || []).find((t) => t.id === parseInt(id, 10));
      if (!tx) throw new Error("Transaction not found");
      if (tx.source !== "manual") throw new Error("Only manual transactions can be edited directly");
      Object.assign(tx, payload);
      if (payload.amount) tx.amount = parseFloat(payload.amount);
      if (payload.category_id) {
        const cat = FinanceMockState.categories.find((c) => c.id === parseInt(payload.category_id, 10));
        tx.category_name = cat ? cat.name : null;
      }
      if (payload.payment_type_id) {
        const pt = FinanceMockState.paymentTypes.find((p) => p.id === parseInt(payload.payment_type_id, 10));
        tx.payment_type_code = pt ? pt.code : null;
        tx.payment_type_name = pt ? pt.name : null;
      }
      return tx;
    }
    return apiRequest("PATCH", `/api/finance/transactions/${id}`, payload);
  },

  async deleteTransaction(id, reason = null) {
    if (_isMock()) {
      const idx = (FinanceMockState.transactions || []).findIndex((t) => t.id === parseInt(id, 10));
      if (idx === -1) throw new Error("Transaction not found");
      const tx = FinanceMockState.transactions[idx];
      if (tx.source !== "manual") throw new Error("Only manual transactions can be deleted");
      FinanceMockState.transactions.splice(idx, 1);
      return { message: "Transaction deleted successfully", id: parseInt(id, 10), reason: reason || "" };
    }
    const q = reason ? `?reason=${encodeURIComponent(reason)}` : "";
    return apiRequest("DELETE", `/api/finance/transactions/${id}${q}`, null, true, _getIdempHeaders());
  },

  async getAccountPettySummary(accountId, params) {
    if (_isMock()) {
      const txs = await this.getAccountTransactions(accountId, { ...params, is_petty: true });
      const acc = FinanceMockState.accounts.find((a) => a.id === parseInt(accountId, 10));
      let total_in = 0.0;
      let total_out = 0.0;
      const by_cat = {};

      txs.forEach((t) => {
        if (t.direction === "in") total_in += t.amount;
        else total_out += t.amount;
        const catId = t.category_id || 0;
        if (!by_cat[catId]) {
          by_cat[catId] = {
            category_id: catId,
            category_name: t.category_name || "Uncategorized",
            count: 0,
            total_in: 0,
            total_out: 0,
            net_amount: 0,
          };
        }
        by_cat[catId].count++;
        if (t.direction === "in") by_cat[catId].total_in += t.amount;
        else by_cat[catId].total_out += t.amount;
        by_cat[catId].net_amount = by_cat[catId].total_in - by_cat[catId].total_out;
      });

      return {
        account_id: parseInt(accountId, 10),
        account_name: acc ? acc.account_name : "Account",
        currency: acc ? acc.currency : "USD",
        date_from: params?.date_from || null,
        date_to: params?.date_to || null,
        total_in,
        total_out,
        net_amount: total_in - total_out,
        by_category: Object.values(by_cat),
        transactions: txs,
      };
    }
    let url = `/api/finance/accounts/${accountId}/transactions/petty-summary`;
    if (params) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },

// Transfers (Phase 3)
  async getTransfers(params) {
    if (_isMock()) {
      let list = [...(FinanceMockState.transfers || [])];
      if (params && params.account_id) {
        const aid = parseInt(params.account_id, 10);
        list = list.filter((t) => t.from_account_id === aid || t.to_account_id === aid);
      }
      if (params && params.transfer_type && params.transfer_type !== "all") {
        list = list.filter((t) => t.transfer_type === params.transfer_type);
      }
      if (params && params.date_from) list = list.filter((t) => t.date >= params.date_from);
      if (params && params.date_to) list = list.filter((t) => t.date <= params.date_to);
      if (!(params && params.include_voided)) list = list.filter((t) => !t.voided_at);   // voided transfers are hidden by default
      return list.sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
    }
    return _getAllPages("/api/finance/transfers", params, 200);
  },

  // Voids a wrong transfer (D-054): removes all its ledger rows, restores both balances, keeps the record hidden.
  async voidTransfer(transferId, reason) {
    if (_isMock()) {
      const transfer = (FinanceMockState.transfers || []).find((t) => t.id === parseInt(transferId, 10));
      if (!transfer) throw new Error("Transfer not found");
      if (transfer.voided_at) throw new Error("Transfer is already voided");
      if (!reason || String(reason).trim().length < 5) throw new Error("A reason of at least 5 characters is required");
      const legs = (FinanceMockState.transactions || []).filter((t) => t.linked_transfer_id === transfer.id);
      legs.forEach((leg) => {
        const acc = (FinanceMockState.accounts || []).find((a) => a.id === leg.account_id);
        if (acc) acc.current_balance = round(acc.current_balance + (leg.direction === "out" ? leg.amount : -leg.amount), 2);
      });
      FinanceMockState.transactions = (FinanceMockState.transactions || []).filter((t) => t.linked_transfer_id !== transfer.id);
      transfer.voided_at = new Date().toISOString();
      transfer.voided_by = "mock.cfo@hrflow.test";
      transfer.void_reason = String(reason).trim();
      transfer.settlement_status = "voided";
      return transfer;
    }
    return apiRequest("POST", `/api/finance/transfers/${transferId}/void`, { reason }, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/transfers/${transferId}/void`, { reason }) : {}));
  },

  async getTransfer(id) {
    if (_isMock()) {
      const transfer = (FinanceMockState.transfers || []).find((t) => t.id === parseInt(id, 10));
      if (!transfer) throw new Error("Transfer not found");
      return transfer;
    }
    return apiRequest("GET", `/api/finance/transfers/${id}`);
  },

  async createTransfer(payload) {
    if (_isMock()) {
      if (!FinanceMockState.transfers) FinanceMockState.transfers = [];
      if (!FinanceMockState.transactions) FinanceMockState.transactions = [];

      const fromAcc = payload.from_account_id
        ? FinanceMockState.accounts.find((a) => a.id === parseInt(payload.from_account_id, 10))
        : null;
      const toAcc = payload.to_account_id
        ? FinanceMockState.accounts.find((a) => a.id === parseInt(payload.to_account_id, 10))
        : null;

      const fromAmount = parseFloat(payload.from_amount);
      let toAmount = payload.to_amount ? parseFloat(payload.to_amount) : fromAmount;
      const fxRate = payload.fx_rate ? parseFloat(payload.fx_rate) : null;

      if (payload.transfer_type === "same_bank_fx" && fxRate && !payload.to_amount) {
        toAmount = round(fromAmount * fxRate, 2);
      }

      const transferId = FinanceMockState.transfers.length + 1;
      let outTxId = null;
      let inTxId = null;

      const postOutflow = payload.transfer_type !== "external_linked" || payload.confirmed_leg !== "to_only";
      const postInflow = payload.transfer_type !== "external_linked" || payload.confirmed_leg !== "from_only";

      if (postOutflow && fromAcc) {
        fromAcc.current_balance = round(fromAcc.current_balance - fromAmount, 2);
        outTxId = FinanceMockState.transactions.length + 1;
        FinanceMockState.transactions.unshift({
          id: outTxId,
          account_id: fromAcc.id,
          date: payload.date,
          amount: fromAmount,
          direction: "out",
          currency: payload.from_currency || fromAcc.currency,
          reference: payload.exchange_reference || `Transfer to ${toAcc ? toAcc.account_name : "External"}`,
          description: payload.note || `Transfer to ${toAcc ? toAcc.account_name : "External"}`,
          fx_rate: fxRate,
          source: "transfer",
          linked_transfer_id: transferId,
          running_balance: fromAcc.current_balance,
          created_at: new Date().toISOString(),
        });
      }

      if (postInflow && toAcc) {
        toAcc.current_balance = round(toAcc.current_balance + toAmount, 2);
        inTxId = FinanceMockState.transactions.length + 1;
        FinanceMockState.transactions.unshift({
          id: inTxId,
          account_id: toAcc.id,
          date: payload.date,
          amount: toAmount,
          direction: "in",
          currency: payload.to_currency || toAcc.currency,
          reference: payload.exchange_reference || `Transfer from ${fromAcc ? fromAcc.account_name : "External"}`,
          description: payload.note || `Transfer from ${fromAcc ? fromAcc.account_name : "External"}`,
          fx_rate: fxRate,
          source: "transfer",
          linked_transfer_id: transferId,
          running_balance: toAcc.current_balance,
          created_at: new Date().toISOString(),
        });
      }

      const confirmedLeg = payload.confirmed_leg || "both";
      let settlementStatus = payload.settlement_status;
      if (!settlementStatus) {
        if (confirmedLeg === "from_only") settlementStatus = "in_transit";
        else if (confirmedLeg === "to_only") settlementStatus = "awaiting_match";
        else settlementStatus = "settled";
      }

      const newTransfer = {
        id: transferId,
        from_account_id: fromAcc ? fromAcc.id : null,
        to_account_id: toAcc ? toAcc.id : null,
        from_account_name: fromAcc ? fromAcc.account_name : null,
        to_account_name: toAcc ? toAcc.account_name : null,
        date: payload.date,
        from_amount: fromAmount,
        from_currency: payload.from_currency || (fromAcc ? fromAcc.currency : "USD"),
        to_amount: toAmount,
        to_currency: payload.to_currency || (toAcc ? toAcc.currency : "USD"),
        fx_rate: fxRate,
        transfer_type: payload.transfer_type,
        exchange_reference: payload.exchange_reference || null,
        confirmed_leg: confirmedLeg,
        settlement_status: settlementStatus,
        fee: parseFloat(payload.fee) || 0.0,
        expected_date: payload.expected_date || null,
        note: payload.note || "",
        outflow_transaction_id: outTxId,
        inflow_transaction_id: inTxId,
        created_at: new Date().toISOString(),
      };
      FinanceMockState.transfers.unshift(newTransfer);
      return newTransfer;
    }
    return apiRequest("POST", "/api/finance/transfers", payload, true, (root._intentHeaders ? root._intentHeaders("/api/finance/transfers", payload) : {}));
  },

  async previewTransfer(payload) {
    if (_isMock()) {
      const fromAcc = payload.from_account_id
        ? (FinanceMockState.accounts || []).find((a) => a.id === parseInt(payload.from_account_id, 10))
        : null;
      const toAcc = payload.to_account_id
        ? (FinanceMockState.accounts || []).find((a) => a.id === parseInt(payload.to_account_id, 10))
        : null;

      const fromName = fromAcc ? fromAcc.account_name : "External Account";
      const toName = toAcc ? toAcc.account_name : "External Account";
      const fromCurr = fromAcc ? fromAcc.currency : "USD";
      const toCurr = toAcc ? toAcc.currency : (payload.to_currency || fromCurr);
      const fromCurBal = fromAcc ? fromAcc.current_balance : 0.0;
      const toCurBal = toAcc ? toAcc.current_balance : (toAcc ? 0.0 : null);

      let isValid = true;
      let validationErr = null;

      if (payload.from_account_id && payload.to_account_id && parseInt(payload.from_account_id, 10) === parseInt(payload.to_account_id, 10)) {
        isValid = false;
        validationErr = "Source and target bank accounts cannot be the same";
      }

      const fromAmt = parseFloat(payload.from_amount) || 0;
      let toAmt = parseFloat(payload.to_amount) || null;
      let fxRate = parseFloat(payload.fx_rate) || null;
      const fee = parseFloat(payload.fee) || 0;

      let explicitFx = null;
      let impliedRate = 1.0;

      if (payload.transfer_type === "internal") {
        toAmt = fromAmt;
        fxRate = 1.0;
        explicitFx = `1 ${fromCurr} = 1.00 ${fromCurr}`;
        impliedRate = 1.0;
        if (fromAcc && toAcc && fromAcc.currency !== toAcc.currency) {
          isValid = false;
          validationErr = `Internal transfer requires same currency (${fromAcc.currency} != ${toAcc.currency}). Use Same-Bank FX.`;
        }
      } else if (payload.transfer_type === "same_bank_fx") {
        if (fxRate && fxRate > 0) {
          if (!toAmt || toAmt <= 0) toAmt = round(fromAmt * fxRate, 2);
        } else if (toAmt && toAmt > 0) {
          fxRate = fromAmt > 0 ? round(toAmt / fromAmt, 6) : null;
        }
        impliedRate = (toAmt && fromAmt > 0) ? round(toAmt / fromAmt, 4) : fxRate;
        explicitFx = fxRate ? `1 ${fromCurr} = ${fxRate.toFixed(4)} ${toCurr}` : null;
      } else {
        if (!toAmt) toAmt = (fxRate && fxRate > 0) ? round(fromAmt * fxRate, 2) : fromAmt;
        impliedRate = (toAmt && fromAmt > 0) ? round(toAmt / fromAmt, 4) : 1.0;
        explicitFx = (fromCurr !== toCurr) ? `1 ${fromCurr} = ${impliedRate.toFixed(4)} ${toCurr}` : null;
      }

      const fromProj = round(fromCurBal - fromAmt - fee, 2);
      const toProj = toCurBal !== null ? round(toCurBal + (toAmt || 0), 2) : null;

      let settlementStatus = "settled";
      if (payload.confirmed_leg === "from_only") settlementStatus = "in_transit";
      else if (payload.confirmed_leg === "to_only") settlementStatus = "awaiting_match";

      const journalPreview = [];
      if (payload.confirmed_leg !== "to_only" && fromAcc) {
        journalPreview.push({ account: `${fromName} (Asset)`, debit: null, credit: fromAmt, currency: fromCurr });
        if (fee > 0) {
          journalPreview.push({ account: `Transfer Fees / ${fromName}`, debit: fee, credit: null, currency: fromCurr });
        }
      }
      if (payload.confirmed_leg !== "from_only" && toAcc) {
        journalPreview.push({ account: `${toName} (Asset)`, debit: toAmt, credit: null, currency: toCurr });
      }

      const plainDesc = `Transfer ${fromAmt.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${fromCurr} from ${fromName} to ${toName}`
        + (fromCurr !== toCurr && fxRate ? ` (${(toAmt || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} ${toCurr} at ${fxRate.toFixed(4)})` : "")
        + (fee > 0 ? ` with ${fee.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${fromCurr} fee` : "")
        + `. Projected source balance: ${fromProj.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${fromCurr}.`;

      return {
        from_account_name: fromName,
        from_currency: fromCurr,
        from_current_balance: fromCurBal,
        from_projected_balance: fromProj,
        to_account_name: toName,
        to_currency: toCurr,
        to_current_balance: toCurBal,
        to_projected_balance: toProj,
        explicit_fx_direction: explicitFx,
        implied_rate: impliedRate,
        settlement_status: settlementStatus,
        is_valid: isValid,
        validation_error: validationErr,
        plain_description: plainDesc,
        journal_preview: journalPreview,
      };
    }
    return apiRequest("POST", "/api/finance/transfers/preview", payload);
  },

  async matchTransfer(transferId, payload) {
    if (_isMock()) {
      const transfer = (FinanceMockState.transfers || []).find((t) => t.id === parseInt(transferId, 10));
      if (!transfer) throw new Error("Transfer not found");
      if (transfer.settlement_status === "settled") throw new Error("Transfer is already fully settled");

      const toAcc = (FinanceMockState.accounts || []).find((a) => a.id === parseInt(payload.target_account_id, 10));
      if (!toAcc) throw new Error("Target bank account not found");

      transfer.to_account_id = toAcc.id;
      transfer.to_account_name = toAcc.account_name;
      transfer.to_currency = toAcc.currency;
      if (payload.received_amount) transfer.to_amount = parseFloat(payload.received_amount);
      transfer.confirmed_leg = "both";
      transfer.settlement_status = "settled";
      if (payload.note) transfer.note = `${transfer.note} | Matched: ${payload.note}`.trim();

      toAcc.current_balance = round(toAcc.current_balance + transfer.to_amount, 2);
      const inTxId = (FinanceMockState.transactions || []).length + 1;
      FinanceMockState.transactions.unshift({
        id: inTxId,
        account_id: toAcc.id,
        date: payload.settled_date || transfer.date,
        amount: transfer.to_amount,
        direction: "in",
        currency: toAcc.currency,
        reference: transfer.exchange_reference || `Transfer from ${transfer.from_account_name || "External"}`,
        description: `Settled transfer from ${transfer.from_account_name || "External"} (Linked #${transfer.id})`,
        source: "transfer",
        linked_transfer_id: transfer.id,
        running_balance: toAcc.current_balance,
        created_at: new Date().toISOString(),
      });
      transfer.inflow_transaction_id = inTxId;
      return transfer;
    }
    return apiRequest("POST", `/api/finance/transfers/${transferId}/match`, payload);
  }
  };

  root.FinanceAccountsApi = FinanceAccountsApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceAccountsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceAccountsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/cheques-api.js
 * Finance API - Cheques domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.cheques) {
    FinanceMockState.cheques = [
    {
      id: 1,
      cheque_number: "001011",
      account_id: 1,
      account_name: "Voyance Operating USD",
      issue_date: "2026-09-02",
      amount: 4200.0,
      currency: "USD",
      payee: "Amazon Web Services",
      purpose_type: "vendor_payment",
      linked_bill_id: 1,
      status: "cleared",
      clear_date: "2026-09-05",
      fiscal_year: 2026,
      notes: "AWS cloud hosting payment",
      created_at: "2026-09-02T10:00:00",
      attachments: [{ id: 1, cheque_id: 1, file_name: "cheque-001011-front.pdf", file_size: 48213, mime_type: "application/pdf", uploaded_by: "mock.admin@hrflow.test" }],
    },
    {
      id: 2,
      cheque_number: "001012",
      account_id: 1,
      account_name: "Voyance Operating USD",
      issue_date: "2026-09-06",
      amount: 15000.0,
      currency: "USD",
      payee: "Voyance Health (Cash Drawer)",
      purpose_type: "cash_withdrawal",
      destination_cash_account_id: 2,
      destination_cash_account_name: "Voyance Treasury Reserve",
      status: "issued",
      clear_date: null,
      fiscal_year: 2026,
      notes: "Petty cash replenishment",
      created_at: "2026-09-06T11:00:00",
    },
  ];
  }

  // Mock mirror of the backend response: attachment_count / has_scan derived from the scan list (D-032).
  const _chequeView = (c) => {
    const n = (c.attachments || []).length;
    const { attachments, ...rest } = c;
    return { ...rest, attachment_count: n, has_scan: n > 0 };
  };

  const FinanceChequesApi = {
// Cheques (Phase 5)
  async getCheques(params) {
    if (_isMock()) {
      let list = [...(FinanceMockState.cheques || [])];
      if (params) {
        if (params.has_scan !== undefined && params.has_scan !== null && params.has_scan !== "") {
          const want = String(params.has_scan) === "true";
          list = list.filter((c) => ((c.attachments || []).length > 0) === want);
        }
        if (params.fiscal_year) list = list.filter((c) => c.fiscal_year === parseInt(params.fiscal_year, 10));
        if (params.status) list = list.filter((c) => c.status === params.status);
        if (params.account_id) list = list.filter((c) => c.account_id === parseInt(params.account_id, 10));
        if (params.payee) list = list.filter((c) => (c.payee || "").toLowerCase().includes(params.payee.toLowerCase()));
        if (params.search) {
          const s = params.search.toLowerCase();
          list = list.filter((c) => (c.cheque_number || "").toLowerCase().includes(s) || (c.payee || "").toLowerCase().includes(s) || (c.notes || "").toLowerCase().includes(s));
        }
      }
      return list.map(_chequeView);
    }
    return _getAllPages("/api/finance/cheques", params, 200);
  },
  async getCheque(id) {
    if (_isMock()) {
      const c = (FinanceMockState.cheques || []).find((item) => item.id === parseInt(id, 10));
      if (!c) throw new Error("Cheque not found");
      return _chequeView(c);
    }
    return apiRequest("GET", `/api/finance/cheques/${id}`);
  },
  // Next cheque number for an account: last numeric serial + 1, zero padding kept (D-032)
  async getNextChequeNumber(accountId) {
    if (_isMock()) {
      const nums = (FinanceMockState.cheques || [])
        .filter((c) => c.account_id === parseInt(accountId, 10) && /^\d+$/.test(String(c.cheque_number || "").trim()))
        .map((c) => String(c.cheque_number).trim());
      if (!nums.length) return { account_id: parseInt(accountId, 10), next_cheque_number: null, last_cheque_number: null };
      const last = nums.reduce((a, b) => (parseInt(b, 10) > parseInt(a, 10) ? b : a));
      return { account_id: parseInt(accountId, 10), next_cheque_number: String(parseInt(last, 10) + 1).padStart(last.length, "0"), last_cheque_number: last };
    }
    return apiRequest("GET", `/api/finance/cheques/next-number?account_id=${encodeURIComponent(accountId)}`);
  },
  async getChequeAttachments(id) {
    if (_isMock()) {
      const c = (FinanceMockState.cheques || []).find((item) => item.id === parseInt(id, 10));
      if (!c) throw new Error("Cheque not found");
      return [...(c.attachments || [])];
    }
    return apiRequest("GET", `/api/finance/cheques/${id}/attachments`);
  },
  async uploadChequeAttachments(id, files) {
    if (_isMock()) {
      const c = (FinanceMockState.cheques || []).find((item) => item.id === parseInt(id, 10));
      if (!c) throw new Error("Cheque not found");
      c.attachments = c.attachments || [];
      const created = Array.from(files || []).map((f) => {
        const att = { id: Date.now() + Math.floor(Math.random() * 1000), cheque_id: c.id, file_name: f.name || "scan.pdf", file_size: f.size || 0, mime_type: f.type || "application/pdf", uploaded_by: "mock.admin@hrflow.test" };
        c.attachments.push(att);
        return att;
      });
      return created;
    }
    const formData = new FormData();
    Array.from(files || []).forEach((f) => formData.append("files", f));
    return apiRequest("POST", `/api/finance/cheques/${id}/attachments`, formData);
  },
  async deleteChequeAttachment(id, attachmentId) {
    if (_isMock()) {
      const c = (FinanceMockState.cheques || []).find((item) => item.id === parseInt(id, 10));
      if (!c) throw new Error("Cheque not found");
      c.attachments = (c.attachments || []).filter((a) => a.id !== parseInt(attachmentId, 10));
      return null;
    }
    return apiRequest("DELETE", `/api/finance/cheques/${id}/attachments/${attachmentId}`);
  },
  async getChequeAttachmentBlobUrl(id, attachmentId) {
    if (_isMock()) {
      const blob = new Blob([`%PDF-1.4
% Mock cheque scan ${attachmentId} for cheque ${id}
%%EOF`], { type: "application/pdf" });
      return URL.createObjectURL(blob);
    }
    const token = typeof TokenStore !== "undefined" ? TokenStore.get() : null;
    const headers = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`/api/finance/cheques/${id}/attachments/${attachmentId}/download`, { headers, credentials: "include" });
    if (!res.ok) throw new Error(`Failed to load scan: ${res.statusText}`);
    return URL.createObjectURL(await res.blob());
  },
  async createCheque(payload) {
    if (_isMock()) {
      const bank = (FinanceMockState.accounts || []).find((a) => a.id === parseInt(payload.account_id, 10));
      const destCash = payload.destination_cash_account_id ? (FinanceMockState.accounts || []).find((a) => a.id === parseInt(payload.destination_cash_account_id, 10)) : null;
      const yr = payload.fiscal_year || (payload.issue_date ? parseInt(payload.issue_date.split("-")[0], 10) : new Date().getFullYear());
      const st = payload.status || "issued";
      const policy = payload.posting_policy || "at_issue";
      const diffDays = Math.floor((new Date() - new Date(payload.issue_date)) / (1000 * 60 * 60 * 24));
      const isStale = diffDays > 180;
      const newCheque = {
        id: Math.max(0, ...(FinanceMockState.cheques || []).map((c) => c.id)) + 1,
        ...payload,
        attachment_url: null,
        attachments: [],
        account_id: parseInt(payload.account_id, 10),
        account_name: bank ? bank.account_name : null,
        destination_cash_account_name: destCash ? destCash.account_name : null,
        status: st,
        posting_policy: policy,
        signer_name: payload.signer_name || null,
        is_stale: isStale,
        stale_warning: isStale ? `Cheque is stale-dated (${diffDays} days old, exceeding standard 180-day validity).` : null,
        clear_date: null,
        fiscal_year: yr,
        created_at: new Date().toISOString(),
      };
      if (!FinanceMockState.cheques) FinanceMockState.cheques = [];
      FinanceMockState.cheques.unshift(newCheque);

      // Deduct balance from bank only if issued and at_issue
      if (st === "issued" && policy === "at_issue") {
        if (bank) bank.current_balance = round(bank.current_balance - Number(payload.amount), 2);
        if (destCash && payload.purpose_type === "cash_withdrawal") {
          destCash.current_balance = round(destCash.current_balance + Number(payload.amount), 2);
        }
        if (payload.linked_bill_id) {
          const bill = (FinanceMockState.bills || []).find((b) => b.id === parseInt(payload.linked_bill_id, 10));
          if (bill) bill.status = "paid";
        }
      }
      return _chequeView(newCheque);
    }
    return apiRequest("POST", "/api/finance/cheques", payload, true, (root._intentHeaders ? root._intentHeaders("/api/finance/cheques", payload) : {}));
  },
  async updateChequeStatus(id, payload) {
    if (_isMock()) {
      const c = (FinanceMockState.cheques || []).find((item) => item.id === parseInt(id, 10));
      if (!c) throw new Error("Cheque not found");
      const oldStatus = c.status;
      c.status = payload.status;
      if (payload.reason) c.exception_reason = payload.reason;
      if (payload.evidence) c.exception_evidence = payload.evidence;

      const bank = (FinanceMockState.accounts || []).find((a) => a.id === c.account_id);
      const cash = c.destination_cash_account_id ? (FinanceMockState.accounts || []).find((a) => a.id === c.destination_cash_account_id) : null;

      if (payload.status === "cleared") {
        c.clear_date = payload.clear_date || new Date().toISOString().split("T")[0];
        if (c.posting_policy === "at_clearing") {
          if (bank) bank.current_balance = round(bank.current_balance - Number(c.amount), 2);
          if (cash && c.purpose_type === "cash_withdrawal") {
            cash.current_balance = round(cash.current_balance + Number(c.amount), 2);
          }
          if (c.linked_bill_id) {
            const bill = (FinanceMockState.bills || []).find((b) => b.id === c.linked_bill_id);
            if (bill) bill.status = "paid";
          }
        }
      } else if (payload.status === "issued" && oldStatus === "draft") {
        if (c.posting_policy === "at_issue") {
          if (bank) bank.current_balance = round(bank.current_balance - Number(c.amount), 2);
          if (cash && c.purpose_type === "cash_withdrawal") {
            cash.current_balance = round(cash.current_balance + Number(c.amount), 2);
          }
        }
      } else if (["bounced", "stopped", "voided", "replaced"].includes(payload.status)) {
        // Reverse if previously deducted
        const wasDeducted = (oldStatus === "issued" && c.posting_policy === "at_issue") ||
                            (oldStatus === "outstanding" && c.posting_policy === "at_issue") ||
                            (oldStatus === "cleared");
        if (wasDeducted) {
          if (bank) bank.current_balance = round(bank.current_balance + Number(c.amount), 2);
          if (cash && c.purpose_type === "cash_withdrawal") {
            cash.current_balance = round(cash.current_balance - Number(c.amount), 2);
          }
          if (c.linked_bill_id) {
            const bill = (FinanceMockState.bills || []).find((b) => b.id === c.linked_bill_id);
            if (bill) bill.status = bill.scheduled_payment_date ? "scheduled" : "approved";
          }
        }
      }
      return c;
    }
    return apiRequest("PATCH", `/api/finance/cheques/${id}/status`, payload);
  },
  async replaceCheque(id, payload) {
    if (_isMock()) {
      const oldCheque = (FinanceMockState.cheques || []).find((item) => item.id === parseInt(id, 10));
      if (!oldCheque) throw new Error("Cheque not found");

      // Reverse old cheque balance impact
      const wasDeducted = oldCheque.status === "issued" || oldCheque.status === "outstanding" || oldCheque.status === "cleared";
      const bank = (FinanceMockState.accounts || []).find((a) => a.id === oldCheque.account_id);
      const cash = oldCheque.destination_cash_account_id ? (FinanceMockState.accounts || []).find((a) => a.id === oldCheque.destination_cash_account_id) : null;

      if (wasDeducted) {
        if (bank) bank.current_balance = round(bank.current_balance + Number(oldCheque.amount), 2);
        if (cash && oldCheque.purpose_type === "cash_withdrawal") {
          cash.current_balance = round(cash.current_balance - Number(oldCheque.amount), 2);
        }
      }

      oldCheque.status = "replaced";
      oldCheque.exception_reason = payload.reason;
      if (payload.evidence) oldCheque.exception_evidence = payload.evidence;

      // Issue new replacement cheque
      const newCheque = {
        id: (FinanceMockState.cheques || []).length + 1,
        account_id: oldCheque.account_id,
        account_name: oldCheque.account_name,
        cheque_number: payload.new_cheque_number,
        issue_date: payload.new_issue_date,
        amount: oldCheque.amount,
        currency: oldCheque.currency,
        payee: oldCheque.payee,
        purpose_type: oldCheque.purpose_type,
        destination_cash_account_id: oldCheque.destination_cash_account_id,
        destination_cash_account_name: oldCheque.destination_cash_account_name,
        linked_bill_id: oldCheque.linked_bill_id,
        status: "issued",
        posting_policy: oldCheque.posting_policy || "at_issue",
        signer_name: payload.signer_name || oldCheque.signer_name,
        replaced_cheque_id: oldCheque.id,
        clear_date: null,
        fiscal_year: parseInt(payload.new_issue_date.split("-")[0], 10),
        notes: `Replacement for Cheque #${oldCheque.cheque_number}. ${payload.notes || ''}`.trim(),
        created_at: new Date().toISOString(),
      };

      oldCheque.replacement_cheque_id = newCheque.id;
      FinanceMockState.cheques.unshift(newCheque);

      if (newCheque.posting_policy === "at_issue") {
        if (bank) bank.current_balance = round(bank.current_balance - Number(newCheque.amount), 2);
        if (cash && newCheque.purpose_type === "cash_withdrawal") {
          cash.current_balance = round(cash.current_balance + Number(newCheque.amount), 2);
        }
      }
      return newCheque;
    }
    return apiRequest("POST", `/api/finance/cheques/${id}/replace`, payload);
  }
  };

  root.FinanceChequesApi = FinanceChequesApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceChequesApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceChequesApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/subscriptions-api.js
 * Finance API - Subscriptions domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.subscriptions) {
    FinanceMockState.subscriptions = [
    { id: 1, vendor_id: 1, vendor_name: "Amazon Web Services", name: "AWS Cloud Infrastructure", amount: 4200.0, currency: "USD", billing_cycle: "monthly", next_renewal_date: "2026-10-01", contract_start_date: "2025-10-01", contract_end_date: "2026-10-01", notice_period_days: 30, owner: "Sarah Connor", department: "Engineering", payment_method: "card", seats_count: null, monthly_equivalent_amount: 4200.0, auto_generate_bill: false, is_active: true, charges_count: 1, last_charge_date: "2026-09-01", last_charge_amount: 4200.0 },
    { id: 2, vendor_id: 2, vendor_name: "Slack Technologies", name: "Slack Business+", amount: 320.0, currency: "USD", billing_cycle: "monthly", next_renewal_date: "2026-09-20", contract_start_date: "2025-09-20", contract_end_date: "2026-09-20", notice_period_days: 15, owner: "John DevOps", department: "Operations", payment_method: "card", seats_count: 40, monthly_equivalent_amount: 320.0, auto_generate_bill: false, is_active: true, charges_count: 1, last_charge_date: "2026-09-03", last_charge_amount: 320.0 },
  ];
  }

  // Subscriptions v2 (X5, D-031): proof tracking and a paying account on the seeded subscriptions
  (FinanceMockState.subscriptions || []).forEach((s) => {
    if (s.proof_source === undefined) Object.assign(s, { billing_email: "billing@" + String(s.vendor_name || "vendor").toLowerCase().replace(/[^a-z]/g, "") + ".com", proof_source: "email_inbox", proof_expected: true });
    if (s.payment_account_id === undefined || s.payment_account_id === null) s.payment_account_id = 1;
  });

  if (!FinanceMockState.subscriptionCharges) {
    FinanceMockState.subscriptionCharges = [
    { id: 1, subscription_id: 1, subscription_name: "AWS Cloud Infrastructure", vendor_name: "Amazon Web Services", billing_date: "2026-09-01", amount: 4200.0, currency: "USD", linked_transaction_id: null, linked_bill_id: 1, variance_amount: 0.0, variance_reason: null, note: "Monthly cloud compute charges", created_at: "2026-09-01T08:00:00", attachments: [{ id: 91, file_name: "invoice-656951b5bb3ffd18-20240101.pdf", mime_type: "application/pdf" }] },
    { id: 2, subscription_id: 2, subscription_name: "Slack Business+", vendor_name: "Slack Technologies", billing_date: "2026-09-03", amount: 320.0, currency: "USD", linked_transaction_id: null, linked_bill_id: 2, variance_amount: 0.0, variance_reason: null, note: "40 user licenses renewal", created_at: "2026-09-03T09:00:00", attachments: [] },
    { id: 3, subscription_id: 2, billing_date: "2026-10-03", amount: 320.0, expected_amount: 320.0, currency: "USD", linked_transaction_id: null, linked_bill_id: null, variance_amount: 0.0, variance_reason: null, note: "", created_at: "2026-10-03T00:00:00", attachments: [], status: "expected" },
  ];
  FinanceMockState.subscriptionCharges.forEach((c) => {
    if (!c.status) Object.assign(c, { status: "settled", proof_status: c.attachments && c.attachments.length ? "attached" : "pending" });
    if (!c.proof_status) c.proof_status = "pending";
  });
  }

  const _addMonths = (iso, months) => {
    const d = new Date(iso + "T00:00:00Z");
    const day = d.getUTCDate();
    d.setUTCDate(1);
    d.setUTCMonth(d.getUTCMonth() + months);
    const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
    d.setUTCDate(Math.min(day, last));
    return d.toISOString().split("T")[0];
  };
  const _cycleMonths = { monthly: 1, quarterly: 3, yearly: 12 };
  const _accountOf = (sub) => (FinanceMockState.accounts || []).find((a) => a.id === sub.payment_account_id);
  const _chargeView = (c) => {
    const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === c.subscription_id) || {};
    const acc = _accountOf(sub);
    return { ...c, subscription_name: sub.name, vendor_name: sub.vendor_name, proof_expected: !!sub.proof_expected, proof_source: sub.proof_source, payment_account_id: sub.payment_account_id || null, payment_account_name: acc ? acc.account_name : null, book_code: acc ? acc.book_code : "local" };
  };
  // Same amount, same account, within 7 days, not linked to a charge: one that names the vendor first (as the server does)
  const _refuseRecordedPayment = (sub, acc, amount, onDate) => {
    const day = Date.parse(onDate);
    const names = [sub && sub.name, sub && sub.vendor_name].filter(Boolean).map((n) => n.toLowerCase());
    const named = (t) => names.some((n) => String(t.description || "").toLowerCase().includes(n));
    const same = (FinanceMockState.transactions || []).filter((t) => t.account_id === acc.id && t.direction === "out" && !t.linked_transfer_id && !t.linked_bill_id
      && Math.abs(Number(t.amount) - amount) < 0.01 && Math.abs(Date.parse(t.date) - day) <= 7 * 86400000
      && !(FinanceMockState.subscriptionCharges || []).some((x) => x.linked_transaction_id === t.id)).sort((a, b) => named(b) - named(a))[0];
    if (!same) return;
    const e = new Error("A payment of the same amount is already recorded around this date.");
    e.detail = { code: "possible_duplicate_payment", message: e.message, transaction: { id: same.id, date: same.date, amount: same.amount, currency: acc.currency, description: same.description || "" } };
    throw e;
  };
  const _advanceRenewal = (c) => {
    const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === c.subscription_id);
    if (!sub) return;
    const nxt = _addMonths(c.billing_date, _cycleMonths[sub.billing_cycle || "monthly"] || 1);
    if (nxt > sub.next_renewal_date) sub.next_renewal_date = nxt;
  };

  const FinanceSubscriptionsApi = {
// Subscriptions & Charges (Phase 6)
  async getSubscriptions(params) {
    if (_isMock()) {
      let list = [...(FinanceMockState.subscriptions || [])];
      const now = new Date();
      list = list.map((s) => {
        let noticeDeadline = null;
        let isRenewalImminent = false;
        if (s.next_renewal_date) {
          const renDate = new Date(s.next_renewal_date);
          const noticeDays = s.notice_period_days != null ? s.notice_period_days : 30;
          renDate.setDate(renDate.getDate() - noticeDays);
          noticeDeadline = renDate.toISOString().split("T")[0];
          isRenewalImminent = now >= renDate;
        }
        const acc = _accountOf(s);
        const charges = (FinanceMockState.subscriptionCharges || []).filter((c) => c.subscription_id === s.id);
        return {
          ...s,
          notice_deadline_date: noticeDeadline,
          is_renewal_imminent: isRenewalImminent,
          payment_account_name: acc ? acc.account_name : null,
          book_code: acc ? acc.book_code : "local",
          expected_charges_count: charges.filter((c) => c.status === "expected").length,
          proofs_missing_count: charges.filter((c) => s.proof_expected && c.proof_status === "pending" && c.status !== "skipped").length,
        };
      });
      if (params && params.is_active !== undefined) {
        const act = String(params.is_active) === "true";
        list = list.filter((s) => s.is_active === act);
      }
      if (params && params.vendor_id) {
        list = list.filter((s) => s.vendor_id === parseInt(params.vendor_id, 10));
      }
      return list;
    }
    const q = new URLSearchParams(params || {}).toString();
    return apiRequest("GET", `/api/finance/subscriptions${q ? `?${q}` : ""}`);
  },
  // ---- Subscriptions v2 (X5, D-031)
  async getSubscriptionChargesV2(params = {}) {
    if (_isMock()) {
      let list = [...(FinanceMockState.subscriptionCharges || [])];
      if (params.status) list = list.filter((c) => c.status === params.status);
      if (params.subscription_id) list = list.filter((c) => c.subscription_id === parseInt(params.subscription_id, 10));
      if (params.proofs_missing === true || params.proofs_missing === "true") {
        list = list.filter((c) => c.proof_status === "pending" && c.status !== "skipped" && (FinanceMockState.subscriptions || []).some((s) => s.id === c.subscription_id && s.proof_expected));
      }
      let out = list.map(_chargeView);
      if (params.book && params.book !== "consolidated") out = out.filter((c) => c.book_code === params.book);
      return out.sort((a, b) => b.billing_date.localeCompare(a.billing_date) || b.id - a.id);
    }
    const qs = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""))).toString();
    return apiRequest("GET", `/api/finance/subscriptions/charges${qs ? "?" + qs : ""}`);
  },
  async generateSubscriptionCharges() {
    if (_isMock()) return { created: 0, subscriptions_checked: (FinanceMockState.subscriptions || []).length };
    return apiRequest("POST", "/api/finance/subscriptions/generate-charges");
  },
  async settleSubscriptionCharge(id, payload) {
    if (_isMock()) {
      const c = (FinanceMockState.subscriptionCharges || []).find((x) => x.id === parseInt(id, 10));
      if (!c) throw new Error("Subscription charge not found");
      if (c.status !== "expected") throw new Error(`Only an expected charge can be settled or skipped; this one is ${c.status}.`);
      let actual;
      if (payload.mode === "link_ledger") {
        const tx = (FinanceMockState.transactions || []).find((t) => t.id === Number(payload.ledger_transaction_id));
        if (!tx) throw new Error("Ledger transaction not found");
        if (tx.direction !== "out") throw new Error("Only a payment (money out) can settle a subscription charge");
        if ((FinanceMockState.subscriptionCharges || []).some((x) => x.linked_transaction_id === tx.id)) throw new Error("This payment is already linked to another subscription charge");
        actual = Number(tx.amount);
        c.linked_transaction_id = tx.id;
      } else if (payload.mode === "already_paid_bill") {
        const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === c.subscription_id);
        const accId = payload.bank_account_id || (sub && sub.payment_account_id);
        const acc = (FinanceMockState.accounts || []).find((a) => a.id === Number(accId));
        if (!acc) throw new Error("bank_account_id is required: the subscription has no paying account");
        actual = Number(payload.amount != null ? payload.amount : (c.expected_amount != null ? c.expected_amount : c.amount));
        if (!payload.confirm_duplicate) _refuseRecordedPayment(sub, acc, actual, payload.payment_date || c.billing_date);
        if (acc.visibility !== "partial" && Number(acc.current_balance || 0) < actual) throw new Error(`Account '${acc.account_name}' balance is below the payment.`);
        acc.current_balance = round(Number(acc.current_balance) - actual, 2);
        c.linked_bill_id = Math.max(0, ...(FinanceMockState.bills || []).map((b) => b.id)) + 1;
      } else {
        throw new Error("mode must be link_ledger or already_paid_bill");
      }
      const expected = c.expected_amount != null ? c.expected_amount : c.amount;
      Object.assign(c, { amount: actual, variance_amount: round(actual - expected, 2), variance_reason: payload.variance_reason || null, status: "settled", settled_at: new Date().toISOString() });
      _advanceRenewal(c);
      return _chargeView(c);
    }
    return apiRequest("POST", `/api/finance/subscriptions/charges/${id}/settle`, payload, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/subscriptions/charges/${id}/settle`, payload) : {}));
  },
  // The next renewal paid before it is due: its charge is made and settled together
  async settleNextSubscriptionCharge(subscriptionId, payload) {
    if (_isMock()) {
      const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === parseInt(subscriptionId, 10));
      if (!sub) throw new Error("Subscription not found");
      if (!sub.is_active) throw new Error("This subscription is inactive; it has no next renewal to pay");
      const list = FinanceMockState.subscriptionCharges;
      if (payload.billing_date !== sub.next_renewal_date || list.some((c) => c.subscription_id === sub.id && c.billing_date === payload.billing_date)) {
        throw new Error("That renewal is no longer the next one. Refresh the page.");
      }
      const charge = { id: Math.max(0, ...list.map((c) => c.id)) + 1, subscription_id: sub.id, billing_date: payload.billing_date, amount: Number(sub.amount), expected_amount: Number(sub.amount), currency: sub.currency, attachments: [], status: "expected", proof_status: sub.proof_expected ? "pending" : "unavailable" };
      list.push(charge);
      try {
        return await this.settleSubscriptionCharge(charge.id, payload);
      } catch (err) {
        list.splice(list.indexOf(charge), 1);
        throw err;
      }
    }
    const url = `/api/finance/subscriptions/${subscriptionId}/settle-next`;
    return apiRequest("POST", url, payload, true, (root._intentHeaders ? root._intentHeaders(url, payload) : {}));
  },
  async deleteSubscriptionAttachment(chargeId, attachmentId) {
    if (_isMock()) {
      const c = (FinanceMockState.subscriptionCharges || []).find((x) => x.id === parseInt(chargeId, 10));
      if (!c || !(c.attachments || []).some((a) => a.id === attachmentId)) throw new Error("That file is not on this charge");
      c.attachments = c.attachments.filter((a) => a.id !== attachmentId);
      const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === c.subscription_id);
      if (!c.attachments.length && c.proof_status === "attached") c.proof_status = sub && sub.proof_expected ? "pending" : "unavailable";
      return _chargeView(c);
    }
    return apiRequest("DELETE", `/api/finance/subscriptions/charges/${chargeId}/attachments/${attachmentId}`);
  },
  async skipSubscriptionCharge(id, payload) {
    if (_isMock()) {
      const c = (FinanceMockState.subscriptionCharges || []).find((x) => x.id === parseInt(id, 10));
      if (!c) throw new Error("Subscription charge not found");
      if (c.status !== "expected") throw new Error(`Only an expected charge can be settled or skipped; this one is ${c.status}.`);
      if (!String(payload.reason || "").trim()) throw new Error("A reason is required to skip a charge");
      Object.assign(c, { status: "skipped", skipped_reason: payload.reason.trim() });
      _advanceRenewal(c);
      return _chargeView(c);
    }
    return apiRequest("POST", `/api/finance/subscriptions/charges/${id}/skip`, payload);
  },
  async setSubscriptionChargeProof(id, payload) {
    if (_isMock()) {
      const c = (FinanceMockState.subscriptionCharges || []).find((x) => x.id === parseInt(id, 10));
      if (!c) throw new Error("Subscription charge not found");
      if (payload.proof_status === "unavailable" && !String(payload.proof_note || "").trim()) throw new Error("A reason is required when the proof is unavailable");
      if (payload.proof_status === "attached" && !(c.attachments || []).length) throw new Error("Upload the proof file to mark it attached");
      Object.assign(c, { proof_status: payload.proof_status, proof_note: payload.proof_note || null });
      return _chargeView(c);
    }
    return apiRequest("PATCH", `/api/finance/subscriptions/charges/${id}/proof`, payload);
  },
  async uploadSubscriptionChargeProof(id, file) {
    if (_isMock()) {
      const c = (FinanceMockState.subscriptionCharges || []).find((x) => x.id === parseInt(id, 10));
      if (!c) throw new Error("Subscription charge not found");
      c.attachments = c.attachments || [];
      c.attachments.push({ id: Date.now() + c.attachments.length, uploaded_at: new Date().toISOString(), file_name: (file && file.name) || "proof.pdf", file_size: (file && file.size) || 0, mime_type: (file && file.type) || "application/pdf" });
      Object.assign(c, { proof_status: "attached", proof_note: null });
      return _chargeView(c);
    }
    const formData = new FormData();
    formData.append("file", file);
    return apiRequest("POST", `/api/finance/subscriptions/charges/${id}/proof-file`, formData);
  },
  async getSubscription(id) {
    if (_isMock()) {
      const s = (FinanceMockState.subscriptions || []).find((item) => item.id === parseInt(id, 10));
      if (!s) throw new Error("Subscription not found");
      return s;
    }
    return apiRequest("GET", `/api/finance/subscriptions/${id}`);
  },
  async createSubscription(payload) {
    if (_isMock()) {
      const vendor = (FinanceMockState.vendors || []).find((v) => v.id === parseInt(payload.vendor_id, 10));
      const amount = Number(payload.amount);
      const cycle = payload.billing_cycle || "monthly";
      const monthlyEquiv = cycle === "yearly" ? round(amount / 12, 2) : (cycle === "quarterly" ? round(amount / 3, 2) : amount);
      const newSub = {
        id: (FinanceMockState.subscriptions || []).length + 1,
        vendor_id: parseInt(payload.vendor_id, 10),
        vendor_name: vendor ? vendor.name : "Custom Vendor",
        name: payload.name,
        amount,
        currency: (payload.currency || "USD").toUpperCase(),
        billing_cycle: cycle,
        next_renewal_date: payload.next_renewal_date,
        contract_start_date: payload.contract_start_date || null,
        contract_end_date: payload.contract_end_date || null,
        notice_period_days: payload.notice_period_days !== undefined ? payload.notice_period_days : 30,
        owner: payload.owner || null,
        department: payload.department || null,
        payment_method: payload.payment_method || "card",
        payment_account_id: payload.payment_account_id || null,
        billing_email: payload.billing_email || null,
        proof_source: payload.proof_source || "none",
        proof_expected: payload.proof_expected !== false,
        seats_count: payload.seats_count || null,
        monthly_equivalent_amount: monthlyEquiv,
        auto_generate_bill: Boolean(payload.auto_generate_bill),
        is_active: true,
        charges_count: 0,
        last_charge_date: null,
        last_charge_amount: null,
        created_at: new Date().toISOString(),
      };
      if (!FinanceMockState.subscriptions) FinanceMockState.subscriptions = [];
      FinanceMockState.subscriptions.push(newSub);
      return newSub;
    }
    return apiRequest("POST", "/api/finance/subscriptions", payload);
  },
  async updateSubscription(id, payload) {
    if (_isMock()) {
      const s = (FinanceMockState.subscriptions || []).find((item) => item.id === parseInt(id, 10));
      if (!s) throw new Error("Subscription not found");
      Object.assign(s, payload);
      if (payload.amount !== undefined || payload.billing_cycle !== undefined) {
        const amount = Number(s.amount);
        const cycle = s.billing_cycle || "monthly";
        s.monthly_equivalent_amount = cycle === "yearly" ? round(amount / 12, 2) : (cycle === "quarterly" ? round(amount / 3, 2) : amount);
      }
      return s;
    }
    return apiRequest("PATCH", `/api/finance/subscriptions/${id}`, payload);
  },
  async getSubscriptionAttachmentBlobUrl(attachmentId) {
    if (_isMock()) {
      const blob = new Blob([`%PDF-1.4
% Mock subscription proof ${attachmentId}
%%EOF`], { type: "application/pdf" });
      return URL.createObjectURL(blob);
    }
    const token = typeof TokenStore !== "undefined" ? TokenStore.get() : null;
    const headers = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`${API_BASE_URL}/api/finance/attachments/${attachmentId}/download`, { headers, credentials: "include" });
    if (!res.ok) throw new Error(`Failed to load proof: ${res.statusText}`);
    return URL.createObjectURL(await res.blob());
  },
  async getSubscriptionCharges(subscriptionId) {
    if (_isMock()) {
      let list = [...(FinanceMockState.subscriptionCharges || [])];
      if (subscriptionId) {
        list = list.filter((c) => c.subscription_id === parseInt(subscriptionId, 10));
      }
      return list;
    }
    const url = subscriptionId ? `/api/finance/subscriptions/${subscriptionId}/charges` : "/api/finance/subscriptions";
    return apiRequest("GET", url);
  },
  async logSubscriptionCharge(subscriptionId, data) {
    if (_isMock()) {
      const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === parseInt(subscriptionId, 10));
      const amount = Number(data instanceof FormData ? data.get("amount") : data.amount);
      const billingDate = (data instanceof FormData ? data.get("billing_date") : data.billing_date) || new Date().toISOString().split("T")[0];
      const currency = (data instanceof FormData ? data.get("currency") : data.currency) || (sub ? sub.currency : "USD");
      const note = (data instanceof FormData ? data.get("note") : data.note) || "";
      const field = (name) => (data instanceof FormData ? data.get(name) : data[name]);
      const recordedTxId = Number(field("ledger_transaction_id")) || null; // already in the ledger: nothing more is recorded
      const bankId = recordedTxId ? null : field("bank_account_id");
      const createBill = !recordedTxId && ["true", "1"].includes(String(field("create_bill")));
      const payingAccount = bankId ? (FinanceMockState.accounts || []).find((a) => a.id === parseInt(bankId, 10)) : null;
      if (payingAccount && String(field("confirm_duplicate")) !== "true") {
        if ((FinanceMockState.subscriptionCharges || []).some((c) => sub && c.subscription_id === sub.id && c.status === "settled" && c.linked_transaction_id
          && c.billing_date === billingDate && c.currency === currency && Math.abs(Number(c.amount) - amount) < 0.01)) {
          const e = new Error(`This subscription already has a charge of ${amount.toFixed(2)} ${currency} for ${billingDate}. Record another payment only if it was charged twice.`);
          e.detail = { code: "charge_already_logged", message: e.message };
          throw e;
        }
        _refuseRecordedPayment(sub, payingAccount, amount, billingDate);
      }
      const varianceReason = (data instanceof FormData ? data.get("variance_reason") : data.variance_reason) || null;

      const baseRate = sub ? Number(sub.amount || 0) : amount;
      const varianceAmount = round(amount - baseRate, 2);

      let linkedBillId = null;
      if (createBill) {
        linkedBillId = (FinanceMockState.bills || []).length + 1;
        const newBill = {
          id: linkedBillId,
          vendor_id: sub ? sub.vendor_id : 1,
          vendor_name: sub ? sub.vendor_name : "Vendor",
          bill_number: `SUB-${sub ? sub.id : 1}${sub && sub.name ? "-" + String(sub.name).trim().replace(/\s+/g, "_") : ""}-${billingDate.replace(/-/g, "")}`,
          category: "SaaS",
          tax_status: String(currency || "").toUpperCase() !== "EGP" ? null : ((FinanceMockState.vendors || []).find((v) => sub && v.id === sub.vendor_id) || {}).default_tax_status || null,
          department: sub ? sub.department || "Operations" : "Operations",
          legal_entity: "Voyance Health Inc",
          issue_date: billingDate,
          due_date: billingDate,
          status: bankId ? "paid" : "approved",
          approval_status: "auto",
          currency,
          subtotal: amount,
          tax_amount: 0.0,
          total: amount,
          amount_paid: bankId ? amount : 0.0,
          notes: `Recurring charge for subscription: ${sub ? sub.name : "Subscription"}`,
          created_at: new Date().toISOString(),
          created_by: "system",
          lines: [{ id: 1, bill_id: linkedBillId, description: `Subscription: ${sub ? sub.name : ""}`, quantity: 1, unit_price: amount, line_total: amount }],
        };
        if (!FinanceMockState.bills) FinanceMockState.bills = [];
        FinanceMockState.bills.unshift(newBill);
      }

      const attachments = [];
      if (data instanceof FormData && data.get("file")) {
        const fileObj = data.get("file");
        if (fileObj && fileObj.name) {
          attachments.push({
            id: Date.now(),
            file_name: fileObj.name,
            file_size: fileObj.size || 1024,
            mime_type: fileObj.type || "application/pdf",
            storage_ref: "/mock-storage/" + fileObj.name,
            uploaded_at: new Date().toISOString(),
          });
        }
      }

      const newCharge = {
        id: (FinanceMockState.subscriptionCharges || []).length + 1,
        subscription_id: parseInt(subscriptionId, 10),
        subscription_name: sub ? sub.name : "Subscription",
        vendor_name: sub ? sub.vendor_name : "Vendor",
        billing_date: billingDate,
        amount,
        currency,
        create_bill: Boolean(linkedBillId),
        linked_transaction_id: recordedTxId || (bankId ? Date.now() : null),
        linked_bill_id: linkedBillId,
        variance_amount: varianceAmount,
        variance_reason: varianceReason,
        note,
        created_at: new Date().toISOString(),
        attachments,
      };

      if (!FinanceMockState.subscriptionCharges) FinanceMockState.subscriptionCharges = [];
      const expectedId = Number(field("expected_charge_id")) || null;
      const expected = String(field("settle_expected")) === "false" ? null : FinanceMockState.subscriptionCharges.find((c) => c.status === "expected" && c.subscription_id === newCharge.subscription_id
        && (expectedId ? c.id === expectedId : c.billing_date === billingDate));
      const proof = attachments.length ? "attached" : "pending";
      if (expected) {
        // the expected charge keeps its own billing date, so its cycle is not generated again
        Object.assign(expected, newCharge, { id: expected.id, billing_date: expected.billing_date, status: "settled", proof_status: proof });
        _advanceRenewal(expected);
      } else {
        Object.assign(newCharge, { status: "settled", proof_status: proof });
        FinanceMockState.subscriptionCharges.unshift(newCharge);
      }

      if (sub) {
        sub.charges_count = (sub.charges_count || 0) + 1;
        sub.last_charge_date = billingDate;
        sub.last_charge_amount = amount;
      }

      if (bankId) {
        const bank = (FinanceMockState.accounts || []).find((a) => a.id === parseInt(bankId, 10));
        if (bank) bank.current_balance = round(bank.current_balance - amount, 2);
      }

      return expected || newCharge;
    }

    if (data instanceof FormData) {
      let res;
      try {
        res = await fetch(`${API_BASE_URL}/api/finance/subscriptions/${subscriptionId}/charges`, {
          method: "POST",
          body: data,
          credentials: "include",
        });
      } catch (networkErr) {
        throw new Error("Network error - is the backend server running?");
      }
      if (res.status === 401) {
        if (typeof forceSessionExpiredLogout === "function") forceSessionExpiredLogout();
        throw new Error("Session expired. Please sign in again.");
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        const e = new Error((err.detail && err.detail.message) || (typeof err.detail === "string" && err.detail) || `Request failed with status ${res.status}`);
        if (err.detail && typeof err.detail === "object") e.detail = err.detail;
        throw e;
      }
      return res.json();
    }
    return apiRequest("POST", `/api/finance/subscriptions/${subscriptionId}/charges`, data);
  },

  // ==========================================
  };

  root.FinanceSubscriptionsApi = FinanceSubscriptionsApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceSubscriptionsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceSubscriptionsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/statements-api.js
 * Finance API - Bank Statements & Reconciliation domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.statementImports) {
    FinanceMockState.statementImports = [
    {
      id: 1,
      account_id: 1,
      account_name: "Voyance Operating USD",
      period_month: "2026-09",
      file_type: "csv",
      status: "needs_review",
      uploaded_file_ref: "uploads/finance_attachments/stmt_sept_sample.csv",
      total_lines_count: 3,
      matched_lines_count: 1,
      reconciled_at: null,
      reconciled_by: null,
      created_at: "2026-09-10T10:00:00",
      created_by: "admin@hrflow.test",
      attachments: [{ id: 1, file_name: "chase_sept_statement.csv", file_size: 4210, storage_ref: "uploads/..." }]
    }
  ];
  }

  if (!FinanceMockState.statementLines) {
    FinanceMockState.statementLines = [
    {
      id: 1,
      import_id: 1,
      raw_date: "2026-09-02",
      raw_amount: 4200.0,
      direction: "out",
      raw_description: "AMAZON WEB SERVICES AWS.AMAZON.CO WA",
      raw_reference: "AWS-BILL-01",
      status: "matched",
      notes: "Auto-matched with Bill BILL-2026-001 payment",
      matched_transaction_id: 1,
      matched_cheque_id: null,
      suggested_matches: []
    },
    {
      id: 2,
      import_id: 1,
      raw_date: "2026-09-08",
      raw_amount: 12500.0,
      direction: "in",
      raw_description: "INWARD WIRE APEX HEALTH PARTNERS",
      raw_reference: "WIRE-INV-001",
      status: "unmatched",
      notes: "",
      matched_transaction_id: null,
      matched_cheque_id: null,
      suggested_matches: [
        {
          transaction_id: 101,
          cheque_id: null,
          match_type: "exact_transaction",
          score: 0.95,
          date: "2026-09-08",
          amount: 12500.0,
          direction: "in",
          description: "Customer Invoice Settlement INV-2026-001",
          reference: "INV-2026-001",
          reason: "Exact amount match, date proximity"
        }
      ]
    },
    {
      id: 3,
      import_id: 1,
      raw_date: "2026-09-15",
      raw_amount: 15.0,
      direction: "out",
      raw_description: "MONTHLY SERVICE FEE CHASE BANK",
      raw_reference: "FEE-0926",
      status: "unmatched",
      notes: "",
      matched_transaction_id: null,
      matched_cheque_id: null,
      suggested_matches: []
    }
  ];
  }

  if (!FinanceMockState.reconciliationRules) {
    FinanceMockState.reconciliationRules = [
    {
      id: 1,
      name: "Auto-Categorize Cloud Services",
      description: "Suggest Hosting category for Amazon Web Services",
      priority: 10,
      is_active: true,
      mode: "suggestion",
      account_id: null,
      description_pattern: "AMAZON|AWS",
      direction: "out",
      min_amount: null,
      max_amount: null,
      counterparty: "Amazon",
      action: "suggest_category",
      target_category: "Hosting Cloud Infrastructure",
      target_vendor_id: 1,
      payment_method: "card",
      audit_reason: null,
      creator: "admin@hrflow.test",
      approved_by: null,
      is_approved: false,
      last_used_at: "2026-09-02T10:00:00",
      times_applied: 4,
      created_at: "2026-08-01T10:00:00",
      updated_at: "2026-08-01T10:00:00"
    },
    {
      id: 2,
      name: "Bank Monthly Maintenance Fees",
      description: "Auto-ignore routine monthly checking account service charges",
      priority: 5,
      is_active: true,
      mode: "auto_apply",
      account_id: null,
      description_pattern: "SERVICE FEE|MAINTENANCE",
      direction: "out",
      min_amount: 1.0,
      max_amount: 50.0,
      counterparty: "Chase",
      action: "auto_ignore",
      target_category: "Bank Charges",
      target_vendor_id: null,
      payment_method: "bank_transfer",
      audit_reason: "Standard recurring bank maintenance charge covered by corporate policy",
      creator: "admin@hrflow.test",
      approved_by: "controller@voyancehealth.com",
      is_approved: true,
      last_used_at: "2026-09-01T09:00:00",
      times_applied: 2,
      created_at: "2026-08-10T10:00:00",
      updated_at: "2026-08-10T10:00:00"
    }
  ];
  }

  const FinanceStatementsApi = {
// Bank Statement Imports & Reconciliation (Phase 7)
  // ==========================================
  async previewStatement(accountId, formData) {
    if (_isMock()) {
      const periodMonth = (formData.get ? formData.get("period_month") : null) || "2026-09";
      const fileObj = formData.get ? formData.get("file") : null;
      const fileName = fileObj && fileObj.name ? fileObj.name : "statement.csv";
      const ext = fileName.split(".").pop().toLowerCase();
      const detectedFormat = ext === "pdf" ? "pdf" : "csv";

      const openBal = formData.get && formData.get("opening_balance") ? parseFloat(formData.get("opening_balance")) : 5000.0;
      const closeBal = formData.get && formData.get("closing_balance") ? parseFloat(formData.get("closing_balance")) : 6700.0;

      // Mock file fingerprint
      const fileFp = `sha256-mock-${fileName}-${fileObj ? fileObj.size : 1024}`;
      const existing = (FinanceMockState.statementImports || []).find(
        (i) => i.account_id === parseInt(accountId, 10) && i.file_fingerprint === fileFp
      );

      const rows = [
        {
          row_index: 2,
          raw_date: `${periodMonth}-02`,
          raw_amount: 500.0,
          direction: "out",
          raw_description: "AWS CLOUD INFRASTRUCTURE INVOICE",
          raw_reference: "REF-001",
          line_fingerprint: "fp-line-1",
          is_duplicate: false,
          is_valid: true,
          error_message: null,
        },
        {
          row_index: 3,
          raw_date: `${periodMonth}-08`,
          raw_amount: 2200.0,
          direction: "in",
          raw_description: "HEALTHCARE SERVICES WIRE INWARD",
          raw_reference: "REF-002",
          line_fingerprint: "fp-line-2",
          is_duplicate: false,
          is_valid: true,
          error_message: null,
        },
      ];

      const totalDebit = 500.0;
      const totalCredit = 2200.0;
      const calculatedNet = round(totalCredit - totalDebit, 2); // +1700
      const expectedClosing = openBal !== null ? round(openBal + calculatedNet, 2) : null;
      const delta = closeBal !== null && expectedClosing !== null ? round(closeBal - expectedClosing, 2) : 0.0;
      const matches = Math.abs(delta) < 0.01;

      return {
        file_fingerprint: fileFp,
        duplicate_file_detected: Boolean(existing),
        duplicate_import_id: existing ? existing.id : null,
        detected_format: detectedFormat,
        detected_headers: ["Date", "Description", "Debit", "Credit", "Reference"],
        suggested_mapping: {
          date_col: "Date",
          description_col: "Description",
          debit_col: "Debit",
          credit_col: "Credit",
          amount_col: null,
          reference_col: "Reference",
        },
        preview_rows: rows,
        validation_summary: {
          total_rows: 2,
          valid_count: 2,
          error_count: 0,
          warning_count: 0,
          duplicate_lines_count: 0,
          opening_balance: openBal,
          closing_balance: closeBal,
          total_debit: totalDebit,
          total_credit: totalCredit,
          calculated_net: calculatedNet,
          expected_closing_balance: expectedClosing,
          balance_delta: delta,
          balance_matches: matches,
        },
        errors: [],
        is_review_required: detectedFormat === "pdf",
      };
    }

    let res;
    try {
      res = await fetch(`${API_BASE_URL}/api/finance/accounts/${accountId}/statements/preview`, {
        method: "POST",
        body: formData,
        credentials: "include",
      });
    } catch (networkErr) {
      throw new Error("Network error - is the backend server running?");
    }
    if (res.status === 401) {
      if (typeof forceSessionExpiredLogout === "function") forceSessionExpiredLogout();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Preview failed with status ${res.status}`);
    }
    return res.json();
  },

  async getStatementTemplates(accountId) {
    if (_isMock()) {
      let list = [...(FinanceMockState.statementTemplates || [])];
      if (accountId) {
        list = list.filter((t) => !t.account_id || t.account_id === parseInt(accountId, 10));
      }
      return list;
    }
    const q = account_id ? `?account_id=${accountId}` : "";
    return apiRequest("GET", `/api/finance/statements/templates${q}`);
  },

  async saveStatementTemplate(payload) {
    if (_isMock()) {
      if (!FinanceMockState.statementTemplates) FinanceMockState.statementTemplates = [];
      const newTmpl = {
        id: FinanceMockState.statementTemplates.length + 1,
        ...payload,
        created_at: new Date().toISOString(),
      };
      FinanceMockState.statementTemplates.push(newTmpl);
      return newTmpl;
    }
    return apiRequest("POST", "/api/finance/statements/templates", payload);
  },

  async deleteStatementTemplate(templateId) {
    if (_isMock()) {
      FinanceMockState.statementTemplates = (FinanceMockState.statementTemplates || []).filter(
        (t) => t.id !== parseInt(templateId, 10)
      );
      return { status: "deleted" };
    }
    return apiRequest("DELETE", `/api/finance/statements/templates/${templateId}`);
  },

  async discardStatement(statementId) {
    if (_isMock()) {
      FinanceMockState.statementImports = (FinanceMockState.statementImports || []).filter(
        (i) => i.id !== parseInt(statementId, 10)
      );
      FinanceMockState.statementLines = (FinanceMockState.statementLines || []).filter(
        (l) => l.import_id !== parseInt(statementId, 10)
      );
      return { status: "discarded", id: statementId };
    }
    return apiRequest("DELETE", `/api/finance/statements/${statementId}`);
  },
  async listAccountStatements(accountId, periodMonth) {
    if (_isMock()) {
      let list = [...(FinanceMockState.statementImports || [])];
      if (accountId) list = list.filter((i) => i.account_id === parseInt(accountId, 10));
      if (periodMonth) list = list.filter((i) => i.period_month === periodMonth);
      return list;
    }
    const params = [];
    if (periodMonth) params.push(`period_month=${encodeURIComponent(periodMonth)}`);
    const qs = params.length ? `?${params.join("&")}` : "";
    return apiRequest("GET", `/api/finance/accounts/${accountId}/statements${qs}`);
  },

  async uploadStatement(accountId, formData) {
    if (_isMock()) {
      const periodMonth = formData.get ? formData.get("period_month") : "2026-09";
      const fileObj = formData.get ? formData.get("file") : null;
      const fileName = fileObj && fileObj.name ? fileObj.name : "statement.csv";
      const ext = fileName.split(".").pop().toLowerCase();
      const fileType = ext === "pdf" ? "pdf" : "csv";

      const acc = (FinanceMockState.accounts || []).find((a) => a.id === parseInt(accountId, 10));
      const newImport = {
        id: (FinanceMockState.statementImports || []).length + 1,
        account_id: parseInt(accountId, 10),
        account_name: acc ? acc.account_name : "Bank Account",
        period_month: periodMonth,
        file_type: fileType,
        status: "needs_review",
        uploaded_file_ref: `uploads/finance_attachments/${fileName}`,
        total_lines_count: 2,
        matched_lines_count: 0,
        reconciled_at: null,
        reconciled_by: null,
        created_at: new Date().toISOString(),
        created_by: "admin@hrflow.test",
        attachments: [{ id: Date.now(), file_name: fileName, file_size: 2048, storage_ref: `uploads/${fileName}` }]
      };

      if (!FinanceMockState.statementImports) FinanceMockState.statementImports = [];
      FinanceMockState.statementImports.unshift(newImport);

      // Create mock lines for the uploaded statement
      const newLines = [
        {
          id: (FinanceMockState.statementLines || []).length + 1,
          import_id: newImport.id,
          raw_date: `${periodMonth}-05`,
          raw_amount: 1500.0,
          direction: "out",
          raw_description: "DIRECT DISBURSEMENT WIRE",
          raw_reference: "WIRE-990",
          status: "unmatched",
          notes: "",
          matched_transaction_id: null,
          matched_cheque_id: null,
          suggested_matches: []
        },
        {
          id: (FinanceMockState.statementLines || []).length + 2,
          import_id: newImport.id,
          raw_date: `${periodMonth}-10`,
          raw_amount: 3200.0,
          direction: "in",
          raw_description: "CLIENT SETTLEMENT DIRECT DEPOSIT",
          raw_reference: "DEP-112",
          status: "unmatched",
          notes: "",
          matched_transaction_id: null,
          matched_cheque_id: null,
          suggested_matches: []
        }
      ];
      if (!FinanceMockState.statementLines) FinanceMockState.statementLines = [];
      FinanceMockState.statementLines.push(...newLines);

      return newImport;
    }

    let res;
    try {
      res = await fetch(`${API_BASE_URL}/api/finance/accounts/${accountId}/statements`, {
        method: "POST",
        body: formData,
        credentials: "include",
      });
    } catch (networkErr) {
      throw new Error("Network error - is the backend server running?");
    }
    if (res.status === 401) {
      if (typeof forceSessionExpiredLogout === "function") forceSessionExpiredLogout();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `Upload failed with status ${res.status}`);
    }
    return res.json();
  },

  async getStatement(statementId) {
    if (_isMock()) {
      const imp = (FinanceMockState.statementImports || []).find((i) => i.id === parseInt(statementId, 10));
      if (!imp) throw new Error("Statement import not found");
      return imp;
    }
    return apiRequest("GET", `/api/finance/statements/${statementId}`);
  },

  async getStatementLines(statementId) {
    if (_isMock()) {
      return (FinanceMockState.statementLines || []).filter((l) => l.import_id === parseInt(statementId, 10));
    }
    return apiRequest("GET", `/api/finance/statements/${statementId}/lines`);
  },

  async getStatementSummary(statementId) {
    if (_isMock()) {
      const imp = (FinanceMockState.statementImports || []).find((i) => i.id === parseInt(statementId, 10));
      const allLines = (FinanceMockState.statementLines || []).filter((l) => l.import_id === parseInt(statementId, 10));
      const activeLines = allLines.filter((l) => l.status !== "split");
      const resolvedLines = activeLines.filter((l) => ["matched", "created", "ignored"].includes(l.status));
      const unmatchedLines = activeLines.filter((l) => l.status === "unmatched");

      const resolvedAmount = resolvedLines.reduce((s, l) => s + (l.raw_amount || 0), 0);
      const unresolvedAmount = unmatchedLines.reduce((s, l) => s + (l.raw_amount || 0), 0);

      const acc = (FinanceMockState.accounts || []).find((a) => a.id === (imp ? imp.account_id : null));
      const bookBalance = acc ? acc.current_balance : 0;
      const diff = imp && imp.closing_balance !== undefined ? imp.closing_balance - bookBalance : null;

      return {
        statement_id: parseInt(statementId, 10),
        account_id: imp ? imp.account_id : 1,
        account_name: imp ? imp.account_name || "Primary Checking" : "Primary Checking",
        currency: acc ? acc.currency || "USD" : "USD",
        period_month: imp ? imp.period_month : "2026-09",
        statement_opening_balance: imp ? imp.opening_balance : 10000.0,
        statement_closing_balance: imp ? imp.closing_balance : 10350.0,
        book_balance: bookBalance,
        difference: diff,
        total_lines_count: activeLines.length,
        resolved_lines_count: resolvedLines.length,
        unmatched_lines_count: unmatchedLines.length,
        resolved_amount: resolvedAmount,
        unresolved_amount: unresolvedAmount,
        status: imp ? imp.status : "needs_review",
      };
    }
    return apiRequest("GET", `/api/finance/statements/${statementId}/summary`);
  },

  async resolveStatementLine(statementId, lineId, payload) {
    if (_isMock()) {
      const line = (FinanceMockState.statementLines || []).find((l) => l.id === parseInt(lineId, 10));
      if (!line) throw new Error("Statement line not found");

      if (payload.action === "match") {
        if (payload.matched_transaction_id) {
          const already = (FinanceMockState.statementLines || []).find(
            (l) => l.id !== line.id && l.matched_transaction_id === payload.matched_transaction_id && ["matched", "created"].includes(l.status)
          );
          if (already) throw new Error(`Ledger Transaction #${payload.matched_transaction_id} is already matched to line #${already.id}`);
        }
        line.status = "matched";
        line.matched_transaction_id = payload.matched_transaction_id || null;
        line.matched_cheque_id = payload.matched_cheque_id || null;
        if (payload.matched_cheque_id) {
          const chq = (FinanceMockState.cheques || []).find((c) => c.id === parseInt(payload.matched_cheque_id, 10));
          if (chq) {
            chq.status = "cleared";
            chq.clear_date = line.raw_date;
          }
        }
      } else if (payload.action === "create") {
        line.status = "created";
        line.matched_transaction_id = Date.now();
      } else if (payload.action === "ignore") {
        if (!payload.notes || !payload.notes.trim()) {
          throw new Error("A documented reason is mandatory to ignore a statement line.");
        }
        line.status = "ignored";
        line.notes = payload.notes.trim();
      } else if (payload.action === "split") {
        if (!payload.splits || payload.splits.length < 2) {
          throw new Error("Split action requires at least two split portions.");
        }
        const totalSplit = payload.splits.reduce((s, p) => s + (p.amount || 0), 0);
        if (Math.abs(totalSplit - line.raw_amount) > 0.01) {
          throw new Error(`Split portions total (${totalSplit}) must equal line amount (${line.raw_amount}) within currency precision.`);
        }
        line.status = "split";
        line.child_lines = payload.splits.map((p, idx) => ({
          id: Date.now() + idx,
          import_id: line.import_id,
          parent_line_id: line.id,
          raw_date: line.raw_date,
          raw_amount: p.amount,
          direction: line.direction,
          raw_description: p.description || `${line.raw_description} (Split ${idx + 1})`,
          raw_reference: p.reference || line.raw_reference,
          status: "matched",
          notes: `Split ${idx + 1} from line #${line.id}`,
        }));
        (FinanceMockState.statementLines || []).push(...line.child_lines);
      }
      if (payload.notes && payload.action !== "ignore") line.notes = payload.notes;

      // Update import matched count
      const imp = (FinanceMockState.statementImports || []).find((i) => i.id === parseInt(statementId, 10));
      if (imp) {
        const resolvedCount = (FinanceMockState.statementLines || []).filter(
          (l) => l.import_id === imp.id && ["matched", "created", "ignored", "split"].includes(l.status)
        ).length;
        imp.matched_lines_count = resolvedCount;
      }
      return line;
    }
    return apiRequest("POST", `/api/finance/statements/${statementId}/lines/${lineId}/resolve`, payload);
  },

  async reconcileStatement(statementId) {
    if (_isMock()) {
      const imp = (FinanceMockState.statementImports || []).find((i) => i.id === parseInt(statementId, 10));
      if (!imp) throw new Error("Statement import not found");
      imp.status = "reconciled";
      imp.reconciled_at = new Date().toISOString();
      imp.reconciled_by = "admin@hrflow.test";
      return imp;
    }
    return apiRequest("POST", `/api/finance/statements/${statementId}/reconcile`);
  },

  async closeStatementPeriod(statementId, payload = {}) {
    if (_isMock()) {
      const imp = (FinanceMockState.statementImports || []).find((i) => i.id === parseInt(statementId, 10));
      if (!imp) throw new Error("Statement import not found");
      const acc = (FinanceMockState.accounts || []).find((a) => a.id === imp.account_id);
      const bookBalance = acc ? acc.current_balance : 0;
      const diff = Math.round(((imp.closing_balance || 0) - bookBalance) * 100) / 100;
      const allLines = (FinanceMockState.statementLines || []).filter((l) => l.import_id === parseInt(statementId, 10));
      const unresolved = allLines.filter((l) => l.status === "unmatched");

      if ((Math.abs(diff) > 0.01 || unresolved.length > 0) && (!payload.is_exception_override || !payload.exception_override_reason?.trim())) {
        throw new Error(`Cannot close period: balance difference ($${diff.toFixed(2)}) is non-zero or ${unresolved.length} line(s) remain unresolved. A documented exception override reason is required.`);
      }

      imp.status = "closed";
      imp.closed_at = new Date().toISOString();
      imp.closed_by = "admin@hrflow.test";
      imp.closing_notes = payload.closing_notes || "";
      imp.is_exception_override = !!payload.is_exception_override;
      imp.exception_override_reason = payload.exception_override_reason || null;
      return imp;
    }
    return apiRequest("POST", `/api/finance/statements/${statementId}/close`, payload);
  },

  async reopenStatementPeriod(statementId, payload = {}) {
    if (_isMock()) {
      const imp = (FinanceMockState.statementImports || []).find((i) => i.id === parseInt(statementId, 10));
      if (!imp) throw new Error("Statement import not found");
      if (!payload.reopen_reason?.trim()) {
        throw new Error("A documented reason is mandatory to reopen a closed reconciliation period.");
      }
      imp.status = "reopened";
      imp.reopened_at = new Date().toISOString();
      imp.reopened_by = "admin@hrflow.test";
      imp.reopen_reason = payload.reopen_reason.trim();
      return imp;
    }
    return apiRequest("POST", `/api/finance/statements/${statementId}/reopen`, payload);
  },

  async getStatementCompletionReport(statementId) {
    if (_isMock()) {
      const imp = (FinanceMockState.statementImports || []).find((i) => i.id === parseInt(statementId, 10)) || {};
      const acc = (FinanceMockState.accounts || []).find((a) => a.id === imp.account_id);
      const bookBalance = acc ? acc.current_balance : 0;
      const closing = imp.closing_balance || 0;
      const diff = Math.round((closing - bookBalance) * 100) / 100;
      const allLines = (FinanceMockState.statementLines || []).filter((l) => l.import_id === parseInt(statementId, 10));
      const matched = allLines.filter((l) => l.status === "matched");
      const created = allLines.filter((l) => l.status === "created");
      const ignored = allLines.filter((l) => l.status === "ignored");

      return {
        statement_id: parseInt(statementId, 10),
        account_id: imp.account_id || 1,
        account_name: imp.account_name || "Primary Checking",
        period_month: imp.period_month || "2026-09",
        currency: acc ? acc.currency || "USD" : "USD",
        status: imp.status || "closed",
        opening_balance: imp.opening_balance || 0,
        closing_balance: closing,
        book_balance: bookBalance,
        balance_difference: diff,
        is_balanced: Math.abs(diff) <= 0.01,
        total_lines_count: allLines.filter((l) => l.status !== "split").length,
        matched_lines_count: matched.length,
        matched_lines_amount: matched.reduce((s, l) => s + (l.raw_amount || 0), 0),
        created_entries_count: created.length,
        created_entries_amount: created.reduce((s, l) => s + (l.raw_amount || 0), 0),
        ignored_lines_count: ignored.length,
        ignored_lines_amount: ignored.reduce((s, l) => s + (l.raw_amount || 0), 0),
        ignored_lines_details: ignored.map((l) => ({
          line_id: l.id,
          date: l.raw_date,
          amount: l.raw_amount,
          description: l.raw_description,
          audit_reason: l.notes || "",
        })),
        split_lines_count: allLines.filter((l) => l.status === "split").length,
        uncleared_ledger_transactions_count: 0,
        uncleared_ledger_transactions_amount: 0.0,
        uncleared_cheques_count: 0,
        uncleared_cheques_amount: 0.0,
        closed_at: imp.closed_at || null,
        closed_by: imp.closed_by || null,
        reopened_at: imp.reopened_at || null,
        reopened_by: imp.reopened_by || null,
        reopen_reason: imp.reopen_reason || null,
        is_exception_override: !!imp.is_exception_override,
        exception_override_reason: imp.exception_override_reason || null,
        closing_notes: imp.closing_notes || null,
        generated_at: new Date().toISOString(),
      };
    }
    return apiRequest("GET", `/api/finance/statements/${statementId}/completion-report`);
  },

  // ==========================================
  // Story 6.3: Reconciliation Rules
  // ==========================================
  async getReconciliationRules(params = {}) {
    if (_isMock()) {
      let rules = [...(FinanceMockState.reconciliationRules || [])];
      if (params.is_active !== undefined && params.is_active !== null) {
        const act = String(params.is_active) === "true";
        rules = rules.filter((r) => r.is_active === act);
      }
      if (params.account_id) {
        rules = rules.filter((r) => !r.account_id || r.account_id === parseInt(params.account_id, 10));
      }
      if (params.mode) {
        rules = rules.filter((r) => r.mode === params.mode);
      }
      return rules.sort((a, b) => a.priority - b.priority || a.id - b.id);
    }
    const q = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/rules${q ? `?${q}` : ""}`);
  },

  async createReconciliationRule(payload) {
    if (_isMock()) {
      const newRule = {
        id: Date.now(),
        name: payload.name,
        description: payload.description || "",
        priority: parseInt(payload.priority || 10, 10),
        is_active: payload.is_active !== false,
        mode: payload.mode || "suggestion",
        account_id: payload.account_id || null,
        description_pattern: payload.description_pattern || null,
        direction: payload.direction || null,
        min_amount: payload.min_amount ? parseFloat(payload.min_amount) : null,
        max_amount: payload.max_amount ? parseFloat(payload.max_amount) : null,
        counterparty: payload.counterparty || null,
        action: payload.action || "suggest_category",
        target_category: payload.target_category || null,
        target_vendor_id: payload.target_vendor_id || null,
        payment_method: payload.payment_method || "bank_transfer",
        audit_reason: payload.audit_reason || null,
        creator: "admin@hrflow.test",
        approved_by: payload.is_approved ? "controller@voyancehealth.com" : null,
        is_approved: Boolean(payload.is_approved),
        last_used_at: null,
        times_applied: 0,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      (FinanceMockState.reconciliationRules = FinanceMockState.reconciliationRules || []).push(newRule);
      return newRule;
    }
    return apiRequest("POST", "/api/finance/rules", payload);
  },

  async updateReconciliationRule(ruleId, payload) {
    if (_isMock()) {
      const rule = (FinanceMockState.reconciliationRules || []).find((r) => r.id === parseInt(ruleId, 10));
      if (!rule) throw new Error("Reconciliation rule not found");
      Object.assign(rule, payload, { updated_at: new Date().toISOString() });
      return rule;
    }
    return apiRequest("PUT", `/api/finance/rules/${ruleId}`, payload);
  },

  async deleteReconciliationRule(ruleId) {
    if (_isMock()) {
      const idx = (FinanceMockState.reconciliationRules || []).findIndex((r) => r.id === parseInt(ruleId, 10));
      if (idx >= 0) FinanceMockState.reconciliationRules.splice(idx, 1);
      return { status: "success", message: `Rule #${ruleId} deleted` };
    }
    return apiRequest("DELETE", `/api/finance/rules/${ruleId}`);
  },

  async previewReconciliationRule(payload) {
    if (_isMock()) {
      const ruleCandidate = payload.rule;
      const unmatchedLines = (FinanceMockState.statementLines || []).filter((l) => l.status === "unmatched");
      const matched = unmatchedLines.filter((l) => {
        if (ruleCandidate.direction && l.direction !== ruleCandidate.direction) return false;
        if (ruleCandidate.min_amount && l.raw_amount < ruleCandidate.min_amount) return false;
        if (ruleCandidate.max_amount && l.raw_amount > ruleCandidate.max_amount) return false;
        if (ruleCandidate.description_pattern) {
          const pat = new RegExp(ruleCandidate.description_pattern, "i");
          if (!pat.test(l.raw_description || "") && !pat.test(l.raw_reference || "")) return false;
        }
        return true;
      });

      const conflicts = [];
      const activeRules = (FinanceMockState.reconciliationRules || []).filter((r) => r.is_active);
      matched.forEach((m) => {
        activeRules.forEach((ar) => {
          if (ar.id === ruleCandidate.id) return;
          const pat = new RegExp(ar.description_pattern || ".*", "i");
          if (pat.test(m.raw_description || "") || pat.test(m.raw_reference || "")) {
            conflicts.push({
              winning_rule_id: ruleCandidate.priority <= ar.priority ? 0 : ar.id,
              winning_rule_name: ruleCandidate.priority <= ar.priority ? ruleCandidate.name : ar.name,
              conflicting_rule_id: ruleCandidate.priority <= ar.priority ? ar.id : 0,
              conflicting_rule_name: ruleCandidate.priority <= ar.priority ? ar.name : ruleCandidate.name,
              line_id: m.id,
              conflict_reason: `Both rules match statement line #${m.id}. Higher priority (${Math.min(ruleCandidate.priority, ar.priority)}) wins.`,
            });
          }
        });
      });

      return {
        matched_lines_count: matched.length,
        sample_matched_lines: matched.slice(0, 5),
        conflicts: conflicts,
        mode: ruleCandidate.mode || "suggestion",
        is_approved: Boolean(ruleCandidate.is_approved),
        summary: `Matches ${matched.length} unmatched line(s) with ${conflicts.length} conflict(s) detected.`,
      };
    }
    return apiRequest("POST", "/api/finance/rules/preview", payload);
  },

  async applyRulesToStatement(statementId, dryRun = false) {
    if (_isMock()) {
      const activeRules = (FinanceMockState.reconciliationRules || []).filter((r) => r.is_active);
      const lines = (FinanceMockState.statementLines || []).filter(
        (l) => l.import_id === parseInt(statementId, 10) && l.status === "unmatched"
      );

      let suggestionsCount = 0;
      let autoAppliedCount = 0;
      const updatedLines = [];

      lines.forEach((line) => {
        for (const rule of activeRules) {
          if (rule.direction && line.direction !== rule.direction) continue;
          if (rule.min_amount && line.raw_amount < rule.min_amount) continue;
          if (rule.max_amount && line.raw_amount > rule.max_amount) continue;
          if (rule.description_pattern) {
            const pat = new RegExp(rule.description_pattern, "i");
            if (!pat.test(line.raw_description || "") && !pat.test(line.raw_reference || "")) continue;
          }

          // Matched winning rule
          if (dryRun) break;

          if (rule.mode === "suggestion") {
            line.notes = `[Rule: ${rule.name}] Suggests: ${rule.action} (${rule.target_category || ''})`;
            line.applied_rule_id = rule.id;
            line.is_auto_applied = false;
            suggestionsCount++;
            updatedLines.push(line);
          } else if (rule.mode === "auto_apply" && rule.is_approved) {
            if (rule.action === "auto_ignore") {
              line.status = "ignored";
              line.notes = rule.audit_reason || `Auto-ignored by rule ${rule.name}`;
              line.applied_rule_id = rule.id;
              line.is_auto_applied = true;
              autoAppliedCount++;
              updatedLines.push(line);
            } else if (rule.action === "auto_create") {
              line.status = "created";
              line.matched_transaction_id = Date.now();
              line.applied_rule_id = rule.id;
              line.is_auto_applied = true;
              autoAppliedCount++;
              updatedLines.push(line);
            }
            rule.times_applied = (rule.times_applied || 0) + 1;
            rule.last_used_at = new Date().toISOString();
          }
          break;
        }
      });

      return {
        statement_id: parseInt(statementId, 10),
        evaluated_lines_count: lines.length,
        suggestions_count: suggestionsCount,
        auto_applied_count: autoAppliedCount,
        conflicts: [],
        updated_lines: updatedLines,
      };
    }
    return apiRequest("POST", `/api/finance/statements/${statementId}/apply-rules?dry_run=${dryRun ? "true" : "false"}`);
  },

  async revertRule(ruleId) {
    if (_isMock()) {
      const id = parseInt(ruleId, 10);
      const lines = (FinanceMockState.statementLines || []).filter(
        (l) => l.applied_rule_id === id && l.is_auto_applied
      );
      lines.forEach((l) => {
        l.status = "unmatched";
        l.matched_transaction_id = null;
        l.applied_rule_id = null;
        l.is_auto_applied = false;
      });
      const rule = (FinanceMockState.reconciliationRules || []).find((r) => r.id === id);
      if (rule) rule.times_applied = Math.max(0, (rule.times_applied || 0) - lines.length);

      return {
        rule_id: id,
        reverted_lines_count: lines.length,
        status: "success",
        message: `Reverted ${lines.length} auto-applied line(s).`,
      };
    }
    return apiRequest("POST", `/api/finance/rules/${ruleId}/revert`);
  },


  // ==========================================
  };

  root.FinanceStatementsApi = FinanceStatementsApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceStatementsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceStatementsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/reports-api.js
 * Finance API - Reports & Analytics domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  // Sample history for balances: USD 15,000 less for each month before September 2026, so month ends differ.
  const _mockEarlierCash = (asOf) => {
    const m = String(asOf || "").match(/^(\d{4})-(\d{2})/);
    return m ? Math.max(0, (2026 - Number(m[1])) * 12 + 9 - Number(m[2])) * 15000 : 0;
  };

  if (!FinanceMockState.reportExportAudits) {
    FinanceMockState.reportExportAudits = [
    {
      id: 1,
      report_key: "profit-and-loss",
      export_format: "xlsx",
      user_email: "admin@hrflow.test",
      row_count: 18,
      file_name: "profit_and_loss_2026-09-01_to_2026-09-30.xlsx",
      filters: { basis: "accrual", currency: "USD", period: "this_month" },
      created_at: "2026-09-14T08:30:00Z",
    },
    {
      id: 2,
      report_key: "balance-sheet",
      export_format: "csv",
      user_email: "admin@hrflow.test",
      row_count: 12,
      file_name: "balance_sheet_2026-09-14.csv",
      filters: { basis: "accrual", as_of_date: "2026-09-14" },
      created_at: "2026-09-14T09:00:00Z",
    },
  ];
  }

  if (!FinanceMockState.reportSchedules) {
    FinanceMockState.reportSchedules = [
    {
      id: 1,
      report_key: "profit-and-loss",
      report_title: "Profit & Loss Statement (P&L)",
      frequency: "monthly",
      recipients: ["mock.finance-team@hrflow.test", "mock.cfo@hrflow.test"],
      export_format: "xlsx",
      filters: { basis: "accrual", currency: "USD" },
      is_active: true,
      created_by: "admin@hrflow.test",
      created_at: "2026-09-01T08:00:00Z",
    },
    {
      id: 2,
      report_key: "ar-aging",
      report_title: "Accounts Receivable (AR) Aging",
      frequency: "weekly",
      recipients: ["mock.collections@hrflow.test"],
      export_format: "csv",
      filters: { currency: "USD" },
      is_active: true,
      created_by: "admin@hrflow.test",
      created_at: "2026-09-02T11:00:00Z",
    },
  ];
  }

  const FinanceReportsApi = {
// 10. Financial Reports & Excel Export (Phase 8)
  // ==========================================
  async getCategorySummaryReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      return {
        date_from: params.date_from || "2026-09-01",
        date_to: params.date_to || "2026-09-30",
        currency: params.currency || null,
        total_spent: 42500.0,
        categories: [
          { category_id: 2, category_name: "Salaries", kind: "cost", transaction_count: 8, total_amount: 28000.0, percentage: 65.88 },
          { category_id: 1, category_name: "Hosting Cloud Infrastructure", kind: "cost", transaction_count: 4, total_amount: 6200.0, percentage: 14.59 },
          { category_id: 6, category_name: "Rent & Facilities", kind: "cost", transaction_count: 1, total_amount: 4500.0, percentage: 10.59 },
          { category_id: 3, category_name: "Medical Insurance", kind: "cost", transaction_count: 3, total_amount: 2500.0, percentage: 5.88 },
          { category_id: 4, category_name: "Kitchen Supplies", kind: "cost", transaction_count: 6, total_amount: 1300.0, percentage: 3.06 },
        ],
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/category-summary${qs ? "?" + qs : ""}`);
  },

  async getCategoryMatrixReport(params = {}) {
    params = _withBook(params, "reports");
    const yr = params.year || 2026;
    const grp = params.period_group || "month";
    if (_isMock()) {
      const isQuarter = grp === "quarter";
      return {
        year: yr,
        period_group: grp,
        currency: params.currency || null,
        period_labels: isQuarter ? ["Q1", "Q2", "Q3", "Q4"] : ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        year_total: 382400.0,
        period_totals: isQuarter
          ? { Q1: 92000.0, Q2: 96500.0, Q3: 98400.0, Q4: 95500.0 }
          : { Jan: 30000.0, Feb: 31000.0, Mar: 31000.0, Apr: 32000.0, May: 32000.0, Jun: 32500.0, Jul: 32500.0, Aug: 33000.0, Sep: 32900.0, Oct: 31500.0, Nov: 32000.0, Dec: 32000.0 },
        rows: [
          {
            category_id: 2,
            category_name: "Salaries",
            periods: isQuarter
              ? { Q1: 60000.0, Q2: 63000.0, Q3: 65000.0, Q4: 63000.0 }
              : { Jan: 20000.0, Feb: 20000.0, Mar: 20000.0, Apr: 21000.0, May: 21000.0, Jun: 21000.0, Jul: 21500.0, Aug: 21500.0, Sep: 22000.0, Oct: 21000.0, Nov: 21000.0, Dec: 21000.0 },
            total: 251000.0,
            percentage: 65.64,
          },
          {
            category_id: 1,
            category_name: "Hosting Cloud Infrastructure",
            periods: isQuarter
              ? { Q1: 15000.0, Q2: 16000.0, Q3: 16500.0, Q4: 16000.0 }
              : { Jan: 5000.0, Feb: 5000.0, Mar: 5000.0, Apr: 5200.0, May: 5300.0, Jun: 5500.0, Jul: 5400.0, Aug: 5500.0, Sep: 5600.0, Oct: 5300.0, Nov: 5300.0, Dec: 5400.0 },
            total: 63500.0,
            percentage: 16.61,
          },
          {
            category_id: 6,
            category_name: "Rent & Facilities",
            periods: isQuarter
              ? { Q1: 13500.0, Q2: 13500.0, Q3: 13500.0, Q4: 13500.0 }
              : { Jan: 4500.0, Feb: 4500.0, Mar: 4500.0, Apr: 4500.0, May: 4500.0, Jun: 4500.0, Jul: 4500.0, Aug: 4500.0, Sep: 4500.0, Oct: 4500.0, Nov: 4500.0, Dec: 4500.0 },
            total: 54000.0,
            percentage: 14.12,
          },
        ],
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/category-by-period-matrix${qs ? "?" + qs : ""}`);
  },

  async getBalancesReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      return {
        as_of_date: params.as_of_date || new Date().toISOString().slice(0, 10),
        accounts: (FinanceMockState.accounts || []).map((a) => ({
          account_id: a.id,
          account_name: a.account_name,
          bank_name: a.bank_name || "—",
          account_number: a.account_number,
          currency: a.currency,
          account_type: a.account_type,
          country: a.country || "Egypt",
          opening_balance: a.opening_balance,
          balance_as_of_date: a.current_balance,
        })),
        currency_totals: {
          USD: 650000.0 - _mockEarlierCash(params.as_of_date),
          EGP: 470000.0,
        },
        country_totals: {
          Egypt: { EGP: 470000.0 },
          "United States": { USD: 650000.0 },
        },
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/balances${qs ? "?" + qs : ""}`);
  },

  async getFiscalYearSummaryReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      const year = Number(params.year) || new Date().getFullYear();
      const month = params.month ? Number(params.month) : null;
      // BI-1: figures follow the yearly openings in the mock (every mock year moves by the same fixed flows)
      const flows = FinanceMockState.MOCK_YEAR_FLOWS || { money_in: 0, money_out: 0 };
      const divisor = month ? 12 : 1;
      const warnings = [];
      const accounts = (FinanceMockState.accounts || []).map((a) => {
        const item = (FinanceMockState._yearOpeningItems ? FinanceMockState._yearOpeningItems(a) : []).find((i) => i.fiscal_year === year);
        const yearOpening = item ? Number(item.opening) : Number(a.opening_balance || 0);
        const opening = yearOpening + (month ? (flows.money_in - flows.money_out) / 12 * (month - 1) : 0);
        const moneyIn = flows.money_in / divisor;
        const moneyOut = flows.money_out / divisor;
        const closing = opening + moneyIn - moneyOut;
        const startsYear = !month || month === 1;
        const source = month > 1 ? "previous_month" : (item ? item.source : "account_opening");
        if (item && startsYear && item.source === "entered" && item.variance !== null && Math.abs(item.variance) > 0.005) {
          warnings.push({ type: "opening_variance", account_id: a.id, account_name: a.account_name, currency: a.currency, fiscal_year: year, amount: item.variance, message: `${a.account_name} (${a.currency}): the entered ${year} opening differs from the previous year's closing by ${item.variance.toFixed(2)}.` });
        }
        if (item && startsYear && item.source === "carried_forward") {
          warnings.push({ type: "carried_forward", account_id: a.id, account_name: a.account_name, currency: a.currency, fiscal_year: year, amount: null, message: `${a.account_name} (${a.currency}): no opening entered for ${year}; the previous year's closing is carried forward.` });
        }
        return {
          account_id: a.id,
          account_name: a.account_name,
          bank_name: a.bank_name || "",
          account_type: a.account_type,
          country: a.country || "Egypt",
          currency: a.currency,
          is_active: true,
          opening_balance_date: null,
          no_data: false,
          opening,
          money_in: moneyIn,
          money_out: moneyOut,
          closing,
          transactions_before_opening_date: 0,
          transactions_before_first_base: 0,
          opening_source: source,
          previous_year_closing: item ? item.previous_closing : yearOpening,
          opening_variance: startsYear && item ? item.variance : null,
          opening_note: item && item.source === "entered" ? item.note : null,
        };
      });
      const currency_totals = {};
      accounts.forEach((a) => {
        const t = currency_totals[a.currency] || (currency_totals[a.currency] = { opening: 0, money_in: 0, money_out: 0, closing: 0 });
        t.opening += a.opening; t.money_in += a.money_in; t.money_out += a.money_out; t.closing += a.closing;
      });
      const lastDay = month ? new Date(year, month, 0).getDate() : 31;
      const from = month ? `${year}-${String(month).padStart(2, "0")}-01` : `${year}-01-01`;
      const to = month ? `${year}-${String(month).padStart(2, "0")}-${String(lastDay).padStart(2, "0")}` : `${year}-12-31`;
      return {
        year,
        month,
        period: { from, to },
        date_from: from,
        date_to: to,
        opening_as_of: `${year - 1}-12-31`,
        closing_as_of: to,
        warnings,
        accounts,
        currency_totals,
        spend: {
          USD: {
            total: 3000.0,
            excluded_own_account_same_country: 1200.0,
            categories: [
              { category_id: 1, category_name: "Payroll", kind: "cost", transaction_count: 12, total_amount: 2000.0, percentage: 66.67 },
              { category_id: 2, category_name: "Software", kind: "cost", transaction_count: 4, total_amount: 1000.0, percentage: 33.33 },
            ],
          },
        },
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/fiscal-year-summary${qs ? "?" + qs : ""}`);
  },

  async getTransactionsReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      return {
        date_from: params.date_from || "2026-09-01",
        date_to: params.date_to || "2026-09-30",
        count: 4,
        total_inflows: 20900.0,
        total_outflows: 4520.0,
        net_change: 16380.0,
        transactions: [
          {
            id: 1,
            date: "2026-09-01",
            account_name: "Voyance Operating USD",
            direction: "in",
            amount: 12500.0,
            currency: "USD",
            category_name: "Revenue",
            payment_type_name: "Incoming Wire",
            reference: "INV-2026-001",
            description: "Apex Health payment",
            cheque_number: "",
            running_balance: 162500.0,
          },
          {
            id: 2,
            date: "2026-09-02",
            account_name: "Voyance Operating USD",
            direction: "out",
            amount: 4200.0,
            currency: "USD",
            category_name: "Hosting Cloud Infrastructure",
            payment_type_name: "Cheque",
            reference: "BILL-2026-001",
            description: "AWS cloud hosting payment",
            cheque_number: "001011",
            running_balance: 158300.0,
          },
          {
            id: 3,
            date: "2026-09-03",
            account_name: "Voyance Operating USD",
            direction: "out",
            amount: 320.0,
            currency: "USD",
            category_name: "SaaS",
            payment_type_name: "Debit Card",
            reference: "BILL-2026-002",
            description: "Slack monthly renewal",
            cheque_number: "",
            running_balance: 157980.0,
          },
          {
            id: 4,
            date: "2026-09-05",
            account_name: "Voyance Treasury Reserve",
            direction: "in",
            amount: 8400.0,
            currency: "USD",
            category_name: "Revenue",
            payment_type_name: "Internal Transfer",
            reference: "INV-2026-002",
            description: "BioCare Diagnostics SaaS",
            cheque_number: "",
            running_balance: 508400.0,
          },
        ],
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/transactions${qs ? "?" + qs : ""}`);
  },

  async getChequesReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      const fy = params.fiscal_year || 2026;
      const list = FinanceMockState.cheques || [];
      const totalAmt = list.reduce((acc, c) => acc + Number(c.amount || 0), 0);
      const cleared = list.filter((c) => c.status === "cleared");
      const issued = list.filter((c) => c.status === "issued");
      return {
        fiscal_year: fy,
        summary: {
          total_count: list.length,
          total_amount: totalAmt,
          by_status: {
            issued: { count: issued.length, amount: issued.reduce((acc, c) => acc + Number(c.amount || 0), 0) },
            cleared: { count: cleared.length, amount: cleared.reduce((acc, c) => acc + Number(c.amount || 0), 0) },
            bounced: { count: 0, amount: 0.0 },
            voided: { count: 0, amount: 0.0 },
          },
        },
        cheques: list,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/cheques${qs ? "?" + qs : ""}`);
  },

  downloadExcelUrl(endpoint, params = {}) {
    const p = { ...params, format: "xlsx" };
    const qs = new URLSearchParams(p).toString();
    return `${API_BASE_URL}${endpoint}?${qs}`;
  },

  // ==========================================
  // Story 7.1: Standard Report Library & Shell
  // ==========================================
  async getReportLibrary() {
    if (_isMock()) {
      return {
        categories: ["Performance", "Cash & Banking", "Sales & Receivables", "Spend & Payables", "Payroll", "Audit & Compliance"],
        reports: [
          {
            key: "category-summary",
            title: "Category Spend Rollup",
            category: "Performance",
            business_question: "Where are company operational outflows being spent across budget categories?",
            description: "Monthly expense aggregation and budget percentage allocation mirroring the SPENT block.",
            icon: "fa-solid fa-chart-pie",
            supported_basis: ["cash", "accrual"],
            supported_formats: ["json", "xlsx"],
            badge: "Core Spend",
          },
          {
            key: "matrix",
            title: "Annual Spend Matrix",
            category: "Performance",
            business_question: "How does category spend trend across months and fiscal quarters?",
            description: "Comprehensive cross-tabulation of category expenses across months or quarters with row totals.",
            icon: "fa-solid fa-table-cells",
            supported_basis: ["cash", "accrual"],
            supported_formats: ["json", "xlsx"],
            badge: "Trend Analysis",
          },
          {
            key: "fiscal-year-summary",
            title: "Yearly Summary",
            category: "Cash & Banking",
            business_question: "For each calendar year, what did every account open and close with, how much came in and went out, and what did the company spend?",
            description: "January to December summary per account (opening, money in, money out, closing) and company spend per category, per currency.",
            icon: "fa-solid fa-calendar-days",
            supported_basis: ["cash"],
            supported_formats: ["json", "xlsx"],
            badge: "Year End",
          },
          {
            key: "balances",
            title: "Point-in-Time Balances",
            category: "Cash & Banking",
            business_question: "What was our cash and liquidity position on any specific historical date?",
            description: "Historical balance calculations for all active bank and cash accounts as of a cutoff date.",
            icon: "fa-solid fa-scale-balanced",
            supported_basis: ["cash"],
            supported_formats: ["json", "xlsx"],
            badge: "Liquidity",
          },
          {
            key: "cash-forecast",
            title: "Cash Position & 30/60/90-Day Forecast",
            category: "Cash & Banking",
            business_question: "What is our net projected cash flow and liquidity runway over the next 90 days?",
            description: "Forward-looking cash projections incorporating confirmed receivables, bills, and subscriptions.",
            icon: "fa-solid fa-chart-line",
            supported_basis: ["cash"],
            supported_formats: ["json"],
            badge: "Planning",
          },
          {
            key: "reconciliation-summary",
            title: "Bank Reconciliation Summary",
            category: "Cash & Banking",
            business_question: "Which bank accounts and monthly statement periods are reconciled, closed, or pending review?",
            description: "Overview of statement reconciliation completion status, book variances, and period locks.",
            icon: "fa-solid fa-file-invoice-dollar",
            supported_basis: ["cash"],
            supported_formats: ["json"],
            badge: "Control",
          },
          {
            key: "invoices-summary",
            title: "Customer Receivables & Sales Summary",
            category: "Sales & Receivables",
            business_question: "What is our revenue run rate and outstanding receivables exposure by customer?",
            description: "Sales invoice status breakdown, collections aging, and revenue channel distribution.",
            icon: "fa-solid fa-file-invoice",
            supported_basis: ["accrual", "cash"],
            supported_formats: ["json"],
            badge: "Revenue",
          },
          {
            key: "bills-summary",
            title: "Vendor Payables & Commitments Schedule",
            category: "Spend & Payables",
            business_question: "What vendor liabilities and upcoming disbursements are scheduled for payment?",
            description: "Vendor bill approval queues, payment readiness, and upcoming payment obligations.",
            icon: "fa-solid fa-receipt",
            supported_basis: ["accrual", "cash"],
            supported_formats: ["json"],
            badge: "Payables",
          },
          {
            key: "subscriptions-summary",
            title: "Recurring Spend & SaaS Commitments",
            category: "Spend & Payables",
            business_question: "What are our recurring software, cloud infrastructure, and tool commitments?",
            description: "Active subscription contracts, upcoming renewal dates, and monthly equivalent run rates.",
            icon: "fa-solid fa-repeat",
            supported_basis: ["accrual", "cash"],
            supported_formats: ["json"],
            badge: "Commitments",
          },
          {
            key: "payroll-summary",
            title: "Payroll Register & Compensation Outflows",
            category: "Payroll",
            business_question: "How much did net salaries, employee benefits, and payroll taxes cost per cycle?",
            description: "Monthly payroll register aggregation across active staff and department allocations.",
            icon: "fa-solid fa-users",
            supported_basis: ["cash", "accrual"],
            supported_formats: ["json"],
            badge: "Payroll",
          },
          {
            key: "compensation-summary",
            title: "Compensation Spend & Variance Report",
            category: "Payroll",
            business_question: "What is total company compensation spend across external, internal, commission, and bonus pay?",
            description: "Granular compensation reporting per employee and company-wide across flexible date ranges.",
            icon: "fa-solid fa-money-bill-wave",
            supported_basis: ["cash", "accrual"],
            supported_formats: ["json"],
            badge: "Spend",
          },
          {
            key: "sales-commissions",
            title: "Sales Commissions",
            category: "Sales & Receivables",
            business_question: "How much commission did each salesperson earn this quarter, and on which invoices?",
            description: "Commission earned on fully paid invoices in a calendar quarter, per salesperson, with the invoice detail. Totals are per currency.",
            icon: "fa-solid fa-user-tie",
            supported_basis: ["cash"],
            supported_formats: ["json"],
            badge: "Sales",
          },
          {
            key: "withholding-credits",
            title: "Withholding Tax Credits",
            category: "Sales & Receivables",
            business_question: "How much tax have customers withheld from our payments, for offsetting against income tax?",
            description: "Tax withheld by customers on invoice receipts, by customer and month. No bank movement is involved.",
            icon: "fa-solid fa-hand-holding-dollar",
            supported_basis: ["cash"],
            supported_formats: ["json"],
            badge: "Compliance",
          },
          {
            key: "statutory-remitted",
            title: "Statutory Obligations Remitted Report",
            category: "Payroll",
            business_question: "How much tax and social insurance has been officially paid and remitted to authorities?",
            description: "Summary of settled statutory obligations by period and tax/insurance obligation type.",
            icon: "fa-solid fa-landmark",
            supported_basis: ["cash"],
            supported_formats: ["json"],
            badge: "Compliance",
          },
          {
            key: "payable-status",
            title: "Payroll & Statutory Settlement Status",
            category: "Payroll",
            business_question: "What is the settlement status (pending vs settled) of employee payouts, taxes, and social insurance?",
            description: "Unified view tracking pending vs settled amounts for external wire, internal cash, tax, and insurance flows.",
            icon: "fa-solid fa-money-bill-transfer",
            supported_basis: ["cash", "accrual"],
            supported_formats: ["json"],
            badge: "Payables",
          },
          {
            key: "revenue-breakdown",
            title: "Revenue by Product, Book and Source",
            category: "Performance",
            business_question: "Which products, sources and books does our revenue come from, per currency?",
            description: "Cash-basis revenue by month, book, source, product and customer, with an Untagged revenue row. One figure per currency.",
            icon: "fa-solid fa-sack-dollar",
            supported_basis: ["cash"],
            supported_formats: ["json", "xlsx", "csv"],
            badge: "Revenue",
          },
          {
            key: "subscription-spend",
            title: "Subscription Spend",
            category: "Spend & Payables",
            business_question: "What do our subscriptions cost by vendor, department and book?",
            description: "Settled subscription charges by month, vendor, department and the book of the paying account.",
            icon: "fa-solid fa-repeat",
            supported_basis: ["cash"],
            supported_formats: ["json", "xlsx", "csv"],
            badge: "Subscriptions",
          },
          {
            key: "subscription-proofs-missing",
            title: "Subscription Proofs Missing",
            category: "Audit & Compliance",
            business_question: "Which subscription charges still have no proof of payment?",
            description: "Charges that expect a proof and have neither a file nor a reason it is unavailable.",
            icon: "fa-solid fa-paperclip",
            supported_basis: ["cash"],
            supported_formats: ["json", "xlsx", "csv"],
            badge: "Controls",
          },
          {
            key: "transactions",
            title: "Continuous Transaction Ledger",
            category: "Audit & Compliance",
            business_question: "What is the detailed, auditable transaction log across all accounts and categories?",
            description: "Filterable general ledger transaction journal with running balances and reference links.",
            icon: "fa-solid fa-list-check",
            supported_basis: ["cash", "accrual"],
            supported_formats: ["json", "xlsx"],
            badge: "General Ledger",
          },
          {
            key: "cheques",
            title: "Cheque Register & Clear Status",
            category: "Audit & Compliance",
            business_question: "What is the status, clearing trail, and presentment date of all company issued cheques?",
            description: "Cheque register filtered by fiscal year and account with status breakdown.",
            icon: "fa-solid fa-money-check",
            supported_basis: ["cash"],
            supported_formats: ["json", "xlsx"],
            badge: "Audit",
          },
          {
            key: "profit-and-loss",
            title: "Profit & Loss Statement (P&L)",
            category: "Performance",
            business_question: "What was the company's operating revenue, expense allocation, and net bottom line profit?",
            description: "Standard income statement categorizing operational revenues, cost outflows, and net margin %.",
            icon: "fa-solid fa-file-invoice-dollar",
            supported_basis: ["cash", "accrual"],
            supported_formats: ["json", "xlsx", "csv", "pdf"],
            badge: "Core Financial",
          },
          {
            key: "cash-flow",
            title: "Statement of Cash Flows",
            category: "Cash & Banking",
            business_question: "How did cash inflows and outflows reconcile between operating, investing, and financing activities?",
            description: "Comprehensive cash flow statement reconciling beginning to ending cash balances.",
            icon: "fa-solid fa-money-bill-trend-up",
            supported_basis: ["cash"],
            supported_formats: ["json", "xlsx", "csv", "pdf"],
            badge: "Cash Flow",
          },
          {
            key: "ar-aging",
            title: "Accounts Receivable (AR) Aging",
            category: "Sales & Receivables",
            business_question: "How overdue are client invoice balances partitioned across 30-day aging buckets?",
            description: "Customer invoice aging schedule categorized into current, 1-30, 31-60, 61-90, and 90+ day tiers.",
            icon: "fa-solid fa-user-clock",
            supported_basis: ["accrual"],
            supported_formats: ["json", "xlsx", "csv", "pdf"],
            badge: "Aging",
          },
          {
            key: "ap-aging",
            title: "Accounts Payable (AP) Aging",
            category: "Spend & Payables",
            business_question: "What vendor bills and disbursements are due or past due across 30-day aging buckets?",
            description: "Vendor bill aging schedule partitioned into current, 1-30, 31-60, 61-90, and 90+ day tiers.",
            icon: "fa-solid fa-receipt",
            supported_basis: ["accrual"],
            supported_formats: ["json", "xlsx", "csv", "pdf"],
            badge: "Aging",
          },
          {
            key: "balance-sheet",
            title: "Balance Sheet (Statement of Financial Position)",
            category: "Audit & Compliance",
            business_question: "What are company total assets, liabilities, and owners' equity balances as of a cutoff date?",
            description: "Core balance sheet statement enforcing the fundamental accounting equation Assets = Liabilities + Equity.",
            icon: "fa-solid fa-building-columns",
            supported_basis: ["accrual"],
            supported_formats: ["json", "xlsx", "csv", "pdf"],
            badge: "Core Financial",
          },
          {
            key: "trial-balance",
            title: "Trial Balance Ledger Audit",
            category: "Audit & Compliance",
            business_question: "Do total debit balances equal total credit balances across all active chart of accounts?",
            description: "Audit report verifying zero debit-credit variance across all posted ledger lines.",
            icon: "fa-solid fa-scale-unbalanced",
            supported_basis: ["accrual", "cash"],
            supported_formats: ["json", "xlsx", "csv", "pdf"],
            badge: "Audit",
          },
        ],
      };
    }
    return apiRequest("GET", "/api/finance/reports/library");
  },

  async getSavedReportViews(reportKey) {
    if (_isMock()) {
      let views = FinanceMockState.savedReportViews || [
        {
          id: 1,
          report_key: "category-summary",
          view_name: "Executive USD View",
          filters: { period: "QTD", basis: "accrual", currency: "USD" },
          is_default: true,
          created_by: "admin@hrflow.test",
          created_at: new Date().toISOString(),
        },
      ];
      if (reportKey) views = views.filter((v) => v.report_key === reportKey);
      return views;
    }
    const q = reportKey ? `?report_key=${encodeURIComponent(reportKey)}` : "";
    return apiRequest("GET", `/api/finance/reports/saved-views${q}`);
  },

  async createSavedReportView(payload) {
    if (_isMock()) {
      if (!FinanceMockState.savedReportViews) FinanceMockState.savedReportViews = [];
      if (payload.is_default) {
        FinanceMockState.savedReportViews.forEach((v) => {
          if (v.report_key === payload.report_key) v.is_default = false;
        });
      }
      const newV = {
        id: Date.now(),
        report_key: payload.report_key,
        view_name: payload.view_name,
        filters: payload.filters || {},
        is_default: !!payload.is_default,
        created_by: "admin@hrflow.test",
        created_at: new Date().toISOString(),
      };
      FinanceMockState.savedReportViews.push(newV);
      return newV;
    }
    return apiRequest("POST", "/api/finance/reports/saved-views", payload);
  },

  async deleteSavedReportView(viewId) {
    if (_isMock()) {
      if (FinanceMockState.savedReportViews) {
        FinanceMockState.savedReportViews = FinanceMockState.savedReportViews.filter((v) => v.id !== parseInt(viewId, 10));
      }
      return { success: true, id: viewId };
    }
    return apiRequest("DELETE", `/api/finance/reports/saved-views/${viewId}`);
  },

  async getReportDrilldown(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      const isCat = params.drilldown_type === "category";
      return {
        report_key: params.report_key || "category-summary",
        drilldown_type: params.drilldown_type || "category",
        target_title: isCat ? "Category: Hosting Cloud Infrastructure" : "Account: Voyance Operating USD",
        total_records: 2,
        total_amount: 5400.0,
        currency: params.currency || "USD",
        records: [
          {
            id: 101,
            date: "2026-09-02",
            description: "AWS Cloud Compute Hosting",
            reference: "AWS-EC2-01",
            category: "Hosting Cloud Infrastructure",
            amount: 4200.0,
            currency: "USD",
            direction: "out",
          },
          {
            id: 102,
            date: "2026-09-04",
            description: "Cloudflare Enterprise Security",
            reference: "CF-INV-02",
            category: "Hosting Cloud Infrastructure",
            amount: 1200.0,
            currency: "USD",
            direction: "out",
          },
        ],
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/drilldown${qs ? "?" + qs : ""}`);
  },

  // Income by source (D-070): all money into the Egyptian entity (Local book), four sources, tied to the Local P&L.
  async getIncomeBySource(params = {}) {
    if (!_isMock()) {
      const qs = new URLSearchParams(Object.fromEntries(Object.entries({ currency: "ALL", limit: 1000, ...params }).filter(([, v]) => v !== undefined && v !== ""))).toString();
      return apiRequest("GET", `/api/finance/reports/income-by-source?${qs}`);
    }
    // Sample data. Q3 2026 in USD: invoices 66,000, direct 9,300, US company 30,000 (TRF-0457), needs review 5,600.
    // Two US transfers were credited in EGP, so they sit in the EGP figures and show what was sent in USD.
    const all = FinanceMockState.incomeItems || (FinanceMockState.incomeItems = (() => {
      const items = [];
      let id = 7000;
      const add = (date, source, from, reference, currency, amount, transfer_id = null) => items.push({ id: (id += 1), date, source, from, reference, currency, amount, account_name: "Egypt operating " + currency, status: source === "needs_review" ? "needs_review" : "settled", transfer_id });
      ["2025-07", "2025-08", "2025-09"].forEach((m, i) => { add(`${m}-10`, "customer_invoices", "Apex Health Partners", `INV-2025-${100 + i}`, "USD", 15000 + i * 500); add(`${m}-18`, "direct_other", "Stripe payout", `RCT-25${i}`, "USD", 2500); });
      ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"].forEach((m, i) => { add(`${m}-10`, "customer_invoices", "Apex Health Partners", `INV-2026-${120 + i}`, "USD", 17000 + i * 600); add(`${m}-18`, "direct_other", "Stripe payout", `RCT-26${i}`, "USD", 2800 + i * 20); });
      add("2026-04-22", "needs_review", "Deposit with no note", "", "USD", 1200);
      add("2026-06-20", "us_company", "Voyance US operating", "TRF-0390", "USD", 20000, 390);
      add("2026-07-10", "customer_invoices", "Apex Health Partners", "INV-2026-181", "USD", 20000); add("2026-07-18", "direct_other", "Stripe payout", "RCT-0091", "USD", 3000); add("2026-07-24", "needs_review", "Deposit with no note", "", "USD", 1500);
      add("2026-08-10", "customer_invoices", "Apex Health Partners", "INV-2026-188", "USD", 22000); add("2026-08-18", "direct_other", "Stripe payout", "RCT-0094", "USD", 3100); add("2026-08-29", "needs_review", "Deposit with no note", "", "USD", 1900);
      add("2026-09-03", "customer_invoices", "Nile Diagnostics", "INV-2026-193", "USD", 24000); add("2026-09-05", "direct_other", "Stripe payout", "RCT-0097", "USD", 3200); add("2026-09-07", "needs_review", "Deposit with no note", "", "USD", 2200);
      add("2026-09-09", "us_company", "Voyance US operating", "TRF-0457", "USD", 30000, 457);
      add("2026-08-12", "customer_invoices", "Delta Medical", "INV-2026-190", "EGP", 60000);
      add("2026-07-14", "us_company", "Voyance US operating", "TRF-0412", "EGP", 1243750, 412);
      add("2026-08-27", "us_company", "Voyance US operating", "TRF-0431", "EGP", 1344330, 431);
      return items.sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
    })());
    const transfersAll = FinanceMockState.incomeTransfers || (FinanceMockState.incomeTransfers = [
      { id: 457, date: "2026-09-09", reference: "TRF-0457", from_amount: 30000, from_currency: "USD", to_amount: 30000, to_currency: "USD", fx_rate: null, fee: 0, settlement_status: "settled", confirmed_leg: "both", note: "", from_account: "Voyance US operating", to_account: "Egypt operating USD", counted: true, flags: [] },
      { id: 431, date: "2026-08-27", reference: "TRF-0431", from_amount: 27000, from_currency: "USD", to_amount: 1344330, to_currency: "EGP", fx_rate: 49.79, fee: 25, settlement_status: "settled", confirmed_leg: "both", note: "", from_account: "Voyance US operating", to_account: "Egypt operating EGP", counted: true, flags: [] },
      { id: 412, date: "2026-07-14", reference: "TRF-0412", from_amount: 25000, from_currency: "USD", to_amount: 1243750, to_currency: "EGP", fx_rate: 49.75, fee: 25, settlement_status: "settled", confirmed_leg: "both", note: "", from_account: "Voyance US operating", to_account: "Egypt operating EGP", counted: true, flags: [] },
      { id: 390, date: "2026-06-20", reference: "TRF-0390", from_amount: 20000, from_currency: "USD", to_amount: 20000, to_currency: "USD", fx_rate: null, fee: 0, settlement_status: "settled", confirmed_leg: "both", note: "", from_account: "Voyance US operating", to_account: "Egypt operating USD", counted: true, flags: [] },
    ]);
    const from = params.date_from || "0000-01-01";
    const to = params.date_to || "9999-12-31";
    const cur = String(params.currency || "ALL").toUpperCase();
    const items = all.filter((i) => i.date >= from && i.date <= to && (cur === "ALL" || i.currency === cur));
    const totals = {};
    const cells = {};
    items.forEach((i) => {
      const t = (totals[i.currency] = totals[i.currency] || { customer_invoices: 0, direct_other: 0, us_company: 0, needs_review: 0 });
      t[i.source] = Math.round((t[i.source] + i.amount) * 100) / 100;
      const k = [i.date.slice(0, 7), i.source, i.currency].join("|");
      cells[k] = cells[k] || { month: i.date.slice(0, 7), source: i.source, currency: i.currency, amount: 0, count: 0 };
      cells[k].amount = Math.round((cells[k].amount + i.amount) * 100) / 100;
      cells[k].count += 1;
    });
    const reconciliation = Object.keys(totals).sort().map((c) => {
      const t = totals[c];
      t.total = Math.round((t.customer_invoices + t.direct_other + t.us_company + t.needs_review) * 100) / 100;
      t.counted = Math.round((t.total - t.needs_review) * 100) / 100;
      t.not_income = c === "USD" ? 41000 : 0;
      return { currency: c, counted: t.counted, needs_review: t.needs_review, total: t.total, profit_and_loss_revenue: t.total, difference: 0 };
    });
    const transfers = transfersAll.filter((t) => t.date >= from && t.date <= to);
    const limit = Number(params.limit || 200);
    return {
      book: "local", date_from: from, date_to: to, currency: cur, totals_by_currency: totals,
      months: Object.values(cells).sort((a, b) => a.month.localeCompare(b.month) || a.source.localeCompare(b.source)),
      reconciliation, transfers, items: items.slice(Number(params.offset || 0), Number(params.offset || 0) + limit), item_count: items.length,
      needs_review_count: items.filter((i) => i.source === "needs_review").length,
      conversion_policy: "One figure per currency. Currencies are never added together and no converted total is shown.",
    };
  },

  async getSubscriptionSpendReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      const settled = (FinanceMockState.subscriptionCharges || []).filter((c) => c.status === "settled");
      const rows = {};
      const totals = {};
      const roll = { vendor: {}, department: {}, book_code: {} };
      settled.forEach((c) => {
        const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === c.subscription_id) || {};
        const acc = (FinanceMockState.accounts || []).find((a) => a.id === sub.payment_account_id);
        const book = acc ? acc.book_code : "local";
        if (params.book && params.book !== "consolidated" && params.book !== book) return;
        if (params.currency && String(params.currency).toUpperCase() !== "ALL" && c.currency !== String(params.currency).toUpperCase()) return;
        const dept = sub.department || "No department";
        const vendor = sub.vendor_name || "Unknown vendor";
        const key = [c.billing_date.slice(0, 7), vendor, dept, sub.name, book, c.currency].join("|");
        rows[key] = rows[key] || { month: c.billing_date.slice(0, 7), vendor, department: dept, subscription: sub.name, book_code: book, paid_from: acc ? acc.account_name : "Not set", currency: c.currency, amount: 0, variance: 0 };
        rows[key].amount = round(rows[key].amount + c.amount, 2);
        rows[key].variance = round(rows[key].variance + (c.variance_amount || 0), 2);
        totals[c.currency] = round((totals[c.currency] || 0) + c.amount, 2);
        [["vendor", vendor], ["department", dept], ["book_code", book]].forEach(([k, v]) => { const kk = v + "|" + c.currency; roll[k][kk] = round((roll[k][kk] || 0) + c.amount, 2); });
      });
      const rollList = (k) => Object.entries(roll[k]).map(([kk, amount]) => { const [name, currency] = kk.split("|"); return { [k]: name, currency, amount }; }).sort((a, b) => b.amount - a.amount);
      return { report_title: "Subscription Spend", book: params.book || null, currency: (params.currency || "ALL").toUpperCase(), rows: Object.values(rows), by_vendor: rollList("vendor"), by_department: rollList("department"), by_book: rollList("book_code"), totals_by_currency: totals, conversion_policy: "One figure per currency. Currencies are never added together and no converted total is shown." };
    }
    const qs = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""))).toString();
    return apiRequest("GET", `/api/finance/reports/subscription-spend${qs ? "?" + qs : ""}`);
  },

  async getSubscriptionProofsMissingReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      const charges = await FinanceApi.getSubscriptionChargesV2({ proofs_missing: true, book: params.book });
      const totals = {};
      const rows = charges.map((c) => {
        totals[c.currency] = round((totals[c.currency] || 0) + c.amount, 2);
        const sub = (FinanceMockState.subscriptions || []).find((s) => s.id === c.subscription_id) || {};
        return { charge_id: c.id, billing_date: c.billing_date, subscription: c.subscription_name, vendor: c.vendor_name, status: c.status, currency: c.currency, amount: c.amount, proof_source: c.proof_source || "none", billing_email: sub.billing_email || "", book_code: c.book_code, paid_from: c.payment_account_name || "Not set" };
      });
      return { report_title: "Subscription Proofs Missing", book: params.book || null, rows, totals_by_currency: totals };
    }
    const qs = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""))).toString();
    return apiRequest("GET", `/api/finance/reports/subscription-proofs-missing${qs ? "?" + qs : ""}`);
  },

  async getProfitAndLossReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock() && params.book === "overseas" && String(params.currency || "USD").toUpperCase() !== "ALL") {
      // Overseas book (X2, D-028): the worked example from plan 23; the inter-book transfer is not an operating expense
      const usd = String(params.currency || "USD").toUpperCase() === "USD";
      return {
        report_title: "Profit & Loss Statement", entity: params.entity || "Voyance Health (Consolidated)", basis: params.basis || "cash",
        currency: params.currency || "USD", period_start: params.date_from || "2026-09-01", period_end: params.date_to || "2026-09-30",
        comparison_type: "none", book: "overseas",
        revenue_items: usd ? [{ category_name: "Overseas client invoices", amount: 10000.0, percentage: 71.4 }, { category_name: "Stripe payout", amount: 4000.0, percentage: 28.6 }] : [],
        total_revenue: usd ? 14000.0 : 0.0,
        expense_items: usd ? [{ category_name: "External salaries", amount: 3000.0, percentage: 89.7 }, { category_name: "Tools", amount: 345.0, percentage: 10.3 }] : [],
        total_expenses: usd ? 3345.0 : 0.0, net_income: usd ? 10655.0 : 0.0, net_margin_pct: usd ? 76.1 : 0.0,
        inter_book_items: usd ? [{ label: "Transferred to local entity", amount: 5000.0 }] : [],
      };
    }
    if (_isMock()) {
      const basis = params.basis || "cash";
      const note = basis === "accrual" ? "Partial: excludes payroll, statutory and bank fees" : null;
      if (String(params.currency || "").toUpperCase() === "ALL") {
        // D-026: one statement per currency, never added together
        const usd = await FinanceReportsApi.getProfitAndLossReport({ ...params, currency: "USD" });
        const egp = {
          ...usd, currency: "EGP", revenue_items: [{ category_name: "Local EGP sales", amount: 400000.0, percentage: 100.0 }],
          total_revenue: 400000.0, expense_items: [{ category_name: "Office rent", amount: 150000.0, percentage: 100.0 }],
          total_expenses: 150000.0, net_income: 250000.0, net_margin_pct: 62.5, prior_revenue: null, prior_expenses: null, prior_net_income: null,
        };
        return {
          report_title: "Profit & Loss Statement", entity: params.entity || "Voyance Health (Consolidated)", basis, currency: "ALL",
          period_start: params.date_from || "2026-09-01", period_end: params.date_to || "2026-09-30", comparison_type: params.comparison || "none",
          revenue_items: [], total_revenue: 0, expense_items: [], total_expenses: 0, net_income: 0, net_margin_pct: 0,
          by_currency: [egp, usd], basis_note: note,
        };
      }
      return {
        basis_note: note,
        report_title: "Profit & Loss Statement",
        entity: params.entity || "Voyance Health (Consolidated)",
        basis,
        currency: params.currency || "USD",
        period_start: params.date_from || "2026-09-01",
        period_end: params.date_to || "2026-09-30",
        comparison_type: params.comparison || "none",
        revenue_items: [
          { category_name: "Diagnostic Imaging & PACS Software", amount: 95000.0, percentage: 76.0 },
          { category_name: "Maintenance & Platform Consulting", amount: 30000.0, percentage: 24.0 },
        ],
        total_revenue: 125000.0,
        prior_revenue: 110000.0,
        expense_items: [
          { category_name: "Cloud Hosting & AWS Compute Infrastructure", amount: 38000.0, percentage: 55.9 },
          { category_name: "Cairo & Dover Office Facilities", amount: 20000.0, percentage: 29.4 },
          { category_name: "Legal, Tax & Statutory Audit", amount: 10000.0, percentage: 14.7 },
        ],
        total_expenses: 68000.0,
        prior_expenses: 62000.0,
        net_income: 57000.0,
        prior_net_income: 48000.0,
        net_margin_pct: 45.6,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/profit-and-loss${qs ? "?" + qs : ""}`);
  },

  async getBalanceSheetReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      return {
        report_title: "Balance Sheet",
        entity: params.entity || "Voyance Health (Consolidated)",
        as_of_date: params.as_of_date || "2026-09-14",
        currency: params.currency || "USD",
        basis: params.basis || "accrual",
        assets: {
          title: "Assets",
          items: [
            { name: "Chase Operating Primary (USD)", amount: 220000.0, note: "Liquid cash" },
            { name: "Accounts Receivable (Trade Debtors)", amount: 90000.0, note: "Open client receivables" },
          ],
          total: 310000.0,
        },
        liabilities: {
          title: "Liabilities",
          items: [
            { name: "Accounts Payable (Trade Creditors)", amount: 35000.0, note: "Open vendor bills" },
            { name: "Cheques Payable (Issued / In Transit)", amount: 10000.0, note: "Outstanding cheques" },
          ],
          total: 45000.0,
        },
        equity: {
          title: "Equity",
          items: [
            { name: "Retained Earnings & Cumulative Net Income", amount: 265000.0, note: "Balanced equity" },
          ],
          total: 265000.0,
        },
        total_assets: 310000.0,
        total_liabilities_and_equity: 310000.0,
        is_balanced: true,
        variance: 0.0,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/balance-sheet${qs ? "?" + qs : ""}`);
  },

  async getTrialBalanceReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      return {
        report_title: "Trial Balance",
        entity: params.entity || "Voyance Health (Consolidated)",
        as_of_date: params.as_of_date || "2026-09-14",
        currency: params.currency || "USD",
        lines: [
          { code: "1000-01", name: "Chase Operating Primary (USD)", type: "asset", debit: 220000.0, credit: 0.0 },
          { code: "1100-AR", name: "Accounts Receivable (Trade)", type: "asset", debit: 90000.0, credit: 0.0 },
          { code: "2000-AP", name: "Accounts Payable (Trade)", type: "liability", debit: 0.0, credit: 35000.0 },
          { code: "2100-CP", name: "Cheques Payable", type: "liability", debit: 0.0, credit: 10000.0 },
          { code: "3000-EQ", name: "Retained Earnings / Owners' Equity", type: "equity", debit: 0.0, credit: 265000.0 },
        ],
        total_debits: 310000.0,
        total_credits: 310000.0,
        variance: 0.0,
        is_balanced: true,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/trial-balance${qs ? "?" + qs : ""}`);
  },

  async getCashFlowReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock() && params.book === "overseas") {
      return {
        report_title: "Statement of Cash Flows", entity: params.entity || "Voyance Health (Consolidated)", currency: params.currency || "USD",
        date_from: params.date_from || "2026-09-01", date_to: params.date_to || "2026-09-30",
        operating_activities: [
          { name: "Cash Receipts from Customers & Operational Inflows", amount: 14000.0, activity_type: "operating" },
          { name: "Cash Payments for Suppliers & Operational Outflows", amount: -3345.0, activity_type: "operating" },
        ],
        net_cash_operating: 10655.0, investing_activities: [], net_cash_investing: 0.0,
        financing_activities: [{ name: "Transferred to local entity", amount: -5000.0, activity_type: "financing" }],
        net_cash_financing: -5000.0, net_change_in_cash: 5655.0, beginning_cash_balance: 24345.0, ending_cash_balance: 30000.0,
        fiscal_year_adjustments: [], fiscal_year_adjustments_total: 0.0, unexplained_difference: 0.0, is_reconciled: true,
      };
    }
    if (_isMock()) {
      // BI-1: a January 1 inside the range with an entered yearly opening that differs from the previous closing is an adjustment line
      const adjustments = [];
      (FinanceMockState.accounts || []).filter((a) => a.currency === (params.currency || "USD")).forEach((a) => {
        (FinanceMockState._yearOpeningItems ? FinanceMockState._yearOpeningItems(a) : []).forEach((i) => {
          const jan1 = `${i.fiscal_year}-01-01`;
          if (i.entered && i.variance && params.date_from && params.date_to && params.date_from < jan1 && jan1 <= params.date_to) {
            adjustments.push({ account_id: a.id, account_name: a.account_name, currency: a.currency, year: i.fiscal_year, amount: i.variance });
          }
        });
      });
      const adjustmentsTotal = adjustments.reduce((s, x) => s + x.amount, 0);
      return {
        report_title: "Statement of Cash Flows",
        entity: params.entity || "Voyance Health (Consolidated)",
        currency: params.currency || "USD",
        date_from: params.date_from || "2026-09-01",
        date_to: params.date_to || "2026-09-30",
        operating_activities: [
          { name: "Cash Receipts from Customers & Operational Inflows", amount: 95000.0, activity_type: "operating" },
          { name: "Cash Payments for Suppliers & Operational Outflows", amount: -55000.0, activity_type: "operating" },
        ],
        net_cash_operating: 40000.0,
        investing_activities: [],
        net_cash_investing: 0.0,
        financing_activities: [],
        net_cash_financing: 0.0,
        net_change_in_cash: 40000.0,
        beginning_cash_balance: 180000.0,
        ending_cash_balance: 220000.0 + adjustmentsTotal,
        fiscal_year_adjustments: adjustments,
        fiscal_year_adjustments_total: adjustmentsTotal,
        unexplained_difference: 0.0,
        is_reconciled: true,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/cash-flow${qs ? "?" + qs : ""}`);
  },

  async getArAgingReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      return {
        report_title: "Accounts Receivable (AR) Aging",
        aging_type: "ar",
        entity: params.entity || "Voyance Health (Consolidated)",
        as_of_date: params.as_of_date || "2026-09-14",
        currency: params.currency || "USD",
        rows: [
          {
            id: 1,
            name: "Acme Health Systems",
            buckets: { current: 30000.0, days_1_30: 20000.0, days_31_60: 10000.0, days_61_90: 0.0, days_over_90: 0.0, total: 60000.0 },
            outstanding_count: 3,
          },
          {
            id: 2,
            name: "Apex Diagnostic Imaging",
            buckets: { current: 15000.0, days_1_30: 5000.0, days_31_60: 5000.0, days_61_90: 5000.0, days_over_90: 0.0, total: 30000.0 },
            outstanding_count: 2,
          },
        ],
        totals: { current: 45000.0, days_1_30: 25000.0, days_31_60: 15000.0, days_61_90: 5000.0, days_over_90: 0.0, total: 90000.0 },
        total_open_count: 5,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/ar-aging${qs ? "?" + qs : ""}`);
  },

  async getApAgingReport(params = {}) {
    params = _withBook(params, "reports");
    if (_isMock()) {
      return {
        report_title: "Accounts Payable (AP) Aging",
        aging_type: "ap",
        entity: params.entity || "Voyance Health (Consolidated)",
        as_of_date: params.as_of_date || "2026-09-14",
        currency: params.currency || "USD",
        rows: [
          {
            id: 1,
            name: "Cloud Datacenter Inc",
            buckets: { current: 12000.0, days_1_30: 8000.0, days_31_60: 0.0, days_61_90: 0.0, days_over_90: 0.0, total: 20000.0 },
            outstanding_count: 2,
          },
          {
            id: 2,
            name: "Office Space Holdings",
            buckets: { current: 8000.0, days_1_30: 2000.0, days_31_60: 5000.0, days_61_90: 0.0, days_over_90: 0.0, total: 15000.0 },
            outstanding_count: 1,
          },
        ],
        totals: { current: 20000.0, days_1_30: 10000.0, days_31_60: 5000.0, days_61_90: 0.0, days_over_90: 0.0, total: 35000.0 },
        total_open_count: 3,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/ap-aging${qs ? "?" + qs : ""}`);
  },

  // ==========================================
  // Story 7.3: Controlled Exports & Scheduled Delivery
  // ==========================================
  async exportReport(payload) {
    if (_isMock()) {
      if (!FinanceMockState.reportExportAudits) FinanceMockState.reportExportAudits = [];
      const ext = payload.format === "xlsx" ? "xlsx" : (payload.format === "pdf" ? "pdf" : "csv");
      const fileName = `${payload.report_key}_export_${new Date().toISOString().slice(0, 10)}.${ext}`;
      const audit = {
        id: Date.now(),
        report_key: payload.report_key,
        export_format: payload.format,
        user_email: "admin@hrflow.test",
        row_count: 24,
        file_name: fileName,
        filters: payload.filters || {},
        created_at: new Date().toISOString(),
      };
      FinanceMockState.reportExportAudits.unshift(audit);

      const mime = ext === "xlsx"
        ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        : (ext === "pdf" ? "application/pdf" : "text/csv;charset=utf-8;");
      const dummyContent = ext === "csv"
        ? `# Report: ${payload.report_key}\n# Generated: ${new Date().toISOString()}\nAccount,Amount\nTotal,10000\n`
        : "HRFlow Mock Binary Export Content";
      const blob = new Blob([dummyContent], { type: mime });
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
      return { success: true, file_name: fileName };
    }

    const res = await fetch(`${API_BASE_URL}/api/finance/reports/export`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      credentials: "include",
      body: JSON.stringify(payload),
    });

    if (res.status === 401) {
      if (typeof forceSessionExpiredLogout === "function") forceSessionExpiredLogout();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!res.ok) {
      let detail = `Export failed (${res.status})`;
      try {
        const data = await res.json();
        detail = data.detail || data.error || detail;
      } catch (_) {}
      throw new Error(detail);
    }

    let fileName = `${payload.report_key}_export.${payload.format}`;
    const disp = res.headers.get("Content-Disposition");
    if (disp && disp.includes("filename=")) {
      const m = disp.match(/filename="?([^"]+)"?/);
      if (m && m[1]) fileName = m[1];
    }

    const blob = await res.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = fileName;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
    return { success: true, file_name: fileName };
  },

  async downloadAccountantSheet(year) {
    const fallbackName = `accountant-sheet-${year}.xlsx`;
    const save = (blob, fileName) => {
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
      return { success: true, file_name: fileName };
    };

    if (_isMock()) {
      if (!FinanceMockState.reportExportAudits) FinanceMockState.reportExportAudits = [];
      FinanceMockState.reportExportAudits.unshift({
        id: Date.now(),
        report_key: "accountant_sheet",
        export_format: "xlsx",
        user_email: "admin@hrflow.test",
        row_count: 24,
        file_name: fallbackName,
        filters: { year },
        created_at: new Date().toISOString(),
      });
      const mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
      return save(new Blob(["HRFlow Mock Binary Export Content"], { type: mime }), fallbackName);
    }

    const res = await fetch(`${API_BASE_URL}/api/finance/reports/accountant-sheet?year=${encodeURIComponent(year)}`, {
      credentials: "include",
    });
    if (res.status === 401) {
      if (typeof forceSessionExpiredLogout === "function") forceSessionExpiredLogout();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!res.ok) {
      let detail = `Export failed (${res.status})`;
      try {
        const data = await res.json();
        detail = data.detail || data.error || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    const match = (res.headers.get("Content-Disposition") || "").match(/filename="?([^"]+)"?/);
    return save(await res.blob(), match ? match[1] : fallbackName);
  },

  // The Egypt income report as an Excel file (D-070). The server audits every download.
  async downloadIncomeBySource(params) {
    const fileName = `egypt-income-${params.date_from}_to_${params.date_to}.xlsx`;
    const save = (blob, name) => {
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
      return { success: true, file_name: name };
    };
    if (_isMock()) {
      if (!FinanceMockState.reportExportAudits) FinanceMockState.reportExportAudits = [];
      FinanceMockState.reportExportAudits.unshift({ id: Date.now(), report_key: "income_by_source", export_format: "xlsx", user_email: "admin@hrflow.test", row_count: 0, file_name: fileName, filters: { ...params, currency: "ALL" }, created_at: new Date().toISOString() });
      return save(new Blob(["HRFlow Mock Binary Export Content"], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }), fileName);
    }
    const qs = new URLSearchParams({ date_from: params.date_from, date_to: params.date_to, currency: "ALL" }).toString();
    const res = await fetch(`${API_BASE_URL}/api/finance/reports/income-by-source/export?${qs}`, { credentials: "include" });
    if (res.status === 401) {
      if (typeof forceSessionExpiredLogout === "function") forceSessionExpiredLogout();
      throw new Error("Session expired. Please sign in again.");
    }
    if (!res.ok) {
      let detail = `Export failed (${res.status})`;
      try { const data = await res.json(); detail = data.detail || data.error || detail; } catch (_) {}
      throw new Error(detail);
    }
    const match = (res.headers.get("Content-Disposition") || "").match(/filename="?([^"]+)"?/);
    return save(await res.blob(), match ? match[1] : fileName);
  },

  async getExportAudits(reportKey, limit = 50) {
    if (_isMock()) {
      let list = [...(FinanceMockState.reportExportAudits || [])];
      if (reportKey) list = list.filter((a) => a.report_key === reportKey);
      return list.slice(0, limit);
    }
    const params = new URLSearchParams();
    if (reportKey) params.set("report_key", reportKey);
    if (limit) params.set("limit", limit);
    return apiRequest("GET", `/api/finance/reports/export-audits?${params.toString()}`);
  },

  async getReportSchedules(reportKey) {
    if (_isMock()) {
      let list = [...(FinanceMockState.reportSchedules || [])];
      if (reportKey) list = list.filter((s) => s.report_key === reportKey);
      return list;
    }
    const qs = reportKey ? `?report_key=${encodeURIComponent(reportKey)}` : "";
    return apiRequest("GET", `/api/finance/reports/schedules${qs}`);
  },

  async createReportSchedule(payload) {
    if (_isMock()) {
      if (!FinanceMockState.reportSchedules) FinanceMockState.reportSchedules = [];
      const newSched = {
        id: Date.now(),
        report_key: payload.report_key,
        report_title: payload.report_title || payload.report_key,
        frequency: payload.frequency || "monthly",
        recipients: Array.isArray(payload.recipients) ? payload.recipients : (payload.recipients || "").split(",").map(e => e.trim()).filter(Boolean),
        export_format: payload.export_format || "xlsx",
        filters: payload.filters || {},
        is_active: true,
        created_by: "admin@hrflow.test",
        created_at: new Date().toISOString(),
      };
      FinanceMockState.reportSchedules.unshift(newSched);
      return newSched;
    }
    return apiRequest("POST", "/api/finance/reports/schedules", payload);
  },

  async deleteReportSchedule(scheduleId) {
    if (_isMock()) {
      if (FinanceMockState.reportSchedules) {
        FinanceMockState.reportSchedules = FinanceMockState.reportSchedules.filter(
          (s) => s.id !== parseInt(scheduleId, 10)
        );
      }
      return { success: true, id: scheduleId };
    }
    return apiRequest("DELETE", `/api/finance/reports/schedules/${scheduleId}`);
  },

  // ==========================================
  // FUX-419: Compensation Spend & Variance Reporting
  // ==========================================
  async getEmployeeCompensationReport(employeeId, params = {}) {
    if (_isMock()) {
      return {
        employee_id: employeeId,
        employee_name: "Sarah Jenkins",
        department: "Engineering",
        start_date: params.start_date || "2026-09-01",
        end_date: params.end_date || "2026-10-31",
        currency: params.currency || "USD",
        by_compensation_type: {
          external_usd: 6000.0,
          internal_usd_cash: 3000.0,
          commission_sales: 500.0,
          bonus: 200.0,
        },
        total_external: 6000.0,
        total_internal: 3000.0,
        total_commission: 500.0,
        total_bonus: 200.0,
        grand_total: 9700.0,
        payroll_runs_count: 2,
        lines: [
          { id: 101, payroll_run_id: 1, period_label: "2026-09", compensation_type: "external_usd", base_salary: 3000.0, allowances_total: 0.0, deductions_total: 0.0, tax_amount: 0.0, net_pay: 3000.0, employer_cost_extra: 0.0, payment_status: "paid", paid_at: "2026-09-30T10:00:00Z" },
          { id: 102, payroll_run_id: 1, period_label: "2026-09", compensation_type: "internal_usd_cash", base_salary: 1500.0, allowances_total: 0.0, deductions_total: 75.0, tax_amount: 150.0, net_pay: 1275.0, employer_cost_extra: 180.0, payment_status: "paid", paid_at: "2026-09-30T10:00:00Z" },
          { id: 103, payroll_run_id: 1, period_label: "2026-09", compensation_type: "commission_sales", base_salary: 500.0, allowances_total: 0.0, deductions_total: 25.0, tax_amount: 50.0, net_pay: 425.0, employer_cost_extra: 60.0, payment_status: "paid", paid_at: "2026-09-30T10:00:00Z" },
          { id: 104, payroll_run_id: 2, period_label: "2026-10", compensation_type: "external_usd", base_salary: 3000.0, allowances_total: 0.0, deductions_total: 0.0, tax_amount: 0.0, net_pay: 3000.0, employer_cost_extra: 0.0, payment_status: "pending", paid_at: null },
          { id: 105, payroll_run_id: 2, period_label: "2026-10", compensation_type: "internal_usd_cash", base_salary: 1500.0, allowances_total: 0.0, deductions_total: 75.0, tax_amount: 150.0, net_pay: 1275.0, employer_cost_extra: 180.0, payment_status: "pending", paid_at: null },
          { id: 106, payroll_run_id: 2, period_label: "2026-10", compensation_type: "bonus", base_salary: 200.0, allowances_total: 0.0, deductions_total: 10.0, tax_amount: 20.0, net_pay: 170.0, employer_cost_extra: 24.0, payment_status: "pending", paid_at: null },
        ],
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/compensation/employee/${employeeId}${qs ? "?" + qs : ""}`);
  },

  async getCompanyCompensationReport(params = {}) {
    if (_isMock()) {
      return {
        start_date: params.start_date || "2026-09-01",
        end_date: params.end_date || "2026-10-31",
        currency: params.currency || "USD",
        by_compensation_type: {
          external_usd: 12000.0,
          internal_usd_cash: 7000.0,
          commission_sales: 1500.0,
          bonus: 600.0,
        },
        total_external: 12000.0,
        total_internal: 7000.0,
        total_commission: 1500.0,
        total_bonus: 600.0,
        grand_total: 21100.0,
        total_headcount: 3,
        payroll_runs_count: 2,
        employees: [
          { employee_id: 1, employee_name: "Sarah Jenkins", department: "Engineering", by_compensation_type: { external_usd: 6000.0, internal_usd_cash: 3000.0, commission_sales: 500.0, bonus: 200.0 }, total_external: 6000.0, total_internal: 3000.0, total_commission: 500.0, total_bonus: 200.0, grand_total: 9700.0, lines_count: 6 },
          { employee_id: 2, employee_name: "Marcus Vance", department: "Sales", by_compensation_type: { external_usd: 4000.0, internal_usd_cash: 2000.0, commission_sales: 1000.0, bonus: 400.0 }, total_external: 4000.0, total_internal: 2000.0, total_commission: 1000.0, total_bonus: 400.0, grand_total: 7400.0, lines_count: 6 },
          { employee_id: 3, employee_name: "Elena Rostova", department: "Operations", by_compensation_type: { external_usd: 2000.0, internal_usd_cash: 2000.0 }, total_external: 2000.0, total_internal: 2000.0, total_commission: 0.0, total_bonus: 0.0, grand_total: 4000.0, lines_count: 4 },
        ],
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/compensation/company${qs ? "?" + qs : ""}`);
  },

  async getWithholdingCreditsReport(params = {}) {
    if (_isMock()) {
      const groups = {};
      const invoices = (root.FinanceMockState && root.FinanceMockState.invoices) || [];
      ((root.FinanceMockState && root.FinanceMockState.payments) || [])
        .filter((p) => p.related_invoice_id && !p.is_reversed && (p.withheld_amount || 0) > 0)
        .filter((p) => (!params.currency || params.currency === "ALL" || p.currency === params.currency))
        .filter((p) => (!params.start_date || p.payment_date >= params.start_date) && (!params.end_date || p.payment_date <= params.end_date))
        .forEach((p) => {
          const inv = invoices.find((i) => i.id === p.related_invoice_id) || {};
          const month = String(p.payment_date).slice(0, 7);
          const key = `${inv.customer_id}|${month}|${p.currency}`;
          const g = groups[key] || (groups[key] = { customer_id: inv.customer_id || null, customer_name: inv.customer_name || "Unknown customer", month, currency: p.currency, withheld_amount: 0, receipts: 0, invoice_numbers: [] });
          g.withheld_amount = round(g.withheld_amount + p.withheld_amount, 2);
          g.receipts += 1;
          if (inv.invoice_number && !g.invoice_numbers.includes(inv.invoice_number)) g.invoice_numbers.push(inv.invoice_number);
        });
      const items = Object.values(groups).sort((a, b) => a.month.localeCompare(b.month) || a.customer_name.localeCompare(b.customer_name));
      return { start_date: params.start_date || null, end_date: params.end_date || null, currency: params.currency || "USD", total_withheld: round(items.reduce((s, g) => s + g.withheld_amount, 0), 2), items };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/withholding-credits${qs ? "?" + qs : ""}`);
  },

  async getStatutoryRemittedReport(params = {}) {
    if (_isMock()) {
      return {
        start_date: params.start_date || "2026-09-01",
        end_date: params.end_date || "2026-10-31",
        currency: params.currency || "USD",
        total_remitted: 3450.0,
        by_obligation_type: {
          income_tax: 1500.0,
          social_insurance_employee: 750.0,
          social_insurance_employer: 1200.0,
        },
        by_period: {
          "2026-09": 3450.0,
        },
        items: [
          { id: 1, period: "2026-09", obligation_type: "income_tax", amount_remitted: 1500.0, amount_accrued: 1500.0, currency: "USD", status: "remitted", due_date: "2026-10-15", source_type: "payroll_run", source_id: 1, notes: "Payroll 2026-09 - Salary Income Tax Withheld" },
          { id: 2, period: "2026-09", obligation_type: "social_insurance_employee", amount_remitted: 750.0, amount_accrued: 750.0, currency: "USD", status: "remitted", due_date: "2026-10-15", source_type: "payroll_run", source_id: 1, notes: "Payroll 2026-09 - Employee Social Insurance" },
          { id: 3, period: "2026-09", obligation_type: "social_insurance_employer", amount_remitted: 1200.0, amount_accrued: 1200.0, currency: "USD", status: "remitted", due_date: "2026-10-15", source_type: "payroll_run", source_id: 1, notes: "Payroll 2026-09 - Employer Social Insurance" },
        ],
        obligations_count: 3,
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/statutory/remitted${qs ? "?" + qs : ""}`);
  },

  async getPayableStatusReport(params = {}) {
    if (_isMock()) {
      return {
        period: params.period || "2026-09",
        start_date: params.start_date || null,
        end_date: params.end_date || null,
        employee_id: params.employee_id ? parseInt(params.employee_id, 10) : null,
        currency: params.currency || "USD",
        flows: [
          { flow_type: "external_transfer", label: "External Wire Transfers", pending_amount: 0.0, settled_amount: 6000.0, total_amount: 6000.0, status: "settled" },
          { flow_type: "internal_cash", label: "Internal Cash Payroll", pending_amount: 0.0, settled_amount: 3500.0, total_amount: 3500.0, status: "settled" },
          { flow_type: "tax_obligation", label: "Income Tax Obligations", pending_amount: 0.0, settled_amount: 1500.0, total_amount: 1500.0, status: "settled" },
          { flow_type: "insurance_obligation", label: "Social Insurance Obligations", pending_amount: 1950.0, settled_amount: 0.0, total_amount: 1950.0, status: "pending" },
        ],
        total_pending: 1950.0,
        total_settled: 11000.0,
        grand_total: 12950.0,
        employee_breakdown: [
          { employee_id: 1, employee_name: "Sarah Jenkins", department: "Engineering", external_pending: 0.0, external_settled: 3000.0, internal_pending: 0.0, internal_settled: 1700.0, tax_pending: 0.0, tax_settled: 200.0, insurance_pending: 289.0, insurance_settled: 0.0, total_pending: 289.0, total_settled: 4900.0 },
          { employee_id: 2, employee_name: "Marcus Vance", department: "Sales", external_pending: 0.0, external_settled: 2000.0, internal_pending: 0.0, internal_settled: 1100.0, tax_pending: 0.0, tax_settled: 140.0, insurance_pending: 202.0, insurance_settled: 0.0, total_pending: 202.0, total_settled: 3240.0 },
          { employee_id: 3, employee_name: "Elena Rostova", department: "Operations", external_pending: 0.0, external_settled: 1000.0, internal_pending: 0.0, internal_settled: 700.0, tax_pending: 0.0, tax_settled: 90.0, insurance_pending: 130.0, insurance_settled: 0.0, total_pending: 130.0, total_settled: 1790.0 },
        ],
      };
    }
    const qs = new URLSearchParams(params).toString();
    return apiRequest("GET", `/api/finance/reports/payroll/payable-status${qs ? "?" + qs : ""}`);
  },


  // ==========================================
  };

  root.FinanceReportsApi = FinanceReportsApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceReportsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceReportsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/dashboard-api.js
 * Finance API - Dashboard & Activity domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.attentionReviewed) {
    FinanceMockState.attentionReviewed = new Set();
  }

  // Mock mirror of the Overseas book view (X2, D-028): the worked example from plan 23, USD only.
  const _overseasSummary = (base, params) => {
    const cur = String(params.currency || "USD").toUpperCase();
    const usd = cur === "USD";
    const revenue = usd ? 14000.0 : 0.0;
    const spend = usd ? 3345.0 : 0.0;
    const net = Math.round((revenue - spend) * 100) / 100;
    const balance = usd ? 30000.0 : 0.0;
    const margin = revenue > 0 ? Math.round((net / revenue) * 1000) / 10 : null;
    const out = JSON.parse(JSON.stringify(base));
    Object.assign(out, { balance, revenue_mtd: revenue, cost_mtd: spend, net_mtd: net, margin_pct: margin, margin_valid: revenue > 0, book: "overseas",
      by_currency: [], inter_book_lines: usd ? [{ currency: "USD", side: "transfer_out", label: "Transferred to local entity", amount: 5000.0 }] : [] });
    if (out.kpis) {
      if (out.kpis.total_cash) out.kpis.total_cash.value = balance;
      if (out.kpis.revenue) out.kpis.revenue.value = revenue;
      if (out.kpis.operating_spend) out.kpis.operating_spend.value = spend;
      if (out.kpis.net_result) out.kpis.net_result.value = net;
      if (out.kpis.operating_margin) { out.kpis.operating_margin.value = margin; out.kpis.operating_margin.is_valid = revenue > 0; }
    }
    return out;
  };

  const FinanceDashboardApi = {
async getFinanceSummary(params = {}) {
    params = _withBook(params, "dashboard");
    if (_isMock() && params.book === "overseas") {
      const base = await FinanceDashboardApi.getFinanceSummary({ ...params, book: "local" });
      return _overseasSummary(base, params);
    }
    if (_isMock()) {
      const period = (params.period || "MTD").toUpperCase();
      const basis = (params.basis || "cash").toLowerCase();
      const currency = (params.currency || "USD").toUpperCase();
      const entity = (params.entity || "all").toLowerCase();

      let accounts = [...(FinanceMockState.accounts || [])];
      if (currency !== "ALL") {
        accounts = accounts.filter((a) => (a.currency || "USD").toUpperCase() === currency);
      }

      let balance = 245000.0;
      if (currency === "EGP") {
        balance = 470000.0;
      } else if (currency === "ALL") {
        balance = 715000.0;
      }

      let revenue = 0;
      let cost = 0;

      if (basis === "accrual") {
        let invs = [...(FinanceMockState.invoices || [])].filter((i) => i.status !== "void" && i.status !== "draft");
        if (currency !== "ALL") invs = invs.filter((i) => (i.currency || "USD").toUpperCase() === currency);
        revenue = invs.reduce((acc, i) => acc + (i.subtotal || i.total || 0), 0) || 30000.0;

        let bills = [...(FinanceMockState.bills || [])].filter((b) => b.status !== "void");
        if (currency !== "ALL") bills = bills.filter((b) => (b.currency || "USD").toUpperCase() === currency);
        cost = bills.reduce((acc, b) => acc + (b.total || 0), 0) || 10000.0;
      } else {
        if (currency === "EGP") {
          revenue = 0.0;
          cost = 0.0;
        } else {
          revenue = 48200.0;
          cost = 31400.0;
        }
      }

      const net = Math.round((revenue - cost) * 100) / 100;
      const marginValid = revenue > 0;
      const marginPct = marginValid ? Math.round((net / revenue) * 1000) / 10 : null;
      const displayCurrency = currency;
      const isAll = currency === "ALL";
      const note = basis === "accrual" ? "Partial: excludes payroll, statutory and bank fees" : null;
      // D-026: "All currencies" shows one figure per currency and no converted total
      const byCurrency = isAll ? [
        { currency: "EGP", balance: 470000.0, revenue: 0.0, cost: 0.0, net: 0.0, margin_pct: null, margin_valid: false },
        { currency: "USD", balance: 245000.0, revenue, cost, net, margin_pct: marginPct, margin_valid: marginValid },
      ] : [];

      return {
        balance: isAll ? null : (balance || 245000.0),
        revenue_mtd: isAll ? null : revenue,
        cost_mtd: isAll ? null : cost,
        net_mtd: isAll ? null : net,
        margin_pct: isAll ? null : marginPct,
        margin_valid: isAll ? false : marginValid,
        by_currency: byCurrency,
        basis_note: note,
        currency: displayCurrency,
        base_currency: displayCurrency,
        period: period,
        basis: basis,
        entity: entity,
        conversion_policy: currency === "ALL"
          ? "One column per currency, side by side. Currencies are never added together and no converted total is shown."
          : `Filtered strictly to ${currency} accounts and transactions (1:1 single currency).`,
        data_scope: `${entity}_${currency.toLowerCase()}`,
        open_invoices_count: (FinanceMockState.invoices || []).filter((i) => i.status === "sent" || i.status === "draft").length,
        unpaid_bills_count: (FinanceMockState.bills || []).filter((b) => ["approved", "scheduled", "partially_paid"].includes(b.status)).length,
        active_subscriptions_count: (FinanceMockState.subscriptions || []).filter((s) => s.is_active).length,
        generated_at: new Date().toISOString(),
        kpis: {
          total_cash: {
            id: "statFinanceBalance",
            value: balance || 245000.0,
            currency: displayCurrency,
            label: "Total Cash Balance",
            period: "Current (Real-time)",
            definition: "Consolidated book cash balance across all active bank and cash accounts matching scope.",
            formula: "SUM(finance_bank_accounts.current_balance WHERE is_active=True)",
            source_coverage: `${accounts.length} active bank & cash accounts`,
            drilldown_section: "finance-accounts",
            drilldown_filter: { is_active: "true" },
          },
          revenue: {
            id: "statFinanceRevenue",
            value: revenue,
            currency: displayCurrency,
            label: `Revenue (${period})`,
            period: period,
            definition: basis === "cash" ? "Actual cash inflows received and categorized as revenue" : "Recognized revenue from all non-void sales invoices issued in period",
            formula: basis === "cash" ? "SUM(ledger_inflows WHERE source!='transfer')" : "SUM(sales_invoices.total WHERE status NOT IN ('void', 'draft'))",
            source_coverage: basis === "cash" ? "Bank & cash ledger transactions" : "Sales invoices register",
            drilldown_section: basis === "cash" ? "finance-transactions" : "finance-invoices",
            drilldown_filter: basis === "cash" ? { direction: "in" } : { status: "all" },
          },
          operating_spend: {
            id: "statFinanceCost",
            value: cost,
            currency: displayCurrency,
            label: `Operating Expenses (${period})`,
            period: period,
            definition: basis === "cash" ? "Actual cash outflows paid for expenses, bills, and charges" : "Recognized costs from all non-void vendor bills issued in period",
            formula: basis === "cash" ? "SUM(ledger_outflows WHERE source!='transfer')" : "SUM(bills.total WHERE status!='void')",
            source_coverage: basis === "cash" ? "Bank & cash ledger transactions" : "Vendor bills register",
            drilldown_section: basis === "cash" ? "finance-transactions" : "finance-bills",
            drilldown_filter: basis === "cash" ? { direction: "out" } : { status: "all" },
          },
          net_result: {
            id: "statFinanceNet",
            value: net,
            currency: displayCurrency,
            label: `Net Operating Result (${period})`,
            period: period,
            definition: "Net operating difference: Revenue minus Operating Expenses for the period.",
            formula: "Revenue - Operating Expenses",
            source_coverage: basis === "cash" ? "Ledger operating delta" : "Invoices minus Bills",
            drilldown_section: "finance-reports",
            drilldown_filter: {},
          },
          operating_margin: {
            id: "statFinanceMargin",
            value: marginPct,
            is_valid: marginValid,
            unit: "%",
            label: `Operating Margin (${period})`,
            period: period,
            definition: marginValid ? "Operating profitability percentage: (Net Result / Revenue) * 100." : "Margin is undefined when Revenue is zero or negative.",
            formula: "(Net Operating Result / Revenue) * 100",
            source_coverage: "Derived from Revenue and Spend",
            drilldown_section: "finance-reports",
            drilldown_filter: {},
          },
        },
      };
    }
    let url = "/api/finance/reports/summary";
    if (params && Object.keys(params).length > 0) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },
  async getDashboardSummary(params = {}) {
    return this.getFinanceSummary(params);
  },

  async getAttentionQueue(params = {}) {
    params = _withBook(params, "dashboard");
    if (_isMock()) {
      const severity = (params.severity || "all").toLowerCase();
      const itemType = (params.item_type || params.type || "all").toLowerCase();
      const search = (params.search || "").toLowerCase();
      const includeReviewed = params.include_reviewed === true || params.include_reviewed === "true";

      const reviewedSet = FinanceMockState.attentionReviewed || new Set();

      const allMockItems = [
        {
          id: "rec-inv-1",
          deduplication_key: "invoice:1:overdue",
          type: "overdue_receivable",
          severity: "urgent",
          severity_label: "Urgent",
          title: "Overdue Invoice: INV-2026-001",
          description: "Invoice INV-2026-001 to Apex Health Partners is overdue by 13 days. Outstanding balance: $12,500.00 USD.",
          counterparty: "Apex Health Partners",
          amount: 12500.0,
          currency: "USD",
          due_date: "2026-09-01",
          due_state: "overdue",
          due_state_label: "Overdue by 13d",
          owner: "billing@apexhealth.com",
          target_route: "a-finance-invoices",
          target_id: 1,
          target_filter: { status: "overdue", invoice_id: 1 },
          permission: "finance.invoice.read",
          priority_score: 95,
          can_resolve: true,
          can_mark_reviewed: true,
          is_reviewed: reviewedSet.has("invoice:1:overdue"),
          created_at: "2026-09-01T08:00:00",
        },
        {
          id: "bill-1",
          deduplication_key: "bill:1:due",
          type: "bill_due",
          severity: "urgent",
          severity_label: "Urgent",
          title: "Overdue Bill: BILL-2026-001",
          description: "Bill BILL-2026-001 from Amazon Web Services is overdue by 5 days. Payable balance: $4,200.00 USD.",
          counterparty: "Amazon Web Services",
          amount: 4200.0,
          currency: "USD",
          due_date: "2026-09-08",
          due_state: "overdue",
          due_state_label: "Overdue by 5d",
          owner: "aws-receivables@amazon.com",
          target_route: "a-finance-bills",
          target_id: 1,
          target_filter: { bill_id: 1 },
          permission: "finance.bill.read",
          priority_score: 88,
          can_resolve: true,
          can_mark_reviewed: true,
          is_reviewed: reviewedSet.has("bill:1:due"),
          created_at: "2026-09-01T08:00:00",
        },
        {
          id: "cash-acc-4",
          deduplication_key: "account:4:negative_balance",
          type: "negative_cash",
          severity: "urgent",
          severity_label: "Urgent",
          title: "Negative Balance: Cairo Office Petty Cash Drawer",
          description: "Petty cash drawer has an overdraft balance of 2,500.00 EGP. Replenishment transfer required.",
          counterparty: "Cairo Office Petty Cash",
          amount: 2500.0,
          currency: "EGP",
          due_date: "2026-09-13",
          due_state: "immediate",
          due_state_label: "Action Required (Overdraft)",
          owner: null,
          target_route: "a-finance-accounts",
          target_id: 4,
          target_filter: { is_active: "true" },
          permission: "finance.account.read",
          priority_score: 110,
          can_resolve: true,
          can_mark_reviewed: true,
          is_reviewed: reviewedSet.has("account:4:negative_balance"),
          created_at: "2026-09-10T12:00:00",
        },
        {
          id: "transfer-1",
          deduplication_key: "transfer:1:incomplete",
          type: "pending_approval",
          severity: "warning",
          severity_label: "Warning",
          title: "Incomplete Transfer #1",
          description: "Transfer of $50,000.00 USD from Voyance Operating USD to Voyance Treasury Reserve has confirmed leg 'from_only'. Second leg requires confirmation.",
          counterparty: "Voyance Operating USD → Treasury Reserve",
          amount: 50000.0,
          currency: "USD",
          due_date: "2026-09-12",
          due_state: "pending_review",
          due_state_label: "Pending Second Leg",
          owner: "finance.admin@example.com",
          target_route: "a-finance-transfers",
          target_id: 1,
          target_filter: { transfer_id: 1 },
          permission: "finance.account.read",
          priority_score: 75,
          can_resolve: true,
          can_mark_reviewed: true,
          is_reviewed: reviewedSet.has("transfer:1:incomplete"),
          created_at: "2026-09-12T15:30:00",
        },
        {
          id: "stmt-1",
          deduplication_key: "statement:1:unmatched",
          type: "unreconciled_statement",
          severity: "warning",
          severity_label: "Warning",
          title: "Unreconciled Statement: JPMorgan Chase (2026-08)",
          description: "Statement import for 2026-08 contains 3 unmatched statement lines requiring ledger matching.",
          counterparty: "JPMorgan Chase",
          amount: 3850.0,
          currency: "USD",
          due_date: "2026-09-01",
          due_state: "needs_reconciliation",
          due_state_label: "3 Unmatched Lines",
          owner: null,
          target_route: "a-finance-statements",
          target_id: 1,
          target_filter: { import_id: 1 },
          permission: "finance.account.read",
          priority_score: 65,
          can_resolve: true,
          can_mark_reviewed: true,
          is_reviewed: reviewedSet.has("statement:1:unmatched"),
          created_at: "2026-09-01T14:00:00",
        },
      ];

      let filtered = allMockItems.filter((it) => {
        if (!includeReviewed && it.is_reviewed) return false;
        if (severity !== "all" && it.severity !== severity) return false;
        if (itemType !== "all" && it.type !== itemType) return false;
        if (search) {
          const s = search.toLowerCase();
          const match =
            it.title.toLowerCase().includes(s) ||
            it.description.toLowerCase().includes(s) ||
            (it.counterparty && it.counterparty.toLowerCase().includes(s));
          if (!match) return false;
        }
        return true;
      });

      filtered.sort((a, b) => b.priority_score - a.priority_score);

      const urgentCount = filtered.filter((i) => i.severity === "urgent").length;
      const warningCount = filtered.filter((i) => i.severity === "warning").length;
      const infoCount = filtered.filter((i) => i.severity === "info").length;

      const currencyTotals = {};
      filtered.forEach((it) => {
        if (it.amount && it.currency) {
          currencyTotals[it.currency] = round((currencyTotals[it.currency] || 0) + it.amount, 2);
        }
      });

      return {
        total_count: filtered.length,
        urgent_count: urgentCount,
        warning_count: warningCount,
        info_count: infoCount,
        total_amount_by_currency: currencyTotals,
        items: filtered,
        generated_at: new Date().toISOString(),
      };
    }

    let url = "/api/finance/reports/attention-queue";
    if (params && Object.keys(params).length > 0) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },

  async reviewAttentionItem(itemKey, payload = {}) {
    if (_isMock()) {
      if (!FinanceMockState.attentionReviewed) {
        FinanceMockState.attentionReviewed = new Set();
      }
      FinanceMockState.attentionReviewed.add(itemKey);
      return { success: true, deduplication_key: itemKey, status: payload.status || "reviewed" };
    }
    const encodedKey = encodeURIComponent(itemKey);
    return apiRequest("POST", `/api/finance/reports/attention-queue/${encodedKey}/review`, payload);
  },

  async getCashForecast(params = {}) {
    params = _withBook(params, "dashboard");
    if (_isMock()) {
      const currency = (params.currency || "all").toUpperCase();
      const horizonDays = parseInt(params.horizon_days || "90", 10);
      const includeExpected = params.include_expected !== false && params.include_expected !== "false";

      let rawAccounts = (FinanceMockState.accounts || []).filter((a) => !params.book || params.book === "consolidated" || a.book_code === params.book);
      if (currency !== "ALL") {
        rawAccounts = rawAccounts.filter((a) => (a.currency || "").toUpperCase() === currency);
      }

      const cheques = FinanceMockState.cheques || [];
      const transfers = FinanceMockState.transfers || [];

      let totalCurrentCash = 0;
      const currentCashByCurrency = {};

      const accounts = rawAccounts.map((acc) => {
        const bookBal = round(acc.current_balance || 0, 2);
        const curr = (acc.currency || "USD").toUpperCase();
        currentCashByCurrency[curr] = round((currentCashByCurrency[curr] || 0) + bookBal, 2);
        totalCurrentCash = round(totalCurrentCash + bookBal, 2);

        // Uncleared issued cheques
        let uncleared = 0;
        cheques.forEach((chq) => {
          if (chq.account_id === acc.id && chq.status === "issued") {
            uncleared += (chq.amount || 0);
          }
        });
        uncleared = round(uncleared, 2);

        // Pending outgoing transfers
        let pending = 0;
        transfers.forEach((tr) => {
          if (tr.from_account_id === acc.id && tr.confirmed_leg !== "both") {
            pending += (tr.from_amount || 0);
          }
        });
        pending = round(pending, 2);

        const availableBal = round(bookBal - uncleared - pending, 2);
        const reconciledBal = bookBal > 0 ? round(bookBal * 0.95, 2) : bookBal;

        return {
          account_id: acc.id,
          account_name: acc.account_name,
          bank_name: acc.bank_name,
          account_type: acc.account_type || "bank",
          currency: acc.currency,
          book_balance: bookBal,
          available_balance: availableBal,
          reconciled_balance: reconciledBal,
          uncleared_cheques_amount: uncleared,
          pending_transfers_amount: pending,
          is_active: acc.is_active,
        };
      });

      // Obligations
      const obligations = [];
      const todayStr = "2026-09-13";
      const today = new Date("2026-09-13T00:00:00");

      // (a) Invoices
      (FinanceMockState.invoices || []).forEach((inv) => {
        if (["void", "draft"].includes((inv.status || "").toLowerCase())) return;
        if (currency !== "ALL" && (inv.currency || "").toUpperCase() !== currency) return;
        const total = inv.total || 0;
        const paid = (inv.payments || []).reduce((s, p) => s + (p.amount || 0), 0);
        const bal = round(total - paid, 2);
        if (bal <= 0) return;

        const isOverdue = inv.due_date && inv.due_date < todayStr;
        obligations.push({
          id: `inflow-inv-${inv.id}`,
          entity_type: "invoice",
          entity_id: inv.id,
          reference: inv.invoice_number,
          counterparty: inv.customer_name || "Customer",
          type: "inflow",
          amount: bal,
          currency: inv.currency,
          due_date: isOverdue ? todayStr : (inv.due_date || todayStr),
          status: isOverdue ? "expected" : "confirmed",
          certainty: isOverdue ? "overdue" : "contractual",
          target_route: "a-finance-invoices",
          notes: `Sales Invoice balance: ${bal.toLocaleString()} ${inv.currency}`,
        });
      });

      // (b) Bills
      (FinanceMockState.bills || []).forEach((bill) => {
        if (["void", "draft"].includes((bill.status || "").toLowerCase())) return;
        if (currency !== "ALL" && (bill.currency || "").toUpperCase() !== currency) return;
        const total = bill.total || 0;
        const paid = (bill.payments || []).reduce((s, p) => s + (p.amount || 0), 0);
        const bal = round(total - paid, 2);
        if (bal <= 0) return;

        const isOverdue = bill.due_date && bill.due_date < todayStr;
        obligations.push({
          id: `outflow-bill-${bill.id}`,
          entity_type: "bill",
          entity_id: bill.id,
          reference: bill.bill_number,
          counterparty: bill.vendor_name || "Vendor",
          type: "outflow",
          amount: bal,
          currency: bill.currency,
          due_date: isOverdue ? todayStr : (bill.due_date || todayStr),
          status: "confirmed",
          certainty: isOverdue ? "overdue" : "contractual",
          target_route: "a-finance-bills",
          notes: `Vendor payable balance: ${bal.toLocaleString()} ${bill.currency}`,
        });
      });

      // (c) Subscriptions
      if (includeExpected) {
        (FinanceMockState.subscriptions || []).forEach((sub) => {
          if (!sub.is_active) return;
          if (currency !== "ALL" && (sub.currency || "").toUpperCase() !== currency) return;
          const amt = round(sub.amount || 0, 2);
          if (amt <= 0) return;

          [0, 1, 2].forEach((cycle) => {
            const d = new Date(today);
            d.setDate(d.getDate() + 15 + cycle * 30);
            const cycleDateStr = d.toISOString().split("T")[0];
            obligations.push({
              id: `outflow-sub-${sub.id}-c${cycle}`,
              entity_type: "subscription",
              entity_id: sub.id,
              reference: `${sub.name} (Renewal #${cycle + 1})`,
              counterparty: sub.vendor_name || sub.name,
              type: "outflow",
              amount: amt,
              currency: sub.currency,
              due_date: cycleDateStr,
              status: "expected",
              certainty: "estimated",
              target_route: "a-finance-spend",
              notes: `Recurring ${sub.billing_cycle || "monthly"} subscription charge`,
            });
          });
        });
      }

      // Horizons calculations
      const horizonsMeta = [
        { key: "30_days", days: 30, label: "Next 30 Days", minDays: 0, maxDays: 30 },
        { key: "60_days", days: 60, label: "31 - 60 Days", minDays: 31, maxDays: 60 },
        { key: "90_days", days: 90, label: "61 - 90 Days", minDays: 61, maxDays: 90 },
      ];

      let runningCash = totalCurrentCash;
      const horizons = {};

      horizonsMeta.forEach((h) => {
        let confIn = 0;
        let expIn = 0;
        let confOut = 0;
        let expOut = 0;

        obligations.forEach((ob) => {
          const obDate = new Date(ob.due_date + "T00:00:00");
          const diffDays = Math.round((obDate - today) / (1000 * 60 * 60 * 24));
          const inRange = (h.key === "30_days" && diffDays <= 30) || (diffDays >= h.minDays && diffDays <= h.maxDays);
          if (inRange) {
            if (ob.type === "inflow") {
              if (ob.status === "confirmed") confIn += ob.amount;
              else expIn += ob.amount;
            } else {
              if (ob.status === "confirmed") confOut += ob.amount;
              else expOut += ob.amount;
            }
          }
        });

        confIn = round(confIn, 2);
        expIn = round(expIn, 2);
        confOut = round(confOut, 2);
        expOut = round(expOut, 2);

        const totIn = round(confIn + expIn, 2);
        const totOut = round(confOut + expOut, 2);
        const netFlow = round(totIn - totOut, 2);
        runningCash = round(runningCash + netFlow, 2);

        horizons[h.key] = {
          period_label: h.label,
          days: h.days,
          confirmed_inflows: confIn,
          expected_inflows: expIn,
          total_inflows: totIn,
          confirmed_outflows: confOut,
          expected_outflows: expOut,
          total_outflows: totOut,
          net_cash_flow: netFlow,
          projected_ending_cash: runningCash,
          confidence: h.key === "30_days" ? "high" : (h.key === "60_days" ? "medium" : "low"),
        };
      });

      obligations.sort((a, b) => a.due_date.localeCompare(b.due_date));

      const fxWarnings = [];
      if (currency === "ALL") {
        fxWarnings.push("Multi-currency forecast aggregates values within native currencies. Cross-currency conversions are not fabricated without verified live exchange rates.");
      }

      return {
        as_of_date: todayStr,
        currency: currency,
        accounts: accounts,
        current_cash_by_currency: currentCashByCurrency,
        total_current_cash: totalCurrentCash,
        horizons: horizons,
        material_obligations: obligations.slice(0, 50),
        assumptions: [
          "Draft sales invoices and unapproved vendor bills are strictly excluded from cash projections.",
          "Contractual obligations with past-due dates are placed in the immediate 0-30 day horizon with an overdue status indicator.",
          "Active monthly subscriptions repeat every 30 days as estimated expected outflows.",
          "Book, available, and reconciled balances are tracked independently and never conflated.",
        ],
        fx_warnings: fxWarnings,
        generated_at: new Date().toISOString(),
      };
    }

    let url = "/api/finance/reports/cash-forecast";
    if (params && Object.keys(params).length > 0) {
      const qs = new URLSearchParams(params).toString();
      if (qs) url += `?${qs}`;
    }
    return apiRequest("GET", url);
  },

async getEntityActivity(entityType, entityId) {
    const norm = (entityType || "").toLowerCase().replace(/s$/, "");
    const id = parseInt(entityId, 10);
    if (_isMock()) {
      if (norm === "invoice") {
        const inv = (FinanceMockState.invoices || []).find((i) => i.id === id) || {
          id,
          invoice_number: `INV-2026-${id}`,
          customer_name: "Apex Health Partners",
          total: 12500.0,
          currency: "USD",
          status: "sent",
          issue_date: "2026-09-01",
          due_date: "2026-09-30",
          notes: "PACS Integration",
        };
        const cust = (FinanceMockState.customers || []).find((c) => c.id === inv.customer_id) || { name: inv.customer_name || "Apex Health Partners", tax_id: "US-88992211" };
        const amountPaid = inv.amount_paid !== undefined ? inv.amount_paid : (inv.status === "paid" ? inv.total : 0.0);
        const balance = inv.balance !== undefined ? inv.balance : Math.max(0, (inv.total || 0) - amountPaid);
        const isOverdue = inv.is_overdue || inv.status === "overdue";
        const nextAction = inv.next_action || (inv.status === "draft" ? "Review & Send to Customer" : (balance <= 0 ? "Completed (Paid in Full)" : (isOverdue ? "Send Payment Reminder" : "Awaiting Due Date / Payment")));
        const attrs = [
          { label: "Subtotal", value: `${(inv.subtotal || inv.total).toLocaleString()} ${inv.currency || "USD"}` },
          { label: "Amount Paid", value: `${amountPaid.toLocaleString()} ${inv.currency || "USD"}` },
          { label: "Outstanding Balance", value: `${balance.toLocaleString()} ${inv.currency || "USD"}` },
          { label: "Next Action", value: nextAction },
          { label: "Due Date", value: inv.due_date || "—" },
          { label: "Revenue Channel", value: inv.revenue_channel || "Overseas USD" },
          { label: "Customer Tax ID", value: cust.tax_id || "US-88992211" },
        ];
        if (isOverdue && inv.days_overdue) {
          attrs.splice(4, 0, { label: "Overdue State", value: `${inv.days_overdue} days overdue` });
        }

        return {
          entity_type: "invoice",
          entity_id: inv.id,
          title: `Invoice ${inv.invoice_number}`,
          status: isOverdue ? "overdue" : (balance <= 0 && inv.status !== "void" ? "paid" : inv.status || "draft"),
          summary: {
            reference: inv.invoice_number,
            counterparty: inv.customer_name || cust.name,
            amount: inv.total,
            currency: inv.currency || "USD",
            date: inv.issue_date,
            due_date: inv.due_date,
            status: isOverdue ? "overdue" : (balance <= 0 && inv.status !== "void" ? "paid" : inv.status || "draft"),
            notes: inv.notes || "",
            sensitive_masked: false,
            attributes: attrs,
          },
          related_records: [
            {
              entity_type: "customer",
              entity_id: cust.id || 1,
              title: cust.name,
              badge: "Customer Account",
              amount: null,
              currency: null,
              date: null,
            },
            {
              entity_type: "transaction",
              entity_id: 1,
              title: "Payment Inflow TXN-0001",
              badge: "Ledger Entry",
              amount: inv.total,
              currency: inv.currency || "USD",
              date: inv.issue_date,
            },
            ...(FinanceMockState.payments || [])
              .filter((p) => p.related_invoice_id === inv.id)
              .map((p) => ({
                entity_type: "payment",
                entity_id: p.id,
                title: `Payment #${p.id} (${p.method || "bank_transfer"})` + (p.is_reversed ? " [REVERSED]" : ""),
                badge: p.is_reversed && p.reversal_date ? `${p.reversal_kind === "refund" ? "Refunded" : "Reversed"} on ${p.reversal_date}` : `Paid into ${p.bank_account_name || "Bank"}`,
                amount: p.amount,
                currency: p.currency || inv.currency || "USD",
                date: p.payment_date,
                is_reversed: !!p.is_reversed,
                reversal_date: p.reversal_date || null,
                reversal_kind: p.reversal_kind || null,
                reversal_reason: p.reversal_reason || null,
              })),
          ],
          attachments: (inv.attachments || []).map((a) => ({ ...a, storage_ref: "" })),
          timeline: [
            {
              id: `inv-${inv.id}-created`,
              timestamp: inv.created_at || `${inv.issue_date} 08:00:00`,
              event: "created",
              plain_text: `Invoice ${inv.invoice_number} created with total ${(inv.total || 0).toLocaleString()} ${inv.currency || "USD"}`,
              actor: "mock.admin@hrflow.test",
              state_transition: { from_state: null, to_state: "draft" },
            },
            {
              id: `inv-${inv.id}-sent`,
              timestamp: `${inv.issue_date} 09:30:00`,
              event: "sent",
              plain_text: `Invoice ${inv.invoice_number} issued and sent to ${inv.customer_name}`,
              actor: "mock.admin@hrflow.test",
              state_transition: { from_state: "draft", to_state: "sent" },
            },
          ],
        };
      } else if (norm === "customer") {
        const cust = (FinanceMockState.customers || []).find((c) => c.id === id) || {
          id, name: "Customer", is_active: true
        };
        const invoices = (FinanceMockState.invoices || []).filter((i) => i.customer_id === cust.id);
        let total_invoiced = 0.0;
        let total_paid = 0.0;
        let outstanding_balance = 0.0;
        let overdue_balance = 0.0;
        const today = new Date().toISOString().slice(0, 10);
        const daysToPay = [];
        const related = [];
        const timeline = [];

        for (const inv of invoices) {
          const isVoid = inv.status === "void";
          const payments = (FinanceMockState.payments || []).filter((p) => p.related_invoice_id === inv.id && !p.is_reversed);
          const paid = payments.reduce((s, p) => s + (p.amount || 0), 0);
          const bal = isVoid ? 0 : Math.max(0, (inv.total || 0) - paid);
          const isOverdue = !isVoid && bal > 0.001 && inv.due_date && inv.due_date < today;

          if (!isVoid) {
            total_invoiced += (inv.total || 0);
            total_paid += paid;
            outstanding_balance += bal;
            if (isOverdue) overdue_balance += bal;
            if (bal <= 0.001 && paid > 0 && payments.length > 0) {
              const lastP = payments[payments.length - 1];
              if (lastP.payment_date && inv.issue_date) {
                const diff = Math.round((new Date(lastP.payment_date) - new Date(inv.issue_date)) / (86400000));
                if (diff >= 0) daysToPay.push(diff);
              }
            }
          }

          const derivedStatus = isVoid ? "void" : (bal <= 0.001 && inv.total > 0 ? "paid" : (isOverdue ? "overdue" : (inv.status || "sent")));
          related.push({
            entity_type: "invoice",
            entity_id: inv.id,
            title: `Invoice ${inv.invoice_number}`,
            badge: derivedStatus.toUpperCase(),
            amount: inv.total,
            currency: inv.currency || "USD",
            date: inv.issue_date,
          });

          timeline.push({
            id: `inv-${inv.id}-created`,
            timestamp: inv.sent_at || String(inv.issue_date || today),
            event: "invoice_issued",
            plain_text: `Invoice ${inv.invoice_number} issued for ${inv.currency || "USD"} ${(inv.total || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} (issue date ${inv.issue_date})`,
            actor: inv.sent_by || "",
          });

          for (const p of payments) {
            timeline.push({
              id: `inv-${inv.id}-pay-${p.id}`,
              timestamp: p.created_at || String(p.payment_date || today),
              event: "payment_recorded",
              plain_text: `Payment of ${p.currency || "USD"} ${(p.amount || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} received ${p.payment_date} on invoice ${inv.invoice_number} (Ref: ${p.reference || "N/A"})`,
              actor: p.created_by || "",
            });
          }
        }

        const avgDays = daysToPay.length > 0 ? Math.round((daysToPay.reduce((s, d) => s + d, 0) / daysToPay.length) * 10) / 10 : null;

        const attrs = [
          { label: "Legal Name", value: cust.legal_name || "—" },
          { label: "Contact Email", value: cust.contact_email || "—" },
          { label: "Contact Phone", value: cust.contact_phone || "—" },
          { label: "Tax ID", value: cust.tax_id || "—" },
          { label: "Payment Terms", value: `${cust.payment_terms_days || 30} days` },
          { label: "Default Currency", value: cust.default_currency || "USD" },
          { label: "Country", value: cust.country || "Egypt" },
          { label: "Total Invoiced", value: `$${total_invoiced.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${cust.default_currency || "USD"}` },
          { label: "Total Paid", value: `$${total_paid.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${cust.default_currency || "USD"}` },
          { label: "Outstanding Balance", value: `$${outstanding_balance.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${cust.default_currency || "USD"}` },
          { label: "Overdue Balance", value: `$${overdue_balance.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${cust.default_currency || "USD"}` },
          { label: "Avg Days to Pay", value: avgDays ? `${avgDays} days` : "—" },
          { label: "Account Owner", value: cust.owner || "—" },
        ];

        return {
          entity_type: "customer",
          entity_id: cust.id,
          title: `Customer: ${cust.name}`,
          status: cust.is_active ? "active" : "inactive",
          summary: {
            reference: cust.name,
            counterparty: cust.legal_name || cust.name,
            amount: outstanding_balance,
            currency: cust.default_currency || "USD",
            date: cust.created_at,
            due_date: null,
            status: cust.is_active ? "active" : "inactive",
            notes: cust.notes || "",
            sensitive_masked: false,
            attributes: attrs,
          },
          related_records: related,
          attachments: [],
          timeline,
        };
      } else if (norm === "vendor") {
        const vend = (FinanceMockState.vendors || []).find((v) => v.id === id) || {
          id,
          name: "Amazon Web Services",
          category: "Infrastructure",
          contact_email: "aws-receivables@amazon.com",
          tax_id: "VAT-1294819",
          is_active: true,
        };
        const bills = (FinanceMockState.bills || []).filter((b) => b.vendor_id === vend.id);
        const paidBills = bills.filter((b) => b.status === "paid");
        const totalSpend = paidBills.reduce((acc, b) => acc + (b.total || 0), 0);
        const openBills = bills.filter((b) => b.status !== "paid" && b.status !== "void");
        const openTotal = openBills.reduce((acc, b) => acc + (b.total || 0), 0);

        const instructions = (FinanceMockState.vendorPaymentInstructions || []).filter((pi) => pi.vendor_id === vend.id);
        const piParts = instructions.map((pi) => `${pi.bank_name || 'Bank'}: ******${(pi.account_number || '').slice(-4)} (${pi.verification_status})`);

        const related = bills.map((b) => ({
          entity_type: "bill",
          entity_id: b.id,
          title: `Bill ${b.bill_number}`,
          badge: (b.status || "draft").toUpperCase(),
          amount: b.total,
          currency: b.currency || "USD",
          date: b.issue_date,
        }));

        const timeline = bills.map((b) => ({
          id: `bill-${b.id}-issued`,
          timestamp: b.created_at || String(b.issue_date || ""),
          event: "bill_received",
          plain_text: `Bill ${b.bill_number} recorded for ${b.currency || "USD"} ${(b.total || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} (now ${b.status || "draft"})`,
          actor: b.created_by || "",
        }));

        const attrs = [
          { label: "Legal Name", value: vend.legal_name || "—" },
          { label: "Category", value: vend.category || "General" },
          { label: "Contact Email", value: vend.contact_email || "—" },
          { label: "Contact Phone", value: vend.contact_phone || "—" },
          { label: "Tax ID", value: vend.tax_id || "—" },
          { label: "Payment Terms", value: `${vend.payment_terms_days || 30} days` },
          { label: "Default Currency", value: vend.default_currency || "USD" },
          { label: "Total Spend", value: `$${totalSpend.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${vend.default_currency || "USD"}` },
          { label: "Open Bills Count", value: String(openBills.length) },
          { label: "Open Bills Total", value: `$${openTotal.toLocaleString("en-US", { minimumFractionDigits: 2 })} ${vend.default_currency || "USD"}` },
          { label: "Payment Instructions", value: piParts.length ? piParts.join("; ") : "None recorded" },
        ];

        return {
          entity_type: "vendor",
          entity_id: vend.id,
          title: `Vendor: ${vend.name}`,
          status: vend.is_active ? "active" : "inactive",
          summary: {
            reference: vend.name,
            counterparty: vend.legal_name || vend.name,
            amount: openTotal,
            currency: vend.default_currency || "USD",
            date: vend.created_at,
            due_date: null,
            status: vend.is_active ? "active" : "inactive",
            notes: vend.notes || "",
            sensitive_masked: Boolean(instructions.length),
            attributes: attrs,
          },
          related_records: related,
          attachments: [],
          timeline,
        };
      } else if (norm === "bill") {
        const bill = (FinanceMockState.bills || []).find((b) => b.id === id) || {
          id,
          bill_number: `BILL-2026-${id}`,
          vendor_name: "Amazon Web Services",
          total: 4200.0,
          currency: "USD",
          status: "approved",
          issue_date: "2026-09-01",
          due_date: "2026-09-30",
          category: "Infrastructure",
        };
        const vendor = (FinanceMockState.vendors || []).find((v) => v.id === bill.vendor_id) || { name: bill.vendor_name || "Amazon Web Services", tax_id: "VAT-1294819" };
        const payments = (FinanceMockState.billPayments || []).filter((p) => p.related_bill_id === bill.id);
        const activePayments = payments.filter((p) => !p.is_reversed);
        const paidSoFar = activePayments.reduce((s, p) => s + (p.amount || 0), 0);
        const remaining = Math.max(0, (bill.total || 0) - paidSoFar);

        const timeline = [
          {
            id: `bill-${bill.id}-created`,
            timestamp: bill.created_at || `${bill.issue_date} 08:00:00`,
            event: "created",
            plain_text: `Vendor bill ${bill.bill_number} received from ${bill.vendor_name || vendor.name}`,
            actor: bill.created_by || "mock.ap@hrflow.test",
            state_transition: { from_state: null, to_state: bill.status || "draft" },
          },
        ];

        if (bill.approved_at) {
          timeline.push({
            id: `bill-${bill.id}-approved`,
            timestamp: bill.approved_at,
            event: "approved",
            plain_text: `Bill approval recorded: ${bill.approval_status} by ${bill.approved_by || "manager"}${bill.approval_comment ? ` ("${bill.approval_comment}")` : ""}`,
            actor: bill.approved_by || "manager",
            state_transition: { from_state: "pending_approval", to_state: bill.approval_status === "approved" ? "approved" : "rejected" },
          });
        }

        if (bill.scheduled_payment_date) {
          timeline.push({
            id: `bill-${bill.id}-scheduled`,
            timestamp: bill.created_at || `${bill.issue_date} 10:00:00`,
            event: "scheduled",
            plain_text: `Payment scheduled for ${bill.scheduled_payment_date}`,
            actor: "mock.finance@hrflow.test",
            state_transition: { from_state: "approved", to_state: "scheduled" },
          });
        }

        for (const p of payments) {
          timeline.push({
            id: `bill-pay-${p.id}`,
            timestamp: `${p.payment_date || bill.issue_date} 12:00:00`,
            event: "payment",
            plain_text: `Payment of ${p.amount.toLocaleString()} ${p.currency || "USD"} recorded (Ref: ${p.reference || "N/A"})`,
            actor: "mock.ap@hrflow.test",
            state_transition: { from_state: "approved", to_state: "partially_paid" },
          });
          if (p.is_reversed) {
            timeline.push({
              id: `bill-rev-${p.id}`,
              timestamp: p.reversed_at || new Date().toISOString(),
              event: "reversal",
              plain_text: `Payment #${p.id} reversed: ${p.reversal_reason || "Voided by user"}`,
              actor: p.reversed_by || "mock.admin@hrflow.test",
              state_transition: { from_state: "paid", to_state: "approved" },
            });
          }
        }

        const related = [
          {
            entity_type: "vendor",
            entity_id: vendor.id || 1,
            title: vendor.name,
            badge: "Vendor Payables",
            amount: null,
            currency: null,
            date: null,
          },
          ...payments.map((p) => ({
            entity_type: "payment",
            entity_id: p.id,
            title: `Payment #${p.id} (${p.method || "transfer"})` + (p.is_reversed ? " [REVERSED]" : ""),
            badge: p.is_reversed ? "REVERSED" : "PAID",
            amount: p.amount,
            currency: p.currency || bill.currency || "USD",
            date: p.payment_date,
          })),
        ];

        return {
          entity_type: "bill",
          entity_id: bill.id,
          title: `Bill ${bill.bill_number}`,
          status: bill.status || "draft",
          summary: {
            reference: bill.bill_number,
            counterparty: bill.vendor_name || vendor.name,
            amount: bill.total,
            currency: bill.currency || "USD",
            date: bill.issue_date,
            due_date: bill.due_date,
            status: bill.status,
            notes: bill.notes || "",
            sensitive_masked: false,
            attributes: [
              { label: "Category", value: bill.category || "General" },
              ...(bill.currency === "EGP" ? [{ label: "Tax Status", value: ({ taxable: "Taxable", non_taxable: "Non-taxable" })[bill.tax_status] || "Not set" }] : []),
              { label: "Subtotal", value: `${(bill.subtotal || bill.total).toLocaleString()} ${bill.currency || "USD"}` },
              { label: "Amount Paid", value: `${paidSoFar.toLocaleString()} ${bill.currency || "USD"}` },
              { label: "Remaining Balance", value: `${remaining.toLocaleString()} ${bill.currency || "USD"}` },
              { label: "Approval Status", value: bill.approval_status ? bill.approval_status.toUpperCase() : (bill.requires_approval ? "PENDING" : "NOT REQUIRED") },
              { label: "Approved By", value: bill.approved_by || "—" },
              { label: "Scheduled Date", value: bill.scheduled_payment_date || "—" },
              { label: "Due Date", value: bill.due_date || "—" },
              { label: "Vendor Tax ID", value: vendor.tax_id || "VAT-1294819" },
            ],
          },
          related_records: related,
          attachments: (bill.attachment_name || bill.attachment_url) ? [
            {
              id: bill.id,
              file_name: bill.attachment_name || `${bill.bill_number}_receipt.pdf`,
              file_size: 154800,
              mime_type: "application/pdf",
              storage_ref: `/api/finance/bills/${bill.id}/attachment`,
              uploaded_at: bill.created_at || "2026-09-01T08:00:00Z",
              uploaded_by: bill.created_by || "mock.ap@hrflow.test",
            },
          ] : [],
          timeline,
        };
      } else if (norm === "transaction") {
        return {
          entity_type: "transaction",
          entity_id: id,
          title: `Transaction TXN-${String(id).padStart(4, "0")}`,
          status: "settled",
          summary: {
            reference: `TXN-${String(id).padStart(4, "0")}`,
            counterparty: "Voyance Operating USD",
            amount: 12500.0,
            currency: "USD",
            date: "2026-09-01",
            status: "settled",
            notes: "Apex Health Partners Q3 Payment",
            sensitive_masked: false,
            attributes: [
              { label: "Direction", value: "Inflow" },
              { label: "Account", value: "Voyance Operating USD" },
              { label: "Category", value: "Revenue" },
              { label: "Running Balance", value: "$162,500.00" },
            ],
          },
          related_records: [
            {
              entity_type: "invoice",
              entity_id: 1,
              title: "Invoice INV-2026-001",
              badge: "Settled Invoice",
              amount: 12500.0,
              currency: "USD",
              date: "2026-09-01",
            },
          ],
          attachments: [],
          timeline: [
            {
              id: `tx-${id}-posted`,
              timestamp: "2026-09-01 10:00:00",
              event: "posted",
              plain_text: `Transaction TXN-${String(id).padStart(4, "0")} posted: Inflow of $12,500.00 into Voyance Operating USD`,
              actor: "mock.admin@hrflow.test",
              state_transition: null,
            },
          ],
        };
      }
    }
    return apiRequest("GET", `/api/finance/activity/${norm}/${id}`);
  },

  // ==========================================
  };

  root.FinanceDashboardApi = FinanceDashboardApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceDashboardApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceDashboardApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/payroll-api.js
 * Finance API - Net-Payment Payroll & Compensation domain client and mock handlers.
 * Conforms to docs/payroll/09-net-payment-runner-implementation-plan.md.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  // Mock dated social insurance rates, seeded from the global rates like the migration.
  function _mockRateRows() {
    if (!FinanceMockState.payrollRateSettings) {
      FinanceMockState.payrollRateSettings = [{ id: 1, effective_from: "2000-01-01", employee_rate: 0.11, employer_rate: 0.18, created_by: "system" }];
    }
    return FinanceMockState.payrollRateSettings;
  }

  function _mockRateInForce(periodStart) {
    const rows = _mockRateRows().filter((r) => r.effective_from <= periodStart)
      .sort((a, b) => (b.effective_from + String(b.id)).localeCompare(a.effective_from + String(a.id)));
    return rows[0] || { employee_rate: 0.11, employer_rate: 0.18 };
  }

  function _mockSaveRate(effectiveFrom, employeeRate, employerRate) {
    if (!/^\d{4}-\d{2}-01$/.test(effectiveFrom || "")) {
      throw new Error(`effective_from '${effectiveFrom}' must be the first day of a calendar month (format: YYYY-MM-01)`);
    }
    [["Employee", employeeRate], ["Employer", employerRate]].forEach(([label, v]) => {
      if (v == null || Number(v) < 0 || Number(v) > 1) throw new Error(`${label} contribution rate must be between 0.0 and 1.0 (0% to 100%)`);
    });
    const rows = _mockRateRows();
    const same = rows.find((r) => r.effective_from === effectiveFrom);
    if (same) {
      same.employee_rate = Number(employeeRate);
      same.employer_rate = Number(employerRate);
    } else {
      rows.push({ id: rows.length + 1, effective_from: effectiveFrom, employee_rate: Number(employeeRate), employer_rate: Number(employerRate), created_by: "mock.admin@hrflow.test" });
    }
    const now = _mockRateInForce(new Date().toISOString().slice(0, 7) + "-01");
    const st = _mockPayrollSettings();
    st.employee_rate = now.employee_rate;
    st.employer_rate = now.employer_rate;
    return { ...(same || rows[rows.length - 1]) };
  }

  // Mock Payroll Settings own the funding accounts. Tests clear the ids to reproduce the unset state.
  function _mockPayrollSettings() {
    if (!FinanceMockState.payrollSettings) {
      FinanceMockState.payrollSettings = {
        id: 1,
        employee_rate: 0.11,
        employer_rate: 0.18,
        external_funding_account_id: 1,
        internal_funding_account_id: 2,
        updated_at: new Date().toISOString(),
        updated_by: "mock.admin@hrflow.test",
      };
    }
    const st = FinanceMockState.payrollSettings;
    const summary = (id) => {
      if (!id) return null;
      const acc = (FinanceMockState.accounts || []).find((a) => a.id === id);
      return { id, name: acc ? acc.account_name : `Account #${id}`, currency: acc ? acc.currency : "USD", type: acc ? acc.account_type : "bank" };
    };
    return { ...st, external_funding_account: summary(st.external_funding_account_id), internal_funding_account: summary(st.internal_funding_account_id) };
  }

  if (!FinanceMockState.payrollRuns) {
    FinanceMockState.payrollRuns = [
      {
        id: 1,
        period_label: "2026-08",
        period_start: "2026-08-01",
        period_end: "2026-08-31",
        payment_date: "2026-08-31",
        status: "paid",
        total_net: 27000.0,
        total_payment_amount: 27000.0,
        headcount: 2,
        recipient_count: 2,
        payment_line_count: 4,
        currency: "USD",
        bank_account_id: 1,
        bank_account_name: "Voyance Operating USD",
        external_funding_account_id: 1,
        external_funding_account_name: "Voyance Operating USD",
        internal_funding_account_id: 2,
        internal_funding_account_name: "Voyance Cash USD Account",
        fx_rate_source: "first_of_month",
        fx_rate_value: 48.5,
        created_at: "2026-08-25T09:00:00Z",
        created_by: "mock.payroll@hrflow.test",
        submitted_at: "2026-08-26T10:00:00Z",
        submitted_by: "mock.payroll@hrflow.test",
        approved_at: "2026-08-28T10:00:00Z",
        approved_by: "mock.cfo@hrflow.test",
        finalized_at: "2026-08-29T11:00:00Z",
        finalized_by: "mock.payroll@hrflow.test",
        paid_at: "2026-08-31T14:30:00Z",
        paid_by: "mock.payroll@hrflow.test",
        journal_transaction_id: 101,
        has_blocking_exceptions: false,
        exceptions: [],
        variance_summary: {
          prior_period_label: "2026-07",
          headcount_delta: 0,
          net_delta: 0.0,
          pct_change: 0.0,
          joiners_count: 0,
          leavers_count: 0,
          raises_count: 0,
        },
        lines: [
          {
            id: 1,
            payroll_run_id: 1,
            employee_id: 1,
            employee_name: "Sarah Connor",
            department: "Engineering",
            compensation_type: "external_usd",
            net_pay: 10000.0,
            amount: 10000.0,
            currency: "USD",
            bank_name: "Chase",
            bank_account_masked: "••••4821",
            payment_status: "paid",
            failure_reason: null,
            snapshot_notes: "External bank wire - August",
            created_at: "2026-08-25T09:00:00Z",
            paid_at: "2026-08-31T14:30:00Z",
          },
          {
            id: 2,
            payroll_run_id: 1,
            employee_id: 1,
            employee_name: "Sarah Connor",
            department: "Engineering",
            compensation_type: "internal_usd_cash",
            net_pay: 5000.0,
            amount: 5000.0,
            currency: "USD",
            bank_name: "Chase",
            bank_account_masked: "••••4821",
            payment_status: "paid",
            failure_reason: null,
            snapshot_notes: "Internal cash payment - August",
            created_at: "2026-08-25T09:00:00Z",
            paid_at: "2026-08-31T14:30:00Z",
          },
          {
            id: 3,
            payroll_run_id: 1,
            employee_id: 2,
            employee_name: "John DevOps",
            department: "Operations",
            compensation_type: "external_usd",
            net_pay: 8000.0,
            amount: 8000.0,
            currency: "USD",
            bank_name: "SVB",
            bank_account_masked: "••••9102",
            payment_status: "paid",
            failure_reason: null,
            snapshot_notes: "External bank wire - August",
            created_at: "2026-08-25T09:00:00Z",
            paid_at: "2026-08-31T14:30:00Z",
          },
          {
            id: 4,
            payroll_run_id: 1,
            employee_id: 2,
            employee_name: "John DevOps",
            department: "Operations",
            compensation_type: "internal_usd_cash",
            net_pay: 4000.0,
            amount: 4000.0,
            currency: "USD",
            bank_name: "SVB",
            bank_account_masked: "••••9102",
            payment_status: "paid",
            failure_reason: null,
            snapshot_notes: "Internal cash payment - August",
            created_at: "2026-08-25T09:00:00Z",
            paid_at: "2026-08-31T14:30:00Z",
          },
        ],
      },
      {
        id: 2,
        period_label: "2026-07",
        period_start: "2026-07-01",
        period_end: "2026-07-31",
        payment_date: "2026-07-31",
        status: "paid",
        total_net: 33875.50,
        total_payment_amount: 33875.50,
        headcount: 8,
        recipient_count: 8,
        currency: "USD",
        bank_account_id: 1,
        paid_at: "2026-07-31T17:10:00Z",
        lines: [],
        exceptions: [],
      },
      {
        id: 3,
        period_label: "2026-06",
        period_start: "2026-06-01",
        period_end: "2026-06-30",
        payment_date: "2026-06-30",
        status: "paid",
        total_net: 33420.00,
        total_payment_amount: 33420.00,
        headcount: 8,
        recipient_count: 8,
        currency: "USD",
        bank_account_id: 1,
        paid_at: "2026-06-30T16:55:00Z",
        lines: [],
        exceptions: [],
      },
    ];
  }

  if (!FinanceMockState.compensationPlans) {
    FinanceMockState.compensationPlans = [
      {
        id: 1,
        employee_id: 1,
        component_type: "external_usd",
        amount: 10000.0,
        currency: "USD",
        effective_start_date: "2026-01-01",
        effective_end_date: null,
        notes: "US bank account wire",
        created_at: "2026-01-01T09:00:00Z",
        updated_at: "2026-01-01T09:00:00Z",
      },
      {
        id: 2,
        employee_id: 1,
        component_type: "internal_usd_cash",
        amount: 5000.0,
        currency: "USD",
        effective_start_date: "2026-01-01",
        effective_end_date: null,
        notes: "Cairo monthly cash payout",
        created_at: "2026-01-01T09:00:00Z",
        updated_at: "2026-01-01T09:00:00Z",
      },
      {
        id: 3,
        employee_id: 2,
        component_type: "external_usd",
        amount: 8000.0,
        currency: "USD",
        effective_start_date: "2026-01-01",
        effective_end_date: null,
        notes: "US account wire",
        created_at: "2026-01-01T09:00:00Z",
        updated_at: "2026-01-01T09:00:00Z",
      },
      {
        id: 4,
        employee_id: 2,
        component_type: "internal_usd_cash",
        amount: 4000.0,
        currency: "USD",
        effective_start_date: "2026-01-01",
        effective_end_date: null,
        notes: "Local cash component",
        created_at: "2026-01-01T09:00:00Z",
        updated_at: "2026-01-01T09:00:00Z",
      },
      {
        id: 5,
        employee_id: "EMP001",
        component_type: "external_usd",
        amount: 7500.0,
        currency: "USD",
        salary_basis: "NET",
        effective_start_date: "2026-01-01",
        effective_end_date: null,
        notes: "US transfer",
        created_at: "2026-01-01T09:00:00Z",
        updated_at: "2026-01-01T09:00:00Z",
      },
      {
        id: 6,
        employee_id: "EMP001",
        component_type: "internal_usd_cash",
        amount: 5000.0,
        currency: "USD",
        salary_basis: "NET",
        effective_start_date: "2026-01-01",
        effective_end_date: null,
        notes: "Local cash",
        created_at: "2026-01-01T09:00:00Z",
        updated_at: "2026-01-01T09:00:00Z",
      },
    ];
  }

  const FinancePayrollApi = {
    async getPayrollRuns(params = {}) {
      if (_isMock()) {
        let list = [...(FinanceMockState.payrollRuns || [])];
        if (params.status && params.status !== "all") {
          list = list.filter((r) => r.status === params.status);
        }
        if (params.search) {
          const s = params.search.toLowerCase();
          list = list.filter((r) => (r.period_label || "").toLowerCase().includes(s));
        }
        return list;
      }
      return _getAllPages("/api/finance/payroll/runs", params, 100);
    },

    async getPayrollRun(id) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(id, 10) || r.period_label === String(id));
        if (!run) throw new Error(`Payroll run #${id} not found`);
        return run;
      }
      return apiRequest("GET", `/api/finance/payroll/runs/${id}`);
    },

    async previewPayrollRun(payload) {
      if (_isMock()) {
        const periodLabel = payload.period_label || "2026-10";
        const fxRateSource = payload.fx_rate_value ? "manual" : (payload.fx_rate_source || "first_of_month");
        const fxRateValue = payload.fx_rate_value ? Number(payload.fx_rate_value) : (fxRateSource === "payment_date" ? 49.5 : 50.0);

        const lines = [
          {
            id: 101,
            payroll_run_id: 0,
            employee_id: 1,
            employee_name: "Sarah Connor",
            department: "Engineering",
            compensation_type: "external_usd",
            net_pay: 10000.0,
            amount: 10000.0,
            currency: "USD",
            bank_name: "Chase",
            bank_account_masked: "••••4821",
            payment_status: "pending",
            failure_reason: null,
            snapshot_notes: "External bank payment - " + periodLabel,
            created_at: new Date().toISOString(),
            paid_at: null,
          },
          {
            id: 102,
            payroll_run_id: 0,
            employee_id: 1,
            employee_name: "Sarah Connor",
            department: "Engineering",
            compensation_type: "internal_usd_cash",
            net_pay: 5000.0,
            amount: 5000.0,
            currency: "USD",
            bank_name: "Chase",
            bank_account_masked: "••••4821",
            payment_status: "pending",
            failure_reason: null,
            snapshot_notes: "Internal cash payment - " + periodLabel,
            created_at: new Date().toISOString(),
            paid_at: null,
          },
          {
            id: 103,
            payroll_run_id: 0,
            employee_id: 2,
            employee_name: "John DevOps",
            department: "Operations",
            compensation_type: "internal_usd_cash",
            net_pay: 14000.0,
            amount: 14000.0,
            currency: "USD",
            bank_name: "SVB",
            bank_account_masked: "••••9102",
            payment_status: "pending",
            failure_reason: null,
            snapshot_notes: "Internal cash payment - " + periodLabel,
            created_at: new Date().toISOString(),
            paid_at: null,
          },
        ];

        const exceptions = [];
        let hasBlocking = false;

        if (payload.simulate_missing_bank) {
          hasBlocking = true;
          exceptions.push({
            id: "exc-bank-1",
            employee_id: 1,
            employee_name: "Sarah Connor",
            severity: "blocking",
            code: "MISSING_BANK_DETAILS",
            title: "Missing Bank Wire Details",
            description: "Sarah Connor is scheduled for external bank payment but does not have verified wire details on file.",
            correction_path: "/admin?section=employees&employee_id=1",
            is_resolved: false,
          });
        }

        const previewId = `PRV-${periodLabel.replace(/-/g, "")}-0042`;
        const totalNet = lines.reduce((sum, l) => sum + l.net_pay, 0);

        const rawEmployeesList = (typeof window !== "undefined" && Array.isArray(window.employees) && window.employees.length > 0)
          ? window.employees
          : [
              { id: 1, name: "Sarah Connor", dept: "Engineering", baseExt: 10000.0, baseInt: 5000.0, bank_name: "Chase", masked: "••••4821" },
              { id: 2, name: "John DevOps", dept: "Operations", baseExt: 0.0, baseInt: 14000.0, bank_name: "SVB", masked: "••••9102" },
              { id: 301, name: 'Youssef Adel', dept: 'Operations', baseExt: 1800, baseInt: 4300, bank_name: "CIB", masked: "••••4021" },
              { id: 302, name: 'Salma Ibrahim', dept: 'Operations', baseExt: 0, baseInt: 4450, bank_name: "NBE", masked: "••••1092" },
              { id: 303, name: 'Karim Nabil', dept: 'Operations', baseExt: 2500, baseInt: 4500, bank_name: "QNB", masked: "••••8831" },
              { id: 304, name: 'Mariam Essam', dept: 'Operations', baseExt: 1200, baseInt: 4550, bank_name: "HSBC", masked: "••••6612" },
              { id: 305, name: 'Omar Farouk', dept: 'Operations', baseExt: 0, baseInt: 4200, bank_name: "CIB", masked: "••••5541" },
              { id: 306, name: 'Nadine Samir', dept: 'Operations', baseExt: 2000, baseInt: 3100, bank_name: "AlexBank", masked: "••••9920" },
              { id: 307, name: 'Hassan Tarek', dept: 'Operations', baseExt: 0, baseInt: 5200, bank_name: "Banque Misr", masked: "••••3321" },
              { id: 308, name: 'Lina Kamal', dept: 'Operations', baseExt: 1600, baseInt: 3900, bank_name: "CIB", masked: "••••7711" },
            ];

        const empRate = (FinanceMockState.payrollSettings && FinanceMockState.payrollSettings.employee_rate) || 0.11;
        const orgRate = (FinanceMockState.payrollSettings && FinanceMockState.payrollSettings.employer_rate) || 0.18;

        const recipients = rawEmployeesList.map(e => {
          const ext = Number(e.baseExt !== undefined ? e.baseExt : (e.externalSalaryUsd !== undefined ? e.externalSalaryUsd : (e.external_salary_usd || 0)));
          let intSal = Number(e.baseInt !== undefined ? e.baseInt : (e.internalSalaryUsd !== undefined ? e.internalSalaryUsd : (e.internal_salary_usd || 0)));
          if (ext === 0 && intSal === 0 && e.salary) intSal = Number(e.salary);

          const isInsured = e.is_insured !== false;
          const ded = (intSal > 0 && isInsured) ? round(intSal * empRate, 2) : 0.0;
          const finalInt = round(intSal - ded, 2);
          const finalExt = round(ext, 2);

          const isBlocker = payload.simulate_missing_bank && e.id === 1;

          return {
            employee_id: e.id,
            employee_name: e.name,
            department: e.dept || e.department || "Operations",
            base_int_amount: intSal,
            base_ext_amount: ext,
            int_deductions_total: ded,
            deductions_label: ded > 0 ? "Social Insurance (Internal Estimate)" : null,
            employer_cost_extra: (intSal > 0 && isInsured) ? round(intSal * orgRate, 2) : 0.0,
            int_adjustments_total: 0.0,
            ext_adjustments_total: 0.0,
            final_int_amount: finalInt,
            final_ext_amount: finalExt,
            final_payment_amount: round(finalInt + finalExt, 2),
            adjustments: [],
            bank_name: e.bank_name || "Primary Bank",
            destination_masked: e.masked || e.bank_account_masked || "••••4021",
            readiness: {
              status: isBlocker ? "BLOCKER" : "READY",
              issues: isBlocker ? ["Sarah Connor is scheduled for external bank payment but does not have verified wire details on file."] : [],
            },
          };
        });

        // Ensure Sarah Connor is always available in recipients for legacy wizard specs
        if (!recipients.some(r => r.employee_id === 1)) {
          recipients.unshift({
            employee_id: 1,
            employee_name: "Sarah Connor",
            department: "Engineering",
            base_int_amount: 5000.0,
            base_ext_amount: 10000.0,
            int_deductions_total: 550.0,
            deductions_label: "Social Insurance (Internal Estimate)",
            employer_cost_extra: 900.0,
            int_adjustments_total: 0.0,
            ext_adjustments_total: 0.0,
            final_int_amount: 4450.0,
            final_ext_amount: 10000.0,
            final_payment_amount: 14450.0,
            adjustments: [],
            bank_name: "Chase",
            destination_masked: "••••4821",
            readiness: {
              status: payload.simulate_missing_bank ? "BLOCKER" : "READY",
              issues: payload.simulate_missing_bank ? ["Sarah Connor is scheduled for external bank payment but does not have verified wire details on file."] : [],
            },
          });
        }

        // HP-1: a period that ended before the first of the current month is historical; the mock skips two employees
        const periodEndText = payload.period_end || `${periodLabel}-30`;
        const firstOfThisMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
        const isHistorical = new Date(`${periodEndText}T00:00:00`) < firstOfThisMonth;
        const skippedEmployees = isHistorical ? [
          { employee_id: 7, employee_name: "Omar Planless", reason: "NO_PLAN_IN_PERIOD" },
          { employee_id: 8, employee_name: "Maya Newhire", reason: "JOINED_AFTER_PERIOD" },
        ] : [];

        const prevObj = {
          preview_id: previewId,
          preview_version: 1,
          source_version: "src-mock-v1",
          generated_at: new Date().toISOString(),
          period_label: periodLabel,
          period_start: payload.period_start || `${periodLabel}-01`,
          period_end: payload.period_end || `${periodLabel}-30`,
          payment_date: payload.payment_date || payload.period_end || `${periodLabel}-30`,
          bank_account_id: _mockPayrollSettings().external_funding_account_id,
          bank_account_name: (_mockPayrollSettings().external_funding_account || {}).name || null,
          external_funding_account_id: _mockPayrollSettings().external_funding_account_id,
          external_funding_account_name: (_mockPayrollSettings().external_funding_account || {}).name || null,
          internal_funding_account_id: _mockPayrollSettings().internal_funding_account_id,
          internal_funding_account_name: (_mockPayrollSettings().internal_funding_account || {}).name || null,
          fx_rate_source: fxRateSource,
          fx_rate_value: fxRateValue,
          headcount: 2,
          recipient_count: 2,
          payment_line_count: lines.length,
          total_net: totalNet,
          total_payment_amount: totalNet,
          total_commissions: 0.0,
          total_bonuses: 0.0,
          total_additions: 0.0,
          final_int_total: 19000.0,
          final_ext_total: 10000.0,
          prior_period_total: 27000.0,
          change_amount: round(totalNet - 27000.0),
          has_blocking_exceptions: hasBlocking,
          exceptions: exceptions,
          historical_period: isHistorical,
          skipped_employees: skippedEmployees,
          variance_summary: {
            prior_period_label: "2026-08",
            headcount_delta: 0,
            net_delta: round(totalNet - 27000.0),
            pct_change: round(((totalNet - 27000.0) / 27000.0) * 100, 1),
            joiners_count: 0,
            leavers_count: 0,
            raises_count: totalNet > 27000.0 ? 1 : 0,
          },
          lines: lines,
          recipients: recipients,
          adjustments: [],
        };

        // Pending bonuses of the period come back on every new preview until a run adopts them.
        prevObj.base_total_net = totalNet;
        const hasRun = (FinanceMockState.payrollRuns || []).some(r => r.period_label === periodLabel && r.status !== "cancelled");
        const onPeriod = new Set(recipients.map(r => r.employee_id));
        const pending = hasRun ? [] : (FinanceMockState.payrollPendingAdjustments || [])
          .filter(a => a.effective_period === periodLabel && onPeriod.has(a.employee_id));
        if (pending.length) {
          prevObj.adjustments = pending.map(a => ({ ...a, preview_id: previewId }));
          prevObj.preview_version = 2;
          this._recalculateMockPreview(prevObj);
        }

        FinanceMockState.previews = FinanceMockState.previews || {};
        FinanceMockState.previews[previewId] = prevObj;
        return prevObj;
      }
      return apiRequest("POST", "/api/finance/payroll/previews", payload);
    },

    async getPreview(previewId) {
      if (_isMock()) {
        const p = (FinanceMockState.previews || {})[previewId];
        if (!p) throw new Error(`Preview '${previewId}' not found`);
        return p;
      }
      return apiRequest("GET", `/api/finance/payroll/previews/${previewId}`);
    },

    async getPreviewAdjustments(previewId) {
      if (_isMock()) {
        const p = (FinanceMockState.previews || {})[previewId];
        return p ? (p.adjustments || []) : [];
      }
      return apiRequest("GET", `/api/finance/payroll/previews/${previewId}/adjustments`);
    },

    async addPreviewAdjustment(previewId, payload) {
      if (_isMock()) {
        const p = (FinanceMockState.previews || {})[previewId];
        if (!p) throw new Error(`Preview '${previewId}' not found`);
        if (!payload.amount || Number(payload.amount) <= 0) {
          throw new Error("Adjustment amount must be greater than zero.");
        }
        if (payload.external_reference) {
          const dup = (p.adjustments || []).find(a => a.external_reference === payload.external_reference);
          if (dup) throw new Error(`Duplicate external reference '${payload.external_reference}'.`);
        }
        const adjId = `adj_mock_${Date.now()}_${Math.random().toString(36).substring(2, 6)}`;
        const adj = {
          id: adjId,
          employee_id: payload.employee_id,
          preview_id: previewId,
          payroll_run_id: null,
          type: (payload.type || "BONUS").toUpperCase(),
          direction: "ADDITION",
          amount: round(payload.amount),
          currency: payload.currency || "USD",
          payment_source: (payload.payment_source || "INT").toUpperCase(),
          effective_period: p.period_label,
          description: payload.description || "",
          external_reference: payload.external_reference || null,
          origin: "MANUAL",
          status: "DRAFT",
          created_by: "mock.admin@hrflow.test",
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        };
        p.adjustments = p.adjustments || [];
        p.adjustments.push(adj);
        (FinanceMockState.payrollPendingAdjustments || (FinanceMockState.payrollPendingAdjustments = [])).push({ ...adj });
        p.preview_version = (p.preview_version || 1) + 1;
        this._recalculateMockPreview(p);
        return adj;
      }
      return apiRequest("POST", `/api/finance/payroll/previews/${previewId}/adjustments`, payload);
    },

    // Bonus or commission on a run that is already saved as a draft (the preview it was typed on no longer exists).
    async addRunAdjustment(runId, payload) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status !== "draft") throw new Error(`Cannot change bonuses on payroll run #${runId}: Run is in '${run.status}' status. Revert it to draft first.`);
        if (!payload.amount || Number(payload.amount) <= 0) throw new Error("Adjustment amount must be greater than zero.");
        const adj = {
          id: `adj_${Math.random().toString(16).slice(2, 10)}`, employee_id: payload.employee_id, payroll_run_id: run.id,
          type: String(payload.type || "BONUS").toUpperCase() === "BONUS" ? "BONUS" : "COMMISSION", direction: "ADDITION",
          amount: round(Number(payload.amount), 2), currency: "USD", payment_source: String(payload.payment_source || "INT").toUpperCase(),
          description: payload.description || "Bonus", status: "DRAFT", created_at: new Date().toISOString(),
        };
        (run.adjustments || (run.adjustments = [])).push(adj);
        run.total_net = round((run.total_net || 0) + adj.amount, 2);
        return adj;
      }
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/adjustments`, payload);
    },

    async deleteRunAdjustment(runId, adjustmentId) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status !== "draft") throw new Error(`Cannot change bonuses on payroll run #${runId}: Run is in '${run.status}' status. Revert it to draft first.`);
        const idx = (run.adjustments || []).findIndex((a) => a.id === adjustmentId);
        if (idx < 0) throw new Error(`Adjustment '${adjustmentId}' not found on payroll run #${runId}.`);
        const [gone] = run.adjustments.splice(idx, 1);
        run.total_net = round((run.total_net || 0) - gone.amount, 2);
        return { success: true, deleted_id: adjustmentId };
      }
      return apiRequest("DELETE", `/api/finance/payroll/runs/${runId}/adjustments/${adjustmentId}`);
    },

    async updatePreviewAdjustment(previewId, adjustmentId, payload) {
      if (_isMock()) {
        const p = (FinanceMockState.previews || {})[previewId];
        if (!p) throw new Error(`Preview '${previewId}' not found`);
        const adj = (p.adjustments || []).find(a => a.id === adjustmentId);
        if (!adj) throw new Error(`Adjustment '${adjustmentId}' not found`);
        if (payload.amount !== undefined) {
          if (Number(payload.amount) <= 0) throw new Error("Adjustment amount must be greater than zero.");
          adj.amount = round(payload.amount);
        }
        if (payload.type) adj.type = payload.type.toUpperCase();
        if (payload.payment_source) adj.payment_source = payload.payment_source.toUpperCase();
        if (payload.description !== undefined) adj.description = payload.description;
        if (payload.external_reference !== undefined) adj.external_reference = payload.external_reference;
        adj.updated_at = new Date().toISOString();
        const stored = (FinanceMockState.payrollPendingAdjustments || []).find(a => a.id === adjustmentId);
        if (stored) Object.assign(stored, adj);
        p.preview_version = (p.preview_version || 1) + 1;
        this._recalculateMockPreview(p);
        return adj;
      }
      return apiRequest("PATCH", `/api/finance/payroll/previews/${previewId}/adjustments/${adjustmentId}`, payload);
    },

    async deletePreviewAdjustment(previewId, adjustmentId) {
      if (_isMock()) {
        const p = (FinanceMockState.previews || {})[previewId];
        if (!p) throw new Error(`Preview '${previewId}' not found`);
        p.adjustments = (p.adjustments || []).filter(a => a.id !== adjustmentId);
        FinanceMockState.payrollPendingAdjustments = (FinanceMockState.payrollPendingAdjustments || []).filter(a => a.id !== adjustmentId);
        p.preview_version = (p.preview_version || 1) + 1;
        this._recalculateMockPreview(p);
        return { success: true, deleted_id: adjustmentId };
      }
      return apiRequest("DELETE", `/api/finance/payroll/previews/${previewId}/adjustments/${adjustmentId}`);
    },

    _recalculateMockPreview(p) {
      const allAdjs = p.adjustments || [];
      (p.recipients || []).forEach(r => {
        const empAdjs = allAdjs.filter(a => a.employee_id === r.employee_id);
        r.adjustments = empAdjs;
        r.int_adjustments_total = round(empAdjs.filter(a => a.payment_source === "INT").reduce((sum, a) => sum + a.amount, 0));
        r.ext_adjustments_total = round(empAdjs.filter(a => a.payment_source === "EXT").reduce((sum, a) => sum + a.amount, 0));
        r.final_int_amount = round(r.base_int_amount - (r.int_deductions_total || 0) + r.int_adjustments_total);
        r.final_ext_amount = round(r.base_ext_amount + r.ext_adjustments_total);
        r.final_payment_amount = round(r.final_int_amount + r.final_ext_amount);
      });
      p.total_commissions = round(allAdjs.filter(a => a.type === "COMMISSION").reduce((sum, a) => sum + a.amount, 0));
      p.total_bonuses = round(allAdjs.filter(a => a.type === "BONUS").reduce((sum, a) => sum + a.amount, 0));
      p.total_additions = round(p.total_commissions + p.total_bonuses);
      p.final_int_total = round((p.recipients || []).reduce((sum, r) => sum + r.final_int_amount, 0));
      p.final_ext_total = round((p.recipients || []).reduce((sum, r) => sum + r.final_ext_amount, 0));
      p.total_net = p.base_total_net !== undefined ? round(p.base_total_net + p.total_additions) : round(p.final_int_total + p.final_ext_total);
      p.total_payment_amount = p.total_net;
      p.change_amount = round(p.total_net - (p.prior_period_total || 27000.0));
      if (p.variance_summary) {
        p.variance_summary.net_delta = p.change_amount;
      }
    },

    // As on the server: the new run takes the preview's pending bonuses and the period keeps none.
    _adoptMockAdjustments(run, preview) {
      run.adjustments = (preview.adjustments || []).map(a => ({ ...a, payroll_run_id: run.id, status: run.status === "submitted" ? "SUBMITTED" : "DRAFT" }));
      FinanceMockState.payrollPendingAdjustments = (FinanceMockState.payrollPendingAdjustments || []).filter(a => a.effective_period !== run.period_label);
    },

    async generatePayrollRun(payload) {
      if (_isMock()) {
        const prev = await this.previewPayrollRun(payload);
        const newRun = {
          id: (FinanceMockState.payrollRuns || []).length + 1,
          period_label: payload.period_label,
          period_start: payload.period_start,
          period_end: payload.period_end,
          payment_date: payload.payment_date || payload.period_end,
          status: "draft",
          fx_rate_source: prev.fx_rate_source,
          fx_rate_value: prev.fx_rate_value,
          total_net: prev.total_net,
          total_payment_amount: prev.total_net,
          headcount: prev.headcount,
          recipient_count: prev.recipient_count,
          payment_line_count: prev.payment_line_count,
          currency: payload.currency || "USD",
          bank_account_id: prev.bank_account_id,
          bank_account_name: prev.bank_account_name,
          external_funding_account_id: prev.external_funding_account_id,
          external_funding_account_name: prev.external_funding_account_name,
          internal_funding_account_id: prev.internal_funding_account_id,
          internal_funding_account_name: prev.internal_funding_account_name,
          created_at: new Date().toISOString(),
          created_by: "mock.admin@hrflow.test",
          has_blocking_exceptions: prev.has_blocking_exceptions,
          exceptions: prev.exceptions,
          historical_period: prev.historical_period,
          skipped_employees: prev.skipped_employees,
          variance_summary: prev.variance_summary,
          lines: prev.lines.map((l, idx) => ({ ...l, id: idx + 1, payroll_run_id: (FinanceMockState.payrollRuns || []).length + 1 })),
        };
        this._adoptMockAdjustments(newRun, prev);
        (FinanceMockState.payrollRuns || (FinanceMockState.payrollRuns = [])).unshift(newRun);
        return newRun;
      }
      return apiRequest("POST", "/api/finance/payroll/runs/generate", payload);
    },

    async createPayrollRun(payload) {
      if (_isMock()) {
        if (payload.source_version === "simulate-stale") {
          throw new Error("Payroll source data has changed since this preview was generated. Please refresh preview.");
        }

        const prev = await this.previewPayrollRun(payload);
        const runId = (FinanceMockState.payrollRuns || []).length + 1;
        const submitForApproval = Boolean(payload.submit_for_approval);

        const newRun = {
          id: runId,
          period_label: payload.period_label,
          period_start: payload.period_start,
          period_end: payload.period_end,
          payment_date: payload.payment_date || payload.period_end,
          status: submitForApproval ? "submitted" : "draft",
          fx_rate_source: payload.fx_rate_source || "first_of_month",
          fx_rate_value: payload.fx_rate_value || prev.fx_rate_value,
          total_net: prev.total_net,
          total_payment_amount: prev.total_net,
          headcount: prev.headcount,
          recipient_count: prev.recipient_count,
          payment_line_count: prev.payment_line_count,
          currency: payload.currency || "USD",
          bank_account_id: _mockPayrollSettings().external_funding_account_id,
          bank_account_name: (_mockPayrollSettings().external_funding_account || {}).name || null,
          external_funding_account_id: _mockPayrollSettings().external_funding_account_id,
          external_funding_account_name: (_mockPayrollSettings().external_funding_account || {}).name || null,
          internal_funding_account_id: _mockPayrollSettings().internal_funding_account_id,
          internal_funding_account_name: (_mockPayrollSettings().internal_funding_account || {}).name || null,
          preview_id: payload.preview_id || prev.preview_id,
          preview_version: payload.preview_version || prev.preview_version,
          source_version: payload.source_version || prev.source_version,
          created_at: new Date().toISOString(),
          created_by: "mock.preparer@hrflow.test",
          submitted_at: submitForApproval ? new Date().toISOString() : null,
          submitted_by: submitForApproval ? "mock.preparer@hrflow.test" : null,
          approved_at: null,
          approved_by: null,
          finalized_at: null,
          finalized_by: null,
          paid_at: null,
          paid_by: null,
          has_blocking_exceptions: prev.has_blocking_exceptions,
          exceptions: prev.exceptions,
          historical_period: prev.historical_period,
          skipped_employees: prev.skipped_employees,
          variance_summary: prev.variance_summary,
          lines: prev.lines.map((l, idx) => ({ ...l, id: idx + 10, payroll_run_id: runId })),
        };
        this._adoptMockAdjustments(newRun, prev);
        (FinanceMockState.payrollRuns || (FinanceMockState.payrollRuns = [])).unshift(newRun);
        return newRun;
      }
      return apiRequest("POST", "/api/finance/payroll/runs", payload);
    },

    async refreshPayrollRun(runId) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status !== "draft") {
          throw new Error(`Payroll run #${runId} is in status '${run.status}', only 'draft' runs can be refreshed.`);
        }
        const prev = await root.FinanceApi.previewPayrollRun({
          period_label: run.period_label,
          period_start: run.period_start,
          period_end: run.period_end,
          payment_date: run.payment_date,
          bank_account_id: run.bank_account_id,
        });
        run.exceptions = prev.exceptions;
        run.has_blocking_exceptions = prev.has_blocking_exceptions;
        run.historical_period = prev.historical_period;
        run.skipped_employees = prev.skipped_employees;
        return run;
      }
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/refresh`);
    },

    async submitPayrollRun(runId) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status !== "draft") {
          throw new Error(`Only draft runs can be submitted for approval. Current status: ${run.status}`);
        }
        run.status = "submitted";
        run.submitted_at = new Date().toISOString();
        run.submitted_by = "mock.preparer@hrflow.test";
        return run;
      }
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/submit`);
    },

    async approvePayrollRun(runId, allowSelfApproval = false) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (!["draft", "submitted"].includes(run.status)) {
          throw new Error(`Payroll run #${runId} is in status '${run.status}', only draft or submitted runs can be approved.`);
        }
        if (!allowSelfApproval && run.simulate_self_approval_error) {
          throw new Error("Maker-checker policy violation: The preparer or submitter cannot approve their own payroll run. An independent finance reviewer must approve.");
        }
        run.status = "approved";
        run.approved_at = new Date().toISOString();
        run.approved_by = "mock.cfo@hrflow.test";
        return run;
      }
      const query = allowSelfApproval ? "?allow_self_approval=true" : "";
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/approve${query}`);
    },

    // Downloads the run's CSV (one row per employee) through the authenticated fetch helper.
    async exportPayrollRun(runId) {
      if (_isMock()) return null; // mock mode builds the CSV from the on-screen rows (see PayrollApp.exportRunCsv)
      return _downloadDocumentViaFetch(`/api/finance/payroll/runs/${runId}/export`, `payroll_run_${runId}.csv`);
    },

    // The Arabic payroll workbook (D-072). Mock mode records the request; the file itself is built by the server.
    async exportPayrollWorkbook(runIds, variant) {
      const runs = runIds.map(Number);
      if (_isMock()) {
        FinanceMockState.lastWorkbookExport = { runIds: runs, variant };
        return null;
      }
      const query = runs.map((id) => `run_ids=${id}`).join("&");
      return _downloadDocumentViaFetch(`/api/finance/payroll/export-workbook?${query}&variant=${variant}`, `payroll-${variant}.xlsx`);
    },

    async finalizePayrollRun(runId) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status !== "approved") {
          throw new Error(`Payroll run #${runId} must be approved before finalization. Current status: '${run.status}'.`);
        }
        // Funding accounts follow Payroll Settings until finalize, then freeze (a leg Settings does not set keeps the run's own)
        const fundingNow = _mockPayrollSettings();
        if (fundingNow.external_funding_account_id) { run.external_funding_account_id = fundingNow.external_funding_account_id; run.bank_account_id = fundingNow.external_funding_account_id; }
        if (fundingNow.internal_funding_account_id) run.internal_funding_account_id = fundingNow.internal_funding_account_id;
        run.status = "finalized";
        run.finalized_at = new Date().toISOString();
        run.finalized_by = "mock.cfo@hrflow.test";
        return run;
      }
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/finalize`);
    },

    // Sends a submitted, approved or finalized run back to draft on the server; refused once payment has started.
    async revertPayrollRun(runId, reason) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status === "draft") throw new Error(`Payroll run #${runId} is already a draft.`);
        if (!["submitted", "approved", "finalized"].includes(run.status)) {
          throw new Error(`Payroll run #${runId} is '${run.status}': payment has started, so it can no longer be reverted to draft.`);
        }
        run.status = "draft";
        run.approved_at = run.approved_by = run.finalized_at = run.finalized_by = null;
        return run;
      }
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/revert-to-draft`, { reason });
    },

    async disbursePayrollRun(runId, retryFailedOnly = false, simulateFailures = null) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        const lines = run.lines || [];
        const now = new Date().toISOString();
        // A leg left unset at finalize takes the Settings account when paid; a frozen leg never changes
        const fundingNow = _mockPayrollSettings();
        if (!run.external_funding_account_id && fundingNow.external_funding_account_id) { run.external_funding_account_id = fundingNow.external_funding_account_id; run.bank_account_id = fundingNow.external_funding_account_id; }
        if (!run.internal_funding_account_id && fundingNow.internal_funding_account_id) run.internal_funding_account_id = fundingNow.internal_funding_account_id;
        const legNet = (ext) => lines.filter((l) => (l.compensation_type === "external_usd") === ext).reduce((t, l) => t + Number(l.net_pay || 0), 0);
        const unset = [];
        if (legNet(true) > 0 && !run.external_funding_account_id) unset.push("external");
        if (legNet(false) > 0 && !run.internal_funding_account_id) unset.push("internal");
        if (unset.length) {
          throw new Error(`funding_accounts_not_set: Payroll run #${runId} cannot be paid until the ${unset.join(" and ")} funding account${unset.length > 1 ? "s are" : " is"} set in Payroll settings.`);
        }

        lines.forEach((l) => {
          if (retryFailedOnly && l.payment_status !== "failed") return;
          if (!retryFailedOnly && l.payment_status === "paid") return;

          if (simulateFailures && simulateFailures.includes(l.employee_id)) {
            l.payment_status = "failed";
            l.failure_reason = "Payment Gateway Reject: Account Routing Failure";
          } else {
            l.payment_status = "paid";
            l.paid_at = now;
            l.failure_reason = null;
          }
        });

        const hasFailed = lines.some((l) => l.payment_status === "failed");
        const hasPending = lines.some((l) => l.payment_status === "pending");

        if (hasFailed) {
          run.status = "partially_paid";
        } else if (!hasPending) {
          // D-025: marking a run paid moves net pay at once, to the funding accounts, same currency; refused otherwise
          if (!run.journal_transaction_id) {
            const nets = { ext: 0, int: 0 };
            lines.forEach((l) => { nets[l.compensation_type === "external_usd" ? "ext" : "int"] += Number(l.net_pay || 0); });
            const legs = [["ext", run.external_funding_account_id || run.bank_account_id], ["int", run.internal_funding_account_id || run.bank_account_id]];
            const accounts = FinanceMockState.accounts || [];
            for (const [key, accId] of legs) {
              if (nets[key] <= 0) continue;
              const acc = accounts.find((a) => a.id === accId);
              if (!accId || !acc) throw new Error("funding_account_required: Set the payroll funding account before marking the run paid.");
              if ((acc.currency || "").toUpperCase() !== (run.currency || "USD").toUpperCase()) {
                throw new Error(`currency_mismatch: Payroll run currency (${run.currency || "USD"}) differs from the funding account '${acc.account_name}' currency (${acc.currency}).`);
              }
            }
            legs.forEach(([key, accId]) => {
              const acc = accounts.find((a) => a.id === accId);
              if (nets[key] > 0 && acc) acc.current_balance = Math.round((acc.current_balance - nets[key]) * 100) / 100;
            });
            run.journal_transaction_id = 999;
          }
          run.status = "paid";
          run.paid_at = now;
        }
        run.paid_by = "mock.payroll@hrflow.test";
        return run;
      }
      const payBody = { retry_failed_only: retryFailedOnly, simulate_partial_failure_ids: simulateFailures };
      const payPath = `/api/finance/payroll/runs/${runId}/pay`;
      return apiRequest("POST", payPath, payBody, true, root._intentHeaders ? root._intentHeaders(payPath, payBody) : {});
    },

    async postPayrollJournal(runId) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        const alreadyPosted = !!run.journal_transaction_id;
        run.journal_transaction_id = 999;
        return {
          success: true,
          journal_transaction_id: 999,
          reference: `PAYROLL-${run.period_label}`,
          amount: run.total_net,
          date: new Date().toISOString().slice(0, 10),
          is_already_posted: alreadyPosted,
        };
      }
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/post-journal`);
    },

    async addPayrollLine(runId, payload) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status !== "draft") {
          throw new Error(`Cannot add lines to payroll run #${runId}: Run is locked in status '${run.status}'.`);
        }

        const amt = round(Number(payload.amount || payload.base_salary || 0));
        const cType = payload.compensation_type || "internal_usd_cash";
        const empId = parseInt(payload.employee_id, 10);

        let empName = "Employee";
        let dept = "General";
        let bankName = "Commercial Bank";
        let bankAcc = "••••4821";

        const existingLine = (run.lines || []).find((l) => l.employee_id === empId);
        if (existingLine) {
          empName = existingLine.employee_name;
          dept = existingLine.department;
          bankName = existingLine.bank_name;
          bankAcc = existingLine.bank_account_masked;
        }

        const newLine = {
          id: Date.now() + Math.floor(Math.random() * 1000),
          payroll_run_id: run.id,
          employee_id: empId,
          employee_name: empName,
          department: dept,
          compensation_type: cType,
          net_pay: amt,
          amount: amt,
          currency: run.currency || "USD",
          bank_name: bankName,
          bank_account_masked: bankAcc,
          payment_status: "pending",
          failure_reason: null,
          snapshot_notes: payload.notes || payload.snapshot_notes || `${cType.replace(/_/g, " ")} - ${run.period_label}`,
          created_at: new Date().toISOString(),
          paid_at: null,
        };

        if (!run.lines) run.lines = [];
        run.lines.push(newLine);

        run.total_net = round(run.lines.reduce((s, l) => s + Number(l.net_pay || 0), 0));
        run.total_payment_amount = run.total_net;
        run.headcount = new Set(run.lines.map((l) => l.employee_id)).size;
        run.recipient_count = run.headcount;
        run.payment_line_count = run.lines.length;

        return newLine;
      }
      return apiRequest("POST", `/api/finance/payroll/runs/${runId}/lines`, payload);
    },

    async deletePayrollLine(runId, lineId) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        if (run.status !== "draft") {
          throw new Error(`Cannot delete lines from payroll run #${runId}: Run is locked in status '${run.status}'.`);
        }

        const idx = (run.lines || []).findIndex((l) => l.id === parseInt(lineId, 10));
        if (idx === -1) throw new Error(`Payroll line #${lineId} not found in run #${runId}`);
        run.lines.splice(idx, 1);

        run.total_net = round(run.lines.reduce((s, l) => s + Number(l.net_pay || 0), 0));
        run.total_payment_amount = run.total_net;
        run.headcount = new Set(run.lines.map((l) => l.employee_id)).size;
        run.recipient_count = run.headcount;
        run.payment_line_count = run.lines.length;

        return { success: true };
      }
      return apiRequest("DELETE", `/api/finance/payroll/runs/${runId}/lines/${lineId}`);
    },

    async getMyPayslips() {
      if (_isMock()) {
        const runs = FinanceMockState.payrollRuns || [];
        const results = [];
        runs.forEach((r) => {
          (r.lines || []).forEach((l) => {
            results.push({
              id: l.id,
              payroll_run_id: r.id,
              employee_id: l.employee_id,
              employee_name: l.employee_name,
              department: l.department,
              period_label: r.period_label,
              period_start: r.period_start,
              period_end: r.period_end,
              currency: r.currency || "USD",
              net_pay: l.net_pay,
              amount: l.net_pay,
              payment_status: l.payment_status || "paid",
              bank_name: l.bank_name,
              bank_account_masked: l.bank_account_masked,
              compensation_type: l.compensation_type,
              paid_date: l.paid_at ? (r.payment_date || l.paid_at.slice(0, 10)) : r.period_end,
            });
          });
        });
        return results;
      }
      return apiRequest("GET", "/api/finance/payroll/payslips/my");
    },

    async getEmployeePayslip(runId, employeeId) {
      if (_isMock()) {
        const run = (FinanceMockState.payrollRuns || []).find((r) => r.id === parseInt(runId, 10));
        if (!run) throw new Error(`Payroll run #${runId} not found`);
        const empLines = (run.lines || []).filter((l) => l.employee_id === parseInt(employeeId, 10));
        if (empLines.length === 0) throw new Error(`Employee #${employeeId} not found in run #${runId}`);
        const line = empLines[0];
        const netPay = empLines.reduce((sum, l) => sum + Number(l.net_pay || 0), 0);
        return {
          id: line.id,
          payroll_run_id: run.id,
          employee_id: line.employee_id,
          employee_name: line.employee_name,
          department: line.department,
          period_label: run.period_label,
          period_start: run.period_start,
          period_end: run.period_end,
          currency: run.currency || "USD",
          net_pay: netPay,
          amount: netPay,
          status: line.payment_status || "paid",
          paid_date: line.paid_at ? (run.payment_date || line.paid_at.slice(0, 10)) : run.period_end,
          bank_name: line.bank_name,
          bank_account_masked: line.bank_account_masked,
          compensation_type: line.compensation_type,
        };
      }
      return apiRequest("GET", `/api/finance/payroll/runs/${runId}/payslips/${employeeId}`);
    },

    // Employee Compensation Plans (FUX-416)
    async getEmployeeCompensationPlan(employeeId) {
      if (_isMock()) {
        const plans = (FinanceMockState.compensationPlans || []).filter(
          (p) => String(p.employee_id) === String(employeeId) && !p.effective_end_date
        );
        const ext = plans.find((p) => p.component_type === "external_usd") || null;
        const intCash = plans.find((p) => p.component_type === "internal_usd_cash") || null;
        const total = round((ext ? Number(ext.amount) : 0) + (intCash ? Number(intCash.amount) : 0));
        return {
          employee_id: employeeId,
          external_usd: ext,
          internal_usd_cash: intCash,
          total_monthly_usd: total,
          earliest_effective_date: FinanceMockState.compensationPlanEarliest || null,
        };
      }
      return apiRequest("GET", `/api/finance/employees/${employeeId}/compensation-plan`);
    },

    async getEmployeeCompensationPlanHistory(employeeId) {
      if (_isMock()) {
        const history = (FinanceMockState.compensationPlans || [])
          .filter((p) => String(p.employee_id) === String(employeeId))
          .sort((a, b) => new Date(b.effective_start_date) - new Date(a.effective_start_date) || b.id - a.id);
        return history;
      }
      return apiRequest("GET", `/api/finance/employees/${employeeId}/compensation-plan/history`);
    },

    // One row per pay change (both components as columns), newest first (D-036).
    async getEmployeePayHistory(employeeId) {
      if (_isMock()) {
        const emp = (typeof employees !== "undefined" && Array.isArray(employees))
          ? employees.find((e) => String(e.id) === String(employeeId)) : null;
        return ((emp && emp.salaryHistory) || [])
          .slice()
          .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")))
          .map((h) => ({
            date: h.date,
            previous_internal_usd: Number(h.prevInternal || 0),
            previous_external_usd: Number(h.prevExternal || 0),
            new_internal_usd: Number(h.newInternal || 0),
            new_external_usd: Number(h.newExternal || 0),
            new_total_usd: round(Number(h.newInternal || 0) + Number(h.newExternal || 0)),
            pct_change: h.pct || "",
            reason: h.reason || "",
          }));
      }
      return apiRequest("GET", `/api/finance/employees/${employeeId}/compensation-plan/pay-history`);
    },

    async setEmployeeCompensationPlanComponent(employeeId, componentType, data) {
      if (_isMock()) {
        const amt = Number(data.amount);
        if (isNaN(amt) || amt <= 0) {
          throw new Error("Component amount must be greater than 0");
        }
        if (!data.effective_start_date) {
          throw new Error("effective_start_date is required");
        }
        if (!["external_usd", "internal_usd_cash"].includes(componentType)) {
          throw new Error(`Invalid component_type '${componentType}'`);
        }

        const plans = FinanceMockState.compensationPlans || [];
        const activeIdx = plans.findIndex(
          (p) => String(p.employee_id) === String(employeeId) && p.component_type === componentType && !p.effective_end_date
        );

        if (activeIdx >= 0) {
          const active = plans[activeIdx];
          if (data.effective_start_date <= active.effective_start_date) {
            throw new Error(`New effective_start_date must be strictly after current component start date (${active.effective_start_date})`);
          }
          const d = new Date(data.effective_start_date);
          d.setDate(d.getDate() - 1);
          active.effective_end_date = d.toISOString().slice(0, 10);
          active.updated_at = new Date().toISOString();
        }

        const newId = plans.length > 0 ? Math.max(...plans.map((p) => p.id)) + 1 : 1;
        const newRow = {
          id: newId,
          employee_id: employeeId,
          component_type: componentType,
          amount: round(amt),
          currency: "USD",
          salary_basis: componentType === "internal_usd_cash" ? (data.salary_basis || "NET") : "NET",
          effective_start_date: data.effective_start_date,
          effective_end_date: null,
          notes: data.notes || "",
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        };
        plans.push(newRow);

        if (typeof employees !== "undefined" && Array.isArray(employees)) {
          const emp = employees.find((e) => String(e.id) === String(employeeId));
          if (emp) {
            if (componentType === "external_usd") emp.externalSalaryUsd = round(amt);
            if (componentType === "internal_usd_cash") emp.internalSalaryUsd = round(amt);
            emp.salary = round((emp.externalSalaryUsd || 0) + (emp.internalSalaryUsd || 0));
          }
        }

        return newRow;
      }
      return apiRequest("PUT", `/api/finance/employees/${employeeId}/compensation-plan/${componentType}`, data);
    },

    // Atomic pay change for both components (D-034); 0 closes a component, both 0 is rejected.
    async setEmployeeCompensationPlan(employeeId, data) {
      if (_isMock()) {
        const parse = (v) => { const n = Number(v); return Number.isFinite(n) ? round(n) : NaN; };
        const amounts = { internal_usd_cash: parse(data.internal_usd_cash), external_usd: parse(data.external_usd) };
        const date = data.effective_start_date;
        if (!date) throw new Error("effective_start_date is required");
        if (Object.values(amounts).some((a) => isNaN(a) || a < 0)) throw new Error("Component amount cannot be negative");
        if (amounts.internal_usd_cash <= 0 && amounts.external_usd <= 0) throw new Error("At least one component must be above 0");
        const earliest = FinanceMockState.compensationPlanEarliest;
        const plans = FinanceMockState.compensationPlans || (FinanceMockState.compensationPlans = []);
        const dayBefore = (iso) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10); };
        const basis = (data.internal_salary_basis || "NET").toUpperCase();
        const todo = [];
        for (const type of ["internal_usd_cash", "external_usd"]) {
          const amt = amounts[type];
          const active = plans.find((p) => String(p.employee_id) === String(employeeId) && p.component_type === type && !p.effective_end_date);
          const prev = active ? Number(active.amount) : 0;
          const sameBasis = type !== "internal_usd_cash" || ((active && active.salary_basis) || "NET").toUpperCase() === basis;
          let action;
          if ((!active && amt === 0) || (active && amt === prev && sameBasis)) action = "unchanged";
          else if (amt === 0) {
            if (date <= active.effective_start_date) throw new Error(`Cannot end ${type} on ${date}: the effective date must be after the current row's start date (${active.effective_start_date}); pick a later date`);
            action = "closed";
          } else if (!active) {
            const closed = plans.filter((p) => String(p.employee_id) === String(employeeId) && p.component_type === type && p.effective_end_date).map((p) => p.effective_end_date).sort().pop();
            if (closed && date <= closed) throw new Error(`effective_start_date (${date}) overlaps an earlier closed ${type} row (ended ${closed}); choose a later date`);
            action = "created";
          } else {
            if (date < active.effective_start_date) throw new Error(`New effective_start_date (${date}) must be strictly after the current component's start date (${active.effective_start_date})`);
            action = "updated";
          }
          todo.push({ type, amt, prev, action, active });
        }
        if (earliest && todo.some((t) => t.action !== "unchanged") && date < earliest) {
          throw new Error(`effective_start_date (${date}) cannot be in or before an already finalized payroll period (earliest allowed ${earliest})`);
        }
        const changes = [];
        for (const t of todo) {
          if (t.action === "closed") {
            t.active.effective_end_date = dayBefore(date);
          } else if (t.action === "created" || t.action === "updated") {
            if (t.action === "updated" && date === t.active.effective_start_date) {
              t.active.amount = t.amt;
              if (t.type === "internal_usd_cash") t.active.salary_basis = basis;
            } else {
              if (t.active) t.active.effective_end_date = dayBefore(date);
              plans.push({
                id: plans.length ? Math.max(...plans.map((p) => p.id)) + 1 : 1,
                employee_id: employeeId,
                component_type: t.type,
                amount: t.amt,
                currency: "USD",
                salary_basis: t.type === "internal_usd_cash" ? basis : "NET",
                effective_start_date: date,
                effective_end_date: null,
                notes: data.notes || "",
                created_at: new Date().toISOString(),
                updated_at: new Date().toISOString(),
              });
            }
          }
          changes.push({ component_type: t.type, action: t.action, previous_amount: t.prev, new_amount: t.amt });
        }
        if (typeof employees !== "undefined" && Array.isArray(employees)) {
          const emp = employees.find((e) => String(e.id) === String(employeeId));
          if (emp) {
            if (changes.some((c) => c.action !== "unchanged")) {
              const prevInt = (changes.find((c) => c.component_type === "internal_usd_cash") || {}).previous_amount || 0;
              const prevExt = (changes.find((c) => c.component_type === "external_usd") || {}).previous_amount || 0;
              const prevTotal = round(prevInt + prevExt);
              const newTotal = round(amounts.internal_usd_cash + amounts.external_usd);
              const pct = prevTotal > 0 ? round(((newTotal - prevTotal) / prevTotal) * 100) : 0;
              (emp.salaryHistory || (emp.salaryHistory = [])).push({
                date, salary: newTotal, prev: prevTotal, next: newTotal,
                pct: `${pct >= 0 ? "+" : ""}${pct}%`,
                newInternal: amounts.internal_usd_cash, newExternal: amounts.external_usd,
                prevInternal: prevInt, prevExternal: prevExt,
                reason: data.notes || "",
              });
            }
            emp.externalSalaryUsd = amounts.external_usd;
            emp.internalSalaryUsd = amounts.internal_usd_cash;
            emp.salary = round(amounts.external_usd + amounts.internal_usd_cash);
          }
        }
        const plan = await this.getEmployeeCompensationPlan(employeeId);
        return { ...plan, changes };
      }
      return apiRequest("PUT", `/api/finance/employees/${employeeId}/compensation-plan`, data);
    },

    async getPayrollSettings() {
      if (_isMock()) {
        const now = _mockRateInForce(new Date().toISOString().slice(0, 7) + "-01");
        return { ..._mockPayrollSettings(), employee_rate: now.employee_rate, employer_rate: now.employer_rate };
      }
      return apiRequest("GET", "/api/finance/payroll/settings");
    },

    // Effective-dated social insurance rates (SI-1). Mock mirrors the backend rules.
    async getPayrollRateSettings() {
      if (_isMock()) {
        return _mockRateRows().slice().sort((a, b) => (b.effective_from + String(b.id)).localeCompare(a.effective_from + String(a.id)));
      }
      return apiRequest("GET", "/api/finance/payroll/settings/rates");
    },

    async savePayrollRateSettings(payload) {
      if (_isMock()) return _mockSaveRate(payload.effective_from, payload.employee_rate, payload.employer_rate);
      return apiRequest("POST", "/api/finance/payroll/settings/rates", payload);
    },

    async updatePayrollSettings(payload) {
      if (_isMock()) {
        if (payload.employee_rate != null || payload.employer_rate != null) {
          const inForce = _mockRateInForce(new Date().toISOString().slice(0, 7) + "-01");
          _mockSaveRate(
            new Date().toISOString().slice(0, 7) + "-01",
            payload.employee_rate != null ? payload.employee_rate : inForce.employee_rate,
            payload.employer_rate != null ? payload.employer_rate : inForce.employer_rate
          );
        }
        const cur = _mockPayrollSettings();
        const known = (id) => (FinanceMockState.accounts || []).some((a) => a.id === Number(id));
        ["external_funding_account_id", "internal_funding_account_id"].forEach((k) => {
          if (payload[k] != null && !known(payload[k])) throw new Error(`The ${k.split("_")[0]} funding account #${payload[k]} does not exist or is not active.`);
        });
        FinanceMockState.payrollSettings = {
          id: 1,
          employee_rate: payload.employee_rate != null ? Number(payload.employee_rate) : cur.employee_rate,
          employer_rate: payload.employer_rate != null ? Number(payload.employer_rate) : cur.employer_rate,
          // replace only: null or omitted never clears
          external_funding_account_id: payload.external_funding_account_id != null ? Number(payload.external_funding_account_id) : cur.external_funding_account_id,
          internal_funding_account_id: payload.internal_funding_account_id != null ? Number(payload.internal_funding_account_id) : cur.internal_funding_account_id,
          updated_at: new Date().toISOString(),
          updated_by: "mock.admin@hrflow.test"
        };
        return _mockPayrollSettings();
      }
      return apiRequest("PUT", "/api/finance/payroll/settings", payload);
    },

    async getEffectiveTaxSettings(periodStart) {
      if (_isMock()) {
        return {
          id: 1,
          effective_from: "2026-01-01",
          tax_limit_p_egp: 20000.0,
          brackets: [],
          created_at: new Date().toISOString(),
        };
      }
      return apiRequest("GET", `/api/finance/payroll/tax-settings/effective?period_start=${periodStart}`);
    },

    async getTaxSettingsTemplate() {
      if (_isMock()) {
        return {
          effective_from: "2026-01-01",
          tax_limit_p_egp: 20000.0,
          brackets: [],
        };
      }
      return apiRequest("GET", "/api/finance/payroll/tax-settings/template");
    },

    async createTaxSettings(payload) {
      if (_isMock()) {
        return {
          id: 2,
          effective_from: payload.effective_from,
          tax_limit_p_egp: Number(payload.tax_limit_p_egp),
          brackets: payload.brackets || [],
          created_at: new Date().toISOString(),
        };
      }
      return apiRequest("POST", "/api/finance/payroll/tax-settings", payload);
    },

    getLastCorrelationId() {
      return typeof window.Api !== "undefined" && window.Api.getLastCorrelationId
        ? window.Api.getLastCorrelationId()
        : (typeof _lastCorrelationId !== "undefined" && _lastCorrelationId ? _lastCorrelationId : `corr-${Date.now()}`);
    },

    generateCorrelationId() {
      return typeof window.Api !== "undefined" && window.Api.generateCorrelationId
        ? window.Api.generateCorrelationId()
        : `corr-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    },
  };

  root.FinancePayrollApi = FinancePayrollApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinancePayrollApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinancePayrollApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/statutory-api.js
 * Finance API - Statutory Obligations domain client and mock handlers.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));
  const round = root.round || function (val, decimals = 2) {
    return Math.round((Number(val || 0) + Number.EPSILON) * Math.pow(10, decimals)) / Math.pow(10, decimals);
  };
  const _getIdempHeaders = root._getIdempHeaders || function (explicitKey = null) {
    const key = explicitKey || (typeof FinanceCommand !== "undefined" && FinanceCommand.generateIdempotencyKey ? FinanceCommand.generateIdempotencyKey() : null);
    return key ? { "Idempotency-Key": key } : {};
  };

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});

  if (!FinanceMockState.statutoryObligations) {
    FinanceMockState.statutoryObligations = [
    {
      id: 1,
      obligation_type: "social_insurance_employee",
      period: "2026-08",
      amount_estimated: 1250.0,
      amount_accrued: 1250.0,
      amount_remitted: 0.0,
      remaining_balance: 1250.0,
      variance_amount: 0.0,
      variance_note: null,
      currency: "EGP",
      status: "estimated",
      due_date: "2026-09-15",
      source_type: "payroll_run",
      source_id: 1,
      notes: "August payroll social insurance employee portion",
      created_at: "2026-09-01T10:00:00Z",
      updated_at: "2026-09-01T10:00:00Z",
    },
    {
      id: 2,
      obligation_type: "social_insurance_employer",
      period: "2026-08",
      amount_estimated: 3000.0,
      amount_accrued: 3000.0,
      amount_remitted: 0.0,
      remaining_balance: 3000.0,
      variance_amount: 0.0,
      variance_note: null,
      currency: "EGP",
      status: "estimated",
      due_date: "2026-09-15",
      source_type: "payroll_run",
      source_id: 1,
      notes: "August payroll social insurance employer contribution",
      created_at: "2026-09-01T10:00:00Z",
      updated_at: "2026-09-01T10:00:00Z",
    },
    {
      id: 3,
      obligation_type: "income_tax",
      period: "2026-08",
      amount_estimated: 2500.0,
      amount_accrued: 2500.0,
      amount_remitted: 0.0,
      remaining_balance: 2500.0,
      variance_amount: 0.0,
      variance_note: null,
      currency: "EGP",
      status: "estimated",
      due_date: "2026-09-15",
      source_type: "payroll_run",
      source_id: 1,
      notes: "August payroll salary income tax withheld",
      created_at: "2026-09-01T10:00:00Z",
      updated_at: "2026-09-01T10:00:00Z",
    },
    {
      id: 4,
      obligation_type: "sales_tax",
      period: "2026-08",
      amount_estimated: null,
      amount_accrued: 4500.0,
      amount_remitted: 4500.0,
      remaining_balance: 0.0,
      variance_amount: 0.0,
      variance_note: null,
      currency: "EGP",
      status: "remitted",
      due_date: "2026-09-10",
      paid_date: "2026-09-08",
      payments: [{ payment_id: 101, payment_date: "2026-09-08", amount: 4500.0, voucher_number: null, proof: null }],
      source_type: "invoice_tax_line",
      source_id: null,
      notes: "August sales tax / VAT remittance",
      created_at: "2026-08-31T15:00:00Z",
      updated_at: "2026-09-05T11:00:00Z",
    },
    {
      id: 5,
      obligation_type: "withholding_tax",
      period: "2026-08",
      amount_estimated: null,
      amount_accrued: 850.0,
      amount_remitted: 0.0,
      remaining_balance: 850.0,
      variance_amount: 0.0,
      variance_note: null,
      currency: "EGP",
      status: "accrued",
      due_date: "2026-09-25",
      source_type: "bill_tax_line",
      source_id: null,
      notes: "August vendor withholding tax",
      created_at: "2026-08-31T16:00:00Z",
      updated_at: "2026-08-31T16:00:00Z",
    },
  ];
  }

  const FinanceStatutoryApi = {
// Statutory Obligations (FUX-410)
  async listStatutoryObligations(params) {
    if (_isMock()) {
      let list = [...(FinanceMockState.statutoryObligations || [])];
      if (params) {
        if (params.obligation_type && params.obligation_type !== "all") {
          list = list.filter((o) => o.obligation_type === params.obligation_type);
        }
        if (params.status && params.status !== "all") {
          list = list.filter((o) => o.status === params.status);
        }
        if (params.period) {
          list = list.filter((o) => o.period.includes(params.period));
        }
        if (params.search) {
          const s = params.search.toLowerCase();
          list = list.filter((o) =>
            o.obligation_type.toLowerCase().includes(s) ||
            o.period.toLowerCase().includes(s) ||
            (o.notes && o.notes.toLowerCase().includes(s))
          );
        }
      }
      return list.map((o) => ({
        ...o,
        remaining_balance: Math.max(0, round(o.amount_accrued - (o.amount_remitted || 0))),
      }));
    }
    return _getAllPages("/api/finance/statutory-obligations", params, 200);
  },

  async getStatutoryObligation(id) {
    if (_isMock()) {
      const obl = (FinanceMockState.statutoryObligations || []).find((o) => o.id === Number(id));
      if (!obl) throw new Error(`Statutory obligation #${id} not found`);
      return {
        ...obl,
        remaining_balance: Math.max(0, round(obl.amount_accrued - (obl.amount_remitted || 0))),
      };
    }
    return apiRequest("GET", `/api/finance/statutory-obligations/${id}`);
  },

  async createStatutoryObligation(data) {
    if (_isMock()) {
      const newId = Math.max(0, ...(FinanceMockState.statutoryObligations || []).map((o) => o.id)) + 1;
      const accrued = Number(data.amount_accrued || 0);
      const obl = {
        id: newId,
        obligation_type: data.obligation_type,
        period: data.period,
        amount_estimated: null,
        amount_accrued: accrued,
        amount_remitted: 0.0,
        remaining_balance: accrued,
        variance_amount: 0.0,
        variance_note: null,
        currency: data.currency || "EGP",
        status: "accrued",
        due_date: data.due_date || null,
        source_type: "manual",
        source_id: null,
        notes: data.notes || "",
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      FinanceMockState.statutoryObligations.push(obl);
      return obl;
    }
    return apiRequest("POST", "/api/finance/statutory-obligations", data);
  },

  async generateVatEstimate(period) {
    if (_isMock()) {
      if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(String(period || ""))) throw new Error("period must be YYYY-MM");
      const estimate = round(
        (FinanceMockState.invoices || [])
          .filter((i) => i.currency === "EGP" && ["sent", "partially_paid", "paid"].includes(i.status) && String(i.issue_date || "").slice(0, 7) === period)
          .reduce((s, i) => s + (i.tax_amount || 0), 0), 2);
      const existing = (FinanceMockState.statutoryObligations || []).find((o) => o.obligation_type === "sales_tax" && o.period === period && o.source_type === "invoice_tax_line");
      if (existing) {
        if (existing.status !== "estimated") throw new Error(`obligation_confirmed: The ${period} sales tax obligation is already ${existing.status}; its estimate can no longer be regenerated.`);
        existing.amount_estimated = estimate;
        existing.amount_accrued = estimate;
        existing.remaining_balance = estimate;
        return existing;
      }
      const newId = Math.max(0, ...(FinanceMockState.statutoryObligations || []).map((o) => o.id)) + 1;
      const obl = {
        id: newId, obligation_type: "sales_tax", period, amount_estimated: estimate, amount_accrued: estimate, amount_remitted: 0.0,
        remaining_balance: estimate, variance_amount: 0.0, variance_note: null, currency: "EGP", status: "estimated", due_date: null,
        source_type: "invoice_tax_line", source_id: null, notes: `VAT estimate for ${period}`,
        created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
      };
      FinanceMockState.statutoryObligations.push(obl);
      return obl;
    }
    return apiRequest("POST", "/api/finance/statutory-obligations/vat-estimate", { period });
  },

  async confirmOrAdjustStatutoryObligation(id, data) {
    if (_isMock()) {
      const obl = (FinanceMockState.statutoryObligations || []).find((o) => o.id === Number(id));
      if (!obl) throw new Error(`Statutory obligation #${id} not found`);
      if (obl.status !== "estimated") throw new Error("Only estimated obligations can be confirmed or adjusted");

      const newAccrued = Number(data.amount_accrued);
      const est = obl.amount_estimated !== null && obl.amount_estimated !== undefined ? obl.amount_estimated : obl.amount_accrued;
      const variance = round(newAccrued - est);

      obl.amount_accrued = newAccrued;
      obl.variance_amount = variance;
      obl.variance_note = data.variance_note || null;
      obl.status = "accrued";
      obl.remaining_balance = Math.max(0, round(obl.amount_accrued - (obl.amount_remitted || 0)));
      obl.updated_at = new Date().toISOString();
      return obl;
    }
    return apiRequest("POST", `/api/finance/statutory-obligations/${id}/confirm`, data);
  },

  async settleStatutoryObligation(id, data) {
    if (_isMock()) {
      const obl = (FinanceMockState.statutoryObligations || []).find((o) => o.id === Number(id));
      if (!obl) throw new Error(`Statutory obligation #${id} not found`);
      if (obl.status === "estimated") throw new Error("Statutory obligation must be confirmed into accrued status before settlement");
      if (obl.status === "remitted") throw new Error("Statutory obligation is already fully remitted");

      const settleAmt = Number(data.amount);
      if (!(settleAmt > 0)) throw new Error("Payment amount must be greater than 0");
      // The amount actually paid may be more or less than the calculated figure (no overpayment refusal)

      const bankAcc = (FinanceMockState.accounts || []).find((a) => a.id === Number(data.bank_account_id));
      if (bankAcc && (bankAcc.currency || "").toUpperCase() !== (obl.currency || "EGP").toUpperCase()) {
        throw new Error(`currency_mismatch: Account currency (${bankAcc.currency}) differs from the obligation currency (${obl.currency}). Pay from a ${obl.currency} account.`);
      }
      if (bankAcc) {
        bankAcc.current_balance = round(bankAcc.current_balance - settleAmt);
      }

      obl.amount_remitted = round((obl.amount_remitted || 0) + settleAmt);
      const allPayments = (FinanceMockState.statutoryObligations || []).flatMap((o) => o.payments || []);
      obl.payments = obl.payments || [];
      obl.payments.push({ payment_id: Math.max(100, ...allPayments.map((p) => p.payment_id)) + 1, payment_date: data.payment_date || new Date().toISOString().slice(0, 10), amount: settleAmt, voucher_number: null, proof: null });
      obl.paid_date = data.payment_date || new Date().toISOString().slice(0, 10);
      if (obl.amount_remitted >= obl.amount_accrued - 0.001 || data.final_payment) {
        obl.status = "remitted";
      } else {
        obl.status = "partially_remitted";
      }
      obl.remaining_balance = obl.status === "remitted" ? 0 : Math.max(0, round(obl.amount_accrued - obl.amount_remitted));
      obl.payment_difference = obl.status === "remitted" ? round(obl.amount_remitted - obl.amount_accrued) : 0;
      obl.updated_at = new Date().toISOString();
      return obl;
    }
    return apiRequest("POST", `/api/finance/statutory-obligations/${id}/settle`, data, true, (root._intentHeaders ? root._intentHeaders(`/api/finance/statutory-obligations/${id}/settle`, data) : {}));
  },

  // Proof of payment (bank advice or portal receipt) of one remittance; one file per payment, a new upload replaces it
  async uploadStatutoryPaymentProof(paymentId, file) {
    if (_isMock()) {
      for (const obl of FinanceMockState.statutoryObligations || []) {
        const pay = (obl.payments || []).find((p) => p.payment_id === Number(paymentId));
        if (!pay) continue;
        const ext = String((file && file.name) || "").split(".").pop().toLowerCase();
        if (!["pdf", "png", "jpg", "jpeg", "webp", "heic"].includes(ext)) throw new Error("Attach a PDF or an image (PNG, JPG, WEBP, HEIC).");
        pay.proof = { id: Date.now(), file_name: file.name, file_size: file.size || 0, mime_type: file.type || "application/pdf", uploaded_at: new Date().toISOString(), uploaded_by: "mock.admin@hrflow.test" };
        return { ...obl };
      }
      throw new Error("Statutory remittance not found");
    }
    const formData = new FormData();
    formData.append("file", file);
    return apiRequest("POST", `/api/finance/statutory-obligations/payments/${paymentId}/proof`, formData);
  },

  async getStatutoryPaymentProofBlobUrl(paymentId) {
    if (_isMock()) {
      const blob = new Blob([`%PDF-1.4\n% Mock proof of payment ${paymentId}\n%%EOF`], { type: "application/pdf" });
      return URL.createObjectURL(blob);
    }
    const token = typeof TokenStore !== "undefined" ? TokenStore.get() : null;
    const headers = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(`/api/finance/statutory-obligations/payments/${paymentId}/proof`, { headers, credentials: "include" });
    if (!res.ok) throw new Error(`Failed to load proof: ${res.statusText}`);
    return URL.createObjectURL(await res.blob());
  },

  async updateStatutoryObligation(id, data) {
    if (_isMock()) {
      if (data && data.status) {
        throw new Error("Direct status manipulation is forbidden. Status transitions occur only via confirm/adjust or settlement actions.");
      }
      const obl = (FinanceMockState.statutoryObligations || []).find((o) => o.id === Number(id));
      if (!obl) throw new Error(`Statutory obligation #${id} not found`);
      if (data.due_date !== undefined) obl.due_date = data.due_date;
      if (data.notes !== undefined) obl.notes = data.notes;
      obl.updated_at = new Date().toISOString();
      return obl;
    }
    return apiRequest("PATCH", `/api/finance/statutory-obligations/${id}`, data);
  }
  };

  root.FinanceStatutoryApi = FinanceStatutoryApi;
  if (!root.FinanceApi) root.FinanceApi = {};
  Object.assign(root.FinanceApi, FinanceStatutoryApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceStatutoryApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


/**
 * fe/api/finance/imports-api.js
 * Finance API - Bulk / historical import client and mock handlers (D-033, slices I1-I4).
 *
 * The real endpoints are POST /api/finance/imports/{kind}/dry-run and POST /api/finance/imports/{kind}
 * (multipart: manifest + archive). Mock mode reads the manifest text only; it cannot open the ZIP, so it
 * assumes every source_file is present. Mock mode does NOT validate backend-only behaviour (permissions,
 * magic bytes, duplicate fingerprints, storage); those are covered by backend tests.
 */
(function (root) {
  const _isMock = () => (typeof root._isMock === "function" ? root._isMock() : typeof window !== "undefined" && window.location && window.location.search.includes("mock="));

  const FinanceMockState = root.FinanceMockState || (root.FinanceMockState = {});
  if (!FinanceMockState.importBatches) FinanceMockState.importBatches = [];

  // Column lists mirror be/finance/import_manifest.py (plan 25, section 5)
  const COMMON = ["row_ref", "source_file", "confidence", "review_flags", "notes"];
  const KIND_COLUMNS = {
    bills: ["vendor_name", "bill_number", "issue_date", "due_date", "currency", "category", "total_amount", "description", "paid_date", "paid_from_account", "payment_type", "payment_reference", "subscription", "tax_status"],
    cheques: ["account", "cheque_number", "payee", "amount", "currency", "issue_date", "purpose", "destination_account"],
    invoices: ["customer_name", "invoice_number", "issue_date", "due_date", "currency", "description", "amount", "vat_rate", "expected_account", "revenue_channel", "product", "paid_date", "paid_into_account", "payment_reference", "withheld_amount", "ledger_match"],
    transfers: ["from_account", "to_account", "date", "from_amount", "to_amount", "fx_rate", "fee", "exchange_reference"],
    bank_fees: ["account", "date", "amount", "currency", "description", "category", "reference"],
    stripe: ["type", "payment_date", "customer_name", "plan_name", "amount", "fee", "stripe_id", "salesperson", "product", "invoice_number", "payout_account"],
  };
  // Optional for one kind only: the same name is required elsewhere (currency on bills, cheques and invoices)
  const KIND_OPTIONAL = {
    bank_fees: ["currency", "description", "category", "reference"],
    stripe: ["row_ref", "type", "plan_name", "stripe_id", "salesperson", "invoice_number", "payout_account"],
  };
  const OPTIONAL_COLUMNS = ["source_file", "confidence", "review_flags", "notes", "vat_rate", "paid_date", "paid_from_account", "payment_type", "payment_reference", "subscription", "tax_status", "purpose", "destination_account", "expected_account", "revenue_channel", "product", "paid_into_account", "withheld_amount", "ledger_match", "to_amount", "fx_rate", "fee", "exchange_reference"];
  const IMPORT_PERMISSIONS = { bills: "finance.bill.write", cheques: "finance.account.write", invoices: "finance.invoice.write", transfers: "finance.account.write", bank_fees: "finance.account.write", stripe: "finance.account.write" };
  const LIMITS = {
    max_documents_per_run: 50,
    max_request_bytes: 24 * 1024 * 1024,
    max_file_bytes: 10 * 1024 * 1024,
    allowed_extensions: [".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic"],
    low_confidence_threshold: 0.8,
  };

  // Minimal quote-aware CSV reader (mock mode only; the backend does the real parsing)
  const _parseCsv = (text) => {
    const rows = [];
    let row = [], cell = "", quoted = false;
    const src = String(text || "").replace(/^﻿/, "");
    for (let i = 0; i < src.length; i++) {
      const ch = src[i];
      if (quoted) {
        if (ch === '"' && src[i + 1] === '"') { cell += '"'; i++; }
        else if (ch === '"') quoted = false;
        else cell += ch;
      } else if (ch === '"') quoted = true;
      else if (ch === ",") { row.push(cell); cell = ""; }
      else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && src[i + 1] === "\n") i++;
        row.push(cell); cell = "";
        rows.push(row); row = [];
      } else cell += ch;
    }
    if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
    return rows;
  };

  const _isoDate = (s) => /^\d{4}-\d{2}-\d{2}$/.test(s) && !Number.isNaN(Date.parse(s));
  const _finding = (level, code, message) => ({ level, code, message });
  const _statusOf = (findings) => {
    const levels = findings.map((f) => f.level);
    if (levels.includes("error")) return "error";
    if (levels.includes("duplicate")) return "duplicate";
    if (levels.includes("warning")) return "warning";
    return "ok";
  };

  // Mock of the Stripe import (REV-S3): the main checks only; the backend does matching, refunds and invoices
  const _stripeAccount = () => (FinanceMockState.accounts || []).find((a) => String(a.account_number || "").toUpperCase() === "STRIPE" || String(a.account_name || "").toLowerCase() === "stripe");
  const _stripeFindings = (v, options) => {
    const type = (v.type || "payment").toLowerCase();
    const same = (a, b) => String(a || "").toLowerCase() === String(b || "").toLowerCase();
    const amount = Math.abs(Number(v.amount));
    if (!["payment", "charge", "refund", "dispute", "fee", "stripe_fee", "payout"].includes(type)) return [_finding("error", "type_unknown", `Not imported: a '${v.type}' row is not a payment, refund, fee or payout`)];
    if (!_stripeAccount()) return [_finding("error", "stripe_account_missing", "Add one USD account with account number STRIPE (Finance > Accounts) before importing")];
    if (!_isoDate(String(v.payment_date).slice(0, 10))) return [_finding("error", "payment_date_invalid", `payment_date: '${v.payment_date}' is not an ISO date (YYYY-MM-DD)`)];
    if (!(amount > 0)) return [_finding("error", "amount_not_positive", "amount must be more than 0")];
    if (v.stripe_id && (FinanceMockState.stripeIds || []).includes(`${type}:${v.stripe_id}`)) return [_finding("duplicate", "duplicate_existing", `Already imported (${v.stripe_id})`)];
    const product = v.product || options.default_product;
    if (["payment", "charge"].includes(type) && !v.invoice_number) {
      if (!product) return [_finding("error", "product_missing", "Choose the product of the file, or fill product on the row")];
      if (!(FinanceMockState.products || []).some((p) => same(p.code, product) || same(p.name, product))) return [_finding("error", "product_unknown", `'${product}' is not the code or name of one active product`)];
    }
    if (type === "payout" && !(v.payout_account || options.payout_account)) return [_finding("error", "payout_account_missing", "Choose the account the payouts arrive in, or fill payout_account on the row")];
    const fee = Math.abs(Number(v.fee) || 0);
    return [_finding("warning", "will_post_ledger", `Will record ${type} of ${amount.toFixed(2)}${fee ? ` and a fee of ${fee.toFixed(2)}` : ""} (${String(v.payment_date).slice(0, 10)})`)];
  };
  const _stripeCreate = (v, options) => {
    const account = _stripeAccount();
    const type = (v.type || "payment").toLowerCase();
    const out = !["payment", "charge"].includes(type);
    if (!FinanceMockState.transactions) FinanceMockState.transactions = [];
    const post = (row) => {
      const id = Math.max(0, ...FinanceMockState.transactions.map((t) => t.id || 0)) + 1;
      FinanceMockState.transactions.unshift({ id, account_id: account.id, date: String(v.payment_date).slice(0, 10), currency: "USD", payee_type: "none", ...row });
      return id;
    };
    const product = (FinanceMockState.products || []).find((p) => [p.code, p.name].some((x) => String(x || "").toLowerCase() === String(v.product || options.default_product || "").toLowerCase()));
    const id = post({ direction: out ? "out" : "in", amount: Math.abs(Number(v.amount)), description: `Stripe: ${v.customer_name}`, payee_name: v.customer_name,
      reference: v.stripe_id || "", source: out ? "manual" : "revenue_receipt", product_id: product ? product.id : null });
    const fee = Math.abs(Number(v.fee) || 0);
    if (!out && fee) post({ direction: "out", amount: fee, category_name: "Bank Fees", description: `Stripe fee: ${v.customer_name}`, source: "manual" });
    if (v.stripe_id) FinanceMockState.stripeIds = [...(FinanceMockState.stripeIds || []), `${type}:${v.stripe_id}`];
    return id;
  };

  const _mockReport = async (kind, manifestFile, archiveFile, commit, confirmPosting = false, options = {}) => {
    const report = {
      kind, dry_run: !commit, committed: false, manifest_name: manifestFile && manifestFile.name, archive_name: archiveFile && archiveFile.name,
      batch_id: null, rows_total: 0, rows_ok: 0, rows_warning: 0, rows_error: 0, rows_duplicate: 0, rows_posting: 0, rows_created: 0, rows_failed: 0,
      file_errors: [], file_warnings: [], unreferenced_files: [], rows: [],
    };
    if (archiveFile && !/\.zip$/i.test(archiveFile.name || "")) { report.file_errors.push("The archive is not a ZIP file."); return report; }
    const table = _parseCsv(await manifestFile.text()).filter((r) => r.some((c) => String(c).trim()));
    if (!table.length) { report.file_errors.push("The manifest has no header row."); return report; }
    const headers = table[0].map((h) => h.trim());
    const required = COMMON.concat(KIND_COLUMNS[kind] || []).filter((c) => !OPTIONAL_COLUMNS.includes(c) && !(KIND_OPTIONAL[kind] || []).includes(c));
    const missing = required.filter((c) => !headers.includes(c));
    if (missing.length) { report.file_errors.push(`The manifest is missing required column(s) for '${kind}': ${missing.join(", ")}.`); return report; }
    if (table.length === 1) { report.file_errors.push("The manifest has a header but no document rows."); return report; }
    const maxRows = kind === "stripe" ? 500 : LIMITS.max_documents_per_run;
    if (table.length - 1 > maxRows) { report.file_errors.push(`The manifest has more than ${maxRows} documents. Split the batch into smaller runs or compress the PDF copies further, then try again.`); return report; }

    const vendors = (FinanceMockState.vendors || []).map((v) => String(v.name || "").toLowerCase());
    const seenRefs = new Set();
    const seenCheques = new Set();
    table.slice(1).forEach((cells, i) => {
      const v = {};
      headers.forEach((h, idx) => { v[h] = String(cells[idx] || "").trim(); });
      const findings = [];
      if (kind === "stripe") v.row_ref = v.row_ref || v.stripe_id || `line ${i + 2}`;
      if (!v.row_ref) findings.push(_finding("error", "row_ref_missing", "row_ref is required"));
      else if (kind !== "stripe" && seenRefs.has(v.row_ref)) findings.push(_finding("duplicate", "duplicate_row_ref", `row_ref '${v.row_ref}' is already used`));
      seenRefs.add(v.row_ref);
      if (v.review_flags) findings.push(_finding("warning", "review_flagged", `Flagged for review: ${v.review_flags}`));
      if (kind === "stripe") findings.push(..._stripeFindings(v, options));
      if (kind === "cheques") {
        const acct = (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === v.account.toLowerCase() || String(a.id) === v.account);
        if (!v.account) findings.push(_finding("error", "account_missing", "account is required"));
        else if (!acct) findings.push(_finding("error", "account_unknown", `Account '${v.account}' does not exist (use its exact name or id)`));
        else if (acct.account_type !== "bank") findings.push(_finding("error", "account_not_bank", `Cheques must be drawn from a bank account; '${acct.account_name}' is a ${acct.account_type} account`));
        const blank = ["amount", "cheque_number", "issue_date"].filter((f) => !v[f]);
        if (blank.length && v.review_flags) findings.push(_finding("error", "required_blank_flagged", `${blank.join(", ")} blank (flagged: ${v.review_flags}). A cheque cannot be saved without them: enter this one by hand from the scan`));
        else if (blank.length) findings.push(_finding("error", "required_missing", `${blank.join(", ")} is required for a cheque; leave the row out or flag it in review_flags`));
        if (v.issue_date && !_isoDate(v.issue_date)) findings.push(_finding("error", "issue_date_invalid", `issue_date: '${v.issue_date}' is not an ISO date (YYYY-MM-DD)`));
        if (v.amount && !(Number(v.amount) > 0)) findings.push(_finding("error", "amount_not_positive", "amount must be greater than 0"));
        const purpose = (v.purpose || "other").toLowerCase().replace(/[ -]/g, "_");
        if (!["other", "general", "cash_withdrawal", "vendor_payment"].includes(purpose)) findings.push(_finding("error", "purpose_invalid", `purpose '${v.purpose}' is not one of: other, cash_withdrawal, vendor_payment (blank = other)`));
        else if (purpose === "cash_withdrawal") {
          const dest = (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === v.destination_account.toLowerCase() || String(a.id) === v.destination_account);
          if (!v.destination_account) findings.push(_finding("error", "destination_missing", "destination_account is required when purpose is cash_withdrawal"));
          else if (!dest) findings.push(_finding("error", "destination_unknown", `Destination account '${v.destination_account}' does not exist (use its exact name or id)`));
          else if (dest.account_type !== "cash") findings.push(_finding("error", "destination_not_cash", `Destination account '${dest.account_name}' must be a cash account, not ${dest.account_type}`));
        } else if (v.destination_account) findings.push(_finding("error", "destination_not_allowed", "destination_account is only used when purpose is cash_withdrawal"));
        if (!v.payee) findings.push(_finding("warning", "payee_blank", "payee is blank: it is saved empty. Add it in the cheque if needed"));
        if (v.confidence !== "" && Number(v.confidence) < LIMITS.low_confidence_threshold) findings.push(_finding("warning", "low_confidence", `Confidence ${Number(v.confidence)} is below ${LIMITS.low_confidence_threshold}: compare this row with the scan`));
        if (!v.source_file) findings.push(_finding("warning", "no_scan", "No source file: the cheque will be flagged as scan missing"));
        if (acct && v.cheque_number) {
          const key = `${acct.id}:${v.cheque_number}`;
          const existing = (FinanceMockState.cheques || []).find((c) => c.account_id === acct.id && c.cheque_number === v.cheque_number);
          if (existing) findings.push(_finding("duplicate", "duplicate_existing", `Cheque ${v.cheque_number} already exists on ${acct.account_name} as cheque #${existing.id}`));
          else if (seenCheques.has(key)) findings.push(_finding("duplicate", "duplicate_in_manifest", "Same account and cheque number as an earlier line"));
          seenCheques.add(key);
        }
      }
      if (kind === "invoices") {
        const cust = (FinanceMockState.customers || []).find((c) => String(c.name || "").toLowerCase() === v.customer_name.toLowerCase());
        const blank = ["customer_name", "invoice_number", "issue_date", "due_date"].filter((f) => !v[f]);
        if (blank.length) findings.push(_finding("error", "required_missing", `${blank.join(", ")} is required for a sales invoice`));
        else if (!cust) findings.push(_finding("error", "customer_unknown", `Customer '${v.customer_name}' does not exist; customers are never created by an import`));
        ["issue_date", "due_date"].forEach((f) => { if (v[f] && !_isoDate(v[f])) findings.push(_finding("error", `${f}_invalid`, `${f}: '${v[f]}' is not an ISO date (YYYY-MM-DD)`)); });
        if (v.issue_date && v.due_date && v.due_date < v.issue_date) findings.push(_finding("error", "due_before_issue", "due_date cannot precede issue_date"));
        if (v.amount && !(Number(v.amount) > 0)) findings.push(_finding("error", "amount_not_positive", "amount must be greater than 0"));
        if (!v.amount) findings.push(_finding("warning", "amount_missing", "amount is blank: the Draft has no lines. Add them in the Draft"));
        if (!v.source_file) findings.push(_finding("warning", "no_scan", "No source file: the Draft has no scan attached"));
        const existing = (FinanceMockState.invoices || []).find((i) => i.invoice_number === v.invoice_number);
        if (existing && cust && existing.customer_id === cust.id) findings.push(_finding("duplicate", "duplicate_existing", `Invoice ${v.invoice_number} already exists for this customer as invoice #${existing.id}`));
        else if (existing) findings.push(_finding("error", "invoice_number_in_use", `Invoice number '${v.invoice_number}' is already used by invoice #${existing.id} (another customer)`));
      }
      if (kind === "bills") {
        ["issue_date", "due_date"].forEach((f) => { if (v[f] && !_isoDate(v[f])) findings.push(_finding("error", `${f}_invalid`, `${f}: '${v[f]}' is not an ISO date (YYYY-MM-DD)`)); });
        if (v.total_amount && !(Number(v.total_amount) > 0)) findings.push(_finding("error", "total_not_positive", "total_amount must be greater than 0"));
        const known = v.vendor_name && vendors.includes(v.vendor_name.toLowerCase());
        if (!known) {
          if (!v.source_file) findings.push(_finding("error", "vendor_or_file_required", "A Draft needs a known vendor or a source file"));
          else findings.push(_finding("warning", "vendor_unknown", `Vendor '${v.vendor_name}' does not exist; it was not created. Choose a vendor in the Draft`));
        }
        if (/^DUP/i.test(v.bill_number)) findings.push(_finding("duplicate", "duplicate_existing", "Vendor and bill number already exist as bill #3"));
        if (!v.paid_date !== !v.paid_from_account) findings.push(_finding("error", "payment_incomplete", "paid_date and paid_from_account must both be filled, or both left blank for a Draft"));
        else if (v.paid_date && v.paid_from_account) {
          const acct = (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === v.paid_from_account.toLowerCase() || String(a.id) === v.paid_from_account);
          if (!acct) findings.push(_finding("error", "account_unknown", `Account '${v.paid_from_account}' does not exist (use its exact name or id)`));
          else {
            if (v.currency && acct.currency && v.currency.toUpperCase() !== acct.currency.toUpperCase()) findings.push(_finding("error", "currency_mismatch", `currency ${v.currency.toUpperCase()} differs from the paying account's currency ${acct.currency}: a bill is paid from an account in its own currency`));
            findings.push(_finding("warning", "will_post_ledger", `Will pay ${Number(v.total_amount || 0).toFixed(2)} ${acct.currency} from '${acct.account_name}' on ${v.paid_date}: posts one outflow to the ledger`));
          }
        }
        if (v.subscription && !v.paid_date) findings.push(_finding("error", "subscription_needs_payment", "A subscription charge is recorded as paid: fill paid_date and paid_from_account"));
      }
      if (kind === "transfers") {
        const find = (ref) => (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === String(ref).toLowerCase() || String(a.id) === ref);
        const blank = ["from_account", "to_account", "date", "from_amount"].filter((f) => !v[f]);
        if (blank.length) findings.push(_finding("error", "required_missing", `${blank.join(", ")} is required for a transfer`));
        const src = v.from_account ? find(v.from_account) : null;
        const dst = v.to_account ? find(v.to_account) : null;
        if (v.from_account && !src) findings.push(_finding("error", "from_account_unknown", `from_account '${v.from_account}' does not exist (use its exact name or id); accounts are never created by an import`));
        if (v.to_account && !dst) findings.push(_finding("error", "to_account_unknown", `to_account '${v.to_account}' does not exist (use its exact name or id); accounts are never created by an import`));
        if (src && dst && src.id === dst.id) findings.push(_finding("error", "same_account", "from_account and to_account are the same account"));
        if (v.date && !_isoDate(v.date)) findings.push(_finding("error", "date_invalid", `date: '${v.date}' is not an ISO date (YYYY-MM-DD)`));
        if (v.from_amount && !(Number(v.from_amount) > 0)) findings.push(_finding("error", "from_amount_not_positive", "from_amount must be greater than 0"));
        if (src && dst && src.currency !== dst.currency && !v.to_amount && !v.fx_rate) findings.push(_finding("error", "fx_required", `The accounts are in different currencies (${src.currency} to ${dst.currency}): fill to_amount or fx_rate`));
        if (!v.source_file) findings.push(_finding("warning", "no_document", "No source file: the transfer has no supporting document attached"));
        if (src && dst && !findings.some((f) => f.level === "error")) findings.push(_finding("warning", "will_post_ledger", `Will move ${Number(v.from_amount).toFixed(2)} ${src.currency} from '${src.account_name}' to '${dst.account_name}' on ${v.date}: posts the ledger legs to both accounts`));
      }
      if (kind === "bank_fees") {
        const blank = ["account", "date", "amount"].filter((f) => !v[f]);
        if (blank.length) findings.push(_finding("error", "required_missing", `${blank.join(", ")} is required for a bank fee`));
        const acct = v.account ? (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === v.account.toLowerCase()) : null;
        if (v.account && !acct) findings.push(_finding("error", "account_unknown", `account '${v.account}' does not exist (use its exact name); accounts are never created by an import`));
        if (v.date && !_isoDate(v.date)) findings.push(_finding("error", "date_invalid", `date: '${v.date}' is not an ISO date (YYYY-MM-DD)`));
        if (v.amount && !/^\d+(\.\d+)?$/.test(v.amount)) findings.push(_finding("error", "amount_invalid", `amount: '${v.amount}' is not a plain decimal number (use '.' and no thousands separator)`));
        else if (v.amount && !(Number(v.amount) > 0)) findings.push(_finding("error", "amount_not_positive", "amount must be greater than 0"));
        if (acct && v.currency && v.currency.toUpperCase() !== String(acct.currency).toUpperCase()) findings.push(_finding("error", "currency_mismatch", `currency ${v.currency.toUpperCase()} differs from the account currency (${acct.currency})`));
        if (v.category && v.category.toLowerCase() !== "bank fees" && !(FinanceMockState.categories || []).some((c) => String(c.name || "").toLowerCase() === v.category.toLowerCase())) findings.push(_finding("error", "category_unknown", `Category '${v.category}' does not exist`));
        if (acct && !findings.some((f) => f.level === "error")) findings.push(_finding("warning", "will_post_ledger", `Will post a fee of ${Number(v.amount).toFixed(2)} ${acct.currency} out of '${acct.account_name}' on ${v.date}`));
      }
      if (kind === "invoices" && v.revenue_channel && !["local_egp", "overseas_usd", "cash", "intercompany_transfer_us", "other"].includes(v.revenue_channel.toLowerCase())) {
        findings.push(_finding("error", "revenue_channel_invalid", `revenue_channel '${v.revenue_channel}' must be one of: cash, intercompany_transfer_us, local_egp, other, overseas_usd`));
      }
      if (kind === "invoices" && v.expected_account && !(FinanceMockState.accounts || []).some((a) => String(a.account_name || "").toLowerCase() === v.expected_account.toLowerCase() || String(a.id) === v.expected_account)) {
        findings.push(_finding("error", "expected_account_unknown", `Account '${v.expected_account}' does not exist (use its exact name or id)`));
      }
      if (kind === "invoices") {
        const same = (a, b) => String(a || "").toLowerCase() === String(b || "").toLowerCase();
        if (v.product && !(FinanceMockState.products || []).some((p) => same(p.code, v.product) || same(p.name, v.product))) findings.push(_finding("error", "product_unknown", `Product '${v.product}' does not exist (use its code or exact name)`));
        if (v.paid_date || v.paid_into_account) {
          const acct = (FinanceMockState.accounts || []).find((a) => same(a.account_name, v.paid_into_account) || String(a.id) === v.paid_into_account);
          if (!v.paid_date || !v.paid_into_account) findings.push(_finding("error", "payment_incomplete", "paid_date and paid_into_account must both be filled, or every payment column left blank for a Draft"));
          else if (!acct) findings.push(_finding("error", "paid_into_unknown", `Account '${v.paid_into_account}' was not found (use its exact name or id)`));
          else if (v.currency && !same(v.currency, acct.currency)) findings.push(_finding("error", "currency_mismatch", `The invoice is in ${v.currency.toUpperCase()} but '${acct.account_name}' is in ${acct.currency}`));
          else findings.push(_finding("warning", "will_post_ledger", `Will issue the invoice and record ${(Number(v.amount || 0) - Number(v.withheld_amount || 0)).toFixed(2)} ${acct.currency} into '${acct.account_name}' on ${v.paid_date}: posts one inflow to the ledger`));
        }
      }
      report.rows.push({
        row_number: i + 1, line: i + 2, row_ref: v.row_ref, source_file: v.source_file || null,
        status: _statusOf(findings), findings, created_id: null,
        duplicate_of: (() => { const m = ((findings.find((f) => f.code === "duplicate_existing") || {}).message || "").match(/#(\d+)/); return m ? Number(m[1]) : null; })(),
      });
    });

    const count = (s) => report.rows.filter((r) => r.status === s).length;
    const posts = (r) => (r.status === "ok" || r.status === "warning") && r.findings.some((f) => f.code === "will_post_ledger");
    report.rows_posting = report.rows.filter(posts).length;
    if (commit) {
      const importable = report.rows.filter((r) => r.status === "ok" || r.status === "warning");
      if (report.rows_posting && !confirmPosting) {
        const e = new Error(`${report.rows_posting} row(s) will post to the ledger and change account balances. Confirm the posting and send the package again.`);
        e.status = 409;
        throw e;
      }
      if (importable.length) {
        const batchId = FinanceMockState.importBatches.length + 1;
        FinanceMockState.importBatches.push({ id: batchId, kind, rows_created: importable.length });
        report.committed = true;
        report.batch_id = batchId;
        importable.forEach((r, idx) => {
          if (kind === "bills") {
            const src = table.slice(1)[r.row_number - 1];
            const v = {};
            headers.forEach((h, k) => { v[h] = String(src[k] || "").trim(); });
            const id = Math.max(0, ...FinanceMockState.bills.map((b) => b.id)) + 1;
            const vendor = (FinanceMockState.vendors || []).find((x) => String(x.name || "").toLowerCase() === v.vendor_name.toLowerCase());
            FinanceMockState.bills.push({
              id, vendor_id: vendor ? vendor.id : null, vendor_name: vendor ? vendor.name : null, vendor_to_confirm: !vendor,
              suggested_vendor_name: vendor ? null : v.vendor_name || null, bill_number: v.bill_number || null,
              tax_status: (v.currency || "EGP").toUpperCase() !== "EGP" ? null : ({ taxable: "taxable", non_taxable: "non_taxable" })[String(v.tax_status || "").toLowerCase().replace(/[\s-]+/g, "_")] || (vendor && vendor.default_tax_status) || null,
              issue_date: v.issue_date || null, due_date: v.due_date || null, status: "draft", currency: v.currency || "EGP",
              subtotal: Number(v.total_amount) || 0, tax_amount: 0, total: Number(v.total_amount) || 0, amount_paid: 0,
              capture_source: "import", is_reviewed: false, import_batch_id: batchId,
              ...(v.paid_date && v.paid_from_account ? { status: "paid", amount_paid: Number(v.total_amount) || 0 } : {}),
              attachment_name: v.source_file || null, notes: `Imported (batch ${batchId}, row ${v.row_ref}).`,
              created_by: "mock.admin@hrflow.test", created_at: new Date().toISOString(), lines: [],
            });
            r.created_id = id;
          } else if (kind === "cheques") {
            const src = table.slice(1)[r.row_number - 1];
            const v = {};
            headers.forEach((h, k) => { v[h] = String(src[k] || "").trim(); });
            const acct = (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === v.account.toLowerCase() || String(a.id) === v.account);
            const id = Math.max(0, ...(FinanceMockState.cheques || []).map((c) => c.id)) + 1;
            if (!FinanceMockState.cheques) FinanceMockState.cheques = [];
            FinanceMockState.cheques.unshift({
              id, cheque_number: v.cheque_number, account_id: acct.id, account_name: acct.account_name, issue_date: v.issue_date,
              amount: Number(v.amount), currency: v.currency || acct.currency, payee: v.payee, purpose_type: "other", status: "draft",
              posting_policy: "at_issue", fiscal_year: Number(v.issue_date.slice(0, 4)), import_batch_id: batchId,
              notes: `Imported (batch ${batchId}, row ${v.row_ref}).`, created_at: new Date().toISOString(), created_by: "mock.admin@hrflow.test",
              attachments: v.source_file ? [{ id: id * 10, cheque_id: id, file_name: v.source_file, file_size: 0, mime_type: "application/pdf", uploaded_by: "mock.admin@hrflow.test" }] : [],
            });
            r.created_id = id;
          } else if (kind === "invoices") {
            const src = table.slice(1)[r.row_number - 1];
            const v = {};
            headers.forEach((h, k) => { v[h] = String(src[k] || "").trim(); });
            const cust = (FinanceMockState.customers || []).find((c) => String(c.name || "").toLowerCase() === v.customer_name.toLowerCase());
            const id = Math.max(0, ...(FinanceMockState.invoices || []).map((i) => i.id)) + 1;
            const amount = Number(v.amount) || 0;
            if (!FinanceMockState.invoices) FinanceMockState.invoices = [];
            FinanceMockState.invoices.push({
              id, customer_id: cust.id, customer_name: cust.name, invoice_number: v.invoice_number, issue_date: v.issue_date, due_date: v.due_date,
              status: "draft", currency: v.currency || cust.default_currency || "USD", subtotal: amount, vat_rate: 0, tax_amount: 0, total: amount,
              amount_paid: 0, balance: amount, import_batch_id: batchId, has_scan: !!v.source_file, attachment_count: v.source_file ? 1 : 0,
              attachments: v.source_file ? [{ id: id * 10, invoice_id: id, file_name: v.source_file, file_size: 0, mime_type: "application/pdf", uploaded_by: "mock.admin@hrflow.test" }] : [],
              notes: `Imported (batch ${batchId}, row ${v.row_ref}).`, created_at: new Date().toISOString(),
              ...(v.paid_date && v.paid_into_account ? { status: "paid", amount_paid: amount, balance: 0 } : {}),
              lines: amount ? [{ id: id * 10, invoice_id: id, description: v.description || "Invoice total", quantity: 1, unit_price: amount, line_total: amount,
                product_id: ((FinanceMockState.products || []).find((p) => [p.code, p.name].some((x) => String(x || "").toLowerCase() === String(v.product || "").toLowerCase())) || {}).id || null }] : [],
            });
            r.created_id = id;
          } else if (kind === "transfers") {
            const src = table.slice(1)[r.row_number - 1];
            const v = {};
            headers.forEach((h, k) => { v[h] = String(src[k] || "").trim(); });
            const find = (ref) => (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === ref.toLowerCase() || String(a.id) === ref);
            const from = find(v.from_account), to = find(v.to_account);
            if (!FinanceMockState.transfers) FinanceMockState.transfers = [];
            const id = Math.max(0, ...FinanceMockState.transfers.map((t) => t.id || 0)) + 1;
            FinanceMockState.transfers.unshift({
              id, date: v.date, from_account_id: from.id, to_account_id: to.id, from_account_name: from.account_name, to_account_name: to.account_name,
              from_amount: Number(v.from_amount), from_currency: from.currency, to_amount: Number(v.to_amount) || Number(v.from_amount),
              to_currency: to.currency, transfer_type: from.currency === to.currency ? "internal" : "same_bank_fx", settlement_status: "settled",
              exchange_reference: v.exchange_reference || null, note: `Imported transfer [import batch ${batchId}, row ${v.row_ref}]`,
            });
            r.created_id = id;
          } else if (kind === "bank_fees") {
            const src = table.slice(1)[r.row_number - 1];
            const v = {};
            headers.forEach((h, k) => { v[h] = String(src[k] || "").trim(); });
            const acct = (FinanceMockState.accounts || []).find((a) => String(a.account_name || "").toLowerCase() === v.account.toLowerCase());
            if (!FinanceMockState.transactions) FinanceMockState.transactions = [];
            const id = Math.max(0, ...FinanceMockState.transactions.map((t) => t.id || 0)) + 1;
            FinanceMockState.transactions.unshift({
              id, account_id: acct.id, date: v.date, direction: "out", amount: Number(v.amount), currency: acct.currency,
              category_name: v.category || "Bank Fees", payment_type_code: "BANK_FEES", payment_type_name: "Bank Fee", entry_type: "bank_fee",
              reference: v.reference || "", description: v.description || "Bank fees", source: "manual", payee_type: "none",
            });
            r.created_id = id;
          } else if (kind === "stripe") {
            const src = table.slice(1)[r.row_number - 1];
            const v = {};
            headers.forEach((h, k) => { v[h] = String(src[k] || "").trim(); });
            r.created_id = _stripeCreate(v, options);
          } else {
            r.created_id = 9000 + idx;
          }
        });
        report.rows_created = importable.length;
      }
    }
    report.rows_total = report.rows.length;
    report.rows_ok = count("ok");
    report.rows_warning = count("warning");
    report.rows_error = count("error");
    report.rows_duplicate = count("duplicate");
    report.rows_failed = report.rows_error + report.rows_duplicate;
    return report;
  };

  const _post = (kind, suffix, manifestFile, archiveFile, confirmPosting = false, options = {}) => {
    const formData = new FormData();
    formData.append("manifest", manifestFile);
    if (archiveFile) formData.append("archive", archiveFile); // optional: old records often have no document
    if (confirmPosting) formData.append("confirm_posting", "true");
    Object.entries(options).forEach(([key, value]) => { if (value) formData.append(key, value); }); // choices for the whole file
    return apiRequest("POST", `/api/finance/imports/${encodeURIComponent(kind)}${suffix}`, formData);
  };

  const FinanceImportsApi = {
    importKinds() { return Object.keys(KIND_COLUMNS); },
    importPermission(kind) { return IMPORT_PERMISSIONS[kind]; },
    async getImportLimits() {
      if (_isMock()) {
        const can = (k) => typeof SessionInfo === "undefined" || typeof SessionInfo.hasPermission !== "function" || SessionInfo.hasPermission(k);
        return { kinds: Object.keys(IMPORT_PERMISSIONS).filter((k) => can(IMPORT_PERMISSIONS[k])), ...LIMITS };
      }
      return apiRequest("GET", "/api/finance/imports/limits");
    },
    // Template manifest: header row only (no sample data), built in the browser
    getImportTemplateCsv(kind) {
      const cols = kind === "stripe" ? KIND_COLUMNS.stripe : COMMON.concat(KIND_COLUMNS[kind] || []);
      return "﻿" + cols.join(",") + "\r\n";
    },
    async dryRunImport(kind, manifestFile, archiveFile, options = {}) {
      if (_isMock()) return _mockReport(kind, manifestFile, archiveFile, false, false, options);
      return _post(kind, "/dry-run", manifestFile, archiveFile, false, options);
    },
    async commitImport(kind, manifestFile, archiveFile, confirmPosting = false, options = {}) {
      if (_isMock()) return _mockReport(kind, manifestFile, archiveFile, true, confirmPosting, options);
      return _post(kind, "", manifestFile, archiveFile, confirmPosting, options);
    },
  };

  root.FinanceImportsApi = FinanceImportsApi;
  root.FinanceApi = root.FinanceApi || {};
  Object.assign(root.FinanceApi, FinanceImportsApi);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinanceImportsApi;
  }
})(typeof window !== "undefined" ? window : globalThis);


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
