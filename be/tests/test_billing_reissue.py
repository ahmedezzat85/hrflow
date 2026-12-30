"""BIL-5: Finance makes a voided invoice from Contracts again, linked to the same request. Made-up data only."""
import uuid

import pytest

pytest.importorskip("platform_kit")

from test_billing_draft_review import (  # noqa: E402
    BILLING, INVOICES, _at_once, _cancel, _cancel_message, _draft, _put, _refuse, _service, api,  # noqa: F401
)
from test_billing_requests import (  # noqa: E402
    _again, _invoices_of, _message, _receive, _states, _stored, make,  # noqa: F401
)
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on, support  # noqa: E402,F401


def _reissue(api, cookies, request_id, invoice_id):  # noqa: F811
    return api.post(f"{BILLING}/requests/{request_id}/reissue", cookies=cookies, json={"invoice_id": invoice_id})


def _issue(api, cookies, invoice_id, **changes):  # noqa: F811
    number = f"INV-{uuid.uuid4().hex[:8]}"
    saved = _put(api, cookies, invoice_id, invoice_number=number, **changes)
    assert saved.status_code == 200, saved.text
    sent = api.post(f"{INVOICES}/{invoice_id}/send", cookies=cookies)
    assert sent.status_code == 200, sent.text
    return number


def _void(api, cookies, invoice_id):  # noqa: F811
    voided = api.delete(f"{INVOICES}/{invoice_id}", cookies=cookies, params={"reason": "Made-up"})
    assert voided.status_code == 200, voided.text


def _timeline(api, cookies, invoice_id):  # noqa: F811
    from finance.routers import activity

    if not any(r.path.startswith(activity.router.prefix) for r in api.app.routes):
        api.app.include_router(activity.router)
    found = api.get(f"{activity.router.prefix}/invoice/{invoice_id}", cookies=cookies)
    assert found.status_code == 200, found.text
    return " | ".join(event["plain_text"] for event in found.json()["timeline"])


def _account(make, **fields):  # noqa: F811
    from finance.models import FinanceBankAccountDB

    with make() as db:
        account = FinanceBankAccountDB(account_name=f"Example {uuid.uuid4().hex[:6]}", account_number="EX-1",
                                       currency="USD", account_type="bank", current_balance=0.0, **fields)
        db.add(account)
        db.commit()
        return account.id


@pytest.mark.parametrize("still_active", [True, False])
def test_the_channel_and_an_active_receiving_account_are_kept(make, api, admin_cookies, still_active):  # noqa: F811
    from finance.models import FinanceBankAccountDB

    message, row, invoice = _draft(make, currency="USD")
    account = _account(make, is_active=True)
    _issue(api, admin_cookies, invoice.id, expected_bank_account_id=account, revenue_channel="overseas_usd")
    _void(api, admin_cookies, invoice.id)
    with make() as db:
        db.get(FinanceBankAccountDB, account).is_active = still_active
        db.commit()
    made = _reissue(api, admin_cookies, row.id, invoice.id)
    assert made.status_code == 200, made.text
    new = _stored(make, message)[1]
    assert (new.revenue_channel, new.expected_bank_account_id) == ("overseas_usd", account if still_active else None)


def _line_values(invoice):
    return [(ln.description, ln.quantity, ln.unit_price, ln.line_total, ln.product_id) for ln in invoice.lines]


def test_a_voided_invoice_is_made_again_on_the_same_request(make, api, admin_cookies):  # noqa: F811
    from models_db import AuditLogDB

    message, row, invoice = _draft(make)
    number = _issue(api, admin_cookies, invoice.id, vat_rate=0, withholding_tax_rate=3,
                    payment_link="https://pay.example.test/old")
    _void(api, admin_cookies, invoice.id)
    assert api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()["contract"]["reissuable"] is True
    version = _states(make, message)[-1][0]

    made = _reissue(api, admin_cookies, row.id, invoice.id)
    assert made.status_code == 200, made.text
    now, new = _stored(make, message)
    assert new.id == made.json()["invoice_id"] != invoice.id
    assert (now.state, now.invoice_id, now.earlier_invoices) == ("drafted", new.id, [number])
    assert (new.status, new.invoice_number) == ("draft", made.json()["invoice_number"])
    assert new.invoice_number.startswith("DRAFT-")
    assert (new.customer_id, new.currency) == (invoice.customer_id, invoice.currency)
    assert _line_values(new) == _line_values(invoice)
    # the tax rates the accountant chose stay; the old payment link does not
    assert (float(new.vat_rate), float(new.withholding_tax_rate), new.payment_link) == (0, 3, None)
    assert new.created_by and new.created_by != "Contracts"

    sent_version, state = _states(make, message)[-1]
    assert sent_version == version + 1
    assert (state["state"], state["previous_numbers"], state["payments"]) == ("drafted", [number], [])
    assert (state["invoice"]["number"], state["invoice"]["status"]) == (new.invoice_number, "draft")

    old = api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()
    assert (old["status"], old["invoice_number"], old["contract"]) == ("void", number, None)  # kept
    # the new draft is locked like the first one
    assert _put(api, admin_cookies, new.id, currency="USD").status_code == 409
    with make() as db:
        audited = {(a.action, a.target_id) for a in db.query(AuditLogDB).filter(
            AuditLogDB.target_id.in_([str(invoice.id), str(new.id)]))}
    assert {("invoice.reissued", str(invoice.id)), ("invoice.reissue_of", str(new.id))} <= audited
    assert f"Made by reissue (replaces {number}" in _timeline(api, admin_cookies, new.id)
    assert f"Reissued as a new draft (replaced by {new.invoice_number}" in _timeline(api, admin_cookies, invoice.id)


def test_a_second_press_makes_nothing_and_it_can_be_voided_and_reissued_again(make, api, admin_cookies):  # noqa: F811
    message, row, invoice = _draft(make)
    first = _issue(api, admin_cookies, invoice.id)
    _void(api, admin_cookies, invoice.id)
    new_id = _reissue(api, admin_cookies, row.id, invoice.id).json()["invoice_id"]

    again = _reissue(api, admin_cookies, row.id, invoice.id)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_reissued"
    assert _invoices_of(make, invoice.customer_id) == 2

    second = _issue(api, admin_cookies, new_id)
    _void(api, admin_cookies, new_id)
    third = _reissue(api, admin_cookies, row.id, new_id)
    assert third.status_code == 200, third.text
    assert _invoices_of(make, invoice.customer_id) == 3
    state = _states(make, message)[-1][1]
    assert state["previous_numbers"] == [first, second]
    assert state["invoice"]["number"] == third.json()["invoice_number"]


def test_a_repeated_request_answers_with_the_new_invoice(make, api, admin_cookies):  # noqa: F811
    message, row, invoice = _draft(make)
    _issue(api, admin_cookies, invoice.id)
    _void(api, admin_cookies, invoice.id)
    made = _reissue(api, admin_cookies, row.id, invoice.id).json()
    sent = _states(make, message)

    assert _receive(make, _again(message)) != "applied"
    assert _invoices_of(make, invoice.customer_id) == 2
    version, state = _states(make, message)[-1]
    assert (version, state["invoice"]["number"]) == (sent[-1][0], made["invoice_number"])


def test_only_a_voided_invoice_of_an_open_request_is_reissued(make, api, admin_cookies):  # noqa: F811
    from finance.models import BillingRequestDB, CustomerDB

    message, row, invoice = _draft(make)
    live = _reissue(api, admin_cookies, row.id, invoice.id)
    assert live.status_code == 409 and live.json()["detail"]["code"] == "not_void"
    assert _reissue(api, admin_cookies, 999999, invoice.id).status_code == 404

    _void(api, admin_cookies, invoice.id)
    with make() as db:
        db.get(CustomerDB, invoice.customer_id).is_active = False
        db.commit()
    inactive = _reissue(api, admin_cookies, row.id, invoice.id)
    assert inactive.status_code == 409 and inactive.json()["detail"]["code"] == "customer_inactive"

    for changes in ({"state": "withdrawn"}, {"state": "drafted", "kind": "existing_invoice"}):
        with make() as db:
            db.get(CustomerDB, invoice.customer_id).is_active = True
            for name, value in changes.items():
                setattr(db.get(BillingRequestDB, row.id), name, value)
            db.commit()
        refused = _reissue(api, admin_cookies, row.id, invoice.id)
        assert refused.status_code == 409 and refused.json()["detail"]["code"] == "not_reissuable"
        assert api.get(f"{INVOICES}/{invoice.id}", cookies=admin_cookies).json()["contract"]["reissuable"] is False
    assert _invoices_of(make, invoice.customer_id) == 1


def test_a_refused_request_is_not_reissued(make, api, admin_cookies):  # noqa: F811
    _message_, row, invoice = _draft(make)
    assert _refuse(api, admin_cookies, row.id).status_code == 200
    refused = _reissue(api, admin_cookies, row.id, invoice.id)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "not_reissuable"
    assert _invoices_of(make, invoice.customer_id) == 1


def test_a_cancelled_contract_stays_flagged_on_the_new_draft(make, api, admin_cookies):  # noqa: F811
    message, row, invoice = _draft(make)
    _issue(api, admin_cookies, invoice.id)
    assert _cancel(make, _cancel_message(message["record_id"])) == "applied"
    _void(api, admin_cookies, invoice.id)
    made = _reissue(api, admin_cookies, row.id, invoice.id)
    assert made.status_code == 200, made.text
    new = api.get(f"{INVOICES}/{made.json()['invoice_id']}", cookies=admin_cookies).json()
    assert new["contract"]["cancelled"]["reason"] == "Made-up: the client cancelled"


def test_reissue_needs_invoice_write(make, api, admin_cookies):  # noqa: F811
    from test_billing_payer_match import _person_with as person

    _message_, row, invoice = _draft(make)
    _void(api, admin_cookies, invoice.id)
    assert _reissue(api, person("finance.invoice.read", "finance.customer.write"), row.id, invoice.id).status_code == 403
    assert _reissue(api, {}, row.id, invoice.id).status_code == 401
    assert _invoices_of(make, invoice.customer_id) == 1
    assert _reissue(api, person("finance.invoice.write"), row.id, invoice.id).status_code == 200


@pytest.mark.parametrize("attempt", range(5))
def test_two_accountants_at_once(pg, attempt):  # noqa: F811
    from finance.services import billing_requests

    message, row, invoice = _draft(pg)
    with pg() as db:
        _service(db).void_invoice(invoice.id, reason="Made-up")
    results = _at_once(pg, *[
        lambda db, who=who: billing_requests.reissue(db, row.id, invoice_id=invoice.id, actor=who)
        for who in ("a@example.test", "b@example.test")
    ])
    assert sorted(results, key=str) == [409, "done"]
    assert _invoices_of(pg, invoice.customer_id) == 2
    now, new = _stored(pg, message)
    assert new.status == "draft" and now.earlier_invoices == [invoice.invoice_number]
    assert _states(pg, message)[-1][1]["invoice"]["number"] == new.invoice_number
