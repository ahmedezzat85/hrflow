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
