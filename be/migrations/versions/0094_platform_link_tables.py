"""0094_platform_link_tables

Platform plan, MSG-1d. Three new, empty tables for messages between HRFlow and the company's Support service:
platform_outbox (to send), platform_inbox (ids received) and platform_record_version (newest version per record).
Nothing existing changes. On a brand-new database migration 0013 has already created them from the models,
so each table is created only if missing. They stay empty while PLATFORM_LINK_ENABLED is off.

Revision ID: 0094_platform_link_tables
Revises: 0093_vendor_default_taxable
Create Date: 2026-12-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0094_platform_link_tables'
down_revision: Union[str, None] = '0093_vendor_default_taxable'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if 'platform_outbox' not in existing:
        op.create_table(
            'platform_outbox',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('type', sa.String(100), nullable=False),
            sa.Column('schema_version', sa.Integer(), nullable=False),
            sa.Column('destination', sa.String(32), nullable=False),
            sa.Column('record_id', sa.String(100), nullable=False),
            sa.Column('record_version', sa.BigInteger(), nullable=False),
            sa.Column('correlation_id', sa.String(64), nullable=False),
            sa.Column('occurred_at', sa.String(40), nullable=False),
            sa.Column('payload', sa.JSON(), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('state', sa.String(16), nullable=False),
            sa.Column('attempts', sa.Integer(), nullable=False),
            sa.Column('next_attempt_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('last_error', sa.Text()),
            sa.Column('delivered_at', sa.DateTime(timezone=True)),
            sa.Column('parked_at', sa.DateTime(timezone=True)),
        )
        op.create_index('ix_platform_outbox_due', 'platform_outbox', ['state', 'next_attempt_at'])
    if 'platform_inbox' not in existing:
        op.create_table(
            'platform_inbox',
            sa.Column('message_id', sa.String(36), primary_key=True),
            sa.Column('type', sa.String(100), nullable=False),
            sa.Column('producer', sa.String(32), nullable=False),
            sa.Column('record_id', sa.String(100), nullable=False),
            sa.Column('record_version', sa.BigInteger(), nullable=False),
            sa.Column('outcome', sa.String(16), nullable=False),
            sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
        )
    if 'platform_record_version' not in existing:
        op.create_table(
            'platform_record_version',
            sa.Column('producer', sa.String(32), primary_key=True),
            sa.Column('kind', sa.String(64), primary_key=True),
            sa.Column('record_id', sa.String(100), primary_key=True),
            sa.Column('version', sa.BigInteger(), nullable=False),
        )


def downgrade() -> None:
    op.drop_table('platform_record_version')
    op.drop_table('platform_inbox')
    op.drop_index('ix_platform_outbox_due', table_name='platform_outbox')
    op.drop_table('platform_outbox')
