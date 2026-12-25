"""Stored files (BASE-5).

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stored_file",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("module", sa.String(32), nullable=False),
        sa.Column("record_id", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(64), nullable=False, unique=True),
        sa.Column("scan_status", sa.String(16), nullable=False),
        sa.Column("scanned_at", sa.DateTime(timezone=True)),
        sa.Column("uploaded_by", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("scan_status IN ('pending', 'clean', 'infected')", name="scan_status"),
        sa.CheckConstraint("size_bytes > 0", name="size_bytes"),
        schema="service",
    )
    op.create_index("ix_stored_file_record", "stored_file", ["module", "record_id"], schema="service")
    op.create_index("ix_stored_file_pending", "stored_file", ["scan_status", "created_at"], schema="service")


def downgrade() -> None:
    op.drop_table("stored_file", schema="service")
