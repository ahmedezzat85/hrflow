"""Adding, changing and archiving a contact of a client, and its main contact (CLI-2). Contacts are not sent to HRFlow."""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.models import ClientContact, ClientSite
from app.clients.records import RecordChanged, Refused, added_before, lock, read
from app.clients.search_text import clean_phone


def main_contact(db: Session, client_id: str) -> ClientContact | None:
    return db.scalar(select(ClientContact).where(ClientContact.client_id == client_id, ClientContact.is_main,
                                                 ClientContact.archived_at.is_(None)))


def _checked(db: Session, client_id: str, contact: ClientContact | None, typed: dict[str, str]) -> dict[str, str | None]:
    fields = {name: value.strip() or None for name, value in typed.items()}
    if not fields["name"]:
        raise Refused("name is needed")
    if not clean_phone(fields["phone"]):
        raise Refused("phone is needed")
    site_id = fields["site_id"]
    if site_id and not (contact and contact.site_id == site_id):  # the site they have may be archived meanwhile
        site = db.get(ClientSite, site_id)
        if site is None or site.client_id != client_id or site.archived_at is not None:
            raise Refused("unknown site")
    return fields


def _make_main(db: Session, client_id: str, contact: ClientContact, main_seen: str | None) -> None:
    """Moves the mark. `main_seen` is the main contact on the person's screen: when someone moved the mark after that, it is
    refused, so nobody undoes the other's choice without seeing it."""
    now = main_contact(db, client_id)
    if now is contact:
        return
    if (now.id if now else None) != main_seen:
        seen = db.get(ClientContact, main_seen or "")
        raise RecordChanged(now or (seen if seen and seen.client_id == client_id else contact))
    if now is not None:
        now.is_main = False
        db.flush()  # first, because the database allows one at a time
    contact.is_main = True


def add_contact(db: Session, client_id: str, contact_id: str, **typed: str) -> None:
    """The first contact becomes the main one, and so does any other that is added while there is none."""
    lock(db, client_id)
    if added_before(db, ClientContact, client_id, contact_id,
                    {name: value.strip() or None for name, value in typed.items()}):
        return
    fields = _checked(db, client_id, None, typed)
    db.add(ClientContact(id=contact_id, client_id=client_id, is_main=main_contact(db, client_id) is None, **fields))
    db.flush()


def save_contact(db: Session, client_id: str, contact_id: str, version: int, make_main: bool, main_seen: str | None,
                 **typed: str) -> None:
    lock(db, client_id)
    contact = read(db, ClientContact, client_id, contact_id, version)
    fields = _checked(db, client_id, contact, typed)
    if make_main:
        _make_main(db, client_id, contact, main_seen)
    for field, value in fields.items():
        setattr(contact, field, value)
    db.flush()


def choose_main(db: Session, client_id: str, contact_id: str, version: int, main_seen: str | None) -> None:
    lock(db, client_id)
    _make_main(db, client_id, read(db, ClientContact, client_id, contact_id, version), main_seen)
    db.flush()


def archive_contact(db: Session, client_id: str, contact_id: str, version: int) -> None:
    """Old records keep the name. When it was the main contact, there is none until someone chooses."""
    lock(db, client_id)
    read(db, ClientContact, client_id, contact_id, version).archived_at = dt.datetime.now(dt.timezone.utc)
    db.flush()
