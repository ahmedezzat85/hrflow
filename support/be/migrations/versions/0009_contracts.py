"""Contracts and cover: the only migration of M5 (CON-1a).

It adds the tables of the `contracts` module, seeds the Standard SLA policy and the support hours (both "not confirmed"),
and prepares `clients` for moving a duplicate client later (CON-12). Cover of one product at one site can never overlap:
an exclusion constraint, which needs btree_gist. That extension comes with PostgreSQL and is trusted, so the owner of the
database may add it without being a superuser. It goes into `public`, and the downgrade leaves it there, like pg_trgm.

The runtime login cannot delete here, and cannot change the add-only tables.

Revision ID: 0009
Revises: 0008
"""
import datetime as dt
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

NOW, FALSE, ONE = sa.func.now(), sa.false(), sa.text("1")
ADD_ONLY = ("coverage_decision", "event", "import_batch", "import_row", "manager_request_target")
NO_DELETE = ("agreement", "agreement_line", "agreement_number", "business_calendar", "entitlement", "manager_request",
             "sla_policy", "sla_target")
STANDARD_POLICY, SUPPORT_HOURS = "00000000-0000-4000-8000-000000000901", "00000000-0000-4000-8000-000000000902"

MANAGER_KINDS = ("released", "release_kept_waiting", "grace_given", "free_given", "free_changed", "cloud_set",
                 "cloud_changed", "cloud_confirmed", "cloud_refused", "cover_ended", "contract_cancelled", "sla_changed",
                 "sla_confirmed", "sla_archived", "hours_changed", "hours_confirmed", "contract_policy_changed",
                 "client_moved", "import_refused")
OTHER_KINDS = ("deal_saved", "agreed", "back_to_proposed", "lost", "release_asked", "lines_added", "free_year_started",
               "not_renewing", "imported")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _written(column: str) -> str:
    """NULL fails it, which `btrim(x) <> ''` alone would let pass."""
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _id(name: str = "id") -> sa.Column:
    return sa.Column(name, sa.String(36), primary_key=True)


def _ref(name: str, target: str | None = None, null: bool = False) -> sa.Column:
    return sa.Column(name, sa.String(36), *([sa.ForeignKey(target)] if target else []), nullable=null)


def _text(name: str, length: int | None = None, null: bool = False, default: str | None = None) -> sa.Column:
    return sa.Column(name, sa.String(length) if length else sa.Text(), nullable=null, server_default=default)


def _person(name: str, null: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(64), nullable=null)


def _moment(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True))


def _created(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=NOW)


def _day(name: str, null: bool = True) -> sa.Column:
    return sa.Column(name, sa.Date(), nullable=null)


def _money(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(14, 2))


def _int(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False)


def _flag(name: str) -> sa.Column:
    return sa.Column(name, sa.Boolean(), nullable=False, server_default=FALSE)


def _version() -> sa.Column:
    return sa.Column("version", sa.Integer(), nullable=False, server_default=ONE)


def _checks(**rules: str) -> list[sa.CheckConstraint]:
    return [sa.CheckConstraint(rule, name=name) for name, rule in rules.items()]


def _table(name: str, *parts) -> None:
    op.create_table(name, *parts, schema="contracts")


def _index(name: str, table: str, columns: list, where: str | None = None, unique: bool = False, **kw) -> None:
    op.create_index(name, table, columns, unique=unique, schema="contracts",
                    postgresql_where=sa.text(where) if where else None, **kw)


def _clients_changes() -> None:
    op.add_column("client", sa.Column("moved_to_id", sa.String(36)), schema="clients")
    op.create_foreign_key("fk_client_moved_to_id_client", "client", "client", ["moved_to_id"], ["id"],
                          source_schema="clients", referent_schema="clients")
    op.create_check_constraint(
        op.f("ck_client_moved_to"), "client",
        "moved_to_id <> id AND (moved_to_id IS NULL OR archived_at IS NOT NULL)", schema="clients")
    op.add_column("client_site", sa.Column("merged_into_id", sa.String(36)), schema="clients")
    op.add_column("client_site", sa.Column("merged_from", sa.Date()), schema="clients")
    op.create_foreign_key("fk_client_site_merged_into_id_client_site", "client_site", "client_site",
                          ["merged_into_id"], ["id"], source_schema="clients", referent_schema="clients")
    op.create_check_constraint(
        op.f("ck_client_site_merged"), "client_site",
        "num_nonnulls(merged_into_id, merged_from) IN (0, 2) AND merged_into_id <> id "
        "AND (merged_into_id IS NULL OR archived_at IS NOT NULL)", schema="clients")
    op.create_index("ix_client_site_merged_into_id", "client_site", ["merged_into_id"], schema="clients")
    op.create_unique_constraint("uq_client_product_id_site_id_product_id", "client_product",
                                ["id", "site_id", "product_id"], schema="clients")
    # Checked at once as before; CON-12 puts them off inside its one transaction, to move a site with what is on it.
    for table in ("client_contact", "client_product"):
        op.execute(f"ALTER TABLE clients.{table} ALTER CONSTRAINT fk_{table}_site_of_client "
                   "DEFERRABLE INITIALLY IMMEDIATE")


def _sla_tables() -> None:
    _table("sla_policy", _id(), _text("name", 60), _flag("is_default"), _moment("confirmed_at"),
           _person("confirmed_by"), _moment("archived_at"), _created(), _version(),
           *_checks(name="btrim(name) <> ''", default_in_use="NOT (is_default AND archived_at IS NOT NULL)"))
    _index("uq_sla_policy_name", "sla_policy", [sa.text("lower(name)")], "archived_at IS NULL", unique=True)
    _index("uq_sla_policy_default", "sla_policy", ["is_default"], "is_default", unique=True)
    _table("sla_target",
           sa.Column("policy_id", sa.String(36), sa.ForeignKey("contracts.sla_policy.id"), primary_key=True),
           sa.Column("priority", sa.String(8), primary_key=True),
           _int("first_reply_minutes"), _int("solution_minutes"),
           *_checks(priority=_one_of("priority", ("critical", "high", "normal")),
                    times="first_reply_minutes > 0 AND solution_minutes >= first_reply_minutes"))
    _table("business_calendar", _id(), _text("name", 60), sa.Column("working_days", JSONB(), nullable=False),
           sa.Column("day_start", sa.Time(), nullable=False), sa.Column("day_end", sa.Time(), nullable=False),
           _text("time_zone", 64), _moment("confirmed_at"), _person("confirmed_by"), _version(),
           *_checks(hours="day_start < day_end"))


def _agreement_tables() -> None:
    _table("import_batch", _id(), _text("file_sha256", 64), _person("imported_by", null=False),
           _created("imported_at"), _int("rows_total"), _int("rows_created"), _int("rows_skipped"), _int("rows_waiting"))
    _table("agreement_number", sa.Column("year", sa.Integer(), primary_key=True, autoincrement=False), _int("last"))
    _table("agreement", _id(), _text("number", 20), _ref("client_id", "clients.client.id"),
           _ref("billed_to_id", "clients.client.id", null=True), _text("currency", 3, default="EGP"),
           _text("pricing", 12, default="total"), _money("total"), _day("start_date"), _day("end_date"),
           _text("status", 10, default="proposed"), _day("end_scheduled_on"), _moment("end_scheduled_at"),
           _person("end_scheduled_by"), _person("owner_id"), _day("follow_up_on"), _text("closed_reason", null=True),
           _moment("closed_at"), _person("closed_by"), _ref("sla_policy_id", "contracts.sla_policy.id", null=True),
           _flag("includes_new_installations"), _text("external_ref", 100, null=True),
           _ref("import_batch_id", "contracts.import_batch.id", null=True), _created(),
           _person("created_by", null=False), _created("updated_at"), _version(),
           sa.UniqueConstraint("number", name="uq_agreement_number"),
           *_checks(
               status=_one_of("status", ("proposed", "agreed", "active", "lost", "cancelled")),
               pricing=_one_of("pricing", ("total", "per_line", "from_invoice")),
               currency="currency ~ '^[A-Z]{3}$'", total="total >= 0", dates="end_date >= start_date",
               agreed="status NOT IN ('agreed', 'active') OR (billed_to_id IS NOT NULL AND start_date IS NOT NULL "
                      "AND end_date IS NOT NULL AND (total IS NOT NULL OR pricing = 'from_invoice'))",
               from_invoice="pricing <> 'from_invoice' OR (total IS NULL AND import_batch_id IS NOT NULL)",
               closed="CASE WHEN status IN ('lost', 'cancelled') THEN closed_at IS NOT NULL AND closed_by IS NOT NULL "
                      f"AND {_written('closed_reason')} "
                      "ELSE num_nonnulls(closed_at, closed_by, closed_reason) = 0 END",
               end_scheduled="num_nonnulls(end_scheduled_on, end_scheduled_at, end_scheduled_by) = 0 OR "
                             "(num_nonnulls(end_scheduled_on, end_scheduled_at, end_scheduled_by) = 3 "
                             "AND status = 'active' AND end_scheduled_on >= start_date)"))
    _index("ix_agreement_client_id_external_ref", "agreement", ["client_id", "external_ref"])
    _index("ix_agreement_billed_to_id", "agreement", ["billed_to_id"])
    _index("ix_agreement_status", "agreement", ["status"])
    _index("ix_agreement_follow_up_on", "agreement", ["follow_up_on"], "status = 'proposed'")

    _table("agreement_line", _id(), _ref("agreement_id", "contracts.agreement.id"),
           _ref("client_product_id", "clients.client_product.id"), _money("amount"), _day("start_date"),
           _day("end_date"), _flag("added_later"), _ref("renews_entitlement_id", null=True),
           _text("state", 8, default="live"), _created(), _person("created_by", null=False),
           sa.UniqueConstraint("id", "client_product_id", name="uq_agreement_line_id_client_product_id"),
           *_checks(state=_one_of("state", ("live", "removed", "void")), amount="amount >= 0",
                    dates="end_date >= start_date"))
    _index("uq_agreement_line_renewal", "agreement_line", ["renews_entitlement_id"], "state = 'live'", unique=True)
    _index("uq_agreement_line_booking", "agreement_line", ["agreement_id", "client_product_id", "start_date"],
           "state = 'live'", unique=True, postgresql_nulls_not_distinct=True)
    _index("ix_agreement_line_client_product_id", "agreement_line", ["client_product_id"])


def _cover_tables() -> None:
    _table("entitlement", _id(), _ref("client_product_id"), _ref("site_id"), _ref("product_id"),
           _ref("guard_site_id", "clients.client_site.id"), _day("guard_from"), _text("kind", 16),
           _ref("agreement_line_id", null=True), _ref("grace_for_id", "contracts.entitlement.id", null=True),
           _day("start_date", null=False), _day("end_date"), _text("status", 16), _day("covered_from"),
           _text("start_kind", 16, null=True), _flag("released_early"), _day("capped_on"), _moment("ended_early_at"),
           _text("cancel_kind", 20, null=True), _text("check_note", 300, null=True), _moment("not_renewing_at"),
           _person("not_renewing_by"), _text("not_renewing_reason", null=True),
           _ref("import_batch_id", "contracts.import_batch.id", null=True), _created(),
           _person("created_by", null=False), _version(),
           sa.ForeignKeyConstraint(
               ["client_product_id", "site_id", "product_id"],
               ["clients.client_product.id", "clients.client_product.site_id", "clients.client_product.product_id"],
               name="fk_entitlement_client_product_id_client_product"),
           sa.ForeignKeyConstraint(
               ["agreement_line_id", "client_product_id"],
               ["contracts.agreement_line.id", "contracts.agreement_line.client_product_id"],
               name="fk_entitlement_agreement_line_id_agreement_line"),
           *_checks(
               kind=_one_of("kind", ("annual", "free_first_year", "cloud", "free", "grace", "on_demand")),
               status=_one_of("status", ("pending_approval", "to_confirm", "waiting", "active", "cancelled")),
               start_kind=_one_of("start_kind", ("release", "payment", "paid_outside", "direct")),
               cancel_kind=_one_of("cancel_kind", ("refused", "deal_lost", "deal_reopened", "contract_cancelled",
                                                   "ended_early", "replaced")),
               dates="end_date >= start_date", open_end="end_date IS NOT NULL OR kind IN ('cloud', 'free')",
               grace_source="(kind = 'grace') = (grace_for_id IS NOT NULL)",
               grace_days="kind <> 'grace' OR end_date - start_date <= 29",
               line="CASE kind WHEN 'annual' THEN agreement_line_id IS NOT NULL WHEN 'on_demand' THEN true "
                    "ELSE agreement_line_id IS NULL END",
               cancelled="(status = 'cancelled') = (cancel_kind IS NOT NULL)",
               active="status <> 'active' OR covered_from IS NOT NULL", covered_from="covered_from <= end_date",
               guard="(guard_from IS NULL) = (guard_site_id = site_id)", guard_range="guard_from <= end_date + 1"))
    op.create_foreign_key("fk_agreement_line_renews_entitlement_id_entitlement", "agreement_line", "entitlement",
                          ["renews_entitlement_id"], ["id"], source_schema="contracts", referent_schema="contracts")
    # Standing cover of one product at one site never overlaps, also while it waits for a manager, a release or a
    # payment. The end day is included ("end + 1"; no end is for ever). `[)` lets an early end empty a guarded range.
    # Deferrable only so that CON-12 may put the check off inside its one transaction.
    op.execute(
        "ALTER TABLE contracts.entitlement ADD CONSTRAINT ex_entitlement_overlap EXCLUDE USING gist "
        "(guard_site_id WITH =, product_id WITH =, daterange(greatest(start_date, guard_from), end_date + 1) WITH &&) "
        "WHERE (kind IN ('annual', 'free_first_year', 'cloud', 'free') AND status <> 'cancelled') "
        "DEFERRABLE INITIALLY IMMEDIATE")
    live = "status <> 'cancelled'"
    _index("uq_entitlement_line", "entitlement", ["agreement_line_id"], live, unique=True)
    _index("uq_entitlement_grace_once", "entitlement", ["grace_for_id"], "cancel_kind IS DISTINCT FROM 'refused'",
           unique=True)
    _index("uq_entitlement_free_year", "entitlement", ["site_id", "product_id"],
           f"kind = 'free_first_year' AND {live}", unique=True)
    _index("ix_entitlement_client_product_id", "entitlement", ["client_product_id"])
    _index("ix_entitlement_site_id_product_id", "entitlement", ["site_id", "product_id"])
    _index("ix_entitlement_guard_site_id_product_id", "entitlement", ["guard_site_id", "product_id"])
    _index("ix_entitlement_end_date", "entitlement", ["end_date"], "status = 'active'")
    _index("ix_entitlement_created_at", "entitlement", ["created_at"], "status = 'to_confirm'")

    _table("coverage_decision", _id(), _ref("client_product_id", "clients.client_product.id"), _ref("site_id"),
           _ref("product_id"), _day("day", null=False), _text("work_kind", 12), _text("result", 12),
           _text("reason_code", 40), _ref("entitlement_id", "contracts.entitlement.id", null=True),
           _day("covered_until"), _created("decided_at"), _person("decided_by"), _text("decided_rule", 60, null=True),
           *_checks(work_kind=_one_of("work_kind", ("problem", "request", "upgrade", "installation")),
                    result=_one_of("result", ("covered", "not_covered", "to_confirm")),
                    decider="num_nonnulls(decided_by, decided_rule) = 1"))
    _index("ix_coverage_decision_client_product_id_day", "coverage_decision", ["client_product_id", "day"])


def _request_event_and_import_tables() -> None:
    _table("manager_request", _id(), _text("kind", 8), _ref("agreement_id", "contracts.agreement.id", null=True),
           _text("reason"), _person("asked_by", null=False), _created("asked_at"), _text("status", 8, default="open"),
           _text("answer_reason", null=True), _person("answered_by"), _moment("answered_at"), _version(),
           *_checks(kind=_one_of("kind", ("release", "grace", "free", "cloud")),
                    status=_one_of("status", ("open", "accepted", "refused", "closed")),
                    answer="CASE WHEN status = 'open' THEN num_nonnulls(answered_by, answered_at, answer_reason) = 0 "
                           "ELSE answered_by IS NOT NULL AND answered_at IS NOT NULL "
                           f"AND {_written('answer_reason')} END"))
    _index("uq_manager_request_open", "manager_request", ["agreement_id", "kind"],
           "status = 'open' AND agreement_id IS NOT NULL", unique=True)
    _index("ix_manager_request_status", "manager_request", ["status"])
    _table("manager_request_target",
           sa.Column("request_id", sa.String(36), sa.ForeignKey("contracts.manager_request.id"), primary_key=True),
           sa.Column("entitlement_id", sa.String(36), sa.ForeignKey("contracts.entitlement.id"), primary_key=True),
           _int("entitlement_version"), _day("proposed_start"), _day("proposed_end"))
    _index("ix_manager_request_target_entitlement_id", "manager_request_target", ["entitlement_id"])

    _table("event", _id(), _created("at"), _person("actor_id"), _text("kind", 30),
           _ref("client_id", "clients.client.id", null=True),
           _ref("agreement_id", "contracts.agreement.id", null=True),
           _ref("agreement_line_id", "contracts.agreement_line.id", null=True),
           _ref("entitlement_id", "contracts.entitlement.id", null=True), _text("manager_reason", null=True),
           _text("note", null=True), sa.Column("detail", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
           *_checks(kind=_one_of("kind", MANAGER_KINDS + OTHER_KINDS),
                    reason=f"CASE WHEN {_one_of('kind', MANAGER_KINDS)} THEN actor_id IS NOT NULL AND "
                           f"{_written('manager_reason')} ELSE manager_reason IS NULL END"))
    _index("ix_event_agreement_id_at", "event", ["agreement_id", "at"])
    _index("ix_event_client_id_at", "event", ["client_id", "at"])
    _index("ix_event_kind_at", "event", ["kind", "at"])

    _table("import_row", _id(), _ref("batch_id", "contracts.import_batch.id"), _int("row_number"),
           _text("situation", 20), _text("result", 12),
           _ref("client_product_id", "clients.client_product.id", null=True),
           _ref("site_id", "clients.client_site.id", null=True), _ref("product_id", "clients.product_ref.id", null=True),
           _text("ref_clean", 100, default=""), _day("start_date"),
           _ref("agreement_line_id", "contracts.agreement_line.id", null=True),
           _ref("entitlement_id", "contracts.entitlement.id", null=True), _text("source_client", 255),
           _text("source_site", 255), _text("payload_hash", 64), _text("external_ref", 100, null=True),
           _text("currency", 3, null=True), _money("amount"), _money("amount_paid"), _day("paid_on"),
           _text("settlement", 16, null=True),
           *_checks(
               result=_one_of("result", ("created", "waiting", "already_here", "changed")),
               settlement=_one_of("settlement", ("hrflow_unmatched", "outside")),
               resolved="result NOT IN ('created', 'waiting') OR (client_product_id IS NOT NULL "
                        "AND site_id IS NOT NULL AND product_id IS NOT NULL)",
               currency="currency ~ '^[A-Z]{3}$'",
               amounts="amount >= 0 AND amount_paid >= 0 AND amount_paid <= amount",
               paid_outside="settlement <> 'outside' OR num_nonnulls(external_ref, currency, amount, amount_paid) = 4",
               paid_on="settlement <> 'outside' OR amount_paid < amount OR paid_on IS NOT NULL"))
    _index("uq_import_row_key", "import_row", ["site_id", "product_id", "ref_clean", "start_date"],
           "result IN ('created', 'waiting')", unique=True, postgresql_nulls_not_distinct=True)
    _index("ix_import_row_batch_id", "import_row", ["batch_id"])
    _index("ix_import_row_source_client", "import_row", ["source_client"])
    _index("ix_import_row_entitlement_id", "import_row", ["entitlement_id"])


def _seed() -> None:
    """The starting values of the screens, both "not confirmed" (no confirmed_at)."""
    policy = sa.table("sla_policy", sa.column("id"), sa.column("name"), sa.column("is_default"), schema="contracts")
    op.bulk_insert(policy, [{"id": STANDARD_POLICY, "name": "Standard", "is_default": True}])
    target = sa.table("sla_target", sa.column("policy_id"), sa.column("priority"), sa.column("first_reply_minutes"),
                      sa.column("solution_minutes"), schema="contracts")
    op.bulk_insert(target, [
        {"policy_id": STANDARD_POLICY, "priority": priority, "first_reply_minutes": first, "solution_minutes": solved}
        for priority, first, solved in (("critical", 60, 480), ("high", 240, 960), ("normal", 480, 2400))])
    calendar = sa.table("business_calendar", sa.column("id"), sa.column("name"), sa.column("working_days", JSONB()),
                        sa.column("day_start", sa.Time()), sa.column("day_end", sa.Time()), sa.column("time_zone"),
                        schema="contracts")
    op.bulk_insert(calendar, [{"id": SUPPORT_HOURS, "name": "Support hours", "working_days": [7, 1, 2, 3, 4],
                               "day_start": dt.time(9), "day_end": dt.time(17), "time_zone": "Africa/Cairo"}])


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA public")
    _clients_changes()
    _sla_tables()
    _agreement_tables()
    _cover_tables()
    _request_event_and_import_tables()
    _seed()
    app = _app_role()
    for table in ADD_ONLY:
        op.execute(f'REVOKE UPDATE, DELETE ON contracts.{table} FROM "{app}"')
    for table in NO_DELETE:
        op.execute(f'REVOKE DELETE ON contracts.{table} FROM "{app}"')


def downgrade() -> None:
    op.drop_constraint("fk_agreement_line_renews_entitlement_id_entitlement", "agreement_line", schema="contracts")
    for table in ("import_row", "event", "manager_request_target", "manager_request", "coverage_decision",
                  "entitlement", "agreement_line", "agreement", "agreement_number", "import_batch",
                  "business_calendar", "sla_target", "sla_policy"):
        op.drop_table(table, schema="contracts")
    for table in ("client_contact", "client_product"):
        op.execute(f"ALTER TABLE clients.{table} ALTER CONSTRAINT fk_{table}_site_of_client NOT DEFERRABLE")
    op.drop_constraint("uq_client_product_id_site_id_product_id", "client_product", schema="clients")
    op.drop_index("ix_client_site_merged_into_id", "client_site", schema="clients")
    op.drop_constraint(op.f("ck_client_site_merged"), "client_site", schema="clients")
    op.drop_constraint("fk_client_site_merged_into_id_client_site", "client_site", schema="clients")
    op.drop_column("client_site", "merged_from", schema="clients")
    op.drop_column("client_site", "merged_into_id", schema="clients")
    op.drop_constraint(op.f("ck_client_moved_to"), "client", schema="clients")
    op.drop_constraint("fk_client_moved_to_id_client", "client", schema="clients")
    op.drop_column("client", "moved_to_id", schema="clients")
