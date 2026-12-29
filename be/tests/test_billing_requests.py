"""BIL-1c: `billing.requested` is stored once and, for a matched payer, becomes a draft invoice. Made-up data only."""
import copy
import json
import logging
import threading
import uuid
from datetime import date, datetime, timedelta

import pytest

pytest.importorskip("platform_kit")

from platform_kit import messages as kit  # noqa: E402
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on, support  # noqa: E402,F401


@pytest.fixture()
def make(link_on, monkeypatch):  # noqa: F811
    from config import Config
    from db import get_session_factory
    from platform_link import access_changed

    monkeypatch.setattr(access_changed, "deliver", lambda ids: None)
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    return get_session_factory()


def _message(payer_id=None, request_id=None, record_version=1, lines=None, **payload):
    """The contract's example with fresh ids."""
    data = copy.deepcopy(kit.example("billing.requested.v1"))
    data |= {"id": str(uuid.uuid4()), "record_id": request_id or str(uuid.uuid4()), "record_version": record_version}
    data["payload"]["payer"]["id"] = payer_id or str(uuid.uuid4())
    if lines is not None:
        line = data["payload"]["lines"][0]
        data["payload"]["lines"] = [line | {"agreement_line_id": str(uuid.uuid4())} | changes for changes in lines]
    data["payload"] |= payload
    return data


def _again(message):
    return message | {"id": str(uuid.uuid4())}


def _receive(make, message):
    """What the receiving route does, in one transaction."""
    from platform_link import link
    from platform_link.models import PlatformInbox, PlatformRecordVersion

    envelope = kit.Envelope.from_dict(message)
    with make() as db:
        outcome = kit.receive(db, PlatformInbox, PlatformRecordVersion, envelope,
                              link.HANDLERS[("billing.requested", 1)])
        if outcome != kit.APPLIED:
            link.ON_REPEAT[("billing.requested", 1)](db, envelope)
        db.commit()
    return outcome


def _matched(make, **customer_fields):
    """A made-up customer and a payer already matched to it: returns (payer id, customer id)."""
    from finance.models import CustomerDB, PayerMatchDB

    payer = str(uuid.uuid4())
    with make() as db:
        customer = CustomerDB(name=f"Example {payer[:8]}", **customer_fields)
        db.add(customer)
        db.flush()
        db.add(PayerMatchDB(source="support", payer_id=payer, customer_id=customer.id, matched_by="Example Accountant"))
        db.commit()
        return payer, customer.id


def _product(make, **fields):
    from finance.models import ProductDB

    with make() as db:
        product = ProductDB(name="Example Viewer", code=uuid.uuid4().hex[:10], product_type="support",
                            default_currency="USD", **fields)
        db.add(product)
        db.commit()
        return product.id, product.public_id


def _stored(make, message):
    """(request row, its invoice or None with lines loaded)."""
    from finance.models import BillingRequestDB

    with make() as db:
        rows = db.query(BillingRequestDB).filter(BillingRequestDB.request_id == message["record_id"]).all()
        assert len(rows) <= 1
        if not rows:
            return None, None
        row = rows[0]
        if row.invoice is not None:
            row.invoice.lines, row.invoice.payments
        return row, row.invoice


def _states(make, message):
    """The billing.state messages of a request, oldest first. Each follows its contract."""
    from platform_link.models import PlatformOutbox

    with make() as db:
        rows = (db.query(PlatformOutbox)
                .filter(PlatformOutbox.record_id == message["record_id"], PlatformOutbox.type == "billing.state")
                .order_by(PlatformOutbox.created_at).all())
        for r in rows:
            kit.Envelope.from_dict(r.envelope("hrflow").to_dict())
            assert r.destination == "support"
        return [(r.record_version, r.payload) for r in rows]


def _invoices_of(make, customer_id):
    from finance.models import SalesInvoiceDB

    with make() as db:
        return db.query(SalesInvoiceDB).filter(SalesInvoiceDB.customer_id == customer_id).count()


@pytest.mark.parametrize("currency,vat", [("USD", 0), ("EGP", 14)])
def test_a_matched_payer_gets_a_draft(make, currency, vat):
    payer, customer = _matched(make, payment_terms_days=45, withholding_tax_rate=3)
    product_id, public_id = _product(make)
    message = _message(payer, currency=currency, lines=[
        {"product_id": public_id, "amount": "1000.00", "description": "Example Viewer support, Example Hospital, A, 2027"},
        {"product_id": public_id, "amount": "250.50", "description": "Example Viewer support, Example Hospital, B, 2027"},
    ])
    assert _receive(make, message) == "applied"

    row, invoice = _stored(make, message)
    today = datetime.utcnow().date()
    assert row.state == "drafted" and row.version == 1
    assert invoice.invoice_number == f"DRAFT-{row.id}"
    assert (invoice.status, invoice.currency, invoice.customer_id) == ("draft", currency, customer)
    assert date.fromisoformat(invoice.issue_date) == today
    assert date.fromisoformat(invoice.due_date) == today + timedelta(days=45)
    assert (invoice.vat_rate, invoice.withholding_tax_rate, invoice.subtotal) == (vat, 3, 1250.5)
    assert invoice.total == round(1250.5 * (1 + vat / 100), 2)
    assert sorted((ln.description[-7:], ln.quantity, ln.unit_price, ln.product_id) for ln in invoice.lines) == [
        ("A, 2027", 1, 1000.0, product_id), ("B, 2027", 1, 250.5, product_id)]

    [(version, state)] = _states(make, message)
    total = f"{invoice.total:.2f}"
    assert version == 1 and state["state"] == "drafted" and state["payments"] == []
    assert state["invoice"] == {
        "number": invoice.invoice_number, "status": "draft", "issue_date": invoice.issue_date,
        "due_date": invoice.due_date, "currency": currency, "total": total, "paid": "0.00", "withheld": "0.00",
        "open": total}


def test_an_unmatched_payer_waits_without_an_invoice(make):
    from finance.models import SalesInvoiceDB

    with make() as db:
        before = db.query(SalesInvoiceDB).count()
    message = _message()
    assert _receive(make, message) == "applied"
    row, invoice = _stored(make, message)
    assert (row.state, invoice, row.request) == ("waiting_payer", None, message["payload"])
    assert _states(make, message) == [(1, {"state": "waiting_payer", "refusal": None, "invoice": None,
                                           "payments": [], "previous_numbers": []})]
    with make() as db:
        assert db.query(SalesInvoiceDB).count() == before


def test_a_request_to_link_an_existing_invoice_waits_and_makes_nothing(make):
    payer, customer = _matched(make)
    message = _message(payer, kind="existing_invoice", existing_invoice_number="INV-EXAMPLE-1")
    _receive(make, message)
    assert _stored(make, message)[0].state == "waiting_link"
    assert _invoices_of(make, customer) == 0


def test_the_same_message_twice_and_a_repeat_after_a_void_change_nothing(make, admin_cookies, link_on):  # noqa: F811
    payer, customer = _matched(make)
    message = _message(payer)
    _receive(make, message)
    first = _states(make, message)[0]

    assert _receive(make, message) == "duplicate"
    assert _receive(make, _again(message)) == "stale"
    assert _receive(make, _again(message) | {"record_version": 2}) == "applied"
    assert _invoices_of(make, customer) == 1 and _stored(make, message)[0].version == 1
    assert _states(make, message) == [first] * 4  # answered the same every time

    row, invoice = _stored(make, message)
    from db import get_db_context
    from finance.repositories.invoices_repository import InvoicesRepository
    from finance.services.invoices_service import InvoicesService

    with get_db_context() as db:
        InvoicesService(InvoicesRepository(db)).void_invoice(invoice.id, reason="Made-up reason")
    _receive(make, _again(message) | {"record_version": 3})
    assert _invoices_of(make, customer) == 1
    after, voided = _stored(make, message)
    # The void itself is sent (BIL-3a), under the next version; the repeat answers that same state.
    assert (after.state, after.version, voided.id, voided.status) == ("drafted", 2, invoice.id, "void")
    version, state = _states(make, message)[-1]
    assert version == 2 and state["invoice"]["status"] == "void" and state["invoice"]["open"] == "0.00"


def test_an_unknown_or_archived_product_keeps_its_description(make):
    payer, _customer = _matched(make)
    archived_id, archived = _product(make, is_active=False)
    message = _message(payer, lines=[{"product_id": str(uuid.uuid4()), "description": "Unknown product line"},
                                     {"product_id": archived, "description": "Archived product line"}])
    _receive(make, message)
    _row, invoice = _stored(make, message)
    assert {ln.description: ln.product_id for ln in invoice.lines} == {
        "Unknown product line": None, "Archived product line": archived_id}


def test_draft_numbers_skip_ones_typed_by_hand(make):
    from finance.models import BillingRequestDB, SalesInvoiceDB
    from sqlalchemy import func

    payer, customer = _matched(make)
    with make() as db:
        nxt = (db.query(func.max(BillingRequestDB.id)).scalar() or 0) + 1
        taken = {n for (n,) in db.query(SalesInvoiceDB.invoice_number)}
        for n in (nxt, nxt + 1):
            if f"DRAFT-{n}" not in taken:
                db.add(SalesInvoiceDB(customer_id=customer, invoice_number=f"DRAFT-{n}", issue_date="2027-01-01",
                                      due_date="2027-01-31"))
        db.commit()
    first, second = _message(payer), _message(payer)
    _receive(make, first)
    _receive(make, second)
    numbers = [_stored(make, m)[1].invoice_number for m in (first, second)]
    assert numbers == [f"DRAFT-{nxt + 2}", f"DRAFT-{nxt + 3}"]


def test_a_draft_counts_as_no_money(make, link_on, admin_cookies):  # noqa: F811
    from fastapi.testclient import TestClient

    import main

    payer, customer = _matched(make)
    message = _message(payer)
    _receive(make, message)
    _row, invoice = _stored(make, message)
    client = TestClient(main.app)
    listed = client.get(f"/api/finance/invoices?customer_id={customer}", cookies=admin_cookies).json()
    assert [(i["invoice_number"], i["status"], i["payment_status"]) for i in listed] == [
        (invoice.invoice_number, "draft", "unpaid")]
    waiting = client.get(f"/api/finance/invoices?customer_id={customer}&status=awaiting_payment",
                         cookies=admin_cookies).json()
    assert waiting == []
    from db import get_db_context
    from finance.services.vat_statutory_sync import VAT_INVOICE_STATUSES

    assert invoice.status not in VAT_INVOICE_STATUSES
    with get_db_context() as db:
        from models_db import AuditLogDB

        entry = db.query(AuditLogDB).filter(AuditLogDB.action == "invoice.created",
                                            AuditLogDB.target_id == str(invoice.id)).one()
        assert entry.actor_email == "Contracts"


@pytest.mark.parametrize("breaks_at", ["finance.services.billing_requests.send_state",
                                       "finance.repositories.invoices_repository.InvoicesRepository._compute_totals"])
def test_a_crash_leaves_neither_request_nor_invoice(make, monkeypatch, breaks_at):
    payer, customer = _matched(make)
    message = _message(payer)

    def crash(*args, **kw):
        raise RuntimeError("made-up crash")

    monkeypatch.setattr(breaks_at, crash)
    with pytest.raises(RuntimeError):
        _receive(make, message)
    assert _stored(make, message) == (None, None) and _invoices_of(make, customer) == 0
    assert _states(make, message) == []


def test_the_message_is_taken_on_the_internal_route(make, link_on):  # noqa: F811
    payer, customer = _matched(make)
    message = _message(payer)
    for message_sent, outcome in ((message, "applied"), (message, "duplicate")):
        answer = link_on.post("/internal/v1/messages", json=message_sent, headers=support.headers("hrflow"))
        assert answer.status_code == 200 and answer.json()["outcome"] == outcome
    assert _invoices_of(make, customer) == 1 and len(_states(make, message)) == 2


# ---- PostgreSQL ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("same_message", [True, False])
def test_two_workers_at_once_make_one_draft(pg, same_message):  # noqa: F811
    payer, customer = _matched(pg)
    message = _message(payer)
    copies = [message, message if same_message else _again(message)]
    start, outcomes = threading.Barrier(2), []

    def run(data):
        start.wait()
        outcomes.append(_receive(pg, data))

    threads = [threading.Thread(target=run, args=(c,)) for c in copies]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(outcomes) == ["applied", "duplicate" if same_message else "stale"]
    assert _invoices_of(pg, customer) == 1
    first, second = _states(pg, message)
    assert first == second


def test_two_requests_at_once_get_their_own_numbers(pg):  # noqa: F811
    payer, customer = _matched(pg)
    messages = [_message(payer), _message(payer)]
    start = threading.Barrier(2)

    def run(data):
        start.wait()
        _receive(pg, data)

    threads = [threading.Thread(target=run, args=(m,)) for m in messages]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    numbers = {_stored(pg, m)[1].invoice_number for m in messages}
    assert len(numbers) == 2 and _invoices_of(pg, customer) == 2


def test_a_crash_after_the_invoice_is_retried_cleanly_on_postgresql(pg, monkeypatch):  # noqa: F811
    payer, customer = _matched(pg)
    message = _message(payer)
    with monkeypatch.context() as broken:
        def crash(*args, **kw):
            raise RuntimeError("made-up crash")

        broken.setattr("finance.services.billing_requests.send_state", crash)
        with pytest.raises(RuntimeError):
            _receive(pg, message)
    assert _stored(pg, message) == (None, None) and _invoices_of(pg, customer) == 0
    assert _receive(pg, message) == "applied"  # nothing of the failed try is left
    assert _invoices_of(pg, customer) == 1


def test_a_number_taken_at_the_same_moment_is_passed_over(make, monkeypatch):
    from finance.models import BillingRequestDB, SalesInvoiceDB
    from finance.repositories.invoices_repository import InvoicesRepository
    from sqlalchemy import func

    payer, customer = _matched(make)
    with make() as db:
        number = f"DRAFT-{(db.query(func.max(BillingRequestDB.id)).scalar() or 0) + 1}"
        if db.query(SalesInvoiceDB).filter(SalesInvoiceDB.invoice_number == number).first() is None:
            db.add(SalesInvoiceDB(customer_id=customer, invoice_number=number, issue_date="2027-01-01",
                                  due_date="2027-01-31"))
            db.commit()
    monkeypatch.setattr(InvoicesRepository, "get_by_number", lambda self, n: None)  # not seen before it is written
    message = _message(payer)
    assert _receive(make, message) == "applied"
    row, invoice = _stored(make, message)
    assert invoice.invoice_number == f"DRAFT-{row.id + 1}" and row.state == "drafted"


# ---- a DRAFT- number is never issued ---------------------------------------------------------------------------------

def _client():
    from fastapi.testclient import TestClient

    import main

    return TestClient(main.app)


def test_a_draft_from_a_request_is_issued_only_under_its_own_number(make, link_on, admin_cookies):  # noqa: F811
    payer, _customer = _matched(make)
    message = _message(payer)
    _receive(make, message)
    _row, invoice = _stored(make, message)
    client, url = _client(), f"/api/finance/invoices/{invoice.id}"

    refused = client.post(f"{url}/send", cookies=admin_cookies)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "draft_number"
    assert _stored(make, message)[1].status == "draft"

    number = f"INV-EXAMPLE-{uuid.uuid4().hex[:8]}"
    assert client.put(url, cookies=admin_cookies, json={"invoice_number": number}).status_code == 200
    sent = client.post(f"{url}/send", cookies=admin_cookies)
    assert sent.status_code == 200 and sent.json()["status"] == "sent"


@pytest.mark.parametrize("number", ["draft-{}", "  Draft-{}", "\tDRAFT-{}"])
def test_a_draft_number_is_refused_in_any_case_and_with_leading_spaces(make, link_on, admin_cookies, number):  # noqa: F811
    from finance.models import SalesInvoiceDB

    _payer, customer = _matched(make)
    with make() as db:  # written directly: the screen and the importer trim what is typed
        invoice = SalesInvoiceDB(customer_id=customer, invoice_number=number.format(uuid.uuid4().hex[:8]),
                                 issue_date="2027-01-01", due_date="2027-01-31")
        db.add(invoice)
        db.commit()
        invoice_id = invoice.id
    refused = _client().post(f"/api/finance/invoices/{invoice_id}/send", cookies=admin_cookies)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "draft_number"


def test_money_cannot_move_a_draft_on(make, link_on, admin_cookies):  # noqa: F811
    """Receipts and ledger entries linked to an invoice (also statement matching) share one settlement path."""
    from finance.models import FinanceBankAccountDB
    from finance.services.settlement_service import SettlementService
    from finance import invoice_status

    payer, _customer = _matched(make)
    message = _message(payer)
    _receive(make, message)
    _row, invoice = _stored(make, message)
    with make() as db:
        account = db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.currency == "USD").first()
        account_id = account.id if account else 0
        with pytest.raises(invoice_status.InvalidInvoiceTransition):
            SettlementService(db).settle_invoice(invoice_id=invoice.id, amount=10, payment_date="2027-01-02",
                                                 bank_account_id=account_id)
    paid = _client().post(f"/api/finance/invoices/{invoice.id}/payments", cookies=admin_cookies, json={
        "direction": "incoming", "amount": 10, "currency": "USD", "payment_date": "2027-01-02",
        "bank_account_id": account_id or 1, "method": "bank_transfer"})
    assert paid.status_code in (400, 409), paid.text
    assert _stored(make, message)[1].status == "draft"


# ---- data that follows the contract and cannot make a draft ----------------------------------------------------------

@pytest.fixture()
def logged(caplog):
    """HRFlow's logger keeps its lines to itself, so the capture listens to it directly."""
    logger = logging.getLogger("hrflow")
    logger.addHandler(caplog.handler)
    yield caplog
    logger.removeHandler(caplog.handler)


def _post(client, message):
    return client.post("/internal/v1/messages", json=message, headers=support.headers("hrflow"))


@pytest.mark.parametrize("currency,lines,payload", [
    ("USD", [{"amount": "600000000000.00"}, {"amount": "600000000000.00"}], {}),
    ("EGP", [{"amount": "900000000000.00"}], {}),  # over only with VAT
    ("USD", [{"description": "Made-up\x00description"}], {}),
    ("USD", [{}], {"agreement_number": "C-\x00"}),
    ("USD", [{}], {"note": "half a character \ud800"}),
])
@pytest.mark.parametrize("matched", [True, False])
def test_a_request_that_can_never_be_drafted_is_refused_for_good(make, link_on, logged, matched,  # noqa: F811
                                                                  currency, lines, payload):
    payer, customer = _matched(make) if matched else (str(uuid.uuid4()), None)
    message = _message(payer, currency=currency, lines=lines, **payload)
    body = json.dumps(message)  # escapes a lone surrogate, as a sender's JSON would
    answer = link_on.post("/internal/v1/messages", content=body,
                          headers=support.headers("hrflow") | {"Content-Type": "application/json"})
    assert answer.status_code == 422, answer.text
    assert "message refused" in logged.text and "Example Distributor" not in logged.text
    assert _stored(make, message) == (None, None) and _states(make, message) == []
    if matched:  # the payer's other requests are not held up
        assert _receive(make, _message(payer)) == "applied"
        assert _invoices_of(make, customer) == 1


def test_the_largest_total_a_message_carries_is_drafted(make):
    payer, _customer = _matched(make)
    message = _message(payer, lines=[{"amount": "999999999999.99"}])
    _receive(make, message)
    assert _states(make, message)[0][1]["invoice"]["total"] == "999999999999.99"


@pytest.mark.parametrize("terms,days", [(10**9, 365), (-30, 0), (None, 30)])
def test_payment_terms_are_kept_in_range(make, terms, days):
    payer, _customer = _matched(make, payment_terms_days=terms)
    message = _message(payer)
    _receive(make, message)
    invoice = _stored(make, message)[1]
    assert date.fromisoformat(invoice.due_date) - date.fromisoformat(invoice.issue_date) == timedelta(days=days)


def test_a_number_the_service_finds_taken_is_passed_over(make, monkeypatch):
    from finance.models import BillingRequestDB, SalesInvoiceDB
    from finance.repositories.invoices_repository import InvoicesRepository
    from sqlalchemy import func

    payer, customer = _matched(make)
    with make() as db:
        number = f"DRAFT-{(db.query(func.max(BillingRequestDB.id)).scalar() or 0) + 1}"
        if db.query(SalesInvoiceDB).filter(SalesInvoiceDB.invoice_number == number).first() is None:
            db.add(SalesInvoiceDB(customer_id=customer, invoice_number=number, issue_date="2027-01-01",
                                  due_date="2027-01-31"))
            db.commit()
    real, asked = InvoicesRepository.get_by_number, []

    def not_yet_there(self, n):  # free when the loop looks, taken when the service looks
        asked.append(n)
        return None if len(asked) == 1 else real(self, n)

    monkeypatch.setattr(InvoicesRepository, "get_by_number", not_yet_there)
    message = _message(payer)
    assert _receive(make, message) == "applied"
    row, invoice = _stored(make, message)
    assert asked[:2] == [number, number] and invoice.invoice_number == f"DRAFT-{row.id + 1}"


def test_a_database_error_logs_its_type_only_and_is_retried(make, link_on, logged, monkeypatch):  # noqa: F811
    from sqlalchemy.exc import OperationalError

    payer, _customer = _matched(make)
    message = _message(payer)

    def broken(*args, **kw):
        raise OperationalError("INSERT INTO made_up", {"name": "Example Distributor"}, Exception("000-000-000"))

    monkeypatch.setattr("finance.repositories.invoices_repository.InvoicesRepository.create", broken)
    answer = _post(link_on, message)
    assert answer.status_code == 503  # a status the sender tries again
    assert "error OperationalError" in logged.text
    assert "Example Distributor" not in logged.text and "000-000-000" not in logged.text
    assert _stored(make, message) == (None, None)


def _edit_invoice(make, invoice_id, **values):
    from finance.models import SalesInvoiceDB

    with make() as db:
        invoice = db.get(SalesInvoiceDB, invoice_id)
        for key, value in values.items():
            setattr(invoice, key, value)
        db.commit()


def test_a_repeat_after_an_odd_edit_still_answers_within_the_contract(make, link_on):  # noqa: F811
    payer, _customer = _matched(make)
    message = _message(payer)
    _receive(make, message)
    invoice = _stored(make, message)[1]
    _edit_invoice(make, invoice.id, invoice_number="", currency="usd")  # the database itself refuses odd dates

    assert _post(link_on, _again(message)).status_code == 200
    state = _states(make, message)[-1][1]["invoice"]  # _states checks each against the contract
    assert (state["number"], state["currency"]) == ("(no number)", "USD")


@pytest.mark.parametrize("text,shown", [("2027-1-5", "2027-01-05"), ("2027-01-05T10:00", "2027-01-05"),
                                        ("next week", "2027-02-01"), ("", "2027-02-01"), (None, "2027-02-01")])
def test_an_odd_date_text_is_shown_as_a_date(text, shown):
    """For rows the database's own date check did not guard."""
    from finance.services.billing_requests import _date

    assert _date(text, "2027-02-01") == shown


def test_an_amount_no_message_can_carry_is_left_unsent_and_blocks_nothing(make, link_on, logged):  # noqa: F811
    payer, _customer = _matched(make)
    message = _message(payer)
    _receive(make, message)
    _edit_invoice(make, _stored(make, message)[1].id, total=5e12)
    assert _post(link_on, _again(message)).status_code == 200
    assert len(_states(make, message)) == 1 and "not sent" in logged.text
