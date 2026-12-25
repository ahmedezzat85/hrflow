"""Sending messages from the Support service. Call `send` inside the transaction that makes the change."""
from platform_kit.messages import Envelope, enqueue

from app.service.models import Outbox

PRODUCER = "support"
DESTINATIONS = {"hrflow"}


def send(session, *, type: str, schema_version: int, record_id: str, record_version: int, payload: dict,
         destination: str = "hrflow") -> Outbox:
    if destination not in DESTINATIONS:
        raise ValueError(f"unknown destination {destination!r}")
    envelope = Envelope(type=type, schema_version=schema_version, producer=PRODUCER, record_id=str(record_id),
                        record_version=record_version, payload=payload)
    return enqueue(session, Outbox, envelope, destination)
