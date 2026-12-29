"""0102_billing_base

Platform plan, BIL-1a: the only HRFlow migration of M6. Billing requests from other services, payer matches, the daily
check, a payment link on invoices, and how a receipt was paid with the ledger row of its fee. Nothing uses them yet.
Every new column may be empty, so the previous release keeps working (DEP-1). On a brand-new database migration 0013
has already made all of it from the models, so each part is added only if missing.

Revision ID: 0102_billing_base
Revises: 0101_record_versions
Create Date: 2026-12-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0102_billing_base'
down_revision: Union[str, None] = '0101_record_versions'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FEE_FK = 'fk_finance_payments_fee_ledger_transaction_id'
PAID_BY_CHECK = 'ck_finance_payments_paid_by'
TABLES = ('finance_billing_requests', 'finance_payer_matches', 'finance_billing_differences', 'finance_billing_checks')


def _columns(table: str) -> set:
    return {c['name'] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _one_of(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _id() -> sa.Column:
    return sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True)


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    if 'payment_link' not in _columns('finance_sales_invoices'):
        op.add_column('finance_sales_invoices', sa.Column('payment_link', sa.String(500), nullable=True))
    if 'paid_by' not in _columns('finance_payments'):
        op.add_column('finance_payments', sa.Column('paid_by', sa.String(20), nullable=True))
    # An earlier migration may have added the column from the models without its foreign key, so each is checked
    has_column = 'fee_ledger_transaction_id' in _columns('finance_payments')
    keys = sa.inspect(op.get_bind()).get_foreign_keys('finance_payments')
    has_key = any(key['constrained_columns'] == ['fee_ledger_transaction_id'] for key in keys)
    has_check = PAID_BY_CHECK in {c['name'] for c in sa.inspect(op.get_bind()).get_check_constraints('finance_payments')}
    if not has_column or not has_key or not has_check:
        with op.batch_alter_table('finance_payments') as batch_op:
            if not has_check:
                batch_op.create_check_constraint(PAID_BY_CHECK,
                                                 'paid_by IS NULL OR ' + _one_of('paid_by', ('bank_transfer', 'stripe_link')))
            if not has_column:
                batch_op.add_column(sa.Column('fee_ledger_transaction_id', sa.Integer(), nullable=True))
            if not has_key:
                batch_op.create_foreign_key(FEE_FK, 'finance_ledger_transactions', ['fee_ledger_transaction_id'], ['id'],
                                            ondelete='SET NULL')

    if 'finance_billing_requests' not in existing:
        op.create_table(
            'finance_billing_requests',
            _id(),
            sa.Column('source', sa.String(32), nullable=False),
            sa.Column('request_id', sa.String(36), nullable=False),
            sa.Column('kind', sa.String(20), nullable=False),
            sa.Column('agreement_number', sa.String(20), nullable=False),
            sa.Column('payer_id', sa.String(36), nullable=False),
            sa.Column('request', sa.JSON(), nullable=False),
            sa.Column('state', sa.String(20), nullable=False),
            sa.Column('invoice_id', sa.Integer(),
                      sa.ForeignKey('finance_sales_invoices.id', ondelete='SET NULL'), nullable=True),
            sa.Column('earlier_invoices', sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            sa.Column('closed_by_name', sa.String(255), nullable=True),
            sa.Column('closed_at', sa.DateTime(), nullable=True),
            sa.Column('closed_reason', sa.Text(), nullable=True),
            sa.Column('cancelled_by_name', sa.String(255), nullable=True),
            sa.Column('cancelled_at', sa.DateTime(), nullable=True),
            sa.Column('cancel_reason', sa.Text(), nullable=True),
            sa.Column('version', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('received_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint('source', 'request_id', name='uq_finance_billing_requests_source_request'),
            sa.CheckConstraint(_one_of('kind', ('contract', 'added_lines', 'existing_invoice')),
                               name='ck_finance_billing_requests_kind'),
            sa.CheckConstraint(_one_of('state', ('waiting_payer', 'waiting_link', 'drafted', 'refused', 'withdrawn')),
                               name='ck_finance_billing_requests_state'),
        )
        op.create_index('ix_finance_billing_requests_invoice_id', 'finance_billing_requests', ['invoice_id'])
        op.create_index('ix_finance_billing_requests_payer', 'finance_billing_requests', ['source', 'payer_id'])
        op.create_index('ix_finance_billing_requests_state', 'finance_billing_requests', ['state'])

    if 'finance_payer_matches' not in existing:
        op.create_table(
            'finance_payer_matches',
            _id(),
            sa.Column('source', sa.String(32), nullable=False),
            sa.Column('payer_id', sa.String(36), nullable=False),
            sa.Column('customer_id', sa.Integer(),
                      sa.ForeignKey('finance_customers.id', ondelete='RESTRICT'), nullable=False),
            sa.Column('matched_by', sa.String(255), nullable=False),
            sa.Column('matched_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint('source', 'payer_id', name='uq_finance_payer_matches_source_payer'),
        )
        op.create_index('ix_finance_payer_matches_customer_id', 'finance_payer_matches', ['customer_id'])

    if 'finance_billing_differences' not in existing:
        op.create_table(
            'finance_billing_differences',
            _id(),
            sa.Column('source', sa.String(32), nullable=False),
            sa.Column('request_id', sa.String(36), nullable=False),
            sa.Column('kind', sa.String(30), nullable=False),
            sa.Column('source_side', sa.JSON(), nullable=True),
            sa.Column('finance_side', sa.JSON(), nullable=True),
            sa.Column('first_seen_at', sa.DateTime(), nullable=False),
            sa.Column('last_seen_at', sa.DateTime(), nullable=False),
            sa.Column('resolved_at', sa.DateTime(), nullable=True),
            sa.CheckConstraint(_one_of('kind', ('missing_in_finance', 'unknown_to_contracts', 'state_differs',
                                                'cover_not_started', 'message_parked')),
                               name='ck_finance_billing_differences_kind'),
        )
        op.create_index('uq_finance_billing_differences_open', 'finance_billing_differences',
                        ['source', 'request_id', 'kind'], unique=True,
                        sqlite_where=sa.text('resolved_at IS NULL'), postgresql_where=sa.text('resolved_at IS NULL'))

    if 'finance_billing_checks' not in existing:
        op.create_table(
            'finance_billing_checks',
            _id(),
            sa.Column('source', sa.String(32), nullable=False),
            sa.Column('started_at', sa.DateTime(), nullable=False),
            sa.Column('finished_at', sa.DateTime(), nullable=True),
            sa.Column('ok', sa.Boolean(), nullable=True),
            sa.Column('error', sa.String(200), nullable=True),
        )
        op.create_index('ix_finance_billing_checks_source_started', 'finance_billing_checks', ['source', 'started_at'])


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
    with op.batch_alter_table('finance_payments') as batch_op:
        foreign_keys = sa.inspect(op.get_bind()).get_foreign_keys('finance_payments')
        for key in foreign_keys:
            if key['constrained_columns'] == ['fee_ledger_transaction_id'] and key['name']:
                batch_op.drop_constraint(key['name'], type_='foreignkey')
        if PAID_BY_CHECK in {c['name'] for c in sa.inspect(op.get_bind()).get_check_constraints('finance_payments')}:
            batch_op.drop_constraint(PAID_BY_CHECK, type_='check')
        batch_op.drop_column('fee_ledger_transaction_id')
        batch_op.drop_column('paid_by')
    with op.batch_alter_table('finance_sales_invoices') as batch_op:
        batch_op.drop_column('payment_link')
