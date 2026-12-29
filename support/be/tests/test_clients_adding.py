"""CLI-3c: adding a client with only its name, and its optional phone and contact name. Made-up data only."""
import dataclasses
import io
import threading
import uuid

import pytest
from sqlalchemy import event, func, select

from platform_kit.logs import configure_logging

from app.clients.models import Client, ClientContact, ClientSite
from app.service.models import AuditLog, Outbox
from tests.test_clients_editing import EDITOR, _put, _state, editor, second  # noqa: F401  (fixtures)
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_search import (READER, _client, _names, _search, _signed_in, app, db, hrflow,  # noqa: F401
                                       owner, reader, sign_in)

NAME, PHONE = "Example New Clinic", "+20 100 000 0777"


def _add(browser, name=NAME, id=None, **kw):
    return browser.post("/api/clients", json={"id": id or str(uuid.uuid4()), "name": name} | kw)


def _more(browser, page, contact_id, **kw):
    known = {c["id"]: c["version"] for c in page["contacts"]}
    return browser.put(f"/api/clients/{page['id']}/first-contact", json={
        "version": page["version"], "contact_id": contact_id, "contact_version": known.get(contact_id, 0)} | kw)


def _count(db, table) -> int:  # noqa: F811
    db.rollback()
    return db.scalar(select(func.count()).select_from(table))


def _audit(db, entity) -> list[AuditLog]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == entity).order_by(AuditLog.id)))


def test_only_a_name_is_needed_and_the_client_can_be_used_at_once(db, editor):  # noqa: F811
    messages = _count(db, Outbox)
    r = _add(editor, f"  {NAME} ")
    page = r.json()
    assert r.status_code == 200 and (page["name"], page["phone"], page["contacts"]) == (NAME, None, [])
    assert [(s["name"], s["time_zone"]) for s in page["sites"]] == [("Main site", "Africa/Cairo")]
    assert _names(editor, NAME) == [NAME]
    assert _count(db, Outbox) == messages, "nothing is sent to HRFlow"
    for entity, id in (("clients.client", page["id"]), ("clients.client_site", page["sites"][0]["id"])):
        entry = [e for e in _audit(db, entity) if e.entity_id == id]
        assert [(e.action, e.actor_person_id) for e in entry] == [("insert", EDITOR["public_id"])]


def test_a_number_typed_first_is_saved_with_it(db, editor):  # noqa: F811
    assert _add(editor, phone=PHONE).json()["phone"] == PHONE
    assert _names(editor, "0100 000 0777") == [NAME]


@pytest.mark.parametrize("wrong", [{"name": ""}, {"name": " \u200f "}, {"name": "x" * 256}, {"name": "a\0b"},
                                   {"phone": "1" * 51}, {"id": "not an id"}])
def test_a_wrong_value_is_refused_and_not_repeated(db, editor, wrong):  # noqa: F811
    r = editor.post("/api/clients", json={"id": str(uuid.uuid4()), "name": NAME} | wrong)
    assert r.status_code == 422 and "xxx" not in r.text and "1" * 9 not in r.text
    assert _count(db, Client) == 0


def test_pressing_twice_creates_one_client(db, editor):  # noqa: F811
    id = str(uuid.uuid4())
    first, again = _add(editor, id=id), _add(editor, id=id)
    assert (first.status_code, again.status_code) == (200, 200) and first.json() == again.json()
    assert (_count(db, Client), _count(db, ClientSite)) == (1, 1)


def test_two_presses_at_the_same_moment_create_one_client(db, editor, app_engine):  # noqa: F811
    """Neither finds the client before both try to save it."""
    both, met, id, answers = threading.Barrier(2, timeout=10), threading.local(), str(uuid.uuid4()), []

    @event.listens_for(app_engine, "before_cursor_execute")
    def wait(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO clients.client ") and not getattr(met, "done", False):
            met.done = True
            both.wait()

    presses = [threading.Thread(target=lambda: answers.append(_add(editor, id=id))) for _ in range(2)]
    try:
        for press in presses:
            press.start()
        for press in presses:
            press.join(20)
    finally:
        event.remove(app_engine, "before_cursor_execute", wait)
    assert [a.status_code for a in answers] == [200, 200]
    assert (_count(db, Client), _count(db, ClientSite)) == (1, 1)


def test_the_id_of_another_persons_client_is_refused(db, editor, second):  # noqa: F811
    page = _add(second).json()
    r = _add(editor, "Other Name", id=page["id"])
    assert r.status_code == 403 and NAME not in r.text
    assert _more(editor, page, str(uuid.uuid4()), phone=PHONE).status_code == 403
    assert editor.get(f"/api/clients/{page['id']}").json()["phone"] is None


def test_without_its_site_the_client_is_not_saved(db, editor, app_engine):  # noqa: F811
    @event.listens_for(app_engine, "before_cursor_execute")
    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO clients.client_site "):
            raise RuntimeError("made-up failure")

    try:
        with pytest.raises(RuntimeError):
            _add(editor)
    finally:
        event.remove(app_engine, "before_cursor_execute", fail)
    assert _count(db, Client) == 0


def test_a_similar_client_does_not_block_adding(db, editor):  # noqa: F811
    _client(db, "Al Noor Clinic")
    assert editor.post("/api/clients/similar", json={"name": "Al Nour Clinic"}).json()["clients"]
    assert _add(editor, "Al Nour Clinic").status_code == 200
    assert _add(editor, "Al Noor Clinic").status_code == 200, "also with exactly the same name"


def test_the_search_says_when_a_client_has_exactly_that_name(db, reader):  # noqa: F811
    _client(db, "Al Noor Clinic", name_ar="عيادة النور")
    _client(db, "Closed Example", archived_at=func.now())
    for typed, exact in (("al noor  clinic", True), ("عيادة النور", True), ("Al Noor", False), ("Al Noor Clinic Tanta", False),
                         ("Closed Example", False), ("", False)):
        assert _search(reader, typed)["exact"] is exact, typed


def test_adding_works_while_hrflow_is_stopped(db, app, editor):  # noqa: F811
    def stopped(*_args, **_kw):
        raise AssertionError("HRFlow was asked")

    app.state.sign_in = dataclasses.replace(app.state.sign_in, hrflow=type("Stopped", (), {"__getattr__": stopped})())
    page = _add(editor).json()
    assert _more(editor, page, str(uuid.uuid4()), phone=PHONE, contact_name="Dr. Example").status_code == 200


def test_reading_alone_is_not_enough(db, reader):  # noqa: F811
    client = _client(db, "Example")
    page = reader.get(f"/api/clients/{client.id}").json()
    assert _add(reader).status_code == 403 and _more(reader, page, str(uuid.uuid4()), phone=PHONE).status_code == 403
    assert _count(db, Client) == 1


def test_the_page_says_who_added_it(db, second, editor):  # noqa: F811
    page = _add(second).json()
    assert page["added_by"] == "Other Example" and page["added_at"]
    assert _add(editor).json()["added_by"] is None, "no name in the staff copy: only the date"


# --- the optional phone and contact name


def test_a_phone_alone_goes_to_the_client(db, editor):  # noqa: F811
    page = _more(editor, _add(editor).json(), str(uuid.uuid4()), phone=f" {PHONE} ").json()
    assert (page["phone"], page["contacts"], page["version"]) == (PHONE, [], 2)
    entry = _audit(db, "clients.client")[-1]
    assert entry.action == "update" and entry.changes == {"phone": {"old": None, "new": PHONE}}


def test_a_contact_becomes_the_main_one_with_the_same_phone(db, editor):  # noqa: F811
    page = _more(editor, _add(editor).json(), str(uuid.uuid4()), phone=PHONE, contact_name=" Dr. Example ").json()
    contact, = page["contacts"]
    assert (contact["name"], contact["phone"], contact["is_main"], page["phone"]) == ("Dr. Example", PHONE, True, PHONE)
    assert [e.action for e in _audit(db, "clients.client_contact") if e.entity_id == contact["id"]] == ["insert"]


def test_a_contact_name_without_a_phone_is_kept_and_can_be_corrected(db, editor):  # noqa: F811
    contact_id = str(uuid.uuid4())
    page = _more(editor, _add(editor).json(), contact_id, contact_name="Dr. Exmple").json()
    assert page["version"] == 2 and page["contacts"][0]["phone"] is None
    page = _more(editor, page, contact_id, contact_name="Dr. Example", phone=PHONE).json()
    assert [(c["name"], c["phone"]) for c in page["contacts"]] == [("Dr. Example", PHONE)] and page["version"] == 3
    assert _more(editor, page, contact_id, contact_name="Dr. Example", phone=PHONE).json()["version"] == 3, "no change"
    page = _more(editor, page, contact_id, phone=PHONE).json()
    assert page["contacts"] == [] and _count(db, ClientContact) == 1, "archived, not deleted"
    page = _more(editor, page, contact_id, contact_name="Dr. Again").json()
    assert [(c["name"], c["is_main"]) for c in page["contacts"]] == [("Dr. Again", True)] and _count(db, ClientContact) == 1


def test_someone_else_changed_the_client_first(db, editor, second):  # noqa: F811
    page, contact_id = _add(editor).json(), str(uuid.uuid4())
    assert _put(second, page["id"], name=NAME).status_code == 200
    r = _more(editor, page, contact_id, phone=PHONE, contact_name="Dr. Example")
    assert r.status_code == 409 and r.json()["saved_by"] == "Other Example"
    assert _count(db, ClientContact) == 0
    now = editor.get(f"/api/clients/{page['id']}").json()
    assert _more(editor, now, contact_id, phone=PHONE, contact_name="Dr. Example").json()["phone"] == PHONE


def test_the_conflict_names_who_added_the_contact_not_who_saved_before(db, editor, second):  # noqa: F811
    page = _add(editor).json()
    assert _put(second, page["id"], name=NAME).status_code == 200
    now = editor.get(f"/api/clients/{page['id']}").json()
    assert _more(editor, now, str(uuid.uuid4()), phone=now["phone"], contact_name="Dr. Example").status_code == 200
    r = second.put(f"/api/clients/{page['id']}", json={"name": NAME, "city": "Cairo", "version": now["version"]})
    assert r.status_code == 409 and r.json()["saved_by"] != "Other Example", r.json()
    rows = [row for row in _audit(db, "clients.client") if row.entity_id == page["id"]]  # other tests' rows stay
    first, last = rows[0], rows[-1]
    assert last.actor_person_id == first.actor_person_id, "the one who added the client, then its contact"
    assert (last.action, last.changes) == ("update", {})


def test_a_number_someone_gave_the_contact_stays(db, editor, second):  # noqa: F811
    contact_id = str(uuid.uuid4())
    page = _more(editor, _add(editor).json(), contact_id, phone=PHONE, contact_name="Dr. Example").json()
    contact, = page["contacts"]
    other = second.put(f"/api/clients/{page['id']}/contacts/{contact_id}", json={
        "name": "Dr. Example", "phone": "+20 100 000 0888", "version": contact["version"]})
    assert other.status_code == 200
    r = _more(editor, page, contact_id, phone=PHONE, contact_name="Dr. Example Two")
    assert r.status_code == 409 and r.json()["saved_by"] == "Other Example", "the one who changed the contact"
    now = editor.get(f"/api/clients/{page['id']}").json()
    # After "Discard my changes": only the name is changed. The form does not show the other number.
    page = _more(editor, now, contact_id, phone=PHONE, contact_name="Dr. Example Three").json()
    assert (page["phone"], page["contacts"][0]["name"], page["contacts"][0]["phone"]) == (PHONE, "Dr. Example Three", "+20 100 000 0888")
    page = _more(editor, page, contact_id, phone="+20 100 000 0999", contact_name="Dr. Example Three").json()
    assert (page["phone"], page["contacts"][0]["phone"]) == ("+20 100 000 0999", "+20 100 000 0888")


def test_the_same_save_twice_makes_one_contact(db, editor):  # noqa: F811
    page, contact_id = _add(editor).json(), str(uuid.uuid4())
    answers = [_more(editor, page, contact_id, contact_name="Dr. Example").status_code for _ in range(2)]
    assert answers == [200, 409] and _count(db, ClientContact) == 1


def test_an_archived_client_a_changed_contact_and_a_contact_of_another_client_are_refused(db, editor):  # noqa: F811
    contact_id = str(uuid.uuid4())
    page = _more(editor, _add(editor).json(), contact_id, contact_name="Dr. Example").json()
    assert _more(editor, page, contact_id, contact_name="Dr. Other", contact_version=9).status_code == 409
    assert _more(editor, _add(editor).json(), contact_id, contact_name="Dr. Other", contact_version=1).status_code == 404
    archived = _state(editor, page["id"], "archive", page["version"]).json()
    assert _more(editor, archived, contact_id, contact_name="Dr. Other").status_code == 409
    db.rollback()
    assert db.scalars(select(ClientContact.name)).all() == ["Dr. Example"]


def test_a_second_contact_is_not_the_main_one(db, editor):  # noqa: F811
    page = _more(editor, _add(editor).json(), str(uuid.uuid4()), contact_name="Dr. First").json()
    page = _more(editor, page, str(uuid.uuid4()), contact_name="Dr. Second").json()
    assert [(c["name"], c["is_main"]) for c in page["contacts"]] == [("Dr. First", True), ("Dr. Second", False)]


def test_no_typed_text_reaches_a_log(db, editor):  # noqa: F811
    out = io.StringIO()
    configure_logging("support", stream=out)
    phone = "+20 100 000 0999 Qwz"  # the letters show also a part of it; ids and times hold short numbers by chance
    page = _add(editor, "Zzyzx Clinic", phone=phone).json()
    assert _more(editor, page, str(uuid.uuid4()), phone=phone, contact_name="Dr. Qwerty").status_code == 200
    _more(editor, page, str(uuid.uuid4()), contact_name="Dr. Qwerty")
    logged = out.getvalue()
    assert "/api/clients" in logged
    for typed in ("Zzyzx", "Qwerty", "Qwz", "100 000 0999", "1000000999"):
        assert typed not in logged, typed
