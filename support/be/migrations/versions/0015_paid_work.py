"""Paid work on a ticket (M10-4: PAY-1).

It adds the hourly rates, the price offered on a ticket, the kind of an agreement (a contract, or one paid job), one
kind of contract event and one kind of notice. The runtime login cannot delete a rate or an offer.

Revision ID: 0015
Revises: 0014
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

MANAGER = ("released", "release_kept_waiting", "grace_given", "free_given", "free_changed", "cloud_set",
           "cloud_changed", "cloud_confirmed", "cloud_refused", "cover_ended", "contract_cancelled", "sla_changed",
           "sla_confirmed", "sla_archived", "hours_changed", "hours_confirmed", "contract_policy_changed",
           "client_moved", "import_refused", "payment_reversal_noted")
OTHER = ("deal_saved", "agreed", "back_to_proposed", "lost", "release_asked", "lines_added", "free_year_started",
         "not_renewing", "imported", "billing_asked", "billing_cancel_asked", "billing_link_asked", "billing_drafted",
         "billing_refused", "billing_withdrawn", "billing_linked", "invoice_sent", "invoice_voided",
         "invoice_replaced", "invoice_part_paid", "invoice_paid", "payment_reversed", "cover_started",
         "cover_not_started")
NOTICES = ("new_ticket", "assigned", "mentioned", "waiting_reminder", "deadline_near", "deadline_missed")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _written(column: str) -> str:
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _kinds(events: tuple[str, ...], notices: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_event_kind"), "event", schema="contracts", type_="check")
    op.create_check_constraint("kind", "event", _one_of("kind", events), schema="contracts")
    op.drop_constraint(op.f("ck_notice_kind"), "notice", schema="desk")
    op.create_check_constraint("kind", "notice", _one_of("kind", notices), schema="desk")


def upgrade() -> None:
    op.add_column("agreement", sa.Column("kind", sa.String(10), nullable=False, server_default="contract"),
                  schema="contracts")
    op.create_check_constraint("kind", "agreement", _one_of("kind", ("contract", "paid_job")), schema="contracts")
    op.create_table(
        "hourly_rate",
        sa.Column("currency", sa.String(3), primary_key=True),
        sa.Column("rate", sa.Numeric(14, 2), nullable=False),
        sa.Column("set_by", sa.String(64), nullable=False),
        sa.Column("set_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        sa.CheckConstraint("rate > 0", name="rate"),
        schema="contracts")
    op.create_table(
        "ticket_offer",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("desk.ticket.id"), nullable=False),
        sa.Column("client_product_id", sa.String(36), sa.ForeignKey("clients.client_product.id"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("extra", sa.Boolean(), nullable=False),
        sa.Column("hours", sa.Integer()),
        sa.Column("rate", sa.Numeric(14, 2)),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("billed_to_id", sa.String(36), sa.ForeignKey("clients.client.id"), nullable=False),
        sa.Column("cover_starts", sa.Date()),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("state", sa.String(10), nullable=False),
        sa.Column("sent_by", sa.String(64), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answered_name", sa.String(200)),
        sa.Column("answered_how", sa.String(10)),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("recorded_by", sa.String(64)),
        sa.Column("agreement_id", sa.String(36), sa.ForeignKey("contracts.agreement.id")),
        sa.CheckConstraint(_one_of("kind", ("hours", "fixed", "annual")), name="kind"),
        sa.CheckConstraint(_one_of("state", ("sent", "accepted", "declined", "withdrawn")), name="state"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        sa.CheckConstraint("amount > 0 AND (rate IS NULL OR rate > 0)", name="amounts"),
        sa.CheckConstraint("(kind = 'hours') = (hours IS NOT NULL AND rate IS NOT NULL) "
                           "AND (hours IS NULL OR hours > 0)", name="hours"),
        sa.CheckConstraint("kind = 'hours' OR NOT extra", name="extra"),
        sa.CheckConstraint("(kind = 'annual') = (cover_starts IS NOT NULL)", name="cover_starts"),
        sa.CheckConstraint(_written("message"), name="message"),
        sa.CheckConstraint(_one_of("answered_how", ("phone", "email", "chat", "in_person")), name="answered_how"),
        sa.CheckConstraint("state <> 'accepted' OR (agreement_id IS NOT NULL AND answered_at IS NOT NULL "
                           "AND answered_how IS NOT NULL AND " + _written("answered_name") + ")", name="accepted"),
        schema="desk")
    op.create_index("ix_ticket_offer_ticket_id", "ticket_offer", ["ticket_id"], schema="desk")
    op.create_index("ix_ticket_offer_agreement_id", "ticket_offer", ["agreement_id"], schema="desk")
    op.create_index("uq_ticket_offer_sent", "ticket_offer", ["ticket_id", "extra"], unique=True, schema="desk",
                    postgresql_where=sa.text("state = 'sent'"))
    _kinds(MANAGER + OTHER + ("job_withdrawn",), (*NOTICES, "price_reminder"))
    role = _app_role()
    op.execute(f'REVOKE DELETE ON contracts.hourly_rate, desk.ticket_offer FROM "{role}"')


def downgrade() -> None:
    _kinds(MANAGER + OTHER, NOTICES)
    op.drop_table("ticket_offer", schema="desk")
    op.drop_table("hourly_rate", schema="contracts")
    op.drop_constraint(op.f("ck_agreement_kind"), "agreement", schema="contracts", type_="check")
    op.drop_column("agreement", "kind", schema="contracts")
