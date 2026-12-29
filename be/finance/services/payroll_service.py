"""
be/finance/services/payroll_service.py
Service layer for Guided Payroll Runs, Net-Payment Readiness Verification,
Maker-Checker Approvals, Payment Execution, and GL Journal Posting.
"""
import hashlib
import json
import os
import uuid
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import desc
from finance import vouchers
from finance.payroll_legs import is_external, match_adjustments
import csv
import io
from fastapi import HTTPException, status
from logging_config import get_logger

from models_db import EmployeeDB, EmployeeBankAccountDB, AuditLogDB, EmployeeSocialInsuranceDB
from finance.services.excel_exporter import sanitize_csv_cell
from finance.models import (
    PayrollRunDB,
    PayrollLineDB,
    PayrollAdjustmentDB,
    FinanceBankAccountDB,
    LedgerTransactionDB,
    TransactionCategoryDB,
    PaymentTypeDB,
    StatutoryObligationDB,
    AccountTransferDB,
    PayrollSettingsDB,
    PayrollRateSettingsDB,
    PayrollTaxSettingsDB,
)
from finance.schemas import PayrollAdjustmentCreate, PayrollAdjustmentUpdate
from finance.repositories.compensation_plan_repository import CompensationPlanRepository
from finance import payroll_eligibility
from repositories.social_insurance_repository import SocialInsuranceRepository
from repositories.tax_method_repository import TaxMethodRepository
from finance.services.payroll_calculation_helper import (
    PayrollCalculationException,
    apply_taxable_variable_pay,
    validate_and_calculate_internal_statutory,
)
from finance.services.payroll_statutory_sync import ensure_run_obligations, release_run_obligations

# In-memory store for active previews and draft adjustments during runner execution
_PREVIEW_CACHE: Dict[str, Dict[str, Any]] = {}
# A bonus typed on the run screen before the run is saved is a "pending" adjustment: a finance_payroll_adjustments row with no
# run, keyed by its period. It is stored in the database (not on the in-memory preview) because the app runs several worker
# processes and a preview exists in one of them only. Every new preview of the period lists the pending rows, creating the run
# adopts them, and a pending row older than this many hours is abandoned and ignored.
_ADJUSTMENT_CARRY_HOURS = 12

# Snapshot fields copied from an evaluated line onto a PayrollLineDB when a draft run is refreshed.
_REFRESH_LINE_FIELDS = (
    "employee_id", "employee_name", "department", "compensation_type", "is_insurable",
    "base_salary", "deductions_total", "net_pay", "employer_cost_extra",
    "insured_base_snapshot", "employee_rate_snapshot", "employer_rate_snapshot",
    "salary_basis_snapshot", "configured_internal_salary_usd_snapshot",
    "insured_base_egp_snapshot", "fx_rate_snapshot", "base_gross_egp", "variable_gross_egp",
    "employee_social_insurance_egp", "employer_social_insurance_egp",
    "employee_tax_egp", "employee_social_insurance_usd_equivalent", "employee_tax_usd_equivalent",
    "final_internal_net_egp", "final_internal_payment_usd", "taxable_gross_egp",
    "annual_taxed_salary_egp", "annual_tax_egp",
    "tax_settings_version_id", "tax_method_snapshot", "tax_rate_snapshot", "snapshot_notes",
)


logger = get_logger("finance.payroll")


def _bank_snapshot(emp) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """(bank name, IBAN, masked account) from the employee's bank record as it is now."""
    rec = emp.bank_account if emp else None
    iban = rec.iban if rec else None
    masked = f"••••{iban[-4:]}" if iban and len(iban) >= 4 else None
    return (rec.bank_name if rec else None), iban, masked


class PayrollService:
    def __init__(self, db: Session):
        self.db = db
        self.social_insurance_repo = SocialInsuranceRepository(db)
        self.tax_method_repo = TaxMethodRepository(db)

    def get_payroll_settings(self) -> PayrollSettingsDB:
        """Fetch current organization-wide payroll rate settings, initializing defaults if needed."""
        settings = self.db.query(PayrollSettingsDB).filter(PayrollSettingsDB.id == 1).first()
        if not settings:
            settings = PayrollSettingsDB(
                id=1,
                updated_at=datetime.utcnow(),
                updated_by="system",
            )
            self.db.add(settings)
            self.db.commit()
            self.db.refresh(settings)
        return settings

    RATE_SEED_DATE = "2000-01-01"
    DEFAULT_EMPLOYEE_RATE = 0.11
    DEFAULT_EMPLOYER_RATE = 0.18

    def _ensure_rate_seed(self) -> None:
        """First use: seed the dated rates with the statutory defaults so every earlier period resolves."""
        if self.db.query(PayrollRateSettingsDB).count() == 0:
            self.db.add(PayrollRateSettingsDB(
                effective_from=self.RATE_SEED_DATE,
                employee_rate=self.DEFAULT_EMPLOYEE_RATE,
                employer_rate=self.DEFAULT_EMPLOYER_RATE,
                created_by="system",
                updated_by="system",
            ))
            self.db.commit()

    def get_effective_rate_settings(self, period_start: str) -> tuple:
        """Social insurance (employee_rate, employer_rate) for a payroll period.
        Rule: newest row where effective_from <= the period start; the seed row dates from 2000-01-01."""
        self._ensure_rate_seed()
        row = (
            self.db.query(PayrollRateSettingsDB)
            .filter(PayrollRateSettingsDB.effective_from <= period_start)
            .order_by(desc(PayrollRateSettingsDB.effective_from), desc(PayrollRateSettingsDB.id))
            .first()
        )
        if row:
            return float(row.employee_rate), float(row.employer_rate)
        return self.DEFAULT_EMPLOYEE_RATE, self.DEFAULT_EMPLOYER_RATE

    def current_rates(self) -> tuple:
        """Rates in force for the current calendar month."""
        return self.get_effective_rate_settings(datetime.utcnow().strftime("%Y-%m-01"))

    def list_rate_settings(self) -> List[PayrollRateSettingsDB]:
        """Dated rate history, newest first."""
        self._ensure_rate_seed()
        return (
            self.db.query(PayrollRateSettingsDB)
            .order_by(desc(PayrollRateSettingsDB.effective_from), desc(PayrollRateSettingsDB.id))
            .all()
        )

    def set_rate_settings(
        self,
        effective_from: str,
        employee_rate: float,
        employer_rate: float,
        user_email: Optional[str] = None,
    ) -> PayrollRateSettingsDB:
        """Adds a dated rate row, or edits the row with the same effective_from in place.
        Rejected: not the 1st of a month, a rate outside 0..1, or a date in or before the latest finalized period."""
        import re
        if not re.match(r"^\d{4}-\d{2}-01$", effective_from or ""):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"effective_from '{effective_from}' must be the first day of a calendar month (format: YYYY-MM-01)",
            )
        for label, value in (("Employee", employee_rate), ("Employer", employer_rate)):
            if value is None or not (0.0 <= float(value) <= 1.0):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"{label} contribution rate must be between 0.0 and 1.0 (0% to 100%)",
                )
        finalized = (
            self.db.query(PayrollRunDB)
            .filter(PayrollRunDB.status.in_(["finalized", "paid", "partially_paid"]))
            .all()
        )
        if finalized:
            max_period_end = max(r.period_end for r in finalized)
            if effective_from <= max_period_end:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"effective_from ({effective_from}) cannot be in or before an already finalized payroll "
                        f"period (latest finalized period ends {max_period_end})"
                    ),
                )

        self._ensure_rate_seed()
        emp = round(float(employee_rate), 4)
        org = round(float(employer_rate), 4)
        row = (
            self.db.query(PayrollRateSettingsDB)
            .filter(PayrollRateSettingsDB.effective_from == effective_from)
            .order_by(desc(PayrollRateSettingsDB.id))
            .first()
        )
        old = {"employee_rate": row.employee_rate, "employer_rate": row.employer_rate} if row else None
        if row:
            row.employee_rate = emp
            row.employer_rate = org
            row.updated_by = user_email or "system"
        else:
            row = PayrollRateSettingsDB(
                effective_from=effective_from, employee_rate=emp, employer_rate=org,
                created_by=user_email or "system", updated_by=user_email or "system",
            )
            self.db.add(row)
        self.db.flush()

        self._log_audit(
            action="payroll.rate_settings.saved",
            target_type="payroll_rate_settings",
            target_id=str(row.id),
            actor_email=user_email,
            details={"effective_from": effective_from, "employee_rate": emp, "employer_rate": org, "previous": old},
        )
        self.db.commit()
        self.db.refresh(row)
        return row

    def update_payroll_settings(
        self,
        employee_rate: Optional[float] = None,
        employer_rate: Optional[float] = None,
        user_email: Optional[str] = None,
        external_funding_account_id: Optional[int] = None,
        internal_funding_account_id: Optional[int] = None,
    ) -> PayrollSettingsDB:
        """Update organization-wide social insurance rates and the default payroll funding accounts."""
        settings = self.get_payroll_settings()
        old_emp_rate, old_org_rate = self.current_rates()
        old_ext_id = settings.external_funding_account_id
        old_int_id = settings.internal_funding_account_id

        # Funding accounts can be replaced but never cleared (omitted or null keeps the stored value).
        if external_funding_account_id is not None:
            settings.external_funding_account_id = self._active_account_or_400(external_funding_account_id, "external").id
        if internal_funding_account_id is not None:
            settings.internal_funding_account_id = self._active_account_or_400(internal_funding_account_id, "internal").id

        if employee_rate is not None:
            if not (0.0 <= float(employee_rate) <= 1.0):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Employee contribution rate must be between 0.0 and 1.0 (0% to 100%)",
                )

        if employer_rate is not None:
            if not (0.0 <= float(employer_rate) <= 1.0):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Employer contribution rate must be between 0.0 and 1.0 (0% to 100%)",
                )

        if employee_rate is not None or employer_rate is not None:
            cur_emp, cur_org = self.current_rates()
            self.set_rate_settings(
                effective_from=datetime.utcnow().strftime("%Y-%m-01"),
                employee_rate=employee_rate if employee_rate is not None else cur_emp,
                employer_rate=employer_rate if employer_rate is not None else cur_org,
                user_email=user_email,
            )

        settings.updated_at = datetime.utcnow()
        settings.updated_by = user_email or "system"

        try:
            audit = AuditLogDB(
                timestamp=datetime.utcnow().isoformat() + "Z",
                actor_email=user_email or "system@hrflow.internal",
                action="payroll.settings.rates_updated",
                target_type="payroll_settings",
                target_id="1",
                details=json.dumps({
                    "old_employee_rate": old_emp_rate,
                    "new_employee_rate": self.current_rates()[0],
                    "old_employer_rate": old_org_rate,
                    "new_employer_rate": self.current_rates()[1],
                    "old_external_funding_account_id": old_ext_id,
                    "new_external_funding_account_id": settings.external_funding_account_id,
                    "old_internal_funding_account_id": old_int_id,
                    "new_internal_funding_account_id": settings.internal_funding_account_id,
                }),
            )
            self.db.add(audit)
        except Exception:
            pass

        self.db.commit()
        self.db.refresh(settings)
        return settings

    def _settings_funding_accounts(self):
        settings = self.get_payroll_settings()
        return settings.external_funding_account, settings.internal_funding_account

    def _active_account_or_400(self, account_id: int, leg: str) -> FinanceBankAccountDB:
        account = self.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == account_id).first()
        if not account or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "funding_account_invalid", "message": f"The {leg} funding account #{account_id} does not exist or is not active."},
            )
        return account

    def _resolve_funding_accounts(
        self,
        bank_account_id: Optional[int] = None,
        external_funding_account_id: Optional[int] = None,
        internal_funding_account_id: Optional[int] = None,
    ):
        """
        Funding accounts come from Payroll Settings only. A client-supplied id that differs from Settings is
        rejected; a missing one is fine. Returns (external_account, internal_account); either may be None when
        Settings has no account for that leg (payment is then blocked, see _require_funding_accounts).
        """
        ext, internal = self._settings_funding_accounts()
        for given, configured in (
            (external_funding_account_id, ext),
            (internal_funding_account_id, internal),
            (bank_account_id, ext),
        ):
            if given and (configured is None or configured.id != given):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "code": "funding_accounts_come_from_settings",
                        "message": "Payroll funding accounts are set in Payroll settings and cannot be chosen per run.",
                    },
                )
        return ext, internal

    def _adopt_settings_for_unset_legs(self, run: PayrollRunDB) -> None:
        """
        A run finalized while Payroll Settings had no account for a leg takes the Settings account when it is
        paid (this is how setting the accounts at the Pay step unblocks the run). A leg that is already frozen
        on the run never changes.
        """
        ext_account, int_account = self._settings_funding_accounts()
        if not run.external_funding_account_id and ext_account:
            run.external_funding_account_id = ext_account.id
        if not run.internal_funding_account_id and int_account:
            run.internal_funding_account_id = int_account.id
        self.db.flush()

    def _require_funding_accounts(self, run: PayrollRunDB) -> None:
        """Stops payment and journal posting until each funding leg that carries net pay has an active account."""
        lines = self.db.query(PayrollLineDB).filter(PayrollLineDB.payroll_run_id == run.id).order_by(PayrollLineDB.employee_id, PayrollLineDB.id).all()
        matched = match_adjustments(lines, run.adjustments or [])
        ext_net = sum(float(l.net_pay or 0.0) for l in lines if is_external(l, matched))
        int_net = sum(float(l.net_pay or 0.0) for l in lines if not is_external(l, matched))
        needed = []
        if ext_net > 0:
            needed.append(("external", run.external_funding_account_id))
        if int_net > 0:
            needed.append(("internal", run.internal_funding_account_id))
        if not needed and float(run.total_net or 0.0) > 0:
            needed.append(("external", run.external_funding_account_id))
        missing = []
        for leg, account_id in needed:
            account = self.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == account_id).first() if account_id else None
            if not account or not account.is_active:
                missing.append(leg)
        if missing:
            plural = len(missing) > 1
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "funding_accounts_not_set",
                    "message": (
                        f"Payroll run #{run.id} cannot be paid until the {' and '.join(missing)} funding "
                        f"account{'s are' if plural else ' is'} set in Payroll settings."
                    ),
                    "missing": missing,
                },
            )

    def get_effective_tax_settings(self, period_start: str) -> Optional[PayrollTaxSettingsDB]:
        """
        Resolves effective income tax settings for a payroll period.
        Rule: Newest version where effective_from <= first day of payroll period.
        """
        return (
            self.db.query(PayrollTaxSettingsDB)
            .filter(PayrollTaxSettingsDB.effective_from <= period_start)
            .order_by(desc(PayrollTaxSettingsDB.effective_from), desc(PayrollTaxSettingsDB.id))
            .first()
        )

    def list_tax_settings(self) -> List[PayrollTaxSettingsDB]:
        """Lists all payroll income tax settings versions in descending order of effective_from."""
        return (
            self.db.query(PayrollTaxSettingsDB)
            .order_by(desc(PayrollTaxSettingsDB.effective_from), desc(PayrollTaxSettingsDB.id))
            .all()
        )

    def create_tax_settings(
        self,
        effective_from: str,
        tax_limit_p_egp: float,
        brackets: List[Dict[str, Any]],
        user_email: Optional[str] = None,
    ) -> PayrollTaxSettingsDB:
        """
        Creates a new effective-dated payroll tax settings record (Super-Admin / Financial-Admin only).
        Validates effective_from is the first day of a month (YYYY-MM-01).
        """
        import re
        if not re.match(r"^\d{4}-\d{2}-01$", effective_from):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"effective_from '{effective_from}' must be the first day of a calendar month (format: YYYY-MM-01)",
            )
        if tax_limit_p_egp < 0.0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="tax_limit_p_egp must be non-negative",
            )
        if not brackets:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one tax bracket must be provided",
            )

        settings = PayrollTaxSettingsDB(
            effective_from=effective_from,
            tax_limit_p_egp=float(tax_limit_p_egp),
            brackets_json=json.dumps(brackets),
            created_at=datetime.utcnow(),
            created_by=user_email or "system",
            updated_at=datetime.utcnow(),
            updated_by=user_email or "system",
        )
        self.db.add(settings)
        self.db.commit()
        self.db.refresh(settings)

        self._log_audit(
            action="payroll.tax_settings.created",
            target_type="payroll_tax_settings",
            target_id=str(settings.id),
            actor_email=user_email,
            details={
                "effective_from": settings.effective_from,
                "tax_limit_p_egp": settings.tax_limit_p_egp,
                "brackets_count": len(brackets),
            },
        )
        return settings

    def get_default_tax_brackets_template(self) -> Dict[str, Any]:
        """Returns the owner-approved default tax brackets and limit template."""
        from finance.services.payroll_calculation_helper import DEFAULT_TAX_LIMIT_P, DEFAULT_TAX_BRACKETS
        return {
            "tax_limit_p_egp": DEFAULT_TAX_LIMIT_P,
            "brackets": DEFAULT_TAX_BRACKETS,
        }

    def list_runs(
        self,
        status_filter: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Lists payroll runs with period, totals, and lifecycle status."""
        query = self.db.query(PayrollRunDB)
        if status_filter and status_filter.lower() != "all":
            query = query.filter(PayrollRunDB.status == status_filter.lower())
        if search:
            s = f"%{search}%"
            query = query.filter(PayrollRunDB.period_label.ilike(s))

        runs = query.order_by(desc(PayrollRunDB.id)).offset(offset).limit(limit).all()
        return [self._format_run_summary(r) for r in runs]

    def get_run(self, run_id: int) -> Dict[str, Any]:
        """Returns full detail of a payroll run including lines, exceptions, and execution status."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")
        return self._format_run_detail(run)

    def _resolve_fx_rate(
        self,
        fx_rate_source: Optional[str],
        fx_rate_value: Optional[float],
        period_start: str,
        period_end: str,
    ) -> float:
        """Resolves the FX rate (USD to EGP) per policy or manual override, locked for the run.

        A manual value always wins. Otherwise the rate comes from a USD-to-EGP transfer; when there is neither,
        the request is rejected: a guessed rate would silently corrupt EGP tax, social insurance and net pay.

        Known behaviour (kept on purpose): for `first_of_month`, when no transfer exists on or before the period
        start, the latest transfer of ANY date is used, so a past period can pick up a later rate. `payment_date`
        has no such fallback. When rates matter for history, enter the rate manually.
        """
        if fx_rate_value is not None and fx_rate_value > 0:
            return round(float(fx_rate_value), 4)

        tx_query = self.db.query(AccountTransferDB).filter(
            AccountTransferDB.from_currency == "USD",
            AccountTransferDB.to_currency == "EGP",
            AccountTransferDB.voided_at.is_(None),   # a voided transfer never supplies a rate
        )
        if fx_rate_source == "payment_date":
            transfer = tx_query.filter(AccountTransferDB.date <= period_end).order_by(desc(AccountTransferDB.date)).first()
        else:
            transfer = tx_query.filter(AccountTransferDB.date <= period_start).order_by(desc(AccountTransferDB.date)).first()
            if not transfer:
                # Documented fallback (see docstring): latest transfer of any date, possibly after the period
                transfer = tx_query.order_by(desc(AccountTransferDB.date)).first()

        if transfer and transfer.from_amount and transfer.from_amount > 0:
            return round(transfer.to_amount / transfer.from_amount, 4)

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No USD-EGP rate available for this period. Enter the rate manually.",
        )

    def _generate_source_version(self, lines: List[Dict[str, Any]], ext_id: Any, int_id: Any, fx: Any) -> str:
        """Generates an opaque cryptographic hash representing the authoritative source inputs for the preview."""
        raw = f"ext:{ext_id}|int:{int_id}|fx:{fx}"
        for l in sorted(lines, key=lambda x: (x.get("employee_id", 0), x.get("compensation_type", ""))):
            raw += f"|{l.get('employee_id')}:{l.get('compensation_type')}:{l.get('net_pay')}:{l.get('bank_account_masked')}"
        return f"src-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"

    def _prior_period_run(self, period_start: str, exclude_run_id: Optional[int] = None) -> Optional[PayrollRunDB]:
        """The latest approved, finalized or paid run for a period before this one (not simply the newest run:
        history is entered out of order)."""
        query = (
            self.db.query(PayrollRunDB)
            .filter(PayrollRunDB.status.in_(["approved", "finalized", "paid"]))
            .filter(PayrollRunDB.period_start < period_start)
        )
        if exclude_run_id is not None:
            query = query.filter(PayrollRunDB.id != exclude_run_id)
        return query.order_by(desc(PayrollRunDB.period_start), desc(PayrollRunDB.id)).first()

    def _evaluate_employee_payroll_snapshots(
        self,
        period_label: str,
        period_start: str,
        period_end: str,
        resolved_fx: float,
        missing_plan_mode: str = "exception",
    ) -> Dict[str, Any]:
        """
        Authoritative evaluation helper for active employees and compensation plans.
        Constructs line snapshots, readiness exceptions (including MISSING_BANK_DETAILS),
        invokes statutory validation/calculation, and calculates aggregate totals.
        """
        # HP-1 (D-045): a historical period takes every employee whose plan and join date fit the period,
        # whatever their status today; the others are returned as skipped_employees, never dropped silently.
        historical = payroll_eligibility.is_historical_period(period_end)
        candidates = self.db.query(EmployeeDB)
        if not historical:
            candidates = candidates.filter(EmployeeDB.status.ilike("active"), EmployeeDB.archived_at.is_(None))
        employees = candidates.order_by(EmployeeDB.id.asc()).all()

        comp_repo = CompensationPlanRepository(self.db)
        skipped_employees: List[Dict[str, Any]] = []
        if historical:
            included = []
            for emp in employees:
                has_plan = bool(comp_repo.get_components_for_period(emp.id, period_start, period_end))
                reason = payroll_eligibility.historical_skip_reason(has_plan, emp.join_date, period_end)
                if reason:
                    skipped_employees.append({"employee_id": emp.id, "employee_name": emp.name, "reason": reason})
                else:
                    included.append(emp)
            employees = included
        elif missing_plan_mode == "error":
            missing_plans = []
            for emp in employees:
                comps = comp_repo.get_components_for_period(emp.id, period_start, period_end)
                if not comps:
                    missing_plans.append(emp)

            if missing_plans:
                emp_names = ", ".join(f"'{e.name}' (ID #{e.id})" for e in missing_plans)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot generate payroll run: Active employee(s) without active compensation plan: {emp_names}. Please configure compensation plans before generating run."
                )

        # Social insurance rates in force for this period (not the current global setting)
        emp_rate, org_rate = self.get_effective_rate_settings(period_start)

        tax_settings_db = self.get_effective_tax_settings(period_start)
        tax_settings_dict = None
        if tax_settings_db:
            tax_settings_dict = {
                "id": tax_settings_db.id,
                "effective_from": tax_settings_db.effective_from,
                "tax_limit_p_egp": tax_settings_db.tax_limit_p_egp,
                "brackets": json.loads(tax_settings_db.brackets_json or "[]"),
            }

        lines: List[Dict[str, Any]] = []
        recipients: List[Dict[str, Any]] = []
        exceptions: List[Dict[str, Any]] = []
        has_blocking = False
        tot_net = 0.0
        tot_gross = 0.0
        tot_deductions = 0.0
        tot_employer_cost = 0.0
        tot_emp_tax_egp = 0.0
        tot_si_egp = 0.0

        for emp in employees:
            bank_name, iban, masked_acc = _bank_snapshot(emp)

            comps = comp_repo.get_components_for_period(emp.id, period_start, period_end)
            if not comps:
                has_blocking = True
                exceptions.append({
                    "id": f"exc-plan-{emp.id}",
                    "employee_id": emp.id,
                    "employee_name": emp.name,
                    "severity": "blocking",
                    "code": "MISSING_COMP_PLAN",
                    "title": "No Active Compensation Plan",
                    "description": f"{emp.name} has no active external/internal compensation plan configured for this period. Configure their plan under Salary before running payroll.",
                    "correction_path": f"/admin?section=salary&employee_id={emp.id}",
                    "is_resolved": False,
                })
                continue

            # A pay change inside the period leaves two rows of one component: one line each, at the later rate
            # (no proration, D-045), with a warning so the amount can be checked.
            latest: Dict[str, Any] = {}
            for comp in sorted(comps, key=lambda c: (c.component_type, c.effective_start_date)):
                earlier = latest.get(comp.component_type)
                latest[comp.component_type] = comp
                if earlier is None:
                    continue
                label = "External" if comp.component_type == "external_usd" else "Internal"
                exceptions.append({
                    "id": f"exc-paychange-{emp.id}-{comp.component_type}",
                    "employee_id": emp.id,
                    "employee_name": emp.name,
                    "severity": "warning",
                    "code": "PAY_CHANGED_IN_PERIOD",
                    "title": "Pay Changed During This Period",
                    "description": f"{label} pay of {emp.name} changed on {comp.effective_start_date} from {float(earlier.amount or 0.0):,.2f} to {float(comp.amount or 0.0):,.2f} USD. The full period uses {float(comp.amount or 0.0):,.2f}; check the amount.",
                    "correction_path": f"/admin?section=salary&employee_id={emp.id}",
                    "is_resolved": False,
                })
            comps = list(latest.values())

            has_external_route = any(c.component_type == "external_usd" for c in comps)
            if has_external_route and not iban:
                exceptions.append({
                    "id": f"exc-bank-{emp.id}",
                    "employee_id": emp.id,
                    "employee_name": emp.name,
                    "severity": "warning",
                    "code": "MISSING_BANK_DETAILS",
                    "title": "Missing Bank Wire Details",
                    "description": f"{emp.name} is scheduled for external bank payment but does not have verified wire / IBAN details on file.",
                    "correction_path": f"/admin?section=employees&employee_id={emp.id}",
                    "is_resolved": False,
                })

            # Check social insurance configuration
            social_ins = self.social_insurance_repo.get_insurance_for_period(emp.id, period_start, period_end)
            insured_flag = bool(social_ins.insured_flag) if social_ins else False
            insured_base = float(social_ins.insured_base) if (social_ins and social_ins.insured_base is not None) else None
            insured_currency = social_ins.currency if social_ins else None

            # Tax method in force for the period (no row = progressive, as before)
            tax_row = self.tax_method_repo.get_for_period(emp.id, period_start, period_end)
            tax_method = tax_row.method if tax_row else "progressive"
            tax_flat_rate = float(tax_row.flat_rate) if (tax_row and tax_row.flat_rate is not None) else None

            # Check internal salary presence & basis
            int_comp = next((c for c in comps if c.component_type != "external_usd"), None)
            internal_salary = float(int_comp.amount or 0.0) if int_comp else 0.0
            salary_basis = getattr(int_comp, "salary_basis", "NET") if int_comp else "NET"

            stat_res, stat_exceptions = validate_and_calculate_internal_statutory(
                employee_id=emp.id,
                employee_name=emp.name,
                internal_usd_amount=internal_salary,
                salary_basis=salary_basis,
                locked_fx_rate=resolved_fx,
                insured_flag=insured_flag,
                insured_base=insured_base,
                insured_currency=insured_currency,
                employee_rate=emp_rate,
                employer_rate=org_rate,
                bonus_usd=0.0,
                commission_usd=0.0,
                tax_settings=tax_settings_dict,
                tax_method=tax_method,
                flat_rate=tax_flat_rate,
            )
            if stat_exceptions:
                exceptions.extend(stat_exceptions)
                if any(e.get("severity") == "blocking" for e in stat_exceptions):
                    has_blocking = True

            base_int = 0.0
            base_ext = 0.0
            for comp in comps:
                comp_type = comp.component_type
                amount = round(float(comp.amount or 0.0), 2)
                if comp_type == "external_usd":
                    deduction = 0.0
                    net = amount
                    cost = 0.0
                    base_ext += amount
                    is_ins = False
                    base_snap = 0.0
                    emp_r_snap = 0.0
                    org_r_snap = 0.0
                    sal_basis_snap = None
                    conf_int_sal_snap = 0.0
                    ins_base_egp_snap = 0.0
                    fx_rate_snap = resolved_fx
                    base_gross_egp_val = 0.0
                    var_gross_egp_val = 0.0
                    emp_si_egp_val = 0.0
                    org_si_egp_val = 0.0
                    tot_si_egp_val = 0.0
                    emp_tax_egp_val = 0.0
                    emp_si_usd_eq_val = 0.0
                    emp_tax_usd_eq_val = 0.0
                    fin_int_net_egp_val = 0.0
                    fin_int_pay_usd_val = None
                    taxable_gross_egp_val = 0.0
                    tax_emp_si_egp_val = 0.0
                    ann_taxed_sal_egp_val = 0.0
                    ann_tax_egp_val = 0.0
                    tax_settings_ver_id = None
                    tax_method_snap = None
                    tax_rate_snap = None
                else:
                    deduction = stat_res["deductions_total_usd"]
                    net = stat_res["net_pay_usd"]
                    cost = stat_res["employer_cost_extra_usd"]
                    base_int += net
                    is_ins = insured_flag
                    base_snap = stat_res["insured_base_egp"]
                    emp_r_snap = stat_res["employee_rate"]
                    org_r_snap = stat_res["employer_rate"]
                    sal_basis_snap = stat_res["salary_basis"]
                    conf_int_sal_snap = stat_res["configured_internal_salary_usd"]
                    ins_base_egp_snap = stat_res["insured_base_egp"]
                    fx_rate_snap = stat_res["fx_rate"]
                    base_gross_egp_val = stat_res["base_gross_egp"]
                    var_gross_egp_val = stat_res["variable_gross_egp"]
                    emp_si_egp_val = stat_res["employee_social_insurance_egp"]
                    org_si_egp_val = stat_res["employer_social_insurance_egp"]
                    tot_si_egp_val = stat_res["total_social_insurance_egp"]
                    emp_tax_egp_val = stat_res["employee_tax_egp"]
                    emp_si_usd_eq_val = stat_res["employee_social_insurance_usd_equivalent"]
                    emp_tax_usd_eq_val = stat_res["employee_tax_usd_equivalent"]
                    fin_int_net_egp_val = stat_res["final_internal_net_egp"]
                    fin_int_pay_usd_val = stat_res["final_internal_payment_usd"]
                    taxable_gross_egp_val = stat_res.get("taxable_gross_egp", 0.0)
                    tax_emp_si_egp_val = stat_res.get("tax_employee_si_egp", 0.0)
                    ann_taxed_sal_egp_val = stat_res.get("annual_taxed_salary_egp", 0.0)
                    ann_tax_egp_val = stat_res.get("annual_tax_egp", 0.0)
                    tax_settings_ver_id = stat_res.get("tax_settings_version_id")
                    tax_method_snap = stat_res.get("tax_method")
                    tax_rate_snap = stat_res.get("tax_rate")

                    tot_emp_tax_egp += emp_tax_egp_val
                    tot_si_egp += tot_si_egp_val

                tot_gross += amount
                tot_deductions += deduction
                tot_net += net
                tot_employer_cost += cost

                lines.append({
                    "id": emp.id,
                    "payroll_run_id": 0,
                    "employee_id": emp.id,
                    "employee_name": emp.name,
                    "department": emp.dept or "General",
                    "compensation_type": comp_type,
                    "is_taxable_local": True,
                    "base_salary": amount,
                    "allowances_total": 0.0,
                    "deductions_total": deduction,
                    "net_pay": net,
                    "amount": net,
                    "employer_cost_extra": cost,
                    "is_insurable": is_ins,
                    "insured_base_snapshot": base_snap,
                    "employee_rate_snapshot": emp_r_snap,
                    "employer_rate_snapshot": org_r_snap,
                    "salary_basis_snapshot": sal_basis_snap,
                    "configured_internal_salary_usd_snapshot": conf_int_sal_snap,
                    "insured_base_egp_snapshot": ins_base_egp_snap,
                    "fx_rate_snapshot": fx_rate_snap,
                    "base_gross_egp": base_gross_egp_val,
                    "variable_gross_egp": var_gross_egp_val,
                    "employee_social_insurance_egp": emp_si_egp_val,
                    "employer_social_insurance_egp": org_si_egp_val,
                    "total_social_insurance_egp": tot_si_egp_val,
                    "employee_tax_egp": emp_tax_egp_val,
                    "employee_social_insurance_usd_equivalent": emp_si_usd_eq_val,
                    "employee_tax_usd_equivalent": emp_tax_usd_eq_val,
                    "final_internal_net_egp": fin_int_net_egp_val,
                    "final_internal_payment_usd": fin_int_pay_usd_val,
                    "taxable_gross_egp": taxable_gross_egp_val,
                    "tax_employee_si_egp": tax_emp_si_egp_val,
                    "annual_taxed_salary_egp": ann_taxed_sal_egp_val,
                    "annual_tax_egp": ann_tax_egp_val,
                    "tax_settings_version_id": tax_settings_ver_id,
                    "tax_method_snapshot": tax_method_snap,
                    "tax_rate_snapshot": tax_rate_snap,
                    "currency": "USD",
                    "bank_name": bank_name or "Unassigned",
                    "bank_account_masked": masked_acc or "Not Provided",
                    "payment_status": "pending",
                    "failure_reason": None,
                    "snapshot_notes": f"{comp_type.replace('_', ' ').title()} - {period_label}",
                    "created_at": datetime.utcnow().isoformat(),
                    "paid_at": None,
                })

            emp_issues = [e["description"] for e in exceptions if e.get("employee_id") == emp.id]
            emp_has_blocker = any(e.get("severity") == "blocking" for e in exceptions if e.get("employee_id") == emp.id)
            emp_has_warning = any(e.get("severity") == "warning" for e in exceptions if e.get("employee_id") == emp.id)
            emp_status = "BLOCKER" if emp_has_blocker else ("WARNING" if emp_has_warning else "READY")

            recipients.append({
                "employee_id": emp.id,
                "employee_name": emp.name,
                "department": emp.dept or "General",
                "base_int_amount": round(stat_res["final_internal_payment_usd"], 2) if int_comp else 0.0,
                "base_ext_amount": round(base_ext, 2),
                "int_deductions_total": stat_res["deductions_total_usd"] if int_comp else 0.0,
                "deductions_label": "Social Insurance (Internal Estimate)" if (int_comp and stat_res.get("deductions_total_usd", 0) > 0) else None,
                "employer_cost_extra": stat_res["employer_cost_extra_usd"] if int_comp else 0.0,
                "int_adjustments_total": 0.0,
                "ext_adjustments_total": 0.0,
                "final_int_amount": round(stat_res["final_internal_payment_usd"], 2) if int_comp else 0.0,
                "final_ext_amount": round(base_ext, 2),
                "final_payment_amount": round((stat_res["final_internal_payment_usd"] if int_comp else 0.0) + base_ext, 2),
                "adjustments": [],
                "bank_name": bank_name,
                "destination_masked": masked_acc,
                "readiness": {
                    "status": emp_status,
                    "issues": emp_issues,
                },
            })

        return {
            "employees": employees,
            "historical_period": historical,
            "skipped_employees": skipped_employees,
            "lines": lines,
            "recipients": recipients,
            "exceptions": exceptions,
            "has_blocking": has_blocking,
            "tot_gross": tot_gross,
            "tot_deductions": tot_deductions,
            "tot_net": tot_net,
            "tot_employer_cost": tot_employer_cost,
            "tot_emp_tax_egp": tot_emp_tax_egp,
            "tot_flat_tax_egp": self._sum_flat_tax(lines),
            "tot_si_egp": tot_si_egp,
            "tax_settings_version_id": tax_settings_dict["id"] if tax_settings_dict else None,
        }

    def preview_run(
        self,
        period_label: str,
        period_start: str,
        period_end: str,
        payment_date: Optional[str] = None,
        bank_account_id: Optional[int] = None,
        external_funding_account_id: Optional[int] = None,
        internal_funding_account_id: Optional[int] = None,
        fx_rate_source: Optional[str] = "first_of_month",
        fx_rate_value: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Evaluates active employee records and active compensation plans to preview net payments,
        detect route-specific readiness exceptions, and compare net variance vs prior period.
        """
        # 1. Resolve funding accounts from Payroll Settings (never defaulted to the first active account)
        ext_account, int_account = self._resolve_funding_accounts(
            bank_account_id, external_funding_account_id, internal_funding_account_id
        )
        bank_account = ext_account

        # Resolve FX rate
        resolved_fx = self._resolve_fx_rate(fx_rate_source, fx_rate_value, period_start, period_end)
        pay_date = payment_date or period_end

        # 2. Evaluate employee snapshots, lines, statutory calculations, and exceptions
        snapshot_data = self._evaluate_employee_payroll_snapshots(
            period_label=period_label,
            period_start=period_start,
            period_end=period_end,
            resolved_fx=resolved_fx,
            missing_plan_mode="exception",
        )
        employees = snapshot_data["employees"]
        lines = snapshot_data["lines"]
        recipients = snapshot_data["recipients"]
        exceptions = list(snapshot_data["exceptions"])
        has_blocking = snapshot_data["has_blocking"]
        tot_gross = snapshot_data["tot_gross"]
        tot_deductions = snapshot_data["tot_deductions"]
        tot_net = snapshot_data["tot_net"]
        tot_employer_cost = snapshot_data["tot_employer_cost"]
        tot_emp_tax_egp = snapshot_data["tot_emp_tax_egp"]
        tot_si_egp = snapshot_data["tot_si_egp"]

        # 3. Variance Comparison vs Prior Run
        prior_run = self._prior_period_run(period_start)

        prior_total = prior_run.total_net if prior_run else tot_net
        net_delta = round(tot_net - prior_total, 2)
        pct_change = round(((tot_net - prior_total) / prior_total * 100), 1) if prior_run and prior_total > 0 else 0.0
        headcount_delta = len(employees) - (prior_run.headcount if prior_run else len(employees))

        variance_summary = {
            "prior_period_label": prior_run.period_label if prior_run else None,
            "headcount_delta": headcount_delta,
            "net_delta": net_delta,
            "pct_change": pct_change,
            "joiners_count": max(0, headcount_delta),
            "leavers_count": max(0, -headcount_delta),
            "raises_count": 0,
        }

        # Check for warnings: unusual change or new recipient
        if prior_run and abs(pct_change) >= 20.0:
            exceptions.append({
                "id": "warn-variance-large",
                "employee_id": 0,
                "employee_name": "All Staff",
                "severity": "warning",
                "code": "LARGE_VARIANCE",
                "title": "Unusual Net Payment Variance",
                "description": f"Total net payment differs by {pct_change:+.1f}% (${net_delta:+,.2f}) compared to {prior_run.period_label}.",
                "correction_path": None,
                "is_resolved": False,
            })

        preview_id = f"PRV-{period_label.replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
        source_version = self._generate_source_version(
            lines,
            ext_account.id if ext_account else (bank_account.id if bank_account else None),
            int_account.id if int_account else (bank_account.id if bank_account else None),
            resolved_fx,
        )

        final_int_total = round(sum(r["final_int_amount"] for r in recipients), 2)
        final_ext_total = round(sum(r["final_ext_amount"] for r in recipients), 2)

        preview_data = {
            "preview_id": preview_id,
            "preview_version": 1,
            "source_version": source_version,
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "period_label": period_label,
            "period_start": period_start,
            "period_end": period_end,
            "payment_date": pay_date,
            "bank_account_id": bank_account.id if bank_account else None,
            "bank_account_name": bank_account.account_name if bank_account else None,
            "external_funding_account_id": ext_account.id if ext_account else None,
            "external_funding_account_name": ext_account.account_name if ext_account else None,
            "internal_funding_account_id": int_account.id if int_account else None,
            "internal_funding_account_name": int_account.account_name if int_account else None,
            "fx_rate_source": fx_rate_source or "first_of_month",
            "fx_rate_value": resolved_fx,
            "headcount": len(employees),
            "recipient_count": len(employees),
            "payment_line_count": len(lines),
            "total_gross": round(tot_gross, 2),
            "total_deductions": round(tot_deductions, 2),
            "total_net": round(tot_net, 2),
            "total_employer_cost": round(tot_net + tot_employer_cost, 2),
            "total_payment_amount": round(tot_net, 2),
            "total_commissions": 0.0,
            "total_bonuses": 0.0,
            "total_additions": 0.0,
            "final_int_total": final_int_total,
            "final_ext_total": final_ext_total,
            "total_employee_tax_egp": round(tot_emp_tax_egp, 2),
            "total_flat_tax_egp": round(snapshot_data["tot_flat_tax_egp"], 2),
            "total_social_insurance_egp": round(tot_si_egp, 2),
            "tax_settings_version_id": snapshot_data.get("tax_settings_version_id"),
            "prior_period_total": round(prior_total, 2),
            "change_amount": net_delta,
            "has_blocking_exceptions": has_blocking,
            "exceptions": exceptions,
            "historical_period": snapshot_data["historical_period"],
            "skipped_employees": snapshot_data["skipped_employees"],
            "variance_summary": variance_summary,
            "lines": lines,
            "recipients": recipients,
            "adjustments": [],
        }
        self._carry_forward_adjustments(preview_data)
        _PREVIEW_CACHE[preview_id] = preview_data
        return preview_data

    def _pending_adjustments(self, period_label: str) -> List[PayrollAdjustmentDB]:
        """Bonuses typed for a period whose run is not saved yet (no run, recent). Empty while the period has an active run:
        that run holds its own adjustments."""
        if self.db.query(PayrollRunDB).filter(PayrollRunDB.period_label == period_label, PayrollRunDB.status != "cancelled").first():
            return []
        cutoff = datetime.utcnow() - timedelta(hours=_ADJUSTMENT_CARRY_HOURS)
        return (
            self.db.query(PayrollAdjustmentDB)
            .filter(
                PayrollAdjustmentDB.payroll_run_id.is_(None),
                PayrollAdjustmentDB.effective_period == period_label,
                PayrollAdjustmentDB.created_at >= cutoff,
            )
            .order_by(PayrollAdjustmentDB.created_at.asc())
            .all()
        )

    def _carry_forward_adjustments(self, preview: Dict[str, Any]) -> None:
        """Puts the period's pending bonuses on a new preview. One for an employee who is not on the preview is left out."""
        on_period = {r["employee_id"] for r in preview.get("recipients", [])}
        pending = [a for a in self._pending_adjustments(preview["period_label"]) if a.employee_id in on_period]
        if not pending:
            return
        preview["adjustments"] = [dict(self._adjustment_dict(a), preview_id=preview["preview_id"]) for a in pending]
        preview["preview_version"] = (preview.get("preview_version") or 1) + 1
        self._recalculate_preview_aggregates(preview)

    def get_preview(self, preview_id: str) -> Dict[str, Any]:
        """Retrieves active cached preview including adjustments and recipients."""
        preview = _PREVIEW_CACHE.get(preview_id)
        if not preview:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Preview '{preview_id}' not found.")
        return preview

    def list_preview_adjustments(self, preview_id: str) -> List[Dict[str, Any]]:
        """Lists active adjustments for the preview."""
        preview = self.get_preview(preview_id)
        return preview.get("adjustments", [])

    def _log_audit(
        self,
        action: str,
        target_type: str,
        target_id: str,
        actor_email: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        try:
            audit = AuditLogDB(
                timestamp=datetime.utcnow().isoformat() + "Z",
                actor_email=actor_email or "system@hrflow.internal",
                action=action,
                target_type=target_type,
                target_id=str(target_id),
                details=json.dumps(details or {}),
            )
            self.db.add(audit)
            self.db.commit()
        except Exception:
            pass

    def create_preview_adjustment(
        self,
        preview_id: str,
        payload: PayrollAdjustmentCreate,
        user_email: Optional[str] = None
    ) -> Dict[str, Any]:
        """Adds a Commission or Bonus adjustment for a period and immediately updates the preview totals. The adjustment is
        stored as a pending row, so it survives a preview that lives in another worker process (that case needs the period)."""
        preview = _PREVIEW_CACHE.get(preview_id)
        if preview is not None:
            period_label = preview["period_label"]
            emp = next((r for r in preview.get("recipients", []) if r["employee_id"] == payload.employee_id), None)
            if not emp:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Employee #{payload.employee_id} not found in preview.")
        else:
            period_label = payload.effective_period
            if not period_label:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Preview '{preview_id}' not found.")
            known = self.db.query(EmployeeDB).filter(EmployeeDB.id == payload.employee_id).first()
            if not known:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Employee #{payload.employee_id} not found.")
            emp = {"employee_id": known.id, "employee_name": known.name}

        if payload.amount <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Adjustment amount must be greater than zero.")

        if payload.external_reference:
            existing = any(a.external_reference == payload.external_reference for a in self._pending_adjustments(period_label))
            if existing:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Duplicate external reference '{payload.external_reference}'.")

        adj_id = f"adj_{uuid.uuid4().hex[:8]}"
        now_iso = datetime.utcnow().isoformat() + "Z"
        adj = {
            "id": adj_id,
            "employee_id": payload.employee_id,
            "preview_id": preview_id,
            "payroll_run_id": None,
            "type": payload.type.upper(),
            "direction": "ADDITION",
            "amount": round(float(payload.amount), 2),
            "currency": payload.currency or "USD",
            "payment_source": payload.payment_source.upper(),
            "effective_period": period_label,
            "description": payload.description or f"{payload.type.title()} for {emp['employee_name']}",
            "external_reference": payload.external_reference,
            "origin": payload.origin or "MANUAL",
            "status": "DRAFT",
            "created_by": user_email,
            "created_at": now_iso,
            "updated_at": now_iso,
        }

        now = datetime.utcnow()
        self.db.add(PayrollAdjustmentDB(
            id=adj_id, employee_id=adj["employee_id"], preview_id=preview_id, payroll_run_id=None, type=adj["type"],
            direction="ADDITION", amount=adj["amount"], currency=adj["currency"], payment_source=adj["payment_source"],
            effective_period=period_label, description=adj["description"], external_reference=adj["external_reference"],
            origin=adj["origin"], status="DRAFT", created_by=user_email, created_at=now, updated_at=now,
        ))
        self.db.commit()
        if preview is not None:
            preview.setdefault("adjustments", []).append(adj)
            preview["preview_version"] = (preview.get("preview_version") or 1) + 1
            self._recalculate_preview_aggregates(preview)
        self._log_audit(
            action="payroll.adjustment.created",
            target_type="payroll_adjustment",
            target_id=adj_id,
            actor_email=user_email,
            details={"type": adj["type"], "amount": adj["amount"], "payment_source": adj["payment_source"], "employee_id": adj["employee_id"]},
        )
        return adj

    def update_preview_adjustment(
        self,
        preview_id: str,
        adjustment_id: str,
        payload: PayrollAdjustmentUpdate,
        user_email: Optional[str] = None
    ) -> Dict[str, Any]:
        """Edits a pending adjustment and recalculates the preview totals immediately."""
        preview = _PREVIEW_CACHE.get(preview_id)
        row = self.db.query(PayrollAdjustmentDB).filter(PayrollAdjustmentDB.id == adjustment_id, PayrollAdjustmentDB.payroll_run_id.is_(None)).first()
        adj = next((a for a in (preview or {}).get("adjustments", []) if a["id"] == adjustment_id), None)
        if adj is None and row is not None:
            adj = self._adjustment_dict(row)
        if not adj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Adjustment '{adjustment_id}' not found.")

        if payload.amount is not None:
            if payload.amount <= 0:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Adjustment amount must be greater than zero.")
            adj["amount"] = round(float(payload.amount), 2)

        if payload.payment_source is not None:
            adj["payment_source"] = payload.payment_source.upper()

        if payload.type is not None:
            adj["type"] = payload.type.upper()

        if payload.description is not None:
            adj["description"] = payload.description

        if payload.external_reference is not None:
            adj["external_reference"] = payload.external_reference

        adj["updated_at"] = datetime.utcnow().isoformat() + "Z"
        if row is not None:
            row.amount, row.payment_source, row.type = adj["amount"], adj["payment_source"], adj["type"]
            row.description, row.external_reference, row.updated_at = adj["description"], adj["external_reference"], datetime.utcnow()
            self.db.commit()
        if preview is not None:
            preview["preview_version"] = (preview.get("preview_version") or 1) + 1
            self._recalculate_preview_aggregates(preview)
        self._log_audit(
            action="payroll.adjustment.updated",
            target_type="payroll_adjustment",
            target_id=adjustment_id,
            actor_email=user_email,
            details={"type": adj["type"], "amount": adj["amount"], "payment_source": adj["payment_source"], "employee_id": adj["employee_id"]},
        )
        return adj

    def delete_preview_adjustment(
        self,
        preview_id: str,
        adjustment_id: str,
        user_email: Optional[str] = None
    ) -> Dict[str, Any]:
        """Removes a pending adjustment and recalculates the preview totals immediately."""
        preview = _PREVIEW_CACHE.get(preview_id)
        row = self.db.query(PayrollAdjustmentDB).filter(PayrollAdjustmentDB.id == adjustment_id, PayrollAdjustmentDB.payroll_run_id.is_(None)).first()
        adjs = (preview or {}).get("adjustments", [])
        idx = next((i for i, a in enumerate(adjs) if a["id"] == adjustment_id), None)
        if idx is None and row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Adjustment '{adjustment_id}' not found.")

        removed = adjs.pop(idx) if idx is not None else self._adjustment_dict(row)
        if row is not None:
            self.db.delete(row)
            self.db.commit()
        if preview is not None:
            preview["preview_version"] = (preview.get("preview_version") or 1) + 1
            self._recalculate_preview_aggregates(preview)
        self._log_audit(
            action="payroll.adjustment.deleted",
            target_type="payroll_adjustment",
            target_id=adjustment_id,
            actor_email=user_email,
            details={"preview_id": preview_id, "employee_id": removed.get("employee_id"), "amount": removed.get("amount")},
        )
        return {"success": True, "deleted_id": adjustment_id}

    def _recalculate_preview_aggregates(self, preview: Dict[str, Any]) -> None:
        """Recalculates recipient and run totals from base amounts and active adjustments."""
        all_adjs = preview.get("adjustments", [])
        recipients = preview.get("recipients", [])

        for r in recipients:
            emp_adjs = [a for a in all_adjs if a["employee_id"] == r["employee_id"]]
            r["adjustments"] = emp_adjs
            r["int_adjustments_total"] = round(sum(a["amount"] for a in emp_adjs if a["payment_source"] == "INT"), 2)
            r["ext_adjustments_total"] = round(sum(a["amount"] for a in emp_adjs if a["payment_source"] == "EXT"), 2)
            ded = r.get("int_deductions_total", 0.0)
            r["final_int_amount"] = round(r["base_int_amount"] - ded + r["int_adjustments_total"], 2)
            r["final_ext_amount"] = round(r["base_ext_amount"] + r["ext_adjustments_total"], 2)
            r["final_payment_amount"] = round(r["final_int_amount"] + r["final_ext_amount"], 2)

        total_commissions = round(sum(a["amount"] for a in all_adjs if a["type"] == "COMMISSION"), 2)
        total_bonuses = round(sum(a["amount"] for a in all_adjs if a["type"] == "BONUS"), 2)
        total_additions = round(total_commissions + total_bonuses, 2)

        final_int_total = round(sum(r["final_int_amount"] for r in recipients), 2)
        final_ext_total = round(sum(r["final_ext_amount"] for r in recipients), 2)
        total_net = round(final_int_total + final_ext_total, 2)

        preview["total_commissions"] = total_commissions
        preview["total_bonuses"] = total_bonuses
        preview["total_additions"] = total_additions
        preview["final_int_total"] = final_int_total
        preview["final_ext_total"] = final_ext_total
        preview["total_net"] = total_net
        preview["total_payment_amount"] = total_net

        # Bonuses and commissions are taxed with the salary (D-074)
        int_adjustments = {r["employee_id"]: r["int_adjustments_total"] for r in recipients}
        tax_cache: Dict[Any, Any] = {}
        for line in preview.get("lines", []):
            if line.get("is_adjustment") or (line.get("compensation_type") or "internal_usd_cash") != "internal_usd_cash":
                continue
            self._tax_variable_pay_on_line(line, int_adjustments.get(line.get("employee_id"), 0.0), tax_cache)
        taxed_lines = [l for l in preview.get("lines", []) if not l.get("is_adjustment")]
        preview["total_employee_tax_egp"] = round(sum(float(l.get("employee_tax_egp") or 0.0) for l in taxed_lines), 2)
        preview["total_flat_tax_egp"] = self._sum_flat_tax(taxed_lines)
        preview["total_deductions"] = round(sum(float(l.get("deductions_total") or 0.0) for l in taxed_lines), 2)
        preview["total_employer_cost"] = round(total_net + sum(float(l.get("employer_cost_extra") or 0.0) for l in taxed_lines), 2)

        # Re-sync lines
        base_lines = [l for l in preview.get("lines", []) if not l.get("is_adjustment")]
        adj_lines = []
        for a in all_adjs:
            emp_name = next((r["employee_name"] for r in recipients if r["employee_id"] == a["employee_id"]), "Employee")
            emp_dept = next((r["department"] for r in recipients if r["employee_id"] == a["employee_id"]), "General")
            c_type = "bonus" if a["type"] == "BONUS" else "commission_sales"
            adj_lines.append({
                "id": a["id"],
                "payroll_run_id": 0,
                "employee_id": a["employee_id"],
                "employee_name": emp_name,
                "department": emp_dept,
                "compensation_type": c_type,
                "net_pay": a["amount"],
                "amount": a["amount"],
                "currency": a.get("currency", "USD"),
                "bank_name": "Operating Account",
                "bank_account_masked": "••••4821",
                "payment_status": "pending",
                "failure_reason": None,
                "snapshot_notes": a.get("description") or f"{a['type']} ({a['payment_source']})",
                "created_at": a.get("created_at"),
                "paid_at": None,
                "is_adjustment": True,
            })
        preview["lines"] = base_lines + adj_lines
        preview["payment_line_count"] = len(preview["lines"])

        # Recompute variance
        prior_total = preview.get("prior_period_total", 0.0)
        net_delta = round(total_net - prior_total, 2)
        preview["change_amount"] = net_delta
        if preview.get("variance_summary"):
            preview["variance_summary"]["net_delta"] = net_delta
            if prior_total > 0:
                preview["variance_summary"]["pct_change"] = round((net_delta / prior_total) * 100, 1)

        # Update source_version hash
        preview["source_version"] = self._generate_source_version(
            preview["lines"],
            preview.get("external_funding_account_id"),
            preview.get("internal_funding_account_id"),
            preview.get("fx_rate_value"),
        )

    def generate_run_from_compensation_plans(
        self,
        period_label: str,
        period_start: str,
        period_end: str,
        payment_date: Optional[str] = None,
        fx_rate_source: str = "first_of_month",
        fx_rate_value: Optional[float] = None,
        bank_account_id: Optional[int] = None,
        external_funding_account_id: Optional[int] = None,
        internal_funding_account_id: Optional[int] = None,
        user_email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generates a draft payroll run with split net payment lines from active employee compensation plans."""
        existing = (
            self.db.query(PayrollRunDB)
            .filter(PayrollRunDB.period_label == period_label)
            .filter(PayrollRunDB.status != "cancelled")
            .first()
        )
        if existing:
            if existing.status != "draft":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot regenerate payroll run for period {period_label}: Run #{existing.id} is in '{existing.status}' status and locked against modification."
                )
            self.db.query(PayrollLineDB).filter(PayrollLineDB.payroll_run_id == existing.id).delete()
            run = existing
        else:
            run = PayrollRunDB(
                period_label=period_label,
                period_start=period_start,
                period_end=period_end,
                payment_date=payment_date or period_end,
                status="draft",
                currency="USD",
                created_by=user_email,
                created_at=datetime.utcnow(),
            )
            self.db.add(run)
            self.db.flush()

        ext_account, int_account = self._resolve_funding_accounts(
            bank_account_id, external_funding_account_id, internal_funding_account_id
        )
        run.external_funding_account_id = ext_account.id if ext_account else None
        run.internal_funding_account_id = int_account.id if int_account else None

        resolved_fx = self._resolve_fx_rate(fx_rate_source, fx_rate_value, period_start, period_end)
        run.fx_rate_source = fx_rate_source or "first_of_month"
        run.fx_rate_value = resolved_fx

        # Evaluate employee snapshots, lines, statutory calculations, and exceptions
        snapshot_data = self._evaluate_employee_payroll_snapshots(
            period_label=period_label,
            period_start=period_start,
            period_end=period_end,
            resolved_fx=resolved_fx,
            missing_plan_mode="error",
        )
        employees = snapshot_data["employees"]
        lines = snapshot_data["lines"]
        exceptions = list(snapshot_data["exceptions"])
        tot_gross = snapshot_data["tot_gross"]
        tot_deductions = snapshot_data["tot_deductions"]
        tot_net = snapshot_data["tot_net"]
        tot_employer_cost = snapshot_data["tot_employer_cost"]
        tot_emp_tax_egp = snapshot_data["tot_emp_tax_egp"]
        tot_si_egp = snapshot_data["tot_si_egp"]

        for line_data in lines:
            line_db = PayrollLineDB(
                payroll_run_id=run.id,
                employee_id=line_data["employee_id"],
                employee_name=line_data["employee_name"],
                department=line_data["department"],
                compensation_type=line_data["compensation_type"],
                is_taxable_local=True,
                is_insurable=line_data["is_insurable"],
                base_salary=line_data["base_salary"],
                allowances_total=0.0,
                deductions_total=line_data["deductions_total"],
                net_pay=line_data["net_pay"],
                employer_cost_extra=line_data["employer_cost_extra"],
                insured_base_snapshot=line_data["insured_base_snapshot"],
                employee_rate_snapshot=line_data["employee_rate_snapshot"],
                employer_rate_snapshot=line_data["employer_rate_snapshot"],
                salary_basis_snapshot=line_data["salary_basis_snapshot"],
                configured_internal_salary_usd_snapshot=line_data["configured_internal_salary_usd_snapshot"],
                insured_base_egp_snapshot=line_data["insured_base_egp_snapshot"],
                fx_rate_snapshot=line_data["fx_rate_snapshot"],
                base_gross_egp=line_data["base_gross_egp"],
                variable_gross_egp=line_data["variable_gross_egp"],
                employee_social_insurance_egp=line_data["employee_social_insurance_egp"],
                employer_social_insurance_egp=line_data["employer_social_insurance_egp"],
                employee_tax_egp=line_data["employee_tax_egp"],
                employee_social_insurance_usd_equivalent=line_data["employee_social_insurance_usd_equivalent"],
                employee_tax_usd_equivalent=line_data["employee_tax_usd_equivalent"],
                final_internal_net_egp=line_data["final_internal_net_egp"],
                final_internal_payment_usd=line_data["final_internal_payment_usd"],
                taxable_gross_egp=line_data.get("taxable_gross_egp", 0.0),
                annual_taxed_salary_egp=line_data.get("annual_taxed_salary_egp", 0.0),
                annual_tax_egp=line_data.get("annual_tax_egp", 0.0),
                tax_settings_version_id=line_data.get("tax_settings_version_id"),
                tax_method_snapshot=line_data.get("tax_method_snapshot"),
                tax_rate_snapshot=line_data.get("tax_rate_snapshot"),
                bank_name=line_data["bank_name"],
                bank_account_masked=line_data["bank_account_masked"],
                payment_status="pending",
                snapshot_notes=line_data["snapshot_notes"],
                created_at=datetime.utcnow(),
            )
            self.db.add(line_db)

        prior_run = self._prior_period_run(run.period_start, exclude_run_id=run.id)
        prior_total = prior_run.total_net if prior_run else tot_net
        net_delta = round(tot_net - prior_total, 2)
        pct_change = round(((tot_net - prior_total) / prior_total * 100), 1) if prior_run and prior_total > 0 else 0.0

        variance_summary = {
            "prior_period_label": prior_run.period_label if prior_run else None,
            "headcount_delta": len(employees) - (prior_run.headcount if prior_run else len(employees)),
            "net_delta": net_delta,
            "pct_change": pct_change,
            "joiners_count": max(0, len(employees) - (prior_run.headcount if prior_run else len(employees))),
            "leavers_count": max(0, (prior_run.headcount if prior_run else len(employees)) - len(employees)),
            "raises_count": 0,
            "historical_period": snapshot_data["historical_period"],
            "skipped_employees": snapshot_data["skipped_employees"],
        }

        source_version = self._generate_source_version(
            lines,
            run.external_funding_account_id,
            run.internal_funding_account_id,
            resolved_fx,
        )

        run.total_gross = round(tot_gross, 2)
        run.total_tax = 0.0
        run.total_deductions = round(tot_deductions, 2)
        run.total_net = round(tot_net, 2)
        run.total_employer_cost = round(tot_net + tot_employer_cost, 2)
        run.total_employee_tax_egp = round(tot_emp_tax_egp, 2)
        run.total_flat_tax_egp = round(snapshot_data["tot_flat_tax_egp"], 2)
        run.total_social_insurance_egp = round(tot_si_egp, 2)
        run.tax_settings_version_id = snapshot_data.get("tax_settings_version_id")
        run.headcount = len(employees)
        run.payment_date = payment_date or period_end
        run.preview_id = f"PRV-{period_label.replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
        run.preview_version = 1
        run.source_version = source_version
        run.liabilities_summary_json = "{}"
        run.exceptions_json = json.dumps(exceptions)
        run.variance_summary_json = json.dumps(variance_summary)

        self.db.commit()
        self.db.refresh(run)
        return self._format_run_detail(run)

    def create_run(
        self,
        period_label: str,
        period_start: str,
        period_end: str,
        payment_date: Optional[str] = None,
        bank_account_id: Optional[int] = None,
        external_funding_account_id: Optional[int] = None,
        internal_funding_account_id: Optional[int] = None,
        currency: str = "USD",
        user_email: Optional[str] = None,
        custom_lines: Optional[List[Dict[str, Any]]] = None,
        fx_rate_source: Optional[str] = "first_of_month",
        fx_rate_value: Optional[float] = None,
        preview_id: Optional[str] = None,
        preview_version: Optional[int] = None,
        source_version: Optional[str] = None,
        idempotency_key: Optional[str] = None,
        submit_for_approval: Optional[bool] = False,
    ) -> Dict[str, Any]:
        """Creates a guided payroll run and snapshots all composing employee lines."""
        existing = (
            self.db.query(PayrollRunDB)
            .filter(PayrollRunDB.period_label == period_label)
            .filter(PayrollRunDB.status != "cancelled")
            .first()
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"An active payroll run already exists for period {period_label} (ID #{existing.id})"
            )

        if preview_id and preview_id in _PREVIEW_CACHE:
            preview = _PREVIEW_CACHE[preview_id]
        else:
            preview = self.preview_run(
                period_label=period_label,
                period_start=period_start,
                period_end=period_end,
                payment_date=payment_date,
                bank_account_id=bank_account_id,
                external_funding_account_id=external_funding_account_id,
                internal_funding_account_id=internal_funding_account_id,
                fx_rate_source=fx_rate_source,
                fx_rate_value=fx_rate_value,
            )

        if source_version and source_version != preview["source_version"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Payroll source data has changed since this preview was generated. Please refresh preview."
            )

        if preview_version is not None and preview.get("preview_version") is not None and preview_version != preview["preview_version"]:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Payroll preview version is stale (expected {preview_version}, current {preview['preview_version']}). Please refresh preview."
            )

        if submit_for_approval and preview["has_blocking_exceptions"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot submit payroll run for approval while blocking readiness issues exist."
            )

        resolved_fx = self._resolve_fx_rate(fx_rate_source, fx_rate_value, period_start, period_end)
        ext_account, int_account = self._resolve_funding_accounts(
            bank_account_id, external_funding_account_id, internal_funding_account_id
        )
        resolved_ext_id = ext_account.id if ext_account else None
        resolved_int_id = int_account.id if int_account else None
        pay_date = payment_date or preview.get("payment_date") or period_end
        run_status = "submitted" if submit_for_approval else "draft"

        run = PayrollRunDB(
            period_label=period_label,
            period_start=period_start,
            period_end=period_end,
            payment_date=pay_date,
            status=run_status,
            total_gross=preview.get("total_gross", preview["total_net"]),
            total_tax=0.0,
            total_deductions=preview.get("total_deductions", 0.0),
            total_net=preview["total_net"],
            total_employer_cost=preview.get("total_employer_cost", preview["total_net"]),
            total_employee_tax_egp=preview.get("total_employee_tax_egp", 0.0),
            total_flat_tax_egp=preview.get("total_flat_tax_egp", 0.0),
            total_social_insurance_egp=preview.get("total_social_insurance_egp", 0.0),
            headcount=preview["headcount"],
            currency=currency or "USD",
            external_funding_account_id=resolved_ext_id,
            internal_funding_account_id=resolved_int_id,
            fx_rate_source=fx_rate_source or "first_of_month",
            fx_rate_value=resolved_fx,
            preview_id=preview_id or preview["preview_id"],
            preview_version=preview_version or preview["preview_version"],
            source_version=preview["source_version"],
            tax_settings_version_id=preview.get("tax_settings_version_id"),
            created_by=user_email,
            created_at=datetime.utcnow(),
            submitted_by=user_email if submit_for_approval else None,
            submitted_at=datetime.utcnow() if submit_for_approval else None,
            exceptions_json=json.dumps(preview["exceptions"]),
            variance_summary_json=json.dumps({
                **preview["variance_summary"],
                "historical_period": preview.get("historical_period", False),
                "skipped_employees": preview.get("skipped_employees", []),
            }),
        )
        self.db.add(run)
        self.db.flush()

        lines_to_add = custom_lines if custom_lines is not None else preview["lines"]
        for pl in lines_to_add:
            c_type = pl.get("compensation_type", "internal_usd_cash")
            base_sal = float(pl.get("base_salary", pl.get("amount", pl.get("net_pay", 0.0))))
            ded = float(pl.get("deductions_total", 0.0))
            net = float(pl.get("net_pay", base_sal - ded))
            emp_extra = float(pl.get("employer_cost_extra", 0.0))
            is_ins = bool(pl.get("is_insurable", True))
            ins_base = float(pl.get("insured_base_snapshot", 0.0))
            emp_rate_snap = float(pl.get("employee_rate_snapshot", 0.0))
            org_rate_snap = float(pl.get("employer_rate_snapshot", 0.0))

            line_db = PayrollLineDB(
                payroll_run_id=run.id,
                employee_id=pl["employee_id"],
                employee_name=pl.get("employee_name"),
                department=pl.get("department"),
                compensation_type=c_type,
                is_taxable_local=True,
                is_insurable=is_ins,
                base_salary=base_sal,
                allowances_total=0.0,
                deductions_total=ded,
                net_pay=net,
                employer_cost_extra=emp_extra,
                insured_base_snapshot=ins_base,
                employee_rate_snapshot=emp_rate_snap,
                employer_rate_snapshot=org_rate_snap,
                salary_basis_snapshot=pl.get("salary_basis_snapshot"),
                configured_internal_salary_usd_snapshot=pl.get("configured_internal_salary_usd_snapshot"),
                insured_base_egp_snapshot=pl.get("insured_base_egp_snapshot"),
                fx_rate_snapshot=pl.get("fx_rate_snapshot", resolved_fx),
                base_gross_egp=pl.get("base_gross_egp"),
                variable_gross_egp=pl.get("variable_gross_egp"),
                employee_social_insurance_egp=pl.get("employee_social_insurance_egp"),
                employer_social_insurance_egp=pl.get("employer_social_insurance_egp"),
                employee_tax_egp=pl.get("employee_tax_egp"),
                employee_social_insurance_usd_equivalent=pl.get("employee_social_insurance_usd_equivalent"),
                employee_tax_usd_equivalent=pl.get("employee_tax_usd_equivalent"),
                final_internal_net_egp=pl.get("final_internal_net_egp"),
                final_internal_payment_usd=pl.get("final_internal_payment_usd"),
                taxable_gross_egp=pl.get("taxable_gross_egp", 0.0),
                annual_taxed_salary_egp=pl.get("annual_taxed_salary_egp", 0.0),
                annual_tax_egp=pl.get("annual_tax_egp", 0.0),
                tax_settings_version_id=pl.get("tax_settings_version_id"),
                tax_method_snapshot=pl.get("tax_method_snapshot"),
                tax_rate_snapshot=pl.get("tax_rate_snapshot"),
                bank_name=pl.get("bank_name", "Unassigned"),
                bank_account_masked=pl.get("bank_account_masked", "Not Provided"),
                payment_status="pending",
                snapshot_notes=pl.get("snapshot_notes", ""),
                created_at=datetime.utcnow(),
            )
            self.db.add(line_db)

        adopted_ids = set()
        for a in preview.get("adjustments", []):
            pending_row = self.db.query(PayrollAdjustmentDB).filter(PayrollAdjustmentDB.id == a["id"], PayrollAdjustmentDB.payroll_run_id.is_(None)).first()
            if pending_row is not None:
                pending_row.payroll_run_id = run.id
                pending_row.preview_id = preview.get("preview_id")
                pending_row.effective_period = run.period_label
                pending_row.status = "SUBMITTED" if submit_for_approval else "DRAFT"
                pending_row.updated_at = datetime.utcnow()
                adopted_ids.add(a["id"])
                continue
            adj_db = PayrollAdjustmentDB(
                id=a["id"],
                employee_id=a["employee_id"],
                preview_id=preview.get("preview_id"),
                payroll_run_id=run.id,
                type=a["type"],
                direction=a.get("direction", "ADDITION"),
                amount=a["amount"],
                currency=a.get("currency", "USD"),
                payment_source=a.get("payment_source", "INT"),
                effective_period=run.period_label,
                description=a.get("description"),
                external_reference=a.get("external_reference"),
                origin=a.get("origin", "MANUAL"),
                status="SUBMITTED" if submit_for_approval else "DRAFT",
                created_by=a.get("created_by") or user_email,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            self.db.add(adj_db)

        self.db.flush()
        # Pending bonuses left over (for someone not on the period) are abandoned, not carried to a later run
        self.db.query(PayrollAdjustmentDB).filter(
            PayrollAdjustmentDB.payroll_run_id.is_(None), PayrollAdjustmentDB.effective_period == run.period_label
        ).delete(synchronize_session=False)
        self._recalculate_run_aggregates(run)
        self.db.commit()
        self.db.refresh(run)
        # The period now has a run that holds its adjustments: no cached preview of it may hand them out again.
        for key in [k for k, v in _PREVIEW_CACHE.items() if v.get("period_label") == period_label]:
            _PREVIEW_CACHE.pop(key, None)
        self._log_audit(
            action="payroll.run.submitted" if submit_for_approval else "payroll.run.created",
            target_type="payroll_run",
            target_id=str(run.id),
            actor_email=user_email,
            details={"period_label": run.period_label, "total_net": run.total_net, "preview_version": run.preview_version, "status": run.status},
        )
        return self._format_run_detail(run)

    @staticmethod
    def _sum_flat_tax(lines) -> float:
        """Sum of employee tax on flat-method lines (works on line dicts and PayrollLineDB rows)."""
        total = 0.0
        for l in lines:
            get = l.get if isinstance(l, dict) else (lambda k, _l=l: getattr(_l, k, None))
            if get("tax_method_snapshot") == "flat":
                total += float(get("employee_tax_egp") or 0.0)
        return round(total, 2)

    # ------------------------------------------------------------------
    # Bonuses and commissions are taxable (D-074)
    # ------------------------------------------------------------------
    _VARIABLE_LINE_TYPES = ("bonus", "commission_sales", "commission_support")
    _TAX_LOCKED_STATUSES = ("paid", "partially_paid", "processing")

    def _tax_settings_for(self, version_id: Optional[int], cache: Dict[Any, Any]) -> Optional[Dict[str, Any]]:
        if version_id is None:
            return None
        if version_id not in cache:
            row = self.db.query(PayrollTaxSettingsDB).filter(PayrollTaxSettingsDB.id == version_id).first()
            cache[version_id] = (
                {"id": row.id, "tax_limit_p_egp": row.tax_limit_p_egp, "brackets": json.loads(row.brackets_json or "[]")} if row else None
            )
        return cache[version_id]

    def _tax_variable_pay_on_line(self, line, variable_net_usd: float, cache: Dict[Any, Any]) -> None:
        """Re-computes the tax fields of one internal salary line (a PayrollLineDB or a preview line dict) so the
        employee's internal bonuses and commissions are taxed with the salary. Derived from the line's recurring
        snapshot, so it is repeatable: the bonuses can change and the tax follows. A line without the snapshot
        (older runs) is left as it is."""
        get = line.get if isinstance(line, dict) else (lambda k, _l=line: getattr(_l, k, None))
        if get("base_gross_egp") is None or not get("fx_rate_snapshot"):
            return
        base = {
            "fx_rate": float(get("fx_rate_snapshot") or 0.0),
            "salary_basis": get("salary_basis_snapshot"),
            "configured_internal_salary_usd": float(get("configured_internal_salary_usd_snapshot") or 0.0),
            "base_gross_egp": float(get("base_gross_egp") or 0.0),
            "employee_social_insurance_egp": float(get("employee_social_insurance_egp") or 0.0),
            "employer_social_insurance_egp": float(get("employer_social_insurance_egp") or 0.0),
            "tax_method": get("tax_method_snapshot") or "progressive",
            "flat_rate": float(get("tax_rate_snapshot") or 0.0),
        }
        try:
            result = apply_taxable_variable_pay(base, variable_net_usd, self._tax_settings_for(get("tax_settings_version_id"), cache))
        except PayrollCalculationException as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Could not tax the bonus for employee #{get('employee_id')}: {exc.description}")
        if result is None:
            return
        for key, value in result.items():
            if isinstance(line, dict):
                line[key] = value
            else:
                setattr(line, key, value)

    def _tax_variable_pay_on_run(self, run: PayrollRunDB, lines: List[PayrollLineDB]) -> None:
        """Taxes each employee's internal bonuses and commissions with the salary line. External-source ones are not
        taxed here. Paid runs are never touched. An employee with a bonus but no internal salary line has nothing to
        tax it on and is left as before."""
        if run.status in self._TAX_LOCKED_STATUSES:
            return
        external: Dict[int, float] = {}
        for a in self.db.query(PayrollAdjustmentDB).filter(
            PayrollAdjustmentDB.payroll_run_id == run.id,
            PayrollAdjustmentDB.status != "REMOVED",
            PayrollAdjustmentDB.payment_source == "EXT",
        ):
            external[a.employee_id] = external.get(a.employee_id, 0.0) + float(a.amount or 0.0)
        extra: Dict[int, float] = {}
        for l in lines:
            if (l.compensation_type or "") in self._VARIABLE_LINE_TYPES:
                extra[l.employee_id] = extra.get(l.employee_id, 0.0) + float(l.net_pay or 0.0)
        cache: Dict[Any, Any] = {}
        for l in lines:
            if (l.compensation_type or "internal_usd_cash") != "internal_usd_cash":
                continue
            taxable = max(extra.get(l.employee_id, 0.0) - external.get(l.employee_id, 0.0), 0.0)
            self._tax_variable_pay_on_line(l, round(taxable, 2), cache)

    def _recalculate_run_aggregates(self, run: PayrollRunDB) -> None:
        """Recalculates net payment totals and headcount for a payroll run from its lines."""
        lines = self.db.query(PayrollLineDB).filter(PayrollLineDB.payroll_run_id == run.id).order_by(PayrollLineDB.employee_id, PayrollLineDB.id).all()
        self._tax_variable_pay_on_run(run, lines)
        tot_net = round(sum(float(l.net_pay or 0.0) for l in lines), 2)
        tot_gross = round(sum(float(l.base_salary or 0.0) for l in lines), 2)
        tot_deductions = round(sum(float(l.deductions_total or 0.0) for l in lines), 2)
        tot_employer_extra = round(sum(float(l.employer_cost_extra or 0.0) for l in lines), 2)
        tot_emp_tax_egp = round(sum(float(l.employee_tax_egp or 0.0) for l in lines), 2)
        tot_si_egp = round(sum(float(l.total_social_insurance_egp or 0.0) for l in lines), 2)
        distinct_headcount = len(set(l.employee_id for l in lines))

        run.total_gross = tot_gross
        run.total_tax = 0.0
        run.total_deductions = tot_deductions
        run.total_net = tot_net
        run.total_employer_cost = round(tot_net + tot_employer_extra, 2)
        run.total_employee_tax_egp = tot_emp_tax_egp
        run.total_flat_tax_egp = self._sum_flat_tax(lines)
        run.total_social_insurance_egp = tot_si_egp
        run.headcount = distinct_headcount
        run.liabilities_summary_json = "{}"

        prior_run = self._prior_period_run(run.period_start, exclude_run_id=run.id)
        if prior_run:
            try:
                var = json.loads(run.variance_summary_json or "{}")
            except Exception:
                var = {}
            prior_net = prior_run.total_net or 0.0
            var["prior_period_label"] = prior_run.period_label
            var["headcount_delta"] = distinct_headcount - (prior_run.headcount or 0)
            var["net_delta"] = round(tot_net - prior_net, 2)
            var["pct_change"] = (
                round(((tot_net - prior_net) / prior_net * 100), 1)
                if prior_net > 0
                else 0.0
            )
            run.variance_summary_json = json.dumps(var)

    def add_ad_hoc_line(
        self,
        run_id: int,
        employee_id: int,
        compensation_type: str,
        amount: float,
        notes: Optional[str] = None,
        is_taxable_local: Optional[bool] = None,
        is_insurable: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Adds an ad-hoc commission or bonus line to an existing draft payroll run."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot add lines to payroll run #{run_id}: Run is in '{run.status}' status and locked against modification.",
            )

        valid_types = {"external_usd", "internal_usd_cash", "commission_sales", "commission_support", "bonus"}
        if compensation_type not in valid_types:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid compensation_type '{compensation_type}'. Must be one of: {', '.join(sorted(valid_types))}",
            )

        if amount is None or float(amount) <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Line amount must be greater than 0.",
            )
        net = round(float(amount), 2)

        emp = self.db.query(EmployeeDB).filter(EmployeeDB.id == employee_id).first()
        if not emp:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Employee #{employee_id} not found.",
            )

        bank_name, _, masked_acc = _bank_snapshot(emp)

        line_notes = notes or f"{compensation_type.replace('_', ' ').title()} - {run.period_label}"

        line_db = PayrollLineDB(
            payroll_run_id=run.id,
            employee_id=emp.id,
            employee_name=emp.name,
            department=emp.dept or "General",
            compensation_type=compensation_type,
            is_taxable_local=True,
            is_insurable=True,
            base_salary=net,
            allowances_total=0.0,
            deductions_total=0.0,
            net_pay=net,
            employer_cost_extra=0.0,
            bank_name=bank_name or "Unassigned",
            bank_account_masked=masked_acc or "Not Provided",
            payment_status="pending",
            snapshot_notes=line_notes,
            created_at=datetime.utcnow(),
        )
        self.db.add(line_db)
        self.db.flush()

        self._recalculate_run_aggregates(run)
        self.db.commit()
        self.db.refresh(line_db)

        return self._format_line_dict(line_db)

    @staticmethod
    def _adjustment_dict(a: PayrollAdjustmentDB) -> Dict[str, Any]:
        return {
            "id": a.id, "employee_id": a.employee_id, "preview_id": a.preview_id, "payroll_run_id": a.payroll_run_id,
            "type": a.type, "direction": a.direction, "amount": a.amount, "currency": a.currency,
            "payment_source": a.payment_source, "effective_period": a.effective_period, "description": a.description,
            "external_reference": a.external_reference, "origin": a.origin, "status": a.status,
            "created_by": a.created_by, "created_at": a.created_at, "updated_at": a.updated_at,
        }

    @staticmethod
    def _adjustment_line_type(adjustment_type: str) -> str:
        return "bonus" if adjustment_type == "BONUS" else "commission_sales"

    def add_run_adjustment(self, run_id: int, payload: PayrollAdjustmentCreate, user_email: Optional[str] = None) -> Dict[str, Any]:
        """Adds a bonus or commission to a saved draft run: the adjustment row and its payment line, then re-totals the run.
        Same shape as a bonus carried in from a preview when the run was created."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")
        if run.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot change bonuses on payroll run #{run_id}: Run is in '{run.status}' status. Revert it to draft first.",
            )
        if payload.amount is None or payload.amount <= 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Adjustment amount must be greater than zero.")
        on_run = (
            self.db.query(PayrollLineDB)
            .filter(PayrollLineDB.payroll_run_id == run.id, PayrollLineDB.employee_id == payload.employee_id)
            .first()
        )
        if not on_run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Employee #{payload.employee_id} is not on payroll run #{run_id}.")
        if payload.external_reference:
            duplicate = (
                self.db.query(PayrollAdjustmentDB)
                .filter(PayrollAdjustmentDB.payroll_run_id == run.id, PayrollAdjustmentDB.external_reference == payload.external_reference)
                .first()
            )
            if duplicate:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Duplicate external reference '{payload.external_reference}'.")

        amount = round(float(payload.amount), 2)
        adj_type = payload.type.upper()
        description = payload.description or f"{adj_type.title()} for {on_run.employee_name}"
        now = datetime.utcnow()
        adj = PayrollAdjustmentDB(
            id=f"adj_{uuid.uuid4().hex[:8]}",
            employee_id=payload.employee_id,
            preview_id=None,
            payroll_run_id=run.id,
            type=adj_type,
            direction="ADDITION",
            amount=amount,
            currency=payload.currency or "USD",
            payment_source=payload.payment_source.upper(),
            effective_period=run.period_label,
            description=description,
            external_reference=payload.external_reference,
            origin=payload.origin or "MANUAL",
            status="DRAFT",
            created_by=user_email,
            created_at=now,
            updated_at=now,
        )
        self.db.add(adj)
        self.db.add(PayrollLineDB(
            payroll_run_id=run.id,
            employee_id=on_run.employee_id,
            employee_name=on_run.employee_name,
            department=on_run.department,
            compensation_type=self._adjustment_line_type(adj_type),
            is_taxable_local=True,
            is_insurable=False,
            base_salary=amount,
            allowances_total=0.0,
            deductions_total=0.0,
            net_pay=amount,
            employer_cost_extra=0.0,
            bank_name=on_run.bank_name or "Unassigned",
            bank_account_masked=on_run.bank_account_masked or "Not Provided",
            payment_status="pending",
            snapshot_notes=description,
            created_at=now,
        ))
        self.db.flush()
        self._recalculate_run_aggregates(run)
        self.db.commit()
        self.db.refresh(adj)
        self._log_audit(
            action="payroll.adjustment.created",
            target_type="payroll_adjustment",
            target_id=adj.id,
            actor_email=user_email,
            details={"run_id": run.id, "type": adj.type, "amount": adj.amount, "payment_source": adj.payment_source, "employee_id": adj.employee_id},
        )
        return self._adjustment_dict(adj)

    def delete_run_adjustment(self, run_id: int, adjustment_id: str, user_email: Optional[str] = None) -> Dict[str, Any]:
        """Removes a bonus or commission from a saved draft run, with its payment line, and re-totals the run."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")
        if run.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot change bonuses on payroll run #{run_id}: Run is in '{run.status}' status. Revert it to draft first.",
            )
        adj = (
            self.db.query(PayrollAdjustmentDB)
            .filter(PayrollAdjustmentDB.id == adjustment_id, PayrollAdjustmentDB.payroll_run_id == run.id)
            .first()
        )
        if not adj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Adjustment '{adjustment_id}' not found on payroll run #{run_id}.")
        # The payment line has no link to its adjustment: take the one line of the same employee, kind and amount
        line = (
            self.db.query(PayrollLineDB)
            .filter(
                PayrollLineDB.payroll_run_id == run.id,
                PayrollLineDB.employee_id == adj.employee_id,
                PayrollLineDB.compensation_type == self._adjustment_line_type(adj.type),
                PayrollLineDB.net_pay == adj.amount,
            )
            .order_by(PayrollLineDB.id.desc())
            .first()
        )
        if line is not None:
            self.db.delete(line)
        self.db.delete(adj)
        self.db.flush()
        self._recalculate_run_aggregates(run)
        self.db.commit()
        self._log_audit(
            action="payroll.adjustment.deleted",
            target_type="payroll_adjustment",
            target_id=adjustment_id,
            actor_email=user_email,
            details={"run_id": run.id, "type": adj.type, "amount": adj.amount, "employee_id": adj.employee_id},
        )
        return {"success": True, "deleted_id": adjustment_id}

    def delete_line(self, run_id: int, line_id: int) -> Dict[str, Any]:
        """Removes a line from a draft payroll run."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot delete lines from payroll run #{run_id}: Run is in '{run.status}' status and locked against modification.",
            )

        line = (
            self.db.query(PayrollLineDB)
            .filter(PayrollLineDB.id == line_id, PayrollLineDB.payroll_run_id == run_id)
            .first()
        )
        if not line:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Payroll line #{line_id} not found in run #{run_id}.",
            )

        self.db.delete(line)
        self.db.flush()

        self._recalculate_run_aggregates(run)
        self.db.commit()

        return {"success": True, "message": f"Payroll line #{line_id} removed successfully"}

    def refresh_run(self, run_id: int, user_email: Optional[str] = None) -> Dict[str, Any]:
        """Re-evaluates a draft run against current data, replacing its plan-derived lines and readiness issues.

        Ad-hoc lines and adjustments (bonus/commission lines, and any line without a plan snapshot) are kept.
        """
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} is in status '{run.status}', only 'draft' runs can be refreshed.",
            )

        resolved_fx = self._resolve_fx_rate(run.fx_rate_source, run.fx_rate_value, run.period_start, run.period_end)
        snapshot_data = self._evaluate_employee_payroll_snapshots(
            period_label=run.period_label,
            period_start=run.period_start,
            period_end=run.period_end,
            resolved_fx=resolved_fx,
            missing_plan_mode="exception",
        )

        plan_types = {"external_usd", "internal_usd_cash"}
        old_lines = self.db.query(PayrollLineDB).filter(PayrollLineDB.payroll_run_id == run.id).order_by(PayrollLineDB.employee_id, PayrollLineDB.id).all()
        replaced = 0
        for old in old_lines:
            if old.compensation_type in plan_types and old.fx_rate_snapshot is not None:
                self.db.delete(old)
                replaced += 1
        self.db.flush()

        for ld in snapshot_data["lines"]:
            line_db = PayrollLineDB(
                payroll_run_id=run.id,
                payment_status="pending",
                created_at=datetime.utcnow(),
                **{k: ld[k] for k in _REFRESH_LINE_FIELDS if k in ld},
            )
            line_db.bank_name = ld["bank_name"]
            line_db.bank_account_masked = ld["bank_account_masked"]
            line_db.is_taxable_local = True
            line_db.allowances_total = 0.0
            self.db.add(line_db)
        self.db.flush()

        run.exceptions_json = json.dumps(snapshot_data["exceptions"])
        try:
            variance = json.loads(run.variance_summary_json or "{}")
        except Exception:
            variance = {}
        variance["historical_period"] = snapshot_data["historical_period"]
        variance["skipped_employees"] = snapshot_data["skipped_employees"]
        run.variance_summary_json = json.dumps(variance)
        run.fx_rate_value = resolved_fx
        run.tax_settings_version_id = snapshot_data.get("tax_settings_version_id")
        run.preview_version = (run.preview_version or 1) + 1
        self._recalculate_run_aggregates(run)
        self.db.commit()
        self.db.refresh(run)
        self._log_audit(
            action="payroll.run.refreshed",
            target_type="payroll_run",
            target_id=str(run.id),
            actor_email=user_email,
            details={
                "period_label": run.period_label,
                "lines_replaced": replaced,
                "total_net": run.total_net,
                "blocking_issues": len([e for e in snapshot_data["exceptions"] if e.get("severity") == "blocking"]),
            },
        )
        return self._format_run_detail(run)

    @staticmethod
    def _require_actor(user_email: Optional[str], action: str) -> str:
        """Who submits, approves, finalizes or pays a run is recorded as given; it is never filled in with a
        placeholder, and the maker-checker rule cannot be skipped by leaving it out (audit 2026-11, H-6)."""
        actor = (user_email or "").strip()
        if not actor:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"A signed-in user is required to {action} a payroll run.")
        return actor

    def submit_run(self, run_id: int, user_email: Optional[str] = None) -> Dict[str, Any]:
        """Submits a draft payroll run for maker-checker approval."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status != "draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} is in status '{run.status}', only 'draft' runs can be submitted for approval."
            )

        exceptions = json.loads(run.exceptions_json or "[]")
        blocking = [e for e in exceptions if e.get("severity") == "blocking" and not e.get("is_resolved")]
        if blocking:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot submit payroll run #{run_id}: {len(blocking)} blocking issue(s) remain unresolved."
            )

        actor = self._require_actor(user_email, "submit")
        run.status = "submitted"
        run.submitted_at = datetime.utcnow()
        run.submitted_by = actor
        self.db.commit()
        self.db.refresh(run)
        self._log_audit(
            action="payroll.run.submitted",
            target_type="payroll_run",
            target_id=str(run.id),
            actor_email=user_email,
            details={"period_label": run.period_label, "total_net": run.total_net, "submitted_by": run.submitted_by},
        )
        return self._format_run_detail(run)

    def approve_run(self, run_id: int, user_email: Optional[str] = None, allow_self_approval: bool = False) -> Dict[str, Any]:
        """Maker-checker approval for payroll run. Enforces blocking exception verification and self-approval rejection."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status not in ["draft", "submitted"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} is in status '{run.status}', only 'draft' or 'submitted' runs can be approved."
            )

        # Enforce no blocking exceptions
        exceptions = json.loads(run.exceptions_json or "[]")
        blocking = [e for e in exceptions if e.get("severity") == "blocking" and not e.get("is_resolved")]
        if blocking:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot approve payroll run #{run_id}: {len(blocking)} blocking exception(s) remain unresolved (e.g. {blocking[0].get('title')})."
            )

        # Maker-checker: the person who prepared the run (its submitter, or its creator when it is approved straight
        # from draft) cannot approve it, unless the route allowed self-approval for this user. Turning the rule off
        # with ENFORCE_MAKER_CHECKER=false is logged on every approval it lets through.
        actor = self._require_actor(user_email, "approve")
        maker = (run.submitted_by or run.created_by or "").strip().lower()
        is_self = bool(maker) and actor.lower() == maker
        enforce_mc = os.getenv("ENFORCE_MAKER_CHECKER", "true").lower() == "true"
        if is_self and enforce_mc and not allow_self_approval:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Maker-checker violation: Run cannot be approved by the user who prepared it.",
            )
        if is_self and not enforce_mc:
            logger.warning("ENFORCE_MAKER_CHECKER is off: payroll run %s approved by the user who prepared it", run.id)

        run.status = "approved"
        run.approved_at = datetime.utcnow()
        run.approved_by = actor
        # One voucher per monthly run that pays internal salaries; a run of external (overseas) salaries only gets none (D-063)
        if any((ln.compensation_type or "") != "external_usd" for ln in (run.lines or [])):
            vouchers.assign_voucher(self.db, run)
        for adj in (run.adjustments or []):
            adj.status = "APPROVED"
            adj.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(run)
        self._log_audit(
            action="payroll.run.approved",
            target_type="payroll_run",
            target_id=str(run.id),
            actor_email=user_email,
            details={"period_label": run.period_label, "total_net": run.total_net, "approved_by": run.approved_by,
                     "self_approved": is_self},
        )
        return self._format_run_detail(run)

    def finalize_run(self, run_id: int, user_email: Optional[str] = None) -> Dict[str, Any]:
        """Locks the payroll run against edits and enables funding/disbursement."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} must be approved before finalization. Current status: '{run.status}'."
            )

        # Funding accounts follow Payroll Settings until finalize, then freeze on the run. A leg that Settings
        # does not set keeps what the run already stores (runs created before accounts moved to Settings).
        ext_account, int_account = self._settings_funding_accounts()
        if ext_account:
            run.external_funding_account_id = ext_account.id
        if int_account:
            run.internal_funding_account_id = int_account.id

        actor = self._require_actor(user_email, "finalize")
        run.status = "finalized"
        run.finalized_at = datetime.utcnow()
        run.finalized_by = actor

        # Finalizing creates no ledger or liability entries (D-025). It does open the run's statutory obligations
        # (income tax, social insurance) as estimates, so they show in Finance > Spend > Statutory to confirm and pay.
        ensure_run_obligations(self.db, run)
        self.db.commit()
        self.db.refresh(run)
        self._log_audit(
            action="payroll.run.finalized",
            target_type="payroll_run",
            target_id=str(run.id),
            actor_email=user_email,
            details={"period_label": run.period_label, "total_net": run.total_net, "finalized_by": run.finalized_by},
        )
        return self._format_run_detail(run)

    def revert_run_to_draft(self, run_id: int, reason: str, user_email: Optional[str] = None) -> Dict[str, Any]:
        """Sends a submitted, approved or finalized run back to draft so it can be edited again.

        Finalizing stamps the run and opens its statutory obligations as estimates (no ledger entries), so the
        revert clears the stamps and removes the untouched estimates; they are opened again from the new totals. Once any payment has been made money has moved, so the run can no longer be reverted.
        The reason is kept in the audit log; the maker-checker approval has to be given again afterwards.
        """
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")
        if run.status == "draft":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Payroll run #{run_id} is already a draft.")
        if run.status not in ("submitted", "approved", "finalized"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} is '{run.status}': payment has started, so it can no longer be reverted to draft.",
            )
        any_paid = any((l.payment_status or "pending") != "pending" for l in run.lines)
        posted = (
            self.db.query(LedgerTransactionDB)
            .filter(LedgerTransactionDB.reference.like(f"PAYROLL-{run.period_label}%"))
            .first()
        )
        if any_paid or posted or run.paid_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} already has payments or ledger entries, so it cannot be reverted to draft.",
            )

        # Finalizing opened the run's statutory obligations as estimates from the run's totals. Drop the untouched
        # ones so the next finalize recomputes them; a paid one means money moved, so the run stays as it is.
        released = release_run_obligations(self.db, run)
        if released["blocked"]:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} already has a statutory payment recorded, so it cannot be reverted to draft.",
            )

        previous_status = run.status
        run.status = "draft"
        run.submitted_at = run.submitted_by = None
        run.approved_at = run.approved_by = None
        run.finalized_at = run.finalized_by = None
        for adj in (run.adjustments or []):
            adj.status = "DRAFT"
            adj.updated_at = datetime.utcnow()
        self.db.commit()
        self.db.refresh(run)
        self._log_audit(
            action="payroll.run.reverted_to_draft",
            target_type="payroll_run",
            target_id=str(run.id),
            actor_email=user_email,
            details={"period_label": run.period_label, "from_status": previous_status, "reason": reason.strip(),
                     "statutory_obligations_removed": released["released"], "statutory_obligations_kept": released["kept"]},
        )
        return self._format_run_detail(run)

    def export_run_csv(self, run_id: int) -> str:
        """Exports payroll run recipient payments and adjustments as a net payment CSV."""
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Employee ID",
            "Employee Name",
            "Department",
            "Base INT",
            "Base EXT",
            "Commissions",
            "Bonuses",
            "Other Additions",
            "Final INT",
            "Final EXT",
            "Final Payment",
            "Payment Status",
            "Payment Reference",
            "Salary Basis",
            "Insured Base EGP",
            "Employee SI EGP",
            "Employer SI EGP",
            "Total SI EGP",
            "Employee Tax EGP",
            "Employee SI USD Eq",
            "Employee Tax USD Eq",
            "FX Rate",
            "Tax Method",
            "Tax Rate",
        ])

        emp_ids = sorted(list(set([l.employee_id for l in run.lines] + [a.employee_id for a in (run.adjustments or [])])))
        for eid in emp_ids:
            emp_lines = [l for l in run.lines if l.employee_id == eid]
            emp_adjs = [a for a in (run.adjustments or []) if a.employee_id == eid]
            name = emp_lines[0].employee_name if emp_lines else f"Emp #{eid}"
            dept = emp_lines[0].department if emp_lines else "General"

            # A line that pays an adjustment is counted below under Commissions / Bonuses, not as base pay
            matched = match_adjustments(emp_lines, emp_adjs)
            base_int = sum(l.net_pay for l in emp_lines if l.compensation_type != "external_usd" and l.id not in matched)
            base_ext = sum(l.net_pay for l in emp_lines if l.compensation_type == "external_usd")

            comm_int = sum(a.amount for a in emp_adjs if a.type == "COMMISSION" and a.payment_source == "INT")
            comm_ext = sum(a.amount for a in emp_adjs if a.type == "COMMISSION" and a.payment_source == "EXT")
            bon_int = sum(a.amount for a in emp_adjs if a.type == "BONUS" and a.payment_source == "INT")
            bon_ext = sum(a.amount for a in emp_adjs if a.type == "BONUS" and a.payment_source == "EXT")
            other_additions = sum(a.amount for a in emp_adjs if a.type not in ["COMMISSION", "BONUS"])

            final_int = round(base_int + comm_int + bon_int, 2)
            final_ext = round(base_ext + comm_ext + bon_ext, 2)
            final_payment = round(final_int + final_ext + other_additions, 2)

            st = emp_lines[0].payment_status if emp_lines else "pending"
            ref = emp_lines[0].linked_payment_id if emp_lines else ""

            int_line = next((l for l in emp_lines if l.compensation_type != "external_usd" and not getattr(l, "is_adjustment", False)), None)
            sal_basis = int_line.salary_basis_snapshot if (int_line and int_line.salary_basis_snapshot) else ("NET" if int_line else "")
            ins_base_egp = f"{(int_line.insured_base_egp_snapshot or 0.0):.2f}" if (int_line and int_line.insured_base_egp_snapshot) else "0.00"
            emp_si_egp = f"{(int_line.employee_social_insurance_egp or 0.0):.2f}" if (int_line and int_line.employee_social_insurance_egp) else "0.00"
            org_si_egp = f"{(int_line.employer_social_insurance_egp or 0.0):.2f}" if (int_line and int_line.employer_social_insurance_egp) else "0.00"
            tot_si_egp = f"{(int_line.total_social_insurance_egp or 0.0):.2f}" if (int_line and int_line.total_social_insurance_egp) else "0.00"
            emp_tax_egp = f"{(int_line.employee_tax_egp or 0.0):.2f}" if (int_line and int_line.employee_tax_egp) else "0.00"
            emp_si_usd = f"{(int_line.employee_social_insurance_usd_equivalent or 0.0):.2f}" if (int_line and int_line.employee_social_insurance_usd_equivalent) else "0.00"
            emp_tax_usd = f"{(int_line.employee_tax_usd_equivalent or 0.0):.2f}" if (int_line and int_line.employee_tax_usd_equivalent) else "0.00"
            fx_rate = f"{(int_line.fx_rate_snapshot or run.fx_rate_value or 0.0):.4f}" if int_line else f"{(run.fx_rate_value or 0.0):.4f}"
            tax_method_csv = (int_line.tax_method_snapshot or "progressive") if int_line else ""
            tax_rate_csv = f"{int_line.tax_rate_snapshot:.4f}" if (int_line and int_line.tax_rate_snapshot is not None) else ""

            writer.writerow([sanitize_csv_cell(v) for v in [
                eid,
                name,
                dept,
                f"{base_int:.2f}",
                f"{base_ext:.2f}",
                f"{(comm_int + comm_ext):.2f}",
                f"{(bon_int + bon_ext):.2f}",
                f"{other_additions:.2f}",
                f"{final_int:.2f}",
                f"{final_ext:.2f}",
                f"{final_payment:.2f}",
                st,
                ref or "",
                sal_basis,
                ins_base_egp,
                emp_si_egp,
                org_si_egp,
                tot_si_egp,
                emp_tax_egp,
                emp_si_usd,
                emp_tax_usd,
                fx_rate,
                tax_method_csv,
                tax_rate_csv,
            ]])

        return output.getvalue()

    def execute_payment(
        self,
        run_id: int,
        user_email: Optional[str] = None,
        bank_account_id: Optional[int] = None,
        retry_failed_only: bool = False,
        simulate_partial_failure_ids: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """
        Executes net salary funding and disbursements.
        Supports partial failure recovery without rerunning already-successful lines.
        """
        self._require_actor(user_email, "pay")
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status not in ["finalized", "partially_paid"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only finalized or partially paid payroll runs can be funded. Current status: '{run.status}'."
            )

        self._adopt_settings_for_unset_legs(run)
        if bank_account_id and bank_account_id != run.external_funding_account_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "funding_accounts_come_from_settings", "message": "The paying account cannot be changed at payment; set it in Payroll settings."},
            )
        self._require_funding_accounts(run)

        lines = self.db.query(PayrollLineDB).filter(PayrollLineDB.payroll_run_id == run_id).order_by(PayrollLineDB.employee_id, PayrollLineDB.id).all()
        now = datetime.utcnow()

        for line in lines:
            if retry_failed_only:
                if line.payment_status != "failed":
                    continue
            else:
                if line.payment_status == "paid":
                    continue

            # Check simulated failure
            if simulate_partial_failure_ids and (line.id in simulate_partial_failure_ids or line.employee_id in simulate_partial_failure_ids):
                line.payment_status = "failed"
                line.failure_reason = "Payment Gateway Reject: Account Routing Failure"
            else:
                self._stamp_bank_details(line)
                line.payment_status = "paid"
                line.paid_at = now
                line.failure_reason = None

        run.exceptions_json = json.dumps(self._open_exceptions(run))
        self.db.flush()

        # Check aggregate state
        remaining_failed = any(l.payment_status == "failed" for l in lines)
        remaining_pending = any(l.payment_status == "pending" for l in lines)

        if remaining_failed:
            run.status = "partially_paid"
            run.paid_by = user_email
        elif not remaining_pending:
            run.status = "paid"
            run.paid_at = now
            run.paid_by = user_email

        # D-025: marking a run paid moves net pay at once. The ledger rows and balances are posted in the
        # same transaction; a refusal (missing funding account, currency mismatch) leaves the run unpaid.
        if run.status == "paid" and not run.journal_transaction_id:
            try:
                self._post_run_ledger(run, user_email)
            except HTTPException:
                self.db.rollback()
                raise

        self.db.commit()
        self.db.refresh(run)
        return self._format_run_detail(run)

    def _post_run_ledger(self, run: PayrollRunDB, user_email: Optional[str] = None) -> List[LedgerTransactionDB]:
        """
        Post the run's net pay to the ledger (D-025): net pay only, one row per funding leg.

        Rows are source="payroll" (not editable or deletable as hand entries), use the payment type
        that fits the funding account kind (cash account: Cash payment; bank: Outgoing transfer), and
        balances come from recalculate_account_running_balances. Refused with a clear message when a
        leg has no funding account or when the leg currency differs from its account's currency.
        Flushes but does not commit; the caller owns the transaction.
        """
        from finance.repositories.ledger_repository import LedgerRepository

        run_currency = (run.currency or "USD").upper()
        lines = self.db.query(PayrollLineDB).filter(PayrollLineDB.payroll_run_id == run.id).order_by(PayrollLineDB.employee_id, PayrollLineDB.id).all()
        matched = match_adjustments(lines, run.adjustments or [])
        ext_net = round(sum(float(l.net_pay or 0.0) for l in lines if is_external(l, matched)), 2)
        int_net = round(sum(float(l.net_pay or 0.0) for l in lines if not is_external(l, matched)), 2)

        legs = []  # (suffix, label, amount, account_id, counterparty)
        if ext_net > 0:
            legs.append(("-EXT", "External Bank Wire", ext_net, run.external_funding_account_id,
                         f"Voyance Staff Payroll - External USD ({run.headcount} employees)"))
        if int_net > 0:
            legs.append(("-INT", "Internal Cash/Commissions", int_net, run.internal_funding_account_id,
                         f"Voyance Staff Payroll - Internal Cash ({run.headcount} employees)"))
        if not legs:
            legs.append(("", "", round(float(run.total_net or 0.0), 2), run.external_funding_account_id,
                         f"Voyance Staff Payroll ({run.headcount} employees)"))

        # Validate every leg before writing anything
        resolved = []
        for suffix, label, amount, account_id, counterparty in legs:
            if not account_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "code": "funding_account_required",
                        "message": f"Payroll run #{run.id} has no funding account for the {label or 'net pay'} leg. Set the funding account before posting.",
                    },
                )
            account = self.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == account_id).first()
            if not account:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={"code": "funding_account_required", "message": f"Funding account #{account_id} was not found."},
                )
            if (account.currency or "").upper() != run_currency:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "code": "currency_mismatch",
                        "message": f"Payroll run currency ({run_currency}) differs from the funding account '{account.account_name}' currency ({account.currency}). Use a {run_currency} funding account.",
                    },
                )
            resolved.append((suffix, label, amount, account, counterparty))

        cat = (
            self.db.query(TransactionCategoryDB)
            .filter(TransactionCategoryDB.name.ilike("%salaries%"))
            .first()
        )
        date_str = run.paid_at.strftime("%Y-%m-%d") if run.paid_at else datetime.utcnow().strftime("%Y-%m-%d")
        # A historical period is entered after the fact: the money moved on the run's payment date, not today.
        if payroll_eligibility.is_historical_period(run.period_end) and payroll_eligibility.parse_date(run.payment_date):
            date_str = payroll_eligibility.parse_date(run.payment_date).isoformat()

        created_txs = []
        for suffix, label, amount, account, counterparty in resolved:
            pt_code = "CASH" if (account.account_type or "bank").lower() == "cash" else "OUTBOUND_TRANS"
            pt = self.db.query(PaymentTypeDB).filter(PaymentTypeDB.code == pt_code).first()
            tx = LedgerTransactionDB(
                account_id=account.id,
                date=date_str,
                amount=amount,
                direction="out",
                currency=account.currency,
                category_id=cat.id if cat else None,
                payment_type_id=pt.id if pt else None,
                reference=f"PAYROLL-{run.period_label}{suffix}",
                description=f"Payroll Net Disbursement{f' ({label})' if label else ''} for {run.period_label} (Net: {amount:,.2f} {account.currency})",
                entry_type="money_out",
                counterparty=counterparty,
                source="payroll",
                running_balance=0.0,
                created_at=datetime.utcnow(),
                created_by=user_email or "system",
            )
            self.db.add(tx)
            created_txs.append(tx)

        self.db.flush()
        ledger_repo = LedgerRepository(self.db)
        for account_id in sorted({tx.account_id for tx in created_txs}):
            ledger_repo.recalculate_account_running_balances(account_id, commit=False)

        run.journal_transaction_id = created_txs[0].id
        return created_txs

    def post_journal(self, run_id: int, user_email: Optional[str] = None) -> Dict[str, Any]:
        """
        Generates and links balanced General Ledger transactions for actual net payroll disbursements.
        Never generates deduction, tax, employer-cost, or liability journal lines (D-025): employer tax
        and social insurance are paid separately as statutory obligations.
        """
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.id == run_id).first()
        if not run:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{run_id} not found")

        if run.status not in ["finalized", "paid", "partially_paid"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Payroll run #{run_id} must be finalized or paid before journal posting."
            )
        if not run.journal_transaction_id:
            self._adopt_settings_for_unset_legs(run)
            self._require_funding_accounts(run)

        if run.journal_transaction_id:
            tx = self.db.query(LedgerTransactionDB).filter(LedgerTransactionDB.id == run.journal_transaction_id).first()
            if tx:
                refs = [f"PAYROLL-{run.period_label}", f"PAYROLL-{run.period_label}-EXT", f"PAYROLL-{run.period_label}-INT"]
                posted = (
                    self.db.query(LedgerTransactionDB)
                    .filter(LedgerTransactionDB.reference.in_(refs), LedgerTransactionDB.source.in_(["payroll", "manual"]))
                    .all()
                )
                return {
                    "success": True,
                    "journal_transaction_id": tx.id,
                    "reference": tx.reference,
                    "amount": sum(t.amount for t in posted) if posted else tx.amount,
                    "date": tx.date,
                    "is_already_posted": True,
                }

        try:
            created_txs = self._post_run_ledger(run, user_email)
            self.db.commit()
        except HTTPException:
            self.db.rollback()
            raise

        primary_tx = created_txs[0]
        return {
            "success": True,
            "journal_transaction_id": primary_tx.id,
            "reference": primary_tx.reference,
            "amount": sum(tx.amount for tx in created_txs),
            "date": primary_tx.date,
            "is_already_posted": False,
        }

    def get_my_payslips(self, user_email: str) -> List[Dict[str, Any]]:
        """Returns personal payment details / receipts for the authenticated employee."""
        emp = self.db.query(EmployeeDB).filter(EmployeeDB.email.ilike(user_email)).first()
        if not emp:
            return []

        lines = (
            self.db.query(PayrollLineDB)
            .join(PayrollRunDB)
            .filter(PayrollLineDB.employee_id == emp.id)
            .filter(PayrollRunDB.status.in_(["finalized", "paid"]))
            .order_by(desc(PayrollRunDB.id))
            .all()
        )

        return [
            {
                "id": l.id,
                "payroll_run_id": l.payroll_run_id,
                "period_label": l.payroll_run.period_label,
                "period_start": l.payroll_run.period_start,
                "period_end": l.payroll_run.period_end,
                "employee_id": emp.id,
                "employee_name": emp.name,
                "department": emp.dept or "General",
                "net_pay": l.net_pay,
                "amount": l.net_pay,
                "currency": l.payroll_run.currency or "USD",
                "status": l.payment_status or "paid",
                "paid_date": payroll_eligibility.paid_on(l.payroll_run.payment_date, l.paid_at) or l.payroll_run.period_end,
                "bank_name": l.bank_name,
                "bank_account_masked": l.bank_account_masked,
                "compensation_type": l.compensation_type,
            }
            for l in lines
        ]

    def get_employee_payslip(self, run_id: int, employee_id: int) -> Dict[str, Any]:
        """Itemized payment receipt for a specific employee on a run."""
        line = (
            self.db.query(PayrollLineDB)
            .filter(PayrollLineDB.payroll_run_id == run_id)
            .filter(PayrollLineDB.employee_id == employee_id)
            .first()
        )
        if not line:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment record not found")

        emp = line.employee
        return {
            "id": line.id,
            "payroll_run_id": run_id,
            "period_label": line.payroll_run.period_label,
            "period_start": line.payroll_run.period_start,
            "period_end": line.payroll_run.period_end,
            "employee_id": emp.id if emp else employee_id,
            "employee_name": line.employee_name or (emp.name if emp else "Employee"),
            "department": line.department or (emp.dept if emp else "General"),
            "base_salary": line.base_salary or line.net_pay,
            "deductions_total": line.deductions_total or 0.0,
            "employer_cost_extra": line.employer_cost_extra or 0.0,
            "deductions_label": "Social Insurance (Internal Estimate)" if (line.deductions_total and line.deductions_total > 0) else None,
            "net_pay": line.net_pay,
            "amount": line.net_pay,
            "currency": line.payroll_run.currency or "USD",
            "status": line.payment_status,
            "paid_date": payroll_eligibility.paid_on(line.payroll_run.payment_date, line.paid_at),
            "bank_name": line.bank_name,
            "bank_account_masked": line.bank_account_masked,
            "compensation_type": line.compensation_type,
            "salary_basis_snapshot": line.salary_basis_snapshot,
            "configured_internal_salary_usd_snapshot": line.configured_internal_salary_usd_snapshot,
            "insured_base_egp_snapshot": line.insured_base_egp_snapshot,
            "fx_rate_snapshot": line.fx_rate_snapshot or line.payroll_run.fx_rate_value,
            "base_gross_egp": line.base_gross_egp,
            "variable_gross_egp": line.variable_gross_egp,
            "employee_social_insurance_egp": line.employee_social_insurance_egp,
            "employer_social_insurance_egp": line.employer_social_insurance_egp,
            "total_social_insurance_egp": line.total_social_insurance_egp,
            "employee_tax_egp": line.employee_tax_egp,
            "employee_social_insurance_usd_equivalent": line.employee_social_insurance_usd_equivalent,
            "employee_tax_usd_equivalent": line.employee_tax_usd_equivalent,
            "final_internal_net_egp": line.final_internal_net_egp,
            "final_internal_payment_usd": line.final_internal_payment_usd,
        }

    # -------------------------------------------------------------------------
    # Internal Formatting Helpers (Canonical Net-Payment Only)
    # -------------------------------------------------------------------------
    def _format_run_summary(self, run: PayrollRunDB) -> Dict[str, Any]:
        exceptions = json.loads(run.exceptions_json or "[]")
        has_blocking = any(e.get("severity") == "blocking" and not e.get("is_resolved") for e in exceptions)
        # Until finalize a run follows Payroll Settings; after that it shows the frozen accounts.
        ext_acc, int_acc = run.external_funding_account, run.internal_funding_account
        if run.status in ("draft", "submitted", "approved"):
            s_ext, s_int = self._settings_funding_accounts()
            ext_acc, int_acc = s_ext or ext_acc, s_int or int_acc
        bank_name = ext_acc.account_name if ext_acc else None
        ext_bank_name = ext_acc.account_name if ext_acc else None
        int_bank_name = int_acc.account_name if int_acc else None

        return {
            "id": run.id,
            "period_label": run.period_label,
            "period_start": run.period_start,
            "period_end": run.period_end,
            "payment_date": run.payment_date or run.period_end,
            "status": run.status,
            "fx_rate_source": run.fx_rate_source or "first_of_month",
            "fx_rate_value": run.fx_rate_value,
            "total_gross": run.total_gross if run.total_gross is not None else run.total_net,
            "total_deductions": run.total_deductions or 0.0,
            "total_net": run.total_net,
            "total_employer_cost": run.total_employer_cost if run.total_employer_cost is not None else run.total_net,
            "total_employee_tax_egp": run.total_employee_tax_egp or 0.0,
            "total_flat_tax_egp": run.total_flat_tax_egp or 0.0,
            "total_social_insurance_egp": run.total_social_insurance_egp or 0.0,
            "total_payment_amount": run.total_net,
            "headcount": run.headcount,
            "recipient_count": run.headcount,
            "currency": run.currency or "USD",
            "bank_account_id": ext_acc.id if ext_acc else None,
            "bank_account_name": bank_name,
            "external_funding_account_id": ext_acc.id if ext_acc else None,
            "external_funding_account_name": ext_bank_name,
            "internal_funding_account_id": int_acc.id if int_acc else None,
            "internal_funding_account_name": int_bank_name,
            "preview_id": run.preview_id,
            "preview_version": run.preview_version,
            "source_version": run.source_version,
            "created_at": run.created_at,
            "created_by": run.created_by,
            "submitted_at": run.submitted_at,
            "submitted_by": run.submitted_by,
            "approved_at": run.approved_at,
            "approved_by": run.approved_by,
            "voucher_number": run.voucher_number,
            "finalized_at": run.finalized_at,
            "finalized_by": run.finalized_by,
            "paid_at": run.paid_at,
            "paid_by": run.paid_by,
            "journal_transaction_id": run.journal_transaction_id,
            "has_blocking_exceptions": has_blocking,
            "tax_settings_version_id": run.tax_settings_version_id,
        }

    # A line's bank details follow the employee record until that line is paid: HR often adds them after the
    # run was prepared, and an approved or finalized run cannot be re-checked.
    @staticmethod
    def _stamp_bank_details(line: PayrollLineDB) -> None:
        bank_name, iban, masked = _bank_snapshot(line.employee)
        if iban:
            line.bank_name = bank_name or "Unassigned"
            line.bank_account_masked = masked or "Not Provided"

    def _open_exceptions(self, run: PayrollRunDB) -> List[Dict[str, Any]]:
        """The run's stored issues, minus missing-bank warnings HR has since resolved (a paid run keeps its record)."""
        exceptions = json.loads(run.exceptions_json or "[]")
        if run.status == "paid":
            return exceptions
        on_file = {l.employee_id for l in run.lines if _bank_snapshot(l.employee)[1]}
        return [e for e in exceptions
                if not (e.get("code") == "MISSING_BANK_DETAILS" and e.get("employee_id") in on_file)]

    def _format_line_dict(self, l: PayrollLineDB) -> Dict[str, Any]:
        return {
            "id": l.id,
            "payroll_run_id": l.payroll_run_id,
            "employee_id": l.employee_id,
            "employee_name": l.employee_name,
            "department": l.department,
            "compensation_type": l.compensation_type or "internal_usd_cash",
            "base_salary": l.base_salary if l.base_salary is not None else (l.net_pay or 0.0),
            "deductions_total": l.deductions_total or 0.0,
            "employer_cost_extra": l.employer_cost_extra or 0.0,
            "is_insurable": bool(l.is_insurable),
            "insured_base_snapshot": l.insured_base_snapshot or 0.0,
            "employee_rate_snapshot": l.employee_rate_snapshot or 0.0,
            "employer_rate_snapshot": l.employer_rate_snapshot or 0.0,
            "salary_basis_snapshot": l.salary_basis_snapshot,
            "configured_internal_salary_usd_snapshot": l.configured_internal_salary_usd_snapshot,
            "insured_base_egp_snapshot": l.insured_base_egp_snapshot,
            "fx_rate_snapshot": l.fx_rate_snapshot,
            "base_gross_egp": l.base_gross_egp,
            "variable_gross_egp": l.variable_gross_egp,
            "employee_social_insurance_egp": l.employee_social_insurance_egp,
            "employer_social_insurance_egp": l.employer_social_insurance_egp,
            "total_social_insurance_egp": l.total_social_insurance_egp,
            "employee_tax_egp": l.employee_tax_egp,
            "employee_social_insurance_usd_equivalent": l.employee_social_insurance_usd_equivalent,
            "employee_tax_usd_equivalent": l.employee_tax_usd_equivalent,
            "final_internal_net_egp": l.final_internal_net_egp,
            "final_internal_payment_usd": l.final_internal_payment_usd,
            "taxable_gross_egp": l.taxable_gross_egp or 0.0,
            "tax_employee_si_egp": l.tax_employee_si_egp or 0.0,
            "annual_taxed_salary_egp": l.annual_taxed_salary_egp or 0.0,
            "annual_tax_egp": l.annual_tax_egp or 0.0,
            "tax_settings_version_id": l.tax_settings_version_id,
            "tax_method_snapshot": l.tax_method_snapshot,
            "tax_rate_snapshot": l.tax_rate_snapshot,
            "net_pay": l.net_pay or 0.0,
            "amount": l.net_pay or 0.0,
            "currency": l.payroll_run.currency if l.payroll_run else "USD",
            "bank_name": l.bank_name,
            "bank_account_masked": l.bank_account_masked,
            "payment_status": l.payment_status or "pending",
            "failure_reason": l.failure_reason,
            "snapshot_notes": l.snapshot_notes,
            "created_at": l.created_at,
            "paid_at": l.paid_at,
            "linked_payment_id": l.linked_payment_id,
        }

    def _format_run_detail(self, run: PayrollRunDB) -> Dict[str, Any]:
        summary = self._format_run_summary(run)
        summary["exceptions"] = self._open_exceptions(run)
        try:
            var = json.loads(run.variance_summary_json or "{}")
        except Exception:
            var = {}
        summary["historical_period"] = bool(var.pop("historical_period", False))
        summary["skipped_employees"] = var.pop("skipped_employees", [])
        summary["variance_summary"] = var
        summary["lines"] = [self._format_line_dict(l) for l in run.lines]
        for line, row in zip(run.lines, summary["lines"]):
            bank_name, iban, masked = _bank_snapshot(line.employee)
            if iban and line.payment_status != "paid":
                row["bank_name"] = bank_name or "Unassigned"
                row["bank_account_masked"] = masked or "Not Provided"
        summary["payment_line_count"] = len(run.lines)

        matched = match_adjustments(run.lines, run.adjustments or [])
        for line, row in zip(run.lines, summary["lines"]):
            row["payment_source"] = "EXT" if is_external(line, matched) else "INT"

        adjs = [
            {
                "id": a.id,
                "employee_id": a.employee_id,
                "preview_id": a.preview_id,
                "payroll_run_id": a.payroll_run_id,
                "type": a.type,
                "direction": a.direction,
                "amount": a.amount,
                "currency": a.currency,
                "payment_source": a.payment_source,
                "effective_period": a.effective_period,
                "description": a.description,
                "external_reference": a.external_reference,
                "origin": a.origin,
                "status": a.status,
                "created_by": a.created_by,
                "created_at": a.created_at,
                "updated_at": a.updated_at,
            }
            for a in (run.adjustments or [])
        ]
        total_comm = round(sum(a["amount"] for a in adjs if a["type"] == "COMMISSION"), 2)
        total_bon = round(sum(a["amount"] for a in adjs if a["type"] == "BONUS"), 2)
        summary["adjustments"] = adjs
        summary["total_commissions"] = total_comm
        summary["total_bonuses"] = total_bon
        summary["total_additions"] = round(total_comm + total_bon, 2)
        return summary
