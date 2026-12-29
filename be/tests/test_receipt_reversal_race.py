"""
be/tests/test_receipt_reversal_race.py
Two reversals of one receipt at the same moment: the receipt and its Stripe fee go back once. A row lock decides this,
so it runs on a throwaway PostgreSQL database (SQLite has no row locks); made-up data only.
"""
import os
import threading
import time
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def pg(app_client):  # app_client: every model is registered
    admin = os.environ.get("HRFLOW_TEST_PG_ADMIN_URL")
    if not admin:
        pytest.skip("set HRFLOW_TEST_PG_ADMIN_URL to a local test PostgreSQL to run this")
    from db import Base

    name = f"hrflow_reversal_race_{uuid.uuid4().hex[:8]}"
    admin_engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(admin.rsplit("/", 1)[0] + f"/{name}", connect_args={"options": "-c lock_timeout=20000"})
    try:
        Base.metadata.create_all(engine)
        yield sessionmaker(bind=engine, autoflush=False)
    finally:
        engine.dispose()
        with admin_engine.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()


def _stripe_receipt(make):
    from finance.models import CustomerDB, FinanceBankAccountDB, SalesInvoiceDB
    from finance.repositories.invoices_repository import InvoicesRepository
    from finance.seed_data import seed_finance_lookups

    with make() as db:
        seed_finance_lookups(db)
        account = FinanceBankAccountDB(account_name="Made Up", bank_name="Test Bank", account_number="1",
                                       currency="USD", account_type="bank", opening_balance=500.0)
        customer = CustomerDB(name="Made Up Client")
        db.add_all([account, customer])
        db.flush()
        invoice = SalesInvoiceDB(customer_id=customer.id, invoice_number="INV-RACE", issue_date="2025-03-01",
                                 due_date="2025-03-31", currency="USD", subtotal=1000.0, total=1000.0, status="sent")
        db.add(invoice)
        db.commit()
        payment = InvoicesRepository(db).record_payment(dict(
            related_invoice_id=invoice.id, amount=1000.0, payment_date="2025-03-10", bank_account_id=account.id,
            paid_by="stripe_link", stripe_fee=29.3))
        return account.id, invoice.id, payment.id


def _someone_waits_for_a_lock(make, within=10.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        with make() as db:
            if db.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                               "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'")).scalar():
                return True
        time.sleep(0.05)
    return False


def test_two_reversals_at_once_reverse_the_receipt_and_fee_once(pg):
    from finance.models import FinanceBankAccountDB, LedgerTransactionDB
    from finance.repositories.invoices_repository import InvoicesRepository

    account_id, invoice_id, payment_id = _stripe_receipt(pg)
    first_at_commit, first_may_commit = threading.Event(), threading.Event()
    results = {}

    def reverse(name, hold):
        with pg() as db:
            if hold:
                commit = db.commit

                def held_commit():
                    first_at_commit.set()
                    first_may_commit.wait(30)
                    commit()
                db.commit = held_commit
            try:
                InvoicesRepository(db).reverse_payment(invoice_id, payment_id, reason="twice", reversal_date="2025-03-12")
                results[name] = "reversed"
            except ValueError as refused:
                results[name] = str(refused)
                db.rollback()

    first = threading.Thread(target=reverse, args=("first", True))
    first.start()
    assert first_at_commit.wait(30)
    second = threading.Thread(target=reverse, args=("second", False))
    second.start()
    waited = _someone_waits_for_a_lock(pg)
    first_may_commit.set()
    first.join(30)
    second.join(30)

    assert waited
    assert results["first"] == "reversed" and "already been reversed" in results["second"], results
    with pg() as db:
        sources = sorted(s for (s,) in db.query(LedgerTransactionDB.source).filter(LedgerTransactionDB.account_id == account_id))
        assert sources == ["fee", "fee_reversal", "invoice_payment", "payment_reversal"]
        assert db.get(FinanceBankAccountDB, account_id).current_balance == 500.0
