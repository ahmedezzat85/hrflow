"""The HRFlow areas a session's person may open (SIGN-6b prep). Adds only.

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("app_session", sa.Column("hrflow_areas", postgresql.JSONB(), nullable=False,
                                           server_default=sa.text("'[]'::jsonb")), schema="service")


def downgrade() -> None:
    op.drop_column("app_session", "hrflow_areas", schema="service")
