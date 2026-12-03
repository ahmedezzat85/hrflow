"""0086_bill_tax_status

D-065. Adds the nullable tax status of a vendor bill and the vendor's default for it. Existing rows stay empty
(owner decision: no backfill). Both columns accept only 'taxable' or 'non_taxable' when set.

Downgrade drops the two columns (the values entered since are lost).

Revision ID: 0086_bill_tax_status
Revises: 0085_voucher_numbers
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0086_bill_tax_status'
down_revision: Union[str, None] = '0085_voucher_numbers'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TARGETS = [
    ('finance_bills', 'tax_status', 'ck_finance_bills_tax_status'),
    ('finance_vendors', 'default_tax_status', 'ck_finance_vendors_default_tax_status'),
]


def _cols(bind, table):
    return {c['name'] for c in sa.inspect(bind).get_columns(table)}


def _checks(bind, table):
    return {c.get('name') for c in sa.inspect(bind).get_check_constraints(table)}


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table, column, check in TARGETS:
        if table not in tables:
            continue
        add_column = column not in _cols(bind, table)
        add_check = check not in _checks(bind, table)
        if not (add_column or add_check):
            continue
        with op.batch_alter_table(table) as batch_op:
            if add_column:
                batch_op.add_column(sa.Column(column, sa.String(length=20), nullable=True))
            if add_check:
                batch_op.create_check_constraint(check, f"{column} IN ('taxable', 'non_taxable')")


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    for table, column, check in TARGETS:
        if table not in tables or column not in _cols(bind, table):
            continue
        has_check = check in _checks(bind, table)
        with op.batch_alter_table(table) as batch_op:
            if has_check:
                batch_op.drop_constraint(check, type_='check')
            batch_op.drop_column(column)
