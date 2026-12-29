"""The one writer of `contracts.event`: what a person did, for the contract's history and the list of manager decisions.

`detail` holds the facts as they are at that moment (contract number, dates, site and product ids and names, the old and
new last day), so the history never changes when a record does. One call is one event; several decisions, as in an import,
are written one by one.
"""
from contextlib import contextmanager

from sqlalchemy.orm import Session

from platform_kit import context

from app.contracts.models import MANAGER_KINDS, MESSAGE_KINDS, OTHER_KINDS, Event
from app.service import audit


def _person() -> str:
    actor = context.current_actor()
    if actor is None or actor.kind != "person":
        raise audit.AuditError("a contract event is written for a signed-in person")
    return actor.person_id


def record(db: Session, kind: str, *, detail: dict | None = None, note: str | None = None, **ids: str | None) -> Event:
    """An event without a manager's decision. `ids`: client_id, agreement_id, agreement_line_id, entitlement_id."""
    if kind not in OTHER_KINDS:
        raise ValueError(f"not an event kind without a manager's reason: {kind}")
    event = Event(kind=kind, actor_id=_person(), detail=audit.plain(detail or {}), note=note, **ids)
    db.add(event)
    db.flush()
    return event


def from_message(db: Session, kind: str, *, actor_id: str | None = None, detail: dict | None = None,
                 **ids: str | None) -> Event:
    """An event of what HRFlow's message said (M6). No person is signed in here; `actor_id` is HRFlow's person, when
    the message names one."""
    if kind not in MESSAGE_KINDS:
        raise ValueError(f"not an event kind of a message: {kind}")
    event = Event(kind=kind, actor_id=actor_id, detail=audit.plain(detail or {}), **ids)
    db.add(event)
    db.flush()
    return event


@contextmanager
def decision(db: Session, kind: str, reason: str, *, detail: dict | None = None, **ids: str | None):
    """A manager's decision: make the changes inside the block. They and the event are audited with the reason; an empty
    reason, or no signed-in person, is refused before anything changes. All of it or nothing: if the block or the save
    fails, the block's changes are undone, also when the caller catches the error. Do not commit inside the block.
    Dates and amounts in `detail` are kept as text.

        with events.decision(db, "released", reason, agreement_id=agreement.id):
            cover.released_early = True
    """
    if kind not in MANAGER_KINDS:
        raise ValueError(f"not a manager's decision: {kind}")
    actor_id, why = _person(), (reason or "").strip()
    with db.begin_nested(), audit.reason(db, why):
        yield
        db.add(Event(kind=kind, actor_id=actor_id, manager_reason=why, detail=audit.plain(detail or {}), **ids))
