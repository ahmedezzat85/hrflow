"""MSG-1b: repeats and late messages change nothing; malformed or foreign messages are refused."""
import threading
import uuid

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase

from platform_kit import context
from platform_kit.messages import APPLIED, DUPLICATE, STALE, Envelope, receive
from platform_kit.service_auth import ServiceSigner, ServiceVerifier
from app.config import Settings
from app.main import create_app
from app.service import inbox, internal
from app.service.audit import Rule
from app.service.models import AuditLog, Inbox, RecordVersion
from app.service.session import make_session_factory
from tests.origins import TEST_ORIGIN


def _keys():
    k = Ed25519PrivateKey.generate()
    return (
        k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
    )


HR_KEY, HR_PUB = _keys()
hrflow = ServiceSigner("hrflow", "hrflow-1", HR_KEY)


class DemoBase(DeclarativeBase):
    pass


class Copy(DemoBase):
    """A made-up local copy of an HRFlow record."""

    __tablename__ = "inbox_demo"
    __table_args__ = {"schema": "service"}
    record_id = Column(String(100), primary_key=True, info={"audit": Rule.KEY})
    name = Column(String(100), info={"audit": Rule.VALUE})
    applied = Column(Integer, nullable=False, default=0, info={"audit": Rule.VALUE})


def _apply(session, env: Envelope):
    row = session.get(Copy, env.record_id) or Copy(record_id=env.record_id, applied=0)
    row.name = env.payload["note"]
    row.applied = (row.applied or 0) + 1
    session.add(row)


@pytest.fixture(scope="module")
def demo_table(migrated):
    owner = create_engine(migrated.owner_url)
    DemoBase.metadata.create_all(owner)
    yield
    DemoBase.metadata.drop_all(owner)
    owner.dispose()


@pytest.fixture()
def handlers(monkeypatch):
    monkeypatch.setitem(inbox.HANDLERS, ("platform.ping", 1), _apply)


@pytest.fixture()
def client(app_engine, demo_table, handlers):
    verifier = ServiceVerifier("support", {"hrflow-1": ("hrflow", HR_PUB)}, internal.ALLOWED)
    settings = Settings(environment="test", public_origin=TEST_ORIGIN, database_url="unused", migration_database_url="", app_role="x")
    return TestClient(create_app(settings, app_engine, verifier))


def _env(record_id, version, note, producer="hrflow"):
    return Envelope(type="platform.ping", schema_version=1, producer=producer, record_id=record_id,
                    record_version=version, payload={"note": note})


def _post(client, env, person=None):
    body = env.to_dict() if isinstance(env, Envelope) else env
    return client.post("/internal/v1/messages", json=body, headers=hrflow.headers("support", person_id=person))


def _copy(app_engine, record_id):
    with make_session_factory(app_engine)() as s:
        return s.get(Copy, record_id)


def test_a_message_is_applied_once_even_if_sent_again(client, app_engine):
    rid = f"cust-{uuid.uuid4()}"
    env = _env(rid, 1, "Made-up Clinic")
    assert _post(client, env).json()["outcome"] == APPLIED
    assert _post(client, env).json()["outcome"] == DUPLICATE
    assert _copy(app_engine, rid).applied == 1


def test_an_older_message_arriving_late_changes_nothing(client, app_engine):
    rid = f"cust-{uuid.uuid4()}"
    assert _post(client, _env(rid, 2, "New name")).json()["outcome"] == APPLIED
    assert _post(client, _env(rid, 1, "Old name")).json()["outcome"] == STALE
    assert _post(client, _env(rid, 2, "Same version, other message")).json()["outcome"] == STALE
    copy = _copy(app_engine, rid)
    assert copy.name == "New name" and copy.applied == 1
    assert _post(client, _env(rid, 3, "Newer")).json()["outcome"] == APPLIED
    assert _copy(app_engine, rid).name == "Newer"


def test_versions_are_kept_per_record(client, app_engine):
    a, b = f"cust-{uuid.uuid4()}", f"cust-{uuid.uuid4()}"
    assert _post(client, _env(a, 5, "A")).json()["outcome"] == APPLIED
    assert _post(client, _env(b, 1, "B")).json()["outcome"] == APPLIED


def test_the_change_is_audited_with_the_service_and_the_person(client, app_engine):
    rid = f"cust-{uuid.uuid4()}"
    _post(client, _env(rid, 1, "Audited"), person="u-2002")
    with make_session_factory(app_engine)() as s:
        row = s.scalars(select(AuditLog).where(AuditLog.entity_id == rid)).one()
    assert (row.actor_kind, row.actor_service, row.actor_person_id) == ("service", "hrflow", "u-2002")


def test_the_receiver_keeps_the_senders_tracking_id(client, app_engine):
    rid = f"cust-{uuid.uuid4()}"
    env = _env(rid, 1, "Tracked")
    r = _post(client, env)
    assert r.json()["outcome"] == APPLIED
    assert r.headers["x-correlation-id"] != env.correlation_id  # the request itself has its own id
    with make_session_factory(app_engine)() as s:
        row = s.scalars(select(AuditLog).where(AuditLog.entity_id == rid)).one()
    assert row.correlation_id == env.correlation_id


@pytest.mark.parametrize(
    "body, status",
    [
        ({"not": "a message"}, 422),
        (_env("r", 1, "x").to_dict() | {"payload": {"note": 5}}, 422),
        (_env("r", 1, "x").to_dict() | {"type": "platform.unknown"}, 422),
        (_env("r", 1, "x", producer="support").to_dict(), 403),  # HRFlow pretending to be another producer
    ],
    ids=["not-an-envelope", "bad-payload", "unknown-type", "wrong-producer"],
)
def test_bad_messages_are_refused_and_change_nothing(client, app_engine, body, status):
    assert _post(client, body).status_code == status
    with make_session_factory(app_engine)() as s:
        assert s.get(Inbox, body.get("id", "none")) is None


def test_a_message_without_a_service_identity_is_refused(client):
    assert client.post("/internal/v1/messages", json=_env("r", 1, "x").to_dict()).status_code == 401


def test_a_failing_handler_leaves_no_trace_so_the_sender_retries(client, app_engine, monkeypatch):
    def boom(session, env):
        session.add(Copy(record_id=env.record_id, name="half", applied=1))
        session.flush()
        raise RuntimeError("handler failed")

    monkeypatch.setitem(inbox.HANDLERS, ("platform.ping", 1), boom)
    env = _env(f"cust-{uuid.uuid4()}", 1, "x")
    c = TestClient(client.app, raise_server_exceptions=False)
    assert _post(c, env).status_code == 500
    with make_session_factory(app_engine)() as s:
        assert s.get(Inbox, env.id) is None and s.get(Copy, env.record_id) is None
    monkeypatch.setitem(inbox.HANDLERS, ("platform.ping", 1), _apply)
    assert _post(c, env).json()["outcome"] == APPLIED


def test_two_copies_at_the_same_moment_apply_once(app_engine, demo_table):
    """Two workers deliver the same message at once: the database lets only one apply it."""
    env = _env(f"cust-{uuid.uuid4()}", 1, "race")
    sessions = make_session_factory(app_engine)
    outcomes, barrier = [], threading.Barrier(2)

    def deliver():
        token = context.set_actor(context.Actor(kind="service", service="hrflow"))
        try:
            with sessions() as s:
                barrier.wait()
                outcomes.append(receive(s, Inbox, RecordVersion, env, _apply))
                s.commit()
        finally:
            context.reset_actor(token)

    threads = [threading.Thread(target=deliver) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert sorted(outcomes) == [APPLIED, DUPLICATE]
    assert _copy(app_engine, env.record_id).applied == 1


@pytest.mark.parametrize("payload, field, rule", [
    ({"note": "jane.doe-refused-value " * 20}, "note", "maxLength"),
    ({"note": ["jane.doe-refused-value"]}, "note", "type"),
    ({"note": "ok", "extra": "jane.doe-refused-value"}, "(root)", "additionalProperties"),
])
def test_a_refused_message_logs_the_rule_but_never_the_value(client, caplog, payload, field, rule):
    body = _env("r", 1, "x").to_dict() | {"payload": payload}
    with caplog.at_level("WARNING"):
        r = client.post("/internal/v1/messages", json=body, headers=hrflow.headers("support"))
    assert r.status_code == 422
    assert "jane.doe-refused-value" not in r.text
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "jane.doe-refused-value" not in logged
    assert f"contract platform.ping.v1, field {field}, rule {rule}" in logged


def test_an_envelope_with_unknown_fields_logs_no_value(client, caplog):
    body = _env("r", 1, "x").to_dict() | {"jane.doe-refused-key": "jane.doe-refused-value"}
    with caplog.at_level("WARNING"):
        assert client.post("/internal/v1/messages", json=body, headers=hrflow.headers("support")).status_code == 422
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "jane.doe-refused" not in logged
    assert "contract envelope.v1, field (root), rule additionalProperties" in logged
