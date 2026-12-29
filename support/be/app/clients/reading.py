"""What the screens read about clients (CLI-1b): one client with its sites, contacts and products, and those added last."""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.clients.models import Client, ClientContact, ClientProduct, ClientSite, ProductRef
from app.service.models import AuditLog
from app.service.people import names_of

ADDED_LAST = 6
CLIENT = Client.__table__.fullname


@dataclass(frozen=True)
class AddedClient:
    id: str
    name: str
    name_ar: str | None
    city: str | None
    added_at: dt.datetime
    added_by: str | None  # a name, when we know it


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    city: str | None
    address: str | None
    time_zone: str
    note: str | None
    version: int  # sent back with a change


@dataclass(frozen=True)
class Contact:
    id: str
    name: str
    job_title: str | None
    phone: str | None
    email: str | None
    is_main: bool
    site_id: str | None  # None: for all sites
    site: str | None  # its name, also when it is archived
    version: int  # sent back with a change


@dataclass(frozen=True)
class Distributor:
    id: str
    name: str
    city: str | None
    archived: bool


@dataclass(frozen=True)
class ProductLine:
    id: str
    site_id: str
    product_id: str
    product_name: str  # its code when HRFlow has no name for it
    product_archived: bool
    bought: str  # "not_set", "direct" or "distributor"
    distributor: Distributor | None
    installed_on: dt.date | None
    version: int  # sent back with a change


@dataclass(frozen=True)
class MovedTo:
    id: str
    name: str


@dataclass(frozen=True)
class ClientPage:
    id: str
    name: str
    name_ar: str | None
    legal_name: str | None
    tax_number: str | None
    address: str | None
    city: str | None
    phone: str | None
    note: str | None
    archived_at: dt.datetime | None
    archived_by: str | None
    added_at: dt.datetime
    added_by: str | None  # a name, when we know it
    version: int  # sent back with a change
    sites: list[Site]
    contacts: list[Contact]
    products: list[ProductLine]
    moved_to: MovedTo | None = None  # CON-12: this was a duplicate; everything is at that client now


def added_last(db: Session) -> list[AddedClient]:
    clients = db.scalars(select(Client).where(Client.archived_at.is_(None))
                         .order_by(Client.created_at.desc(), Client.id).limit(ADDED_LAST)).all()
    added = select(AuditLog.entity_id, AuditLog.actor_person_id).where(
        AuditLog.entity == CLIENT, AuditLog.entity_id.in_([c.id for c in clients]), AuditLog.action == "insert")
    by = {client_id: person_id for client_id, person_id in db.execute(added)}
    names = names_of(db, by.values())
    return [AddedClient(c.id, c.name, c.name_ar, c.city, c.created_at, names.get(by.get(c.id) or "")) for c in clients]


def _archived_by(db: Session, client: Client) -> str | None:
    if client.archived_at is None:
        return None
    person_id = db.scalar(select(AuditLog.actor_person_id).where(
        AuditLog.entity == CLIENT, AuditLog.entity_id == client.id, AuditLog.changes.has_key("archived_at"))
        .order_by(AuditLog.id.desc()).limit(1))
    return names_of(db, [person_id]).get(person_id or "")


def _added_by(db: Session, client_id: str) -> str | None:
    person_id = db.scalar(select(AuditLog.actor_person_id).where(
        AuditLog.entity == CLIENT, AuditLog.entity_id == client_id, AuditLog.action == "insert"))
    return names_of(db, [person_id]).get(person_id or "")


def _product_lines(db: Session, client_id: str) -> list[ProductLine]:
    """By product name. The screen groups them by site."""
    seller = aliased(Client)
    rows = db.execute(select(ClientProduct, ProductRef, seller)
                      .join(ProductRef, ProductRef.id == ClientProduct.product_id)
                      .outerjoin(seller, seller.id == ClientProduct.distributor_id)
                      .where(ClientProduct.client_id == client_id, ClientProduct.archived_at.is_(None))
                      .order_by(func.lower(ProductRef.name), ClientProduct.id))
    return [ProductLine(line.id, line.site_id, line.product_id, product.name.strip() or product.code,
                        not product.is_active, line.bought,
                        Distributor(by.id, by.name, by.city, by.archived_at is not None) if by else None,
                        line.installed_on, line.version)
            for line, product, by in rows]


def _moved_to(db: Session, client: Client) -> MovedTo | None:
    if client.moved_to_id is None:
        return None
    return MovedTo(client.moved_to_id, db.get(Client, client.moved_to_id).name)


def client_page(db: Session, client_id: str) -> ClientPage | None:
    """An archived client can be read, so that it can be restored. Archived sites, contacts and product lines are left
    out."""
    client = db.get(Client, client_id)
    if client is None:
        return None
    sites = db.scalars(select(ClientSite).where(ClientSite.client_id == client_id)
                       .order_by(ClientSite.name_clean, ClientSite.id)).all()
    contacts = db.scalars(select(ClientContact)
                          .where(ClientContact.client_id == client_id, ClientContact.archived_at.is_(None))
                          .order_by(ClientContact.is_main.desc(), ClientContact.name, ClientContact.id)).all()
    site_names = {s.id: s.name for s in sites}
    return ClientPage(
        client.id, client.name, client.name_ar, client.legal_name, client.tax_number, client.address, client.city,
        client.phone, client.note, client.archived_at, _archived_by(db, client),
        client.created_at, _added_by(db, client_id), client.version,
        [Site(s.id, s.name, s.city, s.address, s.time_zone, s.note, s.version) for s in sites if s.archived_at is None],
        [Contact(c.id, c.name, c.job_title, c.phone, c.email, c.is_main, c.site_id,
                 site_names.get(c.site_id or ""), c.version)
         for c in contacts],
        _product_lines(db, client_id), _moved_to(db, client))
