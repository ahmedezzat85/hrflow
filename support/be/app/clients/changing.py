"""Changes to a client from its page (CLI-1b): its details, archiving and restoring. Each names the version the person
saw; when someone saved after that, nothing is changed and `ChangedMeanwhile` is raised."""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit.names import clean_name

from app.clients import guard
from app.clients.models import Client, ClientProduct


class UnknownClient(Exception):
    """There is no such client."""


class NoName(Exception):
    """The name holds nothing that can be searched for, such as spaces only."""


class ChangedMeanwhile(Exception):
    """Someone else saved this client after it was read, or archived it: an archived client is restored first."""


def _read(db: Session, client_id: str, version: int, lock: bool = False) -> Client:
    """`lock`: the row is held until the commit, as for a change of its sites and product lines (records.lock), and also
    against a line elsewhere naming it as distributor (product_lines._check), which records.lock lets through."""
    if lock:  # read again, also when this session already holds an older copy (db.get would fail on its version)
        client = db.scalar(select(Client).where(Client.id == client_id).with_for_update()
                           .execution_options(populate_existing=True))
    else:
        client = db.get(Client, client_id)
    if client is None:
        raise UnknownClient
    if client.version != version:
        raise ChangedMeanwhile
    return client


def read_active(db: Session, client_id: str, version: int) -> Client:
    """The client as the person saw it, to change it. An archived one is restored first."""
    client = _read(db, client_id, version)
    if client.archived_at is not None:
        raise ChangedMeanwhile
    return client


def save(db: Session) -> None:
    try:
        db.flush()
    except StaleDataError:  # another save came between the read and this one
        db.rollback()
        raise ChangedMeanwhile from None


def save_details(db: Session, client_id: str, version: int, **details: str) -> None:
    """Saves the details; an empty text is stored as "not set"."""
    client = read_active(db, client_id, version)
    if not clean_name(details["name"]):
        raise NoName
    for field, value in details.items():
        setattr(client, field, value.strip() or None)
    save(db)


def set_archived(db: Session, client_id: str, version: int, archived: bool) -> None:
    """Archives or restores. Its sites and contacts stay as they are. Already so: nothing changes."""
    client = _read(db, client_id, version, lock=archived)
    if (client.archived_at is not None) != archived:
        if client.moved_to_id:  # CON-12: what was here is at the other client now
            raise guard.Refused("client was moved")
        if archived:
            guard.check("client_archive", db, client_id, guard.lines_where(db, ClientProduct.client_id == client_id))
        client.archived_at = dt.datetime.now(dt.timezone.utc) if archived else None
        save(db)
