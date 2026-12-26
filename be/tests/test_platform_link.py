"""MSG-1d: the link to the Support service. Off by default and invisible; when on, signed messages flow both ways
once. Made-up data only."""
import contextlib
import datetime as dt
import logging
import uuid

import pytest

pytest.importorskip("platform_kit")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from platform_kit import messages as kit  # noqa: E402
from platform_kit.delivery import Delivered, HttpSender, Refused, Worker  # noqa: E402
from platform_kit.service_auth import ServiceSigner, ServiceVerifier  # noqa: E402
from platform_link import link, worker as link_worker  # noqa: E402
from platform_link.models import PlatformInbox, PlatformOutbox, PlatformRecordVersion  # noqa: E402


def _keys():
    k = Ed25519PrivateKey.generate()
    return (
        k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
    )


SUPPORT_KEY, SUPPORT_PUB = _keys()
OTHER_KEY, OTHER_PUB = _keys()
support = ServiceSigner("support", "support-1", SUPPORT_KEY)


def _columns(table):
    return {c.name: (type(c.type).__name__, c.nullable, c.primary_key) for c in table.columns}


@pytest.mark.parametrize("model,mixin", [(PlatformOutbox, kit.OutboxColumns), (PlatformInbox, kit.InboxColumns),
                                         (PlatformRecordVersion, kit.RecordVersionColumns)])
def test_tables_match_the_shared_library(model, mixin):
    from sqlalchemy.orm import DeclarativeBase

    class B(DeclarativeBase):
        pass

    ref = type("Ref", (mixin, B), {"__tablename__": "ref"})
    assert _columns(model.__table__) == _columns(ref.__table__)


def test_off_by_default_and_no_internal_routes(app_client):
    from config import Config

    assert Config.PLATFORM_LINK_ENABLED is False
    import main

    assert not [r for r in main.app.routes if getattr(r, "path", "").startswith("/internal")]
    assert app_client.get("/internal/v1/ping", headers=support.headers("hrflow")).status_code == 404


def test_turning_it_on_without_trusted_keys_refuses_to_start(monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    monkeypatch.setattr(Config, "PLATFORM_TRUSTED_KEYS_FILE", "")
    with pytest.raises(RuntimeError, match="PLATFORM_TRUSTED_KEYS_FILE"):
        Config.validate()


def test_the_worker_refuses_to_run_while_the_link_is_off():
    with pytest.raises(SystemExit, match="PLATFORM_LINK_ENABLED"):
        link_worker.main(["--once"])


@pytest.fixture()
def sessions(tmp_path):
    from db import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'link.db'}")
    Base.metadata.create_all(engine, tables=[PlatformOutbox.__table__, PlatformInbox.__table__,
                                             PlatformRecordVersion.__table__])
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    engine.dispose()


@pytest.fixture()
def receiver(sessions):
    @contextlib.contextmanager
    def session_context():
        s = sessions()
        try:
            yield s
        finally:
            s.close()

    verifier = ServiceVerifier("hrflow", {"support-1": ("support", SUPPORT_PUB), "other-1": ("reports", OTHER_PUB)},
                               link.ALLOWED)
    app = FastAPI()
    app.include_router(link.build_router(verifier, session_context))
    return TestClient(app)


def _env(**kw):
    base = dict(type="platform.ping", schema_version=1, producer="support", record_id=str(uuid.uuid4()),
                record_version=1, payload={"note": "made-up"})
    base.update(kw)
    return kit.Envelope(**base)


def test_ping_needs_a_trusted_identity(receiver):
    ok = receiver.get("/internal/v1/ping", headers=support.headers("hrflow", person_id="u-1"))
    assert ok.status_code == 200 and ok.json() == {"service": "hrflow", "caller": "support", "person": "u-1"}
    assert receiver.get("/internal/v1/ping").status_code == 401
    other = ServiceSigner("reports", "other-1", OTHER_KEY)
    assert receiver.get("/internal/v1/ping", headers=other.headers("hrflow")).status_code == 403
    wrong_audience = support.headers("support")
    assert receiver.get("/internal/v1/ping", headers=wrong_audience).status_code == 401


def test_a_message_from_support_is_applied_once(receiver, sessions):
    env = _env()
    post = lambda e: receiver.post("/internal/v1/messages", json=e.to_dict(), headers=support.headers("hrflow"))  # noqa: E731
    assert post(env).json()["outcome"] == "applied"
    assert post(env).json()["outcome"] == "duplicate"
    older = _env(record_id=env.record_id, record_version=1)
    assert post(older).json()["outcome"] == "stale"
    with sessions() as s:
        assert len(s.scalars(select(PlatformInbox)).all()) == 2


def test_bad_or_foreign_messages_are_refused(receiver):
    h = support.headers("hrflow")
    assert receiver.post("/internal/v1/messages", json={"x": 1}, headers=h).status_code == 422
    assert receiver.post("/internal/v1/messages", json=_env(producer="hrflow").to_dict(), headers=h).status_code == 403
    unknown = dict(_env().to_dict(), type="platform.unknown")
    assert receiver.post("/internal/v1/messages", json=unknown, headers=h).status_code == 422


def test_send_stores_the_message_with_the_change_and_validates_it(sessions):
    with sessions() as s:
        row = link.send(s, type="platform.ping", schema_version=1, record_id="r-1", record_version=1,
                        payload={"note": "made-up"})
        s.commit()
        assert s.get(PlatformOutbox, row.id).state == "pending"
        with pytest.raises(kit.ContractError):
            link.send(s, type="platform.ping", schema_version=1, record_id="r", record_version=1,
                      payload={"note": "x" * 201})
        with pytest.raises(ValueError):
            link.send(s, type="platform.ping", schema_version=1, record_id="r", record_version=1,
                      payload={"note": "x"}, destination="elsewhere")


def test_end_to_end_hrflow_outbox_to_a_receiver_once(sessions, receiver):
    """HRFlow's outbox, the worker and the signed call, received by the same link code (posing as Support)."""
    with sessions() as s:
        # addressed to "hrflow", so the signed audience is the receiver's name
        mid = kit.enqueue(s, PlatformOutbox, _env(), "hrflow").id
        s.commit()
    clock = lambda: dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=1)  # noqa: E731
    sender = HttpSender({"hrflow": "http://testserver"}, support, client=receiver)
    w = Worker(sessions, PlatformOutbox, "support", sender, clock=clock)
    assert w.run_once().delivered == 1
    with sessions() as s:
        assert s.get(PlatformOutbox, mid).state == "delivered"
        assert s.get(PlatformInbox, mid) is not None


def test_worker_command_parks_resends_and_cleans_up(sessions, monkeypatch):
    # Patch the settings the worker reads: other tests reload the config module, which makes a new Config class.
    Config = link_worker.Config

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    with sessions() as s:
        mid = link.send(s, type="platform.ping", schema_version=1, record_id="r-1", record_version=1,
                        payload={"note": "made-up"}).id
        s.commit()
    assert link_worker.main(["--once"], sender=lambda e, d: Refused("HTTP 422"), session_factory=sessions) == 0
    with sessions() as s:
        assert s.get(PlatformOutbox, mid).state == "parked"
    assert link_worker.main(["--resend", mid], session_factory=sessions) == 0
    assert link_worker.main(["--once"], sender=lambda e, d: Delivered(), session_factory=sessions) == 0
    with sessions() as s:
        assert s.get(PlatformOutbox, mid).state == "delivered"
    assert link_worker.main(["--cleanup"], session_factory=sessions) == 0
    monkeypatch.setattr(Config, "PLATFORM_SUPPORT_URL", "")
    with pytest.raises(SystemExit, match="PLATFORM_SUPPORT_URL"):
        link_worker.main(["--once"], session_factory=sessions)


def test_migration_adds_the_three_tables_and_nothing_else(tmp_path, monkeypatch):
    """Production was built before these tables, so they are removed after 0093 to look like it (on a brand-new
    database migration 0013 already creates every model's table, and 0094 then leaves them alone)."""
    from alembic import command
    from alembic.config import Config as AlembicConfig
    from sqlalchemy import text
    import config as hr_config

    names = {"platform_outbox", "platform_inbox", "platform_record_version"}
    url = f"sqlite:///{tmp_path / 'mig.db'}"
    monkeypatch.setattr(hr_config.Config, "DATABASE_URL", url)
    cfg = AlembicConfig("alembic.ini")
    command.upgrade(cfg, "0093_vendor_default_taxable")
    engine = create_engine(url)
    with engine.begin() as c:
        for name in names:
            c.execute(text(f"DROP TABLE IF EXISTS {name}"))
    before = set(inspect(engine).get_table_names())
    command.upgrade(cfg, "0094_platform_link_tables")
    assert set(inspect(engine).get_table_names()) - before == names
    command.downgrade(cfg, "0093_vendor_default_taxable")
    assert set(inspect(engine).get_table_names()) == before
    command.upgrade(cfg, "head")
    engine.dispose()


def test_a_refused_message_logs_the_rule_but_never_the_value(receiver):
    h = support.headers("hrflow")
    body = dict(_env().to_dict(), payload={"note": "jane.doe-refused-value " * 20})
    records = []
    catch = logging.Handler()
    catch.emit = records.append
    link.log.addHandler(catch)  # HRFlow's loggers do not pass records up to the root logger
    was_disabled, link.log.disabled = link.log.disabled, False  # the migration test's alembic log set-up turns it off
    try:
        r = receiver.post("/internal/v1/messages", json=body, headers=h)
    finally:
        link.log.removeHandler(catch)
        link.log.disabled = was_disabled
    assert r.status_code == 422 and "jane.doe-refused-value" not in r.text
    logged = "\n".join(rec.getMessage() for rec in records)
    assert "jane.doe-refused-value" not in logged
    assert "contract platform.ping.v1, field note, rule maxLength" in logged
