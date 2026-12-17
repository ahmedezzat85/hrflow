"""The Arabic payroll workbook export (D-072)."""
import io
import json
import uuid
from decimal import Decimal

import openpyxl
import pytest

from db import get_db_context
from finance.models import (
    FinanceExportAuditDB,
    PayrollAdjustmentDB,
    PayrollLineDB,
    PayrollRunDB,
    PayrollTaxSettingsDB,
)
from finance.services.payroll_calculation_helper import (
    DEFAULT_TAX_BRACKETS,
    validate_and_calculate_internal_statutory,
)
from models_db import EmployeeDB

URL = "/api/finance/payroll/export-workbook"
ARABIC = "أحمد محمد"
SETTINGS = "الإعدادات"


def _employee(db, name, legal_name=None, legal_name_ar=None):
    emp = EmployeeDB(name=name, email=f"{uuid.uuid4().hex}@hrflow.test", legal_name=legal_name, legal_name_ar=legal_name_ar)
    db.add(emp)
    db.flush()
    return emp.id


def _base_line(db, run_id, employee_id, usd, fx, settings, method="progressive", insured=True):
    result, _ = validate_and_calculate_internal_statutory(
        employee_id=employee_id, employee_name="x", internal_usd_amount=usd, salary_basis="NET", locked_fx_rate=fx,
        insured_flag=insured, insured_base=10000.0 if insured else None, insured_currency="EGP",
        employee_rate=0.11, employer_rate=0.1875, tax_settings=settings,
        tax_method=method, flat_rate=0.10 if method == "flat" else None,
    )
    line = PayrollLineDB(
        payroll_run_id=run_id, employee_id=employee_id, compensation_type="internal_usd_cash", net_pay=result["net_pay_usd"],
        salary_basis_snapshot="NET", configured_internal_salary_usd_snapshot=usd, fx_rate_snapshot=fx,
        insured_base_egp_snapshot=result["insured_base_egp"], employee_rate_snapshot=0.11, employer_rate_snapshot=0.1875,
        base_gross_egp=result["base_gross_egp"], variable_gross_egp=0.0,
        employee_social_insurance_egp=result["employee_social_insurance_egp"],
        employer_social_insurance_egp=result["employer_social_insurance_egp"],
        employee_tax_egp=result["employee_tax_egp"], final_internal_net_egp=result["final_internal_net_egp"],
        final_internal_payment_usd=result["final_internal_payment_usd"], tax_method_snapshot=method,
        tax_rate_snapshot=0.10 if method == "flat" else None, tax_settings_version_id=result["tax_settings_version_id"],
    )
    db.add(line)
    return line


def _other_line(db, run_id, employee_id, kind, amount):
    db.add(PayrollLineDB(payroll_run_id=run_id, employee_id=employee_id, compensation_type=kind, net_pay=amount))


def _adjustment(db, run_id, employee_id, amount, source, status="APPROVED", currency="USD"):
    db.add(PayrollAdjustmentDB(id=f"adj_{uuid.uuid4().hex[:10]}", employee_id=employee_id, payroll_run_id=run_id, type="COMMISSION",
                               amount=amount, currency=currency, payment_source=source, effective_period="2026-01", status=status))


@pytest.fixture
def runs(app_client):
    """Two paid months with different exchange rates: progressive, flat, commission and external pay."""
    with get_db_context() as db:
        tax = PayrollTaxSettingsDB(effective_from="2020-01-01", tax_limit_p_egp=20000, brackets_json=json.dumps(DEFAULT_TAX_BRACKETS))
        db.add(tax)
        db.flush()
        settings = {"id": tax.id, "tax_limit_p_egp": 20000, "brackets": DEFAULT_TAX_BRACKETS}
        arabic = _employee(db, "Ahmed", legal_name="Ahmed Mohamed", legal_name_ar=ARABIC)
        latin = _employee(db, "=Formula Name", legal_name="=1+1")
        flat = _employee(db, "Flat Person")
        external = _employee(db, "External Only")
        ids = []
        for period, fx in (("2026-01", 47.0), ("2026-02", 49.3)):
            run = PayrollRunDB(period_label=period, period_start=f"{period}-01", period_end=f"{period}-28", status="paid", fx_rate_value=fx)
            db.add(run)
            db.flush()
            ids.append(run.id)
            _base_line(db, run.id, arabic, 750, fx, settings)
            _base_line(db, run.id, latin, 300, fx, settings, insured=False)
            _base_line(db, run.id, flat, 800, fx, settings, method="flat")
            _other_line(db, run.id, arabic, "external_usd", 500)
            _other_line(db, run.id, external, "external_usd", 900)
        # January: a 50 USD internal commission and a 70 USD external one for the same person
        _other_line(db, ids[0], arabic, "commission_sales", 50)
        _adjustment(db, ids[0], arabic, 50, "INT")
        _other_line(db, ids[0], arabic, "commission_sales", 70)
        _adjustment(db, ids[0], arabic, 70, "EXT")
        db.commit()
    return {"ids": ids, "arabic": arabic, "latin": latin, "flat": flat, "external": external}


def _get(app_client, cookies, run_ids, variant="simple"):
    return app_client.get(URL, params=[("run_ids", i) for i in run_ids] + [("variant", variant)], cookies=cookies)


def _book(response):
    assert response.status_code == 200, response.text
    return openpyxl.load_workbook(io.BytesIO(response.content))


def _rows(ws):
    """The progressive table: rows from 6 on whose first cell is a running number."""
    out = {}
    r = 6
    while isinstance(ws[f"A{r}"].value, int):
        out[ws[f"B{r}"].value] = r
        r += 1
    return out


def _texts(wb):
    return [str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]


def test_two_months_make_one_tab_each_with_their_own_rate(app_client, admin_cookies, runs):
    response = _get(app_client, admin_cookies, list(reversed(runs["ids"])))
    wb = _book(response)

    assert wb.sheetnames == ["ملخص", "يناير 2026", "فبراير 2026", SETTINGS]
    assert 'filename="payroll-2026-01-to-2026-02-simple.xlsx"' in response.headers["content-disposition"]
    assert [wb[SETTINGS]["B4"].value, wb[SETTINGS]["B5"].value] == [47.0, 49.3]
    assert wb["يناير 2026"]["C3"].value == f"='{SETTINGS}'!$B$4"
    assert wb["فبراير 2026"]["C3"].value == f"='{SETTINGS}'!$B$5"
    assert all(ws.sheet_view.rightToLeft for ws in wb)


@pytest.mark.parametrize("variant,tax_column", [("simple", "G"), ("full", "R")])
def test_internal_salaries_only_with_arabic_names_and_live_formulas(app_client, admin_cookies, runs, variant, tax_column):
    wb = _book(_get(app_client, admin_cookies, runs["ids"][:1], variant))
    ws = wb["يناير 2026"]
    rows = _rows(ws)

    assert set(rows) == {ARABIC, "'=1+1"}  # Arabic name first; a name that looks like a formula stays text
    assert str(ws[f"{tax_column}{rows[ARABIC]}"].value).startswith("=")
    commission = ws[f"E{rows[ARABIC]}"].value
    assert commission == 50  # the external commission is left out
    texts = _texts(wb)
    assert "Flat Person" in texts
    assert "External Only" not in texts
    assert not any("نموذج" in t for t in texts)


def test_a_line_the_formulas_cannot_reproduce_keeps_the_stored_figure(app_client, admin_cookies, runs):
    with get_db_context() as db:
        line = db.query(PayrollLineDB).filter_by(payroll_run_id=runs["ids"][0], employee_id=runs["arabic"], compensation_type="internal_usd_cash").one()
        line.employee_tax_egp = Decimal("1234.56")
        db.commit()

    ws = _book(_get(app_client, admin_cookies, runs["ids"][:1]))["يناير 2026"]

    assert float(ws[f"G{_rows(ws)[ARABIC]}"].value) == 1234.56


def test_unpaid_run_says_so_in_its_heading(app_client, admin_cookies, runs):
    with get_db_context() as db:
        db.get(PayrollRunDB, runs["ids"][0]).status = "draft"
        db.commit()

    ws = _book(_get(app_client, admin_cookies, runs["ids"][:1]))["يناير 2026"]

    assert ws["A2"].value == "مرتبات شهر يناير 2026  (مسودة)"


def test_download_is_audited(app_client, admin_cookies, runs):
    _book(_get(app_client, admin_cookies, runs["ids"], "full"))

    with get_db_context() as db:
        audit = db.query(FinanceExportAuditDB).filter_by(report_key="payroll_workbook").one()
        assert audit.user_email == "admin@hrflow.test"
        assert audit.row_count == 6
        assert json.loads(audit.filters_json) == {"run_ids": sorted(runs["ids"]), "variant": "full"}


def test_refuses_what_it_cannot_export(app_client, admin_cookies, runs):
    assert _get(app_client, admin_cookies, [999999]).status_code == 404
    assert _get(app_client, admin_cookies, runs["ids"], "other").status_code == 422
    assert app_client.get(URL, cookies=admin_cookies).status_code == 422
    with get_db_context() as db:
        _adjustment(db, runs["ids"][0], runs["arabic"], 10, "INT", currency="EGP")
        db.commit()
    assert _get(app_client, admin_cookies, runs["ids"][:1]).status_code == 422
    with get_db_context() as db:
        db.get(PayrollRunDB, runs["ids"][1]).status = "cancelled"
        db.commit()
    assert _get(app_client, admin_cookies, runs["ids"][1:]).status_code == 422


def test_needs_payroll_permission(app_client, employee_cookies, runs):
    assert _get(app_client, None, runs["ids"]).status_code == 401
    assert _get(app_client, employee_cookies, runs["ids"]).status_code == 403


def test_a_taxed_bonus_is_inside_gross_and_not_added_to_the_net_again(app_client, admin_cookies, runs):
    """From D-074 the run taxes bonuses with the salary: the line carries the variable gross, so the sheet must not add the commission on top."""
    with get_db_context() as db:
        line = db.query(PayrollLineDB).filter_by(payroll_run_id=runs["ids"][0], employee_id=runs["arabic"], compensation_type="internal_usd_cash").one()
        line.variable_gross_egp = Decimal("1000")
        db.commit()

    wb = _book(_get(app_client, admin_cookies, runs["ids"][:1]))
    ws = wb["يناير 2026"]
    row = _rows(ws)[ARABIC]

    assert ws[f"I{row}"].value == f"=ROUND(C{row}-F{row}-G{row},2)"
    assert "E" not in ws[f"I{row}"].value.replace("ROUND", "")
