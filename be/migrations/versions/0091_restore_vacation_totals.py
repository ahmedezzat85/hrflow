"""0091_restore_vacation_totals

Data repair. The old edit-employee form filled "Vacation days a year" with the days left, so saving an employee
stored that as the yearly total (fixed in the form by e6ed9f8). Six employees saved on 2026-12-13 are reset to 21.

A row changes only when it still holds the damaged number AND the audit log shows that save, so a total already
corrected by hand, and any other database, is left alone. There is no downgrade: the old numbers were wrong.

Revision ID: 0091_restore_vacation_totals
Revises: 0090_statutory_payment_proofs
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0091_restore_vacation_totals"
down_revision: Union[str, None] = "0090_statutory_payment_proofs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# employee id -> the damaged total
DAMAGED = {3: 15, 4: 19, 5: 6, 6: 10, 7: 17, 9: 11}
CORRECT = 21

_REPAIR = sa.text(
    "UPDATE employees SET vac_total = :correct WHERE id = :id AND vac_total = :damaged AND EXISTS ("
    "SELECT 1 FROM audit_log WHERE action = 'employee.update' AND target_type = 'employee' "
    "AND target_id = :target AND timestamp LIKE '2026-12-13%')"
)


def upgrade() -> None:
    bind = op.get_bind()
    tables = sa.inspect(bind).get_table_names()
    if "employees" not in tables or "audit_log" not in tables:
        return
    for emp_id, damaged in DAMAGED.items():
        bind.execute(_REPAIR, {"correct": CORRECT, "id": emp_id, "damaged": damaged, "target": str(emp_id)})


def downgrade() -> None:
    pass
