"""
be/tests/test_home_waiting.py
SIGN-6e: GET /api/home/waiting, what waits for this person on each HRFlow card (docs/platform/m2-story-plans.md).

- with the link off the route is not mounted (main.py mounts it in the link block) and nothing is counted;
- each card counts only what this person may act on, with the rule of the button that acts on it;
- a person without the permission gets no count (403 with none of the keys; no item on a card they see);
- one count that fails marks its card "failed" and the other cards still answer;
- no names, emails or amounts are in the answer or the log.
All people and data are made up.
"""
import logging
import os
import subprocess
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config import Config
from core.permission_catalog import closure
from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
from db import get_db_context
from finance.models import BillDB, PayrollRunDB, VendorDB, VendorPaymentInstructionDB
from models_db import RequestDB, UserDB
from conftest import add_test_user, ensure_employee, seed_default_roles, session_token_for

ME = "rana.ledger@example.test"
OTHER = "omar.books@example.test"

FINANCE_APPROVER = {"finance.report.read", "finance.bill.approve", "finance.vendor_payment.verify"}
FINANCE_READER = {"finance.report.read", "finance.bill.read"}
PAYROLL_CHECKER = {"finance.payroll.read", "finance.payroll.approve"}
PAYROLL_MAKER_CHECKER = {"finance.payroll.prepare", "finance.payroll.approve"}
HR_APPROVER = {"hr.employee.read", "hr.request.write"}
HR_READER = {"hr.employee.read", "hr.request.read"}
SYSTEM = {"system.users.manage"}


BE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def home_on(app_client, monkeypatch):
    """The home router as main.py mounts it with the link on, over the test database of app_client."""
    from routers import home

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    app = FastAPI()
    app.include_router(home.router)
    return TestClient(app)


def _clear():
    with get_db_context() as db:
        for model in (RequestDB, BillDB, PayrollRunDB, VendorPaymentInstructionDB):
            db.query(model).delete()
        db.commit()


def _person(client, keys, email=ME, super_admin=False):
    """A made-up person whose one role holds these keys; returns the session cookies."""
    with get_db_context() as db:
        seed_default_roles(db)
        uid = add_test_user(db, email, role_key="super_admin" if super_admin else None, name="Rana Ledger")
        if not super_admin:
            role = RoleDB(name=f"made-up {sorted(keys)}"[:120], description="made-up test role", is_locked=False)
            db.add(role)
            db.flush()
            for key in closure(set(keys)):
                perm = db.query(PermissionDB).filter(PermissionDB.key == key).one()
                db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
            db.add(UserRoleDB(user_id=uid, role_id=role.id))
            db.commit()
    return {Config.SESSION_COOKIE_NAME: session_token_for(uid, email, name="Rana Ledger")}


def _seed(bills=(), runs=(), requests=(), instructions=()):
    """bills: (status, created_by); runs: (status, submitted_by, created_by); requests: status; instructions:
    (verification_status, is_active)."""
    with get_db_context() as db:
        for status, created_by in bills:
            db.add(BillDB(status=status, created_by=created_by, currency="USD"))
        for n, (status, submitted_by, created_by) in enumerate(runs, start=1):
            db.add(PayrollRunDB(period_label=f"2025-{n:02d}", period_start=f"2025-{n:02d}-01", period_end=f"2025-{n:02d}-28",
                                status=status, submitted_by=submitted_by, created_by=created_by))
        if requests:
            ensure_employee(db, 41)
        for status in requests:
            db.add(RequestDB(employee_id=41, employee_name="Made Up", type="Vacation", date="2026-12-01",
                             status=status))
        if instructions:
            vendor = VendorDB(name="Made-up Supplies")
            db.add(vendor)
            db.flush()
            for status, active in instructions:
                db.add(VendorPaymentInstructionDB(vendor_id=vendor.id, account_number="0000", verification_status=status,
                                                  is_active=active))
        db.commit()


def _waiting(client, cookies):
    client.cookies.clear()
    return client.get("/api/home/waiting", cookies=cookies)


def test_link_off_the_route_is_not_mounted_and_counts_nothing(app_client, tmp_path):
    import main

    assert Config.PLATFORM_LINK_ENABLED is False
    assert not [r for r in main.app.routes if getattr(r, "path", "").startswith("/api/home")]
    _clear()
    _seed(bills=[("pending_approval", OTHER)])
    for keys in (FINANCE_APPROVER, set()):
        assert _waiting(app_client, _person(app_client, keys)).status_code == 404
    assert _waiting(app_client, _person(app_client, set(), super_admin=True)).status_code == 404
    env = {k: v for k, v in os.environ.items() if not k.startswith("PLATFORM_")}
    env.update(PLATFORM_LINK_ENABLED="false", DATABASE_URL=f"sqlite:///{tmp_path / 'off.db'}")
    probe = ("import sys, main; "
             "paths = [getattr(r, 'path', '') for r in main.app.routes]; "
             "assert not [p for p in paths if p.startswith('/api/home')], paths; "
             "assert 'routers.home' not in sys.modules, 'routers.home was imported'")
    done = subprocess.run([sys.executable, "-c", probe], cwd=BE, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


def test_signed_out_is_refused(home_on):
    assert home_on.get("/api/home/waiting").status_code == 401


def test_finance_approver_counts_bills_to_approve_but_not_their_own_and_details_to_verify(home_on):
    _clear()
    _seed(bills=[("pending_approval", OTHER), ("pending_approval", OTHER), ("pending_approval", f" {ME.upper()} "),
                 ("draft", OTHER), ("approved", OTHER), ("pending_approval", None)],
          instructions=[("unverified", True), ("unverified", False), ("verified", True), ("rejected", True)])
    body = _waiting(home_on, _person(home_on, FINANCE_APPROVER)).json()
    assert body == {"cards": {"finance": {"state": "ok", "items": [
        {"id": "bills_to_approve", "count": 3}, {"id": "payment_details_to_verify", "count": 1}]}}}


def test_super_admin_may_approve_their_own_bill_and_sees_every_card(home_on):
    _clear()
    _seed(bills=[("pending_approval", ME)], runs=[("submitted", ME, ME)], requests=["Pending"])
    body = _waiting(home_on, _person(home_on, set(), super_admin=True)).json()
    assert body["cards"]["finance"]["items"] == [{"id": "bills_to_approve", "count": 1}]
    assert body["cards"]["payroll"]["items"] == [{"id": "payroll_runs_to_approve", "count": 1}]
    assert body["cards"]["hr"]["items"] == [{"id": "requests_to_approve", "count": 1}]
    assert body["cards"]["system"] == {"state": "ok", "items": []}
    assert all(card["state"] == "ok" for card in body["cards"].values())


def test_payroll_checker_counts_submitted_runs_prepared_by_someone_else(home_on):
    _clear()
    _seed(runs=[("submitted", OTHER, ME), ("submitted", ME, OTHER), ("submitted", "", ME), ("submitted", None, OTHER),
                ("draft", OTHER, OTHER), ("approved", OTHER, OTHER)])
    body = _waiting(home_on, _person(home_on, PAYROLL_CHECKER)).json()
    # Mine: submitted by me, and the one with no submitter that I created (approve_run's maker rule).
    assert body == {"cards": {"payroll": {"state": "ok", "items": [{"id": "payroll_runs_to_approve", "count": 2}]}}}


def test_payroll_maker_checker_may_approve_their_own_run(home_on):
    _clear()
    _seed(runs=[("submitted", ME, ME), ("submitted", OTHER, OTHER)])
    body = _waiting(home_on, _person(home_on, PAYROLL_MAKER_CHECKER)).json()
    assert body["cards"]["payroll"]["items"] == [{"id": "payroll_runs_to_approve", "count": 2}]


def test_maker_checker_off_counts_every_submitted_run(home_on, monkeypatch):
    monkeypatch.setenv("ENFORCE_MAKER_CHECKER", "false")
    _clear()
    _seed(runs=[("submitted", ME, ME), ("submitted", OTHER, OTHER)])
    body = _waiting(home_on, _person(home_on, PAYROLL_CHECKER)).json()
    assert body["cards"]["payroll"]["items"] == [{"id": "payroll_runs_to_approve", "count": 2}]


def test_hr_approver_counts_pending_requests(home_on):
    _clear()
    _seed(requests=["Pending", "Pending", None, "Approved", "Rejected"])
    body = _waiting(home_on, _person(home_on, HR_APPROVER)).json()
    assert body == {"cards": {"hr": {"state": "ok", "items": [{"id": "requests_to_approve", "count": 3}]}}}


def test_nothing_waiting_gives_ok_cards_with_no_items(home_on):
    _clear()
    body = _waiting(home_on, _person(home_on, FINANCE_APPROVER | HR_APPROVER | PAYROLL_CHECKER | SYSTEM)).json()
    assert body == {"cards": {area: {"state": "ok", "items": []} for area in ("finance", "hr", "payroll", "system")}}


@pytest.mark.parametrize("keys", [FINANCE_READER, HR_READER, SYSTEM, {"desk.ticket.read"}, set()],
                         ids=["finance-reader", "hr-reader", "system", "app-only", "none"])
def test_a_person_without_an_approving_key_gets_no_count(home_on, keys):
    _clear()
    _seed(bills=[("pending_approval", OTHER)], runs=[("submitted", OTHER, OTHER)], requests=["Pending"])
    assert _waiting(home_on, _person(home_on, keys)).status_code == 403


def test_a_card_counts_only_the_keys_held(home_on):
    """Finance reader with HR approval: the Finance card shows, but its counts need keys this person lacks."""
    _clear()
    _seed(bills=[("pending_approval", OTHER)], requests=["Pending"])
    body = _waiting(home_on, _person(home_on, FINANCE_READER | HR_APPROVER)).json()
    assert body == {"cards": {"finance": {"state": "ok", "items": []},
                              "hr": {"state": "ok", "items": [{"id": "requests_to_approve", "count": 1}]}}}


def test_an_employee_portal_person_gets_no_cards(home_on):
    """An employee with the employee portal only holds self.* keys, none of which approves anything: 403."""
    _clear()
    with get_db_context() as db:
        uid = add_test_user(db, "emp@example.test", employee_id=42)
    cookies = {Config.SESSION_COOKIE_NAME: session_token_for(uid, "emp@example.test", employee_id=42)}
    assert _waiting(home_on, cookies).status_code == 403


def test_one_failing_count_does_not_stop_the_others(home_on, monkeypatch, caplog):
    from finance import waiting as finance_waiting

    def broken(*args, **kwargs):
        raise RuntimeError("made-up failure with secret-ish detail")

    monkeypatch.setattr(finance_waiting, "bills_to_approve", broken)
    _clear()
    _seed(instructions=[("unverified", True)], runs=[("submitted", OTHER, OTHER)], requests=["Pending"])
    cookies = _person(home_on, FINANCE_APPROVER | PAYROLL_CHECKER | HR_APPROVER)
    caplog.set_level(logging.WARNING)
    hrflow = logging.getLogger("hrflow")
    hrflow.addHandler(caplog.handler)
    try:
        body = _waiting(home_on, cookies).json()
    finally:
        hrflow.removeHandler(caplog.handler)
    assert body["cards"]["finance"] == {"state": "failed", "items": [{"id": "payment_details_to_verify", "count": 1}]}
    assert body["cards"]["payroll"] == {"state": "ok", "items": [{"id": "payroll_runs_to_approve", "count": 1}]}
    assert body["cards"]["hr"] == {"state": "ok", "items": [{"id": "requests_to_approve", "count": 1}]}
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert "bills_to_approve count failed" in logged
    assert ME not in logged and "secret-ish" not in logged


def test_a_failing_query_leaves_the_session_usable(home_on, monkeypatch):
    """A count whose SQL fails rolls back only its own savepoint, so the next counts still read the database."""
    from sqlalchemy import text

    from finance import waiting as finance_waiting

    monkeypatch.setattr(finance_waiting, "bills_to_approve",
                        lambda db, *a: db.execute(text("SELECT count(*) FROM no_such_table")).scalar())
    _clear()
    _seed(requests=["Pending"], instructions=[("unverified", True)])
    body = _waiting(home_on, _person(home_on, FINANCE_APPROVER | HR_APPROVER)).json()
    assert body["cards"]["finance"] == {"state": "failed", "items": [{"id": "payment_details_to_verify", "count": 1}]}
    assert body["cards"]["hr"] == {"state": "ok", "items": [{"id": "requests_to_approve", "count": 1}]}


def test_the_answer_holds_only_ids_and_counts(home_on):
    _clear()
    _seed(bills=[("pending_approval", OTHER)], requests=["Pending"])
    raw = _waiting(home_on, _person(home_on, FINANCE_APPROVER | HR_APPROVER)).text
    assert OTHER not in raw and "Made Up" not in raw and "Vacation" not in raw


def test_the_guard_keys_are_the_counted_keys():
    from routers.home import COUNT_KEYS
    assert set(COUNT_KEYS) == {"finance.bill.approve", "finance.vendor_payment.verify", "finance.payroll.approve",
                               "hr.request.write"}


def test_the_route_is_guarded_by_the_counted_keys():
    """main.app.routes (test_rbac's guard check) has no /api/home route with the link off, so check it here."""
    from routers import home

    (route,) = [r for r in home.router.routes if r.path == "/api/home/waiting"]
    marked = [getattr(d.call, "hrflow_permission_any", None) for d in route.dependant.dependencies]
    assert sorted(home.COUNT_KEYS) in [sorted(m) for m in marked if m]
