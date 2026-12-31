"""Tables of the desk module for installed systems (SYS-1a).

- **A system stores no client id.** It names the client's product line, and the client, site and product are read from
  there, so moving a duplicate client (CON-12) takes its systems along and rewrites nothing here.
- **The current version is not stored.** It is worked out from the history.
- **History is add-only.** The runtime login cannot change or delete `version_record`; a mistake is fixed by a
  correction. A system cannot be deleted either.
"""
import datetime as dt
import uuid

from sqlalchemy import (CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text,
                        UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.service.audit import Rule

NORMAL, KNOWN_FAULT, UNSUPPORTED = "normal", "known_fault", "unsupported"
RELEASE_STATES = (NORMAL, KNOWN_FAULT, UNSUPPORTED)
FIRST_INSTALL, UPGRADE, DOWNGRADE = "first_installation", "upgrade", "downgrade"
INSPECTION, IMPORTED, SETTINGS, CORRECTION = "found_on_inspection", "imported", "settings_change", "correction"
RECORD_KINDS = (FIRST_INSTALL, UPGRADE, DOWNGRADE, INSPECTION, IMPORTED, SETTINGS, CORRECTION)


def _col(*args, rule: Rule = Rule.VALUE, **kw):
    return mapped_column(*args, info={"audit": rule}, **kw)


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _new_id() -> str:
    return str(uuid.uuid4())


class ProductRelease(Base):
    """A released version of a product. `parts` are the number's four parts, for sorting and for telling two spellings of
    one number apart. It can be removed only while no history names it."""

    __tablename__ = "product_release"
    __table_args__ = (
        UniqueConstraint("product_id", "parts", name="uq_product_release_number"),
        UniqueConstraint("id", "product_id", name="uq_product_release_id_product_id"),  # for fixed_in below
        ForeignKeyConstraint(["fixed_in_id", "product_id"],
                             ["desk.product_release.id", "desk.product_release.product_id"],
                             name="fk_product_release_fixed_in"),
        CheckConstraint("cardinality(parts) = 4 AND 0 <= ALL (parts)", name="parts"),
        CheckConstraint(_one_of("state", RELEASE_STATES), name="state"),
        CheckConstraint("state <> 'known_fault' OR NULLIF(btrim(fault, E' \\t\\r\\n'), '') IS NOT NULL", name="fault"),
        CheckConstraint("fixed_in_id <> id", name="fixed_in"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _col(String(36), rule=Rule.KEY, primary_key=True, default=_new_id)
    product_id: Mapped[str] = _col(String(36), ForeignKey("clients.product_ref.id"), nullable=False)
    number: Mapped[str] = _col(String(30), nullable=False)  # as typed
    parts: Mapped[list[int]] = _col(ARRAY(Integer), rule=Rule.KEY, nullable=False)
    released_on: Mapped[dt.date] = _col(Date, nullable=False)
    note: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    state: Mapped[str] = _col(String(12), nullable=False, default=NORMAL, server_default=NORMAL)
    fault: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    fixed_in_id: Mapped[str | None] = _col(String(36))
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                           server_default=func.now())
    created_by: Mapped[str] = _col(String(64), rule=Rule.KEY, nullable=False)

    __mapper_args__ = {"version_id_col": version}


class SiteSystem(Base):
    """One installed copy of our software: the client's product line it is, and a name to tell two apart."""

    __tablename__ = "site_system"
    __table_args__ = (Index("ix_site_system_client_product_id", "client_product_id"), {"schema": "desk"})

    id: Mapped[str] = _col(String(36), rule=Rule.KEY, primary_key=True, default=_new_id)
    client_product_id: Mapped[str] = _col(String(36), ForeignKey("clients.client_product.id"), nullable=False)
    name: Mapped[str | None] = _col(String(100))
    no_longer_in_use_since: Mapped[dt.date | None] = _col(Date)
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                           server_default=func.now())
    created_by: Mapped[str] = _col(String(64), rule=Rule.KEY, nullable=False)

    __mapper_args__ = {"version_id_col": version}


class VersionRecord(Base):
    """One entry of a system's history. `happened_on` is the day it happened at the site; `recorded_at` decides between
    two entries of one day. A correction names the entry it replaces, and an entry is replaced once at most."""

    __tablename__ = "version_record"
    __table_args__ = (
        UniqueConstraint("id", "system_id", name="uq_version_record_id_system_id"),
        ForeignKeyConstraint(["corrects_id", "system_id"],
                             ["desk.version_record.id", "desk.version_record.system_id"],
                             name="fk_version_record_corrects"),
        UniqueConstraint("corrects_id", name="uq_version_record_corrects_id"),
        CheckConstraint(_one_of("kind", RECORD_KINDS), name="kind"),
        # A correction may have none: the one it replaces may be a settings change.
        CheckConstraint("kind = 'correction' OR (kind = 'settings_change') = (release_id IS NULL)", name="release"),
        CheckConstraint("(kind = 'correction') = (corrects_id IS NOT NULL) AND corrects_id <> id", name="corrects"),
        CheckConstraint("kind NOT IN ('settings_change', 'correction') OR "
                        "NULLIF(btrim(note, E' \\t\\r\\n'), '') IS NOT NULL", name="note"),
        Index("ix_version_record_system_id_happened_on", "system_id", "happened_on"),
        Index("ix_version_record_release_id", "release_id"),
        Index("ix_version_record_ticket_id", "ticket_id"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _col(String(36), rule=Rule.KEY, primary_key=True, default=_new_id)
    system_id: Mapped[str] = _col(String(36), ForeignKey("desk.site_system.id"), nullable=False)
    kind: Mapped[str] = _col(String(20), nullable=False)
    release_id: Mapped[str | None] = _col(String(36), ForeignKey("desk.product_release.id"))
    happened_on: Mapped[dt.date] = _col(Date, nullable=False)
    note: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    corrects_id: Mapped[str | None] = _col(String(36))
    ticket_id: Mapped[str | None] = _col(String(36), ForeignKey("desk.ticket.id"))  # recorded from this ticket (OPS-2)
    recorded_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                            server_default=func.clock_timestamp())
    recorded_by: Mapped[str] = _col(String(64), rule=Rule.KEY, nullable=False)
