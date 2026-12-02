"""
be/tests/test_voucher_numbers.py
DOC-ID-1 slice 3 (D-063): voucher numbers, the paper number of one approval decision, format YYNNNN, one global sequence
that restarts each January, taken in the approval's own transaction.

 - Bills: at approval (approved when created, or approved after submit); none on a draft, a rejection or an overseas
   subscription bill; a bill sent back and approved again keeps its first number; the client cannot set it.
 - Payroll: one per run that pays internal salaries; none for a run of external salaries only.
 - Statutory remittances and insurance claim payments: one per payment recorded.
 - Counter: January reset, never two approvals with one number even when they race, migration 0085 up and down.
"""
import importlib.util
import os
import threading
from datetime import datetime

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from bill_test_helpers import approve_existing, create_approved, create_draft, make_account, make_approver, make_maker, make_vendor
from db import get_db_context
from finance import vouchers
from finance.models import PayrollLineDB, PayrollRunDB, VoucherCounterDB
from finance.services.payroll_service import PayrollService

BASE = "/api/finance/bills"
BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _bump_year(year):
    """Start a year's counter at a known value so these tests do not depend on how many approvals other tests made."""
    with get_db_context() as db:
        row = db.get(VoucherCounterDB, year)
        if row is None:
            db.add(VoucherCounterDB(year=year, last_seq=0))
        else:
            row.last_seq = 0
        db.commit()


# ── counter ──────────────────────────────────────────────────────────────────
def test_format_and_january_reset(app_client):
    assert vouchers.format_voucher(2026, 1) == "260001"
    assert vouchers.format_voucher(2027, 123) == "270123"
    assert vouchers.format_voucher(2026, 12345) == "2612345"  # a year past 9,999 simply gets longer
    with get_db_context() as db:
        a = vouchers.next_voucher_number(db, datetime(2041, 12, 31))
        b = vouchers.next_voucher_number(db, datetime(2041, 12, 31))
        c = vouchers.next_voucher_number(db, datetime(2042, 1, 1))
        db.commit()
    assert (a, b, c) == ("410001", "410002", "420001")


def test_a_rolled_back_approval_gives_its_number_back(app_client):
    with get_db_context() as db:
        first = vouchers.next_voucher_number(db, datetime(2043, 5, 1))
        db.commit()
    with get_db_context() as db:
        vouchers.next_voucher_number(db, datetime(2043, 5, 1))
        db.rollback()
    with get_db_context() as db:
        again = vouchers.next_voucher_number(db, datetime(2043, 5, 1))
        db.commit()
    assert (first, again) == ("430001", "430002")


def test_concurrent_approvals_never_share_a_number(app_client):
    taken, errors = [], []

    def worker():
        try:
            with get_db_context() as db:
                taken.append(vouchers.next_voucher_number(db, datetime(2044, 3, 3)))
                db.commit()
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(repr(exc))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert sorted(taken) == [f"44{n:04d}" for n in range(1, 9)]


# ── bills ────────────────────────────────────────────────────────────────────
def test_a_bill_approved_when_created_gets_a_voucher_and_a_draft_does_not(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Voucher Vendor One")
    bill = create_approved(app_client, admin_cookies, vid, "VV-1", issue_date="2026-02-02")
    assert bill["voucher_number"] and len(bill["voucher_number"]) >= 6
    nxt = create_approved(app_client, admin_cookies, vid, "VV-2", issue_date="2026-02-03")
    assert int(nxt["voucher_number"]) == int(bill["voucher_number"]) + 1

    maker = make_maker()
    draft = create_draft(app_client, maker, vid, "VV-3", issue_date="2026-02-04")
    assert draft["voucher_number"] is None
    submitted = app_client.post(f"{BASE}/{draft['id']}/submit", cookies=maker).json()
    assert submitted["status"] == "pending_approval" and submitted["voucher_number"] is None


def test_the_voucher_is_taken_when_the_decision_is_approve_not_reject(app_client, admin_cookies):
    maker, approver = make_maker(), make_approver()
    vid = make_vendor(app_client, admin_cookies, "Voucher Vendor Two")
    rejected_draft = create_draft(app_client, maker, vid, "VR-1", issue_date="2026-03-02")
    app_client.post(f"{BASE}/{rejected_draft['id']}/submit", cookies=maker)
    rej = app_client.post(f"{BASE}/{rejected_draft['id']}/approve", json={"decision": "reject", "comment": "no"}, cookies=approver).json()
    assert rej["status"] == "rejected" and rej["voucher_number"] is None

    draft = create_draft(app_client, maker, vid, "VR-2", issue_date="2026-03-03")
    app_client.post(f"{BASE}/{draft['id']}/submit", cookies=maker)
    ok = app_client.post(f"{BASE}/{draft['id']}/approve", json={"decision": "approve"}, cookies=approver).json()
    assert ok["status"] == "approved" and ok["voucher_number"]
    # a payment on the approved bill shares its voucher: the bill keeps the same number
    acc = make_account(app_client, admin_cookies, "Voucher Pay Acc", number="VCH-0001", balance=50000.0)
    from bill_test_helpers import pay
    assert pay(app_client, admin_cookies, draft["id"], acc, 1000.0).status_code in (200, 201)
    assert app_client.get(f"{BASE}/{draft['id']}", cookies=admin_cookies).json()["voucher_number"] == ok["voucher_number"]


def test_a_bill_sent_back_and_approved_again_keeps_its_first_voucher(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Voucher Vendor Three")
    bill = create_approved(app_client, admin_cookies, vid, "VK-1", issue_date="2026-04-02")
    first = bill["voucher_number"]
    with get_db_context() as db:  # send it back to review as an edit by a non-approver does
        from finance.models import BillDB
        row = db.get(BillDB, bill["id"])
        row.status, row.approval_status = "pending_approval", "pending"
        db.commit()
    again = approve_existing(app_client, admin_cookies, bill["id"])
    assert again["status"] == "approved" and again["voucher_number"] == first


def test_the_client_cannot_set_the_voucher_and_a_subscription_bill_has_none(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Voucher Vendor Four")
    body = {"vendor_id": vid, "issue_date": "2026-05-02", "due_date": "2026-06-02", "currency": "USD", "category": "Operations",
            "lines": [{"description": "x", "quantity": 1, "unit_price": 5.0, "line_total": 5.0}], "voucher_number": "269999"}
    assert app_client.post(BASE, json=body, cookies=admin_cookies).status_code == 422
    assert vouchers.is_exempt_number("SUB-GOOGLECLOUD-2026-01") is True
    assert vouchers.is_exempt_number("BILL-2026-0001") is False and vouchers.is_exempt_number(None) is False


def test_search_finds_a_bill_by_its_voucher(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Voucher Vendor Five")
    bill = create_approved(app_client, admin_cookies, vid, "VS-1", issue_date="2026-06-02")
    found = app_client.get(BASE, params={"search": bill["voucher_number"]}, cookies=admin_cookies).json()
    assert bill["id"] in [b["id"] for b in found]


# ── payroll ──────────────────────────────────────────────────────────────────
def _run_with_lines(label, kinds):
    with get_db_context() as db:
        run = PayrollRunDB(period_label=label, period_start=f"{label}-01", period_end=f"{label}-28", status="draft", created_by="maker@x.test")
        db.add(run)
        db.flush()
        for n, kind in enumerate(kinds):
            db.add(PayrollLineDB(payroll_run_id=run.id, employee_id=2, employee_name="E", compensation_type=kind,
                                 net_pay=100.0 + n))
        db.commit()
        return run.id


@pytest.mark.parametrize("label,kinds,expect", [
    ("2045-01", ["internal_usd_cash", "external_usd"], True),
    ("2045-02", ["external_usd"], False),
])
def test_payroll_run_voucher_only_when_it_pays_internal_salaries(app_client, label, kinds, expect):
    run_id = _run_with_lines(label, kinds)
    with get_db_context() as db:
        out = PayrollService(db).approve_run(run_id, user_email="approver@hrflow.test", allow_self_approval=True)
    assert bool(out["voucher_number"]) is expect


# ── statutory remittances and insurance claims ───────────────────────────────
def test_each_statutory_remittance_gets_its_own_voucher(app_client, admin_cookies):
    acc = make_account(app_client, admin_cookies, "Voucher Statutory Acc", number="VCH-0002", balance=90000.0)
    obl = app_client.post("/api/finance/statutory-obligations", json={
        "obligation_type": "withholding_tax", "period": "2026-08", "amount_accrued": 1000.0, "due_date": "2026-09-10", "currency": "USD"},
        cookies=admin_cookies).json()
    seen = []
    for amount in (400.0, 600.0):
        res = app_client.post(f"/api/finance/statutory-obligations/{obl['id']}/settle", json={
            "amount": amount, "payment_date": "2026-09-05", "bank_account_id": acc, "currency": "USD"}, cookies=admin_cookies)
        assert res.status_code == 200, res.text
        seen = res.json()["voucher_numbers"]
    assert len(seen) == 2 and seen[0] != seen[1]


def test_an_insurance_claim_payment_gets_a_voucher_and_a_repayment_keeps_it(app_client, admin_cookies):
    from test_insurance_claim_payment import _account, _claim, _pay
    from services import insurance_claim_payment as svc
    acc = _account(app_client, admin_cookies, "Voucher Claims Acc", "VCH-CLM-1")
    cid = _claim(900.0)
    out = _pay(cid, acc)
    assert out["payment_voucher_number"]
    with get_db_context() as db:
        svc.reverse_claim_payment(db, cid, reason="wrong account", user_email="admin@hrflow.test")
    again = _pay(cid, acc)
    assert again["payment_voucher_number"] == out["payment_voucher_number"]


# ── migration 0085 ───────────────────────────────────────────────────────────
def test_migration_0085_adds_the_counter_and_columns_and_back(tmp_path):
    path = os.path.join(BE_DIR, "migrations", "versions", "0085_voucher_numbers.py")
    spec = importlib.util.spec_from_file_location("mig_0085", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'v.db'}")
    with engine.begin() as conn:
        for table in ("finance_bills", "finance_payroll_runs", "finance_payments", "insurance_claims"):
            conn.execute(sa.text(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)"))
            conn.execute(sa.text(f"INSERT INTO {table} (id) VALUES (1)"))

    def run(fn):
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                fn()

    run(mod.upgrade)
    insp = sa.inspect(engine)
    assert "finance_voucher_counters" in insp.get_table_names()
    for table, column, index in mod.TARGETS:
        assert column in {c["name"] for c in insp.get_columns(table)}
        assert index in {i["name"] for i in insp.get_indexes(table)}
    with engine.begin() as conn:  # nothing is backfilled; the unique index covers every non-empty number
        assert conn.execute(sa.text("SELECT COUNT(*) FROM finance_bills WHERE voucher_number IS NOT NULL")).scalar() == 0
        conn.execute(sa.text("INSERT INTO finance_bills (id, voucher_number) VALUES (2, '260001')"))
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            conn.execute(sa.text("INSERT INTO finance_bills (id, voucher_number) VALUES (3, '260001')"))
    run(mod.upgrade)  # idempotent
    run(mod.downgrade)
    insp = sa.inspect(engine)
    assert "finance_voucher_counters" not in insp.get_table_names()
    assert "voucher_number" not in {c["name"] for c in insp.get_columns("finance_bills")}
