"""Support sessions (SIGN-3a). Adds only.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_session",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("person_id", sa.String(64), nullable=False),
        sa.Column("person_name", sa.String(200), nullable=False),
        sa.Column("permissions", postgresql.JSONB(), nullable=False),
        sa.Column("grant_id", sa.String(64), nullable=False),
        sa.Column("renewal_credential", sa.Text(), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("access_version", sa.Integer(), nullable=False),
        sa.Column("last_action_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("must_renew_version", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("length(session_hash) = 64", name="session_hash"),
        schema="service",
    )
    op.create_index("ix_app_session_person_id", "app_session", ["person_id"], schema="service")


def downgrade() -> None:
    op.drop_table("app_session", schema="service")
