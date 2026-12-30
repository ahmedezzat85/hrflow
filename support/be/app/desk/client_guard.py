"""The tickets of a duplicate client go to the right one (CON-12). app/main.py hands this to the clients module beside
the other checks (app.clients.api.set_guard), so neither clients nor contracts calls desk.

A ticket never stops a change. Its site and product line stay as logged: a joined site keeps its tickets.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.desk.models_tickets import Ticket


class TicketGuard:
    def line_change(self, db: Session, line) -> None:
        return None

    def lines_archive(self, db: Session, lines: list) -> None:
        return None

    def site_archive(self, db: Session, site_id: str, time_zone: str, lines: list) -> None:
        return None

    def client_archive(self, db: Session, client_id: str, lines: list) -> None:
        return None

    def client_records(self, db: Session, client_id: str) -> dict[str, int]:
        return {"tickets": db.scalar(select(func.count()).select_from(Ticket).where(Ticket.client_id == client_id))}

    def client_moved(self, db: Session, duplicate_id: str, right_id: str) -> None:
        """The caller holds both clients' locks and commits. Each ticket goes to its next version, so a screen read
        before the move cannot save over it."""
        for ticket in db.scalars(select(Ticket).where(Ticket.client_id == duplicate_id).order_by(Ticket.id)
                                 .with_for_update().execution_options(populate_existing=True)):
            ticket.client_id = right_id
        db.flush()
