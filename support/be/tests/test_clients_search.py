"""CLI-1a: the API behind the client search box. Made-up clients, people and numbers only."""
import datetime as dt
import io
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, insert, select, text

from platform_kit import context
from platform_kit.logs import configure_logging
from platform_kit.names import clean_name

from app.clients import api, search
from app.clients.models import Client, ClientContact, RecentClient
from app.clients.search_text import clean_phone, typed_phone
from app.service.models import AuditLog
from app.service.session import make_session_factory
from tests.origins import TEST_ORIGIN
from tests.test_sign_in import _browser, _settings, _sign_in, app, hrflow, sign_in  # noqa: F401  (fixtures)

NOW = dt.datetime(2027, 1, 5, 9, 30, tzinfo=dt.timezone.utc)
READER = dict(public_id="5f0c1d2e-0000-4000-8000-00000000c1a1", name="Reader Example", permissions=["contracts.client.read"])
OTHER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1a2", name="Other Example")
NO_CLIENTS = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1a3",
                  permissions=["contracts.agreement.read", "desk.ticket.read"])


@pytest.fixture()
def owner(migrated):
    """The owner login, with the clients tables empty before and after: the runtime login cannot delete clients."""
    engine = create_engine(migrated.owner_url)
    empty = text("TRUNCATE clients.client CASCADE")
    with engine.begin() as c:
        c.execute(empty)
    yield engine
    with engine.begin() as c:
        c.execute(empty)
    engine.dispose()


@pytest.fixture()
def db(owner, app_engine):
    token = context.set_actor(context.Actor(kind="person", person_id="u-1001"))
    with make_session_factory(app_engine)() as session:
        yield session
    context.reset_actor(token)


@pytest.fixture()
def reader(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, READER)


def _signed_in(app, hrflow, person) -> TestClient:  # noqa: F811
    browser = _browser(app)
    browser.headers["Origin"] = TEST_ORIGIN
    assert _sign_in(browser, hrflow, person=person)[1].status_code == 302
    return browser


def _client(db, name, contacts=(), **kw) -> Client:
    client = Client(name=name, **kw)
    db.add(client)
    db.flush()
    db.add_all(ClientContact(client_id=client.id, **c) for c in contacts)
    db.commit()
    return client


def _search(browser, typed="", **kw) -> dict:
    r = browser.post("/api/clients/search", json={"text": typed} | kw)
    assert r.status_code == 200, r.text
    return r.json()


def _names(browser, typed="", **kw) -> list[str]:
    found = _search(browser, typed, **kw)
    assert found["total"] == len(found["clients"])
    return [c["name"] for c in found["clients"]]


# ---- By name ---------------------------------------------------------------------------------------------------------

def test_an_answer_holds_what_a_row_of_the_box_shows_and_no_more(db, reader):
    client = _client(db, "Example Gate Hospital", name_ar="مستشفى البوابة", legal_name="Example Gate LLC", city="Tanta",
                     phone="+20 100 000 0001", tax_number="100-200", address="1 Example Road", note="Made-up note",
                     contacts=[dict(name="Second Person", phone="0100 000 0003", email="second@example.test"),
                               dict(name="Main Person", phone="0100 000 0002", is_main=True)])
    row = {"id": client.id, "name": "Example Gate Hospital", "name_ar": "مستشفى البوابة", "city": "Tanta",
           "phone": "+20 100 000 0001", "main_contact": "Main Person", "archived": False, "moved_from": None}
    for typed in ("example", "  GATE  hospital ", "Gate LLC", "البوابه", "Example-Hospital", "hosp exam"):
        assert _search(reader, typed) == {"total": 1, "clients": [row], "exact": False}, typed
    for typed in ("example clinic", "Road", "100-200", "Made-up", "Main Person", "second@", "-", "ـ"):
        assert _search(reader, typed) == {"total": 0, "clients": [], "exact": False}, typed


@pytest.mark.parametrize("typed", ["مستشفى الأمل", "مستشفي الامل", "مُسْتَشْفَى الأَمَل", "الآمل", "مستشـــفى إلامل"])
def test_arabic_spelling_variants_find_the_same_client(db, reader, typed):
    _client(db, "Example Hospital", name_ar="مستشفى الأمل")
    _client(db, "Other Hospital", name_ar="مستشفى النور")
    assert _names(reader, typed) == ["Example Hospital"]


def test_wildcards_are_ordinary_characters(db, reader):
    for name in ("Plain Clinic", "100% Example", "1000 Example", "Under_score", "Underscore", "Back\\slash", "A/B Example"):
        _client(db, name)
    for typed, found in (("100%", ["100% Example"]), ("%", ["100% Example"]), ("_", ["Under_score"]),
                         ("\\", ["Back\\slash"]), ("a/b", ["A/B Example"]), ("'; --", []), ("\0", []), ("pl\0ain", ["Plain Clinic"])):
        assert _names(reader, typed) == found, typed


def test_the_closest_come_first_and_the_order_is_the_same_every_time(db, reader):
    for name in ("Noor Al Medical", "The Al Noor Center", "Al Noor Two", "Al Noor One", "Al Noor"):
        _client(db, name)
    twins = sorted(_client(db, "Al Noor Twin").id for _ in range(3))
    wanted = ["Al Noor", "Al Noor One", *["Al Noor Twin"] * 3, "Al Noor Two", "The Al Noor Center", "Noor Al Medical"]
    for _ in range(3):
        found = _search(reader, "al noor")["clients"]
        assert [c["name"] for c in found] == wanted and [c["id"] for c in found[2:5]] == twins


def test_clients_opened_last_come_first_among_equally_close_ones(db, reader):
    _client(db, "Example")
    _client(db, "Example One")
    two = _client(db, "Example Two")
    assert reader.post(f"/api/clients/{two.id}/opened").status_code == 204
    assert _names(reader, "example") == ["Example", "Example Two", "Example One"]


def test_the_number_of_answers_is_limited_and_the_total_is_not(db, reader):
    for n in range(search.MOST_FOUND + 3):
        _client(db, f"Example {n:02}")
    found = _search(reader, "example")
    assert found["total"] == search.MOST_FOUND + 3
    assert [c["name"] for c in found["clients"]] == [f"Example {n:02}" for n in range(search.MOST_FOUND)]


# ---- By phone --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("saved", ["+20 100 000 0001", "0100 000 0001", "0020-100-000-0001", "1000000001"])
@pytest.mark.parametrize("typed", ["+20 100 000 0001", "0020 100 000 0001", "201000000001", "01000000001", "100 000 0001",
                                   "(0100) 000-0001", "٠١٠٠ ٠٠٠ ٠٠٠١"])
def test_a_phone_finds_its_client_with_and_without_the_country_code(db, reader, saved, typed):
    _client(db, "By Its Own Number", phone=saved)
    _client(db, "By A Contact", contacts=[dict(name="Main Person", is_main=True), dict(name="Other Person", phone=saved)])
    _client(db, "Another", phone="+20 100 000 0999", contacts=[dict(name="Third Person", phone="+44 20 7946 0001")])
    assert _names(reader, typed) == ["By A Contact", "By Its Own Number"]


def test_part_of_a_number_and_a_client_with_several_hits(db, reader):
    _client(db, "Hotline", phone="19001")
    _client(db, "Full", phone="0100 000 0042", contacts=[dict(name="Same Number", phone="0100 000 0042"),
                                                          dict(name="Close Number", phone="0100 000 0421")])
    for typed, found in (("19001", ["Hotline"]), ("0100", ["Full"]), ("000 0042", ["Full"]), ("042", ["Full"]), ("42", []),
                         ("+20", []), ("0100 000 0043", [])):
        assert _names(reader, typed) == found, typed


@pytest.mark.parametrize("own", [True, False])
@pytest.mark.parametrize("saved", ["+20 3 123 4567", "03 123 4567", "31234567"])
def test_the_whole_number_comes_before_numbers_that_hold_it_also_at_the_limit(db, reader, saved, own):
    for n in range(search.MOST_FOUND):
        _client(db, f"Alpha {n:02}", phone="+20 10 3123 4567")
    exact = dict(phone=saved) if own else dict(contacts=[dict(name="Main Person", phone=saved, is_main=True)])
    _client(db, "Zeta", **exact)
    # With the country code only the number itself is left: the others do not hold those digits in a row.
    for typed, total in {"31234567": 21, "031234567": 21, "+20 3 123 4567": 1, "0020 3 123 4567": 1}.items():
        found = _search(reader, typed)
        assert (found["clients"][0]["name"], found["total"]) == ("Zeta", total), typed
        assert len(found["clients"]) == min(total, search.MOST_FOUND), typed


def test_the_shortest_number_is_counted_as_typed(db, reader):
    _client(db, "Example", phone="+20 100 000 0001")
    for typed in ("0", "01", "02", "٠١", "+2", "0-1"):
        assert typed_phone(typed) == () and _names(reader, typed) == [], typed
    for typed in ("010", "٠١٠"):
        assert typed_phone(typed) == ("2010", "010") and _names(reader, typed) == ["Example"], typed


def test_the_number_of_an_archived_contact_finds_nobody(db, reader):
    _client(db, "Example", contacts=[dict(name="Left Person", phone="0100 000 0001", is_main=True, archived_at=NOW)])
    assert _names(reader, "0100 000 0001") == []
    assert _search(reader, "example")["clients"][0]["main_contact"] is None


def test_only_text_that_looks_like_a_number_is_one():
    assert typed_phone("0100 000 0001") == ("201000000001", "01000000001")
    assert typed_phone("201000000001") == ("201000000001",)
    for typed in ("", "+", "20", "Clinic 0100 000 0001", "6 October", "a@b.example"):
        assert typed_phone(typed) == (), typed


# ---- Archived, and opened last ---------------------------------------------------------------------------------------

def test_an_archived_client_is_hidden_unless_asked_for(db, reader):
    _client(db, "Example Active", phone="0100 000 0001")
    old = _client(db, "Example Old", phone="0100 000 0001", archived_at=NOW)
    assert reader.post(f"/api/clients/{old.id}/opened").status_code == 204
    for typed in ("example", "0100 000 0001"):
        assert _names(reader, typed) == ["Example Active"]
        found = _search(reader, typed, include_archived=True)["clients"]
        assert {c["name"]: c["archived"] for c in found} == {"Example Active": False, "Example Old": True}
    assert _names(reader) == [] and _names(reader, include_archived=True) == ["Example Old"]


def test_with_no_text_each_person_gets_the_clients_they_opened_last(db, app, hrflow, reader):  # noqa: F811
    ids = [_client(db, f"Example {n}").id for n in range(search.MOST_RECENT + 2)]
    assert _names(reader) == []
    for client_id in [*ids, ids[3]]:
        assert reader.post(f"/api/clients/{client_id}/opened").status_code == 204
    other = _signed_in(app, hrflow, OTHER)
    assert _names(other) == [] == _names(other, "   ")
    assert other.post(f"/api/clients/{ids[0]}/opened").status_code == 204
    found = _search(reader)
    assert [c["name"] for c in found["clients"]] == [f"Example {n}" for n in (3, 6, 5, 4, 2)]
    assert _names(other) == ["Example 0"]
    assert _names(other, "example")[0] == "Example 0" and _names(reader, "example")[0] == "Example 3"


def test_opening_is_kept_once_per_person_and_never_moves_back(db):
    client = _client(db, "Example")
    later = dt.datetime(2100, 1, 1, tzinfo=dt.timezone.utc)
    db.add(RecentClient(person_id="u-1001", client_id=client.id, opened_at=later))
    db.commit()
    audited = db.scalar(select(func.count()).select_from(AuditLog))
    assert api.mark_opened(db, "u-1001", client.id) and not api.mark_opened(db, "u-1001", str(uuid.uuid4()))
    db.commit()
    assert db.execute(select(RecentClient.opened_at)).scalars().all() == [later]
    assert db.scalar(select(func.count()).select_from(AuditLog)) == audited


# ---- Who may ask -----------------------------------------------------------------------------------------------------

def test_a_person_without_the_permission_is_refused(db, app, hrflow):  # noqa: F811
    client = _client(db, "Example")
    calls = [("/api/clients/search", {"text": "example"}), (f"/api/clients/{client.id}/opened", None),
             (f"/api/clients/{uuid.uuid4()}/opened", None)]
    signed_out = _browser(app)
    signed_out.headers["Origin"] = TEST_ORIGIN
    refused = _signed_in(app, hrflow, NO_CLIENTS)
    for path, body in calls:
        assert signed_out.post(path, json=body).status_code == 401
        answer = refused.post(path, json=body)
        assert (answer.status_code, answer.json()) == (403, {"detail": "no access"})
    allowed = _signed_in(app, hrflow, READER)
    for path, body in calls:
        assert allowed.post(path, json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert db.scalar(select(func.count()).select_from(RecentClient)) == 0


def test_opening_an_unknown_client_is_not_found(reader):
    for client_id in (uuid.uuid4(), "x", "%00"):
        r = reader.post(f"/api/clients/{client_id}/opened")
        assert (r.status_code, r.json()) == (404, {"detail": "not found"})


# ---- The typed text stays out of logs and errors ---------------------------------------------------------------------

def test_the_typed_text_is_in_no_log_and_no_error(db, app, reader, monkeypatch):  # noqa: F811
    _client(db, "Secretive Example", phone="0100 000 0077")
    stream = io.StringIO()
    configure_logging("support", "DEBUG", stream)
    try:
        assert _names(reader, "Secretive") == ["Secretive Example"]
        assert _names(reader, "0100 000 0077") == ["Secretive Example"]
        assert reader.post("/api/clients/search?text=ignored", json={}).json()["clients"] == []
        long = "Secretive" * 40
        wrong = [reader.post("/api/clients/search", json=body) for body in (
            {"text": long}, {"text": ["Secretive"]}, "Secretive", {"text": "Secretive", "include_archived": "Secretive"})]
        wrong.append(reader.post("/api/clients/search", content='{"text": "Secretive', headers={
            "Content-Type": "application/json"}))
        wrong.append(reader.post("/api/clients/search", content='{"text": "Secretive \\ud800"}', headers={
            "Content-Type": "application/json"}))
        for r in wrong:
            assert r.status_code == 422 and "Secretive" not in r.text and r.json()["detail"][0]["msg"], r.text

        # The database refuses the query: its error holds the query and the typed text.
        monkeypatch.setattr(search, "MOST_FOUND", -1)
        failing = TestClient(app, base_url=TEST_ORIGIN, raise_server_exceptions=False, cookies=reader.cookies)
        r = failing.post("/api/clients/search", json={"text": "Secretive"}, headers={"Origin": TEST_ORIGIN})
        assert r.status_code == 500 and "Secretive" not in r.text
    finally:
        configure_logging("support")
    logged = stream.getvalue()
    entries = [json.loads(line) for line in logged.splitlines()]
    requests = [e for e in entries if e.get("event") == "request"]
    assert {e["path"] for e in requests} == {"/api/clients/search"} and len(requests) == 10
    # A body that is no JSON at all is refused before the session is read, so that one line names nobody.
    assert [e["actor"]["person_id"] for e in requests if "actor" in e] == [READER["public_id"]] * 9
    assert any("DataError" in e.get("error", "") or "OperationalError" in e.get("error", "") or
               "ProgrammingError" in e.get("error", "") for e in entries)
    for typed in ("ecretive", "1000000077", "000 0077", "ignored"):
        assert typed not in logged, typed


# ---- 5,000 clients ---------------------------------------------------------------------------------------------------

@pytest.fixture()
def many(owner):
    """5,000 made-up clients with two contacts each, written as the models would clean them."""
    kinds, places = ("Hospital", "Clinic", "Radiology Center", "Dental House"), ("Nile", "Delta", "Oasis", "Harbor", "Cedar")
    clients, contacts = [], []
    for n in range(5000):
        name, name_ar = f"{places[n % 5]} {n:04} {kinds[n % 4]}", f"مستشفى المثال {n:04}"
        client_id, phone = str(uuid.uuid4()), f"+20 100 {n:07}"
        clients.append(dict(id=client_id, name=name, name_ar=name_ar, legal_name=f"{name} LLC", city="Cairo", phone=phone,
                            name_clean=clean_name(name), name_ar_clean=clean_name(name_ar),
                            legal_name_clean=clean_name(f"{name} LLC"), phone_clean=clean_phone(phone)))
        for main in (True, False):
            phone = f"+20 1{1 if main else 2}0 {n:07}"
            contacts.append(dict(id=str(uuid.uuid4()), client_id=client_id, name=f"Person {n:04}", is_main=main,
                                 phone=phone, phone_clean=clean_phone(phone)))
    with owner.begin() as c:
        c.execute(insert(Client.__table__), clients)
        c.execute(insert(ClientContact.__table__), contacts)
    with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM ANALYZE clients.client, clients.client_contact"))
    return clients


TYPED = {"a": 4750, "clinic": 1250, "nile 0005 hospital": 0, "nile 0020 hospital": 1, "المثال": 5000, "المثال 0042": 1,
         "0120 000 0042": 1, "0100": 5000, "nothing like it": 0, " ".join("abcdefghijklmnopqrstuvwxyz" * 4): 0}


def test_an_answer_takes_less_than_half_a_second_with_5000_clients(many, db, app, hrflow):  # noqa: F811
    """The best of five tries, through the whole API, so that a short pause of a busy machine does not fail it."""
    browser = _signed_in(app, hrflow, READER)
    for client in many[:50]:
        api.mark_opened(db, READER["public_id"], client["id"])
    db.commit()
    for typed, total in {**TYPED, "": 5}.items():
        tries = []
        for _ in range(5):
            r = browser.post("/api/clients/search", json={"text": typed})
            assert r.status_code == 200 and r.json()["total"] == total, (typed, r.json()["total"])
            tries.append(r.elapsed.total_seconds())
            if tries[-1] < 0.5:
                break
        assert min(tries) < 0.5, (typed, tries)


def test_the_search_can_use_the_indexes(many, db):
    """With whole-table reads made expensive, so that the answer does not depend on the size of the test data."""
    db.execute(text("SET LOCAL enable_seqscan = off"))

    def plan(typed: str) -> str:
        query = search.matches(typed).compile(db.connection(), compile_kwargs={"literal_binds": True})
        return "\n".join(db.connection().exec_driver_sql(f"EXPLAIN {query}".replace("%", "%%"), ()).scalars())

    by_name, by_phone = plan("nile 0020"), plan("0120 000 0042")
    assert "ix_client_search" in by_name and "Seq Scan" not in by_name
    assert "ix_client_search" in by_phone and "ix_client_contact_phone_clean" in by_phone and "Seq Scan" not in by_phone


def test_the_duplicate_named_is_the_one_that_matched_best(db, reader):  # noqa: F811
    """CON-12: two duplicates moved into one client. The one that is named must be the one whose rank put it there."""
    right = _client(db, "Example Harbour")
    for number, name in (("1", "Sample West Wing"), ("2", "Sample West")):
        _client(db, name, id=f"00000000-0000-4000-8000-00000000000{number}", moved_to_id=right.id,
                archived_at=dt.datetime.now(dt.timezone.utc))
    for typed in ("Sample West", "Sample West Wing"):
        assert [c["moved_from"] for c in _search(reader, typed)["clients"]] == [typed]
