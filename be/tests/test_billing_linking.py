"""BIL-3d: the accountant confirms a link between an imported contract and an invoice Finance has. Made-up data only."""
import uuid
from datetime import datetime

import pytest

pytest.importorskip("platform_kit")

from invoice_test_helpers import make_account, receipt  # noqa: E402
from test_billing_draft_review import (  # noqa: E402
    BILLING, INVOICES, _draft, _refuse, api,  # noqa: F401
)
from test_billing_requests import (  # noqa: E402
    _again, _invoices_of, _message, _receive, _states, _stored, make,  # noqa: F401
)
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on, support  # noqa: E402,F401


def _customer(make, **fields):  # noqa: F811
    from finance.models import CustomerDB

    with make() as db:
        customer = CustomerDB(**({"name": f"Example {uuid.uuid4().hex[:10]}"} | fields))
        db.add(customer)
        db.commit()
        return customer.id, customer.name


def _invoice(make, customer_id, status="sent", currency="EGP", number=None):  # noqa: F811
    """An invoice made by hand, before Contracts."""
    from finance.models import SalesInvoiceDB

    with make() as db:
        invoice = SalesInvoiceDB(customer_id=customer_id, invoice_number=number or f"INV-{uuid.uuid4().hex[:8]}",
                                 issue_date="2026-01-10", due_date="2026-02-10", status=status, currency=currency,
                                 subtotal=1000, total=1000)
        db.add(invoice)
        db.commit()
        return invoice.id, invoice.invoice_number


def _asked(make, number, payer_name=None, payer_id=None, currency="EGP"):  # noqa: F811
    """Contracts asks to link: (message, stored request)."""
    message = _message(payer_id, kind="existing_invoice", existing_invoice_number=number, currency=currency,
                       lines=[{"amount": None}])
    message["payload"]["payer"] |= {"name": payer_name or f"Payer {uuid.uuid4().hex[:8]}", "name_ar": None,
                                    "legal_name": None, "tax_number": None}
    assert _receive(make, message) == "applied"
    return message, _stored(make, message)[0]


def _compare(api, cookies, request_id):  # noqa: F811
    found = api.get(f"{BILLING}/requests/{request_id}/link", cookies=cookies)
    assert found.status_code == 200, found.text
    return found.json()


def _link(api, cookies, request_id, invoice_id, accepted=()):  # noqa: F811
    return api.post(f"{BILLING}/requests/{request_id}/link", cookies=cookies,
                    json={"invoice_id": invoice_id, "accepted_warnings": list(accepted)})


def _matches(make, payer_id):  # noqa: F811
    from finance.models import PayerMatchDB

    with make() as db:
        return [m.customer_id for m in db.query(PayerMatchDB).filter(PayerMatchDB.payer_id == payer_id)]


def test_confirming_links_and_changes_nothing_on_the_invoice(make, api, admin_cookies):  # noqa: F811
    from finance.models import SalesInvoiceDB
    from models_db import AuditLogDB

    customer, name = _customer(make)
    invoice_id, number = _invoice(make, customer)
    message, row = _asked(make, number, payer_name=name)
    assert (row.state, row.invoice_id) == ("waiting_link", None)
    assert [r["request_id"] for r in api.get(f"{BILLING}/links", cookies=admin_cookies).json()] == [row.id]
    seen = _compare(api, admin_cookies, row.id)
    assert (seen["problem"], seen["warnings"], seen["amount_before_tax"]) == (None, [], None)
    assert seen["invoice"] == {"id": invoice_id, "number": number, "customer_name": name, "currency": "EGP",
                               "total": "1000.00", "status": "sent"}

    def held():
        with make() as db:
            invoice = db.get(SalesInvoiceDB, invoice_id)
            return {c.name: getattr(invoice, c.name) for c in SalesInvoiceDB.__table__.columns}

    before = held()
    made = _link(api, admin_cookies, row.id, invoice_id)
    assert made.status_code == 200, made.text
    assert held() == before and _invoices_of(make, customer) == 1
    now = _stored(make, message)[0]
    assert (now.state, now.invoice_id) == ("drafted", invoice_id)
    version, state = _states(make, message)[-1]
    assert (version, state["invoice"]["number"], state["invoice"]["status"]) == (now.version, number, "sent")
    assert _matches(make, row.payer_id) == [customer]
    with make() as db:
        assert db.query(AuditLogDB).filter(AuditLogDB.action == "invoice.linked",
                                           AuditLogDB.target_id == str(invoice_id)).count() == 1
    mark = api.get(f"{INVOICES}/{invoice_id}", cookies=admin_cookies).json()["contract"]
    assert (mark["linked"], mark["reissuable"], mark["also"]) == (True, False, [])

    again = _link(api, admin_cookies, row.id, invoice_id)  # confirm twice
    assert again.status_code == 200 and _states(make, message)[-1][0] == version
    assert _matches(make, row.payer_id) == [customer]
    # a repeat of the request answers with the same state
    assert _receive(make, _again(message)) != "applied"
    assert _states(make, message)[-1][0] == version


@pytest.mark.parametrize("status,code", [(None, "unknown_number"), ("void", "void"), ("draft", "draft")])
def test_what_cannot_be_linked_can_be_refused(make, api, admin_cookies, status, code):  # noqa: F811
    customer, _name = _customer(make)
    invoice_id, number = _invoice(make, customer, status=status) if status else (999999, "INV-EXAMPLE-NONE")
    message, row = _asked(make, number)
    assert _compare(api, admin_cookies, row.id)["problem"]["code"] == code
    refused = _link(api, admin_cookies, row.id, invoice_id)
    assert refused.status_code == 409
    assert _stored(make, message)[0].state == "waiting_link" and _matches(make, row.payer_id) == []

    assert _refuse(api, admin_cookies, row.id, "Made-up: wrong number").status_code == 200
    state = _states(make, message)[-1][1]
    assert (state["state"], state["invoice"]) == ("refused", None)
    assert _link(api, admin_cookies, row.id, invoice_id).json()["detail"]["code"] == "not_waiting"


def test_the_number_is_found_whatever_its_capitals_and_the_person_confirms_the_invoice_seen(
        make, api, admin_cookies):  # noqa: F811
    customer, _name = _customer(make)
    number = f"INV-{uuid.uuid4().hex[:8]}".upper()
    invoice_id, _ = _invoice(make, customer, number=number)
    other, _ = _invoice(make, customer)
    _message_, row = _asked(make, number.lower())
    assert _compare(api, admin_cookies, row.id)["invoice"]["id"] == invoice_id
    assert _link(api, admin_cookies, row.id, other).json()["detail"]["code"] == "request_changed"


def test_another_payer_or_currency_is_a_warning_and_a_match_is_not_changed(make, api, admin_cookies):  # noqa: F811
    from finance.models import PayerMatchDB

    customer, _name = _customer(make)
    matched, _ = _customer(make)
    invoice_id, number = _invoice(make, customer, currency="USD")
    payer = str(uuid.uuid4())
    with make() as db:
        db.add(PayerMatchDB(source="support", payer_id=payer, customer_id=matched, matched_by="Example"))
        db.commit()
    _message_, row = _asked(make, number, payer_id=payer)
    assert _compare(api, admin_cookies, row.id)["warnings"] == ["currency", "payer"]
    unseen = _link(api, admin_cookies, row.id, invoice_id, ["currency"])
    assert unseen.status_code == 409 and unseen.json()["detail"]["code"] == "warnings_not_accepted"
    assert _link(api, admin_cookies, row.id, invoice_id, ["currency", "payer"]).status_code == 200
    assert _matches(make, payer) == [matched]


def test_a_different_payer_is_not_remembered(make, api, admin_cookies):  # noqa: F811
    customer, _name = _customer(make)
    invoice_id, number = _invoice(make, customer)
    payer = str(uuid.uuid4())
    _message_, row = _asked(make, number, payer_id=payer)
    linked = _link(api, admin_cookies, row.id, invoice_id, ["payer"])
    assert linked.status_code == 200 and linked.json()["payer_matched"] is False
    assert _matches(make, payer) == []


def test_saving_the_match_drafts_the_payers_waiting_requests(make, api, admin_cookies):  # noqa: F811
    customer, name = _customer(make)
    invoice_id, number = _invoice(make, customer)
    payer = str(uuid.uuid4())
    waiting = _message(payer)
    assert _receive(make, waiting) == "applied"
    assert _stored(make, waiting)[0].state == "waiting_payer"
    _message_, row = _asked(make, number, payer_name=name, payer_id=payer)
    linked = _link(api, admin_cookies, row.id, invoice_id).json()
    drafted = _stored(make, waiting)[0]
    assert drafted.state == "drafted" and len(linked["drafted"]) == 1
    assert _states(make, waiting)[-1][1]["invoice"]["number"] == linked["drafted"][0]


def test_a_cancelled_second_contract_on_a_shared_invoice_is_named(make, api, admin_cookies):  # noqa: F811
    from finance.models import BillingRequestDB

    customer, name = _customer(make)
    invoice_id, number = _invoice(make, customer)
    _first, first = _asked(make, number, payer_name=name)
    _second, second = _asked(make, number, payer_name=name)
    for row in (first, second):
        assert _link(api, admin_cookies, row.id, invoice_id).status_code == 200
    with make() as db:
        cancelled = db.get(BillingRequestDB, second.id)
        cancelled.cancelled_at, cancelled.cancel_reason = datetime.utcnow(), "Made-up"
        cancelled.agreement_number = second_number = "AGR-2026-9999"
        db.commit()
    mark = api.get(f"{INVOICES}/{invoice_id}", cookies=admin_cookies).json()["contract"]
    assert mark["request_id"] == first.id
    assert (mark["cancelled"]["agreement_number"], mark["cancelled"]["reason"]) == (second_number, "Made-up")


def test_two_contracts_on_one_invoice(make, api, admin_cookies):  # noqa: F811
    customer, name = _customer(make)
    invoice_id, number = _invoice(make, customer)
    first_message, first = _asked(make, number, payer_name=name)
    second_message, second = _asked(make, number, payer_name=name)
    second_message_number = second_message["payload"]["agreement_number"]
    assert _link(api, admin_cookies, first.id, invoice_id).status_code == 200
    assert _compare(api, admin_cookies, second.id)["also_linked"] == [first.agreement_number]
    assert _link(api, admin_cookies, second.id, invoice_id).status_code == 200
    for message in (first_message, second_message):
        assert _states(make, message)[-1][1]["invoice"]["number"] == number
    mark = api.get(f"{INVOICES}/{invoice_id}", cookies=admin_cookies).json()["contract"]
    assert mark["request_id"] == first.id and second_message_number in {mark["agreement_number"], *mark["also"]}


def test_an_invoice_made_for_a_contracts_request_is_not_linked_to_another(make, api, admin_cookies):  # noqa: F811
    _message_, _row, invoice = _draft(make)
    number = f"INV-{uuid.uuid4().hex[:8]}"
    assert api.put(f"{INVOICES}/{invoice.id}", cookies=admin_cookies, json={"invoice_number": number}).status_code == 200
    assert api.post(f"{INVOICES}/{invoice.id}/send", cookies=admin_cookies).status_code == 200
    _linking, row = _asked(make, number)
    assert _compare(api, admin_cookies, row.id)["problem"]["code"] == "made_for_contracts"
    assert _link(api, admin_cookies, row.id, invoice.id).json()["detail"]["code"] == "made_for_contracts"


def test_receipts_reach_contracts_and_a_voided_invoice_is_unlinked(make, api, app_client, admin_cookies):  # noqa: F811
    customer, name = _customer(make)
    invoice_id, number = _invoice(make, customer)
    message, row = _asked(make, number, payer_name=name)
    assert _link(api, admin_cookies, row.id, invoice_id).status_code == 200

    linked = _refuse(api, admin_cookies, row.id)  # while the invoice stands, the link stays
    assert linked.status_code == 409 and linked.json()["detail"]["code"] == "invoice_issued"

    account = make_account(app_client, admin_cookies, currency="EGP")
    paid = receipt(app_client, admin_cookies, invoice_id, account, 1000.0, currency="EGP", reference="R1")
    assert paid.status_code in (200, 201), paid.text
    state = _states(make, message)[-1][1]
    assert (state["invoice"]["status"], state["invoice"]["open"]) == ("paid", "0.00")

    reversed_ = app_client.post(f"{INVOICES}/{invoice_id}/payments/{paid.json()['id']}/reverse", cookies=admin_cookies)
    assert reversed_.status_code == 200, reversed_.text
    voided = app_client.delete(f"{INVOICES}/{invoice_id}", cookies=admin_cookies, params={"reason": "Made-up"})
    assert voided.status_code == 200, voided.text
    assert api.post(f"{BILLING}/requests/{row.id}/reissue", cookies=admin_cookies,
                           json={"invoice_id": invoice_id}).json()["detail"]["code"] == "not_reissuable"

    assert _refuse(api, admin_cookies, row.id, "Made-up: replaced by hand").status_code == 200
    state = _states(make, message)[-1][1]
    assert (state["state"], state["invoice"]["status"]) == ("refused", "void")
    assert state["payments"][0]["reversed"] is True


def test_permissions(make, api, admin_cookies):  # noqa: F811
    from test_billing_payer_match import _person_with as person

    customer, name = _customer(make)
    invoice_id, number = _invoice(make, customer)
    _message_, row = _asked(make, number, payer_name=name)
    reader = person("finance.invoice.read", "finance.customer.read")
    assert _compare(api, reader, row.id)["invoice"]["id"] == invoice_id
    assert _link(api, reader, row.id, invoice_id).status_code == 403
    assert _link(api, {}, row.id, invoice_id).status_code == 401
    assert api.get(f"{BILLING}/links", cookies=person("finance.invoice.write")).status_code == 403
    # without the right to match payers the link is made and no match is saved
    made = _link(api, person("finance.invoice.write"), row.id, invoice_id)
    assert made.status_code == 200 and made.json()["payer_matched"] is False
    assert _matches(make, row.payer_id) == []


@pytest.mark.parametrize("attempt", range(3))
def test_two_accountants_confirm_at_once(pg, attempt):  # noqa: F811
    from finance.services import invoice_linking
    from test_billing_draft_review import _at_once

    customer, name = _customer(pg)
    invoice_id, number = _invoice(pg, customer)
    message, row = _asked(pg, number, payer_name=name)
    results = _at_once(pg, *[
        lambda db, who=who: invoice_linking.confirm(db, row.id, invoice_id=invoice_id, actor=who, may_match=True)
        for who in ("one@example.test", "two@example.test")])
    assert results == ["done", "done"]
    assert _matches(pg, row.payer_id) == [customer]
    assert [version for version, _ in _states(pg, message)] == [1, 2]
