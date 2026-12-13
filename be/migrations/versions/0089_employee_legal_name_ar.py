"""Employee Arabic full name (D-071): nullable employees.legal_name_ar, for Arabic exports and letters.

Revision ID: 0089_employee_legal_name_ar
Revises: 0088_tax_status_egp_only
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0089_employee_legal_name_ar"
down_revision: Union[str, None] = "0088_tax_status_egp_only"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns():
    insp = sa.inspect(op.get_bind())
    if "employees" not in insp.get_table_names():
        return None
    return {c["name"] for c in insp.get_columns("employees")}


def upgrade() -> None:
    existing = _columns()
    if existing is not None and "legal_name_ar" not in existing:
        op.add_column("employees", sa.Column("legal_name_ar", sa.String(length=255), nullable=True))


def downgrade() -> None:
    existing = _columns()
    if existing is not None and "legal_name_ar" in existing:
        with op.batch_alter_table("employees") as batch:
            batch.drop_column("legal_name_ar")
