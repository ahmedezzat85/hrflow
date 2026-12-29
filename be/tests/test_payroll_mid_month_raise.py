"""
A pay change that starts inside a month leaves two compensation rows of one component overlapping the period.
The run must get one salary line per component, at the later rate, with a warning (no proration, D-045).
"""
import pytest

from finance.models import EmployeeCompensationPlanDB, PayrollLineDB
from finance.services.payroll_service import PayrollService
from test_payroll_historical_eligibility import db, env, make_emp, month_bounds  # noqa: F401 (fixtures)


@pytest.mark.parametrize("component", ["external_usd", "internal_usd_cash"])
def test_mid_month_raise_gives_one_line_at_the_later_rate(env, component):
    emp = make_emp(env, "Mid Month", plans=())
    for amount, start, end in ((800.0, "2025-07-01", "2026-03-26"), (1020.0, "2026-03-27", None)):
        env.add(EmployeeCompensationPlanDB(employee_id=emp.id, component_type=component, amount=amount,
                                           salary_basis="NET", effective_start_date=start, effective_end_date=end))
    env.commit()
    start, end = month_bounds(2026, 3)
    service = PayrollService(env)

    preview = service.preview_run("2026-03", start, end)

    assert [(l["compensation_type"], l["base_salary"]) for l in preview["lines"]] == [(component, 1020.0)]
    warning = next(e for e in preview["exceptions"] if e["code"] == "PAY_CHANGED_IN_PERIOD")
    assert warning["severity"] == "warning" and warning["employee_id"] == emp.id
    assert "800.00" in warning["description"] and "1,020.00" in warning["description"]

    run = service.create_run("2026-03", start, end)

    lines = env.query(PayrollLineDB).filter_by(payroll_run_id=run["id"]).all()
    assert [(l.compensation_type, float(l.base_salary)) for l in lines] == [(component, 1020.0)]


def test_change_on_the_first_of_the_month_is_not_flagged(env):
    make_emp(env, "On The First", plans=(("2025-01-01", "2026-02-28"), ("2026-03-01", None)))
    start, end = month_bounds(2026, 3)

    preview = PayrollService(env).preview_run("2026-03", start, end)

    assert len(preview["lines"]) == 1
    assert not [e for e in preview["exceptions"] if e["code"] == "PAY_CHANGED_IN_PERIOD"]
