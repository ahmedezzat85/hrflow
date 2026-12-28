"""Reliable messages between the services (MSG-1): the envelope, the contracts and the outbox.

A message is written to the producer's outbox table in the same transaction as the change that caused it, so a
change is never saved without its message, nor a message without its change. A worker delivers it later (MSG-1c).

platform_kit holds no tables: each service declares its own outbox table from OutboxColumns.
"""
import datetime as dt
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from functools import lru_cache

from jsonschema import Draft202012Validator
from sqlalchemy import JSON, BigInteger, Column, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import declared_attr

from platform_kit import context

CONTRACTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contracts")

PENDING, DELIVERED, PARKED = "pending", "delivered", "parked"


class ContractError(ValueError):
    """The message does not match its contract. The receiver refuses it; the producer never sends it.

    It names the contract, the field and the rule that failed, never the refused value, so it is safe to log."""

    def __init__(self, contract: str, field: str, rule: str):
        self.contract, self.field, self.rule = contract, field, rule
        super().__init__(f"{contract}: {field}: {rule}")


@lru_cache(maxsize=None)
def _validator(name: str) -> Draft202012Validator:
    path = os.path.join(CONTRACTS_DIR, f"{name}.json")
    if not os.path.exists(path):
        raise ContractError("(none)", "type", "no contract for this type and version")
    with open(path, encoding="utf-8") as fh:
        schema = json.load(fh)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def known_contracts() -> list[str]:
    return sorted(f[:-5] for f in os.listdir(CONTRACTS_DIR) if f.endswith(".json") and f != "envelope.v1.json")


def example(name: str) -> dict:
    """The example message of a contract, for the tests of both services: a whole message with made-up data."""
    with open(os.path.join(CONTRACTS_DIR, "examples", f"{name}.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _check(name: str, data: dict) -> None:
    errors = sorted(_validator(name).iter_errors(data), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        where = "/".join(str(p) for p in first.path) or "(root)"
        if first.validator == "required" and isinstance(first.instance, dict):
            # The missing names come from the contract, not from the message
            missing = [k for k in first.validator_value if k not in first.instance]
            where = "/".join([*(str(p) for p in first.path), missing[0]]) if missing else where
        raise ContractError(name, where, str(first.validator))


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


@dataclass(frozen=True)
class Envelope:
    type: str
    schema_version: int
    producer: str
    record_id: str
    record_version: int
    payload: dict
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    occurred_at: str = field(default_factory=lambda: _utcnow().isoformat().replace("+00:00", "Z"))
    correlation_id: str = field(default_factory=lambda: context.correlation_id() or context.new_correlation_id())

    def validate(self) -> "Envelope":
        data = asdict(self)
        _check("envelope.v1", data)
        _check(f"{self.type}.v{self.schema_version}", self.payload)
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Envelope":
        if not isinstance(data, dict):
            raise ContractError("envelope.v1", "(root)", "type")
        _check("envelope.v1", data)
        try:
            envelope = cls(**data)
        except TypeError:  # the contract allows fields this code does not know: refuse, without naming them
            raise ContractError("envelope.v1", "(root)", "additionalProperties") from None
        return envelope.validate()


class OutboxColumns:
    """Columns of an outbox table. Use: `class Outbox(OutboxColumns, Base): __tablename__ = ...`.
    Works on PostgreSQL and on SQLite (HRFlow's tests)."""

    id = Column(String(36), primary_key=True)                     # the message id
    type = Column(String(100), nullable=False)
    schema_version = Column(Integer, nullable=False)
    destination = Column(String(32), nullable=False)               # the service that receives it
    record_id = Column(String(100), nullable=False)
    record_version = Column(BigInteger, nullable=False)
    correlation_id = Column(String(64), nullable=False)
    occurred_at = Column(String(40), nullable=False)               # as sent, so the envelope is exact on resend
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    state = Column(String(16), nullable=False, default=PENDING)
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False)
    last_error = Column(Text)                                      # short reason, never the payload
    delivered_at = Column(DateTime(timezone=True))
    parked_at = Column(DateTime(timezone=True))

    @declared_attr
    def __table_args__(cls):
        schema = getattr(cls, "__outbox_schema__", None)
        index = Index(f"ix_{cls.__tablename__}_due", "state", "next_attempt_at")
        return (index, {"schema": schema}) if schema else (index,)

    def envelope(self, producer: str) -> Envelope:
        return Envelope(
            id=self.id, type=self.type, schema_version=self.schema_version, producer=producer,
            record_id=self.record_id, record_version=self.record_version, payload=self.payload,
            occurred_at=self.occurred_at, correlation_id=self.correlation_id,
        )


def enqueue(session, outbox_model, envelope: Envelope, destination: str):
    """Adds the message to the outbox in the caller's transaction. Nothing is sent until that transaction commits."""
    envelope.validate()
    now = _utcnow()
    row = outbox_model(
        id=envelope.id, type=envelope.type, schema_version=envelope.schema_version, destination=destination,
        record_id=envelope.record_id, record_version=envelope.record_version,
        correlation_id=envelope.correlation_id, occurred_at=envelope.occurred_at, payload=envelope.payload,
        created_at=now, state=PENDING, attempts=0, next_attempt_at=now,
    )
    session.add(row)
    return row


# --- Receiving (MSG-1b) -------------------------------------------------------------------------------------------

APPLIED, STALE, DUPLICATE = "applied", "stale", "duplicate"


def record_kind(message_type: str) -> str:
    """Messages about one record share one version order: `customer.created` and `customer.archived` are both
    about a `customer`."""
    return message_type.split(".", 1)[0]


class InboxColumns:
    """Every message id received, stored in the same transaction as its effect. Use with a service's Base."""

    message_id = Column(String(36), primary_key=True)
    type = Column(String(100), nullable=False)
    producer = Column(String(32), nullable=False)
    record_id = Column(String(100), nullable=False)
    record_version = Column(BigInteger, nullable=False)
    outcome = Column(String(16), nullable=False)                   # applied or stale
    received_at = Column(DateTime(timezone=True), nullable=False)

    @declared_attr
    def __table_args__(cls):
        schema = getattr(cls, "__outbox_schema__", None)
        return {"schema": schema} if schema else {}


class RecordVersionColumns:
    """The newest version applied per record, so an older message that arrives late changes nothing."""

    producer = Column(String(32), primary_key=True)
    kind = Column(String(64), primary_key=True)
    record_id = Column(String(100), primary_key=True)
    version = Column(BigInteger, nullable=False)

    @declared_attr
    def __table_args__(cls):
        schema = getattr(cls, "__outbox_schema__", None)
        return {"schema": schema} if schema else {}


def lock_record_version(session, versions_model, producer: str, kind: str, record_id: str):
    """The version row of one record, made when missing (version 0) and locked until the caller's transaction ends.
    `receive` holds it while it applies a message, so work that must not miss a message about the record takes the
    same lock and reads the version last applied."""
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    key = dict(producer=producer, kind=kind, record_id=record_id)
    try:
        with session.begin_nested():
            session.add(versions_model(**key, version=0))
    except IntegrityError:
        pass  # someone created it first; it is locked below either way
    stmt = select(versions_model).filter_by(**key).with_for_update().execution_options(populate_existing=True)
    return session.execute(stmt).scalar_one()


def receive(session, inbox_model, versions_model, envelope: Envelope, handler) -> str:
    """Applies a message at most once, in the caller's transaction, and returns what happened.

    - The same message again: `duplicate`, nothing changes.
    - A message older than one already applied for the same record: `stale`, nothing changes; its id is kept.
    - Otherwise `handler(session, envelope)` runs and the record's version moves forward: `applied`.
    The caller commits. Two copies arriving at the same moment are serialised by the database.
    """
    from sqlalchemy.exc import IntegrityError

    envelope.validate()
    now = _utcnow()
    try:
        with session.begin_nested():
            session.add(inbox_model(
                message_id=envelope.id, type=envelope.type, producer=envelope.producer,
                record_id=envelope.record_id, record_version=envelope.record_version, outcome=APPLIED,
                received_at=now,
            ))
    except IntegrityError:
        return DUPLICATE
    inbox_row = session.get(inbox_model, envelope.id)

    current = lock_record_version(session, versions_model, envelope.producer, record_kind(envelope.type),
                                  envelope.record_id)
    if envelope.record_version <= current.version:
        inbox_row.outcome = STALE
        session.flush()
        return STALE
    handler(session, envelope)
    current.version = envelope.record_version
    session.flush()
    return APPLIED
