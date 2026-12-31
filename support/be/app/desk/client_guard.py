"""The tickets of a duplicate client go to the right one (CON-12). app/main.py hands this to the clients module beside
the other checks (app.clients.api.set_guard), so neither clients nor contracts calls desk. A client with a ticket that
is not closed cannot be archived.

A product line with tickets keeps its product and site, as one with cover or a system does: a ticket names the line
and its site together. A move leaves both as logged: a joined site keeps its tickets.
`line.family` also counts tickets of joined sites.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.desk import life
from app.desk.models_charges import Charge, TrustedLimit
from app.desk.models_tickets import CLOSED, Ticket

LINE_HAS_TICKET = "line has ticket"  # fixed texts the screens know
CLIENT_HAS_OPEN_TICKET = "client has open tickets"


class TicketGuard:
    def line_change(self, db: Session, line) -> str | None:
        """A new site or product for the line."""
        query = select(Ticket.id).where(Ticket.client_product_id.in_(line.family))
        return LINE_HAS_TICKET if db.scalar(query.limit(1)) else None

    def lines_archive(self, db: Session, lines: list) -> None:
        return None

    def site_archive(self, db: Session, site_id: str, time_zone: str, lines: list) -> None:
        return None

    def client_archive(self, db: Session, client_id: str, lines: list) -> str | None:
        """A resolved ticket still counts until its 3 working days have passed. The caller holds the client's lock."""
        unfinished = list(db.scalars(select(Ticket).where(Ticket.client_id == client_id, Ticket.status != CLOSED)))
        now = life.status_now(db, unfinished)
        return CLIENT_HAS_OPEN_TICKET if any(one.status != CLOSED for one in now.values()) else None

    def client_records(self, db: Session, client_id: str) -> dict[str, int]:
        return {"tickets": db.scalar(select(func.count()).select_from(Ticket).where(Ticket.client_id == client_id))}

    def client_moved(self, db: Session, duplicate_id: str, right_id: str) -> None:
        """The caller holds both clients' locks and commits. Each ticket goes to its next version, so a screen read
        before the move cannot save over it."""
        for ticket in db.scalars(select(Ticket).where(Ticket.client_id == duplicate_id).order_by(Ticket.id)
                                 .with_for_update().execution_options(populate_existing=True)):
            ticket.client_id = right_id
        for charge in db.scalars(select(Charge).where(Charge.client_id == duplicate_id).order_by(Charge.id)
                                 .with_for_update().execution_options(populate_existing=True)):
            charge.client_id = right_id
        # The right client's limit stays. A currency it has none for comes over; the duplicate is archived, and what
        # is left on it counts for nothing.
        kept = set(db.scalars(select(TrustedLimit.currency).where(TrustedLimit.client_id == right_id)))
        for limit in db.scalars(select(TrustedLimit).where(TrustedLimit.client_id == duplicate_id,
                                                           TrustedLimit.currency.not_in(kept))):
            limit.client_id = right_id
        db.flush()
