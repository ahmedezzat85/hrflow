"""MSG-3c: Support's copies of HRFlow's products, staff and public holidays. Only messages change them. Made-up data."""
import io
import subprocess
import sys
import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from platform_kit import context, messages
from platform_kit.logs import make_handler
from platform_kit.messages import APPLIED, DUPLICATE, STALE, Envelope, receive
from platform_kit.service_auth import ServiceVerifier
from app.clients.models import ProductRef, ProductSetting
from app.config import Settings
from app.main import create_app
from app.service import inbox, internal
from app.service.models import AuditLog, HolidayRef, Inbox, RecordVersion, StaffRef
from app.service.session import make_session_factory
from tests.origins import TEST_ORIGIN
from tests.test_inbox import HR_PUB, hrflow

REF = {"product.changed": ProductRef, "staff.changed": StaffRef}


@pytest.fixture()
def client(app_engine):
    verifier = ServiceVerifier("support", {"hrflow-1": ("hrflow", HR_PUB)}, internal.ALLOWED)
    settings = Settings(environment="test", public_origin=TEST_ORIGIN, database_url="unused", migration_database_url="",
                        app_role="x")
    return TestClient(create_app(settings, app_engine, verifier), raise_server_exceptions=False)


@pytest.fixture()
def sessions(app_engine):
    return make_session_factory(app_engine)


@pytest.fixture()
def holiday_version(migrated, sessions):
    """The tests share one database and the list has one record id: gives each test numbers above those used before."""
    with sessions() as s:
        return (s.scalar(select(RecordVersion.version).where(RecordVersion.kind == "holidays")) or 0) + 10


def _message(kind, version=1, record_id=None, **content):
    """The contract example with a new id, and with the given content."""
    example = messages.example(f"{kind}.v1")
    return Envelope.from_dict(example | {
        "id": str(uuid.uuid4()), "record_version": version, "payload": example["payload"] | content,
        "record_id": record_id or ("holidays" if kind == "holidays.changed" else str(uuid.uuid4()))})


def _post(client, envelope):
    return client.post("/internal/v1/messages", json=envelope.to_dict(), headers=hrflow.headers("support"))


def _outcome(client, envelope):
    answer = _post(client, envelope)
    assert answer.status_code == 200, answer.text
    return answer.json()["outcome"]


def _copy(sessions, envelope):
    with sessions() as s:
        row = s.get(REF[envelope.type], envelope.record_id)
        last = row.product_type if envelope.type == "product.changed" else row.email
        return row.name, last, row.is_active, row.version


def _holidays(sessions):
    with sessions() as s:
        rows = s.scalars(select(HolidayRef).order_by(HolidayRef.first_day, HolidayRef.name)).all()
        return [(r.name, r.first_day.isoformat(), r.last_day.isoformat(), r.version) for r in rows]


def _day(name, first, last=None):
    return {"name": name, "first_day": first, "last_day": last or first}


# ---- products and staff ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind, last", [("product.changed", "license"), ("staff.changed", "mona@example.test")])
def test_a_copy_is_added_changed_and_marked_inactive(client, sessions, kind, last):
    first = _message(kind, 1)
    name = first.payload["name"]
    assert _outcome(client, first) == APPLIED  # an unknown record is added
    assert _copy(sessions, first) == (name, last, True, 1)
    assert _outcome(client, _message(kind, 2, first.record_id, name="New Name")) == APPLIED
    assert _copy(sessions, first) == ("New Name", last, True, 2)
    assert _outcome(client, _message(kind, 3, first.record_id, name="New Name", active=False)) == APPLIED
    assert _copy(sessions, first) == ("New Name", last, False, 3)  # it stays, marked inactive
    assert _outcome(client, _message(kind, 5, first.record_id)) == APPLIED  # active again; a number may be missing
    assert _copy(sessions, first) == (name, last, True, 5)


@pytest.mark.parametrize("kind", REF)
def test_a_repeat_and_an_older_message_change_nothing(client, sessions, kind):
    newest = _message(kind, 4, name="Newest")
    assert _outcome(client, newest) == APPLIED
    for envelope, outcome in ((newest, DUPLICATE),
                              (_message(kind, 3, newest.record_id, name="Old", active=False), STALE),
                              (_message(kind, 4, newest.record_id, name="Same version"), STALE)):
        assert _outcome(client, envelope) == outcome
        name, _last, active, version = _copy(sessions, newest)
        assert (name, active, version) == ("Newest", True, 4)


@pytest.mark.parametrize("kind", REF)
@pytest.mark.parametrize("known", [False, True])
def test_two_messages_at_the_same_moment(client, sessions, kind, known):
    """The newer one wins, whichever comes first, also when the record is not known yet."""
    record_id = str(uuid.uuid4())
    if known:
        assert _outcome(client, _message(kind, 1, record_id)) == APPLIED
    pair = [_message(kind, 2, record_id, name="Older"), _message(kind, 3, record_id, name="Newer")]
    outcomes = _at_once(sessions, pair)
    assert outcomes[1] == APPLIED and outcomes[0] in (APPLIED, STALE)
    name, _last, _active, version = _copy(sessions, pair[1])
    assert (name, version) == ("Newer", 3)


def _at_once(sessions, envelopes):
    outcomes, barrier = {}, threading.Barrier(len(envelopes))

    def deliver(n, envelope):
        token = context.set_actor(context.Actor(kind="service", service="hrflow"))
        try:
            with sessions() as s:
                barrier.wait(10)
                outcomes[n] = receive(s, Inbox, RecordVersion, envelope, inbox.HANDLERS[(envelope.type, 1)])
                s.commit()
        finally:
            context.reset_actor(token)

    threads = [threading.Thread(target=deliver, args=pair) for pair in enumerate(envelopes)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert len(outcomes) == len(envelopes), outcomes
    return outcomes


def test_a_message_never_touches_our_settings_of_a_product(client, sessions):
    product, other = _message("product.changed"), _message("product.changed")
    assert [_outcome(client, m) for m in (product, other)] == [APPLIED, APPLIED]
    token = context.set_actor(context.Actor(kind="person", person_id="u-1001"))
    with sessions() as s:
        s.add(ProductSetting(product_id=product.record_id, is_supported=True, included_in_subscription=True,
                             invoice_as_product_id=other.record_id))
        s.commit()
    context.reset_actor(token)
    assert _outcome(client, _message("product.changed", 2, product.record_id, name="Renamed", active=False)) == APPLIED
    with sessions() as s:
        row = s.get(ProductSetting, product.record_id)
        assert (row.is_supported, row.included_in_subscription, row.invoice_as_product_id, row.version) == (
            True, True, other.record_id, 1)


def test_a_product_with_empty_values_is_kept_as_sent(client, sessions):
    product = _message("product.changed", name="", code="", type="")
    assert _outcome(client, product) == APPLIED
    assert _copy(sessions, product) == ("", "", True, 1)


def test_two_products_may_swap_codes(client, sessions):
    a, b = _message("product.changed", code="A-1"), _message("product.changed", code="B-1")
    for envelope in (a, b, _message("product.changed", 2, a.record_id, code="B-1"),
                     _message("product.changed", 2, b.record_id, code="A-1")):
        assert _outcome(client, envelope) == APPLIED
    with sessions() as s:
        assert [s.get(ProductRef, m.record_id).code for m in (a, b)] == ["B-1", "A-1"]


# ---- holidays --------------------------------------------------------------------------------------------------------

def test_a_list_replaces_the_whole_old_list(client, sessions, holiday_version):
    v = holiday_version
    example = _message("holidays.changed", v)
    assert _outcome(client, example) == APPLIED
    assert _holidays(sessions) == [("Example Day", "2027-01-07", "2027-01-07", v),
                                   ("عيد تجريبي", "2027-03-20", "2027-03-22", v)]
    twice = [_day("Example Day", "2027-01-07"), _day("Twin Day", "2027-05-01"), _day("Twin Day", "2027-05-01")]
    assert _outcome(client, _message("holidays.changed", v + 1, holidays=twice)) == APPLIED
    twin = ("Twin Day", "2027-05-01", "2027-05-01", v + 1)
    expected = [("Example Day", "2027-01-07", "2027-01-07", v + 1), twin, twin]
    assert _holidays(sessions) == expected
    assert _outcome(client, example) == DUPLICATE
    assert _outcome(client, _message("holidays.changed", v)) == STALE
    assert _holidays(sessions) == expected
    assert _outcome(client, _message("holidays.changed", v + 2, holidays=[])) == APPLIED
    assert _holidays(sessions) == []
    assert _outcome(client, _message("holidays.changed", v + 1)) == STALE  # the version outlives the empty list
    assert _holidays(sessions) == []


def test_the_audit_shows_only_the_holidays_that_changed(client, sessions, holiday_version):
    assert _outcome(client, _message("holidays.changed", holiday_version)) == APPLIED
    newer = _message("holidays.changed", holiday_version + 1, holidays=[_day("Example Day", "2027-01-07"),
                                                                        _day("New Day", "2027-06-01")])
    assert _outcome(client, newer) == APPLIED
    with sessions() as s:
        last = s.scalars(select(AuditLog).where(AuditLog.entity == "service.holiday_ref")
                         .order_by(AuditLog.id.desc()).limit(2)).all()
    assert sorted((r.action, (r.changes["name"]["new"] or r.changes["name"]["old"])) for r in last) == [
        ("delete", "عيد تجريبي"), ("insert", "New Day")]


def test_two_lists_at_the_same_moment_are_never_mixed(sessions, holiday_version):
    pair = [_message("holidays.changed", holiday_version + n, holidays=[_day(f"List {n}", f"2027-0{n}-01"),
                                                                        _day(f"List {n}", f"2027-0{n}-02")])
            for n in (1, 2)]
    assert _at_once(sessions, pair)[1] == APPLIED
    assert _holidays(sessions) == [("List 2", f"2027-02-0{d}", f"2027-02-0{d}", holiday_version + 2) for d in (1, 2)]


@pytest.mark.parametrize("wrong, reason", [
    (_day("Secret Wrong Day", "2027-02-30"), "holiday 2 has a date that does not exist"),
    (_day("Secret Wrong Day", "2027-05-02", "2027-05-01"), "holiday 2 ends before it starts"),
])
def test_a_list_that_cannot_be_stored_leaves_the_old_one_and_is_reported(
        client, sessions, holiday_version, caplog, wrong, reason):
    assert _outcome(client, _message("holidays.changed", holiday_version)) == APPLIED
    before = _holidays(sessions)
    bad = _message("holidays.changed", holiday_version + 1, holidays=[_day("Fine Day", "2027-04-01"), wrong])
    answer = _post(client, bad)
    assert answer.status_code == 422  # HRFlow parks it with an alert instead of trying again for a day
    assert answer.json() == {"detail": "message cannot be stored"}
    [record] = [r for r in caplog.records if getattr(r, "event", "") == "message_not_stored"]
    assert record.levelname == "ERROR" and bad.id in record.getMessage() and reason in record.getMessage()
    assert "Secret" not in caplog.text and "2027-02-30" not in caplog.text
    assert _holidays(sessions) == before
    with sessions() as s:
        assert s.get(Inbox, bad.id) is None  # not marked as received
    good = _message("holidays.changed", holiday_version + 2, holidays=[_day("Fine Day", "2027-04-01")])
    assert _outcome(client, good) == APPLIED  # the corrected list needs no other step
    assert _holidays(sessions) == [("Fine Day", "2027-04-01", "2027-04-01", holiday_version + 2)]


def test_a_holiday_list_under_another_record_id_is_refused(client, sessions, holiday_version, caplog):
    """Its versions would be counted apart, so an older list could replace a newer one."""
    current = _message("holidays.changed", holiday_version)
    assert _outcome(client, current) == APPLIED
    before = _holidays(sessions)
    other = _message("holidays.changed", holiday_version + 1, "secret_list", holidays=[_day("Other Day", "2027-04-01")])
    assert _post(client, other).status_code == 422
    assert "the record id is not the one of the holiday list" in caplog.text and "secret_list" not in caplog.text
    assert _holidays(sessions) == before
    with sessions() as s:
        assert s.get(Inbox, other.id) is None
        versions = s.execute(select(RecordVersion.record_id, RecordVersion.version)
                             .where(RecordVersion.kind == "holidays")).all()
    assert versions == [("holidays", holiday_version)]
    assert _outcome(client, _message("holidays.changed", holiday_version + 1, holidays=[])) == APPLIED


# ---- logs, audit and registration ------------------------------------------------------------------------------------

def test_no_name_or_email_in_the_logs_and_the_audit(client, sessions, caplog):
    with caplog.at_level("DEBUG"):
        first = _message("staff.changed", name="Salma Private", email="salma.private@example.test")
        assert _outcome(client, first) == APPLIED
        assert _outcome(client, _message("staff.changed", 2, first.record_id, name="Salma Secret")) == APPLIED
        assert _post(client, _message("staff.changed", 3, "x" * 65, name="Salma Private")).status_code == 500
    assert "message staff.changed applied" in caplog.text
    with sessions() as s:
        rows = s.scalars(select(AuditLog).where(AuditLog.entity_id == first.record_id)).all()
    assert [(r.action, r.actor_service) for r in rows] == [("insert", "hrflow"), ("update", "hrflow")]
    out = io.StringIO()
    handler = make_handler("support", out)
    for record in caplog.records:
        if not record.name.startswith("sqlalchemy"):
            handler.handle(record)
    for text_ in (out.getvalue(), str([r.changes for r in rows])):
        assert "salma" not in text_.lower(), text_


def test_every_module_registers_its_own_handlers():
    """In a new process, as a command or the web service starts: loading twice is fine, and no module is forgotten."""
    code = ("from app.registry import load_message_handlers as load; load(); load()\n"
            "from app.service.inbox import HANDLERS\n"
            "print(sorted((kind, h.__module__) for (kind, _v), h in HANDLERS.items()))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == str([
        ("access.changed", "app.service.sign_in"), ("billing.state", "app.contracts.handlers"),
        ("holidays.changed", "app.service.handlers"),
        ("platform.ping", "app.service.inbox"), ("product.changed", "app.clients.handlers"),
        ("staff.changed", "app.service.handlers")])


def test_a_message_type_has_one_handler():
    with pytest.raises(RuntimeError, match="two handlers"):
        inbox.register("platform.ping", 1)(lambda session, envelope: None)
    assert inbox.HANDLERS[("platform.ping", 1)] is inbox._ping
