"""0083_revenue_reversal_once

A revenue receipt is reversed at most once. The reversal row carries reference REV-<receipt id>; this partial unique
index makes a second one impossible even when two requests race past the service's check (audit 2026-11 follow-up
to M-12). Existing duplicates, if any, stop the migration with their references so they can be resolved by hand.

Revision ID: 0083_revenue_reversal_once
Revises: 0082_audit_log_target_index
Create Date: 2026-11-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0083_revenue_reversal_once'
down_revision: Union[str, None] = '0082_audit_log_target_index'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = 'uq_finance_ledger_revenue_reversal'
WHERE = "source = 'revenue_receipt_reversal'"


def upgrade() -> None:
    bind = op.get_bind()
    if INDEX in {i['name'] for i in sa.inspect(bind).get_indexes('finance_ledger_transactions')}:
        return
    dups = bind.execute(sa.text(
        f"SELECT reference, COUNT(*) AS n FROM finance_ledger_transactions WHERE {WHERE} "
        "GROUP BY reference HAVING COUNT(*) > 1")).fetchall()
    if dups:
        refs = ", ".join(f"{r[0]} ({r[1]} rows)" for r in dups)
        raise RuntimeError(f"Revenue receipts reversed more than once: {refs}. Delete the extra reversal rows, then rerun.")
    op.create_index(INDEX, 'finance_ledger_transactions', ['reference'], unique=True,
                    sqlite_where=sa.text(WHERE), postgresql_where=sa.text(WHERE))


def downgrade() -> None:
    if INDEX in {i['name'] for i in sa.inspect(op.get_bind()).get_indexes('finance_ledger_transactions')}:
        op.drop_index(INDEX, table_name='finance_ledger_transactions')
