"""Finding a client for the search box (CLI-1a).

- **By name:** every typed word is somewhere in the name, the Arabic name or the legal name, compared cleaned.
- **By phone:** the typed digits are in the client's number or in that of one of its active contacts.
- **Order:** the same name or number first, then names that start with the text, then names that hold it as typed, then
  the rest. Within each group the clients this person opened last come first, then by name.
- **Nothing typed:** the clients this person opened last.

The typed text is personal data: never log it, and never put it in an error or an address.
"""
import re
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Select, and_, case, func, literal, or_, select, union_all
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from platform_kit.names import clean_name

from app.clients.models import Client, ClientContact, RecentClient
from app.clients.search_text import EGYPT, typed_phone

LONGEST_TEXT = 255  # as long as a name can be
MOST_FOUND = 20
MOST_RECENT = 5
SAME, STARTS, HOLDS, ALL_WORDS = range(4)
NAMES = (Client.name_clean, Client.name_ar_clean, Client.legal_name_clean)
BETWEEN_WORDS = re.compile(r"[\s\-\u2010-\u2015]+")  # "Al-Noor" finds "Al Noor"


@dataclass(frozen=True)
class FoundClient:
    id: str
    name: str
    name_ar: str | None
    city: str | None
    phone: str | None
    main_contact: str | None
    archived: bool
    moved_from: str | None = None  # CON-12: a duplicate of this name was moved here


@dataclass(frozen=True)
class Found:
    total: int  # with a text: all that match, also those beyond the limit
    clients: list[FoundClient]
    exact: bool = False  # one of them has exactly the typed name or number


def _by_name(name: str, words: list[str]) -> Select:
    how_close = case((or_(*(c == name for c in NAMES)), SAME),
                     (or_(*(c.startswith(name, autoescape=True) for c in NAMES)), STARTS),
                     (or_(*(c.contains(name, autoescape=True) for c in NAMES)), HOLDS), else_=ALL_WORDS)
    return select(Client.id.label("client_id"), how_close.label("rank")).where(
        or_(*(and_(*(c.contains(word, autoescape=True) for word in words)) for c in NAMES)))


def same_phone(column, cleaned: str) -> ColumnElement[bool]:
    """The country code and the first 0 may both be missing, in the saved number or in the typed one: still the same."""
    return column.in_({cleaned, cleaned.removeprefix(EGYPT), EGYPT + cleaned})


def _by_phone(client_id, column, phones: tuple[str, ...]) -> Select:
    same = same_phone(column, phones[0])
    return select(client_id.label("client_id"), case((same, SAME), else_=HOLDS).label("rank")).where(
        or_(same, *(column.contains(digits, autoescape=True) for digits in phones)))


def matches(typed: str) -> Select | None:
    """Rows of (client_id, rank), maybe several for one client. None when nothing can match. One part per table, so that
    each can use its own index."""
    name, phones, parts = clean_name(typed), typed_phone(typed), []
    words = list(dict.fromkeys(filter(None, BETWEEN_WORDS.split(name))))
    if words:
        parts.append(_by_name(name, words))
    if phones:
        parts.append(_by_phone(Client.id, Client.phone_clean, phones))
        parts.append(_by_phone(ClientContact.client_id, ClientContact.phone_clean, phones)
                     .where(ClientContact.archived_at.is_(None)))
    if not parts:
        return None
    found = union_all(*parts).subquery()
    # A moved duplicate (CON-12) is found as the client it was moved to.
    return select(func.coalesce(Client.moved_to_id, Client.id).label("client_id"), found.c.rank,
                  case((Client.moved_to_id.is_not(None), Client.id)).label("moved_id")).join(
        Client, Client.id == found.c.client_id)


def find_clients(db: Session, person_id: str, typed: str = "", include_archived: bool = False) -> Found:
    typed = typed.replace("\0", " ").strip()  # PostgreSQL refuses the zero character
    recent = and_(RecentClient.client_id == Client.id, RecentClient.person_id == person_id)
    main = and_(ClientContact.client_id == Client.id, ClientContact.is_main, ClientContact.archived_at.is_(None))
    query = select(Client.id, Client.name, Client.name_ar, Client.city, Client.phone,
                   ClientContact.name.label("main_contact"), Client.archived_at.is_not(None).label("archived"),
                   func.count().over().label("total")).outerjoin(ClientContact, main)
    if typed:
        hits = matches(typed)
        if hits is None:
            return Found(0, [])
        rows = hits.subquery()
        # One row for each client, the best one: its rank and which duplicate matched belong together.
        best = (select(rows.c.client_id, rows.c.rank, rows.c.moved_id).distinct(rows.c.client_id)
                .order_by(rows.c.client_id, rows.c.rank, rows.c.moved_id.asc().nulls_last()).subquery())
        moved = aliased(Client)  # the duplicate that matched, to say that it was moved here
        query = (query.add_columns(best.c.rank, moved.name.label("moved_from"))
                 .join(best, best.c.client_id == Client.id).outerjoin(moved, moved.id == best.c.moved_id)
                 .outerjoin(RecentClient, recent)
                 .order_by(best.c.rank, RecentClient.opened_at.desc().nulls_last(), Client.name_clean, Client.id)
                 .limit(MOST_FOUND))
    else:
        query = query.join(RecentClient, recent).order_by(RecentClient.opened_at.desc(), Client.id).limit(MOST_RECENT)
    if not include_archived:
        query = query.where(Client.archived_at.is_(None))
    found = db.execute(query).all()
    return Found(found[0].total if typed and found else len(found),
                 [FoundClient(r.id, r.name, r.name_ar, r.city, r.phone, r.main_contact, r.archived,
                              r.moved_from if typed else None) for r in found],
                 bool(typed and found and found[0].rank == SAME))


@dataclass(frozen=True)
class ClientSummary:
    id: str
    name: str
    name_ar: str | None
    city: str | None
    main_contact: str | None
    order: str  # sorts by name


def summaries(db: Session, ids: Iterable[str]) -> dict[str, ClientSummary]:
    """Who these clients are, for a list made by another module. Archived ones are left out."""
    main = and_(ClientContact.client_id == Client.id, ClientContact.is_main, ClientContact.archived_at.is_(None))
    rows = db.execute(select(Client.id, Client.name, Client.name_ar, Client.city, ClientContact.name, Client.name_clean)
                      .outerjoin(ClientContact, main)
                      .where(Client.id.in_(set(ids)), Client.archived_at.is_(None)))
    return {row[0]: ClientSummary(*row) for row in rows}


def mark_opened(db: Session, person_id: str, client_id: str) -> bool:
    """Puts the client first in this person's "Opened last". False when there is no such client. Two at once is fine."""
    row = insert(RecentClient).from_select(
        ["person_id", "client_id", "opened_at"],
        select(literal(person_id), Client.id, func.clock_timestamp()).where(Client.id == client_id))
    row = row.on_conflict_do_update(index_elements=["person_id", "client_id"],
                                    set_={"opened_at": func.greatest(RecentClient.opened_at, row.excluded.opened_at)})
    return db.execute(row).rowcount == 1


def ids_matching(db: Session, typed: str) -> set[str]:
    """Every client the search box would find for this text, archived ones too, for lists of what hangs on clients."""
    found = matches(typed)
    return set() if found is None else set(db.scalars(select(found.subquery().c.client_id)))
