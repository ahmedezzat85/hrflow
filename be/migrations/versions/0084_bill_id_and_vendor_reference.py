"""0084_bill_id_and_vendor_reference

DOC-ID-1 slice 2 (D-062). `finance_bills.bill_number` becomes the company's own bill ID, BILL-<YYYY>-<nnnn>; the
vendor's own invoice number moves to the new `vendor_reference` column.

Upgrade:
  * adds `vendor_reference` (+ index);
  * copies every existing `bill_number` into `vendor_reference`, except the SUB-... number of a subscription charge's
    bill, which stays as its own number (subscription bills do not use the BILL sequence);
  * gives every other non-draft bill (void ones included) a bill ID, numbered per issue-date year in issue-date order
    (then id); drafts get none until they leave Draft;
  * replaces `uq_bills_number` (non-draft, no duplicate override) by one unique index on every non-empty number.

Downgrade restores the vendor's number into `bill_number` where there is one (a bill without a vendor number keeps its
bill ID, and so does a later bill whose restored number would repeat an earlier one), drops `vendor_reference` and
restores the old index. Bill IDs of bills that had a vendor number are lost on the way down.

Revision ID: 0084_bill_id_and_vendor_reference
Revises: 0083_revenue_reversal_once
Create Date: 2026-12-02
"""
import datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0084_bill_id_and_vendor_reference'
down_revision: Union[str, None] = '0083_revenue_reversal_once'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = 'uq_bills_number'
REF_INDEX = 'ix_finance_bills_vendor_reference'


def _indexes(bind) -> set:
    return {i['name'] for i in sa.inspect(bind).get_indexes('finance_bills')}


def _cols(bind) -> set:
    return {c['name'] for c in sa.inspect(bind).get_columns('finance_bills')}


def _year_of(issue_date, created_at) -> int:
    for value in (issue_date, created_at):
        text = str(value or '')
        if len(text) >= 4 and text[:4].isdigit():
            return int(text[:4])
    return datetime.date.today().year


def upgrade() -> None:
    bind = op.get_bind()
    if 'finance_bills' not in sa.inspect(bind).get_table_names():
        return

    already = 'vendor_reference' in _cols(bind)  # a second run must not copy bill IDs over the vendor numbers
    if not already:
        with op.batch_alter_table('finance_bills') as batch_op:
            batch_op.add_column(sa.Column('vendor_reference', sa.String(length=50), nullable=True))
    if REF_INDEX not in _indexes(bind):
        op.create_index(REF_INDEX, 'finance_bills', ['vendor_reference'])
    if INDEX in _indexes(bind):
        op.drop_index(INDEX, table_name='finance_bills')
    if already:
        op.create_index(INDEX, 'finance_bills', ['bill_number'], unique=True,
                        sqlite_where=sa.text('bill_number IS NOT NULL'), postgresql_where=sa.text('bill_number IS NOT NULL'))
        return

    rows = bind.execute(sa.text(
        "SELECT b.id, b.bill_number, b.status, b.issue_date, b.created_at, "
        "CASE WHEN EXISTS (SELECT 1 FROM finance_subscription_charges c WHERE c.linked_bill_id = b.id) "
        "THEN 1 ELSE 0 END AS is_sub FROM finance_bills b ORDER BY b.issue_date, b.id")).fetchall()

    # Subscription bills keep their own number; every other number is the vendor's
    seen_sub = set()
    for r in rows:
        if r.is_sub:
            number = r.bill_number
            if number in seen_sub:  # a repeated SUB- number (duplicate override in the old data) must stay unique
                number = f"{(number or 'SUB')[:40]}-{r.id}"
                bind.execute(sa.text("UPDATE finance_bills SET bill_number = :n WHERE id = :i"), {"n": number, "i": r.id})
            seen_sub.add(number)
        else:
            bind.execute(
                sa.text("UPDATE finance_bills SET vendor_reference = :v, bill_number = NULL WHERE id = :i"),
                {"v": r.bill_number, "i": r.id},
            )

    next_seq = {}
    for r in rows:
        if r.is_sub or r.status == 'draft':
            continue
        year = _year_of(r.issue_date, r.created_at)
        next_seq[year] = next_seq.get(year, 0) + 1
        bind.execute(
            sa.text("UPDATE finance_bills SET bill_number = :n WHERE id = :i"),
            {"n": f"BILL-{year:04d}-{next_seq[year]:04d}", "i": r.id},
        )

    op.create_index(INDEX, 'finance_bills', ['bill_number'], unique=True,
                    sqlite_where=sa.text('bill_number IS NOT NULL'), postgresql_where=sa.text('bill_number IS NOT NULL'))


def downgrade() -> None:
    bind = op.get_bind()
    if 'finance_bills' not in sa.inspect(bind).get_table_names():
        return
    if 'vendor_reference' not in _cols(bind):
        return

    if INDEX in _indexes(bind):
        op.drop_index(INDEX, table_name='finance_bills')

    rows = bind.execute(sa.text(
        "SELECT id, bill_number, vendor_reference, status FROM finance_bills ORDER BY id")).fetchall()
    used = {r.bill_number for r in rows if r.vendor_reference is None and r.bill_number}
    for r in rows:
        ref = (r.vendor_reference or '').strip()
        if not ref:
            continue
        if ref in used and r.status != 'draft':
            continue  # keep the bill ID: the old unique rule forbids the same number twice
        used.add(ref)
        bind.execute(sa.text("UPDATE finance_bills SET bill_number = :n WHERE id = :i"), {"n": ref, "i": r.id})

    if REF_INDEX in _indexes(bind):
        op.drop_index(REF_INDEX, table_name='finance_bills')
    with op.batch_alter_table('finance_bills') as batch_op:
        batch_op.drop_column('vendor_reference')

    op.create_index(
        INDEX, 'finance_bills', ['bill_number'], unique=True,
        sqlite_where=sa.text("bill_number IS NOT NULL AND is_duplicate_override = 0 AND status <> 'draft'"),
        postgresql_where=sa.text("bill_number IS NOT NULL AND is_duplicate_override = false AND status <> 'draft'"),
    )
