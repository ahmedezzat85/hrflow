"""Tables of the clients module (MSG-3a). `id` is the public id: a random UUID.

- **Two editors:** `version` is checked by every save (version_id_col). A save on an older version raises
  StaleDataError and changes nothing.
- **Archiving:** `archived_at` is set. The runtime login cannot delete clients, sites, contacts or product lines.
- **Cleaned columns** (`*_clean`) are filled from the typed value at every save. They are for searching, never shown.
"""
import datetime as dt
import uuid

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index,
                        Integer, String, Text, UniqueConstraint, event, false, func, text)
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from platform_kit.names import clean_name

from app.clients.search_text import clean_phone, clean_tax_number
from app.db import Base
from app.service.audit import Rule

NOT_SET, DIRECT, THROUGH_DISTRIBUTOR = "not_set", "direct", "distributor"
ACTIVE = text("archived_at IS NULL")


def _col(*args, rule: Rule = Rule.VALUE, **kw):
    return mapped_column(*args, info={"audit": rule}, **kw)


class _Record:
    """What every editable record of a client carries."""

    id: Mapped[str] = _col(String(36), rule=Rule.KEY, primary_key=True, default=lambda: str(uuid.uuid4()))
    archived_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                           server_default=func.now())

    @declared_attr.directive
    def __mapper_args__(cls) -> dict:
        return {"version_id_col": cls.version}


class Client(_Record, Base):
    """A hospital, clinic or distributor (D-083). Only the name is required."""

    __tablename__ = "client"
    __table_args__ = (
        CheckConstraint("name_clean <> ''", name="name"),
        CheckConstraint("moved_to_id <> id AND (moved_to_id IS NULL OR archived_at IS NOT NULL)", name="moved_to"),
        Index("ix_client_search", "name_clean", "name_ar_clean", "legal_name_clean", "phone_clean",
              postgresql_using="gin", postgresql_ops=dict.fromkeys(
                  ("name_clean", "name_ar_clean", "legal_name_clean", "phone_clean"), "gin_trgm_ops")),
        Index("ix_client_tax_number_clean", "tax_number_clean"),
        {"schema": "clients"},
    )

    name: Mapped[str] = _col(String(255), nullable=False)
    name_ar: Mapped[str | None] = _col(String(255))
    legal_name: Mapped[str | None] = _col(String(255))
    tax_number: Mapped[str | None] = _col(String(50))
    address: Mapped[str | None] = _col(String(500))
    city: Mapped[str | None] = _col(String(100))
    phone: Mapped[str | None] = _col(String(50))
    note: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    added_as_distributor: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=false())
    name_clean: Mapped[str] = _col(Text, rule=Rule.KEY, nullable=False)
    name_ar_clean: Mapped[str | None] = _col(Text, rule=Rule.KEY)
    legal_name_clean: Mapped[str | None] = _col(Text, rule=Rule.KEY)
    tax_number_clean: Mapped[str | None] = _col(Text, rule=Rule.KEY)
    phone_clean: Mapped[str | None] = _col(Text, rule=Rule.KEY)
    moved_to_id: Mapped[str | None] = _col(String(36), ForeignKey("clients.client.id"))  # CON-12: a moved duplicate


class ClientSite(_Record, Base):
    """A place of a client. Its name is unique among the client's active sites, compared cleaned."""

    __tablename__ = "client_site"
    __table_args__ = (
        CheckConstraint("name_clean <> ''", name="name"),
        UniqueConstraint("id", "client_id", name="uq_client_site_id_client_id"),  # for the two-column foreign keys below
        Index("uq_client_site_active_name", "client_id", "name_clean", unique=True, postgresql_where=ACTIVE),
        Index("ix_client_site_client_id", "client_id"),
        CheckConstraint("num_nonnulls(merged_into_id, merged_from) IN (0, 2) AND merged_into_id <> id "
                        "AND (merged_into_id IS NULL OR archived_at IS NOT NULL)", name="merged"),
        Index("ix_client_site_merged_into_id", "merged_into_id"),
        {"schema": "clients"},
    )

    client_id: Mapped[str] = _col(String(36), ForeignKey("clients.client.id"), nullable=False)
    name: Mapped[str] = _col(String(255), nullable=False)
    city: Mapped[str | None] = _col(String(100))
    address: Mapped[str | None] = _col(String(500))
    time_zone: Mapped[str] = _col(String(64), nullable=False, default="Africa/Cairo", server_default="Africa/Cairo")
    note: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    name_clean: Mapped[str] = _col(Text, rule=Rule.KEY, nullable=False)
    # CON-12: this site is the same place as another one. Its history is read with that site's, from `merged_from`.
    merged_into_id: Mapped[str | None] = _col(String(36), ForeignKey("clients.client_site.id"))
    merged_from: Mapped[dt.date | None] = _col(Date)


class ClientContact(_Record, Base):
    """A person at a client, for one of its sites or for all. The phone may be empty here, because a contact name can be
    added alone with a new client (CLI-3c); the contact form requires it (CLI-2)."""

    __tablename__ = "client_contact"
    __table_args__ = (
        ForeignKeyConstraint(["site_id", "client_id"], ["clients.client_site.id", "clients.client_site.client_id"],
                             name="fk_client_contact_site_of_client", deferrable=True, initially="IMMEDIATE"),
        CheckConstraint("btrim(name) <> ''", name="name"),
        Index("uq_client_contact_main", "client_id", unique=True, postgresql_where=text("is_main AND archived_at IS NULL")),
        Index("ix_client_contact_client_id", "client_id"),
        Index("ix_client_contact_phone_clean", "phone_clean", postgresql_using="gin",
              postgresql_ops={"phone_clean": "gin_trgm_ops"}),
        {"schema": "clients"},
    )

    client_id: Mapped[str] = _col(String(36), ForeignKey("clients.client.id"), nullable=False)
    site_id: Mapped[str | None] = _col(String(36))
    name: Mapped[str] = _col(String(255), nullable=False)
    job_title: Mapped[str | None] = _col(String(255))
    phone: Mapped[str | None] = _col(String(50))
    email: Mapped[str | None] = _col(String(255))
    is_main: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=false())
    phone_clean: Mapped[str | None] = _col(Text, rule=Rule.KEY)


class ProductRef(Base):
    """A copy of one HRFlow product, changed only by `product.changed` messages. `id` is the product's public id. `version`
    is HRFlow's version of the content held here."""

    __tablename__ = "product_ref"
    __table_args__ = {"schema": "clients"}

    id: Mapped[str] = _col(String(36), rule=Rule.KEY, primary_key=True)
    name: Mapped[str] = _col(String(255), nullable=False)
    code: Mapped[str] = _col(String(50), nullable=False)  # not unique: two products may swap codes, one message at a time
    product_type: Mapped[str] = _col(String(40), nullable=False)
    is_active: Mapped[bool] = _col(Boolean, nullable=False)
    version: Mapped[int] = _col(BigInteger, rule=Rule.KEY, nullable=False)
    received_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False)


class ProductSetting(Base):
    """Our own settings of a product, apart from the copy so that a message never overwrites them. No row: not supported.
    `invoice_as_product_id` empty: its support is invoiced as the product itself."""

    __tablename__ = "product_setting"
    __table_args__ = (CheckConstraint("invoice_as_product_id <> product_id", name="invoice_as"), {"schema": "clients"})

    product_id: Mapped[str] = _col(String(36), ForeignKey("clients.product_ref.id"), rule=Rule.KEY, primary_key=True)
    is_supported: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=false())
    included_in_subscription: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=false())
    invoice_as_product_id: Mapped[str | None] = _col(String(36), ForeignKey("clients.product_ref.id"))
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))

    __mapper_args__ = {"version_id_col": version}


class ClientProduct(_Record, Base):
    """A product a client uses at one site, and how it was bought. "Not set" is not the same as direct."""

    __tablename__ = "client_product"
    __table_args__ = (
        ForeignKeyConstraint(["site_id", "client_id"], ["clients.client_site.id", "clients.client_site.client_id"],
                             name="fk_client_product_site_of_client", deferrable=True, initially="IMMEDIATE"),
        UniqueConstraint("id", "site_id", "product_id", name="uq_client_product_id_site_id_product_id"),  # for cover
        UniqueConstraint("id", "site_id", name="uq_client_product_id_site_id"),  # for tickets
        CheckConstraint("bought IN ('not_set', 'direct', 'distributor')", name="bought"),
        CheckConstraint("(bought = 'distributor') = (distributor_id IS NOT NULL)", name="distributor"),
        CheckConstraint("distributor_id <> client_id", name="not_through_itself"),
        Index("uq_client_product_active", "site_id", "product_id", unique=True, postgresql_where=ACTIVE),
        Index("ix_client_product_client_id", "client_id"),
        Index("ix_client_product_distributor_id", "distributor_id"),
        {"schema": "clients"},
    )

    client_id: Mapped[str] = _col(String(36), ForeignKey("clients.client.id"), nullable=False)
    site_id: Mapped[str] = _col(String(36), nullable=False)
    product_id: Mapped[str] = _col(String(36), ForeignKey("clients.product_ref.id"), nullable=False)
    bought: Mapped[str] = _col(String(16), nullable=False, default=NOT_SET, server_default=NOT_SET)
    distributor_id: Mapped[str | None] = _col(String(36), ForeignKey("clients.client.id"))
    installed_on: Mapped[dt.date | None] = _col(Date)


class RecentClient(Base):
    """When a person last opened a client, for the search box. Not audited (app/service/audit.py, NOT_AUDITED)."""

    __tablename__ = "recent_client"
    __table_args__ = (Index("ix_recent_client_person_id_opened_at", "person_id", "opened_at"), {"schema": "clients"})

    person_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey("clients.client.id"), primary_key=True)
    opened_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@event.listens_for(Client, "before_insert")
@event.listens_for(Client, "before_update")
def _clean_client(_mapper, _connection, row: Client) -> None:
    row.name_clean = clean_name(row.name)
    row.name_ar_clean = clean_name(row.name_ar) or None
    row.legal_name_clean = clean_name(row.legal_name) or None
    row.tax_number_clean = clean_tax_number(row.tax_number)
    row.phone_clean = clean_phone(row.phone)


@event.listens_for(ClientSite, "before_insert")
@event.listens_for(ClientSite, "before_update")
def _clean_site(_mapper, _connection, row: ClientSite) -> None:
    row.name_clean = clean_name(row.name)


@event.listens_for(ClientContact, "before_insert")
@event.listens_for(ClientContact, "before_update")
def _clean_contact(_mapper, _connection, row: ClientContact) -> None:
    row.phone_clean = clean_phone(row.phone)
