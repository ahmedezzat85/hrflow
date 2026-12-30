"""Sites, products and names for what other modules write down: contracts and their history."""
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.models import Client, ClientProduct, ClientSite, ProductRef


@dataclass(frozen=True)
class Place:
    """One product line: what it is and where, with the names as they are now."""

    id: str
    site_id: str
    site_name: str
    product_id: str
    product_name: str


def places(db: Session, line_ids: Collection[str]) -> dict[str, Place]:
    """The product lines with these ids, archived ones too."""
    found = db.execute(select(ClientProduct.id, ClientProduct.site_id, ClientSite.name, ClientProduct.product_id,
                              ProductRef.name)
                       .join(ClientSite, ClientSite.id == ClientProduct.site_id)
                       .join(ProductRef, ProductRef.id == ClientProduct.product_id)
                       .where(ClientProduct.id.in_(set(line_ids))))
    return {row[0]: Place(*row) for row in found}


def archived_ids(db: Session, client_ids: Collection[str]) -> set[str]:
    """Which of these clients are archived."""
    return set(db.scalars(select(Client.id).where(Client.id.in_(set(client_ids)), Client.archived_at.is_not(None))))


def site_names(db: Session, site_ids: Collection[str]) -> dict[str, str]:
    return dict(db.execute(select(ClientSite.id, ClientSite.name).where(ClientSite.id.in_(set(site_ids)))).all())


def site_ids_matching(db: Session, words: list[str]) -> set[str]:
    """Sites whose name holds every one of these words, cleaned as names are (platform_kit.names.clean_name)."""
    if not words:
        return set()
    return set(db.scalars(select(ClientSite.id).where(
        *(ClientSite.name_clean.contains(word, autoescape=True) for word in words))))


def counting_sites(db: Session, client_id: str) -> dict[str, str]:
    """Each site of the client, to the site it counts at today: itself, or the one it was joined into, directly or
    through another (CON-12). Records kept at a joined site keep naming it."""
    into = dict(db.execute(select(ClientSite.id, ClientSite.merged_into_id)
                           .where(ClientSite.client_id == client_id)).all())

    def today(site_id: str) -> str:
        while into.get(site_id):
            site_id = into[site_id]
        return site_id

    return {site_id: today(site_id) for site_id in into}


def client_names(db: Session, client_ids: Collection[str | None]) -> dict[str, str]:
    wanted = {c for c in client_ids if c}
    return dict(db.execute(select(Client.id, Client.name).where(Client.id.in_(wanted))).all())


@dataclass(frozen=True)
class SiteAt:
    """One site of a client, for a module that keeps records at it."""

    id: str
    client_id: str
    time_zone: str
    in_use: bool  # not archived, and not joined into another site


def site_family(db: Session, site_id: str) -> tuple[str, list[str]]:
    """The site that counts today for this one (CON-12: joined sites), and it with every site joined into it."""
    now = site_id
    while (into := db.scalar(select(ClientSite.merged_into_id).where(ClientSite.id == now))) is not None:
        now = into
    joined = select(ClientSite.id).where(ClientSite.id == now).cte(recursive=True)
    joined = joined.union_all(select(ClientSite.id).join(joined, ClientSite.merged_into_id == joined.c.id))
    return now, list(db.scalars(select(joined.c.id)))


def site_at(db: Session, site_id: str) -> SiteAt | None:
    row = db.execute(select(ClientSite.id, ClientSite.client_id, ClientSite.time_zone, ClientSite.archived_at,
                            ClientSite.merged_into_id).where(ClientSite.id == site_id)).first()
    if row is None:
        return None
    return SiteAt(row.id, row.client_id, row.time_zone, row.archived_at is None and row.merged_into_id is None)


def products_at(db: Session, site_id: str) -> set[str]:
    """The products this site has a line in use for."""
    return set(db.scalars(select(ClientProduct.product_id).where(ClientProduct.site_id == site_id,
                                                                 ClientProduct.archived_at.is_(None))))


@dataclass(frozen=True)
class ListedSite:
    """A site as a list of another module names it."""

    id: str
    name: str
    city: str | None
    client_id: str
    client_name: str
    client_name_ar: str | None
    client_city: str | None


def listed_sites(db: Session, site_ids: Collection[str]) -> dict[str, ListedSite]:
    """These sites with their client, without archived ones."""
    found = db.execute(select(ClientSite.id, ClientSite.name, ClientSite.city, Client.id, Client.name, Client.name_ar,
                              Client.city)
                       .join(Client, Client.id == ClientSite.client_id)
                       .where(ClientSite.id.in_(set(site_ids)), ClientSite.archived_at.is_(None),
                              Client.archived_at.is_(None)))
    return {row[0]: ListedSite(*row) for row in found}
