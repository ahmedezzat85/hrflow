"""What the contracts module needs to know of product lines to answer "is it covered?" (CON-3a): the site that counts,
its time zone and every line that holds the same product there, also at sites joined into it (CON-12)."""
import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field

from sqlalchemy import Date, cast, null, or_, select
from sqlalchemy.orm import Session

from app.clients.models import Client, ClientProduct, ClientSite, ProductSetting


@dataclass(frozen=True)
class SiteStamp:
    id: str
    version: int


@dataclass(frozen=True)
class LineStamp:
    id: str
    version: int
    site_id: str
    product_id: str


@dataclass(frozen=True)
class PageStamp:
    client_version: int
    sites: list[SiteStamp]  # not archived, as the page shows them
    lines: list[LineStamp]  # not archived


@dataclass(frozen=True)
class CoverLine:
    id: str
    client_id: str
    site_id: str  # its own
    counts_at: str  # its own, or the site it was joined into
    product_id: str
    time_zone: str  # of `counts_at`
    family: tuple[str, ...]  # every line, archived too, of this product at `counts_at` and at sites joined into it
    installed_on: dt.date | None
    in_subscription: bool  # support is included in the subscription, so there is no free first year
    joined_from: dt.date | None = None  # the day of the last join into `counts_at`; None: its site was not joined
    # For each line of the family: its site and those it was joined into, each with the day from which.
    paths: Mapping[str, Mapping[str, dt.date]] = field(default_factory=dict, compare=False)

    def shared_from(self, one: str, other: str) -> dt.date:
        """The first day two lines of the family are at one place. `date.min`: they always were."""
        first, second = self.paths[one], self.paths[other]
        return min(max(first[site], second[site]) for site in first.keys() & second.keys())


def lines_in_use(db: Session, client_id: str) -> list[str]:
    """The ids of the client's product lines, without archived ones."""
    return list(db.scalars(select(ClientProduct.id).where(ClientProduct.client_id == client_id,
                                                          ClientProduct.archived_at.is_(None))))


def line_ids_counting_at(db: Session, site_ids) -> dict[str, str]:
    """Every product line that counts at one of these sites, archived ones too: the site's own and those of sites joined
    into it, directly or through another (CON-12). Line id to the site it counts at. Sites joined into another one hold
    nothing of their own. One query."""
    joined = select(ClientSite.id.label("at"), ClientSite.id.label("site")).where(
        ClientSite.id.in_(set(site_ids)), ClientSite.merged_into_id.is_(None)).cte(recursive=True)
    joined = joined.union_all(select(joined.c.at, ClientSite.id)
                              .join(joined, ClientSite.merged_into_id == joined.c.site))
    return dict(db.execute(select(ClientProduct.id, joined.c.at)
                           .join(joined, ClientProduct.site_id == joined.c.site)).all())


def archived_among(db: Session, line_ids) -> set[str]:
    """Which of these product lines are archived, or belong to an archived client."""
    return set(db.scalars(select(ClientProduct.id).join(Client, Client.id == ClientProduct.client_id).where(
        ClientProduct.id.in_(set(line_ids)),
        or_(ClientProduct.archived_at.is_not(None), Client.archived_at.is_not(None)))))


def gone_among(db: Session, lines: dict[str, CoverLine]) -> set[str]:
    """Which of these lines can take no more cover: archived, or of an archived client. Except a line that joining its
    site retired (CON-12: at the same moment as the site), when its product has such a line or one in use at the site it
    was joined into, and so on up to the site that counts today. A line removed before the join stays removed."""
    ids = {member for line in lines.values() for member in (line.id, *line.family)}
    found = db.execute(select(ClientProduct.id, ClientProduct.site_id, ClientProduct.product_id,
                              ClientProduct.archived_at, ClientSite.merged_into_id,
                              ClientSite.archived_at.label("site_archived_at"),
                              Client.archived_at.label("client_archived_at"))
                       .join(ClientSite, ClientSite.id == ClientProduct.site_id)
                       .join(Client, Client.id == ClientProduct.client_id).where(ClientProduct.id.in_(ids))).all()
    at: dict[tuple[str, str], list] = {}
    for row in found:
        at.setdefault((row.site_id, row.product_id), []).append(row)

    def usable(row) -> bool:
        if row.client_archived_at is not None:
            return False
        if row.archived_at is None:
            return True
        return (row.merged_into_id is not None and row.archived_at == row.site_archived_at
                and any(usable(after) for after in at.get((row.merged_into_id, row.product_id), ())))

    return {row.id for row in found if row.id in lines and not usable(row)}


def cover_lines(db: Session, line_ids) -> dict[str, CoverLine]:
    """The lines by id; an unknown id is left out. The number of queries does not grow with the number of lines."""
    lines = db.execute(select(ClientProduct.id, ClientProduct.client_id, ClientProduct.site_id,
                              ClientProduct.product_id, ClientProduct.installed_on,
                              ProductSetting.included_in_subscription)
                       .outerjoin(ProductSetting, ProductSetting.product_id == ClientProduct.product_id)
                       .where(ClientProduct.id.in_(set(line_ids)))).all()

    # Follow "joined into" forward to the site that counts today.
    start = select(ClientSite.id.label("site"), ClientSite.id.label("at"), ClientSite.merged_into_id.label("next"),
                   ClientSite.merged_from.label("hop"), cast(null(), Date).label("since")
                   ).where(ClientSite.id.in_({row.site_id for row in lines})).cte(recursive=True)
    start = start.union_all(select(start.c.site, ClientSite.id, ClientSite.merged_into_id, ClientSite.merged_from,
                                   start.c.hop).join(start, ClientSite.id == start.c.next))
    ends = db.execute(select(start.c.site, start.c.at, start.c.since).where(start.c.next.is_(None))).all()
    counts_at = {row.site: row.at for row in ends}
    joined_from = {row.site: row.since for row in ends}

    # And back: every site joined into one of those, directly or through another.
    joined = select(ClientSite.id.label("at"), ClientSite.id.label("site")).where(
        ClientSite.id.in_(set(counts_at.values()))).cte(recursive=True)
    joined = joined.union_all(select(joined.c.at, ClientSite.id)
                              .join(joined, ClientSite.merged_into_id == joined.c.site))
    sites = db.execute(select(joined.c.at, joined.c.site)).all()
    at_of = {site: at for at, site in sites}
    zones = dict(db.execute(select(ClientSite.id, ClientSite.time_zone)
                            .where(ClientSite.id.in_(set(counts_at.values())))).all())

    # Everything is looked up by key: a client may have thousands of sites, so no list is gone through per line.
    wanted = {(counts_at[row.site_id], row.product_id) for row in lines}
    ats, products = {at for at, _ in wanted}, {product_id for _, product_id in wanted}
    parents = {row.id: (row.merged_into_id, row.merged_from) for row in db.execute(
        select(ClientSite.id, ClientSite.merged_into_id, ClientSite.merged_from)
        .where(ClientSite.id.in_(list(at_of)), ClientSite.merged_into_id.is_not(None)))}

    def path(site: str) -> dict[str, dt.date]:
        found, day = {site: dt.date.min}, dt.date.min
        while site in parents:
            site, since = parents[site]
            day = found[site] = max(day, since)
        return found

    families: dict[tuple[str, str], list[str]] = {}
    paths: dict[tuple[str, str], dict] = {}
    for line_id, site_id, product_id in db.execute(
            select(ClientProduct.id, ClientProduct.site_id, ClientProduct.product_id)
            .where(ClientProduct.site_id.in_([site for at, site in sites if at in ats]),
                   ClientProduct.product_id.in_(products))):
        if (at_of[site_id], product_id) in wanted:
            families.setdefault((at_of[site_id], product_id), []).append(line_id)
            paths.setdefault((at_of[site_id], product_id), {})[line_id] = path(site_id)
    family = {key: tuple(sorted(members)) for key, members in families.items()}  # one tuple, shared by its lines

    return {row.id: CoverLine(row.id, row.client_id, row.site_id, counts_at[row.site_id], row.product_id,
                              zones[counts_at[row.site_id]], family[counts_at[row.site_id], row.product_id],
                              row.installed_on, bool(row.included_in_subscription), joined_from[row.site_id],
                              paths[counts_at[row.site_id], row.product_id])
            for row in lines}


def bought_through(db: Session, line_ids) -> dict[str, tuple[str, str | None]]:
    """How each line was bought: the stored code, and the distributor's name when it was through one."""
    found = db.execute(select(ClientProduct.id, ClientProduct.bought, Client.name)
                       .outerjoin(Client, Client.id == ClientProduct.distributor_id)
                       .where(ClientProduct.id.in_(set(line_ids))))
    return {line_id: (bought, name) for line_id, bought, name in found}


def distributors_of(db: Session, line_ids) -> set[str]:
    """The ids of the distributors these product lines were bought through."""
    return set(db.scalars(select(ClientProduct.distributor_id).where(ClientProduct.id.in_(set(line_ids)),
                                                                     ClientProduct.distributor_id.is_not(None))))


def page_stamp(db: Session, client_id: str) -> PageStamp | None:
    """What the client page shows of the client, its sites and product lines, by version (CON-3b): an answer about that
    page says what it was made of, so that the page can tell when the two are not of one moment. None: no such client."""
    version = db.scalar(select(Client.version).where(Client.id == client_id))
    if version is None:
        return None
    sites = db.execute(select(ClientSite.id, ClientSite.version)
                       .where(ClientSite.client_id == client_id, ClientSite.archived_at.is_(None))).all()
    lines = db.execute(select(ClientProduct.id, ClientProduct.version, ClientProduct.site_id, ClientProduct.product_id)
                       .where(ClientProduct.client_id == client_id, ClientProduct.archived_at.is_(None))).all()
    return PageStamp(version, [SiteStamp(*row) for row in sites], [LineStamp(*row) for row in lines])
