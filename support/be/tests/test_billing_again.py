"""BIL-2b: a refused request is seen and sent again, and ending a whole contract tells Finance. Made-up data only."""
import datetime as dt

import pytest
from sqlalchemy import select

from platform_kit.messages import Envelope

from app.contracts.models import Agreement, AgreementLine, BillingRequest, BillingRequestLine, Event
from app.service.models import Outbox
from tests.test_billing_ask import ASK, BILLER, _ask, _due, _now, _requests, agreed, biller  # noqa: F401
from tests.test_billing_state import _payment, _state, deliver  # noqa: F401
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, _id, _ok, _step, _why, officer  # noqa: F401
from tests.test_contracts_end import _end
from tests.test_contracts_release import (MANAGER, TODAY, _do, contract, manager, site_date)  # noqa: F401


def _refused(deliver, request_id, version=1, reason="Made-up: the clinic pays this one") -> None:  # noqa: F811
    message = _state(request_id, version, state="refused", invoice=None,
                     refusal={"by": "Example Accountant", "at": "2027-03-01T10:00:00Z", "reason": reason})
    assert deliver(message) == "applied"


def _first(db, biller, deliver, deal) -> BillingRequest:  # noqa: F811
    _ok(_ask(biller, deal))
    request = _requests(db, deal)[-1]
    _refused(deliver, request.id)
    return request


def _see(browser, request):
    return browser.get(f"/api/billing/requests/{request.id}")


def _again(browser, request, seen, request_id=None, **changed):
    body = {"id": request_id or _id(), "version": seen["version"], "billed_to_id": seen["billed_to_id"],
            "note": None} | changed
    return browser.post(f"/api/billing/requests/{request.id}/send-again", json=body)


def _sent(db, type) -> list[dict]:  # noqa: F811
    db.rollback()
    rows = db.scalars(select(Outbox).where(Outbox.type == type).order_by(Outbox.created_at))
    found = [row.envelope("support").to_dict() for row in rows]
    for message in found:
        Envelope.from_dict(message)  # passes the contract
    return found


def _mine(db, deal, type) -> list[dict]:  # noqa: F811
    ids = {request.id for request in _requests(db, deal)}
    return [message for message in _sent(db, type) if message["record_id"] in ids]


def _lines_of(db, request_id) -> list[BillingRequestLine]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(BillingRequestLine).where(BillingRequestLine.request_id == request_id)))


def test_a_refusal_is_seen_and_listed(db, biller, agreed, client, deliver):  # noqa: F811
    deal = agreed("Product A")
    request = _first(db, biller, deliver, deal)
    seen = _ok(_see(biller, request))
    assert seen["refusal"] == {"request_id": request.id, "by": "Example Accountant", "on": "2027-03-01",
                               "reason": "Made-up: the clinic pays this one"}
    assert (seen["total"], seen["billed_to_id"], [p["id"] for p in seen["payers"]]) == (
        "1000.00", client.id, [client.id])
    due = _due(biller, deal)
    assert due["lines"] == [] and due["refused"] == [seen["refusal"]]  # offered by "Send again" only
    assert _why(_ask(biller, _now(biller, deal))) == "nothing to invoice"
    listed = _ok(biller.get("/api/billing"))
    row, = listed["rows"]
    assert (listed["total"], row["refused"], row["request_id"], row["total"], row["asked_on"]) == (
        1, True, request.id, "1000.00", None)
    history = _ok(biller.get(f"/api/agreements/{deal['id']}/page"))["history"]
    assert [(h["kind"], h["by"], h["note"]) for h in history if h["kind"] == "billing_refused"] == [
        ("billing_refused", "Example Accountant", "Made-up: the clinic pays this one")]


def test_send_again_links_the_new_request_with_the_amounts_of_now(db, biller, agreed, deliver):  # noqa: F811
    deal = agreed("Product A", "Product B")
    request = _first(db, biller, deliver, deal)
    for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])):
        line.amount = 600
    db.commit()
    seen = _ok(_see(biller, request))
    assert seen["total"] == "1200.00"
    after = _ok(_again(biller, request, seen, note="  Made-up: confirmed with the manager  "))
    assert after["lines"] == []
    db.expire_all()  # the refused request was read here before Finance answered
    old, new = _requests(db, deal)
    assert (old.state, new.state, new.replaces_id, new.kind, new.note) == (
        "refused", "open", old.id, "contract", "Made-up: confirmed with the manager")
    assert [(line.amount, line.live) for line in _lines_of(db, new.id)] == [(600, True)] * 2
    assert not any(line.live for line in _lines_of(db, old.id))
    message = _mine(db, deal, "billing.requested")[-1]
    assert (message["record_id"], message["payload"]["replaces"], message["payload"]["note"]) == (
        new.id, old.id, "Made-up: confirmed with the manager")
    row, = _ok(biller.get("/api/billing"))["rows"]
    assert (row["refused"], row["request_id"]) == (False, new.id)
    history = _ok(biller.get(f"/api/agreements/{deal['id']}/page"))["history"]
    kinds = [h["kind"] for h in history]
    assert {"billing_asked", "billing_refused", "billing_asked_again"} <= set(kinds)
    assert history[kinds.index("billing_asked_again")]["note"] == "Made-up: confirmed with the manager"
    assert history[kinds.index("billing_asked_again")]["billed_to"] is None  # the contract's payer


def test_refused_twice_is_sent_a_third_time(db, biller, agreed, deliver):  # noqa: F811
    deal = agreed("Product A")
    first = _first(db, biller, deliver, deal)
    _ok(_again(biller, first, _ok(_see(biller, first))))
    second = _requests(db, deal)[-1]
    _refused(deliver, second.id, reason="Made-up: still wrong")
    assert _due(biller, deal)["refused"][0]["request_id"] == second.id and _due(biller, deal)["lines"] == []
    assert _ok(_see(biller, first))["lines"] == []  # answered already
    row, = _ok(biller.get("/api/billing"))["rows"]
    assert (row["request_id"], row["refused"]) == (second.id, True)
    seen = _ok(_see(biller, second))
    assert seen["refusal"]["reason"] == "Made-up: still wrong"
    _ok(_again(biller, second, seen))
    assert [(r.state, r.replaces_id) for r in _requests(db, deal)] == [
        ("refused", None), ("refused", first.id), ("open", second.id)]


def test_billed_to_another_client(db, biller, agreed, client, seller, deliver):  # noqa: F811
    deal = agreed("Product A", billed_to_id=seller.id)
    request = _first(db, biller, deliver, deal)
    seen = _ok(_see(biller, request))
    assert seen["billed_to_id"] == seller.id and {p["id"] for p in seen["payers"]} == {client.id, seller.id}
    assert _why(_again(biller, request, seen, billed_to_id=_id())) == "payer cannot be chosen"
    _ok(_again(biller, request, seen, billed_to_id=client.id))
    new = _requests(db, deal)[-1]
    assert new.billed_to_id == client.id
    assert _now(biller, deal)["billed_to_id"] == seller.id  # a term of the contract: not changed from here
    assert _mine(db, deal, "billing.requested")[-1]["payload"]["payer"]["id"] == client.id  # a new payer to match
    history = _ok(biller.get(f"/api/agreements/{deal['id']}/page"))["history"]
    assert [h["billed_to"] for h in history if h["kind"] == "billing_asked_again"] == ["Example Hospital"]
    _refused(deliver, new.id)
    assert _ok(_see(biller, new))["billed_to_id"] == client.id  # the choice made last time


def test_a_second_press_makes_one_request(db, biller, agreed, deliver):  # noqa: F811
    deal = agreed("Product A")
    request = _first(db, biller, deliver, deal)
    seen, new_id = _ok(_see(biller, request)), _id()
    _ok(_again(biller, request, seen, new_id))
    _ok(_again(biller, request, seen, new_id))
    assert _again(biller, request, seen).status_code == 409  # an old screen, another request
    now = seen | {"version": _now(biller, deal)["version"]}
    assert _why(_again(biller, request, now)) == "already sent again"
    assert len(_requests(db, deal)) == 2 and len(_mine(db, deal, "billing.requested")) == 2


def test_who_may_see_and_who_may_send_again(db, app, hrflow, biller, agreed, deliver):  # noqa: F811
    deal = agreed("Product A")
    request = _first(db, biller, deliver, deal)
    looker = _signed_in(app, hrflow, LOOKER)
    seen = _ok(_see(looker, request))
    assert _again(looker, request, seen).status_code == 403
    asker = _signed_in(app, hrflow, dict(BILLER, public_id=_id(), permissions=[ASK]))  # no right to read contracts
    assert _see(asker, request).status_code == 403 and _again(asker, request, seen).status_code == 403
    assert biller.get(f"/api/billing/requests/{_id()}").status_code == 404
    assert len(_requests(db, deal)) == 1


def test_lines_added_later_are_asked_on_their_own(db, biller, agreed, products, client, deliver):  # noqa: F811
    deal = agreed("Product A")
    request = _first(db, biller, deliver, deal)
    db.get(Agreement, deal["id"]).status = "active"
    db.commit()
    added = _ok(biller.post(f"/api/agreements/{deal['id']}/lines", json={
        "version": _now(biller, deal)["version"],
        "lines": [{"id": _id(), "site_id": client.main_site, "product_id": products("Product B"), "amount": "300.00",
                   "starts_on": _ok(biller.get(f"/api/agreements/{deal['id']}/lines/suggestion",
                                               params={"product_id": products("Product Z"),
                                                       "site_id": client.main_site}))["starts_on"]}]}))
    assert [line["product_name"] for line in _due(biller, added)["lines"]] == ["Product B"]
    assert [line["product_name"] for line in _ok(_see(biller, request))["lines"]] == ["Product A"]
    assert [row["refused"] for row in _ok(biller.get("/api/billing"))["rows"]] == [True, False]


def test_terms_changed_after_a_refusal_go_in_the_one_request_sent_again(db, biller, agreed, products,  # noqa: F811
                                                                        client, deliver):  # noqa: F811
    deal = agreed("Product A")
    request = _first(db, biller, deliver, deal)
    old = db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])).one()
    old.state = "removed"  # taken off the deal after the refusal, and another product put on
    db.add(AgreementLine(agreement_id=deal["id"], client_product_id=old.client_product_id, amount=700,
                         created_by=old.created_by))
    db.commit()
    assert _due(biller, deal)["lines"] == []
    seen = _ok(_see(biller, request))
    assert seen["total"] == "700.00"
    _ok(_again(biller, request, seen))


def test_a_contract_back_to_proposed_offers_nothing(db, biller, agreed, deliver):  # noqa: F811
    deal = agreed("Product A")
    request = _first(db, biller, deliver, deal)
    assert _ok(_step(biller, _now(biller, deal), "back-to-proposed"))["status"] == "proposed"
    assert _ok(_see(biller, request))["lines"] == [] and _due(biller, deal)["refused"] == []
    assert _ok(biller.get("/api/billing"))["rows"] == []


@pytest.mark.parametrize("finance", [None, "draft", "sent"])
def test_cancelling_the_contract_tells_finance(db, biller, manager, agreed, deliver, finance):  # noqa: F811
    deal = agreed("Product A")
    _ok(_ask(biller, deal))
    request, = _requests(db, deal)
    if finance:
        deliver(_state(request.id, 1, status=finance))
    _ok(_end(manager, deal, path="cancel", reason="Made-up: not going ahead"))
    message, = _mine(db, deal, "billing.cancelled")
    asked, = _mine(db, deal, "billing.requested")
    assert message["record_id"] == asked["record_id"] == request.id
    # HRFlow keeps one version order for both types (kind "billing"): not higher would be dropped as stale.
    assert message["record_version"] > asked["record_version"]
    assert message["payload"]["reason"] == "Made-up: not going ahead"
    assert message["payload"]["cancelled_by"]["id"] == MANAGER["public_id"]
    request, = _requests(db, deal)
    assert (request.state, request.cancel_asked_by, request.cancel_reason) == (
        "open", MANAGER["public_id"], "Made-up: not going ahead")
    assert db.scalars(select(Event.kind).where(Event.agreement_id == deal["id"],
                                               Event.kind == "billing_cancel_asked")).all()


def test_ending_the_whole_running_contract_tells_finance_once(db, biller, manager, contract, deliver):  # noqa: F811
    deal = contract("Product A", "Product B")
    _ok(_do(manager, deal))
    deal = _now(biller, deal)
    _ok(_ask(biller, deal))
    request, = _requests(db, deal)
    deliver(_state(request.id, 1, payments=[_payment()], status="partially_paid"))
    _ok(_end(manager, deal, TODAY + dt.timedelta(days=60)))
    _ok(_end(manager, deal, TODAY + dt.timedelta(days=30)))  # ended further: Finance knows already
    assert len(_mine(db, deal, "billing.cancelled")) == 1


def test_ending_one_line_sends_nothing(db, biller, manager, contract, deliver):  # noqa: F811
    deal = contract("Product A", "Product B")
    _ok(_do(manager, deal))
    deal = _now(biller, deal)
    _ok(_ask(biller, deal))
    request, = _requests(db, deal)
    deliver(_state(request.id, 1))
    line = db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])).first()
    _ok(_end(manager, deal, TODAY, line_ids=[line.id]))
    assert _mine(db, deal, "billing.cancelled") == []
    assert _requests(db, deal)[0].cancel_asked_at is None


def test_ending_every_line_one_at_a_time_tells_finance(db, biller, manager, contract, deliver):  # noqa: F811
    deal = contract("Product A", "Product B")
    _ok(_do(manager, deal))
    deal = _now(biller, deal)
    _ok(_ask(biller, deal))
    request, = _requests(db, deal)
    deliver(_state(request.id, 1))
    first, second = db.scalars(select(AgreementLine.id).where(AgreementLine.agreement_id == deal["id"])).all()
    _ok(_end(manager, deal, TODAY + dt.timedelta(days=30), line_ids=[first]))
    assert _mine(db, deal, "billing.cancelled") == []
    _ok(_end(manager, deal, TODAY + dt.timedelta(days=60), line_ids=[second]))
    message, = _mine(db, deal, "billing.cancelled")
    assert message["record_id"] == request.id


def test_nothing_is_said_for_a_refused_request(db, biller, manager, agreed, deliver):  # noqa: F811
    deal = agreed("Product A")
    _first(db, biller, deliver, deal)
    _ok(_end(manager, deal, path="cancel"))
    assert _mine(db, deal, "billing.cancelled") == []
    assert _ok(biller.get("/api/billing"))["rows"] == []
