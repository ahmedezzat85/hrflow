"""BIL-3a: what Support does with `billing.state`: the copy, cover that starts when paid, reversed payments, refusals, and
repeats. Made-up clients, people, invoices and amounts only."""
import copy
import datetime as dt
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from platform_kit import context, messages
from platform_kit.messages import APPLIED, DUPLICATE, STALE, Envelope, receive

from app.contracts import starting
from app.contracts.models import (AgreementLine, BillingRequest, BillingRequestLine, Entitlement, Event, InvoiceRef,
                                  ManagerRequest, PaymentAlert)
from app.registry import load_message_handlers
from app.service import inbox
from app.service.models import Inbox, RecordVersion
from app.service.session import make_session_factory
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import READ, WRITE, _count, _ok, officer  # noqa: F401
from tests.test_contracts_move import _move, duplicate  # noqa: F401
from tests.test_contracts_release import (END, MANAGER, START, TODAY, _covers, _do, contract, manager,  # noqa: F401
                                          site_date)

load_message_handlers()
DAY = dt.timedelta(days=1)


def _asked(db, deal, lines=None, kind="contract") -> str:  # noqa: F811
    """A request as "Ask for invoice" (BIL-1b) saves it, for these agreement lines or all of them."""
    db.rollback()
    booked = [line for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])
                                          .order_by(AgreementLine.id)) if lines is None or line.id in lines]
    request = BillingRequest(agreement_id=deal["id"], kind=kind, billed_to_id=deal["client_id"], currency="EGP",
                             asked_by="u-1001")
    db.add(request)
    db.flush()
    for line in booked:
        cover = db.scalar(select(Entitlement).where(Entitlement.agreement_line_id == line.id))
        db.add(BillingRequestLine(request_id=request.id, agreement_line_id=line.id, product_id=cover.product_id,
                                  site_id=cover.site_id, description="Made-up line", amount=Decimal("500.00")))
    db.commit()
    return request.id


def _payment(number="501", date=TODAY, amount="500.00", withheld="0.00", reversed=False) -> dict:
    return {"id": number, "date": str(date), "amount": amount, "withheld": withheld, "currency": "EGP",
            "paid_by": "bank_transfer", "recorded_by": "Example Accountant", "reversed": reversed,
            "reversed_on": str(TODAY) if reversed else None, "reversed_by": "Example Accountant" if reversed else None}


def _state(request_id, version, status="sent", payments=(), state="drafted", number="INV-EXAMPLE-1", **more) -> dict:
    data = copy.deepcopy(messages.example("billing.state.v1"))
    paid = sum(Decimal(p["amount"]) for p in payments if not p["reversed"])
    withheld = sum(Decimal(p["withheld"]) for p in payments if not p["reversed"])
    data |= {"id": str(uuid.uuid4()), "record_id": request_id, "record_version": version}
    data["payload"] = {
        "state": state,
        "refusal": ({"by": "Example Accountant", "at": "2027-03-01T10:00:00Z", "reason": "Made-up reason"}
                    if state == "refused" else None),
        "invoice": {"number": number, "status": status, "issue_date": "2027-03-01", "due_date": "2027-03-31",
                    "currency": "EGP", "total": "1000.00", "paid": f"{paid:.2f}", "withheld": f"{withheld:.2f}",
                    "open": "0.00" if status in ("paid", "void") else f"{1000 - paid - withheld:.2f}"},
        "payments": list(payments), "previous_numbers": []} | more
    return data


@pytest.fixture()
def deliver(app_engine):
    """What the receiving route does with one message, in one transaction."""
    sessions = make_session_factory(app_engine)

    def send(message) -> str:
        envelope = Envelope.from_dict(message)
        token = context.set_actor(context.Actor(kind="service", service="hrflow"))
        try:
            with sessions() as session:
                outcome = receive(session, Inbox, RecordVersion, envelope, inbox.HANDLERS[("billing.state", 1)])
                session.commit()
            return outcome
        finally:
            context.reset_actor(token)

    return send


def _kinds(db, deal) -> list[str]:  # noqa: F811
    db.rollback()
    return [kind for kind in db.scalars(select(Event.kind).where(Event.agreement_id == deal["id"])
                                        .order_by(Event.at, Event.kind))
            if kind.startswith(("billing_", "invoice_", "payment_", "cover_"))]


def _covered(db, deal) -> set:  # noqa: F811
    return {(cover.status, cover.covered_from, cover.start_kind, cover.released_early) for cover in _covers(db, deal)}


def _paid(number="501", date=TODAY, amount="1000.00", **more):
    return _payment(number, date, amount, **more)


def test_the_copy_follows_the_newest_state_and_a_repeat_or_a_late_one_changes_nothing(db, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    draft = _state(request, 1, "draft", number="DRAFT-1")
    sent = _state(request, 2)
    paid = _state(request, 3, "paid", [_paid()])
    assert [deliver(draft), deliver(sent), deliver(paid)] == [APPLIED] * 3
    assert deliver(paid) == DUPLICATE and deliver(paid | {"id": str(uuid.uuid4())}) == STALE
    assert deliver(_state(request, 1, "void")) == STALE  # an old one arrives late
    db.rollback()
    ref = db.get(InvoiceRef, request)
    assert (ref.status, ref.invoice_number, ref.total, ref.open_amount, ref.source_version) == (
        "paid", "INV-EXAMPLE-1", Decimal("1000.00"), Decimal("0.00"), 3)
    assert _kinds(db, deal) == ["billing_drafted", "invoice_sent", "cover_started", "invoice_paid"]
    assert _covered(db, deal) == {("active", TODAY, "payment", False)}


def test_a_waiting_payer_and_then_a_draft(db, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    waiting = _state(request, 1)
    waiting["payload"] = {"state": "waiting_payer", "refusal": None, "invoice": None, "payments": [],
                          "previous_numbers": []}
    deliver(waiting)
    db.rollback()
    assert db.get(InvoiceRef, request).total is None and _kinds(db, deal) == []
    deliver(_state(request, 2, "draft", number="DRAFT-1"))
    assert _kinds(db, deal) == ["billing_drafted"]


@pytest.mark.parametrize("paid_on", [START - 5 * DAY, START + 10 * DAY])
def test_cover_starts_on_the_day_the_money_came_or_its_later_start(db, contract, deliver, paid_on):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    deliver(_state(request, 1, "paid", [_paid(date=paid_on)]))
    assert _covered(db, deal) == {("active", max(START, paid_on), "payment", False)}


def test_a_part_payment_starts_nothing_and_cover_starts_from_the_last_receipt(db, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    first = _payment("501", TODAY - 3 * DAY, "400.00")
    deliver(_state(request, 1, "partially_paid", [first]))
    assert {c[0] for c in _covered(db, deal)} == {"waiting"}
    deliver(_state(request, 2, "paid", [first, _payment("502", TODAY, "550.00", withheld="50.00")]))
    assert _covered(db, deal) == {("active", TODAY, "payment", False)}  # withheld tax counts as paid
    db.rollback()
    ref = db.get(InvoiceRef, request)
    assert (ref.paid, ref.withheld) == (Decimal("950.00"), Decimal("50.00"))
    assert _kinds(db, deal) == ["billing_drafted", "invoice_part_paid", "cover_started", "invoice_paid"]


def test_cover_released_early_does_not_move(db, contract, manager, deliver):  # noqa: F811
    deal = contract()
    _ok(_do(manager, deal))
    request = _asked(db, deal)
    deliver(_state(request, 1, "paid", [_paid(date=TODAY + 5 * DAY)]))
    assert _covered(db, deal) == {("active", TODAY, "release", True)}
    assert "cover_started" not in _kinds(db, deal)


def test_payment_answers_an_early_release_that_was_asked(db, contract, officer, deliver):  # noqa: F811
    deal = contract()
    _ok(_do(officer, deal, "release/ask"))
    deliver(_state(_asked(db, deal), 1, "paid", [_paid()]))
    db.rollback()
    asked = db.scalar(select(ManagerRequest).where(ManagerRequest.agreement_id == deal["id"]))
    assert (asked.status, asked.answer_reason) == ("closed", "closed: the invoice was paid")


def test_added_lines_start_only_their_own(db, contract, deliver):  # noqa: F811
    deal = contract("A", "B")
    covers = [(cover.id, cover.agreement_line_id) for cover in _covers(db, deal)]
    deliver(_state(_asked(db, deal, lines=[covers[0][1]], kind="added_lines"), 1, "paid", [_paid()]))
    assert sorted(cover.status for cover in _covers(db, deal)) == ["active", "waiting"]


def test_a_paid_status_with_something_open_starts_and_resolves_nothing(db, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    wrong = _state(request, 1, "paid", [_paid(reversed=True), _paid("502", amount="500.00")])
    wrong["payload"]["invoice"]["open"] = "500.00"
    deliver(wrong)
    db.rollback()
    assert db.scalar(select(PaymentAlert.resolved_at)) is None
    assert {c[0] for c in _covered(db, deal)} == {"waiting"}


def test_money_dated_ahead_does_not_put_cover_off(db, contract, deliver):  # noqa: F811
    deal = contract()
    deliver(_state(_asked(db, deal), 1, "paid", [_paid(date=TODAY + 40 * DAY)]))
    assert _covered(db, deal) == {("active", TODAY, "payment", False)}


def test_a_newer_state_starts_what_could_not_start_before(db, contract, client, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    client.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    deliver(_state(request, 1, "paid", [_paid()]))
    deliver(_state(request, 2, "paid", [_paid()]))  # still archived: the reason is not written twice
    assert _kinds(db, deal).count("cover_not_started") == 1
    client.archived_at = None
    db.commit()
    deliver(_state(request, 3, "paid", [_paid()]))
    deliver(_state(request, 4, "paid", [_paid()]))
    assert _covered(db, deal) == {("active", TODAY, "payment", False)}
    assert _kinds(db, deal).count("cover_started") == 1 and _kinds(db, deal).count("invoice_paid") == 1


def test_a_later_start_of_added_lines_shows_in_the_history(db, contract, manager, deliver):  # noqa: F811
    today = dt.date.today()
    deal = contract("A", "B", start=today - 30 * DAY, end=today + 300 * DAY)
    lines = [cover.agreement_line_id for cover in _covers(db, deal)]
    for number, (line, paid_on) in enumerate(zip(lines, (today - 9 * DAY, today - 2 * DAY))):
        request = _asked(db, deal, lines=[line], kind="added_lines")
        deliver(_state(request, 1, "paid", [_paid(str(501 + number), paid_on)], number=f"INV-EXAMPLE-{number}"))
    history = _ok(manager.get(f"/api/agreements/{deal['id']}/page"))["history"]
    assert [one["on"] for one in history if one["kind"] == "cover_started"] == [
        str(today - 2 * DAY), str(today - 9 * DAY)]


def test_a_reversal_alerts_cover_stays_and_paying_again_resolves_it(db, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    deliver(_state(request, 1, "paid", [_paid()]))
    gone = _paid(reversed=True)
    deliver(_state(request, 2, "sent", [gone]))
    db.rollback()
    [alert] = db.scalars(select(PaymentAlert)).all()
    assert (alert.payment_id, alert.amount, alert.currency, alert.reversed_on, alert.resolved_at) == (
        "501", Decimal("1000.00"), "EGP", TODAY, None)
    assert _covered(db, deal) == {("active", TODAY, "payment", False)}  # a reversed payment never stops cover
    deliver(_state(request, 3, "sent", [gone]))  # told again: still one alert
    assert _count(db, PaymentAlert) == 1
    deliver(_state(request, 4, "paid", [gone, _paid("502", TODAY + DAY)]))
    db.rollback()
    assert db.scalar(select(PaymentAlert.resolved_at)) is not None
    assert _covered(db, deal) == {("active", TODAY, "payment", False)}
    assert _kinds(db, deal).count("payment_reversed") == 1 and _kinds(db, deal).count("invoice_paid") == 2


def test_a_refusal_closes_the_request_and_frees_its_lines_also_when_voided(db, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    deliver(_state(request, 1, "draft", number="DRAFT-1"))
    deliver(_state(request, 2, "void", state="refused", number="DRAFT-1"))
    deliver(_state(request, 3, "void", state="refused", number="DRAFT-1"))
    db.rollback()
    row = db.get(BillingRequest, request)
    assert (row.state, row.closed_by_name, row.closed_reason) == ("refused", "Example Accountant", "Made-up reason")
    assert not db.scalar(select(BillingRequestLine.live).where(BillingRequestLine.request_id == request))
    assert _kinds(db, deal) == ["billing_drafted", "billing_refused"]
    assert {c[0] for c in _covered(db, deal)} == {"waiting"}


def test_money_on_a_cancelled_contract_is_recorded_with_why(db, contract, manager, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    version = _ok(manager.get(f"/api/agreements/{deal['id']}/release"))["version"]
    _ok(manager.post(f"/api/agreements/{deal['id']}/cancel", json={"version": version, "reason": "Made-up reason"}))
    assert deliver(_state(request, 1, "paid", [_paid()])) == APPLIED
    assert "cover_not_started" in _kinds(db, deal)
    assert db.scalar(select(Event.detail).where(Event.kind == "cover_not_started"))["reason"] == "cancelled"
    assert {c[0] for c in _covered(db, deal)} == {"cancelled"}
    page = _ok(manager.get(f"/api/agreements/{deal['id']}/page"))
    assert "cover_not_started_cancelled" in [one["kind"] for one in page["history"]]


def test_cover_that_has_ended_stays_ended_and_the_contract_says_why(db, contract, manager, deliver):  # noqa: F811
    deal = contract(start=TODAY - 60 * DAY, end=TODAY - DAY)
    request = _asked(db, deal)
    assert deliver(_state(request, 1, "paid", [_paid()])) == APPLIED
    assert {c[0] for c in _covered(db, deal)} == {"waiting"}
    assert db.scalar(select(Event.detail).where(Event.kind == "cover_not_started"))["reason"] == "ended"


def test_the_page_shows_cover_started_once(db, contract, manager, deliver):  # noqa: F811
    today = dt.date.today()  # the page shows only days that have arrived, by the real clock
    deal = contract(start=today - 30 * DAY, end=today + 300 * DAY)
    deliver(_state(_asked(db, deal), 1, "paid", [_paid(date=today - 2 * DAY)]))
    history = [one["kind"] for one in _ok(manager.get(f"/api/agreements/{deal['id']}/page"))["history"]]
    assert history.count("cover_started") == 1 and "invoice_paid" in history


def test_a_crash_while_starting_cover_leaves_nothing_and_the_redelivery_applies_once(db, contract, deliver,  # noqa: F811
                                                                                     monkeypatch):
    deal = contract()
    request = _asked(db, deal)
    message = _state(request, 1, "paid", [_paid()])

    def crash(*args, **kw):
        raise RuntimeError("made-up crash")

    with monkeypatch.context() as broken:
        broken.setattr("app.contracts.billing_state.start_cover", crash)
        with pytest.raises(RuntimeError):
            deliver(message)
    db.rollback()
    assert db.get(InvoiceRef, request) is None and {c[0] for c in _covered(db, deal)} == {"waiting"}
    assert deliver(message) == APPLIED and deliver(message) == DUPLICATE
    assert _kinds(db, deal).count("cover_started") == 1


def test_a_state_for_a_request_support_does_not_know_is_refused_and_can_be_sent_again(db, deliver):  # noqa: F811
    message = _state(str(uuid.uuid4()), 1)
    with pytest.raises(inbox.CannotStore):
        deliver(message)
    db.rollback()
    assert db.get(Inbox, message["id"]) is None  # not counted as seen: HRFlow's parked copy still applies later


def test_the_contract_was_moved_to_another_client(db, officer, app, hrflow, client, duplicate, products,  # noqa: F811
                                                  deliver, staff):  # noqa: F811
    mover = _signed_in(app, hrflow, dict(MANAGER, permissions=[READ, WRITE, "contracts.client.read",
                                                               "contracts.client.write", "contracts.cover.release"]))
    made = _ok(officer.post("/api/agreements", json={
        "id": str(uuid.uuid4()), "client_id": duplicate.id, "agreed": True, "owner_id": OTHER["public_id"],
        "billed_to_id": duplicate.id, "currency": "EGP", "pricing": "total", "total": "1000.00",
        "start_date": str(START), "end_date": str(END),
        "lines": [{"site_id": duplicate.main_site, "product_id": products("A")}]}))
    request = _asked(db, made)
    _ok(_move(mover, duplicate, client, [(duplicate.main_site, client.main_site)]))
    assert deliver(_state(request, 1, "paid", [_paid()])) == APPLIED
    assert _covered(db, made) == {("active", TODAY, "payment", False)}
    assert db.scalar(select(Event.client_id).where(Event.kind == "invoice_paid")) == client.id
