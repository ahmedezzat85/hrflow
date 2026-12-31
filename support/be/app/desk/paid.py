"""Whether a ticket's work has been paid for, or released, asked by what writes its clocks (app/desk/deadlines.py)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk.models_offers import ACCEPTED, TicketOffer
from app.desk.models_tickets import Ticket


def products_of(db: Session, line_ids) -> dict[str, str]:
    """The catalogue product of each of these product lines. A price is for a product: correcting the ticket's site
    keeps it, another product does not."""
    return {line_id: place.product_id for line_id, place in clients.places(db, list(filter(None, line_ids))).items()}


def of_product(db: Session, ticket: Ticket, found: list) -> list:
    """Those of these prices that are for the product the ticket has now."""
    products = products_of(db, [ticket.client_product_id, *(o.client_product_id for o in found)])
    now = products.get(ticket.client_product_id)
    return [o for o in found if now is not None and products.get(o.client_product_id) == now]


def dead(job) -> bool:
    """Finance refused the request or voided the invoice and nothing started: this price can no longer be paid."""
    return not job.started and job.money in (contracts.REFUSED, contracts.VOIDED)


def paid_for(db: Session, ticket: Ticket) -> bool:
    """An accepted price whose cover has started: paid in full, or released by a manager. A reversed payment does not
    undo it here (M10-5: a manager decides)."""
    found = db.scalars(select(TicketOffer).where(TicketOffer.ticket_id == ticket.id,
                                                 TicketOffer.state == ACCEPTED)).all()
    ids = [o.agreement_id for o in of_product(db, ticket, found)]
    return any(job.started for job in contracts.jobs(db, ids).values())
