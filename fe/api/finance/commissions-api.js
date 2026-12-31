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
