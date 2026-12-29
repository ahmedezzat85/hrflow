"""SYS-2a: the systems installed at a site, through the browser API. Made-up data only."""
import datetime as dt
import threading
import uuid

import pytest
from sqlalchemy import event, select, text

from app.clients.models import Client, ClientProduct, ClientSite, ProductSetting
from app.desk import systems
from app.desk.models import ProductRelease, SiteSystem, VersionRecord
from tests.test_clients_products import client, products  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import _cover

ENGINEER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c2d1",
                permissions=["desk.ticket.read", "desk.ticket.write"])
BOTH = dict(ENGINEER, public_id="5f0c1d2e-0000-4000-8000-00000000c2d2",
            permissions=ENGINEER["permissions"] + ["contracts.client.write", "contracts.agreement.read"])
LOOKER = dict(ENGINEER, public_id="5f0c1d2e-0000-4000-8000-00000000c2d3", permissions=["desk.ticket.read"])
OUTSIDER = dict(ENGINEER, public_id="5f0c1d2e-0000-4000-8000-00000000c2d4", permissions=["contracts.client.read"])


@pytest.fixture()
def engineer(db, app, hrflow):  # noqa: F811
    yield _signed_in(app, hrflow, ENGINEER)


@pytest.fixture()
def keeper(db, app, hrflow):  # noqa: F811
    yield _signed_in(app, hrflow, BOTH)


@pytest.fixture(autouse=True)
def _clean(db, owner):  # noqa: F811
    yield
    db.rollback()
    with owner.begin() as c:
        c.execute(text("TRUNCATE desk.version_record, desk.site_system, desk.product_release CASCADE"))


def _release(db, product_id, number) -> str:
    parts = ([int(p) for p in number.split(".")] + [0, 0, 0])[:4]
    release = ProductRelease(product_id=product_id, number=number, parts=parts, released_on=dt.date(2026, 1, 1),
                             created_by="u-1001")
    db.add(release)
    db.commit()
    return release.id


def _has(db, client, product_id, installed_on=None) -> str:
    line = ClientProduct(client_id=client.id, site_id=client.main_site, product_id=product_id,
                         installed_on=installed_on)
    db.add(line)
    db.commit()
    return line.id


def _add(browser, client, product_id, release_id="", system_id=None, **kw):
    body = {"id": system_id or str(uuid.uuid4()), "product_id": product_id, "release_id": release_id,
            "installed_on": None, "name": ""} | kw
    return browser.post(f"/api/desk/sites/{client.main_site}/systems", json=body)


def _at(browser, client) -> dict:
    answer = browser.get(f"/api/desk/sites/{client.main_site}/systems")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _refused(answer, why):
    assert (answer.status_code, answer.json()["detail"]) == (422, why), answer.text


def _counts(db) -> tuple[int, int, int]:
    db.rollback()
    return tuple(len(list(db.scalars(select(model.id)))) for model in (SiteSystem, VersionRecord, ClientProduct))


def test_two_systems_of_one_product_and_what_each_is_at(db, engineer, client, products):  # noqa: F811
    product = products()
    old, new = _release(db, product, "8.0"), _release(db, product, "8.1")
    _has(db, client, product)
    assert _add(engineer, client, product, new, installed_on="2026-03-14").status_code == 200
    assert _add(engineer, client, product, old, name="  Second server ").status_code == 200
    assert _add(engineer, client, product).status_code == 200
    found = {s["name"] or s["number"] or "?": s for s in _at(engineer, client)["systems"]}
    assert (found["8.1"]["number"], found["8.1"]["behind"], found["8.1"]["last_checked"]) == ("8.1", False, None)
    assert found["8.1"]["last_change"] == {"on": "2026-03-14", "by": None}
    second = found["Second server"]
    assert (second["number"], second["behind"]) == ("8.0", True)
    assert second["last_checked"] == second["last_change"]["on"] == systems.today_at("Africa/Cairo").isoformat()
    assert (found["?"]["number"], found["?"]["behind"], found["?"]["last_change"]) == (None, None, None)
    assert (found["?"]["cover"]["result"], found["?"]["cover"]["agreement_number"]) == ("not_covered", None)
    assert _counts(db) == (3, 2, 1)


@pytest.mark.parametrize("kind", ["unsupported", "subscription", "archived"])
def test_what_cannot_be_chosen(db, keeper, client, products, kind):  # noqa: F811
    product = products(supported=kind != "unsupported", active=kind != "archived")
    if kind == "subscription":
        db.get(ProductSetting, product).included_in_subscription = True
        db.commit()
    assert _at(keeper, client)["products"] == []
    _refused(_add(keeper, client, product), "product cannot be chosen")
    assert _counts(db) == (0, 0, 0)


def test_a_release_of_another_product_is_refused(db, keeper, client, products):  # noqa: F811
    product, other = products(), products("Other Example")
    _refused(_add(keeper, client, product, _release(db, other, "1.0")), "not a version of the product")
    _refused(_add(keeper, client, product, str(uuid.uuid4())), "not a version of the product")
    assert _counts(db) == (0, 0, 0)


def test_a_product_new_to_the_client_is_added_to_it_without_cover(db, keeper, client, products):  # noqa: F811
    product = products()
    assert _add(keeper, client, product, installed_on="2026-03-14").status_code == 200
    db.rollback()
    line = db.scalars(select(ClientProduct)).one()
    assert (line.site_id, line.product_id, line.installed_on) == (client.main_site, product, dt.date(2026, 3, 14))
    assert _at(keeper, client)["systems"][0]["cover"]["result"] == "not_covered"


def test_adding_a_product_needs_the_client_permission_and_saves_nothing(db, engineer, client, products):  # noqa: F811
    product = products()
    assert _add(engineer, client, product, _release(db, product, "1.0")).status_code == 403
    assert _counts(db) == (0, 0, 0)
    assert [p["at_site"] for p in _at(engineer, client)["products"]] == [False]


def test_installed_on_fills_only_an_empty_date(db, engineer, client, products):  # noqa: F811
    empty, filled = products(), products("Other Example")
    first, second = _has(db, client, empty), _has(db, client, filled, installed_on=dt.date(2025, 5, 5))
    for product in (empty, filled):
        assert _add(engineer, client, product, installed_on="2026-03-14").status_code == 200
    db.rollback()
    assert db.get(ClientProduct, first).installed_on == dt.date(2026, 3, 14)
    assert db.get(ClientProduct, second).installed_on == dt.date(2025, 5, 5)


def test_not_after_today(db, keeper, client, products):  # noqa: F811
    tomorrow = systems.today_at("Africa/Cairo") + dt.timedelta(days=1)
    _refused(_add(keeper, client, products(), installed_on=tomorrow.isoformat()), "after today")
    assert _counts(db) == (0, 0, 0)


def test_a_second_press_adds_once(db, keeper, client, products):  # noqa: F811
    product, system_id = products(), str(uuid.uuid4())
    release = _release(db, product, "1.0")
    for _ in range(2):
        assert _add(keeper, client, product, release, system_id, name="Server").status_code == 200
    assert _counts(db) == (1, 1, 1)
    _refused(_add(keeper, client, product, release, system_id, name="Other"), "already added")
    _refused(_add(keeper, client, product, "", system_id, name="Server"), "already added")


def test_two_presses_at_once(db, app, hrflow, client, products):  # noqa: F811
    product, system_id = products(), str(uuid.uuid4())
    browsers = [_signed_in(app, hrflow, BOTH), _signed_in(app, hrflow, BOTH)]
    together, answers = threading.Barrier(2), []

    def press(browser):
        together.wait()
        answers.append(_add(browser, client, product, system_id=system_id).status_code)

    threads = [threading.Thread(target=press, args=(b,)) for b in browsers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert answers == [200, 200]
    assert _counts(db) == (1, 0, 1)


def test_name_and_no_longer_in_use(db, engineer, client, products):  # noqa: F811
    product = products()
    _has(db, client, product)
    system = _add(engineer, client, product).json()["systems"][0]
    path = f"/api/desk/systems/{system['id']}"
    renamed = engineer.put(path, json={"name": "Night shift", "version": system["version"]}).json()["systems"][0]
    assert renamed["name"] == "Night shift"
    assert engineer.put(path, json={"name": "Mine", "version": system["version"]}).status_code == 409
    gone = engineer.post(f"{path}/retire", json={"version": renamed["version"]}).json()["systems"][0]
    assert gone["no_longer_in_use_since"] == systems.today_at("Africa/Cairo").isoformat()
    _refused(engineer.put(path, json={"name": "Again", "version": gone["version"]}), "system is no longer in use")
    assert engineer.post(f"/api/desk/systems/{uuid.uuid4()}/retire", json={"version": 1}).status_code == 404


def test_permissions(db, app, hrflow, engineer, client, products):  # noqa: F811
    product = products()
    _has(db, client, product)
    system = _add(engineer, client, product).json()["systems"][0]
    looker, outsider = _signed_in(app, hrflow, LOOKER), _signed_in(app, hrflow, OUTSIDER)
    assert outsider.get(f"/api/desk/sites/{client.main_site}/systems").status_code == 403
    assert _at(looker, client)["systems"]
    assert _add(looker, client, product).status_code == 403
    assert looker.put(f"/api/desk/systems/{system['id']}", json={"name": "x", "version": 1}).status_code == 403
    assert looker.post(f"/api/desk/systems/{system['id']}/retire", json={"version": 1}).status_code == 403
    assert looker.get(f"/api/desk/sites/{uuid.uuid4()}/systems").status_code == 404


def test_twelve_systems_make_the_same_queries_as_one(db, engineer, app_engine, client, products):  # noqa: F811
    def queries() -> int:
        seen = []

        def count(*args):
            seen.append(1)

        event.listen(app_engine, "before_cursor_execute", count)
        try:
            _at(engineer, client)
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
        return len(seen)

    def add_one(i):
        product = products(f"Product {i}")
        release = _release(db, product, "1.0")
        _has(db, client, product)
        assert _add(engineer, client, product, release).status_code == 200

    add_one(0)
    one = queries()
    for i in range(1, 12):
        add_one(i)
    assert queries() == one


def test_contract_number_only_for_who_may_read_contracts(db, engineer, keeper, client, products):  # noqa: F811
    product = products()
    line = db.get(ClientProduct, _has(db, client, product))
    today = systems.today_at("Africa/Cairo")
    _cover(db, line, kind="annual", start=today - dt.timedelta(days=1), covered_from=today - dt.timedelta(days=1), status="active")
    db.commit()
    assert _add(engineer, client, product).status_code == 200
    hidden, seen = (_at(browser, client)["systems"][0]["cover"] for browser in (engineer, keeper))
    assert (hidden["result"], hidden["agreement_id"], hidden["agreement_number"]) == ("covered", None, None)
    assert seen["agreement_id"] and seen["agreement_number"].startswith("T-") and seen["covered_until"]
    assert hidden["covered_until"] == seen["covered_until"]


def test_a_joined_site_and_an_archived_client(db, engineer, client, products):  # noqa: F811
    product = products()
    old = ClientSite(id=str(uuid.uuid4()), client_id=client.id, name="Old wing")
    db.add(old)
    db.flush()
    line = ClientProduct(client_id=client.id, site_id=old.id, product_id=product)
    db.add(line)
    db.flush()
    system = SiteSystem(client_product_id=line.id, created_by="u-1001")
    db.add(system)
    old.merged_into_id, old.merged_from = client.main_site, dt.date(2026, 1, 1)
    old.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    shown = _at(engineer, client)["systems"]
    assert [s["id"] for s in shown] == [system.id]
    assert engineer.put(f"/api/desk/systems/{system.id}",
                        json={"name": "Moved", "version": shown[0]["version"]}).status_code == 200
    assert engineer.get(f"/api/desk/sites/{old.id}/systems").status_code == 404
    db.get(Client, client.id).archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    _refused(_add(engineer, client, product), "client is archived")
    _refused(engineer.post(f"/api/desk/systems/{system.id}/retire", json={"version": 2}), "client is archived")
