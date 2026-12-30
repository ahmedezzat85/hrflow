"""Products, staff and public holidays for the other services (MSG-3b): raises their versions, and tells Support.

Nothing calls this module: it listens to every database session, because these rows are saved in several places.

    before_flush    a changed field that is sent raises the version of its record, also while the link is off
    before_commit   link on only: one message per changed record, in the same transaction, with what the database holds

- **Versions** are raised by the database (`record_version + 1`), so two people saving at once get two numbers. The
  second save waits for the first, and its message is read after that, so it holds both changes.
- **Holidays** are one list with one version (`holiday_list_version`). That row is changed before the holidays, so two
  changes of the list follow each other. A deleted holiday is missing from the next list.
- **Active** means `users.archived_at` is empty, the same test as for signing in. A deleted user or product is sent
  once more, as not active.
- **Rollbacks, savepoints and messages that cannot be written:** save_notes.py.
- **May work tickets** (TKT-0b) is sent with a person: yes when they are active and their roles give
  `desk.ticket.write`. It is not a column, so whoever changes roles calls `note_people` (core/access_service.py). Roles
  changed by a migration, a script or the start-up seeding reach Support with "send everything".
- **Not seen:** bulk statements and direct SQL. tests/test_record_changes.py refuses new ones on these tables.

access_changed.py is separate: it tells Support to check a person's access again and has its own version. Archiving a
person sends both messages. With PLATFORM_LINK_ENABLED off nothing is written and platform_kit is not imported.
"""
from uuid import uuid4

from sqlalchemy import event, inspect, select, update
from sqlalchemy.orm import Session

from config import Config
from platform_link import save_notes

SCHEMA_VERSION = 1
HOLIDAYS = "holidays"
TICKET_KEY = "desk.ticket.write"  # the one permission Support is told about
_KIND = "record"


def _same(value):
    return value


# Table -> what is sent: name in the message -> (column, how its value is sent)
SENT = {
    "finance_products": {"name": ("name", _same), "code": ("code", _same), "type": ("product_type", _same),
                         "active": ("is_active", bool)},
    "users": {"name": ("name", lambda name: name or ""), "email": ("email", _same),
              "active": ("archived_at", lambda archived_at: archived_at is None)},
    "holidays": {"name": ("name", _same), "first_day": ("start_date", _same), "last_day": ("end_date", _same)},
}
MESSAGE = {"finance_products": "product.changed", "users": "staff.changed", "holidays": "holidays.changed"}


def _table(obj) -> str | None:
    table = getattr(obj, "__tablename__", None)
    return table if table in SENT else None


def _sent_field_changed(obj, table: str) -> bool:
    attrs = inspect(obj).attrs
    for column, as_sent in SENT[table].values():
        history = attrs[column].history
        # The old value is not known when the row was not loaded before the change: that counts as a change.
        if history.added and (not history.deleted or as_sent(history.added[0]) != as_sent(history.deleted[0])):
            return True
    return False


@event.listens_for(Session, "before_flush")
def _raise_versions(session: Session, _flush_context, _instances) -> None:
    new = [(o, t) for o in session.new if (t := _table(o))]
    changed = [(o, t) for o in session.dirty if (t := _table(o)) and _sent_field_changed(o, t)]
    deleted = [(o, t) for o in session.deleted if (t := _table(o))]
    if not (new or changed or deleted):
        return
    link_on = Config.PLATFORM_LINK_ENABLED

    if any(table == HOLIDAYS for _o, table in new + changed + deleted):
        from models_db import HolidayListVersionDB

        counter = HolidayListVersionDB.__table__
        session.connection().execute(update(counter).values(version=counter.c.version + 1))
        if link_on:
            _note(session, HOLIDAYS, HOLIDAYS)
    for obj, table in changed:
        if table != HOLIDAYS:
            obj.record_version = type(obj).record_version + 1
            if link_on:
                _note(session, table, obj.public_id)
    if not link_on:
        return
    for obj, table in new:
        if table != HOLIDAYS:
            obj.public_id = obj.public_id or str(uuid4())
            _note(session, table, obj.public_id)
    for obj, table in deleted:
        if table != HOLIDAYS:
            row = _read(session, type(obj), table, obj.public_id, lock=True)
            if row is not None:
                version, payload = row
                gone = {"active": False} | ({"may_work_tickets": False} if table == "users" else {})
                _note(session, table, obj.public_id, (version + 1, payload | gone))


def note_people(session: Session, user_ids) -> None:
    """Sends these people again because their roles changed: each gets a new version, and the message is written at the
    commit with what their roles give then. Nothing while the link is off, so "send everything" tells Support later."""
    wanted = {u for u in user_ids if u is not None}
    if not Config.PLATFORM_LINK_ENABLED or not wanted:
        return
    from models_db import UserDB

    # Always locked in the same order, as access_changed.note_many does.
    rows = session.execute(select(UserDB.id, UserDB.public_id).where(UserDB.id.in_(wanted)).order_by(UserDB.id)
                           .with_for_update(key_share=True)).all()
    session.execute(update(UserDB).where(UserDB.id.in_([r.id for r in rows]))
                    .values(record_version=UserDB.record_version + 1)
                    .execution_options(synchronize_session=False))
    for user_id, public_id in rows:
        person = session.identity_map.get(session.identity_key(UserDB, user_id))
        if person is not None:
            session.expire(person, ["record_version"])
        _note(session, "users", public_id)


def may_work_tickets(session: Session, public_id: str) -> bool:
    """The same answer as signing in gives (core.permissions). Never for an archived person."""
    from core.permissions import get_user_permissions
    from models_db import UserDB

    with session.no_autoflush:
        row = session.execute(select(UserDB.id, UserDB.archived_at).where(UserDB.public_id == public_id)).first()
        return row is not None and row.archived_at is None and TICKET_KEY in get_user_permissions(row.id, session)


def _note(session: Session, table: str, record_id: str, last_state: tuple | None = None) -> None:
    """`last_state` is (version, content) of a record that is being deleted, which cannot be read at the commit."""
    save_notes.note(session, _KIND, (table, record_id), last_state)


def _read(session: Session, model, table: str, public_id: str, lock: bool = False) -> tuple[int, dict] | None:
    """The version and content of a product or a person, from the database and not from the objects in memory."""
    query = select(model.record_version, *(getattr(model, column) for column, _as_sent in SENT[table].values())
                   ).where(model.public_id == public_id)
    with session.no_autoflush:
        row = session.execute(query.with_for_update() if lock else query).first()
    if row is None:
        return None
    return row[0], {field: as_sent(value) for (field, (_column, as_sent)), value in zip(SENT[table].items(), row[1:])}


def _holiday_list(session: Session) -> tuple[int, dict]:
    from models_db import HolidayDB, HolidayListVersionDB

    rows = session.execute(select(HolidayDB.name, HolidayDB.start_date, HolidayDB.end_date)
                           .order_by(HolidayDB.start_date, HolidayDB.end_date, HolidayDB.id)).all()
    return (session.execute(select(HolidayListVersionDB.version)).scalar_one(),
            {"holidays": [dict(zip(SENT[HOLIDAYS], row)) for row in rows]})


def _write_messages(session: Session, notes: dict) -> None:
    from finance.models import ProductDB
    from models_db import UserDB
    from platform_link.link import send

    models = {"finance_products": ProductDB, "users": UserDB}
    for (table, record_id), last_state in notes.items():
        state = last_state or (_holiday_list(session) if table == HOLIDAYS
                               else _read(session, models[table], table, record_id))
        if state is not None:
            if table == "users" and last_state is None:
                state = state[0], state[1] | {"may_work_tickets": may_work_tickets(session, record_id)}
            send(session, type=MESSAGE[table], schema_version=SCHEMA_VERSION, record_id=record_id,
                 record_version=state[0], payload=state[1])


save_notes.register(_KIND, _write_messages)
