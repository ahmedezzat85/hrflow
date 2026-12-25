"""Inbox and newest record versions for messages from HRFlow (MSG-1b).

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inbox",
        sa.Column("message_id", sa.String(36), primary_key=True),
        sa.Column("type", sa.String(100), nullable=False),
        sa.Column("producer", sa.String(32), nullable=False),
        sa.Column("record_id", sa.String(100), nullable=False),
        sa.Column("record_version", sa.BigInteger(), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("outcome IN ('applied', 'stale')", name="outcome"),
        schema="service",
    )
    op.create_table(
        "record_version",
        sa.Column("producer", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(64), primary_key=True),
        sa.Column("record_id", sa.String(100), primary_key=True),
        sa.Column("version", sa.BigInteger(), nullable=False),
        schema="service",
    )


def downgrade() -> None:
    op.drop_table("record_version", schema="service")
    op.drop_table("inbox", schema="service")
