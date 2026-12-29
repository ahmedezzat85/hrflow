"""SYS-3: a system's version history, through the browser API. Made-up data only."""
import datetime as dt
import threading
import uuid

from sqlalchemy import event, select

from app.clients.models import Client, ClientProduct, ClientSite
from app.desk import systems
from app.desk.models import ProductRelease, SiteSystem, VersionRecord
from tests.test_clients_products import client, products  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_systems import (BOTH, ENGINEER, LOOKER, _add, _at, _clean, _refused, _release,  # noqa: F401
                                engineer, keeper)


def _day(back: int) -> str:
    return (systems.today_at("Africa/Cairo") - dt.timedelta(days=back)).isoformat()


def _system(db, browser, client, product, release="", installed_on=None) -> str:  # noqa: F811
    answer = _add(browser, client, product, release, installed_on=installed_on)
    assert answer.status_code == 200, answer.text
    return answer.json()["systems"][0]["id"]


def _record(browser, system, kind="upgrade", release="", back=0, note="", record_id=None, corrects=""):
    body = {"id": record_id or str(uuid.uuid4()), "kind": kind, "release_id": release, "note": note,
            "happened_on": None if kind == "correction" else _day(back), "corrects_id": corrects}
    return browser.post(f"/api/desk/systems/{system}/records", json=body)


def _history(browser, system) -> dict:
    answer = browser.get(f"/api/desk/systems/{system}/history")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _entries(browser, system) -> list[tuple]:
    return [(e["kind"], e["from_number"], e["number"], e["corrected"]) for e in _history(browser, system)["entries"]]


def _made(db, keeper, client, products, *numbers):  # noqa: F811
    product = products()
    releases = {n: _release(db, product, n) for n in numbers}
    system = _system(db, keeper, client, product, releases[numbers[0]], installed_on=_day(30))
    return system, releases


def test_upgrade_downgrade_and_a_past_record_between_them(db, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "7.5", "8.0", "8.1")
    assert _record(keeper, system, release=r["8.1"], back=10).status_code == 200
    assert _record(keeper, system, "downgrade", r["7.5"], back=5).status_code == 200
    assert _history(keeper, system)["number"] == "7.5"
    assert _record(keeper, system, release=r["8.0"], back=20).status_code == 200
    assert _entries(keeper, system) == [
        ("downgrade", "8.1", "7.5", False), ("upgrade", "8.0", "8.1", False), ("upgrade", "7.5", "8.0", False),
        ("first_installation", None, "7.5", False)]
    found = _history(keeper, system)
    assert (found["number"], found["behind"], found["current_number"]) == ("7.5", True, "8.1")


def test_an_upgrade_goes_up_and_a_downgrade_down(db, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "8.0", "7.5", "8.1")
    _refused(_record(keeper, system, release=r["7.5"]), "upgrade is not higher")
    _refused(_record(keeper, system, release=r["8.0"]), "upgrade is not higher")
    _refused(_record(keeper, system, "downgrade", r["8.1"]), "downgrade is not lower")
    # On its date: before anything was recorded there is nothing to compare with.
    assert _record(keeper, system, "downgrade", r["8.1"], back=40).status_code == 200
    assert _history(keeper, system)["number"] == "8.0"


def test_a_correction_of_the_newest_and_of_an_older_record(db, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "7.0", "7.5", "8.0", "8.1")
    assert _record(keeper, system, release=r["8.1"]).status_code == 200
    newest = _history(keeper, system)["entries"][0]
    assert _record(keeper, system, "correction", r["8.0"], corrects=newest["id"], note="Wrong").status_code == 200
    assert _history(keeper, system)["number"] == "8.0"
    oldest = _history(keeper, system)["entries"][-1]
    assert _record(keeper, system, "correction", r["7.0"], corrects=oldest["id"], note="Wrong").status_code == 200
    found = _history(keeper, system)
    assert (found["number"], [e["on"] for e in found["entries"]]) == ("8.0", [_day(0), _day(0), _day(30), _day(30)])
    assert _entries(keeper, system) == [
        ("correction", "8.1", "8.0", False), ("upgrade", None, "8.1", True),
        ("correction", "7.0", "7.0", False), ("first_installation", None, "7.0", True)]
    # A correction can be corrected; what was corrected already cannot.
    fix = found["entries"][0]
    _refused(_record(keeper, system, "correction", r["7.5"], corrects=newest["id"], note="Again"),
             "not an entry to correct")
    assert _record(keeper, system, "correction", r["7.5"], corrects=fix["id"], note="Again").status_code == 200
    assert _history(keeper, system)["number"] == "7.5"


def test_a_correction_keeps_the_place_of_what_it_replaces(db, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "7.0", "7.5", "8.0")
    first = _history(keeper, system)["entries"][0]["id"]
    assert _record(keeper, system, release=r["8.0"], back=30).status_code == 200  # the same day, later
    assert _record(keeper, system, "correction", r["7.5"], corrects=first, note="Wrong").status_code == 200
    assert _history(keeper, system)["number"] == "8.0"


def test_dates_notes_and_settings(db, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "8.0", "8.1")
    _refused(_record(keeper, system, release=r["8.1"], back=-1), "after today")
    for kind, release in (("found_on_inspection", r["8.1"]), ("settings_change", "")):
        _refused(_record(keeper, system, kind, release, note="  "), "note is needed")
    _refused(_record(keeper, system, release=str(uuid.uuid4())), "not a version of the product")
    assert _record(keeper, system, "settings_change", r["8.1"], note="Made-up setting").status_code == 200
    found = _history(keeper, system)
    assert (found["number"], found["entries"][0]["number"], found["entries"][0]["of_settings"]) == ("8.0", None, True)
    assert _record(keeper, system, "correction", corrects=found["entries"][0]["id"], note="Better").status_code == 200
    assert _history(keeper, system)["number"] == "8.0"
    assert _record(keeper, system, "found_on_inspection", r["8.1"], note="Seen").status_code == 200
    card = _at(keeper, client)["systems"][0]
    assert (card["number"], card["last_checked"], card["last_change"]["on"]) == ("8.1", _day(0), _day(0))


def test_a_second_press_records_once_and_nothing_is_edited(db, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "8.0", "8.1")
    record_id = str(uuid.uuid4())
    for _ in range(2):
        assert _record(keeper, system, release=r["8.1"], record_id=record_id).status_code == 200
    assert len(_history(keeper, system)["entries"]) == 2
    _refused(_record(keeper, system, release=r["8.1"], record_id=record_id, note="Other"), "already added")
    for method in ("put", "delete"):
        assert getattr(keeper, method)(f"/api/desk/systems/{system}/records").status_code == 405
    db.rollback()
    assert len(list(db.scalars(select(VersionRecord.id)))) == 2


def test_two_people_recording_at_once(db, app, hrflow, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "8.0", "8.1")
    browsers = [_signed_in(app, hrflow, BOTH), _signed_in(app, hrflow, BOTH)]
    together, answers = threading.Barrier(2), []

    def press(browser):
        together.wait()
        answers.append(_record(browser, system, release=r["8.1"]).status_code)

    threads = [threading.Thread(target=press, args=(b,)) for b in browsers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [200, 422]  # the second sees the first: 8.1 is not higher than 8.1


def test_permissions_and_a_system_out_of_use(db, app, hrflow, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "8.0", "8.1")
    looker = _signed_in(app, hrflow, LOOKER)
    assert _history(looker, system)["number"] == "8.0"
    assert _record(looker, system, release=r["8.1"]).status_code == 403
    assert looker.get(f"/api/desk/systems/{uuid.uuid4()}/history").status_code == 404
    assert keeper.post(f"/api/desk/systems/{system}/retire", json={"version": 1}).status_code == 200
    _refused(_record(keeper, system, release=r["8.1"]), "system is no longer in use")


def test_the_release_screen_counts_sites(db, keeper, client, products):  # noqa: F811
    product = products()
    old, new = _release(db, product, "8.0"), _release(db, product, "8.1")
    for release in (old, old, new, ""):
        assert _add(keeper, client, product, release).status_code == 200
    reader = keeper.get(f"/api/desk/products/{product}/releases").json()
    assert (reader["installed_sites"], reader["behind_sites"], reader["unrecorded_sites"]) == (1, 1, 1)
    assert {r["number"]: r["sites"] for r in reader["releases"]} == {"8.1": 1, "8.0": 1}


def test_a_known_fault_says_its_sentence(db, keeper, client, products):  # noqa: F811
    system, r = _made(db, keeper, client, products, "8.0", "8.1")
    release = db.get(ProductRelease, r["8.0"])
    release.state, release.fault, release.fixed_in_id = "known_fault", "Made-up fault", r["8.1"]
    db.commit()
    found = _history(keeper, system)
    assert (found["release_state"], found["fault"], found["fixed_in"]) == ("known_fault", "Made-up fault", "8.1")
    assert _at(keeper, client)["systems"][0]["fault"] == "Made-up fault"


def test_counts_over_several_sites(db, engineer, app_engine, client, products):  # noqa: F811
    """A joined site counts as the one it was joined into; a system out of use and an archived client count nowhere."""
    product = products()
    old, new = _release(db, product, "8.0"), _release(db, product, "8.1")
    now = dt.datetime.now(dt.timezone.utc)

    def put(site_id, release, client_id=client.id, **kw):
        line = db.scalar(select(ClientProduct).where(ClientProduct.site_id == site_id))
        if line is None:
            line = ClientProduct(client_id=client_id, site_id=site_id, product_id=product)
            db.add(line)
            db.flush()
        system = SiteSystem(client_product_id=line.id, created_by="u-1001", **kw)
        db.add(system)
        db.flush()
        if release:
            db.add(VersionRecord(system_id=system.id, release_id=release, kind="found_on_inspection",
                                 happened_on=dt.date(2026, 1, 1), recorded_by="u-1001"))
        db.commit()

    def site(client_id=client.id, **kw) -> str:
        row = ClientSite(id=str(uuid.uuid4()), client_id=client_id, name=f"Site {uuid.uuid4().hex[:6]}", **kw)
        db.add(row)
        db.commit()
        return row.id

    def counted() -> tuple:
        seen = []

        def count(*args):
            seen.append(1)

        event.listen(app_engine, "before_cursor_execute", count)
        try:
            found = engineer.get(f"/api/desk/products/{product}/releases").json()
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
        return (found["installed_sites"], found["recorded_sites"], found["behind_sites"],
                found["unrecorded_sites"], {r["number"]: r["sites"] for r in found["releases"]}), len(seen)

    put(client.main_site, old)
    put(client.main_site, new)
    put(client.main_site, "")
    first, queries = counted()
    assert first == (1, 1, 1, 1, {"8.1": 1, "8.0": 1})

    put(site(), new)
    put(site(), old, no_longer_in_use_since=dt.date(2026, 2, 1))
    put(site(merged_into_id=client.main_site, merged_from=dt.date(2026, 1, 1), archived_at=now), old)
    gone = Client(name="Gone Example", archived_at=now)
    db.add(gone)
    db.commit()
    put(site(gone.id), old, client_id=gone.id)
    later, more = counted()
    assert later == (2, 2, 1, 1, {"8.1": 2, "8.0": 1})
    assert more == queries
