/**
 * fe/public/js/finance.js
 * Controller for Finance module sections and employee payslip self-service.
 */

// Global toast wrapper for finance module actions
if (typeof window.showToast !== "function") {
  window.showToast = function (msg, type = "success") {
    if (typeof toast === "function") {
      const icon =
        type === "error"
          ? "fa-solid fa-triangle-exclamation"
          : type === "info"
            ? "fa-solid fa-circle-info"
            : "fa-solid fa-circle-check";
      toast(msg, icon);
    } else {
      console.log(`[Finance Toast ${type}] ${msg}`);
    }
  };
}

// Error text for a failed loader: always names what failed ("Bank statements could not be loaded").
// Server text is appended only when it says more than a bare HTTP status ("Not Found").
const BARE_STATUS_TEXT = /^(not found|bad request|forbidden|unauthorized|internal server error|bad gateway|service unavailable|gateway timeout|request failed \(\d+\)|[a-z ]*failed with status \d+)\.?$/i;
function describeLoadFailure(subject, err) {
  const base = `${subject.charAt(0).toUpperCase()}${subject.slice(1)} could not be loaded`;
  const detail = String((err && err.message) || "").trim();
  return detail && !BARE_STATUS_TEXT.test(detail) ? `${base}: ${detail}` : `${base}.`;
}
window.describeLoadFailure = describeLoadFailure;

const FinanceState = {
  summary: null,
  invoices: [],
  customers: [],
  bills: [],
  vendors: [],
  payrollRuns: [],
  accounts: [],
  categories: [],
  paymentTypes: [],
  subscriptions: [],
  myPayslips: [],
};

// ==========================================
// Shared Money, Date, and Status Semantics (Story 0.2)
// ==========================================
const FinanceFormat = {
  formatMoney(amount, currency = "USD", options = {}) {
    const rawNum = Number(amount);
    const num = isNaN(rawNum) ? 0 : rawNum;
    const isNegative = num < 0;
    const absNum = Math.abs(num);
    const decimals = options.decimals !== undefined ? options.decimals : 2;
    const minDecimals = options.minDecimals !== undefined ? options.minDecimals : decimals;
    const formattedAbs = absNum.toLocaleString("en-US", {
      minimumFractionDigits: minDecimals,
      maximumFractionDigits: decimals,
    });

    const curr = (currency || "USD").toUpperCase().trim();
    const showSign = !!options.showSign;
    const accounting = !!options.accounting;

    let symbol = "";
    let suffix = "";
    let prefix = "";

    if (curr === "USD") {
      symbol = "$";
      suffix = options.showCurrencySuffix ? " USD" : "";
    } else if (curr === "EGP") {
      prefix = "EGP ";
    } else if (curr === "EUR") {
      symbol = "€";
      suffix = " EUR";
    } else {
      prefix = `${curr} `;
    }

    let signStr = "";
    if (isNegative) {
      signStr = "-";
    } else if (showSign && num > 0) {
      signStr = "+";
    }

    if (accounting && isNegative) {
      return `(${prefix || symbol}${formattedAbs}${suffix})`;
    }

    if (prefix) {
      return `${signStr}${prefix}${formattedAbs}`;
    }

    return `${signStr}${symbol}${formattedAbs}${suffix}`;
  },

  escapeHtml(str) {
    return window.escapeHtml(str);
  },

  // A voucher number as people see it (D-075): the sequence alone, without year, leading zeros or V (260063 -> 63)
  voucherNo(v) {
    const s = String(v == null ? "" : v).trim().replace(/^V/, "");
    return /^\d{3,}$/.test(s) ? String(parseInt(s.slice(2), 10)) : s;
  },

  renderMoneyHtml(amount, currency = "USD", options = {}) {
    const rawNum = Number(amount);
    const num = isNaN(rawNum) ? 0 : rawNum;
    const formatted = this.formatMoney(num, currency, options);
    const isNegative = num < 0;
    const isPositive = num > 0;
    const curr = (currency || "USD").toUpperCase().trim();

    let stateClass = "money-zero";
    let signWord = "";
    if (isNegative) {
      stateClass = "money-negative";
      signWord = "negative ";
    } else if (isPositive) {
      stateClass = "money-positive";
      if (options.showSign) signWord = "positive ";
    }

    const currencyWords = {
      USD: "US Dollars",
      EGP: "Egyptian Pounds",
      EUR: "Euros",
      GBP: "British Pounds",
    };
    const currName = currencyWords[curr] || curr;
    const decimals = options.decimals !== undefined ? options.decimals : 2;
    const accessibleLabel = `${signWord}${Math.abs(num).toFixed(decimals)} ${currName}`;

    return `<span class="money ${stateClass} ${options.extraClass || ""}" aria-label="${accessibleLabel}" role="text">${formatted}</span>`;
  },

  formatFinanceDate(dateVal, options = {}) {
    if (!dateVal) return "—";
    const str = String(dateVal).trim();
    if (!str || str === "--" || str === "—") return "—";

    const d = new Date(str);
    if (isNaN(d.getTime())) return str;

    const year = d.getFullYear();
    const month = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    const datePart = `${year}-${month}-${day}`;

    const hasTime = str.includes("T") || (str.includes(" ") && str.includes(":"));
    if (options.includeTime || (hasTime && options.includeTime !== false)) {
      const hours = String(d.getHours()).padStart(2, "0");
      const minutes = String(d.getMinutes()).padStart(2, "0");
      let tz = "UTC";
      try {
        const parts = new Intl.DateTimeFormat("en-US", { timeZoneName: "short" }).formatToParts(d);
        const tzPart = parts.find((p) => p.type === "timeZoneName");
        if (tzPart && tzPart.value) tz = tzPart.value;
      } catch (_) { }

      return `${datePart} ${hours}:${minutes} (${tz})`;
    }

    return datePart;
  },

  getDerivedInvoiceStatus(inv) {
    if (!inv) return "draft";
    const rawStatus = (inv.status || "draft").toLowerCase().trim();
    if (rawStatus === "void" || rawStatus === "cancelled") return "void";
    // Server-owned status (D-022). Overdue is a separate flag (inv.is_overdue), not a status.
    return rawStatus;
  },

  getDerivedBillStatus(bill) {
    // Server-owned status (D-016). Overdue is a separate flag (bill.is_overdue), not a status.
    if (!bill) return "draft";
    const raw = (bill.status || "draft").toLowerCase().trim();
    return raw === "cancelled" ? "void" : raw;
  },

  STATUS_MAP: {
    invoice: {
      draft: { label: "Draft", badgeClass: "badge-pending", icon: "fa-solid fa-file-pen" },
      sent: { label: "Sent", badgeClass: "badge-info", icon: "fa-solid fa-paper-plane" },
      partially_paid: { label: "Partially Paid", badgeClass: "badge-warning", icon: "fa-solid fa-circle-half-stroke" },
      paid: { label: "Paid", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      overdue: { label: "Overdue", badgeClass: "badge-rejected", icon: "fa-solid fa-circle-exclamation" },
      void: { label: "Void", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
    bill: {
      draft: { label: "Draft", badgeClass: "badge-grey", icon: "fa-solid fa-file-pen" },
      pending_approval: { label: "Pending Approval", badgeClass: "badge-info", icon: "fa-solid fa-user-check" },
      rejected: { label: "Rejected", badgeClass: "badge-rejected", icon: "fa-solid fa-circle-xmark" },
      approved: { label: "Approved", badgeClass: "badge-primary", icon: "fa-solid fa-circle-check" },
      scheduled: { label: "Scheduled", badgeClass: "badge-secondary", icon: "fa-solid fa-calendar-check" },
      partially_paid: { label: "Partially Paid", badgeClass: "badge-warning", icon: "fa-solid fa-circle-half-stroke" },
      paid: { label: "Paid", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      void: { label: "Void", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
    transfer: {
      completed: { label: "Completed", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      pending: { label: "Pending", badgeClass: "badge-pending", icon: "fa-solid fa-clock" },
      cancelled: { label: "Cancelled", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
    cheque: {
      draft: { label: "Draft", badgeClass: "badge-pending", icon: "fa-solid fa-file-pen" },
      issued: { label: "Issued", badgeClass: "badge-info", icon: "fa-solid fa-stamp" },
      outstanding: { label: "Outstanding", badgeClass: "badge-warning", icon: "fa-solid fa-hourglass-half" },
      cleared: { label: "Cleared", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      bounced: { label: "Bounced", badgeClass: "badge-rejected", icon: "fa-solid fa-triangle-exclamation" },
      stopped: { label: "Stopped", badgeClass: "badge-danger", icon: "fa-solid fa-hand" },
      voided: { label: "Voided", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
      replaced: { label: "Replaced", badgeClass: "badge-secondary", icon: "fa-solid fa-arrows-rotate" },
    },
    statement: {
      imported: { label: "Imported", badgeClass: "badge-info", icon: "fa-solid fa-file-import" },
      partially_reconciled: { label: "Partial", badgeClass: "badge-warning", icon: "fa-solid fa-circle-half-stroke" },
      reconciled: { label: "Reconciled", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
    },
    subscription: {
      active: { label: "Active", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      paused: { label: "Paused", badgeClass: "badge-warning", icon: "fa-solid fa-circle-pause" },
      cancelled: { label: "Cancelled", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
      inactive: { label: "Inactive", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
    account: {
      active: { label: "Active", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      inactive: { label: "Inactive", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
    customer: {
      active: { label: "Active", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      inactive: { label: "Inactive", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
    vendor: {
      active: { label: "Active", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      inactive: { label: "Inactive", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
    payroll: {
      draft: { label: "Draft", badgeClass: "badge-pending", icon: "fa-solid fa-file-pen" },
      approved: { label: "Approved", badgeClass: "badge-info", icon: "fa-solid fa-clipboard-check" },
      paid: { label: "Paid", badgeClass: "badge-approved", icon: "fa-solid fa-circle-check" },
      cancelled: { label: "Cancelled", badgeClass: "badge-grey", icon: "fa-solid fa-ban" },
    },
  },

  formatStatusBadge(entityType, status, options = {}) {
    const norm = (status || "").toLowerCase().trim();
    const entityMap = this.STATUS_MAP[entityType] || {};
    const item = entityMap[norm] || {
      label: (status || "Unknown").toUpperCase(),
      badgeClass: "badge-grey",
      icon: "fa-solid fa-circle-info",
    };
    const label = options.customLabel || item.label;
    return `<span class="badge ${item.badgeClass} status-badge-wrap" role="status" aria-label="Status: ${label}"><i class="${item.icon}" aria-hidden="true"></i> ${label}</span>`;
  },

  formatMaskedAccountNumber(raw, isCash = false) {
    if (!raw) return "—";
    const str = String(raw).trim();
    if (!str || str === "—" || str === "--") return "—";
    if (isCash) return str;
    if (str.length <= 4) return str;
    const last4 = str.slice(-4);
    return `•••• ${last4}`;
  },
};

// ==========================================
// Finance UI helpers (restyle v2, D-027): class-based markup only, no colour literals.
// Styles live in src/styles/modules/finance-v2.css under the .fv scope.
// ==========================================
const FinanceUI = {
  HUES: ["blue", "orange", "teal", "violet", "green", "pink", "sky", "ochre"],

  // Stable identity colour per record id: slot = ((id - 1) mod 8) + 1 (doc 21 section 3.3).
  hueForId(id) {
    const n = parseInt(id, 10);
    if (!Number.isFinite(n)) return this.HUES[0];
    return this.HUES[(((n - 1) % 8) + 8) % 8];
  },

  // Backend colour when present and valid; otherwise the index in sort order; "Other"/inactive are faint.
  hueForCategory(category, sortedCategories) {
    if (!category) return "faint";
    if (category.is_active === false || category.active === false) return "faint";
    const name = String(category.name || "").trim().toLowerCase();
    if (name === "other") return "faint";
    if (category.color && this.HUES.includes(category.color)) return category.color;
    const list = Array.isArray(sortedCategories) ? sortedCategories : [];
    const idx = list.findIndex((c) => c === category || (c && category.id !== undefined && c.id === category.id));
    return this.HUES[(idx >= 0 ? idx : 0) % 8];
  },

  initials(name) {
    const words = String(name || "").replace(/[^\p{L}\p{N}\s]/gu, " ").trim().split(/\s+/).filter(Boolean);
    if (!words.length) return "?";
    if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
    return (words[0][0] + words[1][0]).toUpperCase();
  },

  esc(v) {
    return FinanceFormat.escapeHtml(v === undefined || v === null ? "" : String(v));
  },

  avatar(name, hue, size) {
    const sz = size === "lg" ? " fv-avatar--lg" : "";
    return `<span class="fv-avatar fv-hue-${this.esc(hue || "blue")}${sz}" aria-hidden="true">${this.esc(this.initials(name))}</span>`;
  },

  dot(hue) {
    return `<span class="fv-dot fv-hue-${this.esc(hue || "faint")}" aria-hidden="true"></span>`;
  },

  // Status text -> pill group (doc 21 section 3.2).
  STATUS_GROUPS: {
    draft: "draft",
    pending_approval: "waiting", pending: "waiting", estimated: "waiting", needs_review: "waiting", outstanding: "waiting",
    awaiting_second_leg: "waiting", notice_due: "waiting", awaiting_leg: "waiting",
    approved: "open", sent: "open", issued: "open", accrued: "open",
    scheduled: "planned",
    partially_paid: "part", partial: "part",
    paid: "settled", cleared: "settled", remitted: "settled", reconciled: "settled", active: "settled", completed: "settled",
    rejected: "problem", bounced: "problem", stopped: "problem", urgent: "problem", overdue: "problem",
    void: "closed", voided: "closed", inactive: "closed", closed: "closed", replaced: "closed", cancelled: "closed",
  },

  statusGroup(status) {
    const key = String(status || "").toLowerCase().trim().replace(/[\s-]+/g, "_");
    return this.STATUS_GROUPS[key] || "closed";
  },

  // attrs: raw, caller-escaped attribute string (for example role/aria-label); extraClass: legacy hook classes.
  statusPill(group, label, attrs, extraClass) {
    const g = this.STATUS_GROUPS[group] ? this.STATUS_GROUPS[group] : group;
    return `<span class="fv-status fv-status--${this.esc(g)}${extraClass ? " " + this.esc(extraClass) : ""}"${attrs ? " " + attrs : ""}><span class="fv-status__dot" aria-hidden="true"></span>${this.esc(label)}</span>`;
  },

  // Category colours: list loaded once by the page that shows categories (sorted like the category dropdowns).
  _categories: [],
  setCategories(list) {
    this._categories = (Array.isArray(list) ? list : []).slice().sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0) || String(a.name || "").localeCompare(String(b.name || "")));
  },
  categoryHueByName(name) {
    const key = String(name || "").trim().toLowerCase();
    const cat = this._categories.find((c) => String(c.name || "").trim().toLowerCase() === key);
    if (!cat) return "faint";
    return this.hueForCategory(cat, this._categories);
  },
  _categoriesLoadedAt: 0,
  async loadCategories() {
    if (this._categories.length && Date.now() - this._categoriesLoadedAt < 60000) return;
    try {
      this._categoriesLoadedAt = Date.now();
      if (typeof FinanceApi !== "undefined" && typeof FinanceApi.getCategories === "function") {
        this.setCategories(await FinanceApi.getCategories());
      }
    } catch (_) { /* dots fall back to the neutral colour */ }
  },
  categoryCell(name) {
    const label = name || "General";
    return `<span class="fv-with-dot">${this.dot(this.categoryHueByName(label))}<span>${this.esc(label)}</span></span>`;
  },

  // Paid-from account with its book underneath, the same look as "Paid from" on Subscriptions.
  // `expected` marks a book that was inferred (the bill is not paid yet) rather than read from a payment.
  sourceCell(accountName, bookCode, expected) {
    const book = bookCode === "overseas" ? "overseas" : "local";
    const label = (book === "overseas" ? "Overseas" : "Local") + (expected ? " (expected)" : "");
    const name = accountName ? `<span>${this.esc(accountName)}</span>` : "";
    return `<div class="fv-date fv-source">${name}<span class="fv-book-chip fv-book-chip--${book}" data-book-chip>${this.esc(label)}</span></div>`;
  },

  // Area tile: overview/sales/spend/banking/reports/settings.
  AREAS: {
    overview: { hue: "blue", icon: "fa-grip", name: "Overview" },
    sales: { hue: "teal", icon: "fa-arrow-down", name: "Sales" },
    spend: { hue: "orange", icon: "fa-arrow-up", name: "Spend" },
    banking: { hue: "sky", icon: "fa-building-columns", name: "Banking" },
    reports: { hue: "violet", icon: "fa-chart-column", name: "Reports" },
    settings: { hue: "slate", icon: "fa-sliders", name: "Settings" },
  },

  areaTile(area, iconClass, size) {
    const a = this.AREAS[area] || this.AREAS.overview;
    const icon = iconClass || a.icon;
    const sz = size === "lg" ? " fv-tile--lg" : "";
    return `<span class="fv-tile fv-hue-${a.hue}${sz}" aria-hidden="true"><i class="fa-solid ${this.esc(icon)}"></i></span>`;
  },

  // "1 Sep 2026" (keeps the year). Accepts ISO strings; no timezone shift for date-only values.
  formatDate(value) {
    if (!value) return "—";
    const s = String(value).trim();
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    if (m) return `${parseInt(m[3], 10)} ${months[parseInt(m[2], 10) - 1]} ${m[1]}`;
    const d = new Date(s);
    if (isNaN(d.getTime())) return s;
    return `${d.getDate()} ${months[d.getMonth()]} ${d.getFullYear()}`;
  },

  // tone: "late" | "warn" | "info"; opts: { title (tooltip for the note), extraHtml (more note lines) }
  dateCell(date, note, tone, opts) {
    const o = opts || {};
    const n = note ? `<span class="fv-note fv-note--${this.esc(tone || "info")}"${o.title ? ` title="${this.esc(o.title)}"` : ""}>${this.esc(note)}</span>` : "";
    return `<div class="fv-date"><span>${this.esc(this.formatDate(date))}</span>${n}${o.extraHtml || ""}</div>`;
  },

  // Navy amount, optional second line and part-paid progress bar (pct 0..100).
  amountCell(amount, currency, subText, progressPct) {
    const curr = String(currency || "USD").toUpperCase().trim();
    const full = FinanceFormat.formatMoney(amount, curr);
    let body;
    if (curr === "USD") {
      body = this.esc(full);
    } else {
      const rest = full.startsWith(curr + " ") ? full.slice(curr.length + 1) : full;
      body = `<span class="fv-cur">${this.esc(curr)}</span> ${this.esc(rest)}`;
    }
    let sub = "";
    if (subText) sub = `<span class="fv-sub">${this.esc(subText)}</span>`;
    let bar = "";
    if (progressPct !== undefined && progressPct !== null) {
      const pct = Math.max(0, Math.min(100, Number(progressPct) || 0));
      bar = `<span class="fv-progress" role="presentation"><span class="fv-progress__fill" style="width:${pct}%"></span></span>`;
    }
    return `<div class="fv-amount"><span class="fv-amount__value">${body}</span>${sub}${bar}</div>`;
  },

  // Money with a muted currency prefix, as text (card values and footers). USD keeps the symbol.
  moneyHtml(amount, currency) {
    const curr = String(currency || "USD").toUpperCase().trim();
    const full = FinanceFormat.formatMoney(amount, curr);
    if (curr === "USD" || !full.includes(curr + " ")) return this.esc(full);
    const neg = full.startsWith("-") ? "-" : "";
    const rest = full.slice(full.indexOf(curr + " ") + curr.length + 1);
    return `<span class="fv-cur">${this.esc(curr)}</span> ${neg}${this.esc(rest)}`;
  },

  // The plain number of a money value, for tables that state the currency once in the footer.
  plainNumber(amount, currency) {
    const curr = String(currency || "USD").toUpperCase().trim();
    const full = FinanceFormat.formatMoney(amount, curr);
    return full.replace(curr + " ", "").replace(/^(-?)\$/, "$1");
  },

  // Row actions: one text button plus up to three icon buttons (doc 21 section 3.5).
  // primary: { label, onclick, kind: "fill"|"outline", id, className, attrs, disabled }
  // icons:   [{ icon, label, onclick, id, className, attrs, disabled }] (max 3)
  rowActions(spec) {
    const s = spec || {};
    let html = "";
    if (s.primary) {
      const p = s.primary;
      const cls = `btn btn-sm ${p.kind === "outline" ? "btn-outline" : "btn-fill"} fv-row-btn ${p.className || ""}`.trim();
      html += `<button type="button" class="${this.esc(cls)}"${p.id ? ` id="${this.esc(p.id)}"` : ""}${p.onclick ? ` onclick="${p.onclick}"` : ""}${p.disabled ? " disabled" : ""}${p.attrs ? " " + p.attrs : ""}>${this.esc(p.label)}</button>`;
    }
    (s.icons || []).slice(0, 3).forEach((ic) => {
      // slot: keeps icon columns aligned across rows when an action does not apply.
      if (!ic || ic.slot) { html += '<span class="fv-icon-slot" aria-hidden="true"></span>'; return; }
      const cls = `fv-icon-btn ${ic.className || ""}`.trim();
      html += `<button type="button" class="${this.esc(cls)}"${ic.id ? ` id="${this.esc(ic.id)}"` : ""} title="${this.esc(ic.label)}" aria-label="${this.esc(ic.ariaLabel || ic.label)}"${ic.onclick ? ` onclick="${ic.onclick}"` : ""}${ic.disabled ? " disabled" : ""}${ic.attrs ? " " + ic.attrs : ""}><i class="fa-solid ${this.esc(ic.icon)}" aria-hidden="true"></i></button>`;
    });
    return `<div class="fv-row-actions">${html}</div>`;
  },
};
window.FinanceUI = FinanceUI;

// Global aliases for convenience
window.FinanceFormat = FinanceFormat;
window.formatMoney = FinanceFormat.formatMoney.bind(FinanceFormat);
window.renderMoneyHtml = FinanceFormat.renderMoneyHtml.bind(FinanceFormat);
window.formatFinanceDate = FinanceFormat.formatFinanceDate.bind(FinanceFormat);
window.formatStatusBadge = FinanceFormat.formatStatusBadge.bind(FinanceFormat);
window.formatMaskedAccountNumber = FinanceFormat.formatMaskedAccountNumber.bind(FinanceFormat);
window.getDerivedInvoiceStatus = FinanceFormat.getDerivedInvoiceStatus.bind(FinanceFormat);
window.getDerivedBillStatus = FinanceFormat.getDerivedBillStatus.bind(FinanceFormat);

// ==========================================
// Accessible Dialog and Form Foundation (Story 0.3)
// ==========================================
const FinanceForm = {
  showFieldError(inputOrId, message) {
    this.setFieldError(inputOrId, message);
  },

  setFieldError(inputOrId, message) {
    const input = typeof inputOrId === "string" ? document.getElementById(inputOrId) : inputOrId;
    if (!input) return;

    input.classList.add("is-invalid");
    input.setAttribute("aria-invalid", "true");

    const fieldWrap = input.closest(".form-field") || input.parentElement;
    const errorId = (input.id || "field_" + Math.random().toString(36).substr(2, 6)) + "-error";

    let errEl = fieldWrap ? fieldWrap.querySelector(".field-error-msg") : document.getElementById(errorId);
    if (!errEl) {
      errEl = document.createElement("div");
      errEl.className = "field-error-msg";
      errEl.id = errorId;
      errEl.setAttribute("role", "alert");
      if (fieldWrap) {
        fieldWrap.appendChild(errEl);
      } else {
        input.insertAdjacentElement("afterend", errEl);
      }
    }
    errEl.innerHTML = `<i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i> <span>${escapeHtml(message)}</span>`;
    errEl.style.display = "flex";

    // Update aria-describedby without losing existing descriptions
    const current = input.getAttribute("aria-describedby") || "";
    const tokens = current.split(/\s+/).filter(Boolean);
    if (!tokens.includes(errorId)) {
      tokens.push(errorId);
      input.setAttribute("aria-describedby", tokens.join(" "));
    }
  },

  clearFieldError(inputOrId) {
    const input = typeof inputOrId === "string" ? document.getElementById(inputOrId) : inputOrId;
    if (!input) return;

    input.classList.remove("is-invalid");
    input.removeAttribute("aria-invalid");

    const errorId = input.id ? `${input.id}-error` : null;
    const fieldWrap = input.closest(".form-field") || input.parentElement;
    const errEl = fieldWrap ? fieldWrap.querySelector(".field-error-msg") : (errorId ? document.getElementById(errorId) : null);
    if (errEl) errEl.remove();

    if (errorId && input.hasAttribute("aria-describedby")) {
      const remaining = (input.getAttribute("aria-describedby") || "")
        .split(/\s+/)
        .filter((tok) => tok && tok !== errorId);
      if (remaining.length > 0) {
        input.setAttribute("aria-describedby", remaining.join(" "));
      } else {
        input.removeAttribute("aria-describedby");
      }
    }
  },

  clearErrors(containerOrId) {
    const container = typeof containerOrId === "string" ? document.getElementById(containerOrId) : containerOrId;
    if (!container) return;

    // Remove summary banners
    const summaries = container.querySelectorAll(".form-error-summary");
    summaries.forEach((s) => s.remove());

    // Remove is-invalid classes and aria-invalid
    container.querySelectorAll(".is-invalid").forEach((el) => {
      el.classList.remove("is-invalid");
      el.removeAttribute("aria-invalid");
    });

    // Remove field error messages
    container.querySelectorAll(".field-error-msg").forEach((el) => el.remove());

    // Clean up aria-describedby references
    container.querySelectorAll("[aria-describedby]").forEach((el) => {
      const remaining = (el.getAttribute("aria-describedby") || "")
        .split(/\s+/)
        .filter((tok) => tok && !tok.endsWith("-error"));
      if (remaining.length > 0) {
        el.setAttribute("aria-describedby", remaining.join(" "));
      } else {
        el.removeAttribute("aria-describedby");
      }
    });
  },

  showErrorSummary(containerOrId, errors) {
    // errors: array of { fieldId: string, message: string }
    const container = typeof containerOrId === "string" ? document.getElementById(containerOrId) : containerOrId;
    if (!container || !errors || errors.length === 0) return;

    this.clearErrors(container);

    // Set inline field errors
    errors.forEach((err) => {
      if (err.fieldId) {
        this.setFieldError(err.fieldId, err.message);
      }
    });

    // Build accessible error summary banner
    const summary = document.createElement("div");
    summary.className = "form-error-summary";
    summary.setAttribute("role", "alert");
    summary.setAttribute("aria-live", "assertive");
    summary.setAttribute("tabindex", "-1");

    const count = errors.length;
    const titleText = count === 1 ? "There is 1 problem with your submission:" : `There are ${count} problems with your submission:`;

    let listHtml = '<ul class="form-error-summary-list">';
    errors.forEach((err) => {
      if (err.fieldId) {
        listHtml += `<li><a href="#${escapeHtml(err.fieldId)}" data-focus-field="${escapeHtml(err.fieldId)}">${escapeHtml(err.message)}</a></li>`;
      } else {
        listHtml += `<li>${escapeHtml(err.message)}</li>`;
      }
    });
    listHtml += "</ul>";

    summary.innerHTML = `
      <div class="form-error-summary-head">
        <i class="fa-solid fa-circle-exclamation" aria-hidden="true"></i>
        <strong>${titleText}</strong>
      </div>
      ${listHtml}
    `;

    summary.addEventListener("click", (e) => {
      const link = e.target.closest("[data-focus-field]");
      if (!link) return;
      e.preventDefault();
      const target = document.getElementById(link.dataset.focusField);
      if (target) {
        target.focus();
        if (target.scrollIntoView) target.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    });

    const targetBody = container.querySelector(".modal-body") || container;
    targetBody.insertAdjacentElement("afterbegin", summary);

    // Focus summary container so screen readers announce it immediately
    setTimeout(() => {
      if (typeof summary.focus === "function") summary.focus();
    }, 50);
  },

  validateRequiredFields(containerOrId, requiredRules) {
    const container = typeof containerOrId === "string" ? document.getElementById(containerOrId) : containerOrId;
    const errors = [];

    requiredRules.forEach((rule) => {
      const el = document.getElementById(rule.id);
      const val = el ? (el.value || "").trim() : "";
      const isValid = rule.check ? rule.check(val, el) : Boolean(val);
      if (!isValid) {
        errors.push({
          fieldId: rule.id,
          message: rule.message || `${rule.label || "This field"} is required.`,
        });
      }
    });

    if (errors.length > 0) {
      this.showErrorSummary(container, errors);
      return false;
    }

    this.clearErrors(container);
    return true;
  }
};

window.FinanceForm = FinanceForm;

function initAccessibleTablist(containerOrId) {
  const container = typeof containerOrId === "string" ? document.getElementById(containerOrId) : containerOrId;
  if (!container) return;

  if (!container.getAttribute("role")) container.setAttribute("role", "tablist");
  const tabs = Array.from(container.querySelectorAll(".filter-tab, [data-tab], button"));

  tabs.forEach((tab, index) => {
    tab.setAttribute("role", "tab");
    const isActive = tab.classList.contains("active");
    tab.setAttribute("aria-selected", isActive ? "true" : "false");
    tab.setAttribute("tabindex", isActive ? "0" : "-1");

    tab.addEventListener("keydown", (e) => {
      let targetIndex = -1;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") {
        targetIndex = (index + 1) % tabs.length;
      } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
        targetIndex = (index - 1 + tabs.length) % tabs.length;
      } else if (e.key === "Home") {
        targetIndex = 0;
      } else if (e.key === "End") {
        targetIndex = tabs.length - 1;
      }

      if (targetIndex !== -1) {
        e.preventDefault();
        const targetTab = tabs[targetIndex];
        tabs.forEach((t) => {
          t.setAttribute("aria-selected", "false");
          t.setAttribute("tabindex", "-1");
        });
        targetTab.setAttribute("aria-selected", "true");
        targetTab.setAttribute("tabindex", "0");
        targetTab.focus();
        targetTab.click();
      }
    });
  });
}
window.initAccessibleTablist = initAccessibleTablist;


// ==========================================
// Accessible Tablist Initialization (Story 0.3)
// ==========================================
function setupFinanceAccessibility() {
  document.querySelectorAll('.filter-tabs, [role="tablist"]').forEach((tl) => {
    initAccessibleTablist(tl);
  });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", setupFinanceAccessibility);
} else {
  setupFinanceAccessibility();
}
window.setupFinanceAccessibility = setupFinanceAccessibility;
// ==========================================
// Safe Financial Command Framework (Story 0.4)
// ==========================================
const FinanceCommand = {
  _resolveConfirm: null,
  _invokingElement: null,

  confirmAction(options = {}) {
    return new Promise((resolve) => {
      const modal = document.getElementById("financeConfirmModal");
      if (!modal) {
        // The confirmation dialog is part of the shell; without it nothing destructive may run.
        console.error("financeConfirmModal is missing; action not confirmed.");
        return resolve({ confirmed: false, reason: "" });
      }

      this._invokingElement = document.activeElement;
      this._resolveConfirm = resolve;

      const titleEl = document.getElementById("financeConfirmTitle");
      if (titleEl) titleEl.textContent = options.title || "Confirm Action";

      const subEl = document.getElementById("financeConfirmSubtitle");
      if (subEl) {
        if (options.subtitle) {
          subEl.textContent = options.subtitle;
          subEl.style.display = "block";
        } else {
          subEl.textContent = "";
          subEl.style.display = "none";
        }
      }

      if (options.tone) {
        modal.classList.remove("fv-area-slate", "fv-area-danger", "fv-area-violet");
        modal.classList.add(`fv-area-${options.tone}`);
      } else {
        modal.classList.remove("fv-area-violet");
        modal.classList.add("fv-area-slate");
      }

      const iconEl = document.getElementById("financeConfirmIcon");
      if (iconEl) {
        if (options.iconSvg) {
          iconEl.className = `fv-tile fv-tile--lg ${options.tone ? "fv-tile--" + options.tone : "fv-tile--violet"}`;
          iconEl.innerHTML = options.iconSvg;
        } else {
          const iconClass = options.icon || (options.severity === "warning" ? "fa-solid fa-triangle-exclamation" : "fa-solid fa-circle-exclamation");
          iconEl.className = `fv-tile fv-tile--lg ${options.severity === "warning" ? "fv-tile--warning" : "fv-tile--danger"}`;
          iconEl.innerHTML = `<i class="${iconClass}"></i>`;
        }
      }

      const summaryEl = document.getElementById("financeConfirmTargetSummary");
      if (summaryEl) {
        if (options.summary) {
          summaryEl.innerHTML = options.summary;
          summaryEl.style.display = "block";
        } else {
          summaryEl.style.display = "none";
        }
      }

      const tilesEl = document.getElementById("financeConfirmTiles");
      if (tilesEl) {
        if (Array.isArray(options.tiles) && options.tiles.length > 0) {
          tilesEl.style.display = "grid";
          const safe = (v) => (typeof escapeHtml === "function" ? escapeHtml(v) : String(v));
          tilesEl.innerHTML = options.tiles.map(t => `
            <div style="padding: 10px 12px; border-radius: 12px; background: ${t.tone === 'amber' ? 'var(--warning-soft)' : 'var(--fv-surface-soft)'};">
              <div style="font-size: 12px; color: ${t.tone === 'amber' ? 'var(--warning-text, var(--warning))' : 'var(--ink-muted)'};">${safe(t.label)}</div>
              <div style="font-weight: 700; color: var(--ink-strong); font-size: 14px;">${safe(t.value)}</div>
            </div>
          `).join('');
        } else {
          tilesEl.style.display = "none";
          tilesEl.innerHTML = "";
        }
      }

      const descEl = document.getElementById("financeConfirmDescription");
      if (descEl) descEl.textContent = options.consequence || "Are you sure you want to proceed?";

      const reasonGroup = document.getElementById("financeConfirmReasonGroup");
      const reasonInput = document.getElementById("financeConfirmReason");
      if (reasonInput) {
        reasonInput.value = "";
        FinanceForm.clearFieldError(reasonInput);
      }
      if (reasonGroup) {
        reasonGroup.style.display = options.requireReason ? "flex" : "none";
      }

      // Optional date: options.dateField = { label, value, min, max } (YYYY-MM-DD); returned as `date`
      const dateGroup = document.getElementById("financeConfirmDateGroup");
      const dateInput = document.getElementById("financeConfirmDate");
      const df = options.dateField || null;
      this._confirmDateField = df;
      if (dateGroup && dateInput) {
        dateGroup.style.display = df ? "" : "none";
        const dateErr = document.getElementById("financeConfirmDate_error");
        if (dateErr) dateErr.style.display = "none";
        FinanceForm.clearFieldError(dateInput);
        if (df) {
          document.getElementById("financeConfirmDateLabel").textContent = df.label || "Date";
          dateInput.min = df.min || "";
          dateInput.max = df.max || "";
          dateInput.value = df.value || "";
        }
      }

      const submitBtn = document.getElementById("financeConfirmSubmitBtn");
      if (submitBtn) {
        submitBtn.textContent = options.actionLabel || "Confirm";
        submitBtn.className = options.actionClass || "btn btn-danger";
      }

      const onKeyDown = (e) => {
        if (e.key === "Escape") {
          document.removeEventListener("keydown", onKeyDown);
          this.handleConfirmCancel();
        }
      };
      this._escapeHandler = onKeyDown;
      document.addEventListener("keydown", onKeyDown);

      openModal("financeConfirmModal");
      if (options.requireReason && reasonInput) {
        setTimeout(() => reasonInput.focus(), 50);
      } else if (submitBtn) {
        setTimeout(() => submitBtn.focus(), 50);
      }
    });
  },

  handleConfirmSubmit() {
    const modal = document.getElementById("financeConfirmModal");
    const reasonGroup = document.getElementById("financeConfirmReasonGroup");
    const reasonInput = document.getElementById("financeConfirmReason");
    const isReasonRequired = reasonGroup && reasonGroup.style.display !== "none";

    let reason = reasonInput ? reasonInput.value.trim() : "";
    if (isReasonRequired && !reason) {
      const errEl = document.getElementById("financeConfirmReason_error");
      if (errEl) {
        errEl.textContent = "A reason is required to execute this action.";
        errEl.style.display = "block";
      }
      FinanceForm.setFieldError("financeConfirmReason", "A reason is required to execute this action.");
      return;
    }

    let date = null;
    const df = this._confirmDateField;
    if (df) {
      date = (document.getElementById("financeConfirmDate").value || "").trim();
      let msg = "";
      if (!date) msg = "Enter a date.";
      else if (df.min && date < df.min) msg = `The date cannot be before ${df.min}.`;
      else if (df.max && date > df.max) msg = `The date cannot be after ${df.max}.`;
      if (msg) {
        const dateErr = document.getElementById("financeConfirmDate_error");
        if (dateErr) {
          dateErr.textContent = msg;
          dateErr.style.display = "block";
        }
        FinanceForm.setFieldError("financeConfirmDate", msg);
        return;
      }
    }

    if (this._escapeHandler) {
      document.removeEventListener("keydown", this._escapeHandler);
      this._escapeHandler = null;
    }

    closeModal("financeConfirmModal");
    if (this._invokingElement && typeof this._invokingElement.focus === "function") {
      this._invokingElement.focus();
    }
    if (this._resolveConfirm) {
      const resolver = this._resolveConfirm;
      this._resolveConfirm = null;
      resolver({ confirmed: true, reason, date });
    }
  },

  handleConfirmCancel() {
    if (this._escapeHandler) {
      document.removeEventListener("keydown", this._escapeHandler);
      this._escapeHandler = null;
    }

    const errEl = document.getElementById("financeConfirmReason_error");
    if (errEl) {
      errEl.textContent = "";
      errEl.style.display = "none";
    }

    closeModal("financeConfirmModal");
    if (this._invokingElement && typeof this._invokingElement.focus === "function") {
      this._invokingElement.focus();
    }
    if (this._resolveConfirm) {
      const resolver = this._resolveConfirm;
      this._resolveConfirm = null;
      resolver({ confirmed: false, reason: "" });
    }
  },

  generateIdempotencyKey() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    return "idemp-" + Date.now() + "-" + Math.random().toString(36).substring(2, 9);
  },

  lockSubmitButton(buttonOrId) {
    const btn = typeof buttonOrId === "string" ? document.getElementById(buttonOrId) : buttonOrId;
    if (!btn) return () => { };
    if (btn.disabled) return null; // Already locked!

    const originalHtml = btn.innerHTML;
    btn.disabled = true;
    btn.setAttribute("aria-busy", "true");
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Processing...';

    return function unlock() {
      btn.disabled = false;
      btn.removeAttribute("aria-busy");
      btn.innerHTML = originalHtml;
    };
  },
};
window.FinanceCommand = FinanceCommand;
window.FinanceConfirm = FinanceCommand;

/**
 * Shared submit guard: runs fn while the button is disabled and shows progress.
 * A second click while the request is in flight is ignored (returns undefined).
 */
async function withSubmitLock(buttonOrId, fn) {
  const unlock = FinanceCommand.lockSubmitButton(buttonOrId);
  if (unlock === null) return undefined;
  try {
    return await fn();
  } finally {
    unlock();
  }
}
window.withSubmitLock = withSubmitLock;

// ============================================================================
// FinanceTable — Shared list/table shell, pagination, sorting, density (Story 1.2)
// ============================================================================
const FinanceTable = {
  DENSITY_KEY: "hrflow_finance_table_density",
  VALID_DENSITIES: ["compact", "regular", "spacious"],

  getDensity() {
    try {
      const val = localStorage.getItem(this.DENSITY_KEY);
      if (this.VALID_DENSITIES.includes(val)) return val;
    } catch (e) { }
    return "regular";
  },

  setDensity(density) {
    if (!this.VALID_DENSITIES.includes(density)) density = "regular";
    try {
      localStorage.setItem(this.DENSITY_KEY, density);
    } catch (e) { }

    // Apply class to all tables/containers
    const tables = document.querySelectorAll(".responsive-card-table, .finance-table");
    tables.forEach((t) => {
      t.classList.remove("density-compact", "density-regular", "density-spacious");
      t.classList.add(`density-${density}`);
    });

    // Update density toggle buttons
    const btns = document.querySelectorAll(".density-btn");
    btns.forEach((btn) => {
      const isCurrent = btn.dataset.density === density;
      btn.classList.toggle("active", isCurrent);
      btn.setAttribute("aria-pressed", isCurrent ? "true" : "false");
    });

    window.dispatchEvent(new CustomEvent("finance:density-changed", { detail: { density } }));
  },

  renderDensityControl(containerId) {
    const container = typeof containerId === "string" ? document.getElementById(containerId) : containerId;
    if (!container) return;

    const current = this.getDensity();
    container.innerHTML = `
      <div class="density-toggle-group segmented" role="group" aria-label="Table row density">
        <button type="button" class="density-btn ${current === 'regular' ? 'active' : ''}" data-density="regular" aria-pressed="${current === 'regular'}" title="Regular view">
          <i class="fa-solid fa-bars"></i> Regular
        </button>
        <button type="button" class="density-btn ${current === 'compact' ? 'active' : ''}" data-density="compact" aria-pressed="${current === 'compact'}" title="Compact view">
          <i class="fa-solid fa-align-justify"></i> Compact
        </button>
        <button type="button" class="density-btn ${current === 'spacious' ? 'active' : ''}" data-density="spacious" aria-pressed="${current === 'spacious'}" title="Spacious view">
          <i class="fa-solid fa-grip-lines"></i> Spacious
        </button>
      </div>
    `;

    const btns = Array.from(container.querySelectorAll(".density-btn"));
    btns.forEach((btn, idx) => {
      btn.addEventListener("click", () => {
        this.setDensity(btn.dataset.density);
      });
      btn.addEventListener("keydown", (e) => {
        let targetBtn = null;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") {
          e.preventDefault();
          targetBtn = btns[(idx + 1) % btns.length];
        } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
          e.preventDefault();
          targetBtn = btns[(idx - 1 + btns.length) % btns.length];
        }
        if (targetBtn) {
          targetBtn.focus();
          this.setDensity(targetBtn.dataset.density);
        }
      });
    });
  },

  initAllTablesDensity() {
    this.setDensity(this.getDensity());
  },

  // State caching per table ID
  getStateKey(tableId) {
    return `hrflow_table_state_${tableId}`;
  },

  getState(tableId) {
    try {
      const raw = sessionStorage.getItem(this.getStateKey(tableId));
      if (raw) return JSON.parse(raw);
    } catch (e) { }
    return {
      page: 1,
      pageSize: 10,
      sortBy: null,
      sortDir: "asc",
      filters: {},
    };
  },

  saveState(tableId, state) {
    try {
      sessionStorage.setItem(this.getStateKey(tableId), JSON.stringify(state));
    } catch (e) { }
  },

  clearState(tableId) {
    try {
      sessionStorage.removeItem(this.getStateKey(tableId));
    } catch (e) { }
  },

  // Sorting
  sortItems(items, sortBy, sortDir = "asc") {
    if (!sortBy || !items || !items.length) return [...(items || [])];
    const dir = sortDir === "desc" ? -1 : 1;
    return [...items].sort((a, b) => {
      let valA = a[sortBy];
      let valB = b[sortBy];
      if (valA === undefined || valA === null) valA = "";
      if (valB === undefined || valB === null) valB = "";

      // Number comparison
      if (typeof valA === "number" && typeof valB === "number") {
        return (valA - valB) * dir;
      }
      // Date or string comparison
      const strA = String(valA).toLowerCase();
      const strB = String(valB).toLowerCase();
      return strA.localeCompare(strB) * dir;
    });
  },

  bindSortHeaders(tableOrId, onSortChange, currentSort = {}, opts = {}) {
    const table = typeof tableOrId === "string" ? document.getElementById(tableOrId) : tableOrId;
    if (!table) return;

    const headers = table.querySelectorAll("th[data-sort]");
    headers.forEach((th) => {
      const col = th.dataset.sort;
      th.setAttribute("role", "columnheader");
      th.setAttribute("tabindex", "0");

      const isActive = currentSort.sortBy === col;
      const dir = isActive ? currentSort.sortDir : "none";
      th.setAttribute("aria-sort", dir === "none" ? "none" : dir === "asc" ? "ascending" : "descending");

      if (opts.textArrows !== false) {
        // HR lists: one tall arrow (↑ / ↓) on the ordered column only, as in the mocks.
        // Before the user sorts, the column named by data-sort-default shows its starting direction.
        const shown = isActive ? currentSort.sortDir : (currentSort.sortBy == null && th.dataset.sortDefault) || "none";
        th.dataset.sortActive = shown === "none" ? "false" : "true";
        let arrow = th.querySelector(".sort-arrow");
        if (!arrow) {
          arrow = document.createElement("span");
          arrow.className = "sort-arrow";
          arrow.setAttribute("aria-hidden", "true");
          th.appendChild(arrow);
        }
        arrow.textContent = shown === "asc" ? " ↑" : shown === "desc" ? " ↓" : "";
        if (shown !== "none") th.setAttribute("aria-sort", shown === "asc" ? "ascending" : "descending");
      } else {
      let icon = th.querySelector(".sort-icon");
      if (!icon) {
        icon = document.createElement("i");
        icon.className = "sort-icon fa-solid fa-sort";
        th.appendChild(icon);
      }
      if (isActive) {
        icon.className = `sort-icon fa-solid fa-sort-${currentSort.sortDir === "desc" ? "down" : "up"}`;
      } else {
        icon.className = "sort-icon fa-solid fa-sort";
      }
      }

      const handler = () => {
        let newDir = "asc";
        if (opts.textArrows !== false) {
          // HR lists cycle: first click, opposite click, then back to the original order (sort cleared).
          // The column showing its starting arrow flips first and clears on the next click.
          const start = th.dataset.sortDefault;
          const flipped = start === "asc" ? "desc" : "asc";
          if (currentSort.sortBy === col) {
            const clearAt = start ? flipped : "desc";
            if (currentSort.sortDir === clearAt) { if (typeof onSortChange === "function") onSortChange(null, "asc"); return; }
            newDir = "desc";
          } else if (currentSort.sortBy == null && start) {
            newDir = flipped;
          }
        } else if (currentSort.sortBy === col) {
          newDir = currentSort.sortDir === "asc" ? "desc" : "asc";
        }
        if (typeof onSortChange === "function") {
          onSortChange(col, newDir);
        }
      };

      th.onclick = handler;
      th.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          handler();
        }
      };
    });
  },

  // Pagination helper
  paginate(items, page = 1, pageSize = 10) {
    const total = items ? items.length : 0;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    const curPage = Math.max(1, Math.min(page, totalPages));
    const offset = (curPage - 1) * pageSize;
    const pagedItems = (items || []).slice(offset, offset + pageSize);
    const startRecord = total === 0 ? 0 : offset + 1;
    const endRecord = Math.min(offset + pageSize, total);

    return {
      items: pagedItems,
      total,
      page: curPage,
      pageSize,
      totalPages,
      startRecord,
      endRecord,
    };
  },

  renderPagination(containerId, meta, onPageChange, onPageSizeChange) {
    const container = typeof containerId === "string" ? document.getElementById(containerId) : containerId;
    if (!container) return;

    if (!meta || meta.total === 0) {
      container.innerHTML = "";
      container.style.display = "none";
      return;
    }
    container.style.display = "flex";

    const { page, totalPages, total, startRecord, endRecord, pageSize } = meta;

    container.className = "pagination-bar";
    container.innerHTML = `
      <div class="pagination-summary">
        Showing <strong>${startRecord}</strong>–<strong>${endRecord}</strong> of <strong>${total}</strong> records
      </div>
      <div class="pagination-controls">
        <label for="${container.id}_sizeSelect" class="sr-only" style="position:absolute; width:1px; height:1px; padding:0; margin:-1px; overflow:hidden; clip:rect(0,0,0,0); border:0;">Page Size</label>
        <select id="${container.id}_sizeSelect" class="pagination-size-select" aria-label="Records per page">
          <option value="10" ${pageSize === 10 ? "selected" : ""}>10 / page</option>
          <option value="25" ${pageSize === 25 ? "selected" : ""}>25 / page</option>
          <option value="50" ${pageSize === 50 ? "selected" : ""}>50 / page</option>
          <option value="100" ${pageSize === 100 ? "selected" : ""}>100 / page</option>
        </select>
        <button type="button" class="pagination-btn" data-page="1" ${page <= 1 ? "disabled" : ""} aria-label="First page" title="First page">
          <i class="fa-solid fa-angles-left"></i>
        </button>
        <button type="button" class="pagination-btn" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""} aria-label="Previous page" title="Previous page">
          <i class="fa-solid fa-chevron-left"></i>
        </button>
        <span style="font-size:0.85rem; font-weight:600; padding:0 6px;">Page ${page} of ${totalPages}</span>
        <button type="button" class="pagination-btn" data-page="${page + 1}" ${page >= totalPages ? "disabled" : ""} aria-label="Next page" title="Next page">
          <i class="fa-solid fa-chevron-right"></i>
        </button>
        <button type="button" class="pagination-btn" data-page="${totalPages}" ${page >= totalPages ? "disabled" : ""} aria-label="Last page" title="Last page">
          <i class="fa-solid fa-angles-right"></i>
        </button>
      </div>
    `;

    const sizeSelect = container.querySelector(".pagination-size-select");
    if (sizeSelect && typeof onPageSizeChange === "function") {
      sizeSelect.onchange = (e) => {
        onPageSizeChange(parseInt(e.target.value, 10));
      };
    }

    container.querySelectorAll("button[data-page]").forEach((btn) => {
      btn.onclick = () => {
        const targetPage = parseInt(btn.dataset.page, 10);
        if (targetPage >= 1 && targetPage <= totalPages && typeof onPageChange === "function") {
          onPageChange(targetPage);
        }
      };
    });
  },

  // DOM-level sort + paging for tables whose rows are rendered elsewhere (HR tables).
  // attach() watches the tbody; whenever rows are re-rendered it re-applies the saved sort and page,
  // so each page's own render function stays as it is. Sort uses th[data-sort] (auto-added by index).
  _attached: {},

  _cellKey(text) {
    const t = String(text || "").trim();
    const num = Number(t.replace(/[^0-9.\-]/g, ""));
    if (t !== "" && /^[\s$€A-Z]*-?[\d,]+(\.\d+)?\s*(%|days?|\/ ?mo)?$/i.test(t) && isFinite(num)) return { n: num };
    const d = Date.parse(t);
    if (!isNaN(d) && /\d{4}/.test(t)) return { n: d };
    return { s: t.toLowerCase() };
  },

  attach(options) {
    const { bodyId, pageSize = 10 } = options;
    const body = document.getElementById(bodyId);
    if (!body || this._attached[bodyId]) return this._attached[bodyId] || null;
    const table = body.closest("table");
    if (!table) return null;
    const self = this;
    const stateKey = "hr_" + bodyId;
    const saved = this.getState(stateKey);
    const state = { page: 1, pageSize: saved.pageSize || pageSize, sortBy: null, sortDir: "asc" };

    const heads = [...table.querySelectorAll("thead th")];
    heads.forEach((th, i) => {
      const hidden = th.style.display === "none";
      if (!th.dataset.sort && !hidden && !th.classList.contains("col-actions") && th.textContent.trim() && !th.querySelector("input, .sr-only")) {
        th.dataset.sort = String(i);
      }
    });

    let pager = document.getElementById(bodyId + "Pagination");
    if (!pager) {
      pager = document.createElement("div");
      pager.id = bodyId + "Pagination";
      table.insertAdjacentElement("afterend", pager);
    }

    let applying = false;
    const api = {
      refresh() {
        applying = true;
        const all = [...body.children].filter((tr) => tr.tagName === "TR");
        let rows = all.filter((tr) => !tr.querySelector(".empty-state") && !tr.classList.contains("empty-row"));
        // Remember the order the page rendered the rows in, so a cleared sort can restore it
        rows.forEach((tr, i) => { if (tr.dataset.origOrder === undefined) tr.dataset.origOrder = String(i); });
        if (state.sortBy === null && rows.length > 1) {
          rows.slice().sort((a, b) => Number(a.dataset.origOrder) - Number(b.dataset.origOrder)).forEach((tr) => body.appendChild(tr));
        }
        if (state.sortBy !== null && rows.length > 1) {
          const col = Number(state.sortBy);
          const dir = state.sortDir === "desc" ? -1 : 1;
          const keyed = rows.map((tr, idx) => {
            const cell = tr.children[col];
            return { tr, idx, k: self._cellKey(cell ? (cell.dataset.sortValue || cell.textContent) : "") };
          });
          keyed.sort((a, b) => {
            let r;
            if (a.k.n !== undefined && b.k.n !== undefined) r = a.k.n - b.k.n;
            else r = String(a.k.s !== undefined ? a.k.s : a.k.n).localeCompare(String(b.k.s !== undefined ? b.k.s : b.k.n));
            return r === 0 ? a.idx - b.idx : r * dir;
          });
          keyed.forEach((o) => body.appendChild(o.tr));
        }
        // Page in the order now shown in the table
        rows = [...body.children].filter((tr) => tr.tagName === "TR" && !tr.querySelector(".empty-state") && !tr.classList.contains("empty-row"));
        const meta = self.paginate(rows, state.page, state.pageSize);
        state.page = meta.page;
        const visible = new Set(meta.items);
        rows.forEach((tr) => { tr.hidden = !visible.has(tr); });
        self.bindSortHeaders(table, (col, dir) => { state.sortBy = col; state.sortDir = dir; state.page = 1; api.refresh(); }, state, { textArrows: true });
        if (rows.length <= state.pageSize && state.page === 1) {
          pager.innerHTML = "";
          pager.style.display = "none";
        } else {
          self.renderPagination(pager, meta, (pg) => { state.page = pg; api.refresh(); },
            (size) => { state.pageSize = size; state.page = 1; self.saveState(stateKey, { pageSize: size }); api.refresh(); });
        }
        observer.takeRecords();
        applying = false;
      },
      state,
    };
    const observer = new MutationObserver(() => { if (!applying) api.refresh(); });
    observer.observe(body, { childList: true });
    this._attached[bodyId] = api;
    api.refresh();
    return api;
  },

  // Shows the active search text as a removable chip under the toolbar.
  bindSearchChip(inputId) {
    const input = document.getElementById(inputId);
    if (!input || input.dataset.chipBound) return;
    input.dataset.chipBound = "1";
    const host = input.closest(".toolbar") || input.closest(".card-head") || input.parentElement;
    const chips = document.createElement("div");
    chips.id = inputId + "Chips";
    host.insertAdjacentElement("afterend", chips);
    const render = () => {
      this.renderFilterChips(chips, { search: input.value.trim() }, () => {
        input.value = "";
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }, () => {
        input.value = "";
        input.dispatchEvent(new Event("input", { bubbles: true }));
      });
    };
    input.addEventListener("input", render);
    render();
  },

// Card layout on phones for tables rendered elsewhere: adds .responsive-card-table and fills each
  // td's data-label from its column header, now and whenever the rows are re-rendered.
  autoCards(ids) {
    const label = (table) => {
      table.classList.add("responsive-card-table");
      const heads = [...table.querySelectorAll("thead th")].map((th) => th.textContent.trim());
      table.querySelectorAll("tbody tr").forEach((tr) => {
        if (tr.querySelector(".empty-state") || tr.classList.contains("empty-row")) return;
        [...tr.children].forEach((td, i) => {
          if (td.tagName !== "TD" || td.hasAttribute("data-label") || td.colSpan > 1) return;
          if (heads[i]) td.setAttribute("data-label", heads[i]);
        });
      });
    };
    ids.forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      const tables = () => (el.tagName === "TABLE" ? [el] : el.tagName === "TBODY" ? [el.closest("table")] : [...el.querySelectorAll("table")]);
      const run = () => tables().filter(Boolean).forEach(label);
      run();
      new MutationObserver(run).observe(el, { childList: true, subtree: true });
    });
  },

    // Filter chips
  renderFilterChips(containerId, filters = {}, onRemove, onClearAll) {
    const container = typeof containerId === "string" ? document.getElementById(containerId) : containerId;
    if (!container) return;

    const entries = Object.entries(filters).filter(([_, val]) => val !== undefined && val !== null && String(val).trim() !== "");
    if (!entries.length) {
      container.innerHTML = "";
      container.style.display = "none";
      return;
    }

    container.style.display = "flex";
    container.className = "filter-chips-bar";
    container.setAttribute("role", "region");
    container.setAttribute("aria-label", "Active filters");

    const chipsHtml = entries
      .map(([key, val]) => {
        const formattedKey = key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
        return `
        <span class="filter-chip" role="status">
          <span>${formattedKey}: <strong>${escapeHtml(val)}</strong></span>
          <button type="button" class="filter-chip-remove" data-filter-key="${key}" aria-label="Remove ${formattedKey} filter">&times;</button>
        </span>
      `;
      })
      .join("");

    container.innerHTML = `
      <span style="font-weight:600; color:var(--text2); display:inline-flex; align-items:center; gap:4px;">
        <i class="fa-solid fa-filter"></i> Filters:
      </span>
      ${chipsHtml}
      <button type="button" class="btn-clear-filters" id="${container.id}_clearAll" aria-label="Clear all filters">Clear all</button>
    `;

    container.querySelectorAll(".filter-chip-remove").forEach((btn) => {
      btn.onclick = () => {
        if (typeof onRemove === "function") {
          onRemove(btn.dataset.filterKey);
        }
      };
    });

    const clearBtn = container.querySelector(".btn-clear-filters");
    if (clearBtn && typeof onClearAll === "function") {
      clearBtn.onclick = () => {
        onClearAll();
      };
    }
  },
};
window.FinanceTable = FinanceTable;

// ============================================================================
// FinanceDrawer — Shared detail drawer, timeline, related records (Story 1.3)
// ============================================================================
const FinanceDrawer = {
  current: null,
  _historyPushed: false,
  _initialized: false,

  init() {
    if (this._initialized) return;
    this._initialized = true;

    // Listen to close button
    const closeBtn = document.getElementById("financeDetailDrawerCloseBtn");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => this.close());
    }

    // Backdrop click
    const overlay = document.getElementById("financeDetailDrawerOverlay");
    if (overlay) {
      overlay.addEventListener("click", (e) => {
        if (e.target === overlay) this.close();
      });
    }

    // Keyboard Escape & focus trap
    document.addEventListener("keydown", (e) => {
      if (!this.isOpen()) return;
      if (e.key === "Escape") {
        e.preventDefault();
        this.close();
      } else if (e.key === "Tab") {
        this.trapFocus(e);
      }
    });

    // Tab switching inside drawer
    const tablist = document.getElementById("financeDrawerTablist");
    if (tablist) {
      initAccessibleTablist(tablist);
      tablist.querySelectorAll(".filter-tab[data-drawer-tab]").forEach((tab) => {
        tab.addEventListener("click", () => {
          this.switchTab(tab.dataset.drawerTab);
        });
      });
    }

    // Browser history / popstate integration
    window.addEventListener("popstate", (e) => {
      if (e.state && e.state.financeDrawer) {
        const { entityType, entityId } = e.state.financeDrawer;
        this.open(entityType, entityId, null, false);
      } else if (this.isOpen()) {
        this.close(false);
      }
    });

    // Check initial URL hash for deep-linked drawer
    if (window.location.hash && window.location.hash.startsWith("#detail=")) {
      const match = window.location.hash.match(/#detail=([a-zA-Z_]+):(\d+)/);
      if (match) {
        setTimeout(() => this.open(match[1], parseInt(match[2], 10), null, false), 150);
      }
    }
  },

  isOpen() {
    const overlay = document.getElementById("financeDetailDrawerOverlay");
    return overlay && overlay.style.display !== "none";
  },

  trapFocus(e) {
    const drawer = document.getElementById("financeDetailDrawer");
    if (!drawer) return;
    const focusable = drawer.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])');
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];

    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  },

  switchTab(tabName) {
    const panels = {
      summary: document.getElementById("financeDrawerSummaryPanel"),
      timeline: document.getElementById("financeDrawerTimelinePanel"),
      related: document.getElementById("financeDrawerRelatedPanel"),
      attachments: document.getElementById("financeDrawerAttachmentsPanel"),
    };

    Object.entries(panels).forEach(([key, panel]) => {
      if (panel) {
        const active = key === tabName;
        panel.style.display = active ? "block" : "none";
        panel.classList.toggle("active", active);
      }
    });

    const tabs = document.querySelectorAll("#financeDrawerTablist .filter-tab");
    tabs.forEach((tab) => {
      const isSelected = tab.dataset.drawerTab === tabName;
      tab.classList.toggle("active", isSelected);
      tab.setAttribute("aria-selected", isSelected ? "true" : "false");
      tab.setAttribute("tabindex", isSelected ? "0" : "-1");
    });
  },

  async open(entityType, entityId, triggerEl = null, pushHistory = true) {
    this.init();
    const overlay = document.getElementById("financeDetailDrawerOverlay");
    const drawer = document.getElementById("financeDetailDrawer");
    if (!overlay || !drawer) return;

    this.current = {
      entityType,
      entityId,
      triggerEl: triggerEl || document.activeElement,
    };

    overlay.style.display = "flex";
    document.body.classList.add("modal-open");

    // History push state
    if (pushHistory) {
      const hash = `#detail=${entityType}:${entityId}`;
      if (window.location.hash !== hash) {
        history.pushState({ financeDrawer: { entityType, entityId } }, "", window.location.pathname + window.location.search + hash);
        this._historyPushed = true;
      }
    }

    this.switchTab("summary");

    // Initial focus into drawer
    const closeBtn = document.getElementById("financeDetailDrawerCloseBtn");
    if (closeBtn) {
      setTimeout(() => closeBtn.focus(), 50);
    }

    await this.load(entityType, entityId);
  },

  async load(entityType, entityId) {
    // The record before must not leave its payment link behind while this one loads, or if it fails to
    const links = document.getElementById("financeDrawerLinksSection");
    if (links) {
      links.style.display = "none";
      links.innerHTML = "";
    }
    const loading = document.getElementById("financeDrawerLoading");
    if (loading) loading.style.display = "block";

    try {
      const data = await FinanceApi.getEntityActivity(entityType, entityId);
      this.render(data);
      await this.renderInvoiceLinks(entityType, entityId);
    } catch (err) {
      console.error("Failed to load entity activity:", err);
      const titleEl = document.getElementById("financeDetailDrawerTitle");
      if (titleEl) titleEl.textContent = "Error loading record";
      const body = document.getElementById("financeDrawerSummaryPanel");
      if (body) {
        body.innerHTML = `<div class="empty-state"><i class="fa-solid fa-circle-exclamation" style="color:var(--danger);"></i><p>Failed to load record detail: ${escapeHtml(err.message || err)}</p></div>`;
      }
    } finally {
      if (loading) loading.style.display = "none";
    }
  },

  // An invoice's payment link (BIL-2a) and, with the platform link on, the contract it came from
  async renderInvoiceLinks(entityType, entityId) {
    const section = document.getElementById("financeDrawerLinksSection");
    if (!section) return;
    section.style.display = "none";
    if (entityType !== "invoice") return;
    const inv = await FinanceApi.getInvoice(entityId).catch(() => null);
    if (!inv || this.current?.entityId !== entityId || this.current?.entityType !== "invoice") return;
    const esc = FinanceUI.esc;
    const link = String(inv.payment_link || "");
    const parts = [];
    if (link.startsWith("https://")) parts.push(`<div class="fv-section-title">Payment link</div><a class="fv-link" href="${esc(link)}" target="_blank" rel="noopener noreferrer">${esc(link)}</a>`);
    if (inv.contract) parts.push(`<div class="fv-section-title">From Contracts</div><div>${esc([inv.contract.agreement_number, inv.contract.client_name].filter(Boolean).join(" · "))}</div>`);
    section.innerHTML = parts.join("");
    section.style.display = parts.length ? "" : "none";
  },

  render(data) {
    if (!data) return;

    // Header badge & title
    const badgeEl = document.getElementById("financeDetailDrawerBadge");
    if (badgeEl) badgeEl.textContent = (data.entity_type || "Record").replace(/_/g, " ").toUpperCase();

    const titleEl = document.getElementById("financeDetailDrawerTitle");
    if (titleEl) titleEl.textContent = data.title || "Detail";

    const statusEl = document.getElementById("financeDetailDrawerStatusBadge");
    if (statusEl) {
      const rawStatus = String(data.status || "").toLowerCase();
      const known = ((FinanceFormat.STATUS_MAP || {})[data.entity_type] || {})[rawStatus];
      const label = (known && known.label) || String(data.status || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
      statusEl.innerHTML = rawStatus ? FinanceUI.statusPill(FinanceUI.statusGroup(rawStatus), label, 'role="status"', "status-badge-wrap") : "";
    }

    const maskedEl = document.getElementById("financeDetailDrawerMaskedBadge");
    if (maskedEl) {
      maskedEl.style.display = data.summary?.sensitive_masked ? "inline-flex" : "none";
    }

    // 1. Summary Panel
    const amtEl = document.getElementById("financeDrawerAmountDisplay");
    if (amtEl) {
      amtEl.innerHTML = data.summary?.amount !== undefined && data.summary?.amount !== null
        ? FinanceFormat.renderMoneyHtml(data.summary.amount, data.summary.currency || "USD")
        : "—";
    }

    const cpEl = document.getElementById("financeDrawerCounterpartyDisplay");
    if (cpEl) cpEl.textContent = data.summary?.counterparty || "—";

    const attrsList = document.getElementById("financeDrawerAttributesList");
    if (attrsList) {
      const attrs = data.summary?.attributes || [];
      attrsList.innerHTML = attrs.map((a) => `
        <div class="drawer-attr-item">
          <div class="drawer-attr-label">${escapeHtml(a.label)}</div>
          <div class="drawer-attr-value">${a.value}</div>
        </div>
      `).join("");
    }

    const notesSec = document.getElementById("financeDrawerNotesSection");
    const notesDisp = document.getElementById("financeDrawerNotesDisplay");
    if (notesSec && notesDisp) {
      if (data.summary?.notes) {
        notesDisp.textContent = data.summary.notes;
        notesSec.style.display = "block";
      } else {
        notesSec.style.display = "none";
      }
    }

    // 2. Timeline Panel
    const timelineList = document.getElementById("financeDrawerTimelineList");
    if (timelineList) {
      const events = data.timeline || [];
      if (!events.length) {
        timelineList.innerHTML = getEmptyStateHtml("No activity events recorded yet.", "fa-solid fa-clock-rotate-left");
      } else {
        timelineList.innerHTML = events.map((evt) => {
          let transitionHtml = "";
          if (evt.state_transition && (evt.state_transition.from_state || evt.state_transition.to_state)) {
            transitionHtml = `
              <div class="timeline-transition">
                ${evt.state_transition.from_state ? `<span class="badge badge-grey">${evt.state_transition.from_state}</span> <i class="fa-solid fa-arrow-right" style="font-size:0.7rem; opacity:0.6;"></i>` : ""}
                <span class="badge badge-info">${evt.state_transition.to_state}</span>
              </div>
            `;
          }
          return `
            <div class="timeline-item">
              <span class="timeline-icon"></span>
              <div class="timeline-header">
                <span class="timeline-actor"><i class="fa-regular fa-user" style="opacity:0.6; margin-right:4px;"></i>${FinanceUI.esc(evt.actor || "System")}</span>
                <span class="timeline-time">${FinanceFormat.formatFinanceDate(evt.timestamp, true)}</span>
              </div>
              <div class="timeline-text">${FinanceUI.esc(evt.plain_text)}</div>
              ${transitionHtml}
            </div>
          `;
        }).join("");
      }
    }

    // 3. Related Records Panel
    const relatedList = document.getElementById("financeDrawerRelatedList");
    if (relatedList) {
      const records = data.related_records || [];
      if (!records.length) {
        relatedList.innerHTML = getEmptyStateHtml("No linked financial records found.", "fa-solid fa-link");
      } else {
        relatedList.innerHTML = records.map((rec) => `
          <div class="related-record-card" role="button" tabindex="0" data-rel-type="${rec.entity_type}" data-rel-id="${rec.entity_id}" aria-label="Open related ${escapeHtml(rec.title)}">
            <div style="display:flex; flex-direction:column; gap:3px;">
              <div style="font-weight:700; font-size:0.92rem; color:var(--text);">${escapeHtml(rec.title)}</div>
              <div style="display:flex; align-items:center; gap:6px;">
                <span class="badge badge-grey" style="font-size:0.72rem;">${rec.badge || rec.entity_type}</span>
                ${rec.date ? `<span style="font-size:0.78rem; color:var(--text3);">${FinanceFormat.formatFinanceDate(rec.date)}</span>` : ""}
              </div>
              ${rec.entity_type === "payment" && rec.is_reversed && rec.reversal_reason ? `<div class="fv-receipt-reversed">Reason: ${typeof escapeHtml === "function" ? escapeHtml(rec.reversal_reason) : rec.reversal_reason}</div>` : ""}
            </div>
            <div style="display:flex; align-items:center; gap:8px;">
              ${rec.amount !== null && rec.amount !== undefined ? `<div style="font-weight:700; font-size:0.95rem; font-variant-numeric:tabular-nums;">${FinanceFormat.renderMoneyHtml(rec.amount, rec.currency || "USD")}</div>` : ""}
              ${rec.entity_type === "payment" && !rec.is_reversed && this.current?.entityType === "bill" ? `<button class="btn btn-sm btn-danger btn-reverse-payment" onclick="event.stopPropagation(); confirmReverseBillPayment(${this.current.entityId}, ${rec.entity_id}, ${rec.amount})" style="font-size:0.75rem; padding: 2px 7px;" title="Reverse Payment"><i class="fa-solid fa-rotate-left"></i> Reverse</button>` : ""}
              ${rec.entity_type === "payment" && !rec.is_reversed && this.current?.entityType === "invoice" && (typeof SessionInfo === "undefined" || SessionInfo.hasPermission("finance.invoice.write")) ? `<button type="button" class="btn btn-sm btn-danger btn-reverse-receipt" onclick="event.stopPropagation(); reversePaymentAction(${this.current.entityId}, ${rec.entity_id})" title="Reverse receipt"><i class="fa-solid fa-rotate-left"></i> Reverse</button>` : ""}
              <i class="fa-solid fa-chevron-right" style="font-size:0.8rem; color:var(--text3);"></i>
            </div>
          </div>
        `).join("");

        relatedList.querySelectorAll(".related-record-card").forEach((card) => {
          const handler = () => {
            const relType = card.dataset.relType;
            const relId = parseInt(card.dataset.relId, 10);
            this.open(relType, relId, card);
          };
          card.onclick = handler;
          card.onkeydown = (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              handler();
            }
          };
        });
      }
    }

    if (data.entity_type === "bill" && typeof window.renderBillDrawerActions === "function") {
      window.renderBillDrawerActions(data);
    }

    // 4. Attachments Panel
    const attachList = document.getElementById("financeDrawerAttachmentsList");
    if (attachList) {
      const attachments = data.attachments || [];
      if (!attachments.length) {
        attachList.innerHTML = getEmptyStateHtml("No documents attached to this record.", "fa-solid fa-paperclip");
      } else {
        const isBill = this.current?.entityType === "bill" || data.entity_type === "bill";
        const targetId = this.current?.entityId || data.entity_id;
        const isInvoice = this.current?.entityType === "invoice" || data.entity_type === "invoice";
        attachList.innerHTML = attachments.map((att) => `
          <div class="related-record-card" style="cursor:default; display:flex; justify-content:space-between; align-items:center;">
            <div style="display:flex; align-items:center; gap:10px;">
              <i class="fa-solid fa-file-pdf" style="font-size:1.4rem; color:var(--danger);"></i>
              <div>
                <div style="font-weight:600; font-size:0.88rem; color:var(--text);">${escapeHtml(att.file_name)}</div>
                <div style="font-size:0.75rem; color:var(--text3);">${att.file_size ? `${(att.file_size / 1024).toFixed(1)} KB • ` : ""}Uploaded ${att.uploaded_at ? FinanceFormat.formatFinanceDate(att.uploaded_at) : "recently"}</div>
              </div>
            </div>
            <div style="display:flex; gap:6px;">
              <button type="button" class="btn btn-sm btn-outline btn-drawer-preview-attachment" onclick="${isBill ? `previewBillDocument(${targetId})` : isInvoice ? `previewInvoiceFile(${targetId}, ${att.id})` : `showToast('Document preview loaded', 'info')`}">
                <i class="fa-solid fa-eye"></i> Preview
              </button>
              ${isBill ? `
              <button type="button" class="btn btn-sm btn-outline btn-drawer-download-attachment" onclick="downloadBillAttachment(${targetId})">
                <i class="fa-solid fa-download"></i> Download
              </button>` : ""}
              ${isInvoice ? `
              <button type="button" class="btn btn-sm btn-outline btn-drawer-download-attachment" onclick="downloadInvoiceFile(${targetId}, ${att.id})">
                <i class="fa-solid fa-download"></i> Download
              </button>` : ""}
            </div>
          </div>
        `).join("");
      }
    }
  },

  close(updateHistory = true) {
    const overlay = document.getElementById("financeDetailDrawerOverlay");
    if (overlay) overlay.style.display = "none";
    document.body.classList.remove("modal-open");

    // Focus restoration to origin invoking element
    if (this.current && this.current.triggerEl && typeof this.current.triggerEl.focus === "function") {
      try {
        this.current.triggerEl.focus();
      } catch (_) { }
    }

    if (updateHistory && window.location.hash && window.location.hash.startsWith("#detail=")) {
      history.pushState(null, "", window.location.pathname + window.location.search);
    }

    this.current = null;
  }
};
window.FinanceDrawer = FinanceDrawer;
window.FinanceDetailDrawer = FinanceDrawer;

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      FinanceDrawer.init();
      FinanceTable.initAllTablesDensity();
    });
  } else {
    FinanceDrawer.init();
    FinanceTable.initAllTablesDensity();
  }
}

// Shared Payroll & Finance Helpers
function formatCurrency(amount, currency = "USD") {
  if (typeof FinanceFormat !== "undefined" && typeof FinanceFormat.formatMoney === "function") {
    return FinanceFormat.formatMoney(amount, currency);
  }
  return "$" + Number(amount || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function sumColumn(items, key) {
  if (!Array.isArray(items)) return 0;
  return items.reduce((sum, item) => sum + Number((item && item[key]) || 0), 0);
}

window.formatCurrency = formatCurrency;
window.sumColumn = sumColumn;


// HR tables: sortable headers and paging (U7)
(function attachHrTables() {
  const ids = ['employeesTableBody', 'salaryTableBody', 'companyRaiseHistoryBody', 'vacationBalanceBody',
    'insuranceTableBody', 'requestsTableBody', 'dochubTableBody', 'financeAccountsTableBody'];
  const run = () => {
    ids.forEach((id) => FinanceTable.attach({ bodyId: id }));
    // Banking and System lists: same sorter, 25 rows a page so long ledgers still read as one list
    ['workspaceLedgerTableBody', 'workspaceStatementsTableBody', 'financeLedgerTableBody', 'financeTransfersTableBody',
      'financeChequesTableBody', 'statementImportsTableBody', 'rolesTableBody', 'systemUsersTableBody']
      .forEach((id) => FinanceTable.attach({ bodyId: id, pageSize: 25 }));
    ['empSearch', 'salarySearch', 'vacBalanceSearch', 'dochubSearch'].forEach((id) => FinanceTable.bindSearchChip(id));
    FinanceTable.autoCards(['salaryTableBody', 'companyRaiseHistoryBody', 'salaryHistoryBody', 'categoriesTableBody',
      'dochubTableBody', 'empDochubTableBody', 'invoiceHistoryContainer', 'tableCashAccounts', 'tableForecastObligations',
      'employeesTableBody', 'vacationBalanceBody', 'insuranceTableBody', 'requestsTableBody', 'invoiceResultsBody']);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run);
  else run();
})();

// ==========================================
// Book view switcher (X2, D-028): Local | Overseas | Consolidated, remembered per page
// ==========================================
const FinanceBookView = {
  VIEWS: [["local", "Local"], ["overseas", "Overseas"], ["consolidated", "Consolidated"]],
  // First defaults per D-028: dashboard, reports (P&L, cash flow) = Local; subscriptions = Consolidated
  // "spend" is shared by the Spend tabs that have a book view (Bills and Subscriptions), so the choice carries across them.
  DEFAULTS: { dashboard: "local", reports: "local", subscriptions: "consolidated", spend: "consolidated", revenue: "consolidated", accounts: "consolidated" },
  _mem: {},
  _key(page) { return `hrflow_finance_book_${page}`; },
  get(page) {
    if (this._mem[page]) return this._mem[page];
    let v = null;
    try {
      v = window.localStorage.getItem(this._key(page));
      // First visit after Bills and Subscriptions started sharing one view: keep what Subscriptions remembered
      if (!v && page === "spend") v = window.localStorage.getItem(this._key("subscriptions"));
    } catch (_) { /* storage unavailable */ }
    if (!this.VIEWS.some(([k]) => k === v)) v = this.DEFAULTS[page] || "consolidated";
    this._mem[page] = v;
    return v;
  },
  set(page, view) {
    if (!this.VIEWS.some(([k]) => k === view)) return;
    this._mem[page] = view;
    try { window.localStorage.setItem(this._key(page), view); } catch (_) { /* storage unavailable */ }
  },
  // Renders the segmented control into the host element; onChange runs after the view is stored.
  mount(page, hostId, onChange) {
    const host = document.getElementById(hostId);
    if (!host) return;
    const current = this.get(page);
    host.className = "fv-book-switch";
    host.setAttribute("role", "group");
    host.setAttribute("aria-label", "Book view");
    host.innerHTML = this.VIEWS.map(([k, label]) =>
      `<button type="button" class="fv-book-switch__btn${k === current ? " is-active" : ""}" data-book="${k}" aria-pressed="${k === current}">${label}</button>`
    ).join("");
    host.onclick = (ev) => {
      const btn = ev.target.closest("[data-book]");
      if (!btn) return;
      this.set(page, btn.dataset.book);
      this.mount(page, hostId, onChange);
      if (typeof onChange === "function") onChange(btn.dataset.book);
    };
  },
};
window.FinanceBookView = FinanceBookView;


// ==========================================
// FinanceSelectMenu: styled popup for native <select> inside the Finance scope (.fv / .fv-dialog).
// The <select> stays the visible, styled control and the source of truth (value, change events,
// programmatic changes, test hooks all keep working); only the browser-drawn list is replaced.
// Opt out with data-native-select. Touch devices keep the native picker.
// ==========================================
const FinanceSelectMenu = (() => {
  let pop = null;
  let sel = null;
  let items = []; // [{ opt, el }]
  let active = -1;

  const eligible = (el) =>
    el && el.tagName === "SELECT" && !el.multiple && !(el.size > 1) && !el.disabled &&
    !el.hasAttribute("data-native-select") && !!el.closest(".fv, .fv-dialog");
  const coarse = () => !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);

  function setActive(i, scroll = true) {
    if (!items.length) return;
    active = Math.max(0, Math.min(items.length - 1, i));
    items.forEach((it, idx) => it.el.classList.toggle("is-active", idx === active));
    if (scroll) items[active].el.scrollIntoView({ block: "nearest" });
  }
  function step(dir) {
    let i = active;
    do { i += dir; } while (i >= 0 && i < items.length && items[i].opt.disabled);
    if (i >= 0 && i < items.length) setActive(i);
  }
  function choose(i) {
    const it = items[i];
    if (!it || it.opt.disabled || !sel) return;
    const el = sel;
    close();
    if (el.selectedIndex !== it.opt.index) {
      el.selectedIndex = it.opt.index;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }
    el.focus();
  }
  function position() {
    if (!pop || !sel) return;
    const r = sel.getBoundingClientRect();
    pop.style.minWidth = `${Math.max(r.width, 140)}px`;
    pop.style.maxHeight = "280px";
    const below = window.innerHeight - r.bottom - 8;
    const above = r.top - 8;
    const h = Math.min(pop.scrollHeight, 280);
    const up = h > below && above > below;
    pop.style.maxHeight = `${Math.max(120, Math.min(280, up ? above : below))}px`;
    pop.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - pop.offsetWidth - 8))}px`;
    pop.style.top = up ? `${Math.max(8, r.top - pop.offsetHeight - 4)}px` : `${r.bottom + 4}px`;
  }
  function open(select) {
    close();
    sel = select;
    pop = document.createElement("div");
    pop.className = "fv fv-select-pop";
    pop.setAttribute("role", "listbox");
    items = [];
    const addOption = (opt, parent, indent) => {
      const el = document.createElement("div");
      el.className = "fv-select-pop__opt" + (opt.selected ? " is-selected" : "") + (opt.disabled ? " is-disabled" : "") + (indent ? " is-grouped" : "");
      el.setAttribute("role", "option");
      el.setAttribute("aria-selected", String(opt.selected));
      if (opt.disabled) el.setAttribute("aria-disabled", "true");
      el.textContent = opt.textContent;
      const idx = items.length;
      el.addEventListener("mousedown", (e) => { e.preventDefault(); e.stopPropagation(); choose(idx); });
      el.addEventListener("mousemove", () => { if (!opt.disabled && active !== idx) setActive(idx, false); });
      parent.appendChild(el);
      items.push({ opt, el });
    };
    Array.from(select.children).forEach((child) => {
      if (child.tagName === "OPTGROUP") {
        const g = document.createElement("div");
        g.className = "fv-select-pop__group";
        g.textContent = child.label;
        pop.appendChild(g);
        Array.from(child.children).forEach((o) => addOption(o, pop, true));
      } else if (child.tagName === "OPTION") {
        addOption(child, pop, false);
      }
    });
    if (!items.length) { pop = null; sel = null; return; }
    document.body.appendChild(pop);
    select.setAttribute("aria-expanded", "true");
    position();
    const cur = items.findIndex((it) => it.opt.selected);
    setActive(cur >= 0 ? cur : items.findIndex((it) => !it.opt.disabled));
  }
  function close() {
    if (pop) pop.remove();
    if (sel) sel.removeAttribute("aria-expanded");
    pop = null; sel = null; items = []; active = -1;
  }

  document.addEventListener("mousedown", (e) => {
    if (pop && !pop.contains(e.target)) {
      const same = e.target === sel;
      close();
      if (same) { e.preventDefault(); return; } // a second click on the select just closes the list
    }
    const t = e.target;
    if (e.button === 0 && !coarse() && eligible(t)) {
      e.preventDefault();
      t.focus({ preventScroll: true });
      open(t);
    }
  }, true);
  // window + capture runs before the modal controller's Escape handler, so Escape closes only the list
  window.addEventListener("keydown", (e) => {
    if (pop) {
      if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); const s = sel; close(); if (s) s.focus(); }
      else if (e.key === "ArrowDown") { e.preventDefault(); step(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); step(-1); }
      else if (e.key === "Home") { e.preventDefault(); setActive(0); }
      else if (e.key === "End") { e.preventDefault(); setActive(items.length - 1); }
      else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(active); }
      else if (e.key === "Tab") { close(); }
      return;
    }
    if (!coarse() && eligible(e.target) && (e.key === "Enter" || e.key === " " || (e.altKey && e.key === "ArrowDown"))) {
      e.preventDefault();
      open(e.target);
    }
  }, true);
  window.addEventListener("resize", close);
  // Keep the list attached to its select while an ancestor scrolls (focus() itself can scroll a dialog)
  document.addEventListener("scroll", (e) => {
    if (!pop || pop.contains(e.target)) return;
    const r = sel.getBoundingClientRect();
    if (r.bottom < 0 || r.top > window.innerHeight) close(); else position();
  }, true);

  return { open, close, isOpen: () => !!pop };
})();
window.FinanceSelectMenu = FinanceSelectMenu;
