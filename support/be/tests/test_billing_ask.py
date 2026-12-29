"""BIL-1b: asking Finance for an invoice, and the Billing requests page's data. Made-up data only."""
import datetime as dt
import json
import threading
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, text

import platform_kit
from platform_kit.delivery import Delivered, Failed, Worker
from platform_kit.messages import Envelope

from app.clients.models import Client
from app.contracts import billing
from app.contracts.models import (Agreement, AgreementLine, BillingRequest, BillingRequestLine, Event, ImportBatch,
                                  ImportRow)
from app.service.models import Outbox
from app.service.session import make_session_factory
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, OFFICER, _id, _new, _ok, _step, _why, officer  # noqa: F401
from tests.test_delivery import Clock, FakeSender

ASK = "contracts.billing.request"
BILLER = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000b1b1", permissions=[*OFFICER["permissions"], ASK])


@pytest.fixture()
def biller(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, BILLER)


@pytest.fixture()
def agreed(biller, client, products):  # noqa: F811
    """An agreed contract with a line for each name, EGP 1000 in all."""
    def make(*names, **changed):
        made = [products(name) for name in names or ("Product A", "Product B", "Product C")]
        return _ok(_new(biller, client, *made, agreed=True, **changed))

    return make


def _now(browser, deal) -> dict:
    return _ok(browser.get(f"/api/agreements/{deal['id']}"))


def _due(browser, deal) -> dict:
    return _ok(browser.get(f"/api/billing/contracts/{deal['id']}"))


def _ask(browser, deal, request_id=None, version=None):
    return browser.post(f"/api/billing/contracts/{deal['id']}",
                        json={"id": request_id or _id(), "version": version or deal["version"]})


def _requests(db, deal) -> list[BillingRequest]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(BillingRequest).where(BillingRequest.agreement_id == deal["id"])
                           .order_by(BillingRequest.asked_at)))


def _messages(db, deal) -> list[dict]:  # noqa: F811
    ids = [request.id for request in _requests(db, deal)]
    rows = db.scalars(select(Outbox).where(Outbox.record_id.in_(ids)).order_by(Outbox.created_at))
    return [row.envelope("support").to_dict() for row in rows]


def test_an_agreed_contract_is_asked_for_with_its_message(db, biller, agreed, client):  # noqa: F811
    payer = db.get(Client, client.id)
    payer.name_ar, payer.legal_name, payer.tax_number = "مستشفى تجريبي", "Example Hospital LLC", "000-000-000"
    payer.address, payer.city = "1 Example Street", "Example City"
    db.commit()
    deal = agreed()
    due = _due(biller, deal)
    assert (due["total"], due["currency"], due["billed_to_name"]) == ("1000.00", "EGP", "Example Hospital")
    assert sorted(line["amount"] for line in due["lines"]) == ["333.33", "333.33", "333.34"]

    assert _ok(_ask(biller, deal))["lines"] == []
    request, = _requests(db, deal)
    assert (request.kind, request.state, request.currency, request.billed_to_id) == (
        "contract", "open", "EGP", client.id)
    lines = list(db.scalars(select(BillingRequestLine).where(BillingRequestLine.request_id == request.id)))
    assert sum(line.amount for line in lines) == Decimal("1000.00") and all(line.live for line in lines)
    message, = _messages(db, deal)
    envelope = Envelope.from_dict(message)  # passes the contract
    assert (envelope.type, envelope.record_id, envelope.record_version) == ("billing.requested", request.id, 1)
    sent = envelope.payload
    assert sent["payer"] == {"id": client.id, "merged_ids": [], "name": "Example Hospital",
                             "name_ar": "مستشفى تجريبي", "legal_name": "Example Hospital LLC",
                             "tax_number": "000-000-000", "address": "1 Example Street", "city": "Example City"}
    assert sorted(line["description"] for line in sent["lines"])[0] == \
        "Product A support, Example Hospital, Main site, 1 Jan 2027 to 31 Dec 2027"
    assert sent["asked_by"]["id"] == BILLER["public_id"] and sent["agreement_number"] == deal["number"]
    assert (sent["replaces"], sent["existing_invoice_number"], sent["note"]) == (None, None, None)
    assert db.scalars(select(Event.kind).where(Event.agreement_id == deal["id"], Event.kind == "billing_asked")).all()
    assert _now(biller, deal)["version"] == deal["version"] + 1


def test_a_double_press_makes_one_request(db, biller, agreed):  # noqa: F811
    deal, request_id = agreed("Product A"), _id()
    _ok(_ask(biller, deal, request_id))
    _ok(_ask(biller, deal, request_id))  # the same window, pressed again
    assert len(_requests(db, deal)) == 1 and len(_messages(db, deal)) == 1
    assert _ask(biller, deal).status_code == 409  # an old screen, another request
    assert _why(_ask(biller, _now(biller, deal))) == "nothing to invoice"
    assert len(_requests(db, deal)) == 1


def test_two_people_asking_at_once_make_one_request(db, app, hrflow, biller, agreed, monkeypatch):  # noqa: F811
    deal = agreed("Product A")
    other = _signed_in(app, hrflow, dict(BILLER, public_id="5f0c1d2e-0000-4000-8000-00000000b1b2"))
    inside, go = threading.Event(), threading.Event()
    real = billing._lines

    def slow(*args):
        found = real(*args)
        if not inside.is_set():  # only the first to get here is held
            inside.set()
            go.wait(10)
        return found

    monkeypatch.setattr(billing, "_lines", slow)
    answers = {}

    def press(name, browser):
        answers[name] = _ask(browser, deal).status_code

    first = threading.Thread(target=press, args=("first", biller))
    first.start()
    assert inside.wait(10)
    second = threading.Thread(target=press, args=("second", other))
    second.start()
    second.join(0.5)  # it waits for the client's lock
    go.set()
    first.join(20)
    second.join(20)
    assert answers == {"first": 200, "second": 409}
    assert len(_requests(db, deal)) == 1 and len(_messages(db, deal)) == 1


def test_only_an_agreed_or_active_contract(db, biller, client, products):  # noqa: F811
    product = products("Product A")
    deal = _ok(_new(biller, client, product))
    assert _due(biller, deal)["lines"] == [] and _why(_ask(biller, deal)) == "wrong status"
    lost = _ok(_step(biller, deal, "lost", reason="Made-up reason"))
    assert _due(biller, lost)["lines"] == [] and _why(_ask(biller, lost)) == "wrong status"
    other = _ok(_new(biller, client, products("Product B"), agreed=True))
    row = db.get(Agreement, other["id"])
    row.status, row.closed_reason, row.closed_by = "cancelled", "Made-up reason", "u-1001"
    row.closed_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    cancelled = _now(biller, other)
    assert _due(biller, cancelled)["lines"] == [] and _why(_ask(biller, cancelled)) == "wrong status"
    assert _ok(biller.get("/api/billing"))["rows"] == []
    third = _ok(_new(biller, client, products("Product C"), agreed=True))
    db.get(Agreement, third["id"]).status = "active"
    db.commit()
    third = _now(biller, third)
    _ok(_ask(biller, third))


def test_lines_added_later_get_their_own_request(db, biller, agreed, products, client):  # noqa: F811
    deal = agreed("Product A")
    _ok(_ask(biller, deal))
    held = db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])).one()
    more = db.get(Agreement, deal["id"])
    more.status = "active"
    db.commit()
    added = _ok(biller.post(f"/api/agreements/{deal['id']}/lines", json={
        "version": _now(biller, deal)["version"],
        "lines": [{"id": _id(), "site_id": client.main_site, "product_id": products("Product B"), "amount": "300.00",
                   "starts_on": _ok(biller.get(f"/api/agreements/{deal['id']}/lines/suggestion",
                                               params={"product_id": products("Product Z"),
                                                       "site_id": client.main_site}))["starts_on"]}]}))
    due = _due(biller, added)
    assert [line["product_name"] for line in due["lines"]] == ["Product B"] and due["total"] == "300.00"
    _ok(_ask(biller, added))
    first, second = _requests(db, added)
    assert (first.kind, second.kind) == ("contract", "added_lines")
    lines = db.scalars(select(BillingRequestLine.agreement_line_id)
                       .where(BillingRequestLine.request_id == second.id)).all()
    assert held.id not in lines and len(lines) == 1
    assert [m["payload"]["kind"] for m in _messages(db, added)] == ["contract", "added_lines"]


def test_a_contract_with_a_request_out_stays_agreed(db, biller, agreed):  # noqa: F811
    deal = agreed("Product A")
    _ok(_ask(biller, deal))
    assert _why(_step(biller, _now(biller, deal), "back-to-proposed")) == "invoice asked"
    request, = _requests(db, deal)
    request.state, request.closed_at = "refused", dt.datetime.now(dt.timezone.utc)
    for line in db.scalars(select(BillingRequestLine).where(BillingRequestLine.request_id == request.id)):
        line.live = False
    db.commit()
    assert _due(biller, deal)["lines"] == []  # sent again from the refusal (BIL-2b), not asked anew
    assert _ok(_step(biller, _now(biller, deal), "back-to-proposed"))["status"] == "proposed"


@pytest.mark.parametrize("situation,settlement,offered", [
    ("not_invoiced", None, True), ("grace", None, False), ("hrflow_invoice", "hrflow_unmatched", False),
    ("paid_outside", "outside", False), ("part_paid", "outside", False),
])
def test_imported_lines(db, owner, biller, agreed, situation, settlement, offered):  # noqa: F811
    deal = agreed("Product A")
    line = db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])).one()
    batch = ImportBatch(id=_id(), file_sha256="0" * 64, imported_by="u-1001", rows_total=1, rows_created=1,
                        rows_skipped=0, rows_waiting=0)
    db.add(batch)
    db.flush()
    place = db.execute(text("SELECT site_id, product_id FROM clients.client_product WHERE id = :id"),
                       {"id": line.client_product_id}).one()
    money = {"external_ref": "T-1", "currency": "EGP", "amount": Decimal(1000), "amount_paid": Decimal(1000),
             "paid_on": dt.date(2026, 12, 1)} if settlement == "outside" else {}
    db.add(ImportRow(batch_id=batch.id, row_number=2, situation=situation, result="created",
                     client_product_id=line.client_product_id, site_id=place.site_id, product_id=place.product_id,
                     agreement_line_id=line.id, source_client="Example", source_site="Main", payload_hash="0" * 64,
                     settlement=settlement, **money))
    db.commit()
    try:
        assert bool(_due(biller, deal)["lines"]) is offered
        assert bool(_ok(biller.get("/api/billing"))["rows"]) is offered
        if not offered:
            assert _why(_ask(biller, deal)) == "nothing to invoice"
    finally:
        db.rollback()
        with owner.begin() as connection:  # batches hang on no client, so emptying the clients leaves them
            connection.execute(text("TRUNCATE contracts.import_batch CASCADE"))


def test_who_may_see_and_who_may_ask(db, app, hrflow, staff, biller, agreed):  # noqa: F811
    deal = agreed("Product A")
    looker = _signed_in(app, hrflow, LOOKER)
    assert _due(looker, deal)["total"] == "1000.00" and _ok(looker.get("/api/billing"))["total"] == 1
    assert _ask(looker, deal).status_code == 403
    asker = _signed_in(app, hrflow, dict(BILLER, public_id=_id(), permissions=[ASK]))  # no right to read contracts
    assert _ask(asker, deal).status_code == 403
    assert asker.get("/api/billing").status_code == 403
    assert not _requests(db, deal)
    assert biller.post(f"/api/billing/contracts/{_id()}", json={"id": _id(), "version": 1}).status_code == 404


def test_the_page_lists_what_to_ask_and_what_waits(db, biller, agreed, client, seller):  # noqa: F811
    first = agreed("Product A")
    second = agreed("Product B", billed_to_id=seller.id, total="500.00", currency="USD")
    _ok(_ask(biller, first))
    listed = _ok(biller.get("/api/billing"))
    assert listed["total"] == 2
    to_ask, waiting = listed["rows"]
    assert (to_ask["agreement_id"], to_ask["request_id"], to_ask["billed_to_name"], to_ask["total"],
            to_ask["currency"]) == (second["id"], None, "Example Medical Supplies", "500.00", "USD")
    assert (waiting["agreement_id"], waiting["billed_to_id"], waiting["total"]) == (first["id"], client.id, "1000.00")
    assert waiting["request_id"] and waiting["asked_on"]


def test_it_is_saved_while_hrflow_is_down_and_delivered_later(db, biller, agreed, app_engine):  # noqa: F811
    deal = agreed("Product A")
    db.execute(text("UPDATE service.outbox SET state = 'delivered', delivered_at = now() WHERE state = 'pending'"))
    db.commit()
    _ok(_ask(biller, deal))
    clock, sender = Clock(), FakeSender(Failed("unreachable"), Delivered())
    worker = Worker(make_session_factory(app_engine), Outbox, "support", sender, clock=clock)
    assert worker.run_once().failed == 1
    assert len(_requests(db, deal)) == 1
    clock.advance(hours=1)
    assert worker.run_once().delivered == 1


def test_a_failure_leaves_no_request_and_no_message(db, biller, agreed, monkeypatch):  # noqa: F811
    deal = agreed("Product A")

    def broken(*args, **kwargs):
        raise RuntimeError("made-up failure")

    monkeypatch.setattr(billing.messages, "send", broken)
    with pytest.raises(RuntimeError):
        _ask(biller, deal)
    assert not _requests(db, deal) and _now(biller, deal)["version"] == deal["version"]


def test_a_moved_duplicate_is_named_with_the_payer(db, biller, agreed, client, seller):  # noqa: F811
    deal = agreed("Product A")
    old = db.get(Client, seller.id)
    old.moved_to_id, old.archived_at = client.id, dt.datetime.now(dt.timezone.utc)
    db.commit()
    _ok(_ask(biller, deal))
    assert _messages(db, deal)[0]["payload"]["payer"]["merged_ids"] == [seller.id]


def test_one_request_takes_what_the_message_holds_and_the_rest_goes_later(db, biller, agreed, monkeypatch):  # noqa: F811
    contract = json.loads((Path(platform_kit.__file__).parent / "contracts" / "billing.requested.v1.json")
                          .read_text(encoding="utf-8"))
    assert billing.MOST_ASKED == contract["properties"]["lines"]["maxItems"]
    monkeypatch.setattr(billing, "MOST_ASKED", 2)
    deal = agreed()
    due = _due(biller, deal)
    assert (len(due["lines"]), due["later"]) == (2, 1)
    assert Decimal(due["total"]) == sum(Decimal(line["amount"]) for line in due["lines"])
    left = _ok(_ask(biller, deal))
    assert (len(left["lines"]), left["later"]) == (1, 0)
    assert _ok(_ask(biller, deal, version=left["version"]))["lines"] == []
    assert [len(m["payload"]["lines"]) for m in _messages(db, deal)] == [2, 1]


def test_neither_group_of_the_page_hides_the_other(biller, agreed, monkeypatch):  # noqa: F811
    monkeypatch.setattr(billing, "MOST_SHOWN", 1)
    _ok(_ask(biller, agreed("Product A")))
    agreed("Product B")
    agreed("Product C")
    listed = _ok(biller.get("/api/billing"))
    assert listed["total"] == 3
    assert [bool(row["request_id"]) for row in listed["rows"]] == [False, True]
