"""Remote sessions and versions (M10-2: OPS-1, OPS-2).

It adds the sessions of a ticket and, on a version record, the ticket it was recorded from. The runtime login cannot
delete a session.

Revision ID: 0013
Revises: 0012
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def upgrade() -> None:
    op.create_table(
        "work_session",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("desk.ticket.id"), nullable=False),
        sa.Column("engineer_id", sa.String(64), nullable=False),
        sa.Column("contact_id", sa.String(36), sa.ForeignKey("clients.client_contact.id")),
        sa.Column("tool", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("summary", sa.Text()),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.CheckConstraint("tool IN ('remote_desktop', 'screen_share', 'phone_only')", name="tool"),
        sa.CheckConstraint("ended_at >= started_at", name="times"),
        sa.CheckConstraint("ended_at IS NULL OR NULLIF(btrim(summary, E' \\t\\r\\n'), '') IS NOT NULL",
                           name="summary"),
        schema="desk")
    op.create_index("ix_work_session_ticket_id", "work_session", ["ticket_id"], schema="desk")
    op.create_index("uq_work_session_running", "work_session", ["engineer_id"], unique=True, schema="desk",
                    postgresql_where=sa.text("ended_at IS NULL"))
    op.add_column("version_record",
                  sa.Column("ticket_id", sa.String(36), sa.ForeignKey("desk.ticket.id")), schema="desk")
    op.create_index("ix_version_record_ticket_id", "version_record", ["ticket_id"], schema="desk")
    op.execute(f'REVOKE DELETE ON desk.work_session FROM "{_app_role()}"')


def downgrade() -> None:
    op.drop_index("ix_version_record_ticket_id", "version_record", schema="desk")
    op.drop_column("version_record", "ticket_id", schema="desk")
    op.drop_table("work_session", schema="desk")
