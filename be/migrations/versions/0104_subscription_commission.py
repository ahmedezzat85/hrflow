"""REV-S5: commission on subscription payments: rates, the start date, who sold each receipt, and commission rows
that belong to a receipt instead of an invoice

Revision ID: 0104_subscription_commission
Revises: 0103_stripe_rows

On a database made from the models (a brand-new one, migration 0013) the parts already exist, so each is made only if
missing. It only adds columns and relaxes two NOT NULLs, so the previous release keeps working (it lists commissions
by joining the invoice, so it does not see receipt rows). Payments already imported from Stripe get their salesperson.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0104_subscription_commission'
down_revision: Union[str, None] = '0103_stripe_rows'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMMISSIONS = 'finance_sales_commissions'
# Same expression as finance/date_checks.py (a column that may be empty)
_START_OK = ("start_date IS NULL OR start_date = '' OR (length(start_date) = 10 AND substr(start_date, 5, 1) = '-' "
             "AND substr(start_date, 8, 1) = '-' AND substr(start_date, 1, 4) BETWEEN '1900' AND '2999' "
             "AND substr(start_date, 6, 2) BETWEEN '01' AND '12' AND substr(start_date, 9, 2) BETWEEN '01' AND '31')")


def _ref(name: str, target: str, ondelete: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.Integer(), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    have = sa.inspect(op.get_bind())
    tables = set(have.get_table_names())
    if 'finance_commission_policy' not in tables:
        op.create_table(
            'finance_commission_policy',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column('start_date', sa.String(10), nullable=True),
            sa.CheckConstraint(_START_OK, name='ck_dt_finance_commission_policy_start_date'),
        )
    if 'finance_commission_rates' not in tables:
        op.create_table(
            'finance_commission_rates',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            _ref('salesperson_id', 'finance_salespeople.id', 'CASCADE', nullable=False),
            _ref('product_id', 'finance_products.id', 'CASCADE', nullable=False),
            sa.Column('rate', sa.Numeric(18, 8), nullable=False),
            sa.UniqueConstraint('salesperson_id', 'product_id', name='uq_finance_commission_rates_pair'),
        )
    if 'finance_subscription_sales' not in tables:
        op.create_table(
            'finance_subscription_sales',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
            _ref('transaction_id', 'finance_ledger_transactions.id', 'CASCADE', nullable=False),
            _ref('salesperson_id', 'finance_salespeople.id', 'RESTRICT', nullable=False),
            sa.Column('subscriber_key', sa.String(255), nullable=False),
            sa.Column('subscriber_name', sa.String(255), nullable=True),
            _ref('customer_id', 'finance_customers.id', 'SET NULL'),
            sa.Column('created_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_finance_subscription_sales_transaction_id', 'finance_subscription_sales',
                        ['transaction_id'], unique=True)
        op.create_index('ix_finance_subscription_sales_subscriber_key', 'finance_subscription_sales', ['subscriber_key'])
        op.execute(
            "INSERT INTO finance_subscription_sales (transaction_id, salesperson_id, subscriber_key, subscriber_name, created_at) "
            "SELECT ledger_transaction_id, salesperson_id, lower(trim(coalesce(customer_name, ''))), customer_name, created_at "
            "FROM finance_stripe_rows WHERE kind = 'payment' AND payment_id IS NULL "
            "AND salesperson_id IS NOT NULL AND ledger_transaction_id IS NOT NULL")

    columns = {c['name'] for c in have.get_columns(COMMISSIONS)}
    if 'receipt_transaction_id' not in columns:
        with op.batch_alter_table(COMMISSIONS) as batch:
            batch.alter_column('invoice_id', existing_type=sa.Integer(), nullable=True)
            batch.alter_column('customer_id', existing_type=sa.Integer(), nullable=True)
            batch.add_column(sa.Column('receipt_transaction_id', sa.Integer(), nullable=True))
            batch.add_column(sa.Column('product_id', sa.Integer(), nullable=True))
            batch.add_column(sa.Column('subscriber_name', sa.String(255), nullable=True))
            batch.create_foreign_key('fk_finance_sales_commissions_receipt', 'finance_ledger_transactions',
                                     ['receipt_transaction_id'], ['id'], ondelete='SET NULL')
            batch.create_foreign_key('fk_finance_sales_commissions_product', 'finance_products',
                                     ['product_id'], ['id'], ondelete='SET NULL')
            batch.create_index('ix_finance_sales_commissions_receipt_transaction_id', ['receipt_transaction_id'])


def downgrade() -> None:
    op.execute("DELETE FROM finance_sales_commissions WHERE invoice_id IS NULL")
    with op.batch_alter_table(COMMISSIONS) as batch:
        batch.drop_index('ix_finance_sales_commissions_receipt_transaction_id')
        batch.drop_column('receipt_transaction_id')
        batch.drop_column('product_id')
        batch.drop_column('subscriber_name')
        batch.alter_column('invoice_id', existing_type=sa.Integer(), nullable=False)
        batch.alter_column('customer_id', existing_type=sa.Integer(), nullable=False)
    op.drop_table('finance_subscription_sales')
    op.drop_table('finance_commission_rates')
    op.drop_table('finance_commission_policy')
