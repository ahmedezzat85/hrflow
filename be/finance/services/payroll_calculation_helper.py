"""
be/finance/services/payroll_calculation_helper.py
Pure statutory and net/gross calculation helper for Egyptian Social Insurance, Income Tax, and Internal USD Cash.
Handles decimal-safe monetary arithmetic with explicit ROUND_HALF_UP rounding policies.
"""
from decimal import Decimal, ROUND_HALF_UP
import json
from typing import Dict, Any, Optional, List, Tuple


def quantize_money(val: Decimal) -> Decimal:
    """Rounds an EGP or USD amount to two decimal places using standard ROUND_HALF_UP."""
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def quantize_integer_currency(val: Decimal) -> Decimal:
    """Rounds a currency amount to whole integer units using standard ROUND_HALF_UP."""
    return val.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


# Owner-approved default tax brackets and limit template
DEFAULT_TAX_LIMIT_P = 20000.0

DEFAULT_TAX_BRACKETS: List[Dict[str, Any]] = [
    {"upper_bound": 40000.0, "rate": 0.0, "base": None, "fixed": 0.0},
    {"upper_bound": 55000.0, "rate": 0.10, "base": 40000.0, "fixed": 0.0},
    {"upper_bound": 70000.0, "rate": 0.15, "base": 55000.0, "fixed": 1500.0},
    {"upper_bound": 200000.0, "rate": 0.20, "base": 70000.0, "fixed": 3750.0},
    {"upper_bound": 400000.0, "rate": 0.225, "base": 200000.0, "fixed": 31750.0},
    {"upper_bound": 600000.0, "rate": 0.25, "base": 400000.0, "fixed": 76750.0},
    {"upper_bound": 700000.0, "rate": 0.25, "base": 400000.0, "fixed": 79750.0},
    {"upper_bound": 800000.0, "rate": 0.25, "base": 400000.0, "fixed": 82000.0},
    {"upper_bound": 900000.0, "rate": 0.25, "base": 400000.0, "fixed": 85000.0},
    {"upper_bound": 1200000.0, "rate": 0.25, "base": 400000.0, "fixed": 90000.0},
    {"upper_bound": None, "rate": 0.275, "base": 1200000.0, "fixed": 300000.0},
]


class PayrollCalculationException(Exception):
    def __init__(self, code: str, title: str, description: str, severity: str = "blocking", correction_path: Optional[str] = None):
        super().__init__(description)
        self.code = code
        self.title = title
        self.description = description
        self.severity = severity
        self.correction_path = correction_path

    def to_dict(self, exc_id: str, employee_id: int, employee_name: str) -> Dict[str, Any]:
        return {
            "id": exc_id,
            "employee_id": employee_id,
            "employee_name": employee_name,
            "severity": self.severity,
            "code": self.code,
            "title": self.title,
            "description": self.description,
            "correction_path": self.correction_path or f"/admin?section=employees&employee_id={employee_id}",
            "is_resolved": False,
        }


def calculate_annual_income_tax(
    annual_taxed_salary: Decimal,
    brackets: List[Dict[str, Any]],
) -> Decimal:
    """
    Computes annual income tax from annual taxed salary in EGP using verbatim bracket formula.
    Annual tax is maintained as an unrounded Decimal intermediate.
    """
    if annual_taxed_salary <= Decimal("0"):
        return Decimal("0")

    for b in brackets:
        upper = b.get("upper_bound")
        if upper is not None and annual_taxed_salary <= Decimal(str(upper)):
            rate = Decimal(str(b.get("rate") or 0))
            base = Decimal(str(b.get("base") or 0)) if b.get("base") is not None else Decimal("0")
            fixed = Decimal(str(b.get("fixed") or 0))
            return (annual_taxed_salary - base) * rate + fixed

    # Above top bracket
    top_b = brackets[-1]
    rate = Decimal(str(top_b.get("rate") or 0))
    base = Decimal(str(top_b.get("base") or 0)) if top_b.get("base") is not None else Decimal("0")
    fixed = Decimal(str(top_b.get("fixed") or 0))
    return (annual_taxed_salary - base) * rate + fixed


def solve_recurring_gross_for_net(
    target_net_egp: Decimal,
    employee_si_egp: Decimal,
    tax_limit_p_egp: Decimal,
    brackets: List[Dict[str, Any]],
) -> Decimal:
    """
    Solves the recurring gross in EGP that produces target_net_egp after employee SI and tax.
    Rule: Solve each tax bracket in ascending order, accept the first solution whose annual-taxed
    salary lies inside that bracket, and therefore choose the lowest valid gross.
    Validates that candidate Y belongs to the producing bracket, applies forward tax calculation
    as a self-check, and asserts resulting net is within 0.01 EGP of target net.
    """
    N = target_net_egp
    S = employee_si_egp
    L = tax_limit_p_egp

    if N <= Decimal("0"):
        return Decimal("0.00")

    candidate_gross: Optional[Decimal] = None
    prev_upper = Decimal("-Infinity")

    for i, b in enumerate(brackets):
        r = Decimal(str(b.get("rate") or 0))
        base = Decimal(str(b.get("base") or 0)) if b.get("base") is not None else Decimal("0")
        F = Decimal(str(b.get("fixed") or 0))
        upper_val = b.get("upper_bound")
        upper = Decimal(str(upper_val)) if upper_val is not None else None

        one_minus_r = Decimal("1") - r
        if one_minus_r == Decimal("0"):
            continue

        # Derived: Y = (12*N - L - r*b + F) / (1 - r)
        Y = (Decimal("12") * N - L - r * base + F) / one_minus_r

        # Validation: does Y belong to this bracket?
        in_bracket = False
        if i == 0:
            if upper is not None and Y <= upper:
                in_bracket = True
        else:
            if Y > prev_upper:
                if upper is None or Y <= upper:
                    in_bracket = True

        if in_bracket:
            # Candidate gross in EGP
            G = quantize_money((Y + L) / Decimal("12") + S)
            # Self-check: forward tax
            Y_check = (G - S) * Decimal("12") - L
            ann_tax = calculate_annual_income_tax(Y_check, brackets)
            monthly_tax = quantize_money(ann_tax / Decimal("12"))
            fwd_net = G - S - monthly_tax
            if abs(fwd_net - N) <= Decimal("0.01"):
                candidate_gross = G
                break

        if upper is not None:
            prev_upper = upper

    if candidate_gross is None:
        # Fallback check across all brackets in ascending order
        for b in brackets:
            r = Decimal(str(b.get("rate") or 0))
            base = Decimal(str(b.get("base") or 0)) if b.get("base") is not None else Decimal("0")
            F = Decimal(str(b.get("fixed") or 0))
            one_minus_r = Decimal("1") - r
            if one_minus_r == Decimal("0"):
                continue
            Y = (Decimal("12") * N - L - r * base + F) / one_minus_r
            G = quantize_money((Y + L) / Decimal("12") + S)
            Y_check = (G - S) * Decimal("12") - L
            ann_tax = calculate_annual_income_tax(Y_check, brackets)
            monthly_tax = quantize_money(ann_tax / Decimal("12"))
            fwd_net = G - S - monthly_tax
            if abs(fwd_net - N) <= Decimal("0.01"):
                candidate_gross = G
                break

    if candidate_gross is None:
        raise PayrollCalculationException(
            code="TAX_NET_SOLVER_ERROR",
            title="Tax Net Solver Error",
            description=f"Could not solve recurring gross for target net {N:,.2f} EGP with employee SI {S:,.2f} EGP.",
            severity="blocking",
        )

    return candidate_gross


def validate_and_calculate_internal_statutory(
    employee_id: int,
    employee_name: str,
    internal_usd_amount: float,
    salary_basis: str,
    locked_fx_rate: float,
    insured_flag: bool,
    insured_base: Optional[float],
    insured_currency: Optional[str],
    employee_rate: float,
    employer_rate: float,
    bonus_usd: float = 0.0,
    commission_usd: float = 0.0,
    tax_settings: Optional[Dict[str, Any]] = None,
    tax_method: str = "progressive",
    flat_rate: Optional[float] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Validates and calculates statutory Social Insurance, Income Tax, and Net/Gross figures for an internal USD employee line.
    tax_method "flat": tax = flat_rate x taxable gross (recurring gross + bonus + commission), no personal
    exemption and no brackets, so tax settings are not needed. Default "progressive" is unchanged.
    Returns:
        (calculation_result_dict, exceptions_list)
    """
    exceptions: List[Dict[str, Any]] = []

    dec_internal_usd = Decimal(str(round(float(internal_usd_amount or 0.0), 2)))
    dec_bonus_usd = Decimal(str(round(float(bonus_usd or 0.0), 2)))
    dec_commission_usd = Decimal(str(round(float(commission_usd or 0.0), 2)))

    # Handle FX rate: a missing or non-positive rate blocks the line instead of defaulting to a guess
    if locked_fx_rate is None or float(locked_fx_rate) <= 0:
        dec_fx = Decimal("0")
        exceptions.append({
            "id": f"exc-fx-{employee_id}",
            "employee_id": employee_id,
            "employee_name": employee_name,
            "severity": "blocking",
            "code": "MISSING_FX_RATE",
            "title": "Missing FX Rate",
            "description": (
                f"No USD-EGP rate is available for {employee_name}'s payroll line. "
                "Enter the exchange rate on the run before calculating payroll."
            ),
            "correction_path": "/admin?section=finance-payroll",
            "is_resolved": False,
        })
    else:
        dec_fx = Decimal(str(float(locked_fx_rate)))

    dec_emp_rate = Decimal(str(float(employee_rate if employee_rate is not None else 0.11)))
    dec_org_rate = Decimal(str(float(employer_rate if employer_rate is not None else 0.18)))

    basis = (salary_basis or "NET").upper()
    if basis not in ("NET", "GROSS"):
        basis = "NET"

    has_recurring_internal = dec_internal_usd > Decimal("0.00")

    # Recurring internal salary in EGP
    recurring_internal_egp = quantize_money(dec_internal_usd * dec_fx)

    dec_insured_base_egp = Decimal("0.00")
    norm_currency = (insured_currency or "").upper()

    # Preflight and validation rules:
    if has_recurring_internal and insured_flag:
        # Rule 1: Missing or non-positive insured base or non-EGP currency (including legacy USD rows)
        if insured_base is None or float(insured_base) <= 0 or norm_currency != "EGP":
            if norm_currency == "USD":
                desc = (
                    f"{employee_name} has a legacy USD currency configuration for social insurance. "
                    "Update their insured base to EGP under Employee Profile > Social Insurance before running payroll."
                )
            else:
                desc = (
                    f"{employee_name} is configured for social insurance coverage but has no active EGP insured base configured. "
                    "Set their insured base under Employee Profile > Social Insurance before running payroll."
                )
            exceptions.append({
                "id": f"exc-ins-{employee_id}",
                "employee_id": employee_id,
                "employee_name": employee_name,
                "severity": "blocking",
                "code": "MISSING_INSURED_BASE",
                "title": "Missing Insured Base",
                "description": desc,
                "correction_path": f"/admin?section=employees&employee_id={employee_id}",
                "is_resolved": False,
            })
        else:
            dec_insured_base_egp = Decimal(str(round(float(insured_base), 2)))
            # Rule 2 (insured base <= recurring gross) runs after the recurring gross is known,
            # because social insurance is compared against gross, not net.

    # Social Insurance calculation in EGP
    if not has_recurring_internal or not insured_flag or norm_currency != "EGP" or dec_insured_base_egp <= Decimal("0.00"):
        emp_si_egp = Decimal("0.00")
        org_si_egp = Decimal("0.00")
        tot_si_egp = Decimal("0.00")
    else:
        emp_si_egp = quantize_money(dec_insured_base_egp * dec_emp_rate)
        org_si_egp = quantize_money(dec_insured_base_egp * dec_org_rate)
        tot_si_egp = quantize_money(emp_si_egp + org_si_egp)

    # Tax settings resolution and validation for internal line
    has_valid_tax_settings = False
    resolved_brackets = []
    is_flat = (tax_method or "progressive") == "flat"
    dec_flat_rate: Optional[Decimal] = None
    if is_flat:
        rate_ok = flat_rate is not None and 0 < float(flat_rate) <= 1
        if rate_ok and basis == "NET" and float(flat_rate) >= 1:
            rate_ok = False  # a NET target cannot be grossed up at a 100% rate
        if rate_ok:
            dec_flat_rate = Decimal(str(float(flat_rate)))
        elif has_recurring_internal:
            exceptions.append({
                "id": f"exc-flat-rate-{employee_id}",
                "employee_id": employee_id,
                "employee_name": employee_name,
                "severity": "blocking",
                "code": "INVALID_FLAT_TAX_RATE",
                "title": "Invalid Flat Tax Rate",
                "description": (
                    f"{employee_name} is set to a flat tax rate but the rate is missing or invalid. "
                    "Set a rate above 0% (and below 100% for NET salaries) under Employee Profile > Tax Method before running payroll."
                ),
                "correction_path": f"/admin?section=employees&employee_id={employee_id}",
                "is_resolved": False,
            })
    if has_recurring_internal and not is_flat:
        if tax_settings:
            if tax_settings.get("brackets"):
                resolved_brackets = tax_settings["brackets"]
            elif tax_settings.get("brackets_json"):
                bj = tax_settings["brackets_json"]
                resolved_brackets = json.loads(bj) if isinstance(bj, str) else bj

        if not resolved_brackets:
            exceptions.append({
                "id": f"exc-tax-{employee_id}",
                "employee_id": employee_id,
                "employee_name": employee_name,
                "severity": "blocking",
                "code": "MISSING_TAX_SETTINGS",
                "title": "Missing Tax Settings",
                "description": (
                    f"No effective income tax settings found for {employee_name}. "
                    "A system administrator must configure effective tax settings before running payroll."
                ),
                "correction_path": "/admin?section=payroll-settings",
                "is_resolved": False,
            })
        else:
            has_valid_tax_settings = True

    # Variable pay in EGP (bonus + commission)
    variable_gross_egp = quantize_money((dec_bonus_usd + dec_commission_usd) * dec_fx)

    # Determine recurring gross EGP
    flat_active = is_flat and has_recurring_internal and dec_flat_rate is not None
    if flat_active:
        if basis == "NET":
            recurring_gross_egp = quantize_money((recurring_internal_egp + emp_si_egp) / (Decimal("1") - dec_flat_rate))
        else:  # GROSS
            recurring_gross_egp = recurring_internal_egp
    elif has_recurring_internal and has_valid_tax_settings:
        tax_limit_p = Decimal(str(tax_settings.get("tax_limit_p_egp", DEFAULT_TAX_LIMIT_P)))
        brackets = resolved_brackets or DEFAULT_TAX_BRACKETS
        if basis == "NET":
            recurring_gross_egp = solve_recurring_gross_for_net(
                target_net_egp=recurring_internal_egp,
                employee_si_egp=emp_si_egp,
                tax_limit_p_egp=tax_limit_p,
                brackets=brackets,
            )
        else:  # GROSS
            recurring_gross_egp = recurring_internal_egp
    else:
        # Fallback if no recurring internal or missing tax settings
        recurring_gross_egp = recurring_internal_egp

    # Rule 2: Insured Base (EGP) <= Recurring Gross Salary (EGP).
    # Advisory only (warning): it is shown for review and never blocks the run.
    # Social insurance is based on gross, so a NET-basis salary is compared after gross-up.
    # Bonuses/commissions are deliberately excluded.
    if (
        has_recurring_internal and insured_flag and norm_currency == "EGP"
        and dec_insured_base_egp > recurring_gross_egp
    ):
        exceptions.append({
            "id": f"exc-ins-exceeds-{employee_id}",
            "employee_id": employee_id,
            "employee_name": employee_name,
            "severity": "warning",
            "code": "INSURED_BASE_EXCEEDS_SALARY",
            "title": "Insured Base Exceeds Gross Salary",
            "description": (
                f"{employee_name}'s insured base ({float(dec_insured_base_egp):,.2f} EGP) exceeds their recurring gross salary "
                f"({float(recurring_gross_egp):,.2f} EGP at locked FX rate {float(dec_fx):,.4f}). "
                "Adjust their insured base under Employee Profile > Social Insurance before running payroll."
            ),
            "correction_path": f"/admin?section=employees&employee_id={employee_id}",
            "is_resolved": False,
        })

    # Taxable gross = recurring gross + bonus + commission
    taxable_gross_egp =quantize_money(recurring_gross_egp + variable_gross_egp)

    # Annual taxed salary & Income Tax calculation
    if flat_active:
        emp_tax_egp = quantize_money(taxable_gross_egp * dec_flat_rate)
        annual_taxed_salary_egp = taxable_gross_egp * Decimal("12")
        annual_tax_egp = emp_tax_egp * Decimal("12")
    elif has_recurring_internal and has_valid_tax_settings:
        tax_limit_p = Decimal(str(tax_settings.get("tax_limit_p_egp", DEFAULT_TAX_LIMIT_P)))
        brackets = resolved_brackets or DEFAULT_TAX_BRACKETS
        annual_taxed_salary_egp = (taxable_gross_egp - emp_si_egp) * Decimal("12") - tax_limit_p
        annual_tax_egp = calculate_annual_income_tax(annual_taxed_salary_egp, brackets)
        emp_tax_egp = quantize_money(annual_tax_egp / Decimal("12"))
    else:
        annual_taxed_salary_egp = Decimal("0.00")
        annual_tax_egp = Decimal("0.00")
        emp_tax_egp = Decimal("0.00")

    # Base gross & net EGP
    base_gross_egp = recurring_gross_egp

    # Final internal net in EGP = taxable gross - employee SI - employee tax
    final_internal_net_egp = quantize_money(taxable_gross_egp - emp_si_egp - emp_tax_egp)

    # Final internal payment in USD: whole integer amount under ROUND_HALF_UP
    if dec_fx > Decimal("0.00"):
        final_internal_payment_usd = quantize_integer_currency(final_internal_net_egp / dec_fx)
        emp_si_usd_eq = quantize_money(emp_si_egp / dec_fx)
        org_si_usd_eq = quantize_money(org_si_egp / dec_fx)
        tot_si_usd_eq = quantize_money(tot_si_egp / dec_fx)
        emp_tax_usd_eq = quantize_money(emp_tax_egp / dec_fx)
    else:
        final_internal_payment_usd = Decimal("0")
        emp_si_usd_eq = Decimal("0.00")
        org_si_usd_eq = Decimal("0.00")
        tot_si_usd_eq = Decimal("0.00")
        emp_tax_usd_eq = Decimal("0.00")

    # Net pay in USD: whole-dollar final payment
    net_pay_usd = float(final_internal_payment_usd)

    # USD deductions and employer cost fields:
    # In GROSS mode: deductions = employee SI + employee tax (converted to USD)
    # In NET mode: deductions = 0.0 (net is protected); employer covers employer SI + employee SI + employee tax
    if basis == "GROSS":
        deductions_usd = float(quantize_money(emp_si_usd_eq + emp_tax_usd_eq))
        employer_extra_usd = float(org_si_usd_eq)
    else:  # NET
        deductions_usd = 0.0
        employer_extra_usd = float(quantize_money(org_si_usd_eq + emp_si_usd_eq + emp_tax_usd_eq))

    tax_version_id = (
        tax_settings.get("id") if (tax_settings and isinstance(tax_settings, dict) and not is_flat) else None
    )

    result = {
        "salary_basis": basis,
        "configured_internal_salary_usd": float(dec_internal_usd),
        "insured_base_egp": float(dec_insured_base_egp),
        "employee_rate": float(dec_emp_rate),
        "employer_rate": float(dec_org_rate),
        "fx_rate": float(dec_fx),
        "base_gross_egp": float(base_gross_egp),
        "variable_gross_egp": float(variable_gross_egp),
        "taxable_gross_egp": float(taxable_gross_egp),
        "tax_employee_si_egp": float(emp_si_egp),
        "annual_taxed_salary_egp": float(quantize_money(annual_taxed_salary_egp)),
        "annual_tax_egp": float(quantize_money(annual_tax_egp)),
        "employee_social_insurance_egp": float(emp_si_egp),
        "employer_social_insurance_egp": float(org_si_egp),
        "total_social_insurance_egp": float(tot_si_egp),
        "employee_tax_egp": float(emp_tax_egp),
        "employee_social_insurance_usd_equivalent": float(emp_si_usd_eq),
        "employer_social_insurance_usd_equivalent": float(org_si_usd_eq),
        "total_social_insurance_usd_equivalent": float(tot_si_usd_eq),
        "employee_tax_usd_equivalent": float(emp_tax_usd_eq),
        "final_internal_net_egp": float(final_internal_net_egp),
        "final_internal_payment_usd": float(final_internal_payment_usd),
        "net_pay_usd": net_pay_usd,
        "deductions_total_usd": deductions_usd,
        "employer_cost_extra_usd": employer_extra_usd,
        "tax_settings_version_id": tax_version_id,
        "tax_method": "flat" if is_flat else "progressive",
        "tax_rate": float(dec_flat_rate) if (is_flat and dec_flat_rate is not None) else None,
    }

    return result, exceptions


def apply_taxable_variable_pay(
    base: Dict[str, Any],
    variable_net_usd: float,
    tax_settings: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Taxes a month's internal bonuses and commissions together with the recurring salary (D-074).

    The bonus amounts are NET amounts paid to the employee, like the salary. The salary and the bonuses are
    grossed up as one net, and the tax is computed on that combined gross, so the tax on the month is what
    the company's accountant sheet computes: net salary + net bonuses -> gross -> annualised brackets.
    A flat-tax employee pays the flat rate on the bonus's gross (net / (1 - rate)).

    `base` holds the recurring-only snapshot of the employee's internal line: salary_basis,
    configured_internal_salary_usd, fx_rate, base_gross_egp, employee_social_insurance_egp,
    employer_social_insurance_egp, tax_method and flat_rate. Everything is derived from it, so the call is
    repeatable: the same bonuses always give the same figures, and a bonus of 0 gives the recurring-only tax.

    The salary line keeps paying only the salary: final_internal_net_egp is the combined net minus the bonuses.
    Returns the fields to write on the line, or None when the line cannot be taxed (no FX rate or tax settings).
    """
    fx = Decimal(str(base.get("fx_rate") or 0))
    if fx <= 0:
        return None
    gross0 = Decimal(str(base.get("base_gross_egp") or 0))
    emp_si = Decimal(str(base.get("employee_social_insurance_egp") or 0))
    org_si = Decimal(str(base.get("employer_social_insurance_egp") or 0))
    basis = (base.get("salary_basis") or "NET").upper()
    variable_net = quantize_money(Decimal(str(round(float(variable_net_usd or 0.0), 2))) * fx)
    is_flat = (base.get("tax_method") or "progressive") == "flat"

    if is_flat:
        rate = Decimal(str(base.get("flat_rate") or 0))
        if not (Decimal("0") < rate < Decimal("1")):
            return None
        variable_gross = quantize_money(variable_net / (Decimal("1") - rate)) if variable_net > 0 else Decimal("0.00")
        taxable = quantize_money(gross0 + variable_gross)
        tax = quantize_money(taxable * rate)
        annual_taxed = taxable * Decimal("12")
        annual_tax = tax * Decimal("12")
    else:
        brackets = (tax_settings or {}).get("brackets") or []
        if not brackets:
            return None
        limit = Decimal(str((tax_settings or {}).get("tax_limit_p_egp", DEFAULT_TAX_LIMIT_P)))
        if variable_net > 0:
            if basis == "NET":
                recurring_net = quantize_money(Decimal(str(base.get("configured_internal_salary_usd") or 0)) * fx)
            else:
                recurring_net = gross0 - emp_si - quantize_money(calculate_annual_income_tax((gross0 - emp_si) * 12 - limit, brackets) / 12)
            total_gross = solve_recurring_gross_for_net(recurring_net + variable_net, emp_si, limit, brackets)
            variable_gross = max(total_gross - gross0, Decimal("0.00"))
        else:
            variable_gross = Decimal("0.00")
        taxable = quantize_money(gross0 + variable_gross)
        annual_taxed = (taxable - emp_si) * Decimal("12") - limit
        annual_tax = calculate_annual_income_tax(annual_taxed, brackets)
        tax = quantize_money(annual_tax / Decimal("12"))

    final_net_egp = quantize_money(taxable - emp_si - tax - variable_net)
    emp_si_usd = quantize_money(emp_si / fx)
    org_si_usd = quantize_money(org_si / fx)
    tax_usd = quantize_money(tax / fx)
    if basis == "GROSS":
        deductions_usd, employer_extra_usd = quantize_money(emp_si_usd + tax_usd), org_si_usd
    else:
        deductions_usd, employer_extra_usd = Decimal("0.00"), quantize_money(org_si_usd + emp_si_usd + tax_usd)
    return {
        "variable_gross_egp": float(variable_gross),
        "taxable_gross_egp": float(taxable),
        "annual_taxed_salary_egp": float(quantize_money(annual_taxed)),
        "annual_tax_egp": float(quantize_money(annual_tax)),
        "employee_tax_egp": float(tax),
        "employee_tax_usd_equivalent": float(tax_usd),
        "final_internal_net_egp": float(final_net_egp),
        "final_internal_payment_usd": float(quantize_integer_currency(final_net_egp / fx)),
        "deductions_total": float(deductions_usd),
        "employer_cost_extra": float(employer_extra_usd),
    }
