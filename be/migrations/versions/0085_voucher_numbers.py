"""0085_voucher_numbers

DOC-ID-1 slice 3 (D-063). A voucher number (YYNNNN) is the paper-trail number of one approval decision.

Adds the per-year counter table `finance_voucher_counters` and a nullable `voucher_number` on bills, payroll runs and
payments (statutory remittances), and `payment_voucher_number` on insurance claims, each with a partial unique index.
Nothing is backfilled: numbering starts with the first approval after release (owner decision), so existing rows stay NULL.

Downgrade drops the indexes, the columns and the counter table (the numbers already issued are lost).

Revision ID: 0085_voucher_numbers
Revises: 0084_bill_id_and_vendor_reference
Create Date: 2026-12-02
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0085_voucher_numbers'
down_revision: Union[str, None] = '0084_bill_id_and_vendor_reference'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TARGETS = [
    ('finance_bills', 'voucher_number', 'uq_bills_voucher_number'),
    ('finance_payroll_runs', 'voucher_number', 'uq_payroll_runs_voucher_number'),
    ('finance_payments', 'voucher_number', 'uq_finance_payments_voucher_number'),
    ('insurance_claims', 'payment_voucher_number', 'uq_insurance_claims_voucher_number'),
]


def _cols(bind, table):
    return {c['name'] for c in sa.inspect(bind).get_columns(table)}


def _indexes(bind, table):
    return {i['name'] for i in sa.inspect(bind).get_indexes(table)}


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if 'finance_voucher_counters' not in tables:
        op.create_table(
            'finance_voucher_counters',
            sa.Column('year', sa.Integer(), primary_key=True),
            sa.Column('last_seq', sa.Integer(), nullable=False, server_default='0'),
        )
    for table, column, index in TARGETS:
        if table not in tables:
            continue
        if column not in _cols(bind, table):
            with op.batch_alter_table(table) as batch_op:
                batch_op.add_column(sa.Column(column, sa.String(length=12), nullable=True))
        if index not in _indexes(bind, table):
            op.create_index(index, table, [column], unique=True,
                            sqlite_where=sa.text(f'{column} IS NOT NULL'), postgresql_where=sa.text(f'{column} IS NOT NULL'))


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table, column, index in TARGETS:
        if table not in tables:
            continue
        if index in _indexes(bind, table):
            op.drop_index(index, table_name=table)
        if column in _cols(bind, table):
            with op.batch_alter_table(table) as batch_op:
                batch_op.drop_column(column)
    if 'finance_voucher_counters' in tables:
        op.drop_table('finance_voucher_counters')
