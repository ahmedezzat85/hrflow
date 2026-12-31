"""Logging a ticket and checking its cover (TKT-1).

- The browser makes the ticket's id, so a second press, or a retry after a lost answer, makes no second ticket.
- The client is locked before its product line is read or added, as by every writer of what hangs on a client.
- The cover answer is that of `contracts` for the day at the site of the first contact and the kind of work. It is kept
  as a decision, and what it said then is written into the history (codes, ids and dates only): the ticket page shows
  that, however the cover changes later. `check_cover_again` is also for a later change (TKT-4); earlier answers stay.
"""
import datetime as dt
from dataclasses import asdict, dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import deadlines, life, notices
from app.desk.models_tickets import CLOSED, INSTALLATION, Ticket, TicketEvent
from app.desk.numbering import next_number

OPENED, COVER_CHECKED = "opened", "cover_checked"
OLDEST_CONTACT = dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc)
CLOCKS_APART = dt.timedelta(minutes=1)

ARCHIVED = "client is archived"  # fixed texts the screen knows
CONTACT_LATER = "first contact is later than now"
CONTACT_TOO_OLD = "first contact is too long ago"
SITE_NEEDED = "site is needed"
UNKNOWN_SITE = "unknown site"
UNKNOWN_CONTACT = "unknown contact"
ALREADY_ADDED = "already added"
UNKNOWN_LINK = "not a closed ticket of this client"


class Unknown(Exception):
    """No such client or ticket."""


class Refused(Exception):
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


class NotAllowed(Exception):
    """A product or a contact would be added to the client, and the person may not change clients."""


@dataclass(frozen=True)
class Cover:
    """What the screens show of a cover answer."""

    result: str
    reason_code: str
    kind: str | None = None
    agreement_id: str | None = None
    agreement_number: str | None = None
    covered_until: dt.date | None = None
    starts_on: dt.date | None = None
    ended_on: dt.date | None = None
    refused_on: dt.date | None = None


UNKNOWN_PRODUCT = Cover("to_confirm", "product_unknown")
_DATES = ("covered_until", "starts_on", "ended_on", "refused_on")


def cover_of(answer: contracts.CoverAnswer) -> Cover:
    return Cover(**{name: getattr(answer, name) for name in Cover.__dataclass_fields__})


def contact_time(typed: dt.datetime | None, now: dt.datetime) -> dt.datetime:
    """`typed` empty: now."""
    if typed is None:
        return now
    if typed > now + CLOCKS_APART:
        raise Refused(CONTACT_LATER)
    if typed < OLDEST_CONTACT:
        raise Refused(CONTACT_TOO_OLD)
    return min(typed, now)


def day_at(moment: dt.datetime, time_zone: str) -> dt.date:
    return moment.astimezone(ZoneInfo(time_zone)).date()


def covers_for(db: Session, line_ids: list[str], first_contact: dt.datetime, work_kind: str) -> dict[str, Cover]:
    """The answer of each line for the day of the first contact at its site. Changes nothing."""
    answers = contracts.check_cover_many(db, line_ids, work_kind=work_kind, at=first_contact)
    return {line_id: cover_of(answer) for line_id, answer in answers.items()}


def removed_lines(db: Session, site_id: str) -> dict[str, str]:
    """For each product, a line that counted at this site and was removed: its cover is that of a line added again."""
    ids = list(clients.line_ids_counting_at(db, [site_id]))
    gone = clients.archived_among(db, ids)
    return {place.product_id: line_id for line_id, place in clients.places(db, gone).items()}


def cover_if_added(db: Session, product: clients.SupportedProduct, removed: str | None, work_kind: str,
                   day: dt.date, today: dt.date) -> Cover:
    """What a product the client does not have at the site will answer once the ticket adds it. With a `removed` line
    of it there, `contracts` says so. Otherwise a product whose support comes with the subscription waits for a manager
    to confirm it, from today; any other has no cover."""
    if removed:
        return cover_of(contracts.check_cover_added_again(db, removed, day, work_kind))
    if not product.included_in_subscription:
        return Cover("not_covered", "no_cover")
    if day < today:
        return Cover("not_covered", "starts_later", kind="cloud", starts_on=today)
    if work_kind == INSTALLATION:
        return Cover("not_covered", "installation_chargeable", kind="cloud")
    return Cover("to_confirm", "to_confirm", kind="cloud")


def check_cover_again(db: Session, ticket: Ticket, person_id: str) -> None:
    """Decides the cover of the ticket's product line as the ticket stands now, and keeps the answer beside the earlier
    ones. The caller has locked the client. Without a product line there is nothing to decide."""
    if ticket.client_product_id is None:
        ticket.coverage_decision_id = None
        return
    line = clients.cover_lines(db, [ticket.client_product_id])[ticket.client_product_id]
    day = day_at(ticket.first_contact_at, line.time_zone)
    decision = contracts.decide_cover(db, line.id, day, ticket.work_kind, decided_by=person_id)
    said = asdict(cover_of(contracts.check_cover(db, line.id, day, ticket.work_kind)))
    detail = {name: value.isoformat() if isinstance(value, dt.date) else value for name, value in said.items()}
    db.add(TicketEvent(ticket_id=ticket.id, kind=COVER_CHECKED, actor_id=person_id,
                       detail={**detail, "decision_id": decision.id, "day": day.isoformat(),
                               "work_kind": ticket.work_kind}))
    ticket.coverage_decision_id = decision.id


def kept_cover(db: Session, ticket: Ticket) -> Cover:
    """The answer the ticket points to, as it was given."""
    if ticket.coverage_decision_id is None:
        return UNKNOWN_PRODUCT
    detail = db.scalar(select(TicketEvent.detail).where(
        TicketEvent.ticket_id == ticket.id, TicketEvent.kind == COVER_CHECKED,
        TicketEvent.detail["decision_id"].astext == ticket.coverage_decision_id))
    return Cover(**{name: dt.date.fromisoformat(value) if name in _DATES and value else value
                    for name, value in detail.items() if name in Cover.__dataclass_fields__})


def sync_clocks(db: Session, ticket: Ticket, person_id: str, **how) -> None:
    """The clocks follow the cover answer as it is kept now (app/desk/deadlines.py)."""
    db.flush()
    cover = kept_cover(db, ticket)
    deadlines.sync(db, ticket, person_id, cover.result, cover.agreement_id, **how)


def contact_owners(db: Session, client_id: str) -> set[str]:
    """Whose people may have contacted us: the client and the distributors of its products."""
    return {client_id} | clients.distributors_of(db, clients.lines_in_use(db, client_id))


def open_ticket(db: Session, ticket_id: str, person_id: str, *, client_id: str, site_id: str, product_id: str,
                title: str, description: str, came_by: str, work_kind: str, priority: str,
                first_contact_at: dt.datetime | None, contact_id: str, contact_name: str,
                may_write_clients: bool, linked_to_id: str = "") -> None:
    """`product_id` empty: "I do not know yet". `first_contact_at` empty: now. A product the client does not have at
    the site is added to its products, and a caller typed by name to its contacts, in the same transaction. The same
    id and texts again change nothing."""
    try:
        clients.lock_client(db, client_id)  # also the second of two presses waits here for the first
    except clients.RecordChanged:
        raise Refused(ARCHIVED)
    values = {"client_id": client_id, "title": title.strip(), "description": description.strip() or None,
              "came_by": came_by, "work_kind": work_kind, "priority": priority, "created_by": person_id,
              "linked_to_id": linked_to_id or None}
    # Kept with the opening, because the ticket holds what these became: a site or a time filled in.
    asked = {"site_id": site_id,
             "first_contact_at": first_contact_at.isoformat() if first_contact_at else None}
    already = db.get(Ticket, ticket_id)
    if already is not None:
        line_id = already.client_product_id
        product = clients.places(db, [line_id])[line_id].product_id if line_id else ""
        opened = db.scalar(select(TicketEvent.detail).where(TicketEvent.ticket_id == ticket_id,
                                                            TicketEvent.kind == OPENED))
        if (any(getattr(already, k) != v for k, v in values.items()) or product != product_id
                or opened.get("asked") != asked or not _same_caller(db, already, contact_id, contact_name)):
            raise Refused(ALREADY_ADDED)  # no repeat: nothing typed may be dropped silently
        return
    if linked_to_id:
        earlier = db.get(Ticket, linked_to_id)
        if (earlier is None or earlier.client_id != client_id
                or life.status_now(db, [earlier])[earlier.id].status != CLOSED):
            raise Refused(UNKNOWN_LINK)
    now = dt.datetime.now(dt.timezone.utc)
    first_contact = contact_time(first_contact_at, now)
    site_id, line_id = place(db, client_id, site_id, product_id, may_write_clients)

    if contact_id:
        owners = contact_owners(db, client_id)
        if contact_id not in {c.id for c in clients.contacts_of(db, owners)}:
            raise Refused(UNKNOWN_CONTACT)
    elif contact_name.strip():
        if not may_write_clients:
            raise NotAllowed
        contact_id = clients.add_named_contact(db, client_id, contact_name)

    ticket = Ticket(id=ticket_id, number=next_number(db, now), site_id=site_id, client_product_id=line_id,
                    first_contact_at=first_contact, contact_id=contact_id or None, **values)
    db.add(ticket)
    db.flush()
    db.add(TicketEvent(ticket_id=ticket.id, kind=OPENED, actor_id=person_id,
                       detail={"came_by": came_by, "work_kind": work_kind, "priority": priority, "asked": asked}))
    check_cover_again(db, ticket, person_id)
    sync_clocks(db, ticket, person_id)
    notices.new_ticket(db, ticket)


def _same_caller(db: Session, ticket: Ticket, contact_id: str, contact_name: str) -> bool:
    if contact_id:
        return contact_id == ticket.contact_id
    if not contact_name.strip():
        return ticket.contact_id is None
    stored = clients.contact_by_id(db, ticket.contact_id) if ticket.contact_id else None
    return stored is not None and clients.same_name(stored.name, contact_name)


def place(db: Session, client_id: str, site_id: str, product_id: str,
           may_write_clients: bool) -> tuple[str | None, str | None]:
    """The ticket's site and product line. A single site is filled in."""
    sites = [s.id for s in clients.active_sites(db, client_id)]
    if site_id and site_id not in sites:
        raise Refused(UNKNOWN_SITE)
    if not product_id:
        return site_id or (sites[0] if len(sites) == 1 else None), None
    if not site_id:
        lines = clients.places(db, clients.lines_in_use(db, client_id)).values()
        with_it = {p.site_id for p in lines if p.product_id == product_id}
        if len(with_it) == 1:
            site_id = with_it.pop()
        elif len(sites) == 1:
            site_id = sites[0]
        else:
            raise Refused(SITE_NEEDED)
    line_id = clients.line_for(db, client_id, site_id, product_id, may_add=may_write_clients, sold=False)
    if line_id is None:
        raise NotAllowed
    return site_id, line_id
