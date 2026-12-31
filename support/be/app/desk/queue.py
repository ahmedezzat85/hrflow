"""The list of tickets (TKT-3): the six tabs with their counts, the search, the priority filter and the order.

- **One statement for the counts and one for the page**, however many tickets there are; the names are then read for
  the page only. Search and priority count in the tabs too, so each tab holds as many rows as it says.
- **Order** (M10, proposal A): by the next deadline, overdue first. Tickets with no running clock follow by priority,
  then the one open or waiting longest. Done: the newest first.
- **The deadlines are worked out, not stored** (app/desk/clocks.py), so the clocks of every open ticket found are read,
  in a fixed number of queries, to order them and to count the overdue ones.
- **The cover shown is the kept answer** of the ticket, from its history, as on the ticket page.
- **A resolved ticket closes by itself** (`life.status_now`): the row and the status sort say Closed. It stays in Done,
  and keeps its place there: age and order count from when it was resolved.
- **Words** are found in the title and the description, compared cleaned as names are (platform_kit.names). The typed
  text is never logged.
"""
import datetime as dt
import re
import unicodedata
from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, case, exists, false, func, literal_column, or_, select, true
from sqlalchemy.orm import Session

from platform_kit.names import clean_name

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import clocks, life, paid as paid_of
from app.desk.models_offers import ACCEPTED, SENT, TicketOffer
from app.desk.models_tickets import (CLOSED, CRITICAL, HIGH, NEW, NORMAL_PRIORITY, OPEN, RESOLVED, WAITING, Ticket,
                                     TicketEvent)
from app.desk.tickets import COVER_CHECKED, UNKNOWN_PRODUCT
from app.service.api import names_of

MINE, UNASSIGNED, WAITING_TAB, ALL_OPEN, OVERDUE, DONE = "mine", "unassigned", "waiting", "open", "overdue", "done"
TABS = (MINE, UNASSIGNED, WAITING_TAB, ALL_OPEN, OVERDUE, DONE)
PAGE_SIZE = 50
LONGEST_SEARCH = 200
MOST_WORDS = 10
# "2026-0041", "SUP-2026-0041": a ticket number, not looked for among phone numbers.
NUMBER = re.compile(r"(sup-)?\d{4}-\d+|sup-[\d-]*")
BETWEEN_WORDS = re.compile(r"[\s\-\u2010-\u2015]+")

# What clean_name does to letters, for a text that is only stored as typed: the same letters count as one, and the
# vowel marks, the tatweel and invisible direction marks are dropped.
_SAME_FROM, _SAME_TO = "أإآٱىیة", "ااااييه"


def _span(first: int, last: int) -> str:
    return "".join(map(chr, range(first, last + 1)))


_DROPPED = "".join((_span(0x0610, 0x061A), _span(0x064B, 0x065F), _span(0x06D6, 0x06DC), _span(0x06DF, 0x06E4),
                    _span(0x06E7, 0x06E8), _span(0x06EA, 0x06ED), _span(0x200B, 0x200F), _span(0x202A, 0x202E),
                    _span(0x2066, 0x2069), "\u0640\u0670\u00ad\u061c\ufeff"))


@dataclass(frozen=True)
class Due:
    """The "Due" column: the deadline that comes first, or why there is none."""

    state: str  # late, near, due, paused, not_started, met, missed, none
    clock: str | None = None
    due_at: dt.datetime | None = None
    minutes: int | None = None  # counted minutes left, or late


@dataclass(frozen=True)
class Row:
    id: str
    number: str
    title: str
    client_name: str | None
    site_name: str | None
    product_name: str | None
    status: str
    wait_reason: str | None
    priority: str
    owned: bool
    owner_name: str | None
    cover: str
    may_start: bool
    paid: str | None  # "not_priced", "price_sent", "unpaid", "paid"; None: nothing to pay
    since: dt.datetime
    due: Due


@dataclass(frozen=True)
class Queue:
    rows: list[Row]
    counts: dict[str, int]
    total: int  # in the chosen tab
    page: int


def _plain(column) -> ColumnElement:
    """Two steps for speed: translate() looks each letter of the text up in its whole list, so a long list is slow,
    and a pattern drops the marks far faster. normalize() is skipped for a text already in that form."""
    text = func.coalesce(column, "")
    composed = case((text.op("IS")(literal_column("NFKC NORMALIZED")), text),
                    else_=func.normalize(text, literal_column("NFKC")))
    kept = func.regexp_replace(func.lower(composed), f"[{_DROPPED}]+", "", "g")
    return func.translate(kept, _SAME_FROM, _SAME_TO)


def _in_the_text(words: list[str]) -> ColumnElement[bool]:
    """Every word, in the title or the description. Cleaning the stored text letter by letter is slow, so Latin words
    are looked for in the text as typed, and other words in the text cleaned once for all of them (OFFSET 0 keeps the
    database from cleaning it again for each word)."""
    stored = Ticket.title.concat(" ").concat(func.coalesce(Ticket.description, ""))
    if all(word.isascii() for word in words):
        return and_(*(func.lower(stored).contains(word, autoescape=True) for word in words))
    cleaned = select(_plain(stored).label("body")).correlate(Ticket).offset(0).subquery()
    return exists(select(literal_column("1")).select_from(cleaned)
                  .where(*(cleaned.c.body.contains(word, autoescape=True) for word in words)))


def _latin_digits(text: str) -> str:
    return "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)


def _found(db: Session, typed: str) -> ColumnElement[bool]:
    """Number, client, site, or every typed word in the title or the description."""
    typed = typed.replace("\0", " ").strip()
    if not typed:
        return true()
    cleaned = _latin_digits(clean_name(typed))
    words = list(dict.fromkeys(filter(None, BETWEEN_WORDS.split(cleaned))))[:MOST_WORDS]
    if not words:
        return false()
    ways = [func.lower(Ticket.number).contains(cleaned, autoescape=True), _in_the_text(words)]
    if not NUMBER.fullmatch(cleaned):
        ways.append(Ticket.client_id.in_(clients.ids_matching(db, typed)))
        ways.append(Ticket.site_id.in_(clients.site_ids_matching(db, words)))
    return or_(*ways)


def _due(found: tuple | None, now: dt.datetime) -> Due:
    if found is None:
        return Due("none")
    nearest = clocks.next_due(found)
    if nearest is not None:
        state = "late" if nearest.state == clocks.OVERDUE else "near" if nearest.near(now) else "due"
        return Due(state, nearest.name, nearest.due_at, nearest.minutes)
    solution = found[1]
    if solution.state in (clocks.MET, clocks.MISSED, clocks.PAUSED) or not solution.stopped:
        return Due(solution.state, solution.name, minutes=solution.minutes)
    return Due("none")


def _by_deadline(open_tickets: list, read: dict, descending: bool) -> list[str]:
    ranks = {CRITICAL: 0, HIGH: 1, NORMAL_PRIORITY: 2}

    def key(ticket):
        rest = (ranks[ticket.priority], ticket.status_since, len(ticket.number), ticket.number)
        nearest = clocks.next_due(read.get(ticket.id, ()))
        return (1, *rest) if nearest is None else (0, nearest.due_at, *rest)

    return [t.id for t in sorted(open_tickets, key=key, reverse=descending)]


def _in_tab(person_id: str) -> dict[str, ColumnElement[bool]]:
    not_done = Ticket.status.in_((NEW, OPEN, WAITING))
    return {MINE: and_(not_done, Ticket.owner_id == person_id), UNASSIGNED: and_(not_done, Ticket.owner_id.is_(None)),
            WAITING_TAB: Ticket.status == WAITING, ALL_OPEN: not_done,
            OVERDUE: false(),  # which ones, only the clocks say
            DONE: Ticket.status.in_((RESOLVED, CLOSED))}


def cover_result() -> ColumnElement[str]:
    kept = (select(TicketEvent.detail["result"].astext)
            .where(TicketEvent.ticket_id == Ticket.id, TicketEvent.kind == COVER_CHECKED,
                   TicketEvent.detail["decision_id"].astext == Ticket.coverage_decision_id)
            .order_by(TicketEvent.at.desc()).limit(1).scalar_subquery())
    return func.coalesce(kept, UNKNOWN_PRODUCT.result)


def _ranked(column, values) -> ColumnElement[int]:
    return case({value: rank for rank, value in enumerate(values)}, value=column, else_=len(values))


def _order(db: Session, sort: str | None, descending: bool, tab: str, where, cover, waits) -> list:
    """Without a `sort`, the order of Done. With one, that column, then priority and the time open or waiting."""
    priority = _ranked(Ticket.priority, (CRITICAL, HIGH, NORMAL_PRIORITY))
    longest = Ticket.status_since.asc()
    number = [func.length(Ticket.number), Ticket.number]  # the counter may outgrow its four digits
    if sort is None:
        return [Ticket.status_since.desc(), *number]
    if sort == "due":  # of the Done tab, where no deadline is left: the newest first
        return [Ticket.status_since.asc() if descending else Ticket.status_since.desc(), *number]
    if sort == "owner":
        ids = db.scalars(select(Ticket.owner_id).where(*where, Ticket.owner_id.is_not(None)).distinct()).all()
        names = names_of(db, ids)
        by_name = sorted(ids, key=lambda i: (names.get(i, "").casefold(), i))
        keys = [_ranked(Ticket.owner_id, by_name) if by_name else Ticket.owner_id]  # nobody last
    else:
        status = Ticket.status
        if sort == "status" and tab == DONE:
            resolved = db.execute(select(Ticket.id, Ticket.status, Ticket.status_since, Ticket.close_reason)
                                  .where(*where, Ticket.status == RESOLVED)).all()
            closed = [i for i, now in life.status_now(db, resolved).items() if now.status == CLOSED]
            status = case((Ticket.id.in_(closed), CLOSED), else_=Ticket.status)
        keys = {"number": number, "title": [func.lower(Ticket.title)],
                "status": [_ranked(status, (NEW, OPEN, WAITING, RESOLVED, CLOSED))], "priority": [priority],
                "cover": [_ranked(cover, ("covered", "to_confirm", "not_covered"))], "start": [waits]}[sort]
    if descending:
        keys = [key.desc() for key in keys]
    return [*keys, priority, longest, *number]


def _paid(db: Session, found: list) -> dict[str, str]:
    """The "Paid?" column of the rows shown. No amounts."""
    of_ticket: dict[str, list] = {}
    for offer in db.execute(select(TicketOffer.ticket_id, TicketOffer.state, TicketOffer.agreement_id,
                                   TicketOffer.client_product_id, TicketOffer.kind)
                            .where(TicketOffer.ticket_id.in_([t.id for t in found]),
                                   TicketOffer.state.in_((SENT, ACCEPTED)))):
        of_ticket.setdefault(offer.ticket_id, []).append(offer)
    jobs = contracts.jobs(db, [o.agreement_id for offers in of_ticket.values() for o in offers if o.state == ACCEPTED])
    products = paid_of.products_of(db, [t.client_product_id for t in found]
                                   + [o.client_product_id for offers in of_ticket.values() for o in offers])
    paid = {}
    for ticket in found:
        offers = [o for o in of_ticket.get(ticket.id, [])
                  if paid_of.counts(o, ticket.client_product_id, products, jobs)]
        accepted = [jobs[o.agreement_id] for o in offers if o.state == ACCEPTED]
        accepted = [job for job in accepted if not paid_of.dead(job)] or accepted
        if accepted:
            paid[ticket.id] = "paid" if all(job.money == "paid" for job in accepted) else "unpaid"
        elif offers:
            paid[ticket.id] = "price_sent"
        elif ticket.cover == "not_covered" and ticket.priority != CRITICAL and ticket.status in (NEW, OPEN, WAITING):
            paid[ticket.id] = "not_priced"
    return paid


def read_queue(db: Session, person_id: str, tab: str, typed: str = "", priority: str | None = None,
               sort: str | None = None, descending: bool = False, page: int = 1) -> Queue:
    where = [_found(db, typed)]
    if priority:
        where.append(Ticket.priority == priority)
    tabs = _in_tab(person_id)
    open_tickets = db.execute(select(Ticket.id, Ticket.number, Ticket.priority, Ticket.status_since,
                                     Ticket.first_contact_at, Ticket.authorised_at)
                              .where(*where, tabs[ALL_OPEN])).all()
    now_at = dt.datetime.now(dt.timezone.utc)
    deadlines = clocks.read(db, open_tickets, now_at)
    late = [ticket_id for ticket_id, both in deadlines.items() if clocks.overdue(both)]
    tabs[OVERDUE] = Ticket.id.in_(late)
    counted = db.execute(select(*(func.count().filter(tabs[name]).label(name) for name in TABS))
                         .select_from(Ticket).where(*where)).one()
    counts = {name: getattr(counted, name) for name in TABS}
    total = counts[tab]
    page = min(max(page, 1), max(1, -(-total // PAGE_SIZE)))  # the last page when the list got shorter

    cover = cover_result()
    # "May work start?" by proposal A: not covered waits for a price and its payment, unless it is critical.
    waits = case((or_(Ticket.held, and_(cover == "not_covered", Ticket.priority != CRITICAL,
                                        Ticket.authorised_at.is_(None))), 1), else_=0)
    in_tab = [*where, tabs[tab]]
    by_deadline = tab != DONE and sort in (None, "due")
    shown = []
    if by_deadline:
        chosen = {ALL_OPEN: None, OVERDUE: set(late)}
        ids = set(db.scalars(select(Ticket.id).where(*in_tab))) if tab not in chosen else chosen[tab]
        ordered = _by_deadline([t for t in open_tickets if ids is None or t.id in ids], deadlines, descending)
        shown = ordered[(page - 1) * PAGE_SIZE:page * PAGE_SIZE]
    statement = (
        select(Ticket.id, Ticket.number, Ticket.title, Ticket.client_id, Ticket.site_id, Ticket.client_product_id,
               Ticket.status, Ticket.close_reason, Ticket.wait_reason, Ticket.priority, Ticket.owner_id, Ticket.status_since,
               cover.label("cover"), waits.label("waits"))
        .where(*in_tab))
    if by_deadline:
        by_id = {t.id: t for t in db.execute(statement.where(Ticket.id.in_(shown)))}
        found = [by_id[i] for i in shown]
    else:
        found = db.execute(statement.order_by(*_order(db, sort, descending, tab, in_tab, cover, waits))
                           .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)).all()
        if tab == DONE:  # their clocks have stopped; read for the page only
            deadlines = clocks.read(db, db.execute(
                select(Ticket.id, Ticket.priority, Ticket.first_contact_at, Ticket.authorised_at)
                .where(Ticket.id.in_([t.id for t in found]))).all(), now_at)

    client_names = clients.client_names(db, [t.client_id for t in found])
    site_names = clients.site_names(db, [t.site_id for t in found if t.site_id])
    lines = clients.places(db, [t.client_product_id for t in found if t.client_product_id])
    owners = names_of(db, [t.owner_id for t in found])
    now = life.status_now(db, found)
    paid = _paid(db, found)
    rows = [Row(id=t.id, number=t.number, title=t.title, client_name=client_names.get(t.client_id),
                site_name=site_names.get(t.site_id),
                product_name=lines[t.client_product_id].product_name if t.client_product_id else None,
                status=now[t.id].status, wait_reason=t.wait_reason, priority=t.priority, owned=t.owner_id is not None,
                owner_name=owners.get(t.owner_id), cover=t.cover, may_start=not t.waits, paid=paid.get(t.id), since=t.status_since, due=_due(deadlines.get(t.id), now_at))
            for t in found]
    return Queue(rows, counts, total, page)
