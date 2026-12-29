"""CLI-1b: what the Clients page and the client page read. Made-up clients, people and numbers only."""
import dataclasses
import datetime as dt
import io
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from platform_kit import context
from platform_kit.logs import configure_logging

from app.clients import reading
from app.clients.models import ClientContact, ClientSite
from app.service.models import StaffRef
from tests.origins import TEST_ORIGIN
from tests.test_clients_search import (NO_CLIENTS, NOW, OTHER, READER, _browser, _client, _signed_in, app,  # noqa: F401
                                       db, hrflow, owner, reader, sign_in)


def _as(db, person_id, what):  # noqa: F811
    """Makes a change as this person."""
    token = context.set_actor(context.Actor(kind="person", person_id=person_id))
    try:
        done = what()
        db.commit()
        return done
    finally:
        context.reset_actor(token)


def _get(browser, path) -> dict:
    r = browser.get(f"/api/clients/{path}")
    assert r.status_code == 200, r.text
    return r.json()


def test_the_page_holds_the_details_sites_and_contacts(db, reader):  # noqa: F811
    client = _client(db, "Example Hospital", name_ar="مستشفى المثال", legal_name="Example LLC", tax_number="100-200",
                     address="1 Example Road", city="Tanta", phone="+20 100 000 0001", note="Made-up note")
    east, old = ClientSite(client_id=client.id, name="East", city="Giza"), ClientSite(client_id=client.id, name="Closed",
                                                                                   archived_at=NOW)
    db.add_all([ClientSite(client_id=client.id, name="West", time_zone="Asia/Riyadh"), east, old])
    db.flush()
    db.add_all([ClientContact(client_id=client.id, name="Aya Example", site_id=east.id, email="aya@example.test"),
                ClientContact(client_id=client.id, name="Basel Example", site_id=old.id),
                ClientContact(client_id=client.id, name="Zed Example", job_title="Director", is_main=True),
                ClientContact(client_id=client.id, name="Left Example", archived_at=NOW)])
    db.commit()
    page = _get(reader, client.id)
    assert {k: v for k, v in page.items() if k not in ("sites", "contacts", "products", "added_at")} == {
        "id": client.id, "name": "Example Hospital", "name_ar": "مستشفى المثال", "legal_name": "Example LLC",
        "tax_number": "100-200", "address": "1 Example Road", "city": "Tanta", "phone": "+20 100 000 0001",
        "note": "Made-up note", "archived_at": None, "archived_by": None, "added_by": None, "version": 1, "moved_to": None}
    assert [(s["name"], s["city"], s["time_zone"]) for s in page["sites"]] == [
        ("East", "Giza", "Africa/Cairo"), ("West", None, "Asia/Riyadh")]
    assert page["products"] == []
    assert [(c["name"], c["is_main"], c["site"]) for c in page["contacts"]] == [
        ("Zed Example", True, None), ("Aya Example", False, "East"), ("Basel Example", False, "Closed")]


@pytest.fixture()
def staff(db):  # noqa: F811
    """The copy of one staff member; READER is not in it."""
    row = StaffRef(id=OTHER["public_id"], name="Other Example", email="other@example.test", is_active=True, version=1,
                   received_at=NOW)
    db.add(row)
    db.commit()
    yield row
    db.delete(row)
    db.commit()


def test_an_archived_client_says_who_archived_it_last(db, reader, staff):  # noqa: F811
    client = _client(db, "Example")
    for person, value in ((READER, NOW), (OTHER, None), (OTHER, NOW + dt.timedelta(days=1))):
        _as(db, person["public_id"], lambda value=value: setattr(client, "archived_at", value))
    page = _get(reader, client.id)
    assert (page["archived_at"][:10], page["archived_by"]) == ("2027-01-06", "Other Example")


def test_added_last_is_newest_first_without_archived_ones(db, reader):  # noqa: F811
    assert _get(reader, "added-last") == []
    for n in range(reading.ADDED_LAST + 2):
        _client(db, f"Example {n}", city="Giza", created_at=NOW + dt.timedelta(days=n))
    _client(db, "Example Old", created_at=NOW + dt.timedelta(days=99), archived_at=NOW)
    found = _get(reader, "added-last")
    assert [c["name"] for c in found] == [f"Example {n}" for n in range(7, 1, -1)]
    assert set(found[0]) == {"id", "name", "name_ar", "city", "added_at", "added_by"}


def test_names_come_from_the_staff_copy_and_are_left_out_without_one(db, reader, staff):  # noqa: F811
    _as(db, OTHER["public_id"], lambda: _client(db, "By Other"))
    _as(db, READER["public_id"], lambda: _client(db, "By Reader"))
    assert {c["name"]: c["added_by"] for c in _get(reader, "added-last")} == {"By Other": "Other Example",
                                                                              "By Reader": None}


def test_reading_works_while_hrflow_is_stopped(db, app, reader):  # noqa: F811
    client = _client(db, "Example")

    def stopped(*_args, **_kw):
        raise AssertionError("HRFlow was asked")

    app.state.sign_in = dataclasses.replace(app.state.sign_in, hrflow=type("Stopped", (), {"__getattr__": stopped})())
    assert _get(reader, client.id)["name"] == "Example" and len(_get(reader, "added-last")) == 1
    assert reader.post("/api/clients/search", json={"text": "example"}).json()["total"] == 1
    assert reader.post(f"/api/clients/{client.id}/opened").status_code == 204


def test_a_person_without_the_permission_is_refused(db, app, hrflow):  # noqa: F811
    client = _client(db, "Example")
    signed_out, refused = _browser(app), _signed_in(app, hrflow, NO_CLIENTS)
    for path in ("added-last", client.id, str(uuid.uuid4())):
        assert signed_out.get(f"/api/clients/{path}").status_code == 401
        answer = refused.get(f"/api/clients/{path}")
        assert (answer.status_code, answer.json()) == (403, {"detail": "no access"})


def test_an_unknown_client_is_not_found(reader):  # noqa: F811
    for client_id in (uuid.uuid4(), "x", "%00"):
        r = reader.get(f"/api/clients/{client_id}")
        assert (r.status_code, r.json()) == (404, {"detail": "not found"})


def test_logs_hold_ids_only(db, app, reader, monkeypatch):  # noqa: F811
    client = _client(db, "Secretive Example", phone="0100 000 0077", note="Secretive note", tax_number="TAXQ-777",
                     contacts=[dict(name="Secretive Person", email="secretive@example.test")])
    stream = io.StringIO()
    configure_logging("support", "DEBUG", stream)
    try:
        _get(reader, client.id)
        _get(reader, "added-last")
        monkeypatch.setattr(reading, "ADDED_LAST", -1)  # the database refuses the query
        failing = TestClient(app, base_url=TEST_ORIGIN, raise_server_exceptions=False, cookies=reader.cookies)
        assert failing.get("/api/clients/added-last").status_code == 500
    finally:
        configure_logging("support")
    logged = stream.getvalue()
    assert client.id in logged and [json.loads(line) for line in logged.splitlines()]
    for private in ("ecretive", "000 0077", "1000000077", "TAXQ"):
        assert private not in logged, private
