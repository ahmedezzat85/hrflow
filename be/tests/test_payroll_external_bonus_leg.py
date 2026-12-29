"""A bonus paid from the external account belongs to the external leg: funding, ledger, CSV, status report, line."""
import csv
import io

import pytest

from finance.models import PayrollRunDB
from finance.schemas import PayrollAdjustmentCreate
from finance.services.payroll_service import PayrollService
from finance.services.reports_service import ReportsService
from test_payroll_historical_eligibility import db, env, make_emp, month_bounds  # noqa: F401 (fixtures)


@pytest.mark.parametrize("source, ext_total, int_total", [("EXT", 1660.0, 0.0), ("INT", 1000.0, 660.0)])
def test_bonus_is_paid_from_the_chosen_account(env, source, ext_total, int_total):
    emp = make_emp(env, "Bonus Person")
    start, end = month_bounds(2026, 3)
    service = PayrollService(env)
    run = service.create_run("2026-03", start, end)
    service.add_run_adjustment(run["id"], PayrollAdjustmentCreate(employee_id=emp.id, type="BONUS", amount=660,
                                                                  payment_source=source), "a@x.test")

    detail = service.get_run(run["id"])
    legs = {l["compensation_type"]: l["payment_source"] for l in detail["lines"]}
    assert legs == {"external_usd": "EXT", "bonus": source}

    header, data = list(csv.reader(io.StringIO(service.export_run_csv(run["id"]))))[:2]
    by_name = dict(zip(header, data))
    assert (float(by_name["Final INT"]), float(by_name["Final EXT"]), float(by_name["Final Payment"])) == (int_total, ext_total, 1660.0)

    status = ReportsService(env).get_payroll_payable_status_report(period="2026-03")
    person = next(e for e in status["employee_breakdown"] if e["employee_id"] == emp.id)
    assert (person["external_pending"], person["internal_pending"]) == (ext_total, int_total)

    model = env.get(PayrollRunDB, run["id"])
    service._adopt_settings_for_unset_legs(model)
    model.internal_funding_account_id = model.internal_funding_account_id or model.external_funding_account_id
    posted = service._post_run_ledger(model, "a@x.test")
    amounts = {t.reference.rsplit("-", 1)[-1]: float(t.amount) for t in posted}
    assert amounts == {k: v for k, v in {"EXT": ext_total, "INT": int_total}.items() if v}
