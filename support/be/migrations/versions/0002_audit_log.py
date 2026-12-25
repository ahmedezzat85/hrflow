"""Add-only audit trail.

The runtime login may add and read audit rows but never change or delete them. A trigger also refuses UPDATE and
DELETE for every login, so a mistake by the owner login cannot rewrite history either.

Revision ID: 0002
Revises: 0001
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_kind", sa.String(16), nullable=False),
        sa.Column("actor_person_id", sa.String(64)),
        sa.Column("actor_service", sa.String(64)),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("entity", sa.String(128), nullable=False),
        sa.Column("entity_id", sa.String(128), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("reason", sa.Text()),
        sa.Column("correlation_id", sa.String(64)),
        sa.CheckConstraint("actor_kind IN ('person', 'service', 'system')", name="actor_kind"),
        sa.CheckConstraint("action IN ('insert', 'update', 'delete', 'view', 'decision')", name="action"),
        sa.CheckConstraint("action <> 'decision' OR (reason IS NOT NULL AND reason <> '')", name="decision_reason"),
        sa.CheckConstraint("actor_kind <> 'person' OR actor_person_id IS NOT NULL", name="person_id"),
        schema="service",
    )
    op.create_index("ix_audit_log_entity", "audit_log", ["entity", "entity_id"], schema="service")
    op.create_index("ix_audit_log_at", "audit_log", ["at"], schema="service")
    app = _app_role()
    op.execute(f'REVOKE ALL ON service.audit_log FROM "{app}"')
    op.execute(f'GRANT SELECT, INSERT ON service.audit_log TO "{app}"')
    op.execute(
        """
        CREATE FUNCTION service.audit_log_is_add_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit rows can only be added' USING ERRCODE = 'insufficient_privilege';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER audit_log_add_only BEFORE UPDATE OR DELETE ON service.audit_log "
        "FOR EACH ROW EXECUTE FUNCTION service.audit_log_is_add_only()"
    )
    op.execute(
        "CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON service.audit_log "
        "FOR EACH STATEMENT EXECUTE FUNCTION service.audit_log_is_add_only()"
    )


def downgrade() -> None:
    op.drop_table("audit_log", schema="service")
    op.execute("DROP FUNCTION IF EXISTS service.audit_log_is_add_only()")
