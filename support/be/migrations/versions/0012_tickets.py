"""Tickets: the only migration of M9 (TKT-0).

It adds the ticket tables of the `desk` module (ticket, messages, history, files, mentions, notices, the number counter)
and, on the staff copy, who may work tickets. The runtime login cannot delete a ticket, a notice or a number, and
cannot change or delete messages, history, file links or mentions.

Revision ID: 0012
Revises: 0011
"""
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

CLOCK = sa.func.clock_timestamp()
ADD_ONLY = ("ticket_message", "ticket_event", "ticket_file", "mention")
KEPT = ("ticket", "notice", "ticket_number")
TABLES = ("ticket_number", "notice", "mention", "ticket_file", "ticket_event", "ticket_message", "ticket")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _one_of(column: str, *values: str) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _written(column: str) -> str:
    """NULL fails it, which `btrim(x) <> ''` alone would let pass."""
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _checks(**rules: str) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(rule, name=name) for name, rule in rules.items()]


def _id() -> sa.Column:
    return sa.Column("id", sa.String(36), primary_key=True)


def _ref(name: str, target: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(36), sa.ForeignKey(target), nullable=nullable)


def _person(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(64), nullable=nullable)


def _moment(name: str, server_default=CLOCK, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, server_default=server_default)


def upgrade() -> None:
    # So that a ticket can name a product line together with its site.
    op.create_unique_constraint("uq_client_product_id_site_id", "client_product", ["id", "site_id"], schema="clients")
    op.create_table(
        "ticket", _id(),
        sa.Column("number", sa.String(20), nullable=False),
        _ref("client_id", "clients.client.id", nullable=True),
        sa.Column("site_id", sa.String(36)),
        sa.Column("client_product_id", sa.String(36)),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("came_by", sa.String(8), nullable=False),
        sa.Column("work_kind", sa.String(12), nullable=False),
        sa.Column("priority", sa.String(8), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="new"),
        _moment("status_since"),
        sa.Column("wait_reason", sa.String(20)),
        sa.Column("close_reason", sa.String(20)),
        _ref("duplicate_of_id", "desk.ticket.id", nullable=True),
        _ref("linked_to_id", "desk.ticket.id", nullable=True),
        _person("owner_id", nullable=True),
        _moment("first_contact_at", server_default=None),
        _ref("contact_id", "clients.client_contact.id", nullable=True),
        _ref("coverage_decision_id", "contracts.coverage_decision.id", nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        _moment("created_at", server_default=sa.func.now()),
        _person("created_by"),
        sa.UniqueConstraint("number", name="uq_ticket_number"),
        sa.ForeignKeyConstraint(["site_id", "client_id"],
                                ["clients.client_site.id", "clients.client_site.client_id"],
                                name="fk_ticket_site_of_client", deferrable=True, initially="DEFERRED"),
        sa.ForeignKeyConstraint(["client_product_id", "site_id"],
                                ["clients.client_product.id", "clients.client_product.site_id"],
                                name="fk_ticket_line_at_site"),
        *_checks(
            title=_written("title"),
            came_by=_one_of("came_by", "phone", "email", "chat", "internal"),
            work_kind=_one_of("work_kind", "problem", "request", "upgrade", "installation"),
            priority=_one_of("priority", "critical", "high", "normal"),
            status=_one_of("status", "new", "open", "waiting", "resolved", "closed"),
            wait_reason=_one_of("wait_reason", "client_reply", "price_or_payment", "remote_access"),
            waiting="(status = 'waiting') = (wait_reason IS NOT NULL)",
            close_reason=_one_of("close_reason", "solved", "duplicate", "client_declined", "not_our_work",
                                 "no_answer", "cancelled"),
            closed="(status = 'closed') = (close_reason IS NOT NULL)",
            duplicate="COALESCE(close_reason = 'duplicate', false) = (duplicate_of_id IS NOT NULL) "
                      "AND duplicate_of_id <> id",
            linked="linked_to_id <> id",
            new_owner="status <> 'new' OR owner_id IS NULL",
            place="(site_id IS NULL OR client_id IS NOT NULL) AND (client_product_id IS NULL OR site_id IS NOT NULL)",
            to_confirm="status <> 'closed' OR client_product_id IS NOT NULL",
            decision="coverage_decision_id IS NULL OR client_product_id IS NOT NULL"),
        schema="desk")
    for columns in (["client_id"], ["site_id"], ["client_product_id"], ["linked_to_id"], ["status", "owner_id"]):
        op.create_index(f"ix_ticket_{'_'.join(columns)}", "ticket", columns, schema="desk")

    op.create_table(
        "ticket_message", _id(),
        _ref("ticket_id", "desk.ticket.id"),
        sa.Column("channel", sa.String(6), nullable=False),
        sa.Column("direction", sa.String(3)),
        sa.Column("text", sa.Text()),
        _moment("sent_at"),
        _person("author_id"),
        sa.UniqueConstraint("id", "ticket_id", name="uq_ticket_message_id_ticket_id"),
        *_checks(channel=_one_of("channel", "client", "team"), direction=_one_of("direction", "in", "out"),
                 side="(channel = 'client') = (direction IS NOT NULL)", text="text IS NULL OR " + _written("text")),
        schema="desk")
    op.create_index("ix_ticket_message_ticket_id_sent_at", "ticket_message", ["ticket_id", "sent_at"], schema="desk")

    op.create_table(
        "ticket_event", _id(),
        _ref("ticket_id", "desk.ticket.id"),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("detail", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("note", sa.Text()),
        _moment("at"),
        _person("actor_id", nullable=True),
        *_checks(kind=_written("kind")),
        schema="desk")
    op.create_index("ix_ticket_event_ticket_id_at", "ticket_event", ["ticket_id", "at"], schema="desk")

    op.create_table(
        "ticket_file", _id(),
        _ref("ticket_id", "desk.ticket.id"),
        sa.Column("message_id", sa.String(36)),
        _ref("stored_file_id", "service.stored_file.id"),
        sa.Column("no_patient_details", sa.Boolean(), nullable=False),
        _moment("added_at"),
        _person("added_by"),
        sa.UniqueConstraint("stored_file_id", name="uq_ticket_file_stored_file_id"),
        sa.ForeignKeyConstraint(["message_id", "ticket_id"],
                                ["desk.ticket_message.id", "desk.ticket_message.ticket_id"],
                                name="fk_ticket_file_message"),
        *_checks(no_patient_details="no_patient_details"),
        schema="desk")
    op.create_index("ix_ticket_file_ticket_id", "ticket_file", ["ticket_id"], schema="desk")

    op.create_table(
        "mention", _id(),
        _ref("message_id", "desk.ticket_message.id"),
        _person("person_id"),
        sa.UniqueConstraint("message_id", "person_id", name="uq_mention_message_id_person_id"),
        schema="desk")

    op.create_table(
        "notice", _id(),
        _person("person_id"),
        _ref("ticket_id", "desk.ticket.id"),
        sa.Column("kind", sa.String(20), nullable=False),
        _moment("created_at"),
        _moment("read_at", server_default=None, nullable=True),
        *_checks(kind=_one_of("kind", "new_ticket", "assigned", "mentioned", "waiting_reminder")),
        schema="desk")
    op.create_index("ix_notice_person_id_read_at", "notice", ["person_id", "read_at"], schema="desk")
    op.create_index("ix_notice_ticket_id_kind", "notice", ["ticket_id", "kind"], schema="desk")

    op.create_table(
        "ticket_number",
        sa.Column("year", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("last", sa.BigInteger(), nullable=False),
        schema="desk")

    op.add_column("staff_ref", sa.Column("may_work_tickets", sa.Boolean(), nullable=False,
                                         server_default=sa.false()), schema="service")

    app = _app_role()
    for table in ADD_ONLY:
        op.execute(f'REVOKE UPDATE, DELETE ON desk.{table} FROM "{app}"')
    for table in KEPT:
        op.execute(f'REVOKE DELETE ON desk.{table} FROM "{app}"')


def downgrade() -> None:
    op.drop_column("staff_ref", "may_work_tickets", schema="service")
    for table in TABLES:
        op.drop_table(table, schema="desk")
    op.drop_constraint("uq_client_product_id_site_id", "client_product", schema="clients")
