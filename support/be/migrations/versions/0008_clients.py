"""Clients, sites, contacts, their products, and the copies from HRFlow (MSG-3a). Adds only.

It turns on pg_trgm (close spellings, search inside a name), which comes with PostgreSQL. The extension is trusted, so the
owner of the database may add it without being a superuser. It goes into `public`, which every login may read. The
downgrade leaves it in place: it holds no data, and another login may have added it, for example during a restore.

Revision ID: 0008
Revises: 0007
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

NOW, FALSE, ONE = sa.func.now(), sa.false(), sa.text("1")
ACTIVE = sa.text("archived_at IS NULL")
# Archived, never deleted (m3-story-plans.md, section 3).
ARCHIVED_ONLY = ("client", "client_site", "client_contact", "client_product")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _record() -> list:
    return [
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer(), nullable=False, server_default=ONE),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
    ]


def _site_of_client(name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["site_id", "client_id"],
                                   ["clients.client_site.id", "clients.client_site.client_id"], name=name)


def _trigram_index(name: str, table: str, columns: list[str]) -> None:
    op.create_index(name, table, columns, schema="clients", postgresql_using="gin",
                    postgresql_ops=dict.fromkeys(columns, "gin_trgm_ops"))


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public")

    op.create_table(
        "client",
        *_record(),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("name_ar", sa.String(255)),
        sa.Column("legal_name", sa.String(255)),
        sa.Column("tax_number", sa.String(50)),
        sa.Column("address", sa.String(500)),
        sa.Column("city", sa.String(100)),
        sa.Column("phone", sa.String(50)),
        sa.Column("note", sa.Text()),
        sa.Column("added_as_distributor", sa.Boolean(), nullable=False, server_default=FALSE),
        sa.Column("name_clean", sa.Text(), nullable=False),
        sa.Column("name_ar_clean", sa.Text()),
        sa.Column("legal_name_clean", sa.Text()),
        sa.Column("tax_number_clean", sa.Text()),
        sa.Column("phone_clean", sa.Text()),
        sa.CheckConstraint("name_clean <> ''", name="name"),
        schema="clients",
    )
    _trigram_index("ix_client_search", "client", ["name_clean", "name_ar_clean", "legal_name_clean", "phone_clean"])
    op.create_index("ix_client_tax_number_clean", "client", ["tax_number_clean"], schema="clients")

    op.create_table(
        "client_site",
        *_record(),
        sa.Column("client_id", sa.String(36), sa.ForeignKey("clients.client.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("city", sa.String(100)),
        sa.Column("address", sa.String(500)),
        sa.Column("time_zone", sa.String(64), nullable=False, server_default="Africa/Cairo"),
        sa.Column("note", sa.Text()),
        sa.Column("name_clean", sa.Text(), nullable=False),
        sa.CheckConstraint("name_clean <> ''", name="name"),
        sa.UniqueConstraint("id", "client_id", name="uq_client_site_id_client_id"),
        schema="clients",
    )
    op.create_index("uq_client_site_active_name", "client_site", ["client_id", "name_clean"], unique=True,
                    schema="clients", postgresql_where=ACTIVE)
    op.create_index("ix_client_site_client_id", "client_site", ["client_id"], schema="clients")

    op.create_table(
        "client_contact",
        *_record(),
        sa.Column("client_id", sa.String(36), sa.ForeignKey("clients.client.id"), nullable=False),
        sa.Column("site_id", sa.String(36)),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("job_title", sa.String(255)),
        sa.Column("phone", sa.String(50)),
        sa.Column("email", sa.String(255)),
        sa.Column("is_main", sa.Boolean(), nullable=False, server_default=FALSE),
        sa.Column("phone_clean", sa.Text()),
        sa.CheckConstraint("btrim(name) <> ''", name="name"),
        _site_of_client("fk_client_contact_site_of_client"),
        schema="clients",
    )
    op.create_index("uq_client_contact_main", "client_contact", ["client_id"], unique=True, schema="clients",
                    postgresql_where=sa.text("is_main AND archived_at IS NULL"))
    op.create_index("ix_client_contact_client_id", "client_contact", ["client_id"], schema="clients")
    _trigram_index("ix_client_contact_phone_clean", "client_contact", ["phone_clean"])

    op.create_table(
        "product_ref",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("product_type", sa.String(40), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        schema="clients",
    )
    op.create_table(
        "product_setting",
        sa.Column("product_id", sa.String(36), sa.ForeignKey("clients.product_ref.id"), primary_key=True),
        sa.Column("is_supported", sa.Boolean(), nullable=False, server_default=FALSE),
        sa.Column("included_in_subscription", sa.Boolean(), nullable=False, server_default=FALSE),
        sa.Column("invoice_as_product_id", sa.String(36), sa.ForeignKey("clients.product_ref.id")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=ONE),
        sa.CheckConstraint("invoice_as_product_id <> product_id", name="invoice_as"),
        schema="clients",
    )

    op.create_table(
        "client_product",
        *_record(),
        sa.Column("client_id", sa.String(36), sa.ForeignKey("clients.client.id"), nullable=False),
        sa.Column("site_id", sa.String(36), nullable=False),
        sa.Column("product_id", sa.String(36), sa.ForeignKey("clients.product_ref.id"), nullable=False),
        sa.Column("bought", sa.String(16), nullable=False, server_default="not_set"),
        sa.Column("distributor_id", sa.String(36), sa.ForeignKey("clients.client.id")),
        sa.Column("installed_on", sa.Date()),
        sa.CheckConstraint("bought IN ('not_set', 'direct', 'distributor')", name="bought"),
        sa.CheckConstraint("(bought = 'distributor') = (distributor_id IS NOT NULL)", name="distributor"),
        sa.CheckConstraint("distributor_id <> client_id", name="not_through_itself"),
        _site_of_client("fk_client_product_site_of_client"),
        schema="clients",
    )
    op.create_index("uq_client_product_active", "client_product", ["site_id", "product_id"], unique=True,
                    schema="clients", postgresql_where=ACTIVE)
    op.create_index("ix_client_product_client_id", "client_product", ["client_id"], schema="clients")
    op.create_index("ix_client_product_distributor_id", "client_product", ["distributor_id"], schema="clients")

    op.create_table(
        "recent_client",
        sa.Column("person_id", sa.String(64), primary_key=True),
        sa.Column("client_id", sa.String(36), sa.ForeignKey("clients.client.id"), primary_key=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        schema="clients",
    )
    op.create_index("ix_recent_client_person_id_opened_at", "recent_client", ["person_id", "opened_at"], schema="clients")

    op.create_table(
        "staff_ref",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        schema="service",
    )
    op.create_table(
        "holiday_ref",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("first_day <= last_day", name="days"),
        schema="service",
    )

    app = _app_role()
    for table in ARCHIVED_ONLY:
        op.execute(f'REVOKE DELETE ON clients.{table} FROM "{app}"')


def downgrade() -> None:
    op.drop_table("holiday_ref", schema="service")
    op.drop_table("staff_ref", schema="service")
    for table in ("recent_client", "client_product", "product_setting", "product_ref", "client_contact", "client_site",
                  "client"):
        op.drop_table(table, schema="clients")
