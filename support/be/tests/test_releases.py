"""SYS-1: product versions, through the browser API. Made-up data only."""
import datetime as dt
import threading
import uuid

import pytest
from sqlalchemy import select

from app.clients.models import ProductRef, ProductSetting
from app.desk import releases
from app.desk.models import ProductRelease, SiteSystem, VersionRecord
from app.clients.models import ClientProduct
from app.service.models import AuditLog
from tests.test_clients_products import client, products  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401

MANAGER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1d1",
               permissions=["desk.ticket.read", "desk.release.manage"])
AGENT = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1d2", permissions=["desk.ticket.read"])
KEEPER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1d3", permissions=["desk.release.manage"])
OUTSIDER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1d4", permissions=["contracts.client.read"])


@pytest.fixture()
def manager(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


def _add(browser, product_id, number="8.1", release_id=None, **kw):
    body = {"id": release_id or str(uuid.uuid4()), "number": number, "released_on": "2026-06-10", "note": ""} | kw
    return browser.post(f"/api/desk/products/{product_id}/releases", json=body)


def _versions(browser, product_id) -> list[dict]:
    answer = browser.get(f"/api/desk/products/{product_id}/releases")
    assert answer.status_code == 200, answer.text
    return answer.json()["releases"]


def _save(browser, release, **kw):
    body = {key: release[key] for key in ("number", "released_on", "state", "version")}
    body |= {"note": release["note"] or "", "fault": release["fault"] or "",
             "fixed_in_id": release["fixed_in_id"] or ""} | kw
    return browser.put(f"/api/desk/releases/{release['id']}", json=body)


def _remove(browser, release):
    return browser.post(f"/api/desk/releases/{release['id']}/remove", json={"version": release["version"]})


def _numbered(browser, product_id) -> dict[str, dict]:
    return {r["number"]: r for r in _versions(browser, product_id)}


def _refused(answer, why):
    assert (answer.status_code, answer.json()["detail"]) == (422, why), answer.text


def test_the_highest_number_is_current_also_when_added_or_released_earlier(manager, products):  # noqa: F811
    product = products()
    for number, day in (("2.10", "2025-01-01"), ("2.9", "2026-06-10"), ("2.9.0.1", "2026-07-01"), ("2", "2026-08-01")):
        assert _add(manager, product, number, released_on=day).status_code == 200
    found = _versions(manager, product)
    assert [(r["number"], r["current"]) for r in found] == [("2.10", True), ("2.9.0.1", False), ("2.9", False),
                                                            ("2", False)]
    listed = manager.get("/api/desk/products").json()["products"]
    assert [(p["id"], p["current"]) for p in listed] == [(product, "2.10")]


def test_one_number_in_two_spellings_is_refused(manager, products):  # noqa: F811
    product = products()
    assert _add(manager, product, "8.1").status_code == 200
    _refused(_add(manager, product, "8.1.0"), "number is used")
    assert _add(manager, products("Other Example"), "8.1.0").status_code == 200
    other = _add(manager, product, "8.2").json()["releases"][0]
    _refused(_save(manager, other, number=" 8.1.0.0 "), "number is used")


@pytest.mark.parametrize("number", ["", "8 SP1", "v8", "1.2.3.4.5"])
def test_only_numbers_and_dots(manager, products, number):  # noqa: F811
    _refused(_add(manager, products(), number), "not a version number")


def test_a_release_is_not_dated_after_today(manager, products):  # noqa: F811
    product = products()
    tomorrow = releases.today() + dt.timedelta(days=1)
    _refused(_add(manager, product, released_on=tomorrow.isoformat()), "after today")
    assert _add(manager, product, released_on=releases.today().isoformat()).status_code == 200


def test_a_second_press_adds_once(manager, products):  # noqa: F811
    product, release_id = products(), str(uuid.uuid4())
    assert _add(manager, product, release_id=release_id).status_code == 200
    again = _add(manager, product, release_id=release_id)
    assert again.status_code == 200 and len(again.json()["releases"]) == 1
    _refused(_add(manager, product, "8.2", release_id=release_id), "already added")  # corrected after a lost answer
    _refused(_add(manager, product, release_id=release_id, note="More"), "already added")
    assert _add(manager, products("Other Example"), release_id=release_id).status_code == 404


def test_two_people_adding_the_same_number_at_once(db, app, hrflow, products):  # noqa: F811
    product = products()
    browsers = [_signed_in(app, hrflow, MANAGER), _signed_in(app, hrflow, KEEPER)]
    together, answers = threading.Barrier(2), []

    def press(browser):
        together.wait()
        answers.append(_add(browser, product, "9.0"))

    threads = [threading.Thread(target=press, args=(browser,)) for browser in browsers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(a.status_code for a in answers) == [200, 422]
    assert [a.json()["detail"] for a in answers if a.status_code == 422] == ["number is used"]
    assert len(_versions(browsers[0], product)) == 1


def test_marking_a_release(manager, products):  # noqa: F811
    product = products()
    _add(manager, product, "8.0")
    _add(manager, product, "8.1")
    found = _numbered(manager, product)
    old, new = found["8.0"], found["8.1"]
    _refused(_save(manager, old, state="known_fault", fault="  "), "fault is needed")
    _refused(_save(manager, old, state="known_fault", fault="Made-up fault", fixed_in_id=old["id"]),
             "not a release to be fixed in")
    elsewhere = _add(manager, products("Other Example"), "1.0").json()["releases"][0]
    _refused(_save(manager, old, state="known_fault", fault="Made-up fault", fixed_in_id=elsewhere["id"]),
             "not a release to be fixed in")
    assert _save(manager, old, state="known_fault", fault="Made-up fault", fixed_in_id=new["id"]).status_code == 200
    marked = _numbered(manager, product)["8.0"]
    assert (marked["state"], marked["fault"], marked["fixed_in_id"]) == ("known_fault", "Made-up fault", new["id"])
    _refused(_remove(manager, _numbered(manager, product)["8.1"]), "release is named as a fix")
    # Another state keeps no fault and no fix.
    assert _save(manager, marked, state="unsupported").status_code == 200
    now = _numbered(manager, product)["8.0"]
    assert (now["state"], now["fault"], now["fixed_in_id"]) == ("unsupported", None, None)
    assert _remove(manager, _numbered(manager, product)["8.1"]).status_code == 200


def test_the_second_of_two_saves_is_refused(db, app, hrflow, manager, products):  # noqa: F811
    product = products()
    seen = _add(manager, product).json()["releases"][0]
    assert _save(_signed_in(app, hrflow, KEEPER), seen, note="Theirs").status_code == 200
    second = _save(manager, seen, note="Mine")
    assert (second.status_code, second.json()["detail"]) == (409, "changed by someone else")
    assert _remove(manager, seen).status_code == 409
    assert _versions(manager, product)[0]["note"] == "Theirs"


def test_a_release_any_history_names_is_not_removed(db, manager, client, products):  # noqa: F811
    product = products()
    release = _add(manager, product).json()["releases"][0]
    line = ClientProduct(client_id=client.id, site_id=client.main_site, product_id=product)
    db.add(line)
    db.flush()
    system = SiteSystem(client_product_id=line.id, created_by="u-1001")
    db.add(system)
    db.flush()
    db.add(VersionRecord(system_id=system.id, kind="upgrade", release_id=release["id"],
                         happened_on=dt.date(2026, 6, 10), recorded_by="u-1001"))
    db.commit()
    _refused(_remove(manager, release), "release is used")


def test_a_subscription_product_has_no_versions(db, manager, products):  # noqa: F811
    product = products("Cloud Example")
    release = _add(manager, product).json()["releases"][0]
    db.get(ProductSetting, product).included_in_subscription = True
    db.commit()
    assert manager.get(f"/api/desk/products/{product}/releases").status_code == 404
    assert _add(manager, product, "9").status_code == 404
    assert _save(manager, release).status_code == 404
    assert manager.get("/api/desk/products").json()["products"] == []


def test_a_product_no_longer_supported_keeps_its_versions_and_takes_no_new_one(db, manager, products):  # noqa: F811
    product, never = products(), products("Never Example", supported=False)
    release = _add(manager, product).json()["releases"][0]
    _refused(_add(manager, never), "product cannot have versions")
    db.get(ProductSetting, product).is_supported = False
    db.commit()
    _refused(_add(manager, product, "9"), "product cannot have versions")
    answer = manager.get(f"/api/desk/products/{product}/releases").json()
    assert not answer["can_add"] and len(answer["releases"]) == 1
    assert _save(manager, release, state="known_fault", fault="Made-up fault").status_code == 200
    db.get(ProductRef, product).is_active = False
    db.commit()
    assert [p["id"] for p in manager.get("/api/desk/products").json()["products"]] == [product]
    assert len(_versions(manager, product)) == 1  # archived: still readable


def test_who_may_see_and_change_versions(db, app, hrflow, manager, products):  # noqa: F811
    product = products()
    release = _add(manager, product).json()["releases"][0]
    agent, outsider = _signed_in(app, hrflow, AGENT), _signed_in(app, hrflow, OUTSIDER)
    keeper = _signed_in(app, hrflow, KEEPER)
    for browser in (agent, keeper):
        assert browser.get("/api/desk/products").status_code == 200
        assert browser.get(f"/api/desk/products/{product}/releases").status_code == 200
    assert outsider.get("/api/desk/products").status_code == 403
    assert outsider.get(f"/api/desk/products/{product}/releases").status_code == 403
    for browser in (agent, outsider):
        assert _add(browser, product, "9").status_code == 403
        assert _save(browser, release).status_code == 403
        assert _remove(browser, release).status_code == 403


def test_the_texts_are_not_in_the_audit_trail(db, manager, products):  # noqa: F811
    product = products()
    release = _add(manager, product, note="Secretnote").json()["releases"][0]
    assert _save(manager, release, state="known_fault", fault="Secretfault").status_code == 200
    rows = db.scalars(select(AuditLog).where(AuditLog.entity == ProductRelease.__table__.fullname,
                                             AuditLog.entity_id == release["id"])).all()
    assert len(rows) == 2
    assert all("Secret" not in str(row.changes) for row in rows)
