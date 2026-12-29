"""CLI-6: the products a client uses. Made-up clients and products only."""
import contextvars
import datetime as dt
import threading
import uuid

import pytest
from sqlalchemy import select, text

from app.clients import changing
from app.clients.models import Client, ClientProduct, ClientSite, ProductRef, ProductSetting
from app.service.models import AuditLog
from app.service.session import make_session_factory
from tests.test_clients_editing import EDITOR, editor, second  # noqa: F401  (fixtures)
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_search import (READER, _browser, _client, _signed_in, app, db, hrflow, owner,  # noqa: F401
                                       sign_in)


def _id() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def products(db, owner):  # noqa: F811
    """Makes products; they are removed afterwards, because other tests expect to know every product."""
    def make(name="RadView Example", *, supported=True, active=True) -> str:
        product = ProductRef(id=_id(), name=name, code="EX", product_type="license", is_active=active, version=1,
                             received_at=dt.datetime.now(dt.timezone.utc))
        db.add(product)
        db.flush()
        if supported:
            db.add(ProductSetting(product_id=product.id, is_supported=True))
        db.commit()
        return product.id

    yield make
    db.rollback()
    with owner.begin() as c:
        c.execute(text("TRUNCATE clients.product_ref CASCADE"))


def _new_client(db, name) -> Client:  # noqa: F811
    client = _client(db, name)
    client.main_site = _id()
    db.add(ClientSite(id=client.main_site, client_id=client.id, name="Main site"))
    db.commit()
    return client


@pytest.fixture()
def client(db) -> Client:  # noqa: F811
    return _new_client(db, "Example Hospital")


@pytest.fixture()
def seller(db) -> Client:  # noqa: F811
    return _new_client(db, "Example Medical Supplies")


def _line(client, product_id, **changed) -> dict:
    return dict(site_id=client.main_site, product_id=product_id, bought="not_set", distributor_id="",
                installed_on=None) | changed


def _add(browser, client, product_id, line_id=None, **changed):
    return browser.post(f"/api/clients/{client.id}/products",
                        json=_line(client, product_id, **changed) | {"id": line_id or _id()})


def _save(browser, client, line, **changed):
    body = {key: line[key] for key in ("site_id", "product_id", "bought", "installed_on", "version")}
    body["distributor_id"] = (line["distributor"] or {}).get("id", "")
    return browser.put(f"/api/clients/{client.id}/products/{line['id']}", json=body | changed)


def _archive(browser, client, line):
    return browser.post(f"/api/clients/{client.id}/products/{line['id']}/archive", json={"version": line["version"]})


def _lines(browser, client) -> list[dict]:
    return browser.get(f"/api/clients/{client.id}").json()["products"]


def _refused(response) -> str:
    assert response.status_code == 422, response.text
    return response.json()["detail"]


def test_two_products_of_one_client_have_different_sellers(db, editor, client, seller, products):  # noqa: F811
    other = _new_client(db, "Sample Trade")
    cloud, pacs = products("Cloud Example"), products("Archive Example")
    assert _add(editor, client, cloud, bought="distributor", distributor_id=seller.id,
                installed_on="2026-03-14").status_code == 200
    page = _add(editor, client, pacs, bought="distributor", distributor_id=other.id).json()
    assert [(p["product_name"], p["distributor"]["name"], p["installed_on"]) for p in page["products"]] == [
        ("Archive Example", "Sample Trade", None), ("Cloud Example", "Example Medical Supplies", "2026-03-14")]


def test_not_set_and_direct_stay_different(db, editor, client, products):  # noqa: F811
    _add(editor, client, products("One"))
    page = _add(editor, client, products("Two"), bought="direct").json()
    assert [(p["bought"], p["distributor"]) for p in page["products"]] == [("not_set", None), ("direct", None)]


def test_a_distributor_is_kept_only_when_bought_through_one(db, editor, client, seller, products):  # noqa: F811
    line = _add(editor, client, products(), bought="direct", distributor_id=seller.id).json()["products"][0]
    assert line["distributor"] is None
    assert _refused(_save(editor, client, line, bought="distributor", distributor_id="")) == "distributor is needed"


def test_a_client_cannot_buy_through_itself_or_an_unknown_company(db, editor, client, products):  # noqa: F811
    product = products()
    assert _refused(_add(editor, client, product, bought="distributor", distributor_id=client.id)) == "own distributor"
    assert _refused(_add(editor, client, product, bought="distributor",
                         distributor_id=_id())) == "distributor cannot be chosen"
    assert _lines(editor, client) == []


def test_the_same_product_once_at_a_site_and_again_at_another(db, editor, client, products):  # noqa: F811
    product = products()
    east = _id()
    db.add(ClientSite(id=east, client_id=client.id, name="East wing"))
    db.commit()
    assert _add(editor, client, product).status_code == 200
    assert _refused(_add(editor, client, product, bought="direct")) == "product is at this site"
    page = _add(editor, client, product, site_id=east).json()
    assert len(page["products"]) == 2
    at_east = next(p for p in page["products"] if p["site_id"] == east)
    assert _refused(_save(editor, client, at_east, site_id=client.main_site)) == "product is at this site"


def test_an_archived_line_frees_its_place_and_is_kept(db, editor, client, products):  # noqa: F811
    product = products()
    line = _add(editor, client, product).json()["products"][0]
    assert _archive(editor, client, line).json()["products"] == []
    assert _add(editor, client, product).status_code == 200
    db.rollback()
    assert len(db.scalars(select(ClientProduct).where(ClientProduct.client_id == client.id)).all()) == 2


def test_only_supported_active_products_can_be_chosen(db, editor, client, products):  # noqa: F811
    for product in (products(supported=False), products(active=False), _id()):
        assert _refused(_add(editor, client, product)) == "product cannot be chosen"


def test_a_site_of_another_client_is_refused(db, editor, client, seller, products):  # noqa: F811
    assert _refused(_add(editor, client, products(), site_id=seller.main_site)) == "unknown site"


def test_a_product_archived_in_hrflow_stays_on_old_lines(db, editor, client, products):  # noqa: F811
    product = products("Old Example")
    line = _add(editor, client, product).json()["products"][0]
    db.get(ProductRef, product).is_active = False
    db.get(ProductSetting, product).is_supported = False
    db.commit()
    line = _lines(editor, client)[0]
    assert (line["product_name"], line["product_archived"]) == ("Old Example", True)
    saved = _save(editor, client, line, bought="direct")
    assert saved.status_code == 200 and saved.json()["products"][0]["bought"] == "direct"
    second_client = _new_client(db, "Other Clinic")
    assert _refused(_add(editor, second_client, product)) == "product cannot be chosen"


def test_an_archived_distributor_stays_on_old_lines_and_cannot_be_chosen(db, editor, client, seller, products):  # noqa: F811
    line = _add(editor, client, products("One"), bought="distributor", distributor_id=seller.id).json()["products"][0]
    seller_row = db.get(Client, seller.id)
    seller_row.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    line = _lines(editor, client)[0]
    assert line["distributor"]["archived"] is True
    assert _save(editor, client, line, installed_on="2026-01-02").status_code == 200
    assert _refused(_add(editor, client, products("Two"), bought="distributor",
                         distributor_id=seller.id)) == "distributor cannot be chosen"


def test_an_old_line_of_an_archived_product_cannot_move_to_another_site(db, editor, client, products):  # noqa: F811
    product = products()
    east = _id()
    db.add(ClientSite(id=east, client_id=client.id, name="East wing"))
    db.commit()
    line = _add(editor, client, product).json()["products"][0]
    db.get(ProductRef, product).is_active = False
    db.commit()
    assert _refused(_save(editor, client, line, site_id=east)) == "product cannot be chosen"
    assert _save(editor, client, line, bought="direct").status_code == 200, "the rest of the old line can still change"


def test_a_distributor_being_archived_is_waited_for_and_then_refused(db, editor, client, seller, products, app_engine):  # noqa: F811
    product, answers = products(), []
    add = threading.Thread(target=contextvars.copy_context().run, args=(
        lambda: answers.append(_add(editor, client, product, bought="distributor", distributor_id=seller.id)),))
    with make_session_factory(app_engine)() as archiving:
        changing.set_archived(archiving, seller.id, seller.version, True)  # not committed yet
        add.start()
        add.join(2)
        assert add.is_alive(), "the line must wait for the archive"
        archiving.commit()
    add.join(20)
    assert _refused(answers[0]) == "distributor cannot be chosen"


def test_the_second_of_two_saves_is_refused_and_says_who_was_first(db, editor, second, client, products):  # noqa: F811
    line = _add(editor, client, products()).json()["products"][0]
    assert _save(second, client, line, bought="direct").status_code == 200
    late = _save(editor, client, line, installed_on="2026-02-03")
    assert late.status_code == 409 and late.json()["saved_by"] and late.json()["minutes_ago"] == 0
    assert _lines(editor, client)[0]["installed_on"] is None
    assert _archive(editor, client, line).status_code == 409


def test_the_second_press_of_add_saves_one_line(db, editor, client, products):  # noqa: F811
    product, line_id = products(), _id()
    for _ in range(2):
        assert _add(editor, client, product, line_id).status_code == 200
    assert len(_lines(editor, client)) == 1
    assert _add(editor, client, product, line_id, bought="direct").status_code == 409, "another text is no repeat"


def test_archiving_a_site_archives_its_lines_only(db, editor, client, products):  # noqa: F811
    product = products()
    east = _id()
    db.add(ClientSite(id=east, client_id=client.id, name="East wing"))
    db.commit()
    _add(editor, client, product)
    _add(editor, client, product, site_id=east)
    site = next(s for s in editor.get(f"/api/clients/{client.id}").json()["sites"] if s["id"] == east)
    page = editor.post(f"/api/clients/{client.id}/sites/{east}/archive", json={"version": site["version"]}).json()
    assert [p["site_id"] for p in page["products"]] == [client.main_site]


def test_an_archived_client_accepts_no_change(db, editor, client, products):  # noqa: F811
    line = _add(editor, client, products("One")).json()["products"][0]
    db.get(Client, client.id).archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert _add(editor, client, products("Two")).status_code == 409
    assert _save(editor, client, line, bought="direct").status_code == 409
    assert _archive(editor, client, line).status_code == 409


def test_changes_are_audited_with_old_and_new_values(db, editor, client, seller, products):  # noqa: F811
    line = _add(editor, client, products()).json()["products"][0]
    _save(editor, client, line, bought="distributor", distributor_id=seller.id)
    db.rollback()
    changes = db.scalars(select(AuditLog.changes).where(
        AuditLog.entity == "clients.client_product", AuditLog.entity_id == line["id"], AuditLog.action == "update")).one()
    assert changes["bought"] == {"old": "not_set", "new": "distributor"}
    assert changes["distributor_id"]["new"] == seller.id


def test_only_a_person_who_may_change_clients_can_change_lines(db, app, hrflow, client, products):  # noqa: F811
    product = products()
    reader = _signed_in(app, hrflow, READER)
    for browser, status in ((reader, 403), (_browser(app), 401)):
        browser.headers["Origin"] = reader.headers["Origin"]
        assert _add(browser, client, product).status_code == status
    db.rollback()
    assert db.scalars(select(ClientProduct)).all() == []
