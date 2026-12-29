"""What Finance is told about who pays (BIL-1b): the client's billing details as they are now."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.models import Client

MOST_MERGED = 200  # what the message holds


@dataclass(frozen=True)
class Payer:
    id: str
    merged_ids: tuple[str, ...]  # duplicates that were moved into this client (CON-12)
    name: str
    name_ar: str | None
    legal_name: str | None
    tax_number: str | None
    address: str | None
    city: str | None


def payer(db: Session, client_id: str) -> Payer:
    client = db.get(Client, client_id)
    merged = db.scalars(select(Client.id).where(Client.moved_to_id == client_id).order_by(Client.id).limit(MOST_MERGED))
    return Payer(client.id, tuple(merged), client.name, client.name_ar, client.legal_name, client.tax_number,
                 client.address, client.city)
