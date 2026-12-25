"""MSG-1a: a message is stored with the change that caused it, in the same transaction, and matches its contract."""
import json
import os
import uuid

import pytest
from sqlalchemy import Column, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase

from platform_kit import context, messages
from platform_kit.messages import ContractError, Envelope
from app.service import messages as support_messages
from app.service.audit import Rule
from app.service.models import Outbox
from app.service.session import make_session_factory


class DemoBase(DeclarativeBase):
    pass


class Thing(DemoBase):
    __tablename__ = "outbox_demo"
    __table_args__ = {"schema": "service"}
    id = Column(String(36), primary_key=True, info={"audit": Rule.KEY})
    name = Column(String(50), info={"audit": Rule.VALUE})


@pytest.fixture(scope="module")
def demo_table(migrated):
    owner = create_engine(migrated.owner_url)
    DemoBase.metadata.create_all(owner)
    yield
    DemoBase.metadata.drop_all(owner)
    owner.dispose()


@pytest.fixture()
def sessions(app_engine, demo_table):
    token = context.set_actor(context.Actor(kind="person", person_id="u-1"))
    yield make_session_factory(app_engine)
    context.reset_actor(token)


def _ping(session, record_id, note="hello"):
    return support_messages.send(session, type="platform.ping", schema_version=1, record_id=record_id,
                                 record_version=1, payload={"note": note})


def test_the_message_is_saved_with_the_change(sessions):
    rid = str(uuid.uuid4())
    with sessions() as s:
        s.add(Thing(id=rid, name="made-up"))
        row = _ping(s, rid)
        s.commit()
        saved = s.scalars(select(Outbox).where(Outbox.record_id == rid)).one()
    assert saved.id == row.id and saved.state == "pending" and saved.attempts == 0
    env = saved.envelope("support").validate()
    assert set(env.to_dict()) == {"id", "type", "schema_version", "producer", "occurred_at", "record_id",
                                  "record_version", "correlation_id", "payload"}


def test_a_rolled_back_change_leaves_no_message(sessions):
    rid = str(uuid.uuid4())
    with sessions() as s:
        s.add(Thing(id=rid, name="made-up"))
        _ping(s, rid)
        s.flush()
        s.rollback()
        assert s.scalars(select(Outbox).where(Outbox.record_id == rid)).all() == []
        assert s.get(Thing, rid) is None


def test_a_message_that_breaks_its_contract_is_never_stored(sessions):
    with sessions() as s:
        with pytest.raises(ContractError, match="note"):
            support_messages.send(s, type="platform.ping", schema_version=1, record_id="r", record_version=1,
                                  payload={"note": "x" * 201})
        with pytest.raises(ContractError, match="no contract"):
            support_messages.send(s, type="platform.unknown", schema_version=1, record_id="r", record_version=1,
                                  payload={})
        with pytest.raises(ContractError):
            support_messages.send(s, type="platform.ping", schema_version=1, record_id="r", record_version=0,
                                  payload={"note": "x"})
        with pytest.raises(ValueError, match="destination"):
            support_messages.send(s, type="platform.ping", schema_version=1, record_id="r", record_version=1,
                                  payload={"note": "x"}, destination="nowhere")
        assert len(s.new) == 0


def test_the_message_carries_the_request_correlation_id(sessions):
    token = context.set_correlation_id("corr-from-request-01")
    try:
        with sessions() as s:
            row = _ping(s, "r-corr")
            assert row.correlation_id == "corr-from-request-01"
            s.rollback()
    finally:
        context.reset_correlation_id(token)


def test_envelope_round_trip_and_refusals():
    env = Envelope(type="platform.ping", schema_version=1, producer="hrflow", record_id="42", record_version=3,
                   payload={"note": "x"}).validate()
    again = Envelope.from_dict(json.loads(json.dumps(env.to_dict())))
    assert again == env
    bad = env.to_dict() | {"extra": 1}
    with pytest.raises(ContractError):
        Envelope.from_dict(bad)
    with pytest.raises(ContractError):
        Envelope.from_dict(env.to_dict() | {"producer": "someone"})
    with pytest.raises(ContractError):
        Envelope.from_dict("not an object")


def test_every_contract_file_is_a_valid_schema_named_by_type_and_version():
    for name in messages.known_contracts():
        stem, version = name.rsplit(".v", 1)
        assert version.isdigit(), name
        with open(os.path.join(messages.CONTRACTS_DIR, f"{name}.json"), encoding="utf-8") as fh:
            assert json.load(fh)["$id"] == name
        messages._validator(name)
