"""0093_vendor_default_taxable

D-069. Every vendor except Miscellaneous gets Taxable as its default tax status, so its new bills are never empty.
Only vendors that have no default yet are changed, so a default someone chose stays. A new vendor takes the same
default when it is created (the application does that, not this migration).

Downgrade does nothing: it cannot tell these defaults from ones people chose, and they are harmless.

Revision ID: 0093_vendor_default_taxable
Revises: 0092_sheet_invoice_numbers_translations
Create Date: 2026-12-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0093_vendor_default_taxable'
down_revision: Union[str, None] = '0092_sheet_invoice_numbers_translations'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if 'finance_vendors' not in inspector.get_table_names():
        return
    if 'default_tax_status' not in {c['name'] for c in inspector.get_columns('finance_vendors')}:
        return
    op.execute(
        "UPDATE finance_vendors SET default_tax_status = 'taxable' "
        "WHERE default_tax_status IS NULL AND lower(name) NOT LIKE 'miscellaneous%'"
    )


def downgrade() -> None:
    pass
