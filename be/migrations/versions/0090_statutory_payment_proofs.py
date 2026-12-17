"""0090_statutory_payment_proofs

Proof of payment for statutory remittances: finance_attachments gets payment_id (FK to finance_payments, CASCADE),
unique so a payment holds one proof (a new upload replaces it), and ck_finance_attachments_one_parent counts it as an
eighth parent. Nothing is copied: existing remittances simply have no proof yet.

Revision ID: 0090_statutory_payment_proofs
Revises: 0089_employee_legal_name_ar
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0090_statutory_payment_proofs"
down_revision: Union[str, None] = "0089_employee_legal_name_ar"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CHECK = "ck_finance_attachments_one_parent"
OLD_PARENTS = ("subscription_charge_id", "statement_import_id", "ledger_transaction_id", "cheque_id", "checkpoint_id", "sales_invoice_id", "bill_id")
NEW_PARENTS = OLD_PARENTS + ("payment_id",)


def _count_sql(parents) -> str:
    return "(" + " + ".join(f"CASE WHEN {p} IS NULL THEN 0 ELSE 1 END" for p in parents) + ") = 1"


def _replace_check(parents) -> None:
    existing = {c.get("name") for c in sa.inspect(op.get_bind()).get_check_constraints("finance_attachments")}
    with op.batch_alter_table("finance_attachments") as batch_op:
        if CHECK in existing:
            batch_op.drop_constraint(CHECK, type_="check")
        batch_op.create_check_constraint(CHECK, _count_sql(parents))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "finance_attachments" not in insp.get_table_names() or "finance_payments" not in insp.get_table_names():
        return
    cols = {c["name"] for c in insp.get_columns("finance_attachments")}
    has_fk = any(fk["constrained_columns"] == ["payment_id"] for fk in insp.get_foreign_keys("finance_attachments"))
    has_index = any(i["column_names"] == ["payment_id"] and not i["unique"] for i in insp.get_indexes("finance_attachments"))
    if "payment_id" not in cols or not has_fk or not has_index:
        with op.batch_alter_table("finance_attachments") as batch_op:
            if "payment_id" not in cols:
                batch_op.add_column(sa.Column("payment_id", sa.Integer(), nullable=True))
            if not has_fk:
                batch_op.create_foreign_key("fk_finance_attachments_payment_id", "finance_payments", ["payment_id"], ["id"], ondelete="CASCADE")
            if not has_index:
                batch_op.create_index("ix_finance_attachments_payment_id", ["payment_id"])
    checks = {c.get("name"): c.get("sqltext", "") for c in sa.inspect(bind).get_check_constraints("finance_attachments")}
    if "payment_id" not in str(checks.get(CHECK, "")):
        _replace_check(NEW_PARENTS)
    if "uq_finance_attachments_payment_id" not in {i["name"] for i in sa.inspect(bind).get_indexes("finance_attachments")}:
        op.create_index("uq_finance_attachments_payment_id", "finance_attachments", ["payment_id"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "finance_attachments" not in insp.get_table_names():
        return
    if "payment_id" not in {c["name"] for c in insp.get_columns("finance_attachments")}:
        return
    bind.execute(sa.text("DELETE FROM finance_attachments WHERE payment_id IS NOT NULL"))
    _replace_check(OLD_PARENTS)
    insp = sa.inspect(bind)
    indexes = {i["name"] for i in insp.get_indexes("finance_attachments")}
    fks = {fk["name"] for fk in insp.get_foreign_keys("finance_attachments")}
    with op.batch_alter_table("finance_attachments") as batch_op:
        for name in ("uq_finance_attachments_payment_id", "ix_finance_attachments_payment_id"):
            if name in indexes:
                batch_op.drop_index(name)
        if "fk_finance_attachments_payment_id" in fks:
            batch_op.drop_constraint("fk_finance_attachments_payment_id", type_="foreignkey")
        batch_op.drop_column("payment_id")
