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
    """The message does not match its contract. The receiver refuses it; the producer never sends it."""


@lru_cache(maxsize=None)
def _validator(name: str) -> Draft202012Validator:
    path = os.path.join(CONTRACTS_DIR, f"{name}.json")
    if not os.path.exists(path):
        raise ContractError(f"no contract {name}")
    with open(path, encoding="utf-8") as fh:
        schema = json.load(fh)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def known_contracts() -> list[str]:
    return sorted(f[:-5] for f in os.listdir(CONTRACTS_DIR) if f.endswith(".json") and f != "envelope.v1.json")


def _check(name: str, data: dict) -> None:
    errors = sorted(_validator(name).iter_errors(data), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        where = "/".join(str(p) for p in first.path) or "(root)"
        raise ContractError(f"{name}: {where}: {first.message[:200]}")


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
            raise ContractError("a message must be a JSON object")
        _check("envelope.v1", data)
        return cls(**data).validate()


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
