"""BIL-6, Support's side: what HRFlow's daily check reads, and "send again". Made-up data only."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from platform_kit import messages as kit
from platform_kit.messages import DELIVERED, PARKED, PENDING, Envelope
from platform_kit.service_auth import ServiceVerifier

from app.config import Settings
from app.contracts import billing_check
from app.main import create_app
from app.service import internal
from app.service.models import Outbox
from tests.origins import TEST_ORIGIN
from tests.test_billing_ask import _ask, _messages, _now, _requests, agreed, biller  # noqa: F401
from tests.test_billing_state import _paid, _state, deliver  # noqa: F401
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import _id, _ok, officer  # noqa: F401
from tests.test_contracts_release import _covers
from tests.test_inbox import HR_PUB, hrflow as service

PATH = "/internal/v1/billing/requests"


@pytest.fixture()
def calls(app_engine):
    """HRFlow calling Support with its service identity."""
    verifier = ServiceVerifier("support", {"hrflow-1": ("hrflow", HR_PUB)}, internal.ALLOWED)
    settings = Settings(environment="test", public_origin=TEST_ORIGIN, database_url="unused",
                        migration_database_url="", app_role="x")
    return TestClient(create_app(settings, app_engine, verifier))


def _read(calls, after=None):
    params = {"after": after} if after else None
    return _ok(calls.get(PATH, params=params, headers=service.headers("support")))


def _resend(calls, request_id):
    return _ok(calls.post(f"{PATH}/{request_id}/resend", headers=service.headers("support")))["sent"]


def _one(calls, request_id):
    return next(r for r in _read(calls)["records"] if r["id"] == request_id)


def _asked(db, biller, agreed):  # noqa: F811
    deal = agreed()
    assert _ask(biller, _now(biller, deal)).status_code == 200
    return deal, _requests(db, deal)[0].id


def _mark(db, request_id, state):  # noqa: F811
    db.rollback()
    db.execute(update(Outbox).where(Outbox.record_id == request_id).values(state=state))
    db.commit()


def test_only_hrflow_may_read_or_send(db, calls, biller, agreed):  # noqa: F811
    _deal, request_id = _asked(db, biller, agreed)
    assert calls.get(PATH).status_code == 401
    assert calls.post(f"{PATH}/{request_id}/resend").status_code == 401


def test_a_request_is_read_as_the_example_says(db, calls, biller, agreed):  # noqa: F811
    deal, request_id = _asked(db, biller, agreed)
    record = _one(calls, request_id)
    example = kit.example("billing.check.v1")["records"][0]
    assert set(record) == set(example) and set(record["messages"]) == set(example["messages"])
    assert record["agreement_number"] == deal["number"] and record["client_name"] == "Example Hospital"
    assert (record["state"], record["total"], record["currency"], record["held_version"], record["copy"]) == (
        "open", "1000.00", "EGP", 0, None)
    assert record["cover_waiting"] is True and record["cancel_asked"] is False
    assert record["messages"] == {"requested": "pending", "cancelled": None}
    _mark(db, request_id, PARKED)
    assert _one(calls, request_id)["messages"]["requested"] == "parked"
    _mark(db, request_id, DELIVERED)
    assert _one(calls, request_id)["messages"]["requested"] is None


def test_pages(db, calls, biller, agreed, monkeypatch):  # noqa: F811
    first_id = _asked(db, biller, agreed)[1]
    deal = agreed("Product D")
    assert _ask(biller, _now(biller, deal)).status_code == 200
    ids = sorted([first_id, _requests(db, deal)[0].id])
    monkeypatch.setattr(billing_check, "PAGE", 1)
    first = _read(calls)
    assert [r["id"] for r in first["records"]] == [ids[0]] and first["next"] == ids[0]
    second = _read(calls, first["next"])
    assert [r["id"] for r in second["records"]] == [ids[1]] and second["next"] is None


def test_the_copy_and_paid_cover(db, calls, biller, agreed, deliver):  # noqa: F811
    _deal, request_id = _asked(db, biller, agreed)
    assert deliver(_state(request_id, 3, "paid", [_paid()])) == "applied"
    record = _one(calls, request_id)
    assert record["held_version"] == 3 and record["copy"]["status"] == "paid" and record["copy"]["open"] == "0.00"
    assert record["cover_waiting"] is False  # it started with the payment


def test_cover_that_can_no_longer_start_is_not_waiting(db, calls, biller, agreed):  # noqa: F811
    from app.contracts.models import Agreement

    deal, request_id = _asked(db, biller, agreed)
    db.rollback()
    db.get(Agreement, deal["id"]).status = "proposed"
    db.commit()
    assert _one(calls, request_id)["cover_waiting"] is False


def test_send_again_puts_a_stopped_message_back_and_repeats_a_delivered_one(db, calls, biller, agreed):  # noqa: F811
    deal, request_id = _asked(db, biller, agreed)
    original = _messages(db, deal)[0]
    assert _resend(calls, request_id) == []  # already on its way

    _mark(db, request_id, PARKED)
    assert _resend(calls, request_id) == ["billing.requested"]
    assert [m["id"] for m in _messages(db, deal)] == [original["id"]]
    assert _one(calls, request_id)["messages"]["requested"] == "pending"

    _mark(db, request_id, DELIVERED)
    assert _resend(calls, request_id) == ["billing.requested"]
    again = _messages(db, deal)[-1]
    Envelope.from_dict(again)
    assert again["id"] != original["id"]
    assert (again["record_version"], again["payload"], again["occurred_at"]) == (
        1, original["payload"], original["occurred_at"])


def test_a_request_whose_message_was_deleted_is_rebuilt(db, calls, biller, agreed):  # noqa: F811
    deal, request_id = _asked(db, biller, agreed)
    original = _messages(db, deal)[0]
    db.execute(delete(Outbox).where(Outbox.record_id == request_id))  # delivered ones go after 90 days
    db.commit()
    assert _resend(calls, request_id) == ["billing.requested"]
    rebuilt = _messages(db, deal)[0]
    Envelope.from_dict(rebuilt)
    assert rebuilt["record_version"] == 1
    same = ("kind", "agreement_number", "client_name", "payer", "currency", "lines", "replaces", "note",
            "existing_invoice_number", "agreement_id")
    assert {k: rebuilt["payload"][k] for k in same} == {k: original["payload"][k] for k in same}


def test_a_cancelled_request_is_sent_again_under_version_one_and_its_cancellation_after(db, calls, biller,  # noqa: F811
                                                                                       agreed):
    from platform_kit import context

    from app.contracts import billing
    from app.contracts.models import Agreement

    deal, request_id = _asked(db, biller, agreed)
    token = context.set_actor(context.Actor(kind="person", service="support", person_id=_requests(db, deal)[0].asked_by))
    try:
        billing.tell_cancelled(db, db.get(Agreement, deal["id"]), "Made-up: cancelled", "Example Officer")
        db.commit()
    finally:
        context.reset_actor(token)
    _mark(db, request_id, DELIVERED)
    assert _one(calls, request_id)["cancel_asked"] is True
    assert _resend(calls, request_id) == ["billing.requested", "billing.cancelled"]
    pending = [m for m in db.scalars(select(Outbox).where(Outbox.record_id == request_id, Outbox.state == PENDING))]
    assert {(m.type, m.record_version) for m in pending} == {("billing.requested", 1), ("billing.cancelled", 2)}
    db.execute(delete(Outbox).where(Outbox.record_id == request_id))
    db.commit()
    assert _resend(calls, request_id) == ["billing.requested", "billing.cancelled"]
    made = {m.type: m for m in db.scalars(select(Outbox).where(Outbox.record_id == request_id))}
    assert made["billing.requested"].record_version == 1 and made["billing.cancelled"].record_version >= 2
    for message in made.values():
        message.envelope("support").validate()


def test_a_closed_or_unknown_request_sends_nothing(db, calls, biller, agreed, deliver):  # noqa: F811
    _deal, request_id = _asked(db, biller, agreed)
    _mark(db, request_id, DELIVERED)
    assert deliver(_state(request_id, 2, "void", state="refused")) == "applied"
    assert _resend(calls, request_id) == []
    assert _resend(calls, str(uuid.uuid4())) == []


def test_a_request_contracts_closed_starts_no_cover_whatever_finance_says(db, calls, biller, agreed,  # noqa: F811
                                                                          deliver):  # noqa: F811
    deal, request_id = _asked(db, biller, agreed)
    assert deliver(_state(request_id, 2, "void", state="refused")) == "applied"
    assert deliver(_state(request_id, 3, "paid", [_paid()])) == "applied"  # Finance restored from a backup
    db.rollback()
    assert {cover.status for cover in _covers(db, deal)} == {"waiting"}
    assert _requests(db, deal)[0].state == "refused"
