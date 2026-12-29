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
