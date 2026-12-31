"""The installed version and a ticket (OPS-2). A change is written through M8's history with the ticket, and an install
or upgrade of installed software is not resolved without one (proposal D). A cloud product has no version."""
import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import history, recording, systems
from app.desk.models import SiteSystem, VersionRecord
from app.desk.models_tickets import INSTALLATION, UPGRADE, Ticket

# Fixed texts the screens know.
VERSION_NEEDED = "a version record is needed"
NO_VERSION = "the product has no version"
NOT_THIS_TICKET = "not a system of this ticket"
CHANGES = (recording.UPGRADE, recording.DOWNGRADE, systems.FIRST_INSTALLATION)


def product_of(db: Session, ticket: Ticket) -> clients.SupportedProduct | None:
    """The ticket's product, when it is installed software."""
    if ticket.client_product_id is None:
        return None
    place = clients.places(db, [ticket.client_product_id])[ticket.client_product_id]
    product = clients.supported_product(db, place.product_id)
    return None if product is None or product.included_in_subscription else product


def systems_of(db: Session, ticket: Ticket) -> list[SiteSystem]:
    """The systems of the ticket's product in use at its site."""
    product = product_of(db, ticket)
    if product is None:
        return []
    site_id, _ = clients.site_family(db, ticket.site_id)
    found, _ = systems.systems_at(db, site_id)
    places = clients.places(db, {s.client_product_id for s in found})
    return [s for s in found
            if s.no_longer_in_use_since is None and places[s.client_product_id].product_id == product.id]


def recorded(db: Session, ticket: Ticket) -> bool:
    return db.scalar(select(VersionRecord.id).where(VersionRecord.ticket_id == ticket.id).limit(1)) is not None


def missing(db: Session, ticket: Ticket) -> bool:
    """An install or upgrade without a record. Not for a product nothing could be recorded for."""
    if ticket.work_kind not in (UPGRADE, INSTALLATION) or recorded(db, ticket):
        return False
    product = product_of(db, ticket)
    return product is not None and (systems.choosable(product) or bool(systems_of(db, ticket)))


def record(db: Session, ticket: Ticket, person_id: str, record_id: str, *, kind: str, release_id: str,
           system_id: str, at: dt.datetime | None, may_add_product: bool) -> None:
    """`system_id` empty: a new system at the ticket's site (a first installation only). `at` empty: now. The same ids
    again change nothing. The caller holds the ticket, and with it the client."""
    product = product_of(db, ticket)
    if product is None:
        raise systems.Refused(NO_VERSION)
    site_id, _ = clients.site_family(db, ticket.site_id)
    day = (at or dt.datetime.now(dt.timezone.utc)).astimezone(
        ZoneInfo(systems.site(db, site_id).time_zone)).date()
    if not release_id:
        raise systems.Refused(systems.NOT_A_RELEASE)
    if not system_id:
        if kind != systems.FIRST_INSTALLATION:
            raise systems.Refused(NOT_THIS_TICKET)
        systems.add(db, site_id, record_id, person_id, product_id=product.id, release_id=release_id,
                    installed_on=day, name="", may_add_product=may_add_product, ticket_id=ticket.id)
        return
    if system_id not in {s.id for s in systems_of(db, ticket)}:
        raise systems.Refused(NOT_THIS_TICKET)
    recording.record(db, system_id, record_id, person_id, kind=kind, release_id=release_id, happened_on=day, note="",
                     corrects_id="", ticket_id=ticket.id)
