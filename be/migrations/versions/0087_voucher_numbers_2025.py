"""0087_voucher_numbers_2025

D-066. Numbers the 2025 records that were entered before voucher numbering existed (D-063 gave them none), so the 2025
accountant sheet can carry the HRFlow voucher number.

What gets a number (the same set D-063 numbers going forward, only where the number is still empty):
  - vendor bills that were approved (not draft, pending, rejected or void), except overseas `SUB-` subscription bills,
    dated by their first payment, or by their issue date while unpaid;
  - payroll runs that were approved and pay internal salaries, dated by their payment date (or period end);
  - statutory remittance payments that are not reversed, dated by their payment date.
Insurance claim payments are not included: HRFlow pays no claim dated before 2026.

Only records whose date falls in 2025 are touched. They are numbered `25nnnn` in date order (same day: bills, then
salary runs, then remittances, each by id). Existing numbers never change, and the 2025 counter is moved past them.

Downgrade clears every `25nnnn` number and the 2025 counter. No other path issues 2025 numbers: live numbering uses
the year of the approval, which is 2026 or later.

Revision ID: 0087_voucher_numbers_2025
Revises: 0086_bill_tax_status
Create Date: 2026-12-03
"""
import logging
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0087_voucher_numbers_2025'
down_revision: Union[str, None] = '0086_bill_tax_status'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = logging.getLogger("alembic.runtime.migration")

YEAR = 2025
PREFIX = "25"

BILLS = """
SELECT b.id,
       COALESCE((SELECT MIN(p.payment_date) FROM finance_payments p
                 WHERE p.related_bill_id = b.id AND p.is_reversed = FALSE), b.issue_date) AS paper_date
FROM finance_bills b
WHERE b.voucher_number IS NULL
  AND b.status IN ('approved', 'scheduled', 'partially_paid', 'paid')
  AND UPPER(COALESCE(b.bill_number, '')) NOT LIKE 'SUB-%'
"""

RUNS = """
SELECT r.id, COALESCE(NULLIF(r.payment_date, ''), r.period_end) AS paper_date
FROM finance_payroll_runs r
WHERE r.voucher_number IS NULL
  AND r.status IN ('approved', 'finalized', 'partially_paid', 'paid')
  AND EXISTS (SELECT 1 FROM finance_payroll_lines l
              WHERE l.payroll_run_id = r.id AND COALESCE(l.compensation_type, '') <> 'external_usd')
"""

REMITTANCES = """
SELECT p.id, p.payment_date AS paper_date
FROM finance_payments p
WHERE p.voucher_number IS NULL
  AND p.related_statutory_obligation_id IS NOT NULL
  AND p.is_reversed = FALSE
"""

# (table to update, query); the order is the tie-break between records of the same date
SOURCES = [
    ("finance_bills", BILLS),
    ("finance_payroll_runs", RUNS),
    ("finance_payments", REMITTANCES),
]
TABLES = [table for table, _ in SOURCES]
REQUIRED = set(TABLES) | {"finance_payroll_lines", "finance_voucher_counters"}


def _ready(bind) -> bool:
    return REQUIRED <= set(sa.inspect(bind).get_table_names())


def _last_used(bind) -> int:
    counter = bind.execute(sa.text("SELECT last_seq FROM finance_voucher_counters WHERE year = :y"), {"y": YEAR}).scalar()
    used = [int(counter or 0)]
    for table in TABLES:
        rows = bind.execute(sa.text(f"SELECT voucher_number FROM {table} WHERE voucher_number LIKE '{PREFIX}%'"))
        used.extend(int(number[2:]) for (number,) in rows if number[2:].isdigit())
    return max(used)


def upgrade() -> None:
    bind = op.get_bind()
    if not _ready(bind):
        return
    records = []
    for order, (table, query) in enumerate(SOURCES):
        for record_id, paper_date in bind.execute(sa.text(query)):
            if str(paper_date or "").startswith(f"{YEAR}-"):
                records.append((str(paper_date)[:10], order, record_id, table))
    if not records:
        return

    seq = _last_used(bind)
    counts = dict.fromkeys(TABLES, 0)
    for _, _, record_id, table in sorted(records):
        seq += 1
        bind.execute(sa.text(f"UPDATE {table} SET voucher_number = :n WHERE id = :id"),
                     {"n": f"{PREFIX}{seq:04d}", "id": record_id})
        counts[table] += 1

    updated = bind.execute(sa.text("UPDATE finance_voucher_counters SET last_seq = :s WHERE year = :y"),
                           {"s": seq, "y": YEAR})
    if updated.rowcount == 0:
        bind.execute(sa.text("INSERT INTO finance_voucher_counters (year, last_seq) VALUES (:y, :s)"),
                     {"s": seq, "y": YEAR})
    logger.info("0087: numbered %s records of %s: %s", len(records), YEAR, counts)


def downgrade() -> None:
    bind = op.get_bind()
    if not _ready(bind):
        return
    for table in TABLES:
        bind.execute(sa.text(f"UPDATE {table} SET voucher_number = NULL WHERE voucher_number LIKE '{PREFIX}%'"))
    bind.execute(sa.text("DELETE FROM finance_voucher_counters WHERE year = :y"), {"y": YEAR})
