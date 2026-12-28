"""Messages that are saved together with the change that caused them, or not at all.

A change is noted while its transaction is open; its message is written at the commit, in the same transaction.
record_changes.py and access_changed.py both work this way and register here how their messages are written.

- **Rolled back:** a change undone by a rollback, also to a savepoint, sends nothing. Only a savepoint that is released
  hands its changes on; one that ends in any other way was undone.
- **A message that cannot be written** stops the commit, and the session refuses to commit again until it is rolled
  back, so a change is never saved without its message.
- **Leaving `with session.begin():` with a savepoint still open** is refused while the link is on: SQLAlchemy then gives
  no moment to write the messages. HRFlow has no such code. `session.commit()` with an open savepoint works.

With PLATFORM_LINK_ENABLED off nothing is noted or written, and platform_kit is not imported.
"""
from sqlalchemy import event
from sqlalchemy.orm import Session

from config import Config

_NOTED = "platform_noted"
_FAILED = "platform_failed"
_RELEASING = "platform_releasing"
_WRITTEN = "platform_written"

_KINDS: dict[str, tuple] = {}


def register(kind: str, write, after_save=None) -> None:
    """`write(session, notes)` adds the messages of this kind to the outbox; `notes` is what `noted` returns. What it
    returns is given to `after_save(result)` once the transaction is saved."""
    _KINDS[kind] = (write, after_save)


def note(session: Session, kind: str, key, value=None) -> None:
    """Noting the same key again replaces its value."""
    transaction = session.get_nested_transaction() or session.get_transaction()
    session.info.setdefault(_NOTED, []).append((transaction, kind, key, value))


def noted(session: Session, kind: str) -> dict:
    """What is noted in the open transaction: key -> value, in the order it was first noted."""
    return {key: value for _transaction, k, key, value in session.info.get(_NOTED, ()) if k == kind}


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
        session.flush()  # may note more changes
        for kind, (write, after_save) in tuple(_KINDS.items()):  # a kind may be registered meanwhile
            notes = noted(session, kind)
            if notes:
                result = write(session, notes)
                if after_save is not None:
                    session.info.setdefault(_WRITTEN, []).append((after_save, result))
    except BaseException:
        session.info[_FAILED] = True
        raise


@event.listens_for(Session, "after_commit")
def _keep_released(session: Session) -> None:
    """A released savepoint hands what it noted to the transaction around it. At the end of the transaction itself,
    what was written is saved."""
    released = session.get_nested_transaction()
    if released is None:
        for after_save, result in session.info.pop(_WRITTEN, ()):
            after_save(result)
    elif session.info.get(_NOTED):
        session.info[_NOTED] = [(released.parent, *n[1:]) if n[0] is released else n for n in session.info[_NOTED]]


@event.listens_for(Session, "after_transaction_end")
def _forget_undone(session: Session, ended) -> None:
    """What still belongs to a transaction when it ends is over: written, or undone by a rollback or a close without a
    release."""
    if session.info.get(_RELEASING) is ended:
        del session.info[_RELEASING]
    if ended.parent is None:
        for key in (_NOTED, _FAILED, _WRITTEN):
            session.info.pop(key, None)
        return

    def inside(transaction) -> bool:
        while transaction is not None and transaction is not ended:
            transaction = transaction.parent
        return transaction is not None

    if session.info.get(_NOTED):
        session.info[_NOTED] = [n for n in session.info[_NOTED] if not inside(n[0])]
