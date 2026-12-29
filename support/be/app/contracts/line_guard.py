"""Keeps a client's product line, site and client in place while cover or a contract hangs on them (CON-1a). The clients
module asks before it changes them (app.clients.api.set_guard); app/main.py connects the two.

The database itself refuses a new site or product on a line that has cover (a foreign key on all three); this says it in
words first, and also stops archiving. Dates are read in the site's time zone. The caller holds the client's lock, which
every writer of cover takes too.
"""
import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import direct_cover
from app.contracts.models import Agreement, AgreementLine, Entitlement

COVER_STAYS = "cover or contract stands"  # fixed texts the screens know
LINE_HAS_COVER = "line has cover"
OPEN_DEAL = ("proposed", "agreed")


def _today(time_zone: str) -> dt.date:
    return dt.datetime.now(ZoneInfo(time_zone)).date()


def _covered(db: Session, where, today: dt.date) -> bool:
    """Cover that runs today or is booked for later, of any kind and also one that still waits."""
    last_day = func.least(Entitlement.end_date, Entitlement.capped_on)  # NULL only when both are
    return db.scalar(select(Entitlement.id).where(
        where, Entitlement.status != "cancelled", or_(last_day.is_(None), last_day >= today)).limit(1)) is not None


def _on_open_deal(db: Session, line_ids: tuple[str, ...]) -> bool:
    """A live line of a deal or agreed contract, with or without cover. An active contract is judged by its cover."""
    return db.scalar(select(AgreementLine.id).join(Agreement, Agreement.id == AgreementLine.agreement_id).where(
        AgreementLine.client_product_id.in_(line_ids), AgreementLine.state == "live",
        Agreement.status.in_(OPEN_DEAL)).limit(1)) is not None


def _names_in_force(db: Session, client_id: str) -> bool:
    """A deal or agreed contract naming the client or payer, or an active one whose cover still runs or is booked. The
    cover decides, not the contract's own dates: lines end on their own days, at sites with their own today."""
    named = or_(Agreement.client_id == client_id, Agreement.billed_to_id == client_id)
    if db.scalar(select(Agreement.id).where(named, Agreement.status.in_(OPEN_DEAL)).limit(1)):
        return True
    cover = db.execute(
        select(Entitlement.client_product_id, func.least(Entitlement.end_date, Entitlement.capped_on))
        .join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .join(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(named, Agreement.status == "active", Entitlement.status != "cancelled")).all()
    places = clients.cover_lines(db, {line_id for line_id, _ in cover})  # today at the site that counts, also if joined
    return any(last_day is None or last_day >= _today(places[line_id].time_zone) for line_id, last_day in cover)


class LineGuard:
    def line_added(self, db: Session, line: clients.Line) -> None:
        direct_cover.ask_for_confirmation(db, line.id)

    def line_change(self, db: Session, line: clients.Line) -> str | None:
        """A new site or product for the line."""
        if db.scalar(select(Entitlement.id).where(Entitlement.client_product_id.in_(line.family)).limit(1)):
            return LINE_HAS_COVER
        return self.lines_archive(db, [line])

    def lines_archive(self, db: Session, lines: list[clients.Line]) -> str | None:
        for line in lines:
            # Also cover of a joined site that now counts here (CON-12).
            here = or_(Entitlement.client_product_id.in_(line.family),
                       (Entitlement.guard_site_id == line.site_id) & (Entitlement.product_id == line.product_id))
            if _covered(db, here, _today(line.time_zone)) or _on_open_deal(db, line.family):
                return COVER_STAYS
        return None

    def site_archive(self, db: Session, site_id: str, time_zone: str, lines: list[clients.Line]) -> str | None:
        if _covered(db, Entitlement.guard_site_id == site_id, _today(time_zone)):
            return COVER_STAYS
        return self.lines_archive(db, lines)

    def client_archive(self, db: Session, client_id: str, lines: list[clients.Line]) -> str | None:
        """Also a contract that names the client as client or as payer."""
        if _names_in_force(db, client_id):
            return COVER_STAYS
        return self.lines_archive(db, lines)
