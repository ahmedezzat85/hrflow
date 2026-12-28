"""Distributors (CLI-5). A distributor is a client record like any other, so one company can be both. It is on the list when
a client uses a product bought through it, or when it was added with "New distributor". Archived clients and archived
product lines do not count; an archived distributor leaves the list and stays on its old lines."""
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.clients.changing import UnknownClient, save
from app.clients.models import Client, ClientContact, ClientProduct, ClientSite, ProductRef
from app.clients.records import lock


@dataclass(frozen=True)
class DistributorRow:
    id: str
    name: str
    name_ar: str | None
    city: str | None
    contact_name: str | None  # the main contact
    contact_phone: str | None
    clients: int  # each counted once, whatever it bought


@dataclass(frozen=True)
class BoughtLine:
    id: str
    client_id: str
    client_name: str
    city: str | None
    site: str | None  # only for a client with several sites
    product_name: str


@dataclass(frozen=True)
class BoughtThrough:
    clients: int
    also_client: bool  # it uses products of ours itself
    lines: list[BoughtLine]


def _bought():
    """The product lines that count: in use, of a client that is not archived, bought through a distributor."""
    return (select(ClientProduct).join(Client, Client.id == ClientProduct.client_id)
            .where(ClientProduct.archived_at.is_(None), Client.archived_at.is_(None),
                   ClientProduct.distributor_id.is_not(None)))


def listed(db: Session) -> list[DistributorRow]:
    counts = (_bought().with_only_columns(ClientProduct.distributor_id.label("id"),
                                          func.count(ClientProduct.client_id.distinct()).label("clients"))
              .group_by(ClientProduct.distributor_id).subquery())
    rows = db.execute(select(Client, ClientContact, counts.c.clients)
                      .outerjoin(counts, counts.c.id == Client.id)
                      .outerjoin(ClientContact, (ClientContact.client_id == Client.id) & ClientContact.is_main
                                 & ClientContact.archived_at.is_(None))
                      .where(Client.archived_at.is_(None), or_(Client.added_as_distributor, counts.c.id.is_not(None)))
                      .order_by(func.lower(Client.name), Client.id))
    return [DistributorRow(c.id, c.name, c.name_ar, c.city, main.name if main else None, main.phone if main else None,
                           number or 0) for c, main, number in rows]


def bought_through(db: Session, client_id: str) -> BoughtThrough:
    """What clients bought through this company. An archived one can be read: old lines still name it."""
    if db.get(Client, client_id) is None:
        raise UnknownClient
    rows = db.execute(_bought().where(ClientProduct.distributor_id == client_id)
                      .with_only_columns(ClientProduct, Client, ClientSite, ProductRef)
                      .join(ClientSite, ClientSite.id == ClientProduct.site_id)
                      .join(ProductRef, ProductRef.id == ClientProduct.product_id)
                      .order_by(func.lower(Client.name), Client.id, func.lower(ProductRef.name), ClientProduct.id)).all()
    several = set(db.scalars(select(ClientSite.client_id)
                             .where(ClientSite.client_id.in_({c.id for _, c, _, _ in rows}),
                                    ClientSite.archived_at.is_(None))
                             .group_by(ClientSite.client_id).having(func.count() > 1)))
    own = db.scalar(select(ClientProduct.id).where(ClientProduct.client_id == client_id,
                                                   ClientProduct.archived_at.is_(None)).limit(1))
    lines = [BoughtLine(line.id, client.id, client.name, site.city or client.city,
                        site.name if client.id in several else None, product.name.strip() or product.code)
             for line, client, site, product in rows]
    return BoughtThrough(len({line.client_id for line in lines}), own is not None, lines)


def mark(db: Session, client_id: str) -> None:
    """Puts an existing company on the list. Doing it again changes nothing."""
    lock(db, client_id).added_as_distributor = True
    save(db)
