"""D-065: only EGP bills have a tax status; clear it on bills in any other currency.

Revision ID: 0088_tax_status_egp_only
Revises: 0087_voucher_numbers_2025
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0088_tax_status_egp_only"
down_revision: Union[str, None] = "0087_voucher_numbers_2025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE finance_bills SET tax_status = NULL WHERE tax_status IS NOT NULL AND UPPER(TRIM(currency)) <> 'EGP'")


def downgrade() -> None:
    pass  # the cleared values never applied to these bills; there is nothing to restore
