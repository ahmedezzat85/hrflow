"""PAY-2: work before the money (trusted, released, critical), what stays owed, and the manager decisions about it,
through the browser API and HRFlow's billing messages. Made-up data only."""
import datetime as dt
import threading
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.clients.models import Client
from app.contracts.models import BillingRequest, Event
from app.desk import offers
from app.desk.models_charges import Charge
from app.desk.models_offers import TicketOffer
from app.desk.models_tickets import Ticket
from app.registry import load_message_handlers
from tests.test_billing_state import _paid, _payment, _state, deliver  # noqa: F401
from tests.test_clients_products import _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_move import _move
from tests.test_contracts_tables import pinned_today  # noqa: F401
from tests.test_ticket_life import _done, _read, _ticket, _worker, me  # noqa: F401
from tests.test_ticket_offers import (CHARGER, HEAD, MESSAGE, _accepted, _events, _new_ticket, _no, _ok, _row, _send,
                                      _url, charger)  # noqa: F401
from tests.test_ticket_deadlines import _report
from tests.test_tickets import AGENT, agent  # noqa: F401

load_message_handlers()

MANAGER = dict(AGENT, public_id="5f0c1d2e-0000-4000-8000-00000000d107", permissions=[
    "desk.ticket.read", "desk.ticket.write", "desk.charge.waive", "contracts.cover.release", "contracts.unpaid.read",
    "contracts.agreement.read"])
WHY = "Made-up reason"


@pytest.fixture()
def manager(db, app, hrflow, me):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


@pytest.fixture()
def head(db, app, hrflow, me):  # noqa: F811
    return _signed_in(app, hrflow, HEAD)


def _limit(head, client, amount, currency="EGP", version=0, reason=WHY):  # noqa: F811
    return head.put(f"/api/desk/trusted-clients/{client.id}/{currency}",
                    json={"limit": amount, "reason": reason, "version": version})


def _view(browser, ticket) -> dict:
    return _ok(browser.get(_url(ticket)))


def _charges(browser, ticket, tail) -> str:
    return f"/api/desk/tickets/{ticket['id']}/charges/{tail}"


def _decisions(browser) -> dict:
    return _ok(browser.get("/api/desk/decisions"))


def _requests(db) -> dict:  # noqa: F811
    db.rollback()
    return {r.id: r for r in db.scalars(select(BillingRequest))}


def _kinds(db) -> list[str]:  # noqa: F811
    db.rollback()
    return sorted(k for k in db.scalars(select(Event.kind))
                  if k in ("released", "release_kept_waiting", "charge_waived", "trust_limit_set",
                           "reversal_continued", "reversal_paused"))


def _resolve(browser, ticket):
    ticket = _read(browser, ticket)
    if ticket["status"] == "new" or not ticket["around"]["owner"]:
        ticket = _done(browser, ticket, "take")
    return _done(browser, ticket, "resolve", note="Fixed it")


def _past(browser, ticket, minutes=30):
    ended = dt.datetime.now(dt.timezone.utc)
    return browser.post(f"/api/desk/tickets/{ticket['id']}/sessions/past", json={
        "id": str(uuid.uuid4()), "tool": "phone_only", "summary": "Talked it through",
        "started_at": (ended - dt.timedelta(minutes=minutes)).isoformat(), "ended_at": ended.isoformat()})


def test_a_trusted_client_starts_and_finance_is_asked_when_the_work_is_done(
        db, charger, head, manager, client, products):  # noqa: F811
    _no(_limit(head, client, "4500.00", reason=" "), "a reason is needed")
    assert _limit(charger, client, "4500.00").status_code == 403
    _ok(_limit(head, client, "4500.00"))
    _ok(_limit(head, client, "4500.00"))  # again: nothing changes
    _no(_limit(head, client, "9000.00"), "changed meanwhile")
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    view = _view(charger, ticket)
    assert view["offers"][0]["early"] == "trusted" and view["offers"][0]["trusted_used"] == "4500.00"
    assert _row(db, ticket).authorised_at is not None and _requests(db) == {}
    second = _new_ticket(db, charger, client, lambda: products("RIS"))
    other = _accepted(charger, second)  # over the limit: waits, and Finance is asked first
    assert _row(db, second).authorised_at is None and list(_requests(db)) == [other]
    assert _ok(head.get("/api/desk/trusted-clients"))["rows"][0]["limit"] == "4500.00"

    _resolve(charger, ticket)
    assert offer_id in _requests(db)
    assert [r["why"] for r in _decisions(manager)["unpaid"]] == ["trusted"]
    assert _kinds(db) == ["trust_limit_set"]


def test_limits_are_per_currency(db, charger, head, client, products):  # noqa: F811
    _ok(_limit(head, client, "100000.00", currency="USD"))
    ticket = _new_ticket(db, charger, client, products)
    _accepted(charger, ticket)  # EGP has no limit
    assert _row(db, ticket).authorised_at is None


@pytest.mark.parametrize("freed", ["paid", "waived", "cancelled"])
def test_the_reserved_amount_is_freed(db, charger, head, manager, client, products, deliver, freed):  # noqa: F811
    _ok(_limit(head, client, "4500.00"))
    first = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, first)
    if freed == "paid":
        _resolve(charger, first)
        deliver(_state(offer_id, 1, "paid", [_paid(amount="4500.00")]))
    elif freed == "waived":
        charge = _view(manager, first)["charges"][0]["id"]
        _ok(manager.post(_charges(manager, first, f"{charge}/waive"), json={"reason": WHY}))
    else:
        _done(charger, _read(charger, first), "close", close_reason="cancelled", note="Not needed")
    second = _new_ticket(db, charger, client, lambda: products("RIS"))
    _accepted(charger, second)
    assert _row(db, second).authorised_at is not None


def test_two_acceptances_at_once_share_one_limit(db, app, hrflow, charger, head, client, products):  # noqa: F811
    _ok(_limit(head, client, "4500.00"))
    tickets = [_new_ticket(db, charger, client, products), _new_ticket(db, charger, client, lambda: products("RIS"))]
    browsers = [charger, _signed_in(app, hrflow, CHARGER)]
    offers = []
    for browser, ticket in zip(browsers, tickets):
        offer_id, sent = _send(browser, ticket)
        _ok(sent)
        offers.append(offer_id)
    answers = [None, None]

    def answer(i):
        answers[i] = browsers[i].post(_url(tickets[i], f"/{offers[i]}/answer"),
                                      json={"accepted": True, "name": "Made Up Contact", "how": "phone"})

    threads = [threading.Thread(target=answer, args=(i,)) for i in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert [a.status_code for a in answers] == [200, 200]
    assert sorted(_row(db, t).authorised_at is not None for t in tickets) == [False, True]


@pytest.mark.parametrize("requested", [True, False])
def test_a_manager_releases(db, charger, manager, client, products, requested):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    if requested:
        ask = _url(ticket, f"/{offer_id}/release-request")
        _no(charger.post(ask, json={"reason": " "}), "a reason is needed")
        _ok(charger.post(ask, json={"reason": WHY}))
        _ok(charger.post(ask, json={"reason": WHY}))
        assert [(w["kind"], w["reason"]) for w in _decisions(manager)["waiting"]] == [("release", WHY)]
        request = _view(manager, ticket)["offers"][0]["release_request"]["id"]
        keep = _url(ticket, f"/{offer_id}/keep-waiting")
        _ok(manager.post(keep, json={"reason": WHY, "request_id": request}))
        _ok(manager.post(keep, json={"reason": WHY, "request_id": request}))
        assert _decisions(manager)["waiting"] == [] and _row(db, ticket).authorised_at is None
    release = _url(ticket, f"/{offer_id}/release")
    assert charger.post(release, json={"reason": WHY}).status_code == 403
    _no(manager.post(release, json={"reason": ""}), "a reason is needed")
    _ok(manager.post(release, json={"reason": WHY}))
    _ok(manager.post(release, json={"reason": WHY}))
    row = _row(db, ticket)
    assert row.authorised_at is not None and row.status == "open"
    assert _view(manager, ticket)["offers"][0]["early"] == "release"
    assert _queue(charger, ticket)["may_start"] is True
    assert _kinds(db) == ["release_kept_waiting"] * requested + ["released"]
    assert [r["why"] for r in _decisions(manager)["unpaid"]] == ["release"]


def _queue(browser, ticket) -> dict:
    found = _ok(browser.post("/api/desk/tickets/search", json={}))
    return next(r for r in found["rows"] if r["id"] == ticket["id"])


def test_a_critical_job_is_charged_after_the_work(db, charger, manager, client, products, deliver):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products, priority="critical")
    assert _row(db, ticket).authorised_at is not None
    _ok(_past(charger, _done(charger, _read(charger, ticket), "take")))
    view = _view(charger, ticket)
    assert view["may_charge"] is False and view["charges"][0]["basis"] == "critical"
    _report(charger, ticket)
    _resolve(charger, ticket)
    view = _view(charger, ticket)
    assert view["may_charge"] is True and view["sessions"] == 1
    body = {"id": str(uuid.uuid4()), "kind": "hours", "hours": 2, "price": "1000.00", "currency": "EGP",
            "billed_to_id": view["choices"]["payers"][0]["id"], "message": MESSAGE}
    url = f"/api/desk/tickets/{ticket['id']}/offers/charge"
    assert manager.post(url, json=body).status_code == 403
    _ok(charger.post(url, json=body))
    view = _ok(charger.post(url, json=body))
    assert view["may_charge"] is False and view["charges"][0]["amount"] == "2000.00"
    assert list(_requests(db)) == [body["id"]]
    assert [(r["why"], r["amount"]) for r in _decisions(manager)["unpaid"]] == [("critical", "2000.00")]
    deliver(_state(body["id"], 1, "paid", [_paid(amount="2000.00")]))
    assert _decisions(manager)["unpaid"] == []


@pytest.mark.parametrize("invoice", ["asked", "sent", "part_paid", "paid"])
def test_waiving_at_each_invoice_state(db, charger, manager, client, products, deliver, invoice):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    _ok(manager.post(_url(ticket, f"/{offer_id}/release"), json={"reason": WHY}))
    if invoice == "sent":
        deliver(_state(offer_id, 1))
    if invoice == "part_paid":
        deliver(_state(offer_id, 1, "partially_paid", [_payment(amount="100.00")]))
    if invoice == "paid":
        deliver(_state(offer_id, 1, "paid", [_paid(amount="4500.00")]))
    charge = _view(manager, ticket)["charges"][0]["id"]
    url = _charges(manager, ticket, f"{charge}/waive")
    assert charger.post(url, json={"reason": WHY}).status_code == 403
    _no(manager.post(url, json={"reason": " "}), "a reason is needed")
    if invoice in ("part_paid", "paid"):
        _no(manager.post(url, json={"reason": WHY}), "paid cannot be waived")
        return
    _ok(manager.post(url, json={"reason": WHY}))
    _ok(manager.post(url, json={"reason": WHY}))
    assert _requests(db)[offer_id].cancel_asked_at is not None
    assert _row(db, ticket).authorised_at is not None
    listed = _decisions(manager)
    assert listed["unpaid"] == [] and listed["waived"][0]["reason"] == WHY
    assert listed["waived_totals"] == [{"currency": "EGP", "amount": "4500.00"}]
    assert _kinds(db) == ["charge_waived", "released"]


@pytest.mark.parametrize("choice", ["continue", "pause"])
def test_a_reversed_payment_is_decided(db, charger, manager, client, products, deliver, choice):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    deliver(_state(offer_id, 1, "paid", [_paid(amount="4500.00")]))
    reversal = _state(offer_id, 2, "sent", [_paid(amount="4500.00", reversed=True)])
    deliver(reversal)
    deliver(reversal)
    assert _row(db, ticket).authorised_at is not None
    assert [w["kind"] for w in _decisions(manager)["waiting"]] == ["reversal"]
    charge = _view(manager, ticket)["charges"][0]["id"]
    url = _charges(manager, ticket, f"{charge}/reversal")
    assert charger.post(url, json={"choice": choice, "reason": WHY}).status_code == 403
    _no(manager.post(url, json={"choice": choice, "reason": " "}), "a reason is needed")
    _ok(manager.post(url, json={"choice": choice, "reason": WHY}))
    _ok(manager.post(url, json={"choice": choice, "reason": WHY}))
    row = _row(db, ticket)
    assert _decisions(manager)["waiting"] == []
    assert (row.held, row.status) == ((True, "waiting") if choice == "pause" else (False, "open"))
    assert _queue(charger, ticket)["may_start"] is (choice == "continue")
    if choice == "pause":
        assert _past(charger, ticket).status_code == 422
        deliver(_state(offer_id, 3, "paid", [_paid("502", amount="4500.00")]))
        row = _row(db, ticket)
        assert (row.held, row.status) == (False, "open")
    assert _kinds(db) == ["reversal_continued" if choice == "continue" else "reversal_paused"]
    listed = _ok(manager.get("/api/manager-decisions"))["rows"]  # the month's list in Contracts
    assert [(r["decision"], r["choice"]) for r in listed] == [("reversal", "continued" if choice == "continue" else "paused")]
    assert ticket["number"] in listed[0]["about"]


def test_who_sees_the_page(db, app, hrflow, charger, manager, head, agent, client, products):  # noqa: F811
    assert agent.get("/api/desk/decisions").status_code == 403
    assert charger.get("/api/desk/decisions").status_code == 403
    assert manager.get("/api/desk/trusted-clients").status_code == 403


def test_the_app_login_cannot_delete(app_engine):
    for table in ("desk.charge", "desk.trusted_limit"):
        with app_engine.connect() as c, pytest.raises(ProgrammingError, match="permission denied"):
            c.execute(text(f"DELETE FROM {table}"))


# --- after review ----------------------------------------------------------------------------------------------------

def _priority(browser, ticket, priority):
    return _done(browser, _read(browser, ticket), "priority", priority=priority)


def _unpaid(manager) -> list[tuple]:
    return [(r["why"], r["amount"]) for r in _decisions(manager)["unpaid"]]


@pytest.mark.parametrize("then", ["left", "lowered", "closed", "auto_closed"])
def test_solved_critical_work_without_a_session_stays_owed(db, charger, manager, client, products, then):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products, priority="critical")
    _report(charger, ticket)
    _resolve(charger, ticket)
    if then == "lowered":
        _priority(charger, ticket, "normal")
    elif then != "left":
        db.rollback()
        row = db.get(Ticket, ticket["id"])
        if then == "closed":
            row.status, row.close_reason = "closed", "solved"
        else:
            row.status_since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
        db.commit()
    assert _unpaid(manager) == [("critical", None)]
    assert _view(charger, ticket)["may_charge"] is True


def test_critical_work_with_nothing_done_is_not_owed(db, charger, manager, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products, priority="critical")
    _done(charger, _read(charger, ticket), "close", close_reason="cancelled", note="Not needed")
    assert _unpaid(manager) == []


def test_a_second_reversal_keeps_the_pause(db, charger, manager, client, products, deliver):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    deliver(_state(offer_id, 1, "paid", [_paid(amount="4500.00")]))
    deliver(_state(offer_id, 2, "sent", [_paid(amount="4500.00", reversed=True)]))
    charge = _view(manager, ticket)["charges"][0]["id"]
    _ok(manager.post(_charges(manager, ticket, f"{charge}/reversal"), json={"choice": "pause", "reason": WHY}))
    first = _paid(amount="4500.00", reversed=True)
    deliver(_state(offer_id, 3, "partially_paid", [first, _payment("502", amount="100.00")]))
    deliver(_state(offer_id, 4, "sent", [first, _payment("502", amount="100.00", reversed=True)]))
    assert _row(db, ticket).held is True and _decisions(manager)["waiting"] == []


@pytest.mark.parametrize("limit", [None, "9000.00"])
def test_an_accepted_price_is_owed_once_when_the_job_turns_critical(
        db, charger, head, manager, client, products, limit):  # noqa: F811
    if limit:
        _ok(_limit(head, client, limit))
    ticket = _new_ticket(db, charger, client, products)
    _accepted(charger, ticket)
    _priority(charger, ticket, "critical")
    assert _unpaid(manager) == [("trusted" if limit else "critical", "4500.00")]


@pytest.mark.parametrize("raised_again,limit", [(True, None), (False, None), (True, "9000.00")])
def test_a_price_accepted_for_critical_work_is_not_charged_twice(
        db, charger, head, manager, client, products, raised_again, limit):  # noqa: F811
    if limit:
        _ok(_limit(head, client, limit))
    ticket = _new_ticket(db, charger, client, products, priority="critical")
    _done(charger, _read(charger, ticket), "take")
    _ok(_past(charger, ticket))
    _priority(charger, ticket, "normal")
    _accepted(charger, ticket)
    if raised_again:
        _priority(charger, ticket, "critical")
        _report(charger, ticket)
    _resolve(charger, ticket)
    view = _view(charger, ticket)
    assert view["may_charge"] is False and len(view["charges"]) == 1
    assert [amount for _, amount in _unpaid(manager)] == ["4500.00"]


def test_a_moved_client_takes_its_charges_and_missing_limits(
        db, app, hrflow, charger, head, manager, client, products):  # noqa: F811
    wrong = _new_client(db, "Example Hosp. (made-up)")
    _ok(_limit(head, client, "100.00"))
    _ok(_limit(head, wrong, "9000.00"))
    _ok(_limit(head, wrong, "700.00", currency="USD"))
    ticket = _new_ticket(db, charger, wrong, products)
    _accepted(charger, ticket)
    mover = _signed_in(app, hrflow, dict(MANAGER, public_id="5f0c1d2e-0000-4000-8000-00000000d108", permissions=[
        "contracts.agreement.read", "contracts.agreement.write", "contracts.client.read", "contracts.client.write",
        "contracts.cover.release"]))
    _ok(_move(mover, wrong, client, [(wrong.main_site, client.main_site)]))
    rows = _ok(head.get("/api/desk/trusted-clients"))["rows"]
    assert [(r["client_id"], r["currency"], r["limit"]) for r in rows] == [
        (client.id, "EGP", "100.00"), (client.id, "USD", "700.00")]
    db.rollback()
    assert [c.client_id for c in db.scalars(select(Charge))] == [client.id]


@pytest.mark.parametrize("accepted_only", [False, True])
def test_money_is_followed_for_an_archived_client(
        db, charger, manager, client, products, deliver, accepted_only):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    if not accepted_only:
        deliver(_state(offer_id, 1, "paid", [_paid(amount="4500.00")]))
    _resolve(charger, ticket)
    db.rollback()
    db.get(Ticket, ticket["id"]).status_since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
    db.get(Client, client.id).archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    if accepted_only:
        # Contracts starts no cover for an archived client today; should it say one started, the ticket takes it.
        offers._cover_started(db, db.get(TicketOffer, offer_id).agreement_id, "payment")
        db.commit()
        assert "offer_paid" in _events(db, ticket)
        return
    deliver(_state(offer_id, 2, "sent", [_paid(amount="4500.00", reversed=True)]))
    assert _unpaid(manager) == [("reversed", "4500.00")]
    deliver(_state(offer_id, 3, "paid", [_paid("502", amount="4500.00")]))
    assert _unpaid(manager) == []


def test_work_resolved_then_cancelled_stays_owed(db, charger, head, manager, client, products):  # noqa: F811
    _ok(_limit(head, client, "4500.00"))
    ticket = _new_ticket(db, charger, client, products)
    _accepted(charger, ticket)
    _resolve(charger, ticket)
    _done(charger, _read(charger, ticket), "reopen")
    _done(charger, _read(charger, ticket), "close", close_reason="cancelled", note="Not needed")
    assert _unpaid(manager) == [("trusted", "4500.00")]


@pytest.mark.parametrize("reason", ["cancelled", "duplicate"])
def test_closing_without_work_leaves_nothing_unpaid(db, charger, manager, client, products, reason):  # noqa: F811
    first = _new_ticket(db, charger, client, products)
    second = _new_ticket(db, charger, client, lambda: products("RIS"))
    sent = _new_ticket(db, charger, client, lambda: products("LIS"))
    offer_id = _accepted(charger, second)
    _ok(_send(charger, sent)[1])
    for ticket in (second, sent):
        if reason == "duplicate":
            _done(charger, _read(charger, ticket), "duplicate", of_id=first["id"])
        else:
            _done(charger, _read(charger, ticket), "close", close_reason=reason, note="Not needed")
    assert _unpaid(manager) == []
    assert _requests(db)[offer_id].cancel_asked_at is not None
    assert [_view(charger, t)["offers"][0]["state"] for t in (second, sent)] == ["withdrawn", "withdrawn"]


def test_a_trusted_price_not_yet_asked_for_is_waived(db, charger, head, manager, client, products):  # noqa: F811
    _ok(_limit(head, client, "4500.00"))
    ticket = _new_ticket(db, charger, client, products)
    _accepted(charger, ticket)
    charge = _view(manager, ticket)["charges"][0]["id"]
    _ok(manager.post(_charges(manager, ticket, f"{charge}/waive"), json={"reason": WHY}))
    _resolve(charger, ticket)
    assert _requests(db) == {} and _unpaid(manager) == []
    assert _decisions(manager)["waived_totals"] == [{"currency": "EGP", "amount": "4500.00"}]


def test_amounts_need_a_money_permission(db, app, hrflow, charger, manager, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    _ok(charger.post(_url(ticket, f"/{offer_id}/release-request"), json={"reason": WHY}))
    releaser = _signed_in(app, hrflow, dict(MANAGER, public_id="5f0c1d2e-0000-4000-8000-00000000d109",
                                            permissions=["desk.ticket.read", "contracts.cover.release"]))
    listed = _decisions(releaser)
    assert [(w["kind"], w["amount"], w["currency"], w["owes"]) for w in listed["waiting"]] == [
        ("release", None, None, None)]
    assert listed["unpaid"] is None and "4500" not in releaser.get("/api/desk/decisions").text


REFUSALS = {"refused": {"state": "refused"}, "voided": {"status": "void"}}


@pytest.mark.parametrize("how", REFUSALS)
@pytest.mark.parametrize("came_by", ["critical_lowered", "raised_and_lowered", "trusted"])
def test_work_stays_owed_when_its_price_is_replaced(
        db, charger, head, manager, client, products, deliver, how, came_by):  # noqa: F811
    if came_by == "trusted":
        _ok(_limit(head, client, "4500.00"))
    priority = "critical" if came_by == "critical_lowered" else "normal"
    ticket = _new_ticket(db, charger, client, products, priority=priority)
    if came_by == "critical_lowered":
        _done(charger, _read(charger, ticket), "take")
        _ok(_past(charger, ticket))
        _priority(charger, ticket, "high")
    first = _accepted(charger, ticket)
    if came_by == "raised_and_lowered":
        _priority(charger, ticket, "critical")
        _ok(_past(charger, ticket))
        _priority(charger, ticket, "high")
    if came_by == "trusted":  # Finance is asked once the work is done
        _resolve(charger, ticket)
        _done(charger, _read(charger, ticket), "reopen")
    deliver(_state(first, 1, **REFUSALS[how]))
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    assert [amount for _, amount in _unpaid(manager)] == [None]  # to be priced until the client answers
    _ok(charger.post(_url(ticket, f"/{offer_id}/answer"),
                     json={"accepted": True, "name": "Made Up Contact", "how": "phone"}))
    assert [amount for _, amount in _unpaid(manager)] == ["4500.00"]
    _resolve(charger, ticket)
    assert [amount for _, amount in _unpaid(manager)] == ["4500.00"]
    assert _view(charger, ticket)["may_charge"] is False


@pytest.mark.parametrize("limit", [None, "9000.00"])
def test_critical_work_nobody_did_is_not_owed_under_a_later_price(
        db, charger, head, manager, client, products, limit):  # noqa: F811
    if limit:
        _ok(_limit(head, client, limit))
    ticket = _new_ticket(db, charger, client, products, priority="critical")
    _priority(charger, ticket, "normal")
    _accepted(charger, ticket)
    assert [why for why, _ in _unpaid(manager)] == (["trusted"] if limit else [])
    assert len(_view(charger, ticket)["charges"]) == (1 if limit else 0)
    _priority(charger, ticket, "critical")  # owed once from here, under the accepted price
    assert [amount for _, amount in _unpaid(manager)] == ["4500.00"]


def test_critical_work_lowered_before_it_is_resolved_stays_owed(db, charger, manager, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products, priority="critical")
    _priority(charger, ticket, "high")
    assert _unpaid(manager) == []  # nothing done yet
    _resolve(charger, ticket)
    assert _unpaid(manager) == [("critical", None)]
    assert _view(charger, ticket)["may_charge"] is True
