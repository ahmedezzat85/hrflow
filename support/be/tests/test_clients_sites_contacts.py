"""CLI-2: adding, changing and archiving sites and contacts, and the main contact. Made-up clients, people and numbers only."""
import io
import json
import threading
import uuid

import pytest
from sqlalchemy import event, select

from platform_kit.logs import configure_logging

from app.clients.models import Client, ClientContact, ClientSite
from app.service.models import AuditLog
from tests.test_clients_editing import EDITOR, editor, second  # noqa: F401  (fixtures)
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_search import (NOW, READER, _browser, _client, _signed_in, app, db, hrflow, owner,  # noqa: F401
                                       sign_in)

SITE = dict(name="Canal branch", city="Ismailia", address="18 Example Road", time_zone="Africa/Cairo", note="Side door Qwz")
CONTACT = dict(name="Aya Example", phone="+20 100 000 0001", job_title="Technician", email="aya@example.test", site_id="")


def _id() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def client(db) -> Client:  # noqa: F811
    client = _client(db, "Example Hospital")
    db.add(ClientSite(client_id=client.id, name="Main site"))
    db.commit()
    return client


def _add(browser, client, what, **fields):
    fields = (SITE if what == "sites" else CONTACT) | {"id": _id()} | fields
    return browser.post(f"/api/clients/{client.id}/{what}", json=fields)


def _save(browser, client, what, record, **changed):
    return browser.put(f"/api/clients/{client.id}/{what}/{record['id']}",
                       json=(SITE if what == "sites" else CONTACT) | {"version": record["version"]} | changed)


def _do(browser, client, what, record, action, **body):
    return browser.post(f"/api/clients/{client.id}/{what}/{record['id']}/{action}", json={"version": record["version"]} | body)


def _named(page, what, name) -> dict:
    return next(r for r in page.json()[what] if r["name"] == name)


def _audit(db, model, action="update") -> list[dict]:  # noqa: F811
    db.rollback()  # reads what the requests saved
    return list(db.scalars(select(AuditLog.changes).where(AuditLog.entity == model.__table__.fullname,
                                                          AuditLog.action == action).order_by(AuditLog.id.desc())))


def _mains(db, client) -> list[str]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(ClientContact.name).where(ClientContact.client_id == client.id, ClientContact.is_main,
                                                            ClientContact.archived_at.is_(None))))


def _at_once(app_engine, *asks) -> list[int]:
    """Sends the requests together: each waits until all are about to lock the client's row."""
    ready, met, answers = threading.Barrier(len(asks), timeout=10), threading.local(), []

    @event.listens_for(app_engine, "before_cursor_execute")
    def wait(conn, cursor, statement, parameters, context, executemany):
        if "FOR NO KEY UPDATE" in statement and "clients.client " in statement and not getattr(met, "done", False):
            met.done = True
            ready.wait()

    people = [threading.Thread(target=lambda ask=ask: answers.append(ask().status_code)) for ask in asks]
    try:
        for p in people:
            p.start()
        for p in people:
            p.join(20)
    finally:
        event.remove(app_engine, "before_cursor_execute", wait)
    assert not ready.broken and len(answers) == len(asks)
    return sorted(answers)


# ---- sites ---------------------------------------------------------------------------------------------------------

def test_a_second_site_is_added_changed_and_audited(db, client, editor):  # noqa: F811
    page = _add(editor, client, "sites", name="  Canal branch ", city=" ")
    assert page.status_code == 200 and [s["name"] for s in page.json()["sites"]] == ["Canal branch", "Main site"]
    site = _named(page, "sites", "Canal branch")
    assert (site["city"], site["time_zone"], site["note"], site["version"]) == (None, "Africa/Cairo", SITE["note"], 1)
    page = _save(editor, client, "sites", site, name="Riyadh branch", time_zone="Asia/Riyadh", note="Other text Qwz")
    assert page.json() == editor.get(f"/api/clients/{client.id}").json()
    assert _named(page, "sites", "Riyadh branch")["version"] == 2
    changes = _audit(db, ClientSite)[0]
    assert changes["name"] == {"old": "Canal branch", "new": "Riyadh branch"}
    assert changes["time_zone"] == {"old": "Africa/Cairo", "new": "Asia/Riyadh"}
    assert "Qwz" not in json.dumps(changes), "the text of a note is not in the audit log"


def test_the_time_zone_is_one_of_the_list(client, editor):  # noqa: F811
    zones = {z["id"]: z["offset_minutes"] for z in editor.get("/api/time-zones").json()}
    assert zones["Asia/Riyadh"] == 180 and zones["Africa/Cairo"] in (120, 180) and zones["Asia/Kolkata"] == 330
    assert "UTC" not in zones and not any(z.startswith("Etc/") for z in zones)
    for wrong in ("Cairo", "Etc/GMT+2", "../etc/passwd", " ", "Africa/cairo"):
        r = _add(editor, client, "sites", time_zone=wrong)
        assert (r.status_code, r.json()["detail"]) == (422, "unknown time zone"), wrong


def test_a_zone_saved_before_stays_allowed(db, client, editor):  # noqa: F811
    db.add(ClientSite(client_id=client.id, name="Old", time_zone="Example/Gone"))
    db.commit()
    site = _named(editor.get(f"/api/clients/{client.id}"), "sites", "Old")
    page = _save(editor, client, "sites", site, name="Old", city="Giza", time_zone="Example/Gone")
    assert _named(page, "sites", "Old")["city"] == "Giza"


def test_a_site_name_is_used_once_among_active_sites(client, editor):  # noqa: F811
    page = _add(editor, client, "sites", name="East")
    east = _named(page, "sites", "East")
    for name in ("EAST", " east ", "Main  site"):
        r = _add(editor, client, "sites", name=name)
        assert (r.status_code, r.json()["detail"]) == (422, "site name is used"), name
    assert _save(editor, client, "sites", east, name="main site").json()["detail"] == "site name is used"
    assert _save(editor, client, "sites", east, name="EAST").status_code == 200, "its own name in another spelling"
    assert _add(editor, client, "sites", name="  ").json()["detail"] == "name is needed"
    east = _named(editor.get(f"/api/clients/{client.id}"), "sites", "EAST")
    assert _do(editor, client, "sites", east, "archive").status_code == 200
    assert _add(editor, client, "sites", name="East").status_code == 200, "an archived site gives its name free"


def test_an_archived_site_stays_on_old_records(db, client, editor):  # noqa: F811
    site = _named(_add(editor, client, "sites"), "sites", "Canal branch")
    contact = _named(_add(editor, client, "contacts", site_id=site["id"]), "contacts", "Aya Example")
    page = _do(editor, client, "sites", site, "archive")
    assert [s["name"] for s in page.json()["sites"]] == ["Main site"]
    contact = _named(page, "contacts", "Aya Example")
    assert (contact["site_id"], contact["site"]) == (site["id"], "Canal branch")
    assert db.get(ClientSite, site["id"]).archived_at and "archived_at" in _audit(db, ClientSite)[0]
    page = _save(editor, client, "contacts", contact, site_id=site["id"], job_title="Engineer")
    assert _named(page, "contacts", "Aya Example")["site"] == "Canal branch", "kept while nobody chooses another"
    assert _add(editor, client, "contacts", site_id=site["id"]).json()["detail"] == "unknown site"
    assert _save(editor, client, "sites", site).status_code == 409, "an archived site is not changed"


def test_the_last_site_is_not_archived_also_when_two_people_archive_at_once(db, client, editor, second, app_engine):  # noqa: F811
    page = _add(editor, client, "sites")
    one, two = page.json()["sites"]
    answers = _at_once(app_engine, lambda: _do(editor, client, "sites", one, "archive"),
                       lambda: _do(second, client, "sites", two, "archive"))
    assert answers == [200, 422]
    last, = editor.get(f"/api/clients/{client.id}").json()["sites"]
    assert _do(editor, client, "sites", last, "archive").json()["detail"] == "last site"


def test_the_same_name_added_twice_at_once_is_saved_once(client, editor, second, app_engine):  # noqa: F811
    assert _at_once(app_engine, lambda: _add(editor, client, "sites"), lambda: _add(second, client, "sites")) == [200, 422]


# ---- both ----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("what", ["sites", "contacts"])
def test_pressing_add_twice_saves_one_and_another_text_is_not_dropped(db, client, editor, app_engine, what):  # noqa: F811
    record_id = _id()
    assert _at_once(app_engine, *[lambda: _add(editor, client, what, id=record_id)] * 2) == [200, 200]
    model = ClientSite if what == "sites" else ClientContact
    assert len(_audit(db, model, "insert")) >= 1 and db.get(model, record_id).version == 1
    assert _add(editor, client, what, id=record_id, name="Typed later").status_code == 409
    elsewhere = _client(db, "Other Example")
    assert _add(editor, elsewhere, what, id=record_id).status_code == 404


@pytest.mark.parametrize("what", ["sites", "contacts"])
def test_the_second_of_two_saves_is_refused_and_says_who(client, editor, second, app_engine, what):  # noqa: F811
    _add(editor, client, what)
    record = _named(_add(editor, client, what, name="Second Example"), what, "Second Example")
    assert _save(second, client, what, record, name="Theirs").status_code == 200
    for refused in (_save(editor, client, what, record, name="Mine"), _do(editor, client, what, record, "archive")):
        assert refused.status_code == 409 and refused.json() == {
            "detail": "changed by someone else", "saved_by": "Other Example", "minutes_ago": 0}
    record = _named(editor.get(f"/api/clients/{client.id}"), what, "Theirs")
    assert _at_once(app_engine, lambda: _save(editor, client, what, record, name="Mine"),
                    lambda: _save(second, client, what, record, name="Yours")) == [200, 409]


@pytest.mark.parametrize("what", ["sites", "contacts"])
def test_an_archived_client_takes_no_change(db, client, editor, what):  # noqa: F811
    page = _add(editor, client, what)
    record = page.json()[what][0]
    assert editor.post(f"/api/clients/{client.id}/archive", json={"version": 1}).status_code == 200
    assert _add(editor, client, what, name="Another").status_code == 409
    assert _save(editor, client, what, record).status_code == 409
    assert _do(editor, client, what, record, "archive").status_code == 409


@pytest.mark.parametrize("what", ["sites", "contacts"])
def test_each_change_needs_the_permission_and_a_record_of_this_client(db, app, hrflow, client, editor, what):  # noqa: F811
    record = _add(editor, client, what).json()[what][0]
    actions = ["archive", "main"] if what == "contacts" else ["archive"]
    reader = _signed_in(app, hrflow, READER)
    for browser, status in ((reader, 403), (_browser(app), 401)):
        browser.headers["Origin"] = reader.headers["Origin"]
        assert {_add(browser, client, what).status_code, _save(browser, client, what, record).status_code,
                *(_do(browser, client, what, record, a).status_code for a in actions)} == {status}
        assert browser.get("/api/time-zones").status_code == status
    other = _client(db, "Other Example")
    for wrong in (dict(record, id=_id()), dict(record, id="%00")):
        assert _save(editor, client, what, wrong).status_code == 404
    assert _save(editor, other, what, record).status_code == 404
    assert {_do(editor, other, what, record, a).status_code for a in actions} == {404}


# ---- contacts ------------------------------------------------------------------------------------------------------

def test_a_contact_needs_a_name_and_a_phone_from_any_country(db, client, editor):  # noqa: F811
    assert _add(editor, client, "contacts", name="  ").json()["detail"] == "name is needed"
    for phone in ("", " ", "none"):
        assert _add(editor, client, "contacts", phone=phone).json()["detail"] == "phone is needed"
    for phone, digits in (("+966 50 000 0001", "966500000001"), ("0044 20 7000 0001", "442070000001"),
                          ("0100 000 0001", "201000000001"), ("+٩٧١ ٥٠ ٠٠٠ ٠٠٠١", "971500000001"), ("19000", "19000")):
        record_id = _id()
        r = _add(editor, client, "contacts", id=record_id, phone=phone, email="")
        assert r.status_code == 200, phone
        saved = db.get(ClientContact, record_id)
        assert (saved.phone, saved.phone_clean, saved.email) == (phone, digits, None), "shown as typed"


def test_a_contact_is_changed_and_audited(db, client, editor):  # noqa: F811
    contact = _named(_add(editor, client, "contacts"), "contacts", "Aya Example")
    page = _save(editor, client, "contacts", contact, phone="+966 50 000 0001", email="")
    assert _named(page, "contacts", "Aya Example")["phone"] == "+966 50 000 0001"
    assert _audit(db, ClientContact)[0] == {"phone": {"old": "+20 100 000 0001", "new": "+966 50 000 0001"},
                                            "email": {"old": "aya@example.test", "new": None}}
    assert db.scalar(select(AuditLog.actor_person_id).order_by(AuditLog.id.desc()).limit(1)) == EDITOR["public_id"]


def test_the_first_contact_is_main_and_choosing_another_moves_the_mark(db, client, editor):  # noqa: F811
    _add(editor, client, "contacts", name="First")
    page = _add(editor, client, "contacts", name="Second")
    assert _mains(db, client) == ["First"]
    first, other = _named(page, "contacts", "First"), _named(page, "contacts", "Second")
    page = _do(editor, client, "contacts", other, "main", main_seen=first["id"])
    assert _mains(db, client) == ["Second"] and page.json()["contacts"][0]["name"] == "Second"
    assert [c["is_main"] for c in _audit(db, ClientContact)[:2]] == [{"old": False, "new": True}, {"old": True, "new": False}]
    first, other = _named(page, "contacts", "First"), _named(page, "contacts", "Second")
    page = _save(editor, client, "contacts", first, name="First Again", make_main=True, main_seen=other["id"])
    assert _mains(db, client) == ["First Again"]
    assert _named(page, "contacts", "First Again")["version"] == first["version"] + 1, "one save"
    page = _do(editor, client, "contacts", _named(page, "contacts", "First Again"), "archive")
    assert _mains(db, client) == [] and len(page.json()["contacts"]) == 1
    page = _do(editor, client, "contacts", page.json()["contacts"][0], "main")
    assert _mains(db, client) == ["Second"]


def test_two_people_choose_a_main_contact_at_once(db, client, editor, second, app_engine):  # noqa: F811
    for name in ("First", "Second", "Third"):
        page = _add(editor, client, "contacts", name=name)
    first, two, three = (_named(page, "contacts", name) for name in ("First", "Second", "Third"))
    answers = _at_once(app_engine, lambda: _do(editor, client, "contacts", two, "main", main_seen=first["id"]),
                       lambda: _do(second, client, "contacts", three, "main", main_seen=first["id"]))
    assert answers == [200, 409], "the second would undo a choice that person has not seen"
    assert len(_mains(db, client)) == 1


def test_two_first_contacts_at_once_give_one_main(db, client, editor, second, app_engine):  # noqa: F811
    assert _at_once(app_engine, lambda: _add(editor, client, "contacts", name="One"),
                    lambda: _add(second, client, "contacts", name="Two")) == [200, 200]
    assert len(_mains(db, client)) == 1


def test_what_is_typed_reaches_no_log(client, editor):  # noqa: F811
    out = io.StringIO()
    configure_logging("support", "DEBUG", stream=out)
    try:
        for what, name in (("sites", SITE["name"]), ("contacts", CONTACT["name"])):
            page = _add(editor, client, what)
            assert _add(editor, client, what, name="").status_code == 422
            assert _add(editor, client, what, name="x" * 300).status_code == 422
            assert _save(editor, client, what, _named(page, what, name), name="Yy Example").status_code == 200
            assert _save(editor, client, what, _named(page, what, name), name="Zz Example").status_code == 409
    finally:
        configure_logging("support")
    logged = out.getvalue()
    assert client.id in logged
    for value in (*SITE.values(), *CONTACT.values(), "1000000001", "Yy Example", "Zz Example", "xxx"):
        assert not value or value == SITE["time_zone"] or value not in logged, value
