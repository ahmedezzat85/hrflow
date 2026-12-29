"""BIL-3a: every save of an invoice or a receipt that belongs to a billing request sends `billing.state`, and never
fails the save. Made-up data only."""
import os
import threading

import pytest

pytest.importorskip("platform_kit")

from invoice_test_helpers import BASE, make_account, receipt  # noqa: E402
from test_billing_requests import _matched, _message, _receive, _states, _stored, make  # noqa: E402,F401
from test_record_changes import BE, _writes_around_the_session  # noqa: E402
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on  # noqa: E402,F401

NUMBER = "INV-EXAMPLE-3A"


def _drafted(make, **customer):  # noqa: F811
    """A request and its draft: (message, invoice)."""
    payer, _customer = _matched(make, **customer)
    message = _message(payer)
    _receive(make, message)
    return message, _stored(make, message)[1]


def _ok(answer, *codes):
    assert answer.status_code in (codes or (200, 201)), answer.text
    return answer.json()


def _issued(make, client, cookies, **customer):  # noqa: F811
    message, invoice = _drafted(make, **customer)
    _ok(client.put(f"{BASE}/{invoice.id}", json={"invoice_number": f"{NUMBER}-{invoice.id}"}, cookies=cookies))
    _ok(client.post(f"{BASE}/{invoice.id}/send", cookies=cookies))
    return message, _stored(make, message)[1]


def _last(make, message):  # noqa: F811
    states = _states(make, message)
    versions = [version for version, _ in states]
    assert len(set(versions)) == len(versions)  # never two states under one version
    return max(states, key=lambda one: one[0])[1]


def test_making_a_draft_sends_one_state(make):  # noqa: F811
    message, _invoice = _drafted(make)
    assert [(version, state["invoice"]["status"]) for version, state in _states(make, message)] == [(1, "draft")]


def test_issue_receipts_reversal_and_payment_again(make, app_client, admin_cookies):  # noqa: F811
    message, invoice = _issued(make, app_client, admin_cookies)
    state = _last(make, message)
    assert state["invoice"]["status"] == "sent" and state["invoice"]["number"] == invoice.invoice_number
    total = invoice.total
    account = make_account(app_client, admin_cookies, currency=invoice.currency)

    part = _ok(receipt(app_client, admin_cookies, invoice.id, account, 100.0, currency=invoice.currency,
                       date="2026-09-10", reference="R1"))
    state = _last(make, message)
    assert (state["invoice"]["status"], state["invoice"]["paid"]) == ("partially_paid", "100.00")

    rest = _ok(receipt(app_client, admin_cookies, invoice.id, account, round(total - 100, 2), currency=invoice.currency,
                       date="2026-09-20", reference="R2"))
    state = _last(make, message)
    assert (state["invoice"]["status"], state["invoice"]["open"]) == ("paid", "0.00")
    assert [p["date"] for p in state["payments"]] == ["2026-09-10", "2026-09-20"]

    _ok(app_client.post(f"{BASE}/{invoice.id}/payments/{rest['id']}/reverse", cookies=admin_cookies))
    state = _last(make, message)
    assert state["invoice"]["status"] == "partially_paid"
    assert [p["reversed"] for p in state["payments"]] == [False, True] and state["payments"][0]["id"] == str(part["id"])

    _ok(receipt(app_client, admin_cookies, invoice.id, account, round(total - 100, 2), currency=invoice.currency,
                date="2026-09-25", reference="R3"))
    assert _last(make, message)["invoice"]["status"] == "paid"


def test_withheld_tax_counts_as_paid(make, app_client, admin_cookies):  # noqa: F811
    message, invoice = _issued(make, app_client, admin_cookies, withholding_tax_rate=5)
    assert invoice.withholding_tax_rate == 5
    kept = round(invoice.subtotal * 0.05, 2)
    assert kept > 0
    account = make_account(app_client, admin_cookies, currency=invoice.currency)
    paid = receipt(app_client, admin_cookies, invoice.id, account, round(invoice.total - kept, 2),
                   currency=invoice.currency, withheld_amount=kept)
    assert paid.status_code == 201, paid.text
    state = _last(make, message)
    assert state["invoice"]["status"] == "paid" and state["invoice"]["open"] == "0.00"
    assert state["invoice"]["withheld"] == f"{kept:.2f}"


def test_a_bank_statement_line_linked_to_the_invoice_is_seen(make, app_client, admin_cookies):  # noqa: F811
    message, invoice = _issued(make, app_client, admin_cookies)
    account = make_account(app_client, admin_cookies, currency=invoice.currency)
    _ok(app_client.post(f"/api/finance/accounts/{account}/transactions", cookies=admin_cookies, json={
        "date": "2026-09-12", "amount": invoice.total, "direction": "in", "currency": invoice.currency,
        "description": "Made-up statement line", "linked_invoice_id": invoice.id}))
    state = _last(make, message)
    assert state["invoice"]["status"] == "paid" and state["payments"][0]["recorded_by"]


def test_a_void_is_sent_also_after_a_refusal(make, app_client, admin_cookies):  # noqa: F811
    from finance.models import BillingRequestDB

    message, invoice = _issued(make, app_client, admin_cookies)
    with make() as db:  # as BIL-2a's refusal leaves it
        row = db.query(BillingRequestDB).filter(BillingRequestDB.request_id == message["record_id"]).one()
        row.state, row.closed_by_name, row.closed_reason = "refused", "Example Accountant", "Made-up reason"
        db.commit()
    _ok(app_client.delete(f"{BASE}/{invoice.id}", cookies=admin_cookies))
    state = _last(make, message)
    assert state["state"] == "refused" and state["invoice"]["status"] == "void" and state["invoice"]["open"] == "0.00"


def test_a_save_that_changes_nothing_sent_sends_nothing(make, app_client, admin_cookies):  # noqa: F811
    message, invoice = _issued(make, app_client, admin_cookies)
    before = len(_states(make, message))
    _ok(app_client.put(f"{BASE}/{invoice.id}", json={"notes": "Made-up note"}, cookies=admin_cookies))
    assert len(_states(make, message)) == before


def test_an_ordinary_invoice_and_the_link_off_send_nothing(make, app_client, admin_cookies, monkeypatch):  # noqa: F811
    from config import Config
    from platform_link.models import PlatformOutbox

    message, invoice = _drafted(make)

    def sent():
        with make() as db:
            return db.query(PlatformOutbox).filter(PlatformOutbox.type == "billing.state").count()

    before = sent()
    customer = invoice.customer_id
    other = _ok(app_client.post(BASE, cookies=admin_cookies, json={
        "customer_id": customer, "invoice_number": "INV-ORDINARY-1", "issue_date": "2026-09-01",
        "due_date": "2026-09-30", "currency": "USD",
        "lines": [{"description": "Made-up", "quantity": 1, "unit_price": 10, "line_total": 10}]}))
    _ok(app_client.post(f"{BASE}/{other['id']}/send", cookies=admin_cookies))
    assert sent() == before

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", False)
    _ok(app_client.put(f"{BASE}/{invoice.id}", json={"invoice_number": "INV-OFF-1"}, cookies=admin_cookies))
    assert sent() == before and message


@pytest.mark.parametrize("breaks", ["finance.services.billing_requests.state_payload", "platform_link.link.send"])
def test_a_message_that_cannot_be_made_never_fails_the_save(make, app_client, admin_cookies, monkeypatch,  # noqa: F811
                                                            breaks):
    message, invoice = _issued(make, app_client, admin_cookies)
    before = _states(make, message)
    account = make_account(app_client, admin_cookies, currency=invoice.currency)

    def crash(*args, **kw):
        raise RuntimeError("made-up crash with secret value")

    from platform_link import billing_changes

    logged = []
    monkeypatch.setattr(breaks, crash)
    monkeypatch.setattr(billing_changes.log, "error", lambda text, *args: logged.append(text % args))
    _ok(receipt(app_client, admin_cookies, invoice.id, account, invoice.total, currency=invoice.currency))
    assert _stored(make, message)[1].status == "paid"
    assert _states(make, message) == before  # no half-written version either
    assert len(logged) == 1 and "RuntimeError" in logged[0] and "secret value" not in logged[0]


def test_two_receipts_at_once_get_two_versions_and_the_last_holds_both(pg):  # noqa: F811
    from finance.models import FinanceBankAccountDB, PaymentDB, SalesInvoiceDB

    message, invoice = _drafted(pg)
    with pg() as db:
        account = FinanceBankAccountDB(account_name="Made-up account", bank_name="Test Bank", account_number="1",
                                       currency=invoice.currency)
        db.add(account)
        db.commit()
        account_id = account.id
    start, failed = threading.Barrier(2), []

    def pay(amount):
        try:
            with pg() as db:
                db.add(PaymentDB(direction="incoming", related_invoice_id=invoice.id, amount=amount,
                                 currency=invoice.currency, payment_date="2026-09-15", bank_account_id=account_id))
                db.flush()
                start.wait(20)
                db.commit()
        except Exception as error:  # pragma: no cover
            failed.append(error)

    threads = [threading.Thread(target=pay, args=(amount,)) for amount in (10, 20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not failed
    assert _last(pg, message)["invoice"]["paid"] == "30.00"
    with pg() as db:
        assert db.get(SalesInvoiceDB, invoice.id) is not None


@pytest.mark.parametrize("second", ["receipt", "reversal"])
def test_receipts_and_reversals_of_one_invoice_wait_for_each_other(pg, monkeypatch, second):  # noqa: F811
    """The first holds its transaction open while the second starts: the status must still come out of both."""
    from finance.models import FinanceBankAccountDB, SalesInvoiceDB
    from finance.repositories.invoices_repository import InvoicesRepository
    from finance.repositories.ledger_repository import LedgerRepository
    from finance.revenue import ensure_sources
    from finance.seed_data import seed_finance_lookups

    message, invoice = _drafted(pg)
    half = round(invoice.total / 2, 2)
    with pg() as db:
        seed_finance_lookups(db)
        ensure_sources(db)  # as at start-up; made on first use they would commit a receipt half-way
        account = FinanceBankAccountDB(account_name="Made-up account", bank_name="Test Bank", account_number="1",
                                       currency=invoice.currency)
        db.add(account)
        db.get(SalesInvoiceDB, invoice.id).status = "sent"
        db.commit()
        account_id = account.id

    def pay(amount, reference):
        with pg() as db:
            return InvoicesRepository(db).record_payment({
                "related_invoice_id": invoice.id, "amount": amount, "payment_date": "2026-09-15",
                "bank_account_id": account_id, "reference": reference}).id

    def reverse(payment_id):
        with pg() as db:
            InvoicesRepository(db).reverse_payment(invoice.id, payment_id)

    earlier = pay(half, "R1") if second == "reversal" else None
    held, release, failed = threading.Event(), threading.Event(), []
    recalculate = LedgerRepository.recalculate_account_running_balances

    def pause(self, *args, **kw):
        result = recalculate(self, *args, **kw)
        if threading.current_thread().name == "first":
            held.set()
            release.wait(10)
        return result

    monkeypatch.setattr(LedgerRepository, "recalculate_account_running_balances", pause)

    def run(act, *args):
        try:
            act(*args)
        except Exception as error:  # pragma: no cover
            failed.append(error)

    first = threading.Thread(target=run, args=(pay, round(invoice.total - half, 2), "R2"), name="first")
    other = threading.Thread(target=run, args=(reverse, earlier) if second == "reversal" else (pay, half, "R3"))
    first.start()
    assert held.wait(20)
    other.start()
    other.join(2)  # without the lock it would finish here, on receipts that are out of date
    release.set()
    first.join(30)
    other.join(30)
    assert not failed, failed
    state = _last(pg, message)["invoice"]
    if second == "receipt":
        assert (state["status"], state["open"]) == ("paid", "0.00")
    else:
        assert (state["status"], state["open"]) == ("partially_paid", f"{half:.2f}")


def test_no_code_changes_invoices_or_receipts_around_the_session(monkeypatch):
    """Bulk statements and direct SQL skip platform_link/billing_changes.py, so Contracts would never hear of them."""
    import test_record_changes as check

    monkeypatch.setattr(check, "MODELS", {"SalesInvoiceDB", "PaymentDB"})
    monkeypatch.setattr(check, "WRITE_SQL", check.re.compile(
        r"(?i)\b(?:insert\s+into|update|delete\s+from)\s+(?:finance_sales_invoices|finance_payments)\b"))
    assert _writes_around_the_session("db.query(PaymentDB).filter(PaymentDB.id == 1).update({'amount': 1})")
    found = {}
    for folder, dirs, files in os.walk(BE):
        dirs[:] = [d for d in dirs if d not in ("tests", "migrations", "__pycache__", "venv", ".venv", "node_modules")]
        for name in files:
            if name.endswith(".py"):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as fh:
                    lines = _writes_around_the_session(fh.read())
                if lines:
                    found[os.path.relpath(path, BE).replace(os.sep, "/")] = lines
    assert found == {}, found
