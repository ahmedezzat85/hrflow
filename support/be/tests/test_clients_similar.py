"""Similar clients (CLI-3a): the hint shown while a client is added. Made-up data only."""
import io
import json
import random
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select, text

from platform_kit.db import make_engine
from platform_kit.logs import configure_logging
from platform_kit.names import clean_name

from app.clients import similar
from app.clients.models import Client, ClientContact
from app.clients.search_text import clean_phone, phone_to_compare, tax_number_to_compare
from app.service.models import AuditLog
from app.service.session import make_session_factory
from tests.origins import TEST_ORIGIN
from tests.test_clients_search import NO_CLIENTS, NOW, READER, _client, _signed_in, db, owner  # noqa: F401  (fixtures)
from tests.test_sign_in import _browser, app, hrflow, sign_in  # noqa: F401  (fixtures)

WRITER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c3a1", name="Writer Example",
              permissions=["contracts.client.read", "contracts.client.write"])
URL = "/api/clients/similar"


@pytest.fixture()
def writer(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, WRITER)


def _similar(browser, name="", **kw) -> list[str]:
    r = browser.post(URL, json={"name": name} | kw)
    assert r.status_code == 200, r.text
    return [c["name"] for c in r.json()["clients"]]


# ---- Names -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("saved, typed", [
    ("Al Nour Clinic", "Al Noor Clinic"), ("Al Nour Clinic", "al-noor"), ("Al Nour Clinic", "Alnour Clinics"),
    ("Al Nour Clinic", "Nour"), ("Makka", "Mekka"), ("مستشفى النور", "نوور"), ("Healthcare Center", "Health Care Center"), ("Example Radiology Center", "exampel radiolgy center"), ("Sunrise Hospital", "Sun Rise"),
    ("Al Noor Specialized Hospital", "Al Noor"), ("Al Noor Clinic", "Al Noor Clinic Tanta"), ("Medical Center", "MEDICAL CENTRE"),
    ("مستشفى النور", "مستشفي النور"), ("مستشفى النور", "نور"), ("نور", "مستشفى النور"), ("مستشفى النور", "مستشفى النوور"),
    ("مركز المثال للأشعة", "مركز المثل للاشعه"), ("المثال", "المثل"), ("عيادة الأمل", "عِيَادَة الامـــل"), ("مركز المثال ٥", "مركز المثال 5"),
])
def test_other_spellings_of_a_name_are_similar(db, writer, saved, typed):
    _client(db, saved)
    _client(db, "Harbor Line Dental House", name_ar="بيت المرفأ للأسنان")
    assert _similar(writer, typed) == [saved]


@pytest.mark.parametrize("saved, typed", [
    ("Al Amal Radiology Center", "Al Noor Radiology Center"), ("Cedar Hospital", "Delta Hospital"), ("Cedar Hospital", "Hospital"),
    ("Al Noha Clinic", "Al Noor Clinic"), ("North Valley Hospital", "South Valley Hospital"), ("Health Unit 14", "Health Unit 15"),
    ("مستشفى الأمل", "مستشفى النور"), ("مركز الأمل للأشعة", "مركز النور للأشعة"), ("مستشفى الأمل", "مستشفى"), ("مركز المثال ٥", "مركز المثال ٦"),
])
def test_a_common_word_or_another_number_makes_no_similar_client(db, writer, saved, typed):
    _client(db, saved)
    assert _similar(writer, typed) == []


@pytest.mark.parametrize("saved", [
    ["Hospital", "Eye Hospital", "New Hospital", "Dental Hospital", "General Hospital", "Private Hospital", "Cedar Hospital"],
    ["مستشفى", "مستشفى خاص", "مستشفى عام", "مستشفى دولي", "مستشفى عيون", "مستشفى أسنان", "مستشفى الأرز"]])
def test_a_name_of_only_common_words_is_similar_only_to_all_of_it(db, writer, saved):
    for name in saved:
        _client(db, name)
    for typed in saved:
        assert _similar(writer, typed) == [typed]
    assert _similar(writer, f"{saved[0]} {saved[1]} {saved[2]}") == []
    assert _similar(writer, saved[1].split()[1 if saved[0] == "مستشفى" else 0]) == []


def _changed(word: str, letter: str) -> set[str]:
    """The word with one letter replaced, added, left out, or two neighbours swapped, at every place."""
    places = range(len(word))
    return ({word[:i] + letter + word[i + 1:] for i in places} | {word[:i] + letter + word[i:] for i in range(len(word) + 1)}
            | {word[:i] + word[i + 1:] for i in places}
            | {word[:i] + word[i + 1] + word[i] + word[i + 2:] for i in places if i + 1 < len(word)})


@pytest.mark.parametrize("word, letter, saved", [
    ("nor", "x", "Nor Hospital"), ("nour", "x", "Al-Nour Specialized Hospital"), ("makka", "e", "Makka Hospital"),
    ("harbor", "x", "Harbor"), ("sheikha", "x", "The Sheikha Radiology Center"), ("mansoura", "x", "Mansoura Eye Hospital"),
    ("alexandretta", "x", "Alexandretta Clinic"), ("نور", "و", "مستشفى النور"), ("شفاء", "ي", "دار الشفاء للأشعة"),
    ("منصورة", "س", "مستشفى المنصورة الدولي"), ("إسكندرية", "ن", "الإسكندرية")])
def test_the_database_step_loses_no_close_word(db, writer, word, letter, saved):
    """Every word with one change that the comparison calls close must also come through the first step."""
    _client(db, saved)
    word = clean_name(word)
    close = [w for w in sorted(_changed(word, letter)) if similar.compare(similar.telling(w), similar.telling(word))]
    assert len(close) > len(word)
    for typed in close:
        assert _similar(writer, typed) == [saved], typed


def test_two_other_letters_in_a_long_word_are_found(db, writer):
    _client(db, "Mansoura Eye Hospital")
    for typed in ("mxnsouxa", "xansxura", "mansxurx"):
        assert _similar(writer, typed) == ["Mansoura Eye Hospital"], typed


def test_every_typed_name_is_compared_with_every_saved_one(db, writer):
    _client(db, "First Example", name_ar="مستشفى النور", legal_name="Cedar Gate LLC")
    for body in ({"name": "مستشفى النور"}, {"name_ar": "النور"}, {"legal_name": "Cedar Gate"}, {"name": "Cedar Gate Hospital"}):
        assert _similar(writer, **body) == ["First Example"], body


def test_signs_and_empty_fields_are_harmless(db, writer):
    _client(db, "100% Plain_Clinic")
    for typed in ("", "  ", "%", "_", "\\", "-", "\0", "'", "...", "%%%%"):
        assert _similar(writer, typed) == [], typed
    assert _similar(writer, "100% plain_clinic\0") == ["100% Plain_Clinic"]
    _client(db, "+++")
    assert _similar(writer, "+++") == ["+++"]


# ---- Phone and tax number --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("saved", ["+20 3 123 4567", "03 123 4567", "31234567"])
@pytest.mark.parametrize("typed", ["+20 3 123 4567", "0020 3 123 4567", "031234567", "31234567", "٠٣١٢٣٤٥٦٧"])
def test_the_same_phone_is_found_and_part_of_it_is_not(db, writer, saved, typed):
    _client(db, "Own Number", phone=saved)
    _client(db, "Zeta", contacts=[dict(name="Main Person", phone=saved), dict(name="Same Person", phone=saved)])
    _client(db, "Left Person", contacts=[dict(name="Left Person", phone=saved, archived_at=NOW)])
    _client(db, "Longer Number", phone="+20 10 3123 4567")
    assert _similar(writer, phone=typed) == ["Own Number", "Zeta"]
    assert _similar(writer, phone="1234567") == []


def test_the_same_tax_number_is_found_in_any_writing(db, writer):
    _client(db, "Example", tax_number="100-200-300")
    _client(db, "Other", tax_number="100-200-301")
    for typed in ("100200300", "100 200 300", "١٠٠-٢٠٠-٣٠٠"):
        assert _similar(writer, tax_number=typed) == ["Example"], typed


def test_leading_zeros_are_part_of_a_tax_number(db, writer):
    _client(db, "Example", tax_number="000-001-234")
    _client(db, "Other", tax_number="1234")
    _client(db, "Small", tax_number="000000043")
    for typed, name in {"000-001-234": "Example", "000001234": "Example", "٠٠٠٠٠١٢٣٤": "Example", "000000043": "Small"}.items():
        assert _similar(writer, tax_number=typed) == [name], typed
    assert tax_number_to_compare("00012") == "00012" and tax_number_to_compare("0012") is None


def test_a_stand_in_for_a_number_is_no_number(db, writer):
    phones = ["01", "00000000000", "+20", "11111111111"]
    for n, (phone, tax) in enumerate(zip(phones, ("N/A", "000-000-000", "0", "00001"), strict=True)):
        _client(db, f"Own {n}", phone=phone, tax_number=tax)
        _client(db, f"Contact {n}", contacts=[dict(name="Main Person", phone=phone)])
    typed = [p for phone in ("1", "00000000000", "1111111111", "12", "") for p in (
        phone, f"0{phone}", f"20{phone}", f"+20 {phone}", f"0020{phone}", f"00200{phone}", f"+20 (0) {phone}")]
    for phone in [*typed, "٠١", "٠٠٢٠١", "-"]:
        assert phone_to_compare(phone) is None and _similar(writer, phone=phone) == [], phone
    for tax in ("n/a", "000000000", "00001", "0", "1234", "٠٠٠٠٠٠", "-"):
        assert tax_number_to_compare(tax) is None and _similar(writer, tax_number=tax) == [], tax
    assert (phone_to_compare("19001"), phone_to_compare("+20 100 000 0001")) == ("19001", "201000000001")
    assert tax_number_to_compare("12-345") == "12345" and phone_to_compare(None) is None


# ---- Order and limit -------------------------------------------------------------------------------------------------

def test_the_closest_come_first_and_weaker_ones_never_push_them_out(db, writer):
    for n in range(similar.MOST_SIMILAR):
        _client(db, f"Al Noor Branch{'abcde'[n]}")
        _client(db, f"Al Nour Clinic {'abcde'[n]}")
    _client(db, "Al Nour Clinic")
    _client(db, "Zeta Phone", phone="0100 000 0001")
    _client(db, "Zeta Tax", tax_number="100-200-300")
    _client(db, "Zeta Name", legal_name="Al Noor Clinic")
    typed = dict(phone="0100 000 0001", tax_number="100200300")
    first = _similar(writer, "Al Noor Clinic", **typed)
    assert first[:4] == ["Zeta Phone", "Zeta Tax", "Zeta Name", "Al Nour Clinic"] and len(first) == similar.MOST_SIMILAR
    assert all(_similar(writer, "Al Noor Clinic", **typed) == first for _ in range(3))
    assert _similar(writer, "Al Noor Clinic")[:2] == ["Zeta Name", "Al Nour Clinic"]


def test_among_the_same_number_the_same_name_comes_first(db, writer):
    for n in range(similar.MOST_SIMILAR):
        _client(db, f"Alpha {'abcde'[n]}", phone="0100 000 0001")
    _client(db, "Zeta Clinic", phone="0100 000 0001")
    assert _similar(writer, "Zeta Clinic", phone="0100 000 0001")[0] == "Zeta Clinic"


def test_the_answer_holds_the_hint_and_no_more_and_archived_clients_are_marked(db, writer):
    old = _client(db, "Al Nour Clinic", name_ar="عيادة النور", city="Tanta", phone="0100 000 0001", tax_number="100-200-300",
                  archived_at=NOW)
    new = _client(db, "Al Nour Hospital")
    before = db.scalar(select(func.count()).select_from(AuditLog))
    assert writer.post(URL, json={"name": "Al Noor Clinic"}).json() == {"clients": [
        {"id": old.id, "name": "Al Nour Clinic", "city": "Tanta", "archived": True},
        {"id": new.id, "name": "Al Nour Hospital", "city": None, "archived": False}]}
    assert db.scalar(select(func.count()).select_from(AuditLog)) == before


# ---- Who may ask, and what stays out of logs -------------------------------------------------------------------------

def test_only_a_person_who_may_add_clients_gets_an_answer(db, app, hrflow):  # noqa: F811
    _client(db, "Example")
    signed_out = _browser(app)
    signed_out.headers["Origin"] = TEST_ORIGIN
    assert signed_out.post(URL, json={"name": "Example"}).status_code == 401
    for person in (READER, NO_CLIENTS):
        r = _signed_in(app, hrflow, person).post(URL, json={"name": "Example"})
        assert (r.status_code, r.json()) == (403, {"detail": "no access"})
    allowed = _signed_in(app, hrflow, WRITER)
    assert allowed.post(URL, json={"name": "Example"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert _similar(allowed, "Example") == ["Example"]


def test_the_typed_text_is_in_no_log_and_no_error(db, app, writer, monkeypatch):  # noqa: F811
    typed = dict(name="Secretive", name_ar="سري", legal_name="Secretive LLC", tax_number="987-654-321", phone="0100 000 0077")
    stream = io.StringIO()
    configure_logging("support", "DEBUG", stream)
    try:
        assert _similar(writer, **typed) == []
        for field in typed:
            r = writer.post(URL, json=typed | {field: "Secretive" * 40})
            assert r.status_code == 422 and "Secretive" not in r.text and r.json()["detail"][0]["loc"] == ["body", field]
        # The database refuses the query: its error holds the typed text.
        monkeypatch.setattr(similar, "CANDIDATE_NAME", "no number")
        failing = TestClient(app, base_url=TEST_ORIGIN, raise_server_exceptions=False, cookies=writer.cookies)
        assert failing.post(URL, json=typed, headers={"Origin": TEST_ORIGIN}).status_code == 500
        monkeypatch.setattr(similar, "CANDIDATE_NAME", 0.4)
        monkeypatch.setattr(similar, "candidates", lambda names: text("CAST(:t AS int) = 1").bindparams(t=names[0]))
        r = failing.post(URL, json=typed, headers={"Origin": TEST_ORIGIN})
        assert r.status_code == 500 and "ecretive" not in r.text
    finally:
        configure_logging("support")
    logged = stream.getvalue()
    assert "DataError" in logged and logged.count('"event": "request"') == 8
    for value in ("ecretive", "سري", "\\u0633", "987-654-321", "987654321", "1000000077", "000 0077"):
        assert value not in logged, value


# ---- The database ----------------------------------------------------------------------------------------------------

def test_the_limits_do_not_stay_on_a_connection_used_again(db, migrated):
    _client(db, "Example Clinic")
    engine = make_engine(migrated.app_url, pool_size=1, max_overflow=0)
    limits = text("SELECT pg_backend_pid(), show_limit(), current_setting('enable_seqscan')")
    try:
        with engine.connect() as c:
            before = c.execute(limits).one()
        with make_session_factory(engine)() as session:
            assert similar.find_similar(session, name="Exampel Clinic")
            inside = session.execute(limits).one()
        with engine.connect() as c:
            assert c.execute(limits).one() == before
    finally:
        engine.dispose()
    assert (round(inside[1], 2), inside[2]) == (similar.CANDIDATE_NAME, "off")
    assert (round(before[1], 2), before[2]) == (0.3, "on")


def test_the_database_reads_arabic_letters(db, pg):
    """pg_trgm asks the language setting of the database what a letter is. With the plain "C" setting it finds nothing in
    Arabic. This database is created as in deploy/test/postgres-init: from the server's template, with no setting named."""
    assert len(db.scalar(select(func.show_trgm(clean_name("مستشفى النور"))))) == 13
    named = db.execute(text("SELECT datname, datcollate, datctype FROM pg_database WHERE datname IN (:own, 'template1')"),
                       {"own": pg.name}).all()
    assert len({tuple(row[1:]) for row in named}) == 1 and named[0].datctype not in ("C", "POSIX")


# ---- 5,000 clients ---------------------------------------------------------------------------------------------------

KINDS = (("Hospital", "مستشفى {}"), ("Clinic", "عيادة {}"), ("Radiology Center", "مركز {} للأشعة"),
         ("International Dental Center", "المركز الدولي {} للأسنان"))


def _made_up_words(letters: str, vowels: str, count: int) -> list[str]:
    rnd = random.Random(3)
    words = dict.fromkeys("".join(rnd.choice(letters) + rnd.choice(vowels) for _ in range(4)) for _ in range(count * 2))
    return list(words)[:count]


@pytest.fixture(scope="module")
def names() -> list[tuple[str, str]]:
    english = _made_up_words("bdfgklmnprstvz", "aeiou", 5000)
    arabic = _made_up_words("بتجحدرسصطعفقكلمن", "اوي", 5000)
    return [(f"Al {en.title()} {KINDS[n % 4][0]}", KINDS[n % 4][1].format("ال" + ar))
            for n, (en, ar) in enumerate(zip(english, arabic, strict=True))]


@pytest.fixture()
def crowd(owner, names):  # noqa: F811
    clients, contacts = [], []
    for n, (name, name_ar) in enumerate(names):
        client_id, phone, legal = str(uuid.uuid4()), f"+20 100 {n:07}", f"{name} LLC"
        clients.append(dict(id=client_id, name=name, name_ar=name_ar, legal_name=legal, phone=phone, name_clean=clean_name(name),
                            name_ar_clean=clean_name(name_ar), legal_name_clean=clean_name(legal), phone_clean=clean_phone(phone),
                            tax_number_clean=f"{n:09}"))
        for kind in (1, 2):
            phone = f"+20 1{kind}0 {n:07}"
            contacts.append(dict(id=str(uuid.uuid4()), client_id=client_id, name=f"Person {n}", phone=phone,
                                 phone_clean=clean_phone(phone)))
    with owner.begin() as c:
        c.execute(insert(Client.__table__), clients)
        c.execute(insert(ClientContact.__table__), contacts)
    with owner.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM ANALYZE clients.client, clients.client_contact"))


def test_common_words_do_not_flood_the_list_and_the_answer_is_quick(crowd, names, writer):
    """The best of five tries, through the whole API, so that a short pause of a busy machine does not fail it."""
    long = " ".join(f"{w}{w}" for w in _made_up_words("bdfgk", "aeiou", 28))[:255]
    asked = [(dict(name=n), []) for kind, kind_ar in KINDS for n in (kind, kind_ar.format(""), f"Al Xyqwj {kind}",
                                                                     kind_ar.format("الظغذث"))]
    asked += [(dict(name=names[7][0]), [names[7][0]]), (dict(name=names[8][1]), [names[8][0]]),
              (dict(name="x", phone="0120 000 0042", tax_number="000000043"), [names[42][0], names[43][0]]),
              (dict(name=long, name_ar=long[::-1], legal_name=long.upper()), [])]
    for body, wanted in asked:
        tries = []
        for _ in range(5):
            r = writer.post(URL, json=body)
            found = [c["name"] for c in r.json()["clients"]]
            tries.append(r.elapsed.total_seconds())
            if tries[-1] < 0.5:
                break
        if len(body) == 3 and "phone" in body:
            assert sorted(found) == sorted(wanted)
        else:
            assert found[:1] == wanted, body
        assert min(tries) < 0.5, (body, tries)


def test_the_indexes_are_used(crowd, names, db):  # noqa: F811
    numbers = similar._same_number("201200000042", "000000043")

    def plan(query) -> str:
        sql = query.compile(db.connection(), compile_kwargs={"literal_binds": True})
        return "\n".join(db.connection().exec_driver_sql(f"EXPLAIN {sql}", ()).scalars())

    similar.find_similar(db, name="Example")  # the plans below are made with the settings it leaves in this transaction
    by_name = plan(select(Client.id).where(similar.candidates([clean_name(names[7][0]), clean_name(names[8][1])])))
    assert "ix_client_search" in by_name and "Seq Scan" not in by_name
    for query, index in zip(numbers, ("ix_client_search", "ix_client_contact_phone_clean", "ix_client_tax_number_clean"),
                            strict=True):
        assert index in plan(query) and "Seq Scan" not in plan(query), index
