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


def client_names(db: Session, client_ids: Collection[str | None]) -> dict[str, str]:
    wanted = {c for c in client_ids if c}
    return dict(db.execute(select(Client.id, Client.name).where(Client.id.in_(wanted))).all())
