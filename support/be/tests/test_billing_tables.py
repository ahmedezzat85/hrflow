"""BIL-1a: the base of M6. The billing tables and their rules, the new event kinds, the rights of the runtime login and
the three billing messages. Made-up data only."""
import copy
import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from platform_kit import messages
from platform_kit.messages import ContractError, Envelope

from app.contracts import events
from app.contracts.models import BillingRequest, BillingRequestLine, Event, InvoiceRef, PaymentAlert
from app.service import audit
from tests.test_clients_editing import editor  # noqa: F401  (fixture)
from tests.test_clients_products import client, products  # noqa: F401
from tests.test_clients_search import app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import _agreement, _booked, _new, _refused, line  # noqa: F401


def _request(db, line, **kw) -> BillingRequest:  # noqa: F811
    agreement_id = kw.pop("agreement_id", None) or _agreement(db, line).id
    return _new(db, BillingRequest(**{"agreement_id": agreement_id, "kind": "contract", "billed_to_id": line.client_id,
                                      "currency": "USD", "asked_by": "u-1001"} | kw))


def _asked(db, line, request, booked, **kw) -> BillingRequestLine:  # noqa: F811
    return _new(db, BillingRequestLine(**{"request_id": request.id, "agreement_line_id": booked.id,
                                          "product_id": line.product_id, "site_id": line.site_id,
                                          "description": "Made-up line", "amount": Decimal("100.00")} | kw))


def test_a_line_is_in_one_live_request_at_most(db, line):  # noqa: F811
    booked = _booked(db, line)
    first = _request(db, line, agreement_id=booked.agreement_id)
    asked = _asked(db, line, first, booked)
    second = _request(db, line, agreement_id=booked.agreement_id)
    _refused(db, lambda: _asked(db, line, second, booked), "uq_billing_request_line_live")
    asked.live = False  # as when Finance refuses
    db.flush()
    _asked(db, line, second, booked)


def test_the_rules_of_a_request(db, line):  # noqa: F811
    first = _request(db, line)
    _refused(db, lambda: _request(db, line, kind="existing_invoice"), "ck_billing_request_existing")
    _refused(db, lambda: _request(db, line, existing_invoice_number="INV-1"), "ck_billing_request_existing")
    _refused(db, lambda: _request(db, line, state="refused"), "ck_billing_request_closed")
    _refused(db, lambda: _request(db, line, cancel_reason="Made-up reason"), "ck_billing_request_cancel")
    _request(db, line, replaces_id=first.id)
    _refused(db, lambda: _request(db, line, replaces_id=first.id), "uq_billing_request_replaces")


def test_finance_state_and_reversed_payments(db, line):  # noqa: F811
    request = _request(db, line)
    _new(db, InvoiceRef(request_id=request.id, state="waiting_payer", source_version=1))
    ref = db.get(InvoiceRef, request.id)
    _refused(db, lambda: (setattr(ref, "invoice_number", "INV-1"), db.flush()), "ck_invoice_ref_invoice")

    def alert(**kw):
        return _new(db, PaymentAlert(**{"request_id": request.id, "payment_id": "501", "amount": Decimal("10.00"),
                                        "currency": "USD"} | kw))

    alert()
    _refused(db, alert, "uq_payment_alert_payment")
    _refused(db, lambda: alert(payment_id="502", noted_at=dt.datetime.now(dt.timezone.utc)),
             "ck_payment_alert_noted")


def test_noting_a_reversal_is_a_managers_decision(db, line):  # noqa: F811
    request = _request(db, line)
    alert = _new(db, PaymentAlert(request_id=request.id, payment_id="501", amount=Decimal("10.00"), currency="USD"))
    with events.decision(db, "payment_reversal_noted", "Made-up reason", agreement_id=request.agreement_id):
        alert.noted_by, alert.noted_at = "u-1002", dt.datetime.now(dt.timezone.utc)
        alert.noted_reason = "Made-up reason"
    assert db.scalar(select(Event.manager_reason).where(Event.kind == "payment_reversal_noted")) == "Made-up reason"


def test_events_of_messages_and_of_staff(db, line):  # noqa: F811
    request = _request(db, line)
    events.from_message(db, "invoice_paid", agreement_id=request.agreement_id)
    events.record(db, "billing_asked", agreement_id=request.agreement_id)
    with pytest.raises(ValueError):
        events.from_message(db, "billing_asked")
    with pytest.raises(ValueError):
        events.record(db, "invoice_paid")
    _refused(db, lambda: _new(db, Event(kind="invoice_paid", manager_reason="Made-up reason")), "ck_event_reason")


def test_every_change_is_audited(db, line):  # noqa: F811
    assert audit.missing_rules(BillingRequest) == []


def test_the_runtime_login_cannot_delete(db, line):  # noqa: F811
    for table in ("billing_request", "billing_request_line", "invoice_ref", "payment_alert"):
        with pytest.raises(ProgrammingError, match="permission denied"):
            with db.begin_nested():
                db.execute(text(f"DELETE FROM contracts.{table}"))


# ---- The messages ----------------------------------------------------------------------------------------------------

KINDS = ("billing.requested", "billing.cancelled", "billing.state")


@pytest.mark.parametrize("kind", KINDS)
def test_the_example_passes_its_contract(kind):
    Envelope.from_dict(messages.example(f"{kind}.v1"))


@pytest.mark.parametrize("kind,change", [
    ("billing.requested", lambda p: p.pop("lines")),
    ("billing.requested", lambda p: p.update(lines=[])),
    ("billing.requested", lambda p: p["lines"][0].update(amount=None)),
    ("billing.requested", lambda p: p["lines"][0].update(amount=1000)),
    ("billing.requested", lambda p: p.update(kind="existing_invoice")),
    ("billing.requested", lambda p: p["payer"].update(email="someone@example.test")),
    ("billing.cancelled", lambda p: p.update(reason="")),
    ("billing.state", lambda p: p.update(state="refused")),
    ("billing.state", lambda p: p.update(invoice=None)),
    ("billing.state", lambda p: p.update(state="waiting_payer")),
    ("billing.state", lambda p: p["invoice"].update(total=1140)),
])
def test_a_wrong_message_is_refused(kind, change):
    data = copy.deepcopy(messages.example(f"{kind}.v1"))
    change(data["payload"])
    with pytest.raises(ContractError):
        Envelope.from_dict(data)
