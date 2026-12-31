"""Whether a ticket's work has been paid for, or released, asked by what writes its clocks (app/desk/deadlines.py)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import api as contracts
from app.desk.models_offers import ACCEPTED, TicketOffer
from app.desk.models_tickets import Ticket


def paid_for(db: Session, ticket: Ticket) -> bool:
    """An accepted price whose cover has started: paid in full, or released by a manager. A reversed payment does not
    undo it here (M10-5: a manager decides)."""
    ids = db.scalars(select(TicketOffer.agreement_id).where(TicketOffer.ticket_id == ticket.id,
                                                            TicketOffer.state == ACCEPTED)).all()
    return any(job.started for job in contracts.jobs(db, ids).values())
