"""What the spreadsheet import asks about clients, sites and products, many names at once (CON-9a). Read only.

Names are compared cleaned (`platform_kit.names.clean_name`). A moved client and a joined site lead to the one that
took them over.
"""
import datetime as dt
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from platform_kit.names import clean_name

from app.clients.models import Client, ClientProduct, ClientSite, ProductRef, ProductSetting
from app.clients.search import NAMES


@dataclass(frozen=True)
class NamedClient:
    id: str
    name: str
    city: str | None
    archived: bool


@dataclass(frozen=True)
class ImportSite:
    id: str  # of a joined site, the site it was joined into
    client_id: str
    name_clean: str
    archived: bool  # archived and not joined into another
    family: frozenset[str]  # this site and every site joined into it
    time_zone: str


@dataclass(frozen=True)
class ImportLine:
    id: str
    distributor_id: str | None
    bought: str  # not_set, direct or distributor
    installed_on: dt.date | None


@dataclass(frozen=True)
class ImportProduct:
    id: str
    supported: bool
    in_subscription: bool  # support is included, so there is no free first year


def _named(row: Client) -> NamedClient:
    return NamedClient(row.id, row.name, row.city, row.archived_at is not None)


def clients_by_id(db: Session, ids: Iterable[str]) -> dict[str, NamedClient]:
    """Each id to its client, or to the one it was moved to."""
    wanted = set(ids)
    rows: dict[str, Client] = {}
    missing = set(wanted)
    while missing:
        rows.update({c.id: c for c in db.scalars(select(Client).where(Client.id.in_(missing)))})
        missing = {c.moved_to_id for c in rows.values() if c.moved_to_id} - set(rows)
    found = {}
    for start in wanted & set(rows):
        client = rows[start]
        while client.moved_to_id:
            client = rows[client.moved_to_id]
        found[start] = _named(client)
    return found


def clients_named(db: Session, names: set[str]) -> dict[str, list[NamedClient]]:
    """For each cleaned name: the clients that have it as name, Arabic name or legal name, ordered by name."""
    if not names:
        return {}
    rows = list(db.scalars(select(Client).where(or_(*(column.in_(names) for column in NAMES)))
                           .order_by(Client.name_clean, Client.id)))
    current = clients_by_id(db, [row.id for row in rows])
    found: dict[str, dict[str, NamedClient]] = {}
    for row in rows:
        for name in {row.name_clean, row.name_ar_clean, row.legal_name_clean} & names:
            found.setdefault(name, {})[current[row.id].id] = current[row.id]
    return {name: list(clients.values()) for name, clients in found.items()}


def client_hints(db: Session, ids: set[str]) -> dict[str, tuple[dt.datetime, list[str]]]:
    """To tell apart clients of one name and city: when each was added, and the names of its sites in use."""
    if not ids:
        return {}
    sites: dict[str, list[str]] = {}
    for client_id, name in db.execute(select(ClientSite.client_id, ClientSite.name)
                                      .where(ClientSite.client_id.in_(ids), ClientSite.archived_at.is_(None))
                                      .order_by(ClientSite.name_clean, ClientSite.id)):
        sites.setdefault(client_id, []).append(name)
    added = db.execute(select(Client.id, Client.created_at).where(Client.id.in_(ids)))
    return {client_id: (at, sites.get(client_id, [])) for client_id, at in added}


def sites_of(db: Session, client_ids: set[str]) -> dict[tuple[str, str], ImportSite]:
    """(client id, cleaned site name) to the site. A site that is in use wins over an archived one of the same name."""
    if not client_ids:
        return {}
    rows = {s.id: s for s in db.scalars(select(ClientSite).where(ClientSite.client_id.in_(client_ids))
                                        .order_by(ClientSite.id))}

    def end(site: ClientSite) -> ClientSite:
        while site.merged_into_id in rows:
            site = rows[site.merged_into_id]
        return site

    family: dict[str, set[str]] = {}
    for site in rows.values():
        family.setdefault(end(site).id, set()).add(site.id)
    found: dict[tuple[str, str], ImportSite] = {}
    for site in sorted(rows.values(), key=lambda s: (s.archived_at is not None, s.merged_into_id is not None, s.id)):
        target = end(site)
        found.setdefault((site.client_id, site.name_clean), ImportSite(
            target.id, target.client_id, site.name_clean, target.archived_at is not None,
            frozenset(family[target.id]), target.time_zone))
    return found


def products_named(db: Session) -> dict[str, list[ImportProduct]]:
    """Cleaned name of every active product to what is saved about it."""
    found: dict[str, list[ImportProduct]] = {}
    rows = db.execute(select(ProductRef.id, ProductRef.name, ProductSetting.is_supported,
                             ProductSetting.included_in_subscription)
                      .outerjoin(ProductSetting, ProductSetting.product_id == ProductRef.id)
                      .where(ProductRef.is_active).order_by(ProductRef.id))
    for product_id, name, supported, included in rows:
        found.setdefault(clean_name(name), []).append(ImportProduct(product_id, bool(supported), bool(included)))
    return found


def lines_at(db: Session, site_ids: set[str]) -> dict[tuple[str, str], ImportLine]:
    """(site id, product id) to the product line in use there."""
    if not site_ids:
        return {}
    rows = db.scalars(select(ClientProduct).where(ClientProduct.site_id.in_(site_ids),
                                                  ClientProduct.archived_at.is_(None)))
    return {(r.site_id, r.product_id): ImportLine(r.id, r.distributor_id, r.bought, r.installed_on) for r in rows}


def line_clients(db: Session, line_ids: set[str]) -> dict[str, str]:
    """Product line to its client, also for an archived line."""
    if not line_ids:
        return {}
    return dict(db.execute(select(ClientProduct.id, ClientProduct.client_id)
                           .where(ClientProduct.id.in_(line_ids))).all())
