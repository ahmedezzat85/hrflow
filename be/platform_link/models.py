"""Outbox, inbox and newest-version tables for messages between HRFlow and other company services.

The columns match platform_kit's OutboxColumns, InboxColumns and RecordVersionColumns (checked by
tests/test_platform_link.py). They are declared here so HRFlow does not need platform_kit to start.
"""
from sqlalchemy import JSON, BigInteger, Column, DateTime, Index, Integer, String, Text

from db import Base


class PlatformOutbox(Base):
    __tablename__ = "platform_outbox"
    __table_args__ = (Index("ix_platform_outbox_due", "state", "next_attempt_at"),)

    id = Column(String(36), primary_key=True)
    type = Column(String(100), nullable=False)
    schema_version = Column(Integer, nullable=False)
    destination = Column(String(32), nullable=False)
    record_id = Column(String(100), nullable=False)
    record_version = Column(BigInteger, nullable=False)
    correlation_id = Column(String(64), nullable=False)
    occurred_at = Column(String(40), nullable=False)
    payload = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    state = Column(String(16), nullable=False, default="pending")
    attempts = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False)
    last_error = Column(Text)
    delivered_at = Column(DateTime(timezone=True))
    parked_at = Column(DateTime(timezone=True))

    def envelope(self, producer: str):
        from platform_kit.messages import Envelope

        return Envelope(id=self.id, type=self.type, schema_version=self.schema_version, producer=producer,
                        record_id=self.record_id, record_version=self.record_version, payload=self.payload,
                        occurred_at=self.occurred_at, correlation_id=self.correlation_id)


class PlatformInbox(Base):
    __tablename__ = "platform_inbox"

    message_id = Column(String(36), primary_key=True)
    type = Column(String(100), nullable=False)
    producer = Column(String(32), nullable=False)
    record_id = Column(String(100), nullable=False)
    record_version = Column(BigInteger, nullable=False)
    outcome = Column(String(16), nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False)


class PlatformRecordVersion(Base):
    __tablename__ = "platform_record_version"

    producer = Column(String(32), primary_key=True)
    kind = Column(String(64), primary_key=True)
    record_id = Column(String(100), primary_key=True)
    version = Column(BigInteger, nullable=False)
