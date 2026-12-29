"""Billing through Finance: the only Support migration of M6 (BIL-1a).

It adds the billing tables to `contracts` and the billing kinds of event. Nothing writes them yet. The runtime login
cannot delete from the new tables.

Revision ID: 0010
Revises: 0009
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

NEW_TABLES = ("billing_request", "billing_request_line", "invoice_ref", "payment_alert")

# The kinds of 0009, then what M6 adds
OLD_MANAGER = ("released", "release_kept_waiting", "grace_given", "free_given", "free_changed", "cloud_set",
               "cloud_changed", "cloud_confirmed", "cloud_refused", "cover_ended", "contract_cancelled", "sla_changed",
               "sla_confirmed", "sla_archived", "hours_changed", "hours_confirmed", "contract_policy_changed",
               "client_moved", "import_refused")
OLD_OTHER = ("deal_saved", "agreed", "back_to_proposed", "lost", "release_asked", "lines_added", "free_year_started",
             "not_renewing", "imported")
NEW_MANAGER = ("payment_reversal_noted",)
NEW_OTHER = ("billing_asked", "billing_cancel_asked", "billing_link_asked", "billing_drafted", "billing_refused",
             "billing_withdrawn", "billing_linked", "invoice_sent", "invoice_voided", "invoice_replaced",
             "invoice_part_paid", "invoice_paid", "payment_reversed", "cover_started", "cover_not_started")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _written(column: str) -> str:
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _id() -> sa.Column:
    return sa.Column("id", sa.String(36), primary_key=True)


def _ref(name: str, target: str, null: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(36), sa.ForeignKey(target), nullable=null)


def _text(name: str, length: int | None = None, null: bool = True, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.String(length) if length else sa.Text(), nullable=null, server_default=default)


def _moment(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True))


def _created(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def _money(name: str, null: bool = True) -> sa.Column:
    return sa.Column(name, sa.Numeric(14, 2), nullable=null)


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1"))


def _list(name: str) -> sa.Column:
    return sa.Column(name, JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb"))


def _table(name: str, *items, **checks: str) -> None:
    op.create_table(name, *items, *[sa.CheckConstraint(sql, name=check) for check, sql in checks.items()],
                    schema="contracts")


def _index(name: str, table: str, columns: list[str], where: str | None = None, unique: bool = False) -> None:
    op.create_index(name, table, columns, unique=unique, schema="contracts",
                    postgresql_where=sa.text(where) if where else None)


def _event_kinds(manager: tuple[str, ...], other: tuple[str, ...]) -> None:
    for name in ("kind", "reason"):
        op.drop_constraint(op.f(f"ck_event_{name}"), "event", schema="contracts", type_="check")
    op.create_check_constraint("kind", "event", _one_of("kind", manager + other), schema="contracts")
    op.create_check_constraint(
        "reason", "event", f"CASE WHEN {_one_of('kind', manager)} THEN actor_id IS NOT NULL AND "
                           f"{_written('manager_reason')} ELSE manager_reason IS NULL END", schema="contracts")


def upgrade() -> None:
    _table("billing_request", _id(), _ref("agreement_id", "contracts.agreement.id"), _text("kind", 20, null=False),
           _ref("billed_to_id", "clients.client.id"), _text("currency", 3, null=False),
           _text("existing_invoice_number", 50), _text("note"),
           _ref("replaces_id", "contracts.billing_request.id", null=True),
           _text("state", 10, null=False, default="open"), _text("closed_by_name", 255), _moment("closed_at"),
           _text("closed_reason"), _text("cancel_asked_by", 64), _moment("cancel_asked_at"), _text("cancel_reason"),
           _text("asked_by", 64, null=False), _created("asked_at"), _version(),
           kind=_one_of("kind", ("contract", "added_lines", "existing_invoice")),
           state=_one_of("state", ("open", "refused", "withdrawn")),
           currency="currency ~ '^[A-Z]{3}$'",
           existing="(kind = 'existing_invoice') = (existing_invoice_number IS NOT NULL) AND "
                    f"(existing_invoice_number IS NULL OR {_written('existing_invoice_number')})",
           closed="CASE WHEN state = 'open' THEN num_nonnulls(closed_by_name, closed_at, closed_reason) = 0 "
                  "ELSE closed_at IS NOT NULL END",
           cancel="num_nonnulls(cancel_asked_by, cancel_asked_at, cancel_reason) = 0 OR "
                  f"(num_nonnulls(cancel_asked_by, cancel_asked_at) = 2 AND {_written('cancel_reason')})")
    _index("uq_billing_request_replaces", "billing_request", ["replaces_id"], unique=True)
    _index("ix_billing_request_agreement_id", "billing_request", ["agreement_id"])
    _index("ix_billing_request_state", "billing_request", ["state"])

    _table("billing_request_line", _id(), _ref("request_id", "contracts.billing_request.id"),
           _ref("agreement_line_id", "contracts.agreement_line.id"), _ref("product_id", "clients.product_ref.id"),
           _ref("site_id", "clients.client_site.id"), _text("description", 255, null=False),
           sa.Column("period_start", sa.Date()), sa.Column("period_end", sa.Date()), _money("amount"),
           sa.Column("live", sa.Boolean(), nullable=False, server_default=sa.true()),
           amount="amount >= 0", period="period_end >= period_start")
    _index("uq_billing_request_line_live", "billing_request_line", ["agreement_line_id"], "live", unique=True)
    _index("ix_billing_request_line_request_id", "billing_request_line", ["request_id"])

    _table("invoice_ref",
           sa.Column("request_id", sa.String(36), sa.ForeignKey("contracts.billing_request.id"), primary_key=True),
           _text("state", 16, null=False), _text("invoice_number", 50), _text("status", 16),
           sa.Column("issue_date", sa.Date()), sa.Column("due_date", sa.Date()), _text("currency", 3), _money("total"),
           _money("paid"), _money("withheld"), _money("open_amount"), _list("payments"), _list("previous_numbers"),
           sa.Column("source_version", sa.BigInteger(), nullable=False), _created("received_at"),
           state=_one_of("state", ("waiting_payer", "waiting_link", "drafted", "refused", "withdrawn")),
           status=_one_of("status", ("draft", "sent", "partially_paid", "paid", "void")),
           invoice="num_nonnulls(invoice_number, status, currency, total, paid, withheld, open_amount) IN (0, 7)",
           currency="currency ~ '^[A-Z]{3}$'")

    _table("payment_alert", _id(), _ref("request_id", "contracts.billing_request.id"),
           _text("payment_id", 64, null=False), _money("amount", null=False), _text("currency", 3, null=False),
           sa.Column("reversed_on", sa.Date()), _created("raised_at"), _text("noted_by", 64), _moment("noted_at"),
           _text("noted_reason"), _moment("resolved_at"), _version(),
           sa.UniqueConstraint("request_id", "payment_id", name="uq_payment_alert_payment"),
           currency="currency ~ '^[A-Z]{3}$'",
           noted="num_nonnulls(noted_by, noted_at, noted_reason) = 0 OR "
                 f"(num_nonnulls(noted_by, noted_at) = 2 AND {_written('noted_reason')})")

    _event_kinds(OLD_MANAGER + NEW_MANAGER, OLD_OTHER + NEW_OTHER)
    app = _app_role()
    for table in NEW_TABLES:
        op.execute(f'REVOKE DELETE ON contracts.{table} FROM "{app}"')


def downgrade() -> None:
    # Fails, rather than lose history, when an event of a new kind exists
    _event_kinds(OLD_MANAGER, OLD_OTHER)
    for table in reversed(NEW_TABLES):
        op.drop_table(table, schema="contracts")
