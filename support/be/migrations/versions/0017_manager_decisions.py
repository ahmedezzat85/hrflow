"""Manager decisions (M10-5: PAY-2).

It adds what a ticket owes for work before its money, the trusted limits, the price of a critical job set after the
work, the pause of a ticket, and four kinds of manager decision. The runtime login cannot delete a charge or a limit.

Revision ID: 0017
Revises: 0016
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

MANAGER = ("released", "release_kept_waiting", "grace_given", "free_given", "free_changed", "cloud_set",
           "cloud_changed", "cloud_confirmed", "cloud_refused", "cover_ended", "contract_cancelled", "sla_changed",
           "sla_confirmed", "sla_archived", "hours_changed", "hours_confirmed", "contract_policy_changed",
           "client_moved", "import_refused", "payment_reversal_noted")
NEW_MANAGER = ("charge_waived", "trust_limit_set", "reversal_continued", "reversal_paused")
OTHER = ("deal_saved", "agreed", "back_to_proposed", "lost", "release_asked", "lines_added", "free_year_started",
         "not_renewing", "imported", "billing_asked", "billing_cancel_asked", "billing_link_asked", "billing_drafted",
         "billing_refused", "billing_withdrawn", "billing_linked", "invoice_sent", "invoice_voided",
         "invoice_replaced", "invoice_part_paid", "invoice_paid", "payment_reversed", "cover_started",
         "cover_not_started", "job_withdrawn")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _written(column: str) -> str:
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _events(manager: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_event_kind"), "event", schema="contracts", type_="check")
    op.create_check_constraint("kind", "event", _one_of("kind", manager + OTHER), schema="contracts")
    op.drop_constraint(op.f("ck_event_reason"), "event", schema="contracts", type_="check")
    op.create_check_constraint(
        "reason", "event",
        f"CASE WHEN {_one_of('kind', manager)} THEN actor_id IS NOT NULL AND {_written('manager_reason')} "
        "ELSE manager_reason IS NULL END", schema="contracts")


def _accepted(after_work: bool) -> None:
    answered = f"(answered_at IS NOT NULL AND answered_how IS NOT NULL AND {_written('answered_name')})"
    op.drop_constraint(op.f("ck_ticket_offer_accepted"), "ticket_offer", schema="desk", type_="check")
    op.create_check_constraint(
        "accepted", "ticket_offer",
        "state <> 'accepted' OR (agreement_id IS NOT NULL AND "
        + (f"(after_work OR {answered}))" if after_work else f"{answered[1:-1]})"), schema="desk")


def upgrade() -> None:
    # The kinds of the history that name no person (messages of HRFlow) keep their place in the list.
    bind = op.get_bind()
    present = bind.execute(sa.text(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'ck_event_kind'")).scalar_one()
    missing = [kind for kind in MANAGER + OTHER if f"'{kind}'" not in present]
    if missing:
        raise RuntimeError(f"unexpected kinds of contract event: {missing}")
    _events(MANAGER + NEW_MANAGER)
    op.add_column("ticket", sa.Column("held", sa.Boolean(), nullable=False, server_default=sa.text("false")),
                  schema="desk")
    op.add_column("ticket_offer", sa.Column("after_work", sa.Boolean(), nullable=False,
                                            server_default=sa.text("false")), schema="desk")
    _accepted(True)
    op.create_table(
        "charge",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("desk.ticket.id"), nullable=False),
        sa.Column("client_id", sa.String(36), sa.ForeignKey("clients.client.id"), nullable=False),
        sa.Column("offer_id", sa.String(36), sa.ForeignKey("desk.ticket_offer.id")),
        sa.Column("basis", sa.String(10), nullable=False),
        sa.Column("extra", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("dropped_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.clock_timestamp()),
        sa.Column("settle_by", sa.Date(), nullable=False),
        sa.Column("waived_by", sa.String(64)),
        sa.Column("waived_at", sa.DateTime(timezone=True)),
        sa.Column("waived_reason", sa.Text()),
        sa.Column("reversed_at", sa.DateTime(timezone=True)),
        sa.Column("reversal_choice", sa.String(8)),
        sa.Column("chosen_by", sa.String(64)),
        sa.Column("chosen_at", sa.DateTime(timezone=True)),
        sa.Column("chosen_reason", sa.Text()),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint(_one_of("basis", ("critical", "trusted", "release", "reversed")), name="basis"),
        sa.CheckConstraint("offer_id IS NOT NULL OR basis = 'critical'", name="offer"),
        sa.CheckConstraint("num_nonnulls(waived_by, waived_at, waived_reason) = 0 OR "
                           f"(num_nonnulls(waived_by, waived_at) = 2 AND {_written('waived_reason')})", name="waived"),
        sa.CheckConstraint(_one_of("reversal_choice", ("continue", "pause")), name="choice"),
        sa.CheckConstraint("reversal_choice IS NULL OR (reversed_at IS NOT NULL AND "
                           f"num_nonnulls(chosen_by, chosen_at) = 2 AND {_written('chosen_reason')})", name="chosen"),
        sa.UniqueConstraint("offer_id", name="uq_charge_offer_id"),
        schema="desk")
    op.create_index("ix_charge_ticket_id", "charge", ["ticket_id"], schema="desk")
    op.create_index("ix_charge_client_id", "charge", ["client_id"], schema="desk")
    op.create_index("uq_charge_unpriced", "charge", ["ticket_id"], unique=True, schema="desk",
                    postgresql_where=sa.text("offer_id IS NULL AND waived_at IS NULL AND dropped_at IS NULL"))
    op.create_table(
        "trusted_limit",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("client_id", sa.String(36), sa.ForeignKey("clients.client.id"), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("set_by", sa.String(64), nullable=False),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.UniqueConstraint("client_id", "currency", name="uq_trusted_limit_client_id"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        sa.CheckConstraint("amount >= 0", name="amount"),
        sa.CheckConstraint(_written("reason"), name="reason"),
        schema="desk")
    op.execute(f'REVOKE DELETE ON desk.charge, desk.trusted_limit FROM "{_app_role()}"')


def downgrade() -> None:
    op.drop_table("trusted_limit", schema="desk")
    op.drop_table("charge", schema="desk")
    _accepted(False)
    op.drop_column("ticket_offer", "after_work", schema="desk")
    op.drop_column("ticket", "held", schema="desk")
    _events(MANAGER)
