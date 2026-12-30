"""The records of a duplicate client go to the right one (CON-12). The rules about cover are in app/contracts/moving.py;
this changes only the clients module's tables, and nothing is deleted.

- A site is kept (it changes client) or joined: "it is the same place as ..." one of the right client's sites. A joined
  site is archived, points to that site and keeps its product lines and their history.
- Each product in use at a joined site gets or keeps one line in use at the other site. No line is moved between sites.
- Where the two disagree, the right client's value stays; an empty one is filled from the duplicate. Details of the
  duplicate itself (address, tax number, ...) are not copied.
"""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.clients.changing import UnknownClient
from app.clients.guard import Refused, tell
from app.clients.models import (DIRECT, NOT_SET, THROUGH_DISTRIBUTOR, Client, ClientContact, ClientProduct, ClientSite)
from app.clients.records import RecordChanged


@dataclass(frozen=True)
class Seen:
    """One record as a preview showed it."""

    kind: str
    id: str
    version: int


@dataclass(frozen=True)
class MoveSite:
    id: str
    name: str
    name_key: str  # as names are compared
    time_zone: str
    products: int  # in use there


@dataclass(frozen=True)
class MoveClient:
    id: str
    name: str
    city: str | None
    sites: tuple[MoveSite, ...]  # those in use
    contacts: int
    line_ids: tuple[str, ...]  # every line, archived too
    lines_in_use: int
    archived: bool
    moved_to_id: str | None


MODELS = {"client": Client, "site": ClientSite, "contact": ClientContact, "line": ClientProduct}


def move_client(db: Session, client_id: str) -> MoveClient:
    client = db.get(Client, client_id, populate_existing=True)
    if client is None:
        raise UnknownClient
    sites = db.scalars(select(ClientSite).where(ClientSite.client_id == client_id, ClientSite.archived_at.is_(None))
                       .order_by(ClientSite.name_clean, ClientSite.id)).all()
    lines = db.execute(select(ClientProduct.id, ClientProduct.site_id, ClientProduct.archived_at)
                       .where(ClientProduct.client_id == client_id)).all()
    used = [row for row in lines if row.archived_at is None]
    contacts = db.scalars(select(ClientContact.id).where(ClientContact.client_id == client_id,
                                                         ClientContact.archived_at.is_(None))).all()
    return MoveClient(
        client.id, client.name, client.city,
        tuple(MoveSite(s.id, s.name, s.name_clean, s.time_zone, sum(row.site_id == s.id for row in used))
              for s in sites),
        len(contacts), tuple(row.id for row in lines), len(used), client.archived_at is not None, client.moved_to_id)


def lines_bought_through(db: Session, distributor_id: str) -> list[tuple[str, str]]:
    """(line id, client id) of every line, archived too, that names this client as distributor."""
    return [tuple(row) for row in db.execute(select(ClientProduct.id, ClientProduct.client_id)
                                             .where(ClientProduct.distributor_id == distributor_id))]


def lock_for_move(db: Session, duplicate_id: str, client_ids: set[str]) -> None:
    """Every client a move changes, in id order as all writers take them. The duplicate is held more strongly: nothing
    may start to name it while it moves."""
    for client_id in sorted(client_ids | {duplicate_id}):
        found = db.scalar(select(Client).where(Client.id == client_id)
                          .with_for_update(key_share=client_id != duplicate_id)
                          .execution_options(populate_existing=True))
        if found is None:
            raise UnknownClient


def seen_records(db: Session, duplicate_id: str, right_id: str) -> list[Seen]:
    """What a move reads or changes here, with its version."""
    both = (duplicate_id, right_id)
    wanted = {"client": Client.id.in_(both), "site": ClientSite.client_id.in_(both),
              "contact": ClientContact.client_id.in_(both),
              "line": or_(ClientProduct.client_id.in_(both), ClientProduct.distributor_id == duplicate_id)}
    return [Seen(kind, record_id, version) for kind, where in wanted.items()
            for record_id, version in db.execute(select(MODELS[kind].id, MODELS[kind].version).where(where))]


def _join_lines(db: Session, duplicate_site: str, target: ClientSite, now: dt.datetime) -> None:
    """One line in use at `target` for every product in use at the joined site. A product the site lacked is carried
    over, not sold: nothing asks for a confirmation."""
    there = {line.product_id: line for line in db.scalars(select(ClientProduct).where(
        ClientProduct.site_id == target.id, ClientProduct.archived_at.is_(None)))}
    for old in db.scalars(select(ClientProduct).where(ClientProduct.site_id == duplicate_site,
                                                      ClientProduct.archived_at.is_(None))
                          .order_by(ClientProduct.id)):
        kept = there.get(old.product_id)
        if kept is None:
            db.add(ClientProduct(client_id=target.client_id, site_id=target.id, product_id=old.product_id,
                                 bought=old.bought, distributor_id=old.distributor_id,
                                 installed_on=old.installed_on))
        else:
            if kept.bought == NOT_SET:
                kept.bought, kept.distributor_id = old.bought, old.distributor_id
            kept.installed_on = kept.installed_on or old.installed_on
        old.archived_at = now
        db.flush()


def move_records(db: Session, duplicate_id: str, right_id: str, joins: dict[str, tuple[str, dt.date]]) -> None:
    """Moves everything of the duplicate and archives it. `joins`: a site of the duplicate to (the right client's site
    it is the same as, the day from which). The caller holds the locks (lock_for_move) and commits."""
    duplicate, right = db.get(Client, duplicate_id), db.get(Client, right_id)
    if duplicate.archived_at is not None:
        raise RecordChanged(duplicate)
    if right.archived_at is not None:
        raise RecordChanged(right)
    sites = {s.id: s for s in db.scalars(select(ClientSite).where(ClientSite.client_id.in_((duplicate_id, right_id))))}

    def in_use(site_id: str, client_id: str) -> bool:
        site = sites.get(site_id)
        return site is not None and site.client_id == client_id and site.archived_at is None

    if not all(in_use(old, duplicate_id) and in_use(new, right_id) for old, (new, _) in joins.items()):
        raise Refused("unknown site")
    taken = {s.name_clean for s in sites.values() if s.client_id == right_id and s.archived_at is None}
    if any(s.client_id == duplicate_id and s.archived_at is None and s.id not in joins and s.name_clean in taken
           for s in sites.values()):
        raise Refused("site name is taken")

    # A site's lines and contacts name the site and its client together: checked at the commit, when all have moved.
    db.execute(text("SET CONSTRAINTS clients.fk_client_contact_site_of_client, "
                    "clients.fk_client_product_site_of_client DEFERRED"))
    now = dt.datetime.now(dt.timezone.utc)
    has_main = db.scalar(select(ClientContact.id).where(
        ClientContact.client_id == right_id, ClientContact.is_main, ClientContact.archived_at.is_(None))) is not None
    for site in [s for s in sites.values() if s.client_id == duplicate_id]:
        site.client_id = right_id
        if site.id in joins:
            site.merged_into_id, site.merged_from = joins[site.id]
            site.archived_at = now
    for contact in db.scalars(select(ClientContact).where(ClientContact.client_id == duplicate_id)):
        contact.client_id = right_id
        if contact.site_id in joins and contact.archived_at is None:
            contact.site_id = joins[contact.site_id][0]
        if has_main and contact.is_main and contact.archived_at is None:
            contact.is_main = False

    # Nobody buys through themselves: such a line becomes direct.
    named = False
    for line in db.scalars(select(ClientProduct).where(or_(ClientProduct.client_id.in_((duplicate_id, right_id)),
                                                           ClientProduct.distributor_id == duplicate_id))):
        owner = right_id if line.client_id == duplicate_id else line.client_id
        seller = right_id if line.distributor_id == duplicate_id else line.distributor_id
        line.client_id = owner
        if seller == owner:
            line.bought, line.distributor_id = DIRECT, None
        else:
            line.distributor_id = seller
            named = named or (seller == right_id and line.bought == THROUGH_DISTRIBUTOR)
    db.flush()
    for old, (new, _) in sorted(joins.items()):
        _join_lines(db, old, sites[new], now)

    right.added_as_distributor = right.added_as_distributor or named or duplicate.added_as_distributor
    # Whoever was moved into the duplicate before now leads straight to the right one.
    for earlier in db.scalars(select(Client).where(Client.moved_to_id == duplicate_id)):
        earlier.moved_to_id = right_id
    duplicate.archived_at, duplicate.moved_to_id = now, right_id
    db.flush()
    tell("client_moved", db, duplicate_id, right_id)  # what other modules hold of the duplicate
