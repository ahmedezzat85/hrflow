"""BIL-2a: Finance completes or refuses a draft made from Contracts, and billing.cancelled. Made-up data only."""
import copy
import threading
import uuid

import pytest

pytest.importorskip("platform_kit")

import platform_kit.messages as kit  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_billing_requests import (  # noqa: E402
    _again, _matched, _message, _receive, _states, _stored, make,  # noqa: F401
)
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on, support  # noqa: E402,F401

INVOICES = "/api/finance/invoices"
BILLING = "/api/finance/billing"


@pytest.fixture()
def api(make):  # noqa: F811
    """The invoice and billing routes as main.py mounts them with the link on."""
    from finance.routers import billing, sales_invoices

    app = FastAPI()
    for router in (billing.router, billing.request_router, sales_invoices.router):
        app.include_router(router)
    return TestClient(app)


def _draft(make, currency="EGP"):  # noqa: F811
    """A request of a matched payer and its draft: (message, request row, invoice)."""
    payer, _customer = _matched(make)
    message = _message(payer, currency=currency)
    assert _receive(make, message) == "applied"
    row, invoice = _stored(make, message)
    return message, row, invoice


def _lines(invoice, **changes):
    return [{"description": ln.description, "quantity": ln.quantity, "unit_price": ln.unit_price,
             "line_total": ln.line_total, "product_id": ln.product_id} | changes for ln in invoice.lines]


def _put(api, cookies, invoice_id, **body):
    return api.put(f"{INVOICES}/{invoice_id}", cookies=cookies, json=body)


def _refuse(api, cookies, request_id, reason="The price does not match the signed offer."):
    return api.post(f"{BILLING}/requests/{request_id}/refuse", cookies=cookies, json={"reason": reason})


def _cancel_message(request_id, reason="Made-up: the client cancelled"):
    message = copy.deepcopy(kit.example("billing.cancelled.v1"))
    message |= {"id": str(uuid.uuid4()), "record_id": request_id, "record_version": 2}
    message["payload"]["reason"] = reason
    return message


def _cancel(make, message):  # noqa: F811
    """What the receiving route does, in one transaction."""
    from platform_link import link
    from platform_link.models import PlatformInbox, PlatformRecordVersion

    with make() as db:
        outcome = kit.receive(db, PlatformInbox, PlatformRecordVersion, kit.Envelope.from_dict(message),
                              link.HANDLERS[("billing.cancelled", 1)])
        db.commit()
    return outcome


def test_the_draft_names_its_contract(make, api, admin_cookies):  # noqa: F811
    message, row, invoice = _draft(make)
    listed = api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()
    payload = message["payload"]
    assert listed["contract"] == {
        "request_id": row.id, "agreement_number": payload["agreement_number"], "client_name": payload["client_name"],
        "asked_by": payload["asked_by"]["name"], "asked_at": payload["asked_at"], "state": "drafted", "cancelled": None,
        "reissuable": True, "linked": False, "also": [], "voided_by_name": "",
    }
    in_list = [i for i in api.get(INVOICES, cookies=admin_cookies, params={"limit": 100}).json() if i["id"] == invoice.id]
    assert in_list[0]["contract"]["agreement_number"] == payload["agreement_number"]


def test_with_the_link_off_no_mark_shows_and_the_draft_stays_locked(make, api, admin_cookies, monkeypatch):  # noqa: F811
    from config import Config

    _message_, _row, invoice = _draft(make)
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", False)
    assert api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()["contract"] is None
    assert _put(api, admin_cookies, invoice.id, currency="USD").status_code == 409


def test_a_real_number_is_needed_to_issue(make, api, admin_cookies):  # noqa: F811
    message, _row, invoice = _draft(make)
    refused = api.post(f"{INVOICES}/{invoice.id}/send", cookies=admin_cookies)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "draft_number"

    number = f"INV-{uuid.uuid4().hex[:8]}"
    link = "https://pay.example.test/abc"
    saved = _put(api, admin_cookies, invoice.id, invoice_number=number, due_date="2099-01-31", issue_date="2099-01-01",
                 vat_rate=14, withholding_tax_rate=3, payment_link=link, lines=_lines(invoice),
                 customer_id=invoice.customer_id, currency=invoice.currency)
    assert saved.status_code == 200, saved.text
    assert saved.json()["payment_link"] == link
    sent = api.post(f"{INVOICES}/{invoice.id}/send", cookies=admin_cookies)
    assert sent.status_code == 200 and sent.json()["status"] == "sent"
    assert _states(make, message)[-1][1]["invoice"]["number"] == number


@pytest.mark.parametrize("change", [
    "customer", "currency", "price", "line_total", "quantity", "description", "product", "extra_line", "no_lines",
])
def test_customer_currency_and_lines_are_locked(make, api, admin_cookies, change):  # noqa: F811
    _m, _row, invoice = _draft(make)
    other = _matched(make)[1]
    body = {
        "customer": {"customer_id": other},
        "currency": {"currency": "USD"},
        "price": {"lines": _lines(invoice, unit_price=1.0, line_total=1.0)},
        "line_total": {"lines": _lines(invoice, line_total=1.0)},  # quantity and price untouched
        "quantity": {"lines": _lines(invoice, quantity=2.0)},
        "description": {"lines": _lines(invoice, description="Something else")},
        "product": {"lines": _lines(invoice, product_id=999999)},
        "extra_line": {"lines": _lines(invoice) + [{"description": "Extra", "quantity": 1, "unit_price": 1}]},
        "no_lines": {"lines": []},
    }[change]
    refused = _put(api, admin_cookies, invoice.id, **body)
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["code"] == "contract_locked"
    now = api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()
    assert (now["total"], now["currency"], now["customer_id"]) == (invoice.total, invoice.currency, invoice.customer_id)


def test_an_ordinary_draft_is_not_locked(make, api, admin_cookies):  # noqa: F811
    customer = _matched(make)[1]
    created = api.post(INVOICES, cookies=admin_cookies, json={
        "customer_id": customer, "invoice_number": f"INV-{uuid.uuid4().hex[:8]}", "issue_date": "2099-01-01",
        "due_date": "2099-02-01", "lines": [{"description": "Work", "quantity": 1, "unit_price": 100}],
    })
    assert created.status_code == 201, created.text
    assert created.json()["contract"] is None
    changed = _put(api, admin_cookies, created.json()["id"],
                   lines=[{"description": "Work", "quantity": 1, "unit_price": 1}], currency="EGP")
    assert changed.status_code == 200 and changed.json()["subtotal"] == 1


@pytest.mark.parametrize("link", [
    "http://pay.example.test/a", "javascript:alert(1)", "//pay.example.test", "https://", "pay.example.test",
    "https://user@evil.example.test", "https://pay.example.test/a b", "https://pay.example.test/a\nb", "data:text/html,x",
    "https:\\\\pay.example.test", "https://pay.example.test/" + "a" * 500,
])
def test_the_payment_link_must_be_https(make, api, admin_cookies, link):  # noqa: F811
    _m, _row, invoice = _draft(make)
    assert _put(api, admin_cookies, invoice.id, payment_link=link).status_code == 422
    created = api.post(INVOICES, cookies=admin_cookies, json={
        "customer_id": invoice.customer_id, "invoice_number": f"INV-{uuid.uuid4().hex[:8]}",
        "issue_date": "2099-01-01", "due_date": "2099-02-01", "payment_link": link,
    })
    assert created.status_code == 422


def test_the_account_channel_and_notes_are_set_before_issue(make, api, admin_cookies):  # noqa: F811
    from finance.models import FinanceBankAccountDB

    with make() as db:
        account = FinanceBankAccountDB(account_name=f"Example {uuid.uuid4().hex[:8]}", account_number="EX-2",
                                       currency="USD", account_type="bank", current_balance=0.0, is_active=True)
        db.add(account)
        db.commit()
        account_id = account.id
    _m, _row, invoice = _draft(make, currency="USD")
    saved = _put(api, admin_cookies, invoice.id, expected_bank_account_id=account_id, revenue_channel="overseas_usd",
                 notes="Made-up note")
    assert saved.status_code == 200, saved.text
    now = api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()
    assert (now["expected_bank_account_id"], now["revenue_channel"], now["notes"]) == (
        account_id, "overseas_usd", "Made-up note")


def test_the_scheme_of_a_payment_link_is_stored_in_lower_case(make, api, admin_cookies):  # noqa: F811
    _m, _row, invoice = _draft(make)
    saved = _put(api, admin_cookies, invoice.id, payment_link="HTTPS://Pay.example.test/AbC")
    assert saved.json()["payment_link"] == "https://Pay.example.test/AbC"


def test_the_payment_link_can_be_cleared(make, api, admin_cookies):  # noqa: F811
    _m, _row, invoice = _draft(make)
    assert _put(api, admin_cookies, invoice.id, payment_link=" https://pay.example.test/a ").json()["payment_link"] == (
        "https://pay.example.test/a")
    assert _put(api, admin_cookies, invoice.id, notes="x").json()["payment_link"] == "https://pay.example.test/a"
    assert _put(api, admin_cookies, invoice.id, payment_link="").json()["payment_link"] is None


def test_refusing_voids_the_draft_and_tells_contracts(make, api, admin_cookies):  # noqa: F811
    message, row, invoice = _draft(make)
    assert _refuse(api, admin_cookies, row.id, "   ").status_code == 422
    done = _refuse(api, admin_cookies, row.id)
    assert done.status_code == 200, done.text

    row, invoice = _stored(make, message)
    assert row.state == "refused" and row.closed_reason.startswith("The price") and row.closed_at
    assert invoice.status == "void" and invoice.void_reason == row.closed_reason and invoice.voided_at
    version, state = _states(make, message)[-1]
    assert state["state"] == "refused" and state["invoice"]["status"] == "void"
    assert state["refusal"]["reason"] == row.closed_reason and "@" not in state["refusal"]["by"]
    assert [v for v, _ in _states(make, message)] == [1, 2]  # one message for one refusal

    again = _refuse(api, admin_cookies, row.id)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_refused"
    assert api.post(f"{INVOICES}/{invoice.id}/send", cookies=admin_cookies).status_code == 409
    # A repeat of the request answers with the refusal and makes nothing new
    assert _receive(make, _again(message)) == "stale"
    assert _states(make, message)[-1][1]["state"] == "refused"


def test_an_issued_invoice_cannot_be_refused_also_after_its_void(make, api, admin_cookies):  # noqa: F811
    message, row, invoice = _draft(make)
    _put(api, admin_cookies, invoice.id, invoice_number=f"INV-{uuid.uuid4().hex[:8]}")
    assert api.post(f"{INVOICES}/{invoice.id}/send", cookies=admin_cookies).status_code == 200
    refused = _refuse(api, admin_cookies, row.id)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "invoice_issued"
    assert api.delete(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).status_code == 200
    assert _refuse(api, admin_cookies, row.id).status_code == 409
    assert _stored(make, message)[0].state == "drafted"


def test_a_draft_voided_by_hand_can_still_be_refused(make, api, admin_cookies):  # noqa: F811
    message, row, invoice = _draft(make)
    assert api.delete(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).status_code == 200
    assert _refuse(api, admin_cookies, row.id).status_code == 200
    assert _stored(make, message)[0].state == "refused"


def test_a_waiting_request_can_be_refused(make, api, admin_cookies):  # noqa: F811
    message = _message()
    assert _receive(make, message) == "applied"
    row, _ = _stored(make, message)
    assert _refuse(api, admin_cookies, row.id).status_code == 200
    state = _states(make, message)[-1][1]
    assert state["state"] == "refused" and state["invoice"] is None
    assert row.id not in [w["request_id"] for w in api.get(f"{BILLING}/waiting", cookies=admin_cookies).json()]
    assert _refuse(api, admin_cookies, 999999).status_code == 404


def test_a_cancelled_contract_flags_the_draft_and_voids_nothing(make, api, admin_cookies):  # noqa: F811
    message, _row, invoice = _draft(make)
    cancel = _cancel_message(message["record_id"])
    assert _cancel(make, cancel) == "applied"
    assert _cancel(make, cancel) == "duplicate"
    row, invoice = _stored(make, message)
    assert row.cancelled_at and row.state == "drafted" and invoice.status == "draft"
    flag = api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()["contract"]["cancelled"]
    assert flag["reason"] == "Made-up: the client cancelled" and flag["by"] == "Example Manager"
    # The request repeated after it changes nothing
    assert _receive(make, _again(message)) == "stale"
    assert _stored(make, message)[0].cancelled_at == row.cancelled_at
    assert _refuse(api, admin_cookies, row.id, flag["reason"]).status_code == 200


def test_a_cancellation_that_overtakes_its_request_is_applied_when_sent_again(pg):  # noqa: F811
    """On PostgreSQL, where a refused message leaves nothing behind (SQLite keeps the savepoint's inbox row)."""
    from finance.services import billing_requests, payer_matching
    from platform_link.models import PlatformInbox

    message = _message()
    cancel = _cancel_message(message["record_id"])
    with pytest.raises(billing_requests.RequestNotReceived):
        _cancel(pg, cancel)
    with pg() as db:
        assert db.get(PlatformInbox, cancel["id"]) is None
    assert _receive(pg, message) == "applied"
    assert _cancel(pg, cancel) == "applied"  # sent again
    row, _ = _stored(pg, message)
    assert row.cancelled_at is not None
    with pg() as db:
        waiting = payer_matching.waiting(db)
    assert [w["cancelled"]["reason"] for w in waiting if w["request_id"] == row.id] == [cancel["payload"]["reason"]]


def test_the_route_answers_503_for_a_cancellation_it_cannot_apply_yet(make):  # noqa: F811
    from platform_link import link

    class Verifier:
        def verify(self, *_args):
            return link.CallerIdentity(service="support", person_id=None, token_id="test")

    app = FastAPI()
    app.include_router(link.build_router(Verifier(), _session_context(make)))
    response = TestClient(app).post(f"{link.PREFIX}/messages", json=_cancel_message(str(uuid.uuid4())))
    assert response.status_code == 503


def _session_context(make):  # noqa: F811
    from contextlib import contextmanager

    @contextmanager
    def session_context():
        db = make()
        try:
            yield db
        finally:
            db.close()

    return session_context


def test_refusing_needs_invoice_write(make, api):  # noqa: F811
    from test_billing_payer_match import _person_with as person

    message, row, _invoice = _draft(make)
    assert _refuse(api, person("finance.invoice.read", "finance.customer.write"), row.id).status_code == 403
    assert _refuse(api, {}, row.id).status_code == 401
    assert _stored(make, message)[0].state == "drafted"
    # Invoice write alone is enough: no customer permission
    assert _refuse(api, person("finance.invoice.write"), row.id).status_code == 200


# ---- at once (PostgreSQL) ----------------------------------------------------------------------------------------------

def _at_once(pg, *work):  # noqa: F811
    from fastapi import HTTPException

    start = threading.Barrier(len(work))
    results = [None] * len(work)

    def run(n):
        with pg() as db:
            start.wait(timeout=30)
            try:
                work[n](db)
                results[n] = "done"
            except HTTPException as refused:
                db.rollback()
                results[n] = refused.status_code

    threads = [threading.Thread(target=run, args=(n,)) for n in range(len(work))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


def _service(db):
    from finance.repositories.invoices_repository import InvoicesRepository
    from finance.services.invoices_service import InvoicesService

    return InvoicesService(InvoicesRepository(db))


@pytest.mark.parametrize("attempt", range(5))
def test_refuse_and_issue_at_once(pg, attempt):  # noqa: F811
    from finance.models import SalesInvoiceDB
    from finance.services import billing_requests

    message, row, invoice = _draft(pg)
    with pg() as db:
        db.get(SalesInvoiceDB, invoice.id).invoice_number = f"INV-{uuid.uuid4().hex[:8]}"
        db.commit()
    results = _at_once(
        pg, lambda db: _service(db).send_invoice(invoice.id, actor="a@example.test"),
        lambda db: billing_requests.refuse(db, row.id, reason="Made-up", actor="b@example.test"))
    assert sorted(results, key=str) == [409, "done"]
    row, invoice = _stored(pg, message)
    assert (row.state, invoice.status) in {("drafted", "sent"), ("refused", "void")}
    assert _states(pg, message)[-1][1]["invoice"]["status"] == invoice.status


@pytest.mark.parametrize("attempt", range(5))
def test_void_and_receipt_at_once(pg, attempt):  # noqa: F811
    from finance.models import FinanceBankAccountDB, PaymentDB
    from finance.schemas import PaymentCreate
    from finance.seed_data import seed_finance_lookups

    with pg() as db:
        seed_finance_lookups(db)
        account = FinanceBankAccountDB(account_name="Example", account_number="EX-1", currency="EGP", account_type="bank",
                                       current_balance=0.0, is_active=True)
        db.add(account)
        db.commit()
        account_id = account.id
    _message_, _row, invoice = _draft(pg)
    with pg() as db:
        service = _service(db)
        from finance.schemas import SalesInvoiceUpdate

        service.update_invoice(invoice.id, SalesInvoiceUpdate(invoice_number=f"INV-{uuid.uuid4().hex[:8]}"))
        service.send_invoice(invoice.id)
    receipt = PaymentCreate(direction="incoming", amount=10.0, currency="EGP", payment_date="2026-12-01",
                            bank_account_id=account_id, method="bank_transfer")
    results = _at_once(pg, lambda db: _service(db).void_invoice(invoice.id, reason="Made-up"),
                       lambda db: _service(db).record_payment(invoice.id, receipt))
    assert results.count("done") == 1, results
    with pg() as db:
        from finance.models import SalesInvoiceDB

        status = db.get(SalesInvoiceDB, invoice.id).status
        receipts = db.query(PaymentDB).filter(PaymentDB.related_invoice_id == invoice.id).count()
    assert (status, receipts) in {("void", 0), ("partially_paid", 1)}


def test_the_products_of_an_invoice_from_contracts_are_not_retagged(make, api, admin_cookies):  # noqa: F811
    from finance.models import ProductDB

    _message_sent, _row, invoice = _draft(make)
    with make() as db:
        row = ProductDB(name="Made-up product", code="REV-S1-CONTRACTS", product_type="support")
        db.add(row)
        db.commit()
        product = row.id
    url = f"/api/finance/invoices/{invoice.id}"
    line = api.get(url, cookies=admin_cookies).json()["lines"][0]

    refused = api.put(f"{url}/products", json={"lines": [{"line_id": line["id"], "product_id": product}]}, cookies=admin_cookies)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "invoice_from_contracts"
    bulk = api.post("/api/finance/invoices/bulk-product", cookies=admin_cookies, json={
        "customer_id": invoice.customer_id, "product_id": product, "only_untagged": False, "apply": True})
    assert bulk.status_code == 200 and bulk.json()["line_count"] == 0
