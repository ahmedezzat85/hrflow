"""Installed systems: the only migration of M8 (SYS-1a).

It adds the first tables of the `desk` module: the released versions of a product, the systems installed at a client's
site, and each system's version history. The runtime login cannot delete a system, and cannot change or delete the
history. A release can be deleted while no history names it (the foreign key keeps the others).

Revision ID: 0010
Revises: 0009
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

NOW, ONE = sa.func.now(), sa.text("1")
STATES = ("normal", "known_fault", "unsupported")
KINDS = ("first_installation", "upgrade", "downgrade", "found_on_inspection", "imported", "settings_change",
         "correction")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _written(column: str) -> str:
    """NULL fails it, which `btrim(x) <> ''` alone would let pass."""
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _id() -> sa.Column:
    return sa.Column("id", sa.String(36), primary_key=True)


def _checks(**rules: str) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(rule, name=name) for name, rule in rules.items()]


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), nullable=False, server_default=ONE)


def _created() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
            sa.Column("created_by", sa.String(64), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "product_release", _id(),
        sa.Column("product_id", sa.String(36), sa.ForeignKey("clients.product_ref.id"), nullable=False),
        sa.Column("number", sa.String(30), nullable=False),
        sa.Column("parts", ARRAY(sa.Integer()), nullable=False),
        sa.Column("released_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("state", sa.String(12), nullable=False, server_default="normal"),
        sa.Column("fault", sa.Text()),
        sa.Column("fixed_in_id", sa.String(36)),
        _version(), *_created(),
        sa.UniqueConstraint("product_id", "parts", name="uq_product_release_number"),
        sa.UniqueConstraint("id", "product_id", name="uq_product_release_id_product_id"),
        sa.ForeignKeyConstraint(["fixed_in_id", "product_id"],
                                ["desk.product_release.id", "desk.product_release.product_id"],
                                name="fk_product_release_fixed_in"),
        *_checks(parts="cardinality(parts) = 4 AND 0 <= ALL (parts)", state=_one_of("state", STATES),
                 fault=f"state <> 'known_fault' OR {_written('fault')}", fixed_in="fixed_in_id <> id"),
        schema="desk")

    op.create_table(
        "site_system", _id(),
        sa.Column("client_product_id", sa.String(36), sa.ForeignKey("clients.client_product.id"), nullable=False),
        sa.Column("name", sa.String(100)),
        sa.Column("no_longer_in_use_since", sa.Date()),
        _version(), *_created(),
        schema="desk")
    op.create_index("ix_site_system_client_product_id", "site_system", ["client_product_id"], schema="desk")

    op.create_table(
        "version_record", _id(),
        sa.Column("system_id", sa.String(36), sa.ForeignKey("desk.site_system.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("release_id", sa.String(36), sa.ForeignKey("desk.product_release.id")),
        sa.Column("happened_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("corrects_id", sa.String(36)),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("recorded_by", sa.String(64), nullable=False),
        sa.UniqueConstraint("id", "system_id", name="uq_version_record_id_system_id"),
        sa.ForeignKeyConstraint(["corrects_id", "system_id"],
                                ["desk.version_record.id", "desk.version_record.system_id"],
                                name="fk_version_record_corrects"),
        sa.UniqueConstraint("corrects_id", name="uq_version_record_corrects_id"),
        *_checks(kind=_one_of("kind", KINDS),
                 release="kind = 'correction' OR (kind = 'settings_change') = (release_id IS NULL)",
                 corrects="(kind = 'correction') = (corrects_id IS NOT NULL) AND corrects_id <> id",
                 note=f"kind NOT IN ('settings_change', 'correction') OR {_written('note')}"),
        schema="desk")
    op.create_index("ix_version_record_system_id_happened_on", "version_record", ["system_id", "happened_on"],
                    schema="desk")
    op.create_index("ix_version_record_release_id", "version_record", ["release_id"], schema="desk")

    app = _app_role()
    op.execute(f'REVOKE DELETE ON desk.site_system FROM "{app}"')
    op.execute(f'REVOKE UPDATE, DELETE ON desk.version_record FROM "{app}"')


def downgrade() -> None:
    for table in ("version_record", "site_system", "product_release"):
        op.drop_table(table, schema="desk")
