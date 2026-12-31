"""Deadlines (M10-1): the clocks of a ticket, their pauses, the targets copied to the ticket, the moment work was
authorised and the two deadline notices. Only adds: the previous release still works with it.

Tickets that are not closed get their clocks from their first contact and history: the targets of the covering
contract's policy (else the default one), authorised since they were logged when covered, to confirm or critical, and a
pause for every time they waited or were resolved and reopened.

Revision ID: 0013
Revises: 0012
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

PRIORITIES = ("critical", "high", "normal")
TIMES = tuple(f"{priority}_{clock}" for priority in PRIORITIES for clock in ("first", "solution"))
KINDS = ("new_ticket", "assigned", "mentioned", "waiting_reminder")
NEW_KINDS = (*KINDS, "deadline_near", "deadline_missed")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _moment(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


BACKFILL = [
    # Work was authorised when the ticket was logged, where it could start.
    """
    UPDATE desk.ticket t SET authorised_at = t.created_at
    WHERE t.status <> 'closed' AND (t.priority = 'critical' OR COALESCE((
        SELECT e.detail ->> 'result' FROM desk.ticket_event e
        WHERE e.ticket_id = t.id AND e.kind = 'cover_checked' AND e.detail ->> 'decision_id' = t.coverage_decision_id
        ORDER BY e.at DESC LIMIT 1), 'to_confirm') <> 'not_covered')
    """,
    f"""
    INSERT INTO desk.ticket_clock (ticket_id, line_id, agreement_id, {", ".join(TIMES)},
                                   first_reply_at, replied, solved_at)
    SELECT t.id, t.client_product_id, a.id,
           {", ".join(f"{p}.first_reply_minutes, {p}.solution_minutes" for p in PRIORITIES)},
           COALESCE(sent.at, CASE WHEN t.status = 'resolved' THEN t.status_since END),
           sent.at IS NOT NULL,
           CASE WHEN t.status = 'resolved' THEN t.status_since END
    FROM desk.ticket t
    LEFT JOIN LATERAL (
        SELECT e.detail ->> 'agreement_id' AS agreement_id FROM desk.ticket_event e
        WHERE e.ticket_id = t.id AND e.kind = 'cover_checked' AND e.detail ->> 'decision_id' = t.coverage_decision_id
          AND e.detail ->> 'result' <> 'not_covered'
        ORDER BY e.at DESC LIMIT 1) cover ON true
    LEFT JOIN contracts.agreement a ON a.id = cover.agreement_id
    CROSS JOIN LATERAL (
        SELECT COALESCE(a.sla_policy_id, (SELECT id FROM contracts.sla_policy WHERE is_default)) AS id) policy
    {" ".join(f"JOIN contracts.sla_target {p} ON {p}.policy_id = policy.id AND {p}.priority = '{p}'" for p in PRIORITIES)}
    LEFT JOIN LATERAL (
        SELECT min(m.sent_at) AS at FROM desk.ticket_message m
        WHERE m.ticket_id = t.id AND m.direction = 'out') sent ON true
    WHERE t.status <> 'closed'
    """,
    # Each time it waited, until the next change of status.
    """
    INSERT INTO desk.ticket_pause (id, ticket_id, reason, started_at, ended_at)
    SELECT gen_random_uuid()::text, step.ticket_id, step.reason, step.at, step.next_at
    FROM (SELECT e.ticket_id, e.kind, e.detail ->> 'reason' AS reason, e.at,
                 lead(e.at) OVER (PARTITION BY e.ticket_id ORDER BY e.at, e.id) AS next_at
          FROM desk.ticket_event e
          WHERE e.kind IN ('waiting', 'set_open', 'resolved', 'reopened', 'closed')) step
    JOIN desk.ticket_clock c ON c.ticket_id = step.ticket_id
    WHERE step.kind = 'waiting'
    """,
    # Each time it was resolved and reopened.
    """
    INSERT INTO desk.ticket_pause (id, ticket_id, reason, started_at, ended_at)
    SELECT gen_random_uuid()::text, step.ticket_id, 'resolved', step.at, step.next_at
    FROM (SELECT e.ticket_id, e.kind, e.at,
                 lead(e.at) OVER (PARTITION BY e.ticket_id ORDER BY e.at, e.id) AS next_at
          FROM desk.ticket_event e
          WHERE e.kind IN ('resolved', 'reopened')) step
    JOIN desk.ticket_clock c ON c.ticket_id = step.ticket_id
    WHERE step.kind = 'resolved' AND step.next_at IS NOT NULL
    """,
]


def upgrade() -> None:
    op.add_column("ticket", _moment("authorised_at"), schema="desk")
    op.create_table(
        "ticket_clock",
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("desk.ticket.id"), primary_key=True),
        sa.Column("line_id", sa.String(36)),
        sa.Column("agreement_id", sa.String(36)),
        *(sa.Column(name, sa.Integer(), nullable=False) for name in TIMES),
        _moment("first_reply_at"),
        sa.Column("replied", sa.Boolean(), nullable=False, server_default=sa.false()),
        _moment("first_reply_due_at"),
        _moment("solved_at"),
        _moment("solution_due_at"),
        schema="desk")
    op.create_table(
        "ticket_pause",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ticket_id", sa.String(36), sa.ForeignKey("desk.ticket.id"), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        _moment("started_at", nullable=False),
        _moment("ended_at"),
        sa.CheckConstraint(_one_of("reason", ("client_reply", "price_or_payment", "remote_access", "resolved")),
                           name="reason"),
        schema="desk")
    op.create_index("ix_ticket_pause_ticket_id", "ticket_pause", ["ticket_id"], schema="desk")
    op.create_index("uq_ticket_pause_open", "ticket_pause", ["ticket_id"], unique=True, schema="desk",
                    postgresql_where=sa.text("ended_at IS NULL"))

    op.add_column("notice", sa.Column("clock", sa.String(12)), schema="desk")
    op.add_column("notice", sa.Column("target_minutes", sa.Integer()), schema="desk")
    op.drop_constraint(op.f("ck_notice_kind"), "notice", schema="desk")
    op.create_check_constraint("kind", "notice", _one_of("kind", NEW_KINDS), schema="desk")
    op.create_check_constraint("clock", "notice", _one_of("clock", ("first_reply", "solution")), schema="desk")
    op.create_check_constraint(
        "deadline", "notice", "(kind IN ('deadline_near', 'deadline_missed')) = (clock IS NOT NULL) "
        "AND (clock IS NULL) = (target_minutes IS NULL)", schema="desk")
    op.create_index("uq_notice_deadline", "notice", ["person_id", "ticket_id", "kind", "clock", "target_minutes"],
                    unique=True, schema="desk", postgresql_where=sa.text("clock IS NOT NULL"))

    for statement in BACKFILL:
        op.execute(statement)

    for table in ("ticket_clock", "ticket_pause"):
        op.execute(f'REVOKE DELETE ON desk.{table} FROM "{_app_role()}"')


def downgrade() -> None:
    op.drop_index("uq_notice_deadline", "notice", schema="desk")
    for name in ("deadline", "clock", "kind"):
        op.drop_constraint(op.f(f"ck_notice_{name}"), "notice", schema="desk")
    op.execute("DELETE FROM desk.notice WHERE kind IN ('deadline_near', 'deadline_missed')")
    op.create_check_constraint("kind", "notice", _one_of("kind", KINDS), schema="desk")
    op.drop_column("notice", "target_minutes", schema="desk")
    op.drop_column("notice", "clock", schema="desk")
    op.drop_table("ticket_pause", schema="desk")
    op.drop_table("ticket_clock", schema="desk")
    op.drop_column("ticket", "authorised_at", schema="desk")
