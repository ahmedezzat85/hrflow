"""
be/tests/test_payroll_employee_order.py
Every payroll list is in employee ID order, whatever the names or the order rows were written in.
"""
from test_payroll_historical_eligibility import create, db, env, fixed_today, make_emp, preview  # noqa: F401


def test_preview_and_saved_run_list_employees_by_id(env, fixed_today):
    # names run against the ids on purpose: the old order was by name
    first = make_emp(env, "Zed Last", amount=1000.0)
    second = make_emp(env, "Mid Mona", amount=1100.0)
    third = make_emp(env, "Adam First", amount=1200.0)
    ids = sorted([first.id, second.id, third.id])

    pv = preview(env, 2025, 3)
    assert [r["employee_id"] for r in pv["recipients"]] == ids
    assert [l["employee_id"] for l in pv["lines"]] == sorted(l["employee_id"] for l in pv["lines"])

    run = create(env, 2025, 3)
    line_ids = [l["employee_id"] for l in run["lines"]]
    assert line_ids == sorted(line_ids)
