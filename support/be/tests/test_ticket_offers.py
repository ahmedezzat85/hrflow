"""PAY-1: the price of work no contract covers, from sending it to "work may start", through the browser API and
HRFlow's billing messages. Made-up data only."""
import datetime as dt
import uuid
from dataclasses import replace

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.clients.models import ClientSite
from app.contracts import adding, deals
from app.contracts.models import Agreement, BillingRequest, Entitlement
from app.desk import tickets
from app.desk.models_offers import TicketOffer
from app.desk.models_tickets import Notice, Ticket, TicketEvent
from app.registry import load_message_handlers
from app.service.models import Outbox
from tests.test_billing_state import _paid, _payment, _state, deliver  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import pinned_today  # noqa: F401
from tests.test_ticket_life import _done, _read, _ticket, _worker, me  # noqa: F401
from tests.test_tickets import AGENT, LOOKER, _covered, _has, agent  # noqa: F401

load_message_handlers()

CHARGER = dict(AGENT, permissions=[*AGENT["permissions"], "desk.charge.price"])
HEAD = dict(AGENT, public_id="5f0c1d2e-0000-4000-8000-00000000d106",
            permissions=["desk.ticket.read", "contracts.trusted_client.manage"])
MESSAGE = "This is outside your contract. Please confirm to go ahead."


@pytest.fixture()
def charger(db, app, hrflow, me):  # noqa: F811
    return _signed_in(app, hrflow, CHARGER)


def _new_ticket(db, browser, client, products, **kw) -> dict:  # noqa: F811
    product = products()
    return _ticket(db, browser, client, product, **kw)


def _url(ticket, tail="") -> str:
    return f"/api/desk/tickets/{ticket['id']}/offers{tail}"


def _ok(answer) -> dict:
    assert answer.status_code == 200, answer.text
    return answer.json()


def _no(answer, why, status=422):
    assert (answer.status_code, answer.json()["detail"]) == (status, why), answer.text


def _send(browser, ticket, offer_id=None, kind="hours", **kw):
    view = _ok(browser.get(_url(ticket)))
    payer = view["choices"]["payers"][0]["id"] if view["choices"] else ""
    body = {"id": offer_id or str(uuid.uuid4()), "kind": kind, "currency": "EGP", "billed_to_id": payer,
            "message": MESSAGE, "price": "1500.00" if kind == "hours" else "6000.00",
            "hours": 3 if kind == "hours" else None} | kw
    return body["id"], browser.post(_url(ticket), json=body)


def _answer(browser, ticket, offer_id, accepted=True, **kw):
    body = {"accepted": accepted, "name": "Made Up Contact", "how": "phone"} | kw
    return browser.post(_url(ticket, f"/{offer_id}/answer"), json=body)


def _accepted(browser, ticket, **kw) -> str:
    offer_id, sent = _send(browser, ticket, **kw)
    _ok(sent)
    _ok(_answer(browser, ticket, offer_id))
    return offer_id


def _row(db, ticket) -> Ticket:  # noqa: F811
    db.rollback()
    return db.get(Ticket, ticket["id"])


def _events(db, ticket) -> list[str]:  # noqa: F811
    db.rollback()
    return [e.kind for e in db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket["id"]))
            if e.kind.startswith("offer_")]


def _requests(db) -> list[BillingRequest]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(BillingRequest)))


@pytest.mark.parametrize("kind,currency,extra", [
    ("hours", "EGP", {}), ("fixed", "USD", {}), ("annual", "EGP", {"cover_starts": str(dt.date.today())})])
def test_work_starts_only_when_paid(db, charger, client, products, deliver, kind, currency, extra):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id, sent = _send(charger, ticket, kind=kind, currency=currency, **extra)
    view = _ok(sent)
    assert view["offers"][0]["amount"] == ("4500.00" if kind == "hours" else "6000.00")
    row = _row(db, ticket)
    assert (row.status, row.wait_reason, row.authorised_at) == ("waiting", "price_or_payment", None)
    assert _requests(db) == []  # nothing is billed before the client says yes

    _ok(_answer(charger, ticket, offer_id))
    _ok(_answer(charger, ticket, offer_id))  # again: nothing changes
    assert [r.id for r in _requests(db)] == [offer_id] and _row(db, ticket).authorised_at is None

    part = _state(offer_id, 1, "partially_paid", [_payment(amount="100.00")])
    deliver(part)
    assert _row(db, ticket).authorised_at is None
    paid = _state(offer_id, 2, "paid", [_paid()])
    deliver(paid)
    deliver(paid)
    row = _row(db, ticket)
    assert row.authorised_at is not None and (row.status, row.wait_reason) == ("open", None)
    assert _events(db, ticket) == ["offer_sent", "offer_accepted", "offer_paid"]
    view = _ok(charger.get(_url(ticket)))
    assert (view["offers"][0]["money"], view["offers"][0]["started"]) == ("paid", True)

    # A reversed payment takes no permission away.
    deliver(_state(offer_id, 3, "sent", [_paid(reversed=True)]))
    assert _row(db, ticket).authorised_at is not None


@pytest.mark.parametrize("message,money", [
    ({"state": "refused"}, "refused"), ({"status": "void"}, "voided")])
def test_a_refused_or_voided_invoice_starts_nothing(db, charger, client, products, deliver, message, money):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    deliver(_state(offer_id, 1, **message))
    assert _row(db, ticket).authorised_at is None
    assert _ok(charger.get(_url(ticket)))["offers"][0]["money"] == money


def test_more_hours_have_their_own_invoice(db, charger, client, products, deliver):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    first = _accepted(charger, ticket)
    deliver(_state(first, 1, "paid", [_paid()]))
    more, sent = _send(charger, ticket, extra=True, hours=2, price="1.00")
    view = _ok(sent)
    assert view["offers"][-1]["amount"] == "3000.00"  # the rate of the accepted price, not the one sent
    assert view["paid_time"]["bought_hours"] == 3 and view["paid_time"]["asked_hours"] == 2
    _ok(_answer(charger, ticket, more))
    assert sorted(r.id for r in _requests(db)) == sorted([first, more])
    assert _row(db, ticket).authorised_at is not None  # the paid hours still allow work
    deliver(_state(more, 1, "paid", [_paid("502")], number="INV-EXAMPLE-2"))
    assert _ok(charger.get(_url(ticket)))["paid_time"]["bought_hours"] == 5


def test_a_declined_price_bills_nothing_and_closes(db, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    _ok(_answer(charger, ticket, offer_id, accepted=False))
    _ok(_answer(charger, ticket, offer_id, accepted=False))
    row = _row(db, ticket)
    assert (row.status, row.close_reason) == ("closed", "client_declined") and _requests(db) == []
    assert _events(db, ticket) == ["offer_sent", "offer_declined"]


def test_a_second_press_and_a_new_price(db, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    first, sent = _send(charger, ticket)
    _ok(sent)
    _ok(_send(charger, ticket, offer_id=first)[1])
    _no(_send(charger, ticket, offer_id=first, hours=4)[1], "already added")
    second, sent = _send(charger, ticket, kind="fixed")
    assert [o["state"] for o in _ok(sent)["offers"]] == ["withdrawn", "sent"]
    _no(_answer(charger, ticket, first), "the price was answered or replaced")
    _ok(_answer(charger, ticket, second))
    _no(_answer(charger, ticket, second, accepted=False), "the price was answered or replaced")
    _no(_send(charger, ticket)[1], "a price is already accepted")


def test_another_product_takes_an_unpaid_price_back(db, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    other = products("RIS")
    _has(db, client, other)
    _done(charger, _read(charger, ticket), "product", product_id=other)
    db.rollback()
    offer = db.get(TicketOffer, offer_id)
    assert offer.state == "withdrawn" and db.get(Agreement, offer.agreement_id).status == "cancelled"
    assert {c.status for c in db.scalars(select(Entitlement))} == {"cancelled"}
    assert _row(db, ticket).authorised_at is None


def test_covered_and_critical_are_not_priced(db, charger, client, products):  # noqa: F811
    product = products()
    _covered(db, _has(db, client, product))
    covered = _ticket(db, charger, client, product)
    assert _ok(charger.get(_url(covered)))["may_price"] is False
    critical = _new_ticket(db, charger, client, lambda: products("RIS"), priority="critical")
    _no(_send(charger, critical, billed_to_id=client.id)[1], "a critical job is charged after the work")


def test_who_may_do_it_and_who_sees_amounts(db, app, hrflow, charger, agent, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    looker = _signed_in(app, hrflow, LOOKER)
    body = {"id": str(uuid.uuid4()), "kind": "fixed", "currency": "EGP", "price": "1.00", "message": MESSAGE}
    assert looker.post(_url(ticket), json=body).status_code == 403
    assert _answer(looker, ticket, offer_id).status_code == 403
    view = _ok(looker.get(_url(ticket)))
    one = view["offers"][0]
    assert [one[k] for k in ("amount", "rate", "currency", "billed_to", "agreement_number")] == [None] * 5
    assert view["money"] is False and view["choices"] is None
    seen = looker.get(f"/api/desk/tickets/{ticket['id']}/thread").text
    assert MESSAGE not in seen and "A price was sent." in seen
    for answer in (looker.get(f"/api/desk/tickets/{ticket['id']}"), looker.post("/api/desk/tickets/search", json={})):
        assert "4500" not in answer.text and "1500" not in answer.text

    assert charger.put("/api/contracts/hourly-rates/EGP", json={"rate": "1500", "version": 0}).status_code == 403
    assert looker.get("/api/contracts/hourly-rates").status_code == 403
    head = _signed_in(app, hrflow, HEAD)
    for _ in range(2):
        rates = _ok(head.put("/api/contracts/hourly-rates/EGP", json={"rate": "1500", "version": 0}))["rates"]
    assert [(r["currency"], r["rate"], r["version"]) for r in rates] == [("EGP", "1500.00", 1), ("USD", None, 0)]
    _no(head.put("/api/contracts/hourly-rates/EGP", json={"rate": "1600", "version": 0}), "changed meanwhile")


def test_the_sender_is_reminded_once(db, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    db.execute(text("UPDATE desk.ticket_offer SET sent_at = now() - interval '10 days'"))
    db.commit()
    for _ in range(2):
        _ok(charger.post("/api/desk/notices/search", json={}))
    db.rollback()
    assert [n.kind for n in db.scalars(select(Notice))
            if n.kind.endswith("reminder")] == ["price_reminder"]


def test_the_queue_says_paid(db, charger, client, products, deliver):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)

    def row():
        found = _ok(charger.post("/api/desk/tickets/search", json={}))
        return next(r for g in found.values() if isinstance(g, list) for r in g
                    if isinstance(r, dict) and r.get("id") == ticket["id"])

    assert (row()["paid"], row()["may_start"]) == ("not_priced", False)
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    assert row()["paid"] == "price_sent"
    _ok(_answer(charger, ticket, offer_id))
    assert row()["paid"] == "unpaid"
    deliver(_state(offer_id, 1, "paid", [_paid()]))
    assert (row()["paid"], row()["may_start"]) == ("paid", True)


def test_the_app_login_cannot_delete(app_engine):
    for table in ("desk.ticket_offer", "contracts.hourly_rate"):
        with app_engine.connect() as c, pytest.raises(ProgrammingError, match="permission denied"):
            c.execute(text(f"DELETE FROM {table}"))


def test_the_request_waits_while_hrflow_is_down(db, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)  # no HRFlow answers here
    waiting = db.scalars(select(Outbox).where(Outbox.record_id == offer_id)).all()
    assert [m.state for m in waiting] == ["pending"]
    assert [r.id for r in _requests(db)] == [offer_id] and _row(db, ticket).authorised_at is None


def test_the_distributor_is_asked_to_pay_first(db, charger, client, products, seller):  # noqa: F811
    product = products()
    _has(db, client, product, bought="distributor", distributor_id=seller.id)
    ticket = _ticket(db, charger, client, product)
    payers = _ok(charger.get(_url(ticket)))["choices"]["payers"]
    assert [(p["id"], p["distributor"]) for p in payers] == [(seller.id, True), (client.id, False)]


def test_a_paid_job_is_listed_apart_and_takes_no_more_products(db, app, hrflow, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    db.rollback()
    agreement_id = db.get(TicketOffer, offer_id).agreement_id
    reader = _signed_in(app, hrflow, dict(HEAD, public_id="5f0c1d2e-0000-4000-8000-00000000d107", permissions=[
        "contracts.client.read", "contracts.agreement.read", "contracts.agreement.write"]))
    listed = _ok(reader.post("/api/agreements/search", json={"tab": "paid_jobs"}))
    assert [r["id"] for r in listed["rows"]] == [agreement_id] and listed["counts"]["paid_jobs"] == 1
    assert listed["counts"]["agreed"] == 0
    cover = _ok(reader.get(f"/api/contracts/clients/{client.id}/cover"))
    assert [(c["id"], c["paid_job"]) for c in cover["contracts"]] == [(agreement_id, True)]
    with pytest.raises(deals.Refused, match="a paid job takes no more products"):
        adding.add_lines(db, agreement_id, 1, [])


def _view(browser, ticket) -> dict:
    return _ok(browser.get(_url(ticket)))


def _move_to(db, browser, ticket, client, products, name="RIS", **kw):  # noqa: F811
    other = products(name)
    _has(db, client, other)
    _done(browser, _read(browser, ticket), "product", product_id=other, **kw)


def _queue_row(browser, ticket) -> dict:
    found = _ok(browser.post("/api/desk/tickets/search", json={}))
    return next(r for r in found["rows"] if r["id"] == ticket["id"])


def test_payment_is_for_the_product_it_was_made_for(db, charger, client, products, deliver):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    deliver(_state(offer_id, 1, "paid", [_paid()]))
    assert _row(db, ticket).authorised_at is not None

    _move_to(db, charger, ticket, client, products)
    view = _view(charger, ticket)
    assert _row(db, ticket).authorised_at is None and view["paid_time"] is None
    assert [(o["state"], o["current"]) for o in view["offers"]] == [("accepted", False)]
    assert view["may_price"] is True and view["may_ask_hours"] is False
    assert (_queue_row(charger, ticket)["paid"], _queue_row(charger, ticket)["may_start"]) == ("not_priced", False)


def test_another_site_of_the_same_product_keeps_the_payment(db, charger, client, products, deliver):  # noqa: F811
    product = products()
    _has(db, client, product)
    ticket = _ticket(db, charger, client, product)
    offer_id = _accepted(charger, ticket)
    deliver(_state(offer_id, 1, "paid", [_paid()]))
    other_site = ClientSite(client_id=client.id, name="Made-up second site")
    db.add(other_site)
    db.commit()
    _has(db, client, product, site_id=other_site.id)
    _done(charger, _read(charger, ticket), "product", product_id=product, site_id=other_site.id)
    assert _row(db, ticket).authorised_at is not None
    assert _view(charger, ticket)["paid_time"]["bought_hours"] == 3


def test_a_part_paid_price_survives_another_product(db, charger, client, products, deliver):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id = _accepted(charger, ticket)
    deliver(_state(offer_id, 1, "partially_paid", [_payment(amount="100.00")]))
    _move_to(db, charger, ticket, client, products)
    db.rollback()
    offer = db.get(TicketOffer, offer_id)
    assert (offer.state, db.get(Agreement, offer.agreement_id).status) == ("accepted", "agreed")
    assert db.get(BillingRequest, offer_id).cancel_asked_at is None
    assert (_row(db, ticket).status, _row(db, ticket).wait_reason) == ("open", None)
    deliver(_state(offer_id, 2, "paid", [_paid()]))  # the rest comes: kept, and no permission for the new product
    assert _row(db, ticket).authorised_at is None
    assert _view(charger, ticket)["offers"][0]["money"] == "paid"


def test_a_critical_ticket_stops_waiting_and_its_price_is_not_accepted(db, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    _done(charger, _read(charger, ticket), "priority", priority="critical")
    row = _row(db, ticket)
    assert row.authorised_at is not None and (row.status, row.wait_reason) == ("open", None)
    _no(_answer(charger, ticket, offer_id), "a critical job is charged after the work")
    _ok(_answer(charger, ticket, offer_id, accepted=False))
    assert _row(db, ticket).status == "open" and _requests(db) == []


def test_a_price_is_not_accepted_once_the_ticket_is_covered(db, charger, client, products, monkeypatch):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    kept = tickets.kept_cover
    monkeypatch.setattr(tickets, "kept_cover", lambda *args: replace(kept(*args), result="covered"))
    _no(_answer(charger, ticket, offer_id), "the ticket is covered")
    _ok(_answer(charger, ticket, offer_id, accepted=False))
    assert _row(db, ticket).status != "closed" and _requests(db) == []


@pytest.mark.parametrize("changed", [{"price": "1.00"}, {"currency": "USD"}, {"billed_to_id": "other"}])
def test_the_same_id_with_another_price_is_refused(db, charger, client, products, seller, changed):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    offer_id, sent = _send(charger, ticket)
    _ok(sent)
    _ok(_send(charger, ticket, offer_id=offer_id)[1])
    if "billed_to_id" in changed:
        changed = {"billed_to_id": seller.id}
    _no(_send(charger, ticket, offer_id=offer_id, **changed)[1], "already added")


def test_the_same_id_with_another_start_is_refused(db, charger, client, products):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    start = dt.date.today()
    offer_id, sent = _send(charger, ticket, kind="annual", cover_starts=str(start))
    _ok(sent)
    later = str(start + dt.timedelta(days=1))
    _no(_send(charger, ticket, offer_id=offer_id, kind="annual", cover_starts=later)[1], "already added")


@pytest.mark.parametrize("message", [{"state": "refused"}, {"status": "void"}])
def test_a_refused_or_voided_price_can_be_sent_again(db, charger, client, products, deliver, message):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    first = _accepted(charger, ticket)
    deliver(_state(first, 1, **message))
    view = _view(charger, ticket)
    assert view["may_price"] is True and view["may_ask_hours"] is False and view["paid_time"] is None
    second = _accepted(charger, ticket, price="1000.00")
    db.rollback()
    old = db.get(TicketOffer, first)
    assert (old.state, db.get(Agreement, old.agreement_id).status) == ("withdrawn", "cancelled")
    assert _row(db, ticket).authorised_at is None
    deliver(_state(second, 1, "paid", [_paid("503")], number="INV-EXAMPLE-3"))
    row = _row(db, ticket)
    assert row.authorised_at is not None and row.status == "open"


def test_the_distributor_is_billed(db, charger, client, products, seller):  # noqa: F811
    product = products()
    _has(db, client, product, bought="distributor", distributor_id=seller.id)
    ticket = _ticket(db, charger, client, product)
    _accepted(charger, ticket)
    assert [r.billed_to_id for r in _requests(db)] == [seller.id]


def _second_site(db, client, product) -> str:  # noqa: F811
    site = ClientSite(client_id=client.id, name="Made-up second site")
    db.add(site)
    db.commit()
    _has(db, client, product, site_id=site.id)
    return site.id


@pytest.mark.parametrize("accepted", [False, True])
def test_unpaid_annual_support_does_not_move_to_another_site(db, charger, client, products, accepted):  # noqa: F811
    product = products()
    _has(db, client, product)
    ticket = _ticket(db, charger, client, product)
    offer_id, sent = _send(charger, ticket, kind="annual", cover_starts=str(dt.date.today()))
    _ok(sent)
    if accepted:
        _ok(_answer(charger, ticket, offer_id))
    site_id = _second_site(db, client, product)
    _done(charger, _read(charger, ticket), "product", product_id=product, site_id=site_id)
    db.rollback()
    offer = db.get(TicketOffer, offer_id)
    assert offer.state == "withdrawn" and db.get(Agreement, offer.agreement_id).status in ("lost", "cancelled")
    assert _view(charger, ticket)["may_price"] is True and _queue_row(charger, ticket)["paid"] == "not_priced"
    second, again = _send(charger, ticket, kind="annual", cover_starts=str(dt.date.today()))
    _ok(again)
    assert db.get(TicketOffer, second).client_product_id == _row(db, ticket).client_product_id


def test_part_paid_annual_support_stays_after_a_site_correction(db, charger, client, products, deliver):  # noqa: F811
    product = products()
    _has(db, client, product)
    ticket = _ticket(db, charger, client, product)
    offer_id = _accepted(charger, ticket, kind="annual", cover_starts=str(dt.date.today()))
    deliver(_state(offer_id, 1, "partially_paid", [_payment(amount="100.00")]))
    site_id = _second_site(db, client, product)
    _done(charger, _read(charger, ticket), "product", product_id=product, site_id=site_id)
    db.rollback()
    assert db.get(TicketOffer, offer_id).state == "accepted"
    assert _view(charger, ticket)["may_price"] is False


@pytest.mark.parametrize("message", [{"state": "refused"}, {"status": "void"}])
def test_new_extra_hours_replace_refused_or_voided_ones(db, charger, client, products, deliver, message):  # noqa: F811
    ticket = _new_ticket(db, charger, client, products)
    first = _accepted(charger, ticket)
    deliver(_state(first, 1, "paid", [_paid()]))
    extra = _accepted(charger, ticket, extra=True, hours=1)
    deliver(_state(extra, 1, number="INV-EXAMPLE-2", **message))
    _accepted(charger, ticket, extra=True, hours=1)
    db.rollback()
    old = db.get(TicketOffer, extra)
    assert (old.state, db.get(Agreement, old.agreement_id).status) == ("withdrawn", "cancelled")
    assert db.get(TicketOffer, first).state == "accepted" and _row(db, ticket).authorised_at is not None
