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
- **Rolled back:** a change undone by a rollback, also to a savepoint, sends nothing. Only a savepoint that is released
  hands its changes on; one that ends in any other way was undone.
- **A message that cannot be written** stops the commit, and the session refuses to commit again until it is rolled
  back. A second try would otherwise save the change without its message.
- **Leaving `with session.begin():` with a savepoint still open** is refused while the link is on: SQLAlchemy then gives
  no moment to write the messages. HRFlow has no such code. `session.commit()` with an open savepoint works.
- **Not seen:** bulk statements and direct SQL. tests/test_record_changes.py refuses new ones on these tables.

access_changed.py is separate: it tells Support to check a person's access again and has its own version. Archiving a
person sends both messages. With PLATFORM_LINK_ENABLED off nothing is written and platform_kit is not imported.
"""
from uuid import uuid4

from sqlalchemy import event, inspect, select, update
from sqlalchemy.orm import Session

from config import Config

SCHEMA_VERSION = 1
HOLIDAYS = "holidays"
_NOTED = "msg_3b_noted"
_FAILED = "msg_3b_failed"
_RELEASING = "msg_3b_releasing"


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
                _note(session, table, obj.public_id, (version + 1, payload | {"active": False}))


def _note(session: Session, table: str, record_id: str, last_state: tuple | None = None) -> None:
    """`last_state` is (version, content) of a record that is being deleted, which cannot be read at the commit."""
    transaction = session.get_nested_transaction() or session.get_transaction()
    session.info.setdefault(_NOTED, []).append((transaction, table, record_id, last_state))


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


@event.listens_for(Session, "before_commit")
def _write_messages(session: Session) -> None:
    if session.info.get(_FAILED):
        raise RuntimeError("A message of this transaction could not be written: roll back before the next commit.")
    if not Config.PLATFORM_LINK_ENABLED:
        return
    savepoint = session.get_nested_transaction()
    if savepoint is not None:  # not the end yet
        # Called twice for one savepoint: a transaction around it is ending first, and would not call this again.
        if session.info.get(_RELEASING) is savepoint:
            session.info[_FAILED] = True
            raise RuntimeError("A savepoint is still open: release it or roll it back before the block around it ends.")
        session.info[_RELEASING] = savepoint
        return
    try:
        _send_noted(session)
    except BaseException:
        session.info[_FAILED] = True
        raise


def _send_noted(session: Session) -> None:
    session.flush()
    noted = {(table, record_id): last_state
             for _transaction, table, record_id, last_state in session.info.pop(_NOTED, ())}
    if not noted:
        return
    from finance.models import ProductDB
    from models_db import UserDB
    from platform_link.link import send

    models = {"finance_products": ProductDB, "users": UserDB}
    for (table, record_id), last_state in noted.items():
        state = last_state or (_holiday_list(session) if table == HOLIDAYS
                               else _read(session, models[table], table, record_id))
        if state is not None:
            send(session, type=MESSAGE[table], schema_version=SCHEMA_VERSION, record_id=record_id,
                 record_version=state[0], payload=state[1])


@event.listens_for(Session, "after_commit")
def _keep_released(session: Session) -> None:
    """A released savepoint hands what it noted to the transaction around it."""
    released = session.get_nested_transaction()
    if released is not None and session.info.get(_NOTED):
        session.info[_NOTED] = [(released.parent, *note[1:]) if note[0] is released else note
                                for note in session.info[_NOTED]]


@event.listens_for(Session, "after_transaction_end")
def _forget_undone(session: Session, ended) -> None:
    """What still belongs to a transaction when it ends was undone: rolled back, or closed without a release."""
    if session.info.get(_RELEASING) is ended:
        del session.info[_RELEASING]
    if ended.parent is None:
        session.info.pop(_NOTED, None)
        session.info.pop(_FAILED, None)
        return

    def inside(transaction) -> bool:
        while transaction is not None and transaction is not ended:
            transaction = transaction.parent
        return transaction is not None

    if session.info.get(_NOTED):
        session.info[_NOTED] = [note for note in session.info[_NOTED] if not inside(note[0])]
