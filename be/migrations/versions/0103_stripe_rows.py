"""0103_stripe_rows

REV-S3: one new table holding what a Stripe file import recorded: the Stripe id (so the same row is never recorded
twice), the subscriber and salesperson, and the ledger rows of the money and of its fee. Nothing existing changes, so
the previous release keeps working (DEP-1). On a brand-new database migration 0013 has already made it from the models.

Revision ID: 0103_stripe_rows
Revises: 0102_billing_base
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0103_stripe_rows'
down_revision: Union[str, None] = '0102_billing_base'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = 'finance_stripe_rows'


# Same expression as finance/date_checks.py (a required date, not empty)
_DATE_OK = ("(length(payment_date) = 10 AND substr(payment_date, 5, 1) = '-' AND substr(payment_date, 8, 1) = '-' "
            "AND substr(payment_date, 1, 4) BETWEEN '1900' AND '2999' AND substr(payment_date, 6, 2) BETWEEN '01' AND '12' "
            "AND substr(payment_date, 9, 2) BETWEEN '01' AND '31')")


def upgrade() -> None:
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        return

    def ref(column: str, target: str) -> sa.Column:
        return sa.Column(column, sa.Integer(), sa.ForeignKey(target, ondelete='SET NULL'), nullable=True)

    op.create_table(
        TABLE,
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('dedupe_key', sa.String(160), nullable=True),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('stripe_id', sa.String(100), nullable=True),
        sa.Column('payment_date', sa.String(10), nullable=False),
        sa.Column('customer_name', sa.String(255), nullable=True),
        sa.Column('plan_name', sa.String(255), nullable=True),
        sa.Column('amount', sa.Numeric(18, 4), nullable=False),
        sa.Column('fee', sa.Numeric(18, 4), nullable=False, server_default='0'),
        sa.Column('refunded_amount', sa.Numeric(18, 4), nullable=False, server_default='0'),
        sa.Column('fee_returned', sa.Numeric(18, 4), nullable=False, server_default='0'),
        ref('salesperson_id', 'finance_salespeople.id'),
        ref('product_id', 'finance_products.id'),
        ref('ledger_transaction_id', 'finance_ledger_transactions.id'),
        ref('fee_ledger_transaction_id', 'finance_ledger_transactions.id'),
        ref('payment_id', 'finance_payments.id'),
        sa.Column('import_batch_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('created_by', sa.String(255), nullable=True),
        sa.CheckConstraint(_DATE_OK, name='ck_dt_finance_stripe_rows_payment_date'),
    )
    op.create_index('ix_finance_stripe_rows_dedupe_key', TABLE, ['dedupe_key'], unique=True)
    op.create_index('ix_finance_stripe_rows_stripe_id', TABLE, ['stripe_id'])
    op.create_index('ix_finance_stripe_rows_ledger', TABLE, ['ledger_transaction_id'])


def downgrade() -> None:
    op.drop_table(TABLE)
