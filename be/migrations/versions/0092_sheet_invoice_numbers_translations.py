"""0092_sheet_invoice_numbers_translations

D-068. Two additions for the accountant sheet export:
  - finance_account_transfers.invoice_number: the invoice number the sheet shows for money coming in from the
    overseas book (given at the first export, then kept), unique when set;
  - finance_sheet_translations: Arabic wording for English bill text, translated once and reused.

Additive only. Downgrade drops both (the sheet then numbers and translates again at the next export).

Revision ID: 0092_sheet_invoice_numbers_translations
Revises: 0091_restore_vacation_totals
Create Date: 2026-12-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0092_sheet_invoice_numbers_translations'
down_revision: Union[str, None] = '0091_restore_vacation_totals'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TRANSFERS = 'finance_account_transfers'
TRANSLATIONS = 'finance_sheet_translations'
INDEX = 'uq_finance_account_transfers_invoice_number'


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if TRANSFERS in tables:
        columns = {c['name'] for c in sa.inspect(bind).get_columns(TRANSFERS)}
        if 'invoice_number' not in columns:
            with op.batch_alter_table(TRANSFERS) as batch_op:
                batch_op.add_column(sa.Column('invoice_number', sa.String(length=30), nullable=True))
        if INDEX not in {i['name'] for i in sa.inspect(bind).get_indexes(TRANSFERS)}:
            op.create_index(INDEX, TRANSFERS, ['invoice_number'], unique=True)
    if TRANSLATIONS not in tables:
        op.create_table(
            TRANSLATIONS,
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('source_text', sa.String(length=500), nullable=False),
            sa.Column('arabic_text', sa.String(length=500), nullable=False),
            sa.Column('origin', sa.String(length=20), nullable=False, server_default='claude'),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_finance_sheet_translations_source_text', TRANSLATIONS, ['source_text'], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if TRANSLATIONS in tables:
        op.drop_index('ix_finance_sheet_translations_source_text', table_name=TRANSLATIONS)
        op.drop_table(TRANSLATIONS)
    if TRANSFERS in tables:
        if INDEX in {i['name'] for i in sa.inspect(bind).get_indexes(TRANSFERS)}:
            op.drop_index(INDEX, table_name=TRANSFERS)
        if 'invoice_number' in {c['name'] for c in sa.inspect(bind).get_columns(TRANSFERS)}:
            with op.batch_alter_table(TRANSFERS) as batch_op:
                batch_op.drop_column('invoice_number')
