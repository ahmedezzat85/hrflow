"""The list of contracts and deals (CON-1c): one row each, with what the cover rules say about it today.

The tabs follow the status, plus "ended": an active contract none of whose cover counts any more. That is never stored.
Whether a line is covered is decided in cover.py, from this contract's own cover only.
"""
import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import cover, payments
from app.contracts.models import PAID_JOB, Agreement, AgreementLine, Entitlement
from app.contracts.numbering import CAIRO

TABS = ("proposed", "agreed", "active", "ended", "lost", "cancelled", "paid_jobs")  # also the order of the whole list
# The work of one ticket's accepted price (PAY-1) has its own tab, whatever its status, and no other number counts it.
PAID_JOBS = "paid_jobs"
ENDING_DAYS = 30
MOST_SHOWN = 200
SHOWS = ("covered", "not_covered", "ending")  # the dashboard's three numbers, and the lists they open (CON-8)


@dataclass(frozen=True)
class Standing:
    """The cover column. `note` is a code the screens know; `on` and `days` go into its sentence."""

    state: str  # covered, ending, waiting, none
    note: str
    on: dt.date | None = None
    days: int | None = None


@dataclass(frozen=True)
class Row:
    id: str
    number: str
    status: str  # one of TABS
    client_id: str
    client_name: str
    sites: tuple[str, ...]
    products: tuple[str, ...]
    cover: Standing
    end_date: dt.date | None
    total: Decimal | None
    currency: str
    money: payments.Money | None  # None: nothing is known of an invoice (BIL-3b)


@dataclass(frozen=True)
class Listed:
    counts: dict[str, int]  # of all contracts, whatever is searched
    total: int  # rows that match, also those beyond MOST_SHOWN
    rows: list[Row]


Said = tuple[cover.CoverAnswer, dt.date]  # what the rules say today, and that day at the site
Days = tuple[dt.date, dt.date]  # the first and last day some cover has really counted


@dataclass(frozen=True)
class Judged:
    """One contract, as the cover rules see it today."""

    places: list[Said]  # one for each product at a site that counts, from all the contract's cover there
    ran: list[Days]
    lines: dict[str, tuple[Said, list[Days]]]  # by line id, from that line's own cover only


def standing(agreement: Agreement, has_lines: bool, answers: list[Said], ran: list[Days] | None = None) -> Standing:
    """`ran`: the days any of this cover has counted; "never released" is only for none at all."""
    if agreement.status == "proposed":
        return Standing("none", "not_agreed" if has_lines else "no_products")
    if agreement.status == "lost":
        return Standing("none", "lost")
    if agreement.status == "cancelled":
        return Standing("none", "cancelled", on=agreement.closed_at.astimezone(CAIRO).date())
    # Nothing here may depend on the order of the lines, which the database does not promise.
    covered = [(a.covered_until, today) for a, today in answers if a.result == cover.COVERED]
    if covered:
        # The latest end; where two sites share it, the site whose day is furthest on, so the fewest days left.
        until, today = max(covered, key=lambda c: (c[0] or dt.date.max, c[1]))
        if until is not None and (until - today).days <= ENDING_DAYS:
            return Standing("ending", "ends_in", on=until, days=(until - today).days)
        return Standing("covered", "until" if until else "no_end", on=until)
    reasons = {a.reason_code for a, _ in answers}
    if cover.WAITS_RELEASE in reasons:
        return Standing("waiting", "waits_release")
    starts = [a.starts_on for a, _ in answers if a.reason_code in (cover.NOT_YET, cover.STARTS_LATER)]
    if starts:
        return Standing("waiting", "starts_on", on=min(starts))
    if ran:  # it has covered: a later period that was never released does not undo that
        return Standing("none", "ended", on=max(last for _, last in ran))
    ended = [a.ended_on for a, _ in answers if a.ended_on]
    if ended:
        return Standing("none", "never_started", on=max(ended))
    return Standing("none", "none")


def lines_shown(db: Session, agreements: list[Agreement]) -> dict[str, list[AgreementLine]]:
    """The lines of these contracts. A lost or cancelled one shows what it was about: its lines are set aside."""
    status = {agreement.id: agreement.status for agreement in agreements}
    lines: dict[str, list[AgreementLine]] = {agreement_id: [] for agreement_id in status}
    for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id.in_(status),
                                                       AgreementLine.state.in_(("live", "void")))):
        if line.state == "live" or status[line.agreement_id] in ("lost", "cancelled"):
            lines[line.agreement_id].append(line)
    return lines


def judged(db: Session, lines: dict[str, list[AgreementLine]],
           agreements: list[Agreement], each_line: bool = False,
           at: dt.datetime | None = None) -> dict[str, Judged]:
    """What the rules say of each of these contracts today, by its id. `lines`: the ones shown.

    For the contract as a whole, lines of one product at one site that counts (also at joined sites) are one place.
    With `each_line` (the contract's page), each line also gets its own answer, so that one period never shows
    another's cover. The days covered are of all
    the contract's cover, also that of lines since set aside.
    """
    ids = [agreement.id for agreement in agreements]
    booked = db.execute(select(AgreementLine.agreement_id, AgreementLine.client_product_id)
                        .where(AgreementLine.agreement_id.in_(ids))).all()
    joined = clients.cover_lines(db, {row.client_product_id for row in booked})
    families = {(place.counts_at, place.product_id): place.family for place in joined.values()}
    found: dict[tuple[str, str], list[cover.Cover]] = {}
    for one in cover.covers(db, {member for family in families.values() for member in family}):
        if one.agreement_id:
            found.setdefault((one.agreement_id, one.row.client_product_id), []).append(one)

    # Grouped once: there are thousands of contracts, and each may only be gone through with its own bookings.
    booked_by: dict[str, list[str]] = {}
    for row in booked:
        booked_by.setdefault(row.agreement_id, []).append(row.client_product_id)
    # Read once for each zone, so that a line and the banner never stand on two sides of midnight.
    zones = {place.time_zone for place in joined.values()}
    today_by_zone = {zone: cover.today_in(zone) if at is None else cover.today_in(zone, at) for zone in zones}

    answers = {}
    for agreement in agreements:
        here = {}  # each place this contract has cover or a line at
        for client_product_id in booked_by.get(agreement.id, ()):
            site = joined[client_product_id]
            here[site.counts_at, site.product_id] = site
        shown = {(joined[line.client_product_id].counts_at, joined[line.client_product_id].product_id)
                 for line in lines[agreement.id]}
        places, ran = [], []
        of_line: dict[str, list[cover.Cover]] = {}
        line_ran: dict[str, list[Days]] = {}
        for place, site in here.items():
            today = today_by_zone[site.time_zone]
            own = [one for member in site.family for one in found.get((agreement.id, member), ())]
            if place in shown:
                places.append((cover.judge(site, own, today, "problem", {}), today))
            for one in own:
                of_line.setdefault(one.row.agreement_line_id, []).append(one)
                if days := cover.days_covered(one, site.time_zone, today):
                    ran.append(days)
                    line_ran.setdefault(one.row.agreement_line_id, []).append(days)
        by_line = {}
        for line in lines[agreement.id] if each_line else ():
            site = joined[line.client_product_id]
            today = today_by_zone[site.time_zone]
            said = cover.judge(site, of_line.get(line.id, []), today, "problem", {})
            by_line[line.id] = ((said, today), line_ran.get(line.id, []))
        answers[agreement.id] = Judged(places, ran, by_line)
    return answers


def shown_status(agreement: Agreement, stands: Standing) -> str:
    """One of TABS: "ended" follows from the dates and is never stored."""
    ran_out = agreement.status == "active" and stands.note in ("ended", "never_started")
    return "ended" if ran_out else agreement.status


def last_day(agreement: Agreement, lines: list[AgreementLine]) -> dt.date | None:
    """The latest end: a line added later may run beyond the contract's own dates."""
    return max(filter(None, [agreement.end_date, *(line.end_date for line in lines)]), default=None)


def _matches(number: str, client_id: str, typed: str, found: set[str]) -> bool:
    return client_id in found or re.sub(r"\s", "", typed).casefold() in number.casefold()


@dataclass(frozen=True)
class _Judged:
    """Every contract with its tab. Only the active ones have been judged yet (active or ended?)."""

    agreements: list[Agreement]
    lines: dict[str, list[AgreementLine]]
    answers: dict[str, Judged]
    standings: dict[str, Standing]
    status: dict[str, str]


def _judged(db: Session, at: dt.datetime | None = None) -> _Judged:
    agreements = db.scalars(select(Agreement)).all()
    active = [a for a in agreements if a.status == "active" and a.kind != PAID_JOB]
    lines = lines_shown(db, active)
    answers = judged(db, lines, active, at=at)
    standings = {a.id: standing(a, bool(lines[a.id]), answers[a.id].places, answers[a.id].ran) for a in active}
    status = {a.id: PAID_JOBS if a.kind == PAID_JOB else a.status for a in agreements}
    status.update({a.id: shown_status(a, standings[a.id]) for a in active})
    return _Judged(agreements, lines, answers, standings, status)


def _rows(db: Session, judged_all: _Judged, shown: list[Agreement]) -> list[Row]:
    """Reads and judges only what these rows still need."""
    lines, answers, standings = judged_all.lines, judged_all.answers, judged_all.standings
    lines.update(lines_shown(db, [a for a in shown if a.id not in lines]))
    agreed = [a for a in shown if a.status == "agreed" or a.kind == PAID_JOB and a.status == "active"]
    answers.update(judged(db, lines, agreed))
    places = clients.places(db, {line.client_product_id for a in shown for line in lines[a.id]})
    names = clients.client_names(db, [a.client_id for a in shown])
    # A site joined into another goes by the name of the one it counts at now.
    counting = clients.cover_lines(db, places)
    site_names = clients.site_names(db, {one.counts_at for one in counting.values()})
    money = payments.of_contracts(db, [a.id for a in shown])

    rows = []
    for agreement in shown:
        own = [places[line.client_product_id] for line in lines[agreement.id]]
        said = answers.get(agreement.id)
        stands = standings.get(agreement.id) or standing(
            agreement, bool(lines[agreement.id]), said.places if said else [], said.ran if said else [])
        rows.append(Row(
            agreement.id, agreement.number,
            agreement.status if agreement.kind == PAID_JOB else judged_all.status[agreement.id], agreement.client_id,
            names[agreement.client_id], tuple(sorted({site_names[counting[line.client_product_id].counts_at] for line in lines[agreement.id]})),
            tuple(sorted({place.product_name for place in own})), stands, last_day(agreement, lines[agreement.id]),
            agreement.total, agreement.currency, money.get(agreement.id)))
    return rows


def listed(db: Session, tab: str | None = None, typed: str = "") -> Listed:
    """The counts need only the active contracts judged; everything else is read and judged only for the rows that are
    shown. The number of queries does not grow with the number of contracts."""
    judged_all = _judged(db)
    status = judged_all.status
    counts = {name: sum(1 for found in status.values() if found == name) for name in TABS}
    matching = [a for a in judged_all.agreements if tab is None or status[a.id] == tab]
    if typed.strip():
        ids = clients.ids_matching(db, typed)
        matching = [a for a in matching if _matches(a.number, a.client_id, typed, ids)]
    matching.sort(key=lambda a: a.number, reverse=True)
    matching.sort(key=lambda a: TABS.index(status[a.id]))
    return Listed(counts, len(matching), _rows(db, judged_all, matching[:MOST_SHOWN]))


@dataclass(frozen=True)
class DealClient:
    """A client with a contract or, without one, a proposed deal (the start of the Clients page)."""

    client_id: str
    name: str
    name_ar: str | None
    city: str | None
    main_contact: str | None
    stands: str  # "contract" or "proposed"
    number: str
    until: dt.date | None  # of a contract
    follow_up_on: dt.date | None  # of a deal


@dataclass(frozen=True)
class DealClients:
    total: int  # also those beyond MOST_SHOWN
    rows: list[DealClient]


def clients_with_deals(db: Session) -> DealClients:
    """By name. A contract is one agreed or active and not ended: of several, the one that runs longest. A client with
    none shows their proposed deal to follow up first."""
    judged_all = _judged(db)
    status = judged_all.status
    contracts = [a for a in judged_all.agreements if status[a.id] in ("agreed", "active")]
    lines = lines_shown(db, contracts)
    chosen: dict[str, tuple[Agreement, dt.date | None]] = {}
    for agreement in sorted(contracts, key=lambda a: (last_day(a, lines[a.id]) or dt.date.max, a.number)):
        chosen[agreement.client_id] = (agreement, last_day(agreement, lines[agreement.id]))
    deals = [a for a in judged_all.agreements if status[a.id] == "proposed"]
    for agreement in sorted(deals, key=lambda a: (a.follow_up_on or dt.date.max, a.number)):
        chosen.setdefault(agreement.client_id, (agreement, None))
    who = clients.summaries(db, chosen)
    rows = []
    for client in sorted(who.values(), key=lambda c: (c.order, c.id))[:MOST_SHOWN]:
        agreement, until = chosen[client.id]
        proposed = agreement.status == "proposed"
        rows.append(DealClient(client.id, client.name, client.name_ar, client.city, client.main_contact,
                              "proposed" if proposed else "contract", agreement.number, until,
                              agreement.follow_up_on if proposed else None))
    return DealClients(len(who), rows)


def _releasable(db: Session, agreements: list[Agreement], at: dt.datetime) -> set[str]:
    """Those of these contracts with waiting cover that has not ended at its site: what a release can still give. Asked
    of the cover itself, because the answer for a place can put an import's pending approval before a later period."""
    waiting = db.execute(
        select(AgreementLine.agreement_id, Entitlement.client_product_id, Entitlement.end_date)
        .join(Entitlement, Entitlement.agreement_line_id == AgreementLine.id)
        .where(AgreementLine.agreement_id.in_([a.id for a in agreements]), AgreementLine.state == "live",
               Entitlement.status == "waiting")).all()
    places = clients.cover_lines(db, {line_id for _, line_id, _ in waiting})
    return {agreement_id for agreement_id, line_id, end_date in waiting
            if end_date >= cover.today_in(places[line_id].time_zone, at)}


def _picked(db: Session, judged_all: _Judged, show: str, at: dt.datetime) -> list[Agreement]:
    """The one rule behind a dashboard number and its list."""
    if show == "not_covered":
        # Agreed and still waiting. One whose dates passed while it waited has nothing left to release.
        agreed = [a for a in judged_all.agreements if judged_all.status[a.id] == "agreed"]
        releasable = _releasable(db, agreed, at)
        judged_all.standings.update({key: Standing("waiting", "waits_release") for key in releasable})
        return [a for a in agreed if a.id in releasable]
    states = ("ending",) if show == "ending" else ("covered", "ending")
    return [a for a in judged_all.agreements
            if judged_all.status[a.id] == "active" and judged_all.standings[a.id].state in states]


def numbers(db: Session, at: dt.datetime) -> dict[str, int]:
    judged_all = _judged(db, at)
    return {show: len(_picked(db, judged_all, show, at)) for show in SHOWS}


def behind(db: Session, show: str, at: dt.datetime) -> tuple[int, list[Row]]:
    """The contracts a number counts: how many, and the first of them as the list shows them."""
    judged_all = _judged(db, at)
    found = sorted(_picked(db, judged_all, show, at), key=lambda a: a.number, reverse=True)
    if show == "ending":  # soonest first
        found.sort(key=lambda a: (judged_all.standings[a.id].on, judged_all.standings[a.id].days))
    return len(found), _rows(db, judged_all, found[:MOST_SHOWN])
