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
