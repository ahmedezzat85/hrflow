"""CON-1d: what the new contract form reads, and what saving from it may add to a client. Made-up data only."""
import datetime as dt

import pytest

from app.clients.models import ClientProduct
from app.contracts.models import Agreement
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_clients_search import _signed_in
from tests.test_contracts_deals import (END, LOOKER, OFFICER, OWNER, START, WRITE, _count, _new, _ok, _put,
                                        _why, officer)  # noqa: F401

DEALS_ONLY = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c1d1",
                  permissions=["contracts.agreement.read", WRITE])


@pytest.fixture()
def deals_only(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, DEALS_ONLY)


def _covered(browser, client, start, end):
    return browser.get("/api/agreements/cover",
                       params={"client_id": client.id, "start_date": str(start), "end_date": str(end)})


def test_covered_products_are_those_with_cover_on_one_of_the_days(officer, client, products):  # noqa: F811
    first, second = products("A"), products("B")
    deal = _ok(_new(officer, client, first, agreed=True, start_date="2027-01-01", end_date="2027-03-31"))
    _ok(_new(officer, client, second, end_date="2027-12-31"))  # a proposed deal covers nothing
    # Covered until March against a contract from April, and against one from the last day of March.
    assert _ok(_covered(officer, client, dt.date(2027, 4, 1), dt.date(2028, 3, 31))) == {"covered": []}
    [clash] = _ok(_covered(officer, client, dt.date(2027, 3, 31), dt.date(2028, 3, 30)))["covered"]
    assert (clash["site_id"], clash["product_id"], clash["agreement_id"], clash["end_date"]) == (
        client.main_site, first, deal["id"], "2027-03-31")
    assert _why(_covered(officer, client, END, START)) == "end before start"


def test_a_product_the_client_lacks_is_added_as_it_was_bought(officer, db, client, seller, products):  # noqa: F811
    product = products()
    lines = [{"site_id": client.main_site, "product_id": product, "bought": "distributor",
              "distributor_id": seller.id}]
    _ok(_new(officer, client, lines=lines, billed_to_id=seller.id))
    db.rollback()
    [line] = db.query(ClientProduct).filter_by(client_id=client.id).all()
    assert (line.bought, line.distributor_id) == ("distributor", seller.id)


def test_a_new_product_needs_the_right_to_change_clients(deals_only, officer, db, client, products):  # noqa: F811
    product, other = products("A"), products("B")
    refused = _new(deals_only, client, product)
    assert refused.status_code == 403, refused.text
    assert _count(db, ClientProduct) == 0 and _count(db, Agreement) == 0
    deal = _ok(_new(officer, client, product))
    # What the client already has can be ticked; adding another product to the deal cannot.
    _ok(_new(deals_only, client, product))
    assert _put(deals_only, deal, client, product, other).status_code == 403
    assert _count(db, ClientProduct) == 1


def test_who_can_follow_a_deal(officer, deals_only, app, hrflow):  # noqa: F811
    answer = _ok(officer.get("/api/agreements/owners"))
    assert answer["me"] == OFFICER["public_id"]
    assert OWNER in [person["id"] for person in answer["people"]]
    looker = _signed_in(app, hrflow, LOOKER)
    assert looker.get("/api/agreements/owners").status_code == 403
    assert _covered(looker, type("C", (), {"id": "x"}), START, END).status_code == 403
