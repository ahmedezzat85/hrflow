"""Whether a ticket's work has been paid for, or released, asked by what writes its clocks (app/desk/deadlines.py)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import owed
from app.desk.models_offers import ACCEPTED, ANNUAL, TicketOffer
from app.desk.models_tickets import Ticket


def products_of(db: Session, line_ids) -> dict[str, str]:
    """The catalogue product of each of these product lines. A price is for a product: correcting the ticket's site
    keeps it, another product does not."""
    return {line_id: place.product_id for line_id, place in clients.places(db, list(filter(None, line_ids))).items()}


def money_came(job) -> bool:
    return job is not None and (job.started or job.money in (contracts.PART_PAID, contracts.PAID))


def counts(offer, line_id: str | None, products: dict[str, str], jobs: dict) -> bool:
    """Whether a price is one of the ticket whose product line is `line_id`. Annual support covers one site's line,
    so without money behind it, it does not move with a site correction."""
    now = products.get(line_id)
    if now is None or products.get(offer.client_product_id) != now:
        return False
    return offer.kind != ANNUAL or offer.client_product_id == line_id or money_came(jobs.get(offer.agreement_id))


def of_product(db: Session, ticket: Ticket, found: list) -> list:
    """Those of these prices that count for the product the ticket has now."""
    line_id = ticket.client_product_id
    products = products_of(db, [line_id, *(o.client_product_id for o in found)])
    jobs = contracts.jobs(db, [o.agreement_id for o in found if o.kind == ANNUAL and o.client_product_id != line_id])
    return [o for o in found if counts(o, line_id, products, jobs)]


def dead(job) -> bool:
    """Finance refused the request or voided the invoice and nothing started: this price can no longer be paid."""
    return not job.started and job.money in (contracts.REFUSED, contracts.VOIDED)


def accepted(db: Session, ticket: Ticket) -> list[tuple]:
    """(price, job) of the accepted prices of the ticket's product that can still be paid, oldest first."""
    found = db.scalars(select(TicketOffer).where(TicketOffer.ticket_id == ticket.id, TicketOffer.state == ACCEPTED)
                       .order_by(TicketOffer.sent_at, TicketOffer.id)).all()
    mine = of_product(db, ticket, found)
    jobs = contracts.jobs(db, [o.agreement_id for o in mine])
    return [(o, jobs[o.agreement_id]) for o in mine if not dead(jobs[o.agreement_id])]


def paid_for(db: Session, ticket: Ticket) -> bool:
    """An accepted price whose cover has started (paid in full, or released by a manager), or one that fitted the
    client's trusted limit. A reversed payment does not undo it here: a manager decides."""
    found = db.scalars(select(TicketOffer).where(TicketOffer.ticket_id == ticket.id,
                                                 TicketOffer.state == ACCEPTED)).all()
    mine = of_product(db, ticket, found)
    if owed.trusted_offers(db, [o.id for o in mine]):
        return True
    return any(job.started for job in contracts.jobs(db, [o.agreement_id for o in mine]).values())
