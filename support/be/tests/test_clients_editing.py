"""CLI-1b: changing a client's details, archiving and restoring it. Made-up clients, people and numbers only."""
import io
import json
import threading

import pytest
from sqlalchemy import event, select

from platform_kit.logs import configure_logging

from app.clients.models import Client, ClientContact, ClientSite
from app.service.models import AuditLog
from tests.test_clients_page import staff  # noqa: F401  (a fixture)
from tests.test_clients_search import (OTHER, READER, _browser, _client, _names, _signed_in, app, db, hrflow,  # noqa: F401
                                       owner, sign_in)

KEYS = ["contracts.client.read", "contracts.client.write"]
EDITOR = dict(READER, permissions=KEYS)
SECOND = dict(OTHER, permissions=KEYS)
FIELDS = dict(name="Example Hospital", name_ar="مستشفى المثال", legal_name="Example LLC", tax_number="100-200-300",
              address="1 Example Road", city="Tanta", phone="+20 100 000 0001", note="Made-up note")


@pytest.fixture()
def editor(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, EDITOR)


@pytest.fixture()
def second(db, app, hrflow, staff):  # noqa: F811
    """Another editor, whose name is in the staff copy."""
    return _signed_in(app, hrflow, SECOND)


def _put(browser, client_id, version=1, **changed):
    return browser.put(f"/api/clients/{client_id}", json=FIELDS | changed | {"version": version})


def _state(browser, client_id, what, version):
    return browser.post(f"/api/clients/{client_id}/{what}", json={"version": version})


def _audit(db, client_id) -> list[AuditLog]:  # noqa: F811
    db.rollback()  # reads what the requests saved
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == "clients.client", AuditLog.entity_id == client_id,
                                                  AuditLog.action == "update").order_by(AuditLog.id)))


def test_every_detail_can_be_changed_and_is_audited(db, editor):  # noqa: F811
    client = _client(db, "Old Name")
    r = _put(editor, client.id)
    assert r.status_code == 200 and {k: r.json()[k] for k in FIELDS} == FIELDS and r.json()["version"] == 2
    assert editor.get(f"/api/clients/{client.id}").json() == r.json()
    entry, = _audit(db, client.id)
    assert entry.actor_person_id == EDITOR["public_id"]
    assert entry.changes["name"] == {"old": "Old Name", "new": "Example Hospital"}
    assert set(entry.changes) == set(FIELDS)
    assert "Made-up note" not in json.dumps(entry.changes), "the text of a note is not in the audit log"
    assert _names(editor, "المثال") == ["Example Hospital"], "the search finds the new name"


def test_spaces_are_cut_and_an_empty_text_is_not_set(db, editor):  # noqa: F811
    client = _client(db, **FIELDS)
    page = _put(editor, client.id, name="  Example Hospital ", phone=" ", note="").json()
    assert (page["name"], page["phone"], page["note"]) == ("Example Hospital", None, None)
    assert set(_audit(db, client.id)[0].changes) == {"phone", "note"}


def test_saving_without_a_change_makes_no_version_and_no_audit_entry(db, editor):  # noqa: F811
    client = _client(db, **FIELDS)
    assert _put(editor, client.id).json()["version"] == 1
    assert _audit(db, client.id) == []


@pytest.mark.parametrize("wrong", [{"name": ""}, {"name": " \u200f "}, {"name": "x" * 256}, {"note": "x" * 2001},
                                   {"city": "a\0b"}, {"version": 0}, {"version": None}])
def test_a_wrong_value_is_refused_and_not_repeated(db, editor, wrong):  # noqa: F811
    client = _client(db, "Example Clinic")
    r = editor.put(f"/api/clients/{client.id}", json=FIELDS | {"version": 1} | wrong)
    assert r.status_code == 422
    assert not any(str(FIELDS[k]) in r.text for k in FIELDS) and "xxx" not in r.text
    assert _audit(db, client.id) == []


def test_the_second_of_two_saves_is_refused_and_says_who_was_first(db, editor, second):  # noqa: F811
    client = _client(db, **FIELDS)
    assert _put(second, client.id, address="2 Example Road").status_code == 200
    r = _put(editor, client.id, city="Giza")
    assert r.status_code == 409
    assert r.json() == {"detail": "changed by someone else", "saved_by": "Other Example", "minutes_ago": 0}
    now = editor.get(f"/api/clients/{client.id}").json()
    assert (now["address"], now["city"], now["version"]) == ("2 Example Road", "Tanta", 2)
    assert _put(editor, client.id, 2, address="2 Example Road", city="Giza").json()["version"] == 3
    assert len(_audit(db, client.id)) == 2


def test_two_saves_at_the_same_moment_one_is_refused(db, editor, second, app_engine):  # noqa: F811
    """Both have read version 1 before either writes."""
    client = _client(db, **FIELDS)
    both_read = threading.Barrier(2, timeout=10)
    met = threading.local()

    @event.listens_for(app_engine, "before_cursor_execute")
    def wait(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE clients.client ") and not getattr(met, "done", False):
            met.done = True
            both_read.wait()

    answers = []
    people = [threading.Thread(target=lambda b=b, city=city: answers.append(_put(b, client.id, city=city).status_code))
              for b, city in ((editor, "Giza"), (second, "Aswan"))]
    try:
        for p in people:
            p.start()
        for p in people:
            p.join(20)
    finally:
        event.remove(app_engine, "before_cursor_execute", wait)
    assert sorted(answers) == [200, 409]
    assert len(_audit(db, client.id)) == 1


def test_archive_hides_from_the_search_and_restore_brings_back(db, editor, second):  # noqa: F811
    client = _client(db, "Example Clinic", contacts=[dict(name="Aya Example", is_main=True)])
    db.add(ClientSite(client_id=client.id, name="Main site"))
    db.commit()
    page = _state(second, client.id, "archive", 1).json()
    assert page["archived_at"] and page["archived_by"] == "Other Example" and page["version"] == 2
    assert _names(editor, "example") == [] and _names(editor, "example", include_archived=True) == ["Example Clinic"]
    assert _put(editor, client.id, 2).status_code == 409, "an archived client is restored before it is changed"
    page = _state(editor, client.id, "restore", 2).json()
    assert (page["archived_at"], page["archived_by"], page["version"]) == (None, None, 3)
    assert [s["name"] for s in page["sites"]] == ["Main site"] and [c["name"] for c in page["contacts"]] == ["Aya Example"]
    assert _names(editor, "example") == ["Example Clinic"]
    assert [list(e.changes) for e in _audit(db, client.id)] == [["archived_at"], ["archived_at"]]
    db.expire_all()
    assert db.scalar(select(ClientContact.version)) == db.scalar(select(ClientSite.version)) == 1


def test_archive_and_restore_use_the_version_and_a_double_press_changes_once(db, editor, second):  # noqa: F811
    client = _client(db, **FIELDS)
    _put(second, client.id, city="Giza")
    refused = _state(editor, client.id, "archive", 1)
    assert refused.status_code == 409 and refused.json()["saved_by"] == "Other Example"
    assert _state(editor, client.id, "restore", 2).json()["version"] == 2, "not archived: nothing to restore"
    assert _state(editor, client.id, "archive", 2).status_code == 200
    assert _state(editor, client.id, "archive", 2).status_code == 409
    assert _state(editor, client.id, "archive", 3).json()["version"] == 3
    assert _state(editor, client.id, "restore", 2).status_code == 409
    assert len(_audit(db, client.id)) == 2


def test_changing_needs_the_write_permission(db, app, hrflow):  # noqa: F811
    client = _client(db, "Example Clinic")
    reader = _signed_in(app, hrflow, READER)
    for browser, status in ((reader, 403), (_browser(app), 401)):
        browser.headers["Origin"] = reader.headers["Origin"]
        assert _put(browser, client.id).status_code == status
        for what in ("archive", "restore"):
            assert _state(browser, client.id, what, 1).status_code == status
    assert _audit(db, client.id) == []


def test_an_unknown_client_is_not_found(editor):
    for client_id in ("unknown", "%00"):
        assert _put(editor, client_id).status_code == 404
        for what in ("archive", "restore"):
            assert _state(editor, client_id, what, 1).status_code == 404


def test_what_is_typed_reaches_no_log(db, editor):  # noqa: F811
    client = _client(db, "Example Clinic")
    out = io.StringIO()
    configure_logging("support", stream=out)
    assert _put(editor, client.id).status_code == 200
    assert _put(editor, client.id).status_code == 409
    assert _put(editor, client.id, 2, name="").status_code == 422
    assert _state(editor, client.id, "archive", 2).status_code == 200
    assert out.getvalue(), "the requests are logged"
    for value in (*FIELDS.values(), "100200300", "1000000001"):
        assert value not in out.getvalue() and json.dumps(value)[1:-1] not in out.getvalue()
