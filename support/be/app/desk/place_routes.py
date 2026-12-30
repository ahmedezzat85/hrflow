"""The tickets of one client or one site (TKT-8), for the pages that show a client, in Contracts and Support Desk. The
pages ask the desk themselves: the contracts module never does."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk.models_tickets import NEW, OPEN, WAITING, Ticket
from app.service.sign_in import require_permission

router = APIRouter(prefix="/api/desk", dependencies=[Depends(require_permission("desk.ticket.read"))])


class PlaceTicket(BaseModel):
    id: str
    number: str
    title: str
    status: str
    priority: str
    close_reason: str | None
    site_name: str | None  # the site it counts at today (CON-12)
    product_name: str | None
    created_at: dt.datetime


class PlaceTickets(BaseModel):
    tickets: list[PlaceTicket]


def _known(value: str) -> None:
    if "\0" in value or len(value) > 36:
        raise HTTPException(status_code=404, detail="not found")


def _listed(db: Session, counting: dict[str, str], *where) -> PlaceTickets:
    """Newest first."""
    found = db.scalars(select(Ticket).where(*where).order_by(Ticket.created_at.desc(), Ticket.number.desc())).all()
    names = clients.site_names(db, set(counting.values()))
    products = clients.places(db, [t.client_product_id for t in found if t.client_product_id])
    return PlaceTickets(tickets=[PlaceTicket(
        id=t.id, number=t.number, title=t.title, status=t.status, priority=t.priority, close_reason=t.close_reason,
        site_name=names.get(counting.get(t.site_id, "")),
        product_name=products[t.client_product_id].product_name if t.client_product_id else None,
        created_at=t.created_at) for t in found])


@router.get("/clients/{client_id}/tickets", response_model=PlaceTickets)
def client_tickets(client_id: str, request: Request):
    """The client's tickets that are not done."""
    _known(client_id)
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        if client_id not in clients.client_names(db, [client_id]):
            raise HTTPException(status_code=404, detail="not found")
        return _listed(db, clients.counting_sites(db, client_id),
                       Ticket.client_id == client_id, Ticket.status.in_((NEW, OPEN, WAITING)))


@router.get("/sites/{site_id}/tickets", response_model=PlaceTickets)
def site_tickets(site_id: str, request: Request):
    """Every ticket of the site, done ones too, with those of the sites joined into it."""
    _known(site_id)
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        site = clients.site_at(db, site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="not found")
        counting = clients.counting_sites(db, site.client_id)
        family = [old for old, today in counting.items() if today == site_id]
        return _listed(db, counting, Ticket.site_id.in_(family))
