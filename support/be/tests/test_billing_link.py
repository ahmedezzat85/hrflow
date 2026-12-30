"""BIL-3d: asking Finance to link an imported contract to the invoice it has. Made-up data only."""
import datetime as dt

import pytest
from sqlalchemy import select, text

from platform_kit.messages import Envelope

from app.contracts.models import (Agreement, AgreementLine, BillingRequest, BillingRequestLine, ImportBatch,
                                  ImportRow)
from tests.test_billing_again import _mine, _refused, _sent
from tests.test_billing_ask import ASK, BILLER, _ask, _due, _requests, agreed, biller  # noqa: F401
from tests.test_billing_state import _payment, _state, deliver  # noqa: F401
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, _id, _ok, _why, officer  # noqa: F401
from tests.test_contracts_release import TODAY, _covers  # noqa: F401


@pytest.fixture()
def imported(db, owner, agreed):  # noqa: F811
    """An agreed contract whose lines an import said were invoiced in HRFlow, with these numbers. The lines have no
    price of their own, as such an import leaves them."""
    def make(*numbers, **changed):
        deal = agreed(*[f"Product {letter}" for letter in "ABC"[:len(numbers)]], **changed)
        db.rollback()
        batch = ImportBatch(id=_id(), file_sha256="0" * 64, imported_by="u-1001", rows_total=len(numbers),
                            rows_created=len(numbers), rows_skipped=0, rows_waiting=0)
        db.add(batch)
        db.flush()
        lines = db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])
                           .order_by(AgreementLine.id)).all()
        for row_number, (line, number) in enumerate(zip(lines, numbers), 2):
            place = db.execute(text("SELECT site_id, product_id FROM clients.client_product WHERE id = :id"),
                               {"id": line.client_product_id}).one()
            line.amount = None
            db.add(ImportRow(batch_id=batch.id, row_number=row_number, situation="hrflow_invoice", result="created",
                             client_product_id=line.client_product_id, site_id=place.site_id,
                             product_id=place.product_id, agreement_line_id=line.id, source_client="Example",
                             source_site="Main", payload_hash="0" * 64, settlement="hrflow_unmatched",
                             external_ref=number))
        db.commit()
        return deal

    yield make
    db.rollback()
    with owner.begin() as connection:  # batches hang on no client, so emptying the clients leaves them
        connection.execute(text("TRUNCATE contracts.import_batch CASCADE"))


def _to_link(browser, deal) -> list[dict]:
    found = [one for one in _ok(browser.get("/api/billing"))["to_link"] if one["agreement_id"] == deal["id"]]
    return sorted(found, key=lambda one: one["invoice_number"] or "")


def _link(browser, *groups, numbers=None, ids=None, version=None):
    ids = ids or [_id() for _ in groups]
    return browser.post(f"/api/billing/contracts/{groups[0]['agreement_id']}/link", json={
        "version": version or groups[0]["version"],
        "requests": [{"id": request_id, "invoice_number": number or group["invoice_number"],
                      "line_ids": group["line_ids"]}
                     for request_id, group, number in zip(ids, groups, numbers or [None] * len(groups))]})


def test_asking_sends_the_number_without_amounts(db, biller, imported):  # noqa: F811
    deal = imported("INV-EXAMPLE-1", "INV-EXAMPLE-2", "INV-EXAMPLE-1")
    one, two = _to_link(biller, deal)
    assert [(g["invoice_number"], len(g["line_ids"]), g["total"], g["refusal"]) for g in (one, two)] == [
        ("INV-EXAMPLE-1", 2, None, None), ("INV-EXAMPLE-2", 1, None, None)]
    assert _due(biller, deal)["lines"] == []  # never invoiced a second time

    ids = [_id(), _id()]
    assert _ok(_link(biller, one, two, ids=ids)) == {"asked": 2}
    assert _ok(_link(biller, one, two, ids=ids)) == {"asked": 2}  # a second press
    requests = _requests(db, deal)
    assert sorted((r.kind, r.existing_invoice_number, r.state) for r in requests) == [
        ("existing_invoice", "INV-EXAMPLE-1", "open"), ("existing_invoice", "INV-EXAMPLE-2", "open")]
    sent = _mine(db, deal, "billing.requested")
    assert len(sent) == 2
    for message in sent:
        Envelope.from_dict(message)
        assert message["payload"]["kind"] == "existing_invoice"
        assert {line["amount"] for line in message["payload"]["lines"]} == {None}
    assert _to_link(biller, deal) == []
    rows = [r for r in _ok(biller.get("/api/billing"))["rows"] if r["agreement_id"] == deal["id"]]
    assert sorted((r["link_number"], r["total"], r["invoice"]) for r in rows) == [
        ("INV-EXAMPLE-1", None, "none"), ("INV-EXAMPLE-2", None, "none")]
    # the same lines cannot be asked for twice
    seen = _ok(biller.get(f"/api/agreements/{deal['id']}"))
    assert _why(_link(biller, one | {"version": seen["version"]})) == "nothing to invoice"


def test_a_wrong_number_is_refused_and_corrected(db, biller, imported, deliver):  # noqa: F811
    deal = imported("INV-EXAMPLE-WRONG")
    group = _to_link(biller, deal)[0]
    _ok(_link(biller, group))
    first = _requests(db, deal)[0]
    _refused(deliver, first.id, reason="Made-up: no such invoice")
    again = _to_link(biller, deal)[0]
    assert (again["invoice_number"], again["refusal"]["reason"]) == ("INV-EXAMPLE-WRONG", "Made-up: no such invoice")
    assert _due(biller, deal)["refused"] == []  # not "Send again": it is asked to be linked again

    _ok(_link(biller, again, numbers=["  INV-EXAMPLE-RIGHT "]))
    second = next(r for r in _requests(db, deal) if r.state == "open")
    assert (second.existing_invoice_number, second.replaces_id) == ("INV-EXAMPLE-RIGHT", first.id)
    _refused(deliver, second.id)
    assert _to_link(biller, deal)[0]["invoice_number"] == "INV-EXAMPLE-RIGHT"


def test_the_lines_of_a_refused_request_can_be_linked(db, biller, agreed, deliver):  # noqa: F811
    deal = agreed("Product A")
    _ok(_ask(biller, deal))
    first = _requests(db, deal)[0]
    _refused(deliver, first.id, reason="Made-up: invoiced already")
    seen = _ok(biller.get(f"/api/billing/requests/{first.id}"))
    group = {"agreement_id": deal["id"], "version": seen["version"], "invoice_number": "INV-EXAMPLE-OLD",
             "line_ids": [line["line_id"] for line in seen["lines"]]}
    _ok(_link(biller, group))
    linked = next(r for r in _requests(db, deal) if r.state == "open")
    assert (linked.kind, linked.replaces_id) == ("existing_invoice", first.id)
    assert _ok(biller.get(f"/api/billing/requests/{first.id}"))["lines"] == []


def test_a_paid_invoice_starts_the_cover_from_the_day_it_was_paid(db, biller, imported, deliver):  # noqa: F811
    deal = imported("INV-EXAMPLE-1")
    _ok(_link(biller, _to_link(biller, deal)[0]))
    request = _requests(db, deal)[0]
    assert deliver(_state(request.id, 1, status="paid", payments=[_payment(amount="1000.00")])) == "applied"
    db.rollback()
    assert {(cover.status, cover.start_kind) for cover in _covers(db, deal)} == {("active", "payment")}


def test_who_may_ask_to_link(db, app, hrflow, biller, imported):  # noqa: F811
    deal = imported("INV-EXAMPLE-1")
    group = _to_link(biller, deal)[0]
    looker = _signed_in(app, hrflow, LOOKER)
    assert _to_link(looker, deal) == [group]
    assert _link(looker, group).status_code == 403
    alone = _signed_in(app, hrflow, dict(BILLER, public_id=_id(), permissions=[ASK]))
    assert _link(alone, group).status_code == 403
    assert _link(biller, group, version=group["version"] + 1).status_code == 409
    assert _link(biller, group | {"line_ids": [_id()]}).status_code == 422
    assert _link(biller, group, numbers=["x" * 51]).status_code == 422
    assert _requests(db, deal) == []


def test_an_unlinked_invoice_keeps_its_reversed_payment_in_sight(db, biller, imported, deliver):  # noqa: F811
    deal = imported("INV-EXAMPLE-1")
    _ok(_link(biller, _to_link(biller, deal)[0]))
    request = _requests(db, deal)[0]
    assert deliver(_state(request.id, 1, status="paid", payments=[_payment(amount="1000.00")])) == "applied"
    reversed_ = [_payment(amount="1000.00", reversed=True)]
    assert deliver(_state(request.id, 2, status="void", state="refused", payments=reversed_)) == "applied"
    page = _ok(biller.get(f"/api/agreements/{deal['id']}/page"))
    assert page["bills"] == [] and [a["amount"] for a in page["closed_alerts"]] == ["1000.00"]
    assert _to_link(biller, deal)[0]["invoice_number"] == "INV-EXAMPLE-1"


def test_a_contract_is_not_paid_while_lines_wait_to_be_linked(db, biller, imported, deliver):  # noqa: F811
    deal = imported("INV-EXAMPLE-1", "INV-EXAMPLE-2")
    first = _to_link(biller, deal)[0]
    _ok(_link(biller, first))
    assert deliver(_state(_requests(db, deal)[0].id, 1, status="paid", payments=[_payment()])) == "applied"
    db.rollback()
    money = _ok(biller.get(f"/api/agreements/{deal['id']}/page"))["money"]
    assert (money["invoice"], money["payment"]) != ("sent", "paid") and money["payment"] == "part_paid"


def test_the_same_request_twice_in_one_call_is_one(db, biller, imported):  # noqa: F811
    deal = imported("INV-EXAMPLE-1")
    group, request_id = _to_link(biller, deal)[0], _id()
    assert _ok(_link(biller, group, group, ids=[request_id, request_id]))
    assert [request.id for request in _requests(db, deal)] == [request_id]
