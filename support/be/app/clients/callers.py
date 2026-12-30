"""The sites and people of a client, for a module that logs who contacted us and from where (TKT-1)."""
import uuid
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.contacts import main_contact
from app.clients.models import ClientContact, ClientSite


@dataclass(frozen=True)
class NamedSite:
    id: str
    name: str
    time_zone: str


@dataclass(frozen=True)
class Person:
    id: str
    client_id: str
    name: str
    phone: str | None


def _person(contact: ClientContact) -> Person:
    return Person(contact.id, contact.client_id, contact.name, contact.phone)


def active_sites(db: Session, client_id: str) -> list[NamedSite]:
    """Without archived sites, which also leaves out those joined into another one."""
    found = db.execute(select(ClientSite.id, ClientSite.name, ClientSite.time_zone)
                       .where(ClientSite.client_id == client_id, ClientSite.archived_at.is_(None))
                       .order_by(ClientSite.name_clean, ClientSite.id))
    return [NamedSite(*row) for row in found]


def contacts_of(db: Session, client_ids: Collection[str]) -> list[Person]:
    """The contacts in use of these clients, each client's main contact first."""
    found = db.scalars(select(ClientContact)
                       .where(ClientContact.client_id.in_(set(client_ids)), ClientContact.archived_at.is_(None))
                       .order_by(ClientContact.is_main.desc(), ClientContact.name, ClientContact.id))
    return [_person(c) for c in found]


def contact_by_id(db: Session, contact_id: str) -> Person | None:
    """Also an archived one: old records keep the name."""
    contact = db.get(ClientContact, contact_id)
    return _person(contact) if contact else None


def same_name(one: str, other: str) -> bool:
    """Whether two typed names are one contact's: capitals and extra spaces do not count."""
    def key(text: str) -> str:
        return " ".join(text.split()).casefold()

    return key(one) == key(other)


def add_named_contact(db: Session, client_id: str, name: str) -> str:
    """The id of the client's contact with this name, adding one with only the name when there is none. The caller has
    locked the client and checked that the person may change clients."""
    for known in contacts_of(db, [client_id]):
        if same_name(known.name, name):
            return known.id
    contact = ClientContact(id=str(uuid.uuid4()), client_id=client_id, name=name.strip(),
                            is_main=main_contact(db, client_id) is None)
    db.add(contact)
    db.flush()
    return contact.id
