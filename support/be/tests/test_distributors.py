"""CLI-5: distributors. Made-up companies and products only."""
import datetime as dt

from app.clients.models import Client, ClientContact
from tests.test_clients_editing import EDITOR, editor, second  # noqa: F401  (fixtures)
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import _add, _archive, _lines, _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import (READER, _browser, _client, _signed_in, app, db, hrflow, owner,  # noqa: F401
                                       sign_in)


def _listed(browser) -> dict[str, dict]:
    return {row["id"]: row for row in browser.get("/api/distributors").json()["distributors"]}


def _through(browser, company) -> dict:
    return browser.get(f"/api/distributors/{company.id}").json()


def test_a_company_appears_after_the_first_product_bought_through_it(editor, client, seller, products):  # noqa: F811
    assert seller.id not in _listed(editor)
    _add(editor, client, products(), bought="distributor", distributor_id=seller.id)
    assert _listed(editor)[seller.id]["clients"] == 1
    assert client.id not in _listed(editor)


def test_the_number_of_clients_counts_each_client_once(db, editor, client, seller, products):  # noqa: F811
    other = _new_client(db, "Sample Trade")
    cloud, pacs = products("Cloud Example"), products("Archive Example")
    for who, product in ((client, cloud), (client, pacs), (other, cloud)):
        _add(editor, who, product, bought="distributor", distributor_id=seller.id)
    assert _listed(editor)[seller.id]["clients"] == 2
    page = _through(editor, seller)
    assert page["clients"] == 2 and not page["also_client"]
    assert [(line["client_name"], line["product_name"], line["site"]) for line in page["lines"]] == [
        ("Example Hospital", "Archive Example", None), ("Example Hospital", "Cloud Example", None),
        ("Sample Trade", "Cloud Example", None)]


def test_one_company_is_a_client_and_a_distributor(editor, client, seller, products):  # noqa: F811
    product = products()
    _add(editor, client, product, bought="distributor", distributor_id=seller.id)
    _add(editor, seller, product, bought="direct")
    assert seller.id in _listed(editor)
    assert _through(editor, seller)["also_client"]
    assert [line["client_id"] for line in _through(editor, seller)["lines"]] == [client.id]


def test_an_archived_line_and_an_archived_client_no_longer_count(db, editor, client, seller, products):  # noqa: F811
    other = _new_client(db, "Sample Trade")
    product = products()
    for who in (client, other):
        _add(editor, who, product, bought="distributor", distributor_id=seller.id)
    _archive(editor, client, _lines(editor, client)[0])
    db.get(Client, other.id).archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert seller.id not in _listed(editor)
    assert _through(editor, seller) == {"clients": 0, "also_client": False, "lines": []}


def test_an_archived_distributor_stays_on_its_old_lines(db, editor, client, seller, products):  # noqa: F811
    _add(editor, client, products(), bought="distributor", distributor_id=seller.id)
    db.get(Client, seller.id).archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert seller.id not in _listed(editor)
    assert _lines(editor, client)[0]["distributor"] == {"id": seller.id, "name": "Example Medical Supplies",
                                                         "city": None, "archived": True}
    assert _through(editor, seller)["clients"] == 1


def test_added_with_new_distributor_it_is_listed_with_no_clients(db, editor, seller):  # noqa: F811
    db.add(ClientContact(client_id=seller.id, name="Sara Example", phone="+20 100 000 0001", is_main=True))
    db.commit()
    for _ in range(2):  # a second press changes nothing
        answer = editor.post(f"/api/distributors/{seller.id}")
        assert answer.status_code == 200 and answer.json()["id"] == seller.id
    row = _listed(editor)[seller.id]
    assert (row["clients"], row["contact_name"], row["contact_phone"]) == (0, "Sara Example", "+20 100 000 0001")


def test_an_archived_or_unknown_company_cannot_be_added(db, editor, seller):  # noqa: F811
    db.get(Client, seller.id).archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert editor.post(f"/api/distributors/{seller.id}").status_code == 409
    assert editor.post("/api/distributors/unknown").status_code == 404
    assert editor.get("/api/distributors/unknown").status_code == 404


def test_reading_needs_no_write_permission_and_adding_does(app, hrflow, seller):  # noqa: F811
    reader = _signed_in(app, hrflow, READER)
    assert reader.get("/api/distributors").status_code == 200
    assert reader.post(f"/api/distributors/{seller.id}").status_code == 403
    assert _browser(app).get("/api/distributors").status_code == 401
