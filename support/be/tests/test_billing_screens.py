"""BIL-3b: what the screens say about invoices and payments, the unpaid sums and noting a reversed payment. Made-up
clients, people, invoices and amounts only."""
import datetime as dt
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.clients.models import Client
from app.contracts import cover, ending
from app.service import audit
from app.contracts.models import AgreementLine, BillingRequest, Entitlement, Event, PaymentAlert
from tests.test_billing_state import _asked, _paid, _state, deliver  # noqa: F401
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, OFFICER, _ok, _why, officer  # noqa: F401
from tests.test_contracts_release import (MANAGER, TODAY, contract, manager, site_date,  # noqa: F401
                                          _do)

ASK = "contracts.billing.request"
BILLER = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000b1b1", permissions=[*OFFICER["permissions"], ASK])
LINK = "/api/billing"


@pytest.fixture(autouse=True)
def pinned(monkeypatch):
    for module in (cover, ending):
        monkeypatch.setattr(module, "today_in", lambda _zone, _at=None: TODAY)


@pytest.fixture()
def biller(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, BILLER)


def _page(browser, deal) -> dict:
    return _ok(browser.get(f"/api/agreements/{deal['id']}/page"))


def _row(browser, deal) -> dict:
    found = _ok(browser.post("/api/agreements/search", json={}))["rows"]
    return next(row for row in found if row["id"] == deal["id"])


def _billing(browser, **query) -> list[dict]:
    return _ok(browser.get(LINK, params=query))["rows"]


def _home(browser) -> dict:
    return _ok(browser.get("/api/dashboard"))


def _items(browser, kind) -> list[dict]:
    return [item for item in _home(browser)["attention"] if item["kind"] == kind]


def _money(invoice, payment, reversed=False) -> dict:
    return {"invoice": invoice, "payment": payment, "reversed": reversed}


def _sent(request_id, deliver, version=1, status="sent", payments=(), currency="EGP", number="INV-EXAMPLE-1"):  # noqa: F811
    message = _state(request_id, version, status, payments, number=number)
    message["payload"]["invoice"]["currency"] = currency
    for payment in message["payload"]["payments"]:
        payment["currency"] = currency
    deliver(message)


def test_every_state_on_the_list_the_page_and_billing(db, biller, manager, contract, deliver):  # noqa: F811
    deal = contract()
    assert _row(biller, deal)["money"] == _money("none", "unpaid")
    page = _page(biller, deal)
    assert (page["money"], page["bills"]) == (_money("none", "unpaid"), [])
    assert _home(biller)["unpaid"] is None  # nothing is known of any invoice: no number, not a zero

    request = _asked(db, deal)
    [bill] = _page(biller, deal)["bills"]
    assert (bill["money"], bill["number"], bill["total"], bill["open"]) == (_money("none", "unpaid"), None, None, None)

    deliver(_state(request, 1, "draft", number="DRAFT-1"))
    assert _row(biller, deal)["money"] == _money("draft", "unpaid")
    assert _billing(biller)[0]["open"] == "1000.00"
    assert _home(biller)["unpaid"] == []  # a draft is not owed yet

    _sent(request, deliver, 2)
    assert _row(biller, deal)["money"] == _money("sent", "unpaid")
    assert _home(biller)["unpaid"] == [{"currency": "EGP", "amount": "1000.00"}]

    first = _paid("501", amount="400.00", withheld="50.00")
    _sent(request, deliver, 3, "partially_paid", [first])
    [row] = _billing(biller)
    assert (row["invoice"], row["invoice_number"], row["payment"], row["open"], row["open_currency"]) == (
        "sent", "INV-EXAMPLE-1", "part_paid", "550.00", "EGP")
    [bill] = _page(biller, deal)["bills"]
    assert (bill["paid"], bill["withheld"], bill["open"]) == ("400.00", "50.00", "550.00")
    assert [(p["amount"], p["withheld"], p["recorded_by"], p["reversed"]) for p in bill["payments"]] == [
        ("400.00", "50.00", "Example Accountant", False)]

    _sent(request, deliver, 4, "paid", [first, _paid("502", amount="550.00")])
    assert _row(biller, deal)["money"] == _money("sent", "paid")
    [row] = _billing(biller)
    assert (row["payment"], row["open"], row["cover_started_on"]) == ("paid", "0.00", str(TODAY))
    assert _home(biller)["unpaid"] == [] and _billing(biller, show="unpaid") == []

    _sent(request, deliver, 5, "partially_paid", [first, _paid("502", amount="550.00", reversed=True)])
    assert _row(biller, deal)["money"] == _money("sent", "part_paid", True)
    assert _billing(biller)[0]["reversed"] and _billing(biller)[0]["cover_started_on"] is None

    deliver(_state(request, 6, "void"))
    assert _row(biller, deal)["money"]["invoice"] == "void"
    assert _page(biller, deal)["bills"][0]["open"] is None


def test_lines_still_to_ask_keep_the_contract_from_reading_as_paid(db, biller, contract, deliver):  # noqa: F811
    deal = contract("A", "B")
    [first, _] = [line["id"] for line in _ok(biller.get(f"/api/agreements/{deal['id']}"))["lines"]]
    request = _asked(db, deal, lines={first})
    _sent(request, deliver, 1, "paid", [_paid()])
    assert _row(biller, deal)["money"] == _money("none", "part_paid")


def test_currencies_stay_apart_and_an_invoice_number_counts_once(db, biller, contract, deliver):  # noqa: F811
    one, two, three = contract("A"), contract("B"), contract("C")
    _sent(_asked(db, one), deliver, number="INV-EXAMPLE-1")
    _sent(_asked(db, two), deliver, number="INV-EXAMPLE-1")  # one invoice, two contracts (a linked import)
    _sent(_asked(db, three), deliver, number="INV-EXAMPLE-2", currency="USD")
    assert _home(biller)["unpaid"] == [{"currency": "EGP", "amount": "1000.00"}, {"currency": "USD",
                                                                                  "amount": "1000.00"}]
    rows = _billing(biller, show="unpaid")  # the list behind the number adds up to it
    assert sorted((row["invoice_number"], row["open_currency"], row["open"]) for row in rows) == [
        ("INV-EXAMPLE-1", "EGP", "1000.00"), ("INV-EXAMPLE-2", "USD", "1000.00")]
    assert len(_billing(biller)) == 3


def test_a_distributor_owes_what_it_was_billed_also_under_a_merged_duplicate(db, biller, contract, deliver):  # noqa: F811
    distributor, duplicate = Client(name="Example Supplies"), Client(name="Example Supplies Co")
    db.add_all([distributor, duplicate])
    db.commit()
    distributor_id, duplicate_id = distributor.id, duplicate.id

    def unpaid(client_id):
        return _ok(biller.get(f"{LINK}/payers/{client_id}/unpaid"))

    deal = contract()
    request = _asked(db, deal)
    assert unpaid(distributor_id) == {"known": False, "totals": [], "rows": []}
    # Sent again to another payer: only the request names it, not the contract.
    db.get(BillingRequest, request).billed_to_id = duplicate_id
    merged = db.get(Client, duplicate_id)
    merged.moved_to_id, merged.archived_at, merged.archived_by = distributor_id, dt.datetime.now(dt.timezone.utc), "u-1001"
    db.commit()
    _sent(request, deliver)
    found = unpaid(distributor_id)
    assert (found["known"], found["totals"]) == (True, [{"currency": "EGP", "amount": "1000.00"}])
    assert [(r["number"], r["invoice_number"], r["open"]) for r in found["rows"]] == [
        (deal["number"], "INV-EXAMPLE-1", "1000.00")]
    assert unpaid(deal["client_id"])["known"] is False  # the client was not billed
    assert biller.get(f"{LINK}/payers/{uuid.uuid4()}/unpaid").status_code == 404


def test_released_not_paid_reads_what_finance_says(db, biller, manager, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    _ok(_do(manager, deal))
    assert [i["number"] for i in _items(manager, "released_unpaid")] == [deal["number"]]
    _sent(request, deliver, 1, "partially_paid", [_paid(amount="400.00")])
    assert _items(manager, "released_unpaid")
    _sent(request, deliver, 2, "paid", [_paid()])
    assert _items(manager, "released_unpaid") == []


def test_refused_and_not_asked_are_on_the_start_page_for_who_may_ask(db, biller, officer, contract, deliver):  # noqa: F811
    deal = contract()
    [item] = _items(biller, "no_invoice")
    assert (item["number"], item["lines"]) == (deal["number"], 1)
    assert _items(officer, "no_invoice") == []  # may not ask for one

    request = _asked(db, deal)
    assert _items(biller, "no_invoice") == []
    deliver(_state(request, 1, "void", state="refused"))
    [item] = _items(biller, "refused")
    assert (item["number"], item["by"], item["note"], item["on"]) == (
        deal["number"], "Example Accountant", "Made-up reason", "2027-03-01")
    assert _items(biller, "no_invoice") == [] and _items(officer, "refused") == []
    assert _row(biller, deal)["money"] == _money("none", "unpaid")


def test_a_manager_notes_a_reversed_payment_once_and_with_a_reason(db, app, hrflow, biller, manager, contract,  # noqa: F811
                                                                    deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    _sent(request, deliver, 1, "paid", [_paid()])
    _sent(request, deliver, 2, "sent", [_paid(reversed=True)])
    [item] = _items(manager, "payment_reversed")
    assert (item["number"], item["amount"], item["currency"]) == (deal["number"], "1000.00", "EGP")
    assert _items(biller, "payment_reversed") == []
    [alert] = _page(manager, deal)["bills"][0]["alerts"]
    assert alert["id"] == item["alert_id"]

    def note(browser, reason="Cheque will be replaced", version=alert["version"]):
        return browser.post(f"{LINK}/alerts/{alert['id']}/note", json={"version": version, "reason": reason})

    looker = _signed_in(app, hrflow, LOOKER)
    assert note(biller).status_code == note(looker).status_code == 403
    assert _page(looker, deal)["bills"][0]["money"]["reversed"]  # a reader sees it
    assert _why(note(manager, reason="   ")) == "reason is needed"
    assert note(manager, version=alert["version"] + 1).status_code == 409

    assert note(manager).status_code == 200
    assert note(manager).status_code == 200  # a second press
    assert _why(note(manager, reason="Another reason")) == "already noted"
    db.rollback()
    saved = db.get(PaymentAlert, alert["id"])
    assert (saved.noted_by, saved.noted_reason, saved.resolved_at) == (
        MANAGER["public_id"], "Cheque will be replaced", None)
    [event] = db.scalars(select(Event).where(Event.kind == "payment_reversal_noted"))
    assert (event.actor_id, event.manager_reason) == (MANAGER["public_id"], "Cheque will be replaced")

    assert _items(manager, "payment_reversed") == []
    page = _page(manager, deal)
    assert page["bills"][0]["alerts"] == [] and page["money"]["reversed"]  # still said until paid again
    assert any(past["kind"] == "payment_reversal_noted" and past["note"] == "Cheque will be replaced"
               for past in page["history"])


def test_paid_again_needs_no_note(db, manager, contract, deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    _sent(request, deliver, 1, "sent", [_paid(reversed=True)])
    [item] = _items(manager, "payment_reversed")
    _sent(request, deliver, 2, "paid", [_paid(reversed=True), _paid("502")])
    assert _items(manager, "payment_reversed") == []
    assert not _page(manager, deal)["money"]["reversed"]
    answer = manager.post(f"{LINK}/alerts/{item['alert_id']}/note", json={"version": item["version"] + 1,
                                                                          "reason": "Late"})
    assert _why(answer) == "paid again"
    assert manager.post(f"{LINK}/alerts/{uuid.uuid4()}/note",
                        json={"version": 1, "reason": "x"}).status_code == 404


def test_a_reversed_payment_is_still_shown_after_a_reissue(db, manager, contract, deliver):  # noqa: F811
    """A reissued invoice (BIL-5) brings only its own payments: the alert is read from its own row."""
    deal = contract()
    request = _asked(db, deal)
    _sent(request, deliver, 1, "sent", [_paid(reversed=True)])
    _sent(request, deliver, 2, number="INV-EXAMPLE-2")
    [bill] = _page(manager, deal)["bills"]
    assert (bill["number"], bill["payments"], bill["money"]["reversed"]) == ("INV-EXAMPLE-2", [], True)
    [alert] = bill["alerts"]
    assert (alert["amount"], alert["currency"], alert["reversed_on"]) == ("1000.00", "EGP", str(TODAY))
    [item] = _items(manager, "payment_reversed")
    assert (item["amount"], item["on"]) == ("1000.00", str(TODAY))
    assert manager.post(f"{LINK}/alerts/{alert['id']}/note",
                        json={"version": alert["version"], "reason": "Reissued"}).status_code == 200


def test_a_paid_period_does_not_hide_an_unpaid_one_of_the_same_product(db, biller, manager, contract,  # noqa: F811
                                                                       deliver):  # noqa: F811
    deal = contract()
    request = _asked(db, deal)
    _ok(_do(manager, deal))
    _sent(request, deliver, 1, "paid", [_paid()])
    assert _items(manager, "released_unpaid") == []
    db.rollback()

    def again(row, **changed):
        kept = {c.key: getattr(row, c.key) for c in type(row).__table__.columns
                if c.key not in ("id", "created_at", "version", "updated_at")}
        return type(row)(id=str(uuid.uuid4()), **(kept | changed))

    line = db.scalar(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"]))
    cover_ = db.scalar(select(Entitlement).where(Entitlement.agreement_line_id == line.id))
    start, end = cover_.end_date + dt.timedelta(days=1), cover_.end_date + dt.timedelta(days=200)
    later = again(line, start_date=start, end_date=end, added_later=True)
    db.add(later)
    db.flush()
    with audit.reason(db, "Made-up reason"):
        db.add(again(cover_, agreement_line_id=later.id, start_date=start, end_date=end, covered_from=start))
        db.commit()
    assert [item["number"] for item in _items(manager, "released_unpaid")] == [deal["number"]]


def test_an_older_payer_still_owes_an_invoice_a_newer_one_shares(db, biller, contract, deliver):  # noqa: F811
    one, two = contract("A"), contract("B")
    supplier = Client(name="Example Supplies")
    db.add(supplier)
    db.commit()
    supplier_id = supplier.id
    first, second = _asked(db, one), _asked(db, two)
    db.get(BillingRequest, first).billed_to_id = supplier_id
    db.commit()
    _sent(first, deliver)
    _sent(second, deliver)  # the same number, billed to the client, and the newer copy
    found = _ok(biller.get(f"{LINK}/payers/{supplier_id}/unpaid"))
    assert found["totals"] == [{"currency": "EGP", "amount": "1000.00"}]
    assert _home(biller)["unpaid"] == [{"currency": "EGP", "amount": "1000.00"}]  # still counted once
