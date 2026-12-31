"""Shared faults and incident reports (M10-3): a fault several clients have, the link from a ticket to it, and the
report of one ticket. Only adds: the previous release still works with it.

Revision ID: 0014
Revises: 0013
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _moment(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True))


def upgrade() -> None:
    op.create_table(
        "shared_fault",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("product_id", sa.String(36), nullable=False),
        sa.Column("lead_id", sa.String(64), nullable=False),
        *(sa.Column(name, sa.Text()) for name in ("summary", "cause", "fix", "actions")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.UniqueConstraint("seq", name="uq_shared_fault_seq"),
        schema="desk")
    op.create_table(
        "incident_report",
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("desk.ticket.id"), primary_key=True),
        *(sa.Column(name, sa.Text()) for name in ("impact", "timeline", "cause", "fix", "follow_up")),
        _moment("started_at"),
        _moment("fixed_at"),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        schema="desk")
    op.add_column("ticket", sa.Column("shared_fault_id", sa.String(36), sa.ForeignKey("desk.shared_fault.id")),
                  schema="desk")
    op.create_index("ix_ticket_shared_fault_id", "ticket", ["shared_fault_id"], schema="desk")

    for table in ("shared_fault", "incident_report"):
        op.execute(f'REVOKE DELETE ON desk.{table} FROM "{_app_role()}"')


def downgrade() -> None:
    op.drop_index("ix_ticket_shared_fault_id", "ticket", schema="desk")
    op.drop_column("ticket", "shared_fault_id", schema="desk")
    op.drop_table("incident_report", schema="desk")
    op.drop_table("shared_fault", schema="desk")
