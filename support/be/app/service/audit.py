"""Audit trail (BASE-4). Every change to an audited table stores who, what and when, in the same transaction.

Each column declares what the audit keeps, with `info={"audit": Rule.X}`. A column without a rule fails
tests/test_audit.py, so nobody can add a field and forget to decide.

| Rule     | Use for                                             | The audit keeps                         |
|----------|-----------------------------------------------------|-----------------------------------------|
| VALUE    | prices, amounts, dates, statuses, permissions       | old and new value                       |
| DECISION | waivers, early releases, starts before payment      | old and new value, the person, a reason |
| TEXT     | ticket text, messages, notes                        | that it changed, never the text         |
| SECRET   | connection details                                  | that it was changed or viewed           |
| FILE     | file references                                     | that it changed; the record names it    |
| NEVER    | passwords and tokens                                | nothing at all                          |
| KEY      | ids, created/updated times, row versions            | nothing extra: the row already says it  |
"""
import datetime as dt
import decimal
import enum
import uuid

from sqlalchemy import event, inspect, insert
from sqlalchemy.orm import Mapper, Session

from platform_kit import context


class Rule(str, enum.Enum):
    VALUE = "value"
    DECISION = "decision"
    TEXT = "text"
    SECRET = "secret"
    FILE = "file"
    NEVER = "never"
    KEY = "key"


# Tables that are not audited, each with the reason. Everything else mapped on Base is audited.
NOT_AUDITED = {
    "service.audit_log": "the audit trail itself",
    "service.outbox": "delivery bookkeeping; the change that caused each message is audited itself",
    "service.inbox": "delivery bookkeeping; what a message changes is audited itself",
    "service.record_version": "delivery bookkeeping",
}

AUDIT_REASON_KEY = "audit_reason"


class AuditError(RuntimeError):
    pass


def rule_of(column) -> Rule | None:
    value = column.info.get("audit")
    return Rule(value) if value is not None else None


@event.listens_for(Mapper, "mapper_configured")
def _keep_old_values(mapper, class_) -> None:
    """VALUE and DECISION fields load their saved value before a change, so the audit always knows the old value,
    even when the field was not loaded or was refreshed just before the change."""
    for column in mapper.local_table.columns:
        if rule_of(column) in (Rule.VALUE, Rule.DECISION):
            prop = mapper.get_property_by_column(column)
            getattr(class_, prop.key).impl.active_history = True


def _not_a_decision(column, value) -> bool:
    """On a new row, a DECISION field left empty, false or at its default means nothing was decided."""
    if value is None or value is False:
        return True
    default = column.default
    return default is not None and default.is_scalar and default.arg == value


def missing_rules(base) -> list[str]:
    """Columns of audited tables that have no rule. Empty means every field has been decided."""
    problems = []
    for mapper in base.registry.mappers:
        table = mapper.local_table
        if table.fullname in NOT_AUDITED:
            continue
        for column in table.columns:
            if rule_of(column) is None:
                problems.append(f"{table.fullname}.{column.name}")
    return sorted(problems)


def _plain(value):
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, (dt.date, dt.datetime, dt.time)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, enum.Enum):
        return _plain(value.value)
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return str(value)


def _entity_id(obj) -> str:
    # In after_flush a new row has its key but is not yet in the identity map, so read the key from the object.
    key = inspect(obj).mapper.primary_key_from_instance(obj)
    return ",".join("" if part is None else str(part) for part in key)


def _changes(obj, action: str) -> tuple[dict, bool]:
    """Returns the changes to store and whether a DECISION field changed."""
    state = inspect(obj)
    changes, decided = {}, False
    for column in state.mapper.local_table.columns:
        rule = rule_of(column)
        if rule in (None, Rule.NEVER, Rule.KEY):
            continue
        attr = state.mapper.get_property_by_column(column).key
        history = state.attrs[attr].history
        if action == "insert":
            new = getattr(obj, attr)
            if new is None:
                continue
            old, changed = None, True
            if rule is Rule.DECISION and _not_a_decision(column, new):
                changes[column.name] = {"old": None, "new": _plain(new)}
                continue
        elif action == "delete":
            old = history.deleted[0] if history.deleted else (history.unchanged[0] if history.unchanged else None)
            new, changed = None, old is not None
            if changed and rule is Rule.DECISION and _not_a_decision(column, old):
                changes[column.name] = {"old": _plain(old), "new": None}
                continue
        else:
            changed = history.has_changes()
            if not changed:
                continue
            old = history.deleted[0] if history.deleted else None
            new = history.added[0] if history.added else None
            if old == new:
                continue
        if not changed:
            continue
        if rule in (Rule.VALUE, Rule.DECISION):
            changes[column.name] = {"old": _plain(old), "new": _plain(new)}
            decided = decided or rule is Rule.DECISION
        else:  # TEXT, SECRET, FILE: only the fact
            changes[column.name] = {"changed": True}
    return changes, decided


def _actor_columns(actor: context.Actor) -> dict:
    return {"actor_kind": actor.kind, "actor_person_id": actor.person_id, "actor_service": actor.service}


def _require_actor() -> context.Actor:
    actor = context.current_actor()
    if actor is None:
        raise AuditError("a change was made with no actor set: every change must say who made it")
    return actor


def install(session_factory) -> None:
    """Hooks the audit writer into every session the factory makes, and refuses bulk changes it cannot see."""
    event.listen(session_factory, "after_flush", _after_flush)
    event.listen(session_factory, "do_orm_execute", _refuse_bulk_changes)


def _refuse_bulk_changes(state) -> None:
    """`session.execute(update(...))` and `delete(...)` change rows without loading them, so the audit would never
    see them. On audited tables they are refused: load the rows and change them instead."""
    if not (state.is_update or state.is_delete):
        return
    for target in (state.bind_mapper, *(m for m in state.all_mappers)):
        if target is not None and target.local_table.fullname not in NOT_AUDITED:
            raise AuditError(f"bulk changes to {target.local_table.fullname} are not audited: load the rows and "
                             "change them one by one")
    table = getattr(state.statement, "table", None)
    if table is not None and getattr(table, "fullname", None) and table.fullname not in NOT_AUDITED \
            and table.fullname in _audited_tables():
        raise AuditError(f"bulk changes to {table.fullname} are not audited: load the rows and change them one by one")


def _audited_tables() -> set[str]:
    from app.db import Base

    return {m.local_table.fullname for m in Base.registry.mappers} - set(NOT_AUDITED)


def _audited(obj) -> bool:
    return inspect(obj).mapper.local_table.fullname not in NOT_AUDITED


def _after_flush(session: Session, _flush_context) -> None:
    from app.service.models import AuditLog

    rows = []
    for action, objects in (("insert", session.new), ("update", session.dirty), ("delete", session.deleted)):
        for obj in objects:
            if not _audited(obj):
                continue
            if action == "update" and not session.is_modified(obj, include_collections=False):
                continue
            changes, decided = _changes(obj, action)
            if action == "update" and not changes:
                continue
            reason = session.info.get(AUDIT_REASON_KEY)
            actor = _require_actor()
            if not _entity_id(obj).strip(","):
                raise AuditError("an audited row needs its key before it is saved")
            if decided:
                if not reason:
                    raise AuditError("a waiver, release or similar decision needs a reason")
                if actor.kind != "person":
                    raise AuditError("a waiver, release or similar decision must be made by a person")
            rows.append(
                {
                    **_actor_columns(actor),
                    "action": "decision" if decided else action,
                    "entity": inspect(obj).mapper.local_table.fullname,
                    "entity_id": _entity_id(obj),
                    "changes": changes,
                    "reason": reason,
                    "correlation_id": context.correlation_id() or None,
                }
            )
    if rows:
        session.connection().execute(insert(AuditLog.__table__), rows)


class reason:
    """Gives the changes made inside the block a reason: `with audit.reason(session, "client is trusted"): ...`.
    Required whenever a DECISION field changes."""

    def __init__(self, session: Session, text: str):
        if not text or not text.strip():
            raise AuditError("the reason must not be empty")
        self.session, self.text = session, text.strip()

    def __enter__(self):
        self.previous = self.session.info.get(AUDIT_REASON_KEY)
        self.session.info[AUDIT_REASON_KEY] = self.text
        return self

    def __exit__(self, *exc):
        self.session.flush()
        if self.previous is None:
            self.session.info.pop(AUDIT_REASON_KEY, None)
        else:
            self.session.info[AUDIT_REASON_KEY] = self.previous
        return False


def record_view(session: Session, obj, field: str) -> None:
    """Records that a person viewed a SECRET field (connection details) or downloaded a FILE, never the content."""
    state = inspect(obj)
    column = state.mapper.local_table.columns[field]
    rule = rule_of(column)
    if rule not in (Rule.SECRET, Rule.FILE):
        raise AuditError(f"{field} is not a SECRET or FILE field; only views of connection details and file "
                         "downloads are recorded")
    from app.service.models import AuditLog

    session.flush()
    session.connection().execute(
        insert(AuditLog.__table__),
        [
            {
                **_actor_columns(_require_actor()),
                "action": "view",
                "entity": state.mapper.local_table.fullname,
                "entity_id": _entity_id(obj),
                "changes": {field: {"viewed": True} if rule is Rule.SECRET else {"downloaded": True}},
                "reason": None,
                "correlation_id": context.correlation_id() or None,
            }
        ],
    )
