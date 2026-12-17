"""Bonuses and commissions are taxed with the salary (D-074)."""
from decimal import Decimal

import pytest

from db import get_db_context
from finance.models import PayrollLineDB, PayrollRunDB
from finance.services.payroll_calculation_helper import (
    DEFAULT_TAX_BRACKETS,
    apply_taxable_variable_pay,
    solve_recurring_gross_for_net,
    validate_and_calculate_internal_statutory,
)
from test_finance_payroll_adjustments import seed_env, usd_egp_rate  # noqa: F401  (fixtures)

SETTINGS = {"brackets": DEFAULT_TAX_BRACKETS, "tax_limit_p_egp": 20000}


def _base(usd, fx, insured_base=9826.0, method="progressive", flat_rate=None):
    result, _ = validate_and_calculate_internal_statutory(
        employee_id=1, employee_name="x", internal_usd_amount=usd, salary_basis="NET", locked_fx_rate=fx,
        insured_flag=insured_base is not None, insured_base=insured_base, insured_currency="EGP",
        employee_rate=0.11, employer_rate=0.1875, tax_settings=SETTINGS, tax_method=method, flat_rate=flat_rate,
    )
    return result, {
        "fx_rate": fx, "salary_basis": "NET", "configured_internal_salary_usd": usd,
        "base_gross_egp": result["base_gross_egp"], "employee_social_insurance_egp": result["employee_social_insurance_egp"],
        "employer_social_insurance_egp": result["employer_social_insurance_egp"], "tax_method": method, "flat_rate": flat_rate,
    }


def test_no_bonus_gives_the_recurring_tax_unchanged():
    result, base = _base(650, 53.5)

    out = apply_taxable_variable_pay(base, 0, SETTINGS)

    assert out["employee_tax_egp"] == result["employee_tax_egp"]
    assert out["variable_gross_egp"] == 0
    assert out["final_internal_net_egp"] == result["final_internal_net_egp"]


def test_salary_and_bonus_are_grossed_up_as_one_net_like_the_accountant_sheet():
    """April 2026: 650 USD salary + 2,500 USD commission at 53.5. The sheet's tax for the month is 59,842.66."""
    result, base = _base(650, 53.5)

    out = apply_taxable_variable_pay(base, 2500, SETTINGS)

    assert out["employee_tax_egp"] == pytest.approx(59842.66, abs=0.25)
    # the tax is what the solver gives for the combined net, and the salary line still pays only the salary
    total_net = Decimal("650") * Decimal("53.5") + Decimal("2500") * Decimal("53.5")
    gross = solve_recurring_gross_for_net(total_net, Decimal(str(base["employee_social_insurance_egp"])), Decimal(20000), DEFAULT_TAX_BRACKETS)
    assert out["taxable_gross_egp"] == pytest.approx(float(gross), abs=0.01)
    assert out["final_internal_net_egp"] == pytest.approx(650 * 53.5, abs=0.01)
    assert out["final_internal_payment_usd"] == 650
    assert out["variable_gross_egp"] == pytest.approx(out["taxable_gross_egp"] - base["base_gross_egp"], abs=0.01)
    assert out["employer_cost_extra"] > 0


def test_repeating_the_call_gives_the_same_figures():
    _, base = _base(650, 53.5)

    assert apply_taxable_variable_pay(base, 300, SETTINGS) == apply_taxable_variable_pay(base, 300, SETTINGS)


def test_flat_tax_employee_pays_the_flat_rate_on_the_bonus_gross():
    result, base = _base(800, 50.0, insured_base=None, method="flat", flat_rate=0.10)

    out = apply_taxable_variable_pay(base, 100, SETTINGS)

    bonus_gross = round(100 * 50.0 / 0.9, 2)
    assert out["variable_gross_egp"] == pytest.approx(bonus_gross, abs=0.01)
    assert out["employee_tax_egp"] == pytest.approx(round((result["base_gross_egp"] + bonus_gross) * 0.10, 2), abs=0.01)


def test_a_line_that_cannot_be_taxed_is_left_alone():
    _, base = _base(650, 53.5)

    assert apply_taxable_variable_pay(dict(base, fx_rate=0), 100, SETTINGS) is None
    assert apply_taxable_variable_pay(base, 100, None) is None


def _preview(app_client, cookies, env):
    body = {"period_label": "2026-11", "period_start": "2026-11-01", "period_end": "2026-11-30",
            "external_funding_account_id": env["ext_bank_id"], "internal_funding_account_id": env["int_bank_id"]}
    return app_client.post("/api/finance/payroll/previews", json=body, cookies=cookies).json(), body


def _internal(lines):
    return next(l for l in lines if l["compensation_type"] == "internal_usd_cash")


def test_preview_run_and_draft_edits_all_tax_the_bonus(app_client, admin_cookies, seed_env):  # noqa: F811
    emp = seed_env["employee_id"]
    preview, body = _preview(app_client, admin_cookies, seed_env)
    base_tax = _internal(preview["lines"])["employee_tax_egp"]
    pid = preview["preview_id"]

    # an internal commission raises the tax on the preview, and the totals follow
    app_client.post(f"/api/finance/payroll/previews/{pid}/adjustments", cookies=admin_cookies,
                    json={"employee_id": emp, "type": "COMMISSION", "direction": "ADDITION", "amount": 600.0, "payment_source": "INT"})
    after = app_client.get(f"/api/finance/payroll/previews/{pid}", cookies=admin_cookies).json()
    taxed = _internal(after["lines"])
    assert taxed["employee_tax_egp"] > base_tax
    assert taxed["variable_gross_egp"] > 0
    assert after["total_employee_tax_egp"] == pytest.approx(taxed["employee_tax_egp"], abs=0.01)

    # an external one is not taxed here
    ext = app_client.post(f"/api/finance/payroll/previews/{pid}/adjustments", cookies=admin_cookies,
                          json={"employee_id": emp, "type": "BONUS", "direction": "ADDITION", "amount": 900.0, "payment_source": "EXT"}).json()
    same = _internal(app_client.get(f"/api/finance/payroll/previews/{pid}", cookies=admin_cookies).json()["lines"])
    assert same["employee_tax_egp"] == taxed["employee_tax_egp"]
    app_client.delete(f"/api/finance/payroll/previews/{pid}/adjustments/{ext['id']}", cookies=admin_cookies)

    # the saved run carries the same tax
    current = app_client.get(f"/api/finance/payroll/previews/{pid}", cookies=admin_cookies).json()
    created = app_client.post("/api/finance/payroll/runs", cookies=admin_cookies, json=dict(
        body, preview_id=pid, preview_version=current["preview_version"], source_version=current["source_version"]))
    assert created.status_code == 201, created.text
    run = created.json()
    run_line = _internal(run["lines"])
    assert run_line["employee_tax_egp"] == taxed["employee_tax_egp"]
    assert run["total_employee_tax_egp"] == pytest.approx(taxed["employee_tax_egp"], abs=0.01)

    # adding and removing a bonus on the draft moves the tax and back
    added = app_client.post(f"/api/finance/payroll/runs/{run['id']}/adjustments", cookies=admin_cookies,
                            json={"employee_id": emp, "type": "BONUS", "direction": "ADDITION", "amount": 400.0, "payment_source": "INT"}).json()
    higher = _internal(app_client.get(f"/api/finance/payroll/runs/{run['id']}", cookies=admin_cookies).json()["lines"])
    assert higher["employee_tax_egp"] > run_line["employee_tax_egp"]
    app_client.delete(f"/api/finance/payroll/runs/{run['id']}/adjustments/{added['id']}", cookies=admin_cookies)
    back = app_client.get(f"/api/finance/payroll/runs/{run['id']}", cookies=admin_cookies).json()
    assert _internal(back["lines"])["employee_tax_egp"] == run_line["employee_tax_egp"]

    # a paid run is never re-taxed, even when it is re-totalled
    with get_db_context() as db:
        paid = db.get(PayrollRunDB, run["id"])
        paid.status = "paid"
        line = db.query(PayrollLineDB).filter_by(payroll_run_id=paid.id, compensation_type="internal_usd_cash").one()
        line.employee_tax_egp = 1.23
        from finance.services.payroll_service import PayrollService
        PayrollService(db)._recalculate_run_aggregates(paid)
        assert line.employee_tax_egp == 1.23
