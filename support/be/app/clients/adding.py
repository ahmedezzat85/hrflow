"""Adding a client with only its name (CLI-3c), and then the optional phone and contact name of the client just added.
Nothing is sent to HRFlow: Finance first sees the company when it is billed (BIL-7)."""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from platform_kit.names import clean_name

from app.clients.changing import ChangedMeanwhile, NoName, UnknownClient, read_active, save
from app.clients.contacts import main_contact
from app.clients.models import Client, ClientContact, ClientSite
from app.clients.records import RecordChanged
from app.service import audit
from app.service.models import AuditLog

FIRST_SITE = "Main site"  # in Cairo time, the default of the table


class NotAddedByYou(Exception):
    """The id belongs to a client that someone else added."""


def _added_by(db: Session, client_id: str) -> str | None:
    return db.scalar(select(AuditLog.actor_person_id).where(
        AuditLog.entity == Client.__table__.fullname, AuditLog.entity_id == client_id, AuditLog.action == "insert"))


def add_client(db: Session, person_id: str, client_id: str, name: str, phone: str) -> None:
    """Saves the client and its first site together. The browser makes the id, so the second press of "Add", or a retry
    after a lost answer, finds the client that is already saved and changes nothing."""
    if not clean_name(name):
        raise NoName
    if db.get(Client, client_id) is None:
        db.add(Client(id=client_id, name=name.strip(), phone=phone.strip() or None))
        try:
            db.flush()
        except IntegrityError:  # the same press, a moment earlier
            db.rollback()
        else:
            db.add(ClientSite(client_id=client_id, name=FIRST_SITE))
            db.flush()
            return
    if _added_by(db, client_id) != person_id:
        raise NotAddedByYou


def save_first_contact(db: Session, person_id: str, client_id: str, version: int, phone: str, contact_id: str,
                       contact_name: str, contact_version: int) -> None:
    """The phone goes to the client. With a name, that person becomes a contact with the same phone, and the main one when
    there is none yet; without a name the contact made here before is archived. `contact_version` is 0 while there is none,
    also after it was archived: the browser does not see archived contacts. A number that differs from the client's stays.
    A contact always changes the client's version too, so two saves at once cannot both succeed."""
    client = read_active(db, client_id, version)
    if _added_by(db, client_id) != person_id:
        raise NotAddedByYou
    contact = db.get(ClientContact, contact_id)
    if contact is not None and contact.client_id != client_id:
        raise UnknownClient
    if (contact.version if contact and contact.archived_at is None else 0) != contact_version:
        if contact is None:
            raise ChangedMeanwhile
        raise RecordChanged(contact)
    is_new = contact is None or contact.archived_at is not None
    # Someone may have given the contact a number of its own. The browser does not show it here, so it stays.
    same_number = is_new or contact.phone == client.phone
    client.phone = number = phone.strip() or None
    name = contact_name.strip()
    if name:
        if contact is None:
            contact = ClientContact(id=contact_id, client_id=client_id)
            db.add(contact)
        if is_new:
            with db.no_autoflush:
                contact.is_main = main_contact(db, client_id) is None
        contact.name, contact.archived_at = name, None
        if same_number:
            contact.phone = number
    elif contact is not None and contact.archived_at is None:
        contact.archived_at = dt.datetime.now(dt.timezone.utc)
    if contact is not None and db.is_modified(contact):
        if not db.is_modified(client):  # else the client's own change is in the audit already
            audit.record_new_version(db, client)
        flag_modified(client, "created_at")  # the same value: it only makes a new version
    try:
        save(db)
    except IntegrityError:  # someone else added a main contact at this moment
        db.rollback()
        raise ChangedMeanwhile from None
