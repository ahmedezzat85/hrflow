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
from app.contracts import cover
from app.contracts.models import Agreement, AgreementLine, Entitlement
from app.contracts.numbering import CAIRO

TABS = ("proposed", "agreed", "active", "ended", "lost", "cancelled")  # also the order of the whole list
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


@dataclass(frozen=True)
class Listed:
    counts: dict[str, int]  # of all contracts, whatever is searched
    total: int  # rows that match, also those beyond MOST_SHOWN
    rows: list[Row]


def _standing(agreement: Agreement, has_lines: bool, answers: list[tuple[cover.CoverAnswer, dt.date]]) -> Standing:
    """`answers`: for each live line, what the rules say today, and that day at its site."""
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
    ended = [(a.ended_on, a.reason_code != cover.NEVER_STARTED) for a, _ in answers if a.ended_on]
    if ended:
        on, ran = max(ended)
        return Standing("none", "ended" if ran else "never_started", on=on)
    return Standing("none", "none")


def _lines(db: Session, agreements: list[Agreement]) -> dict[str, list[AgreementLine]]:
    """The lines of these contracts. A lost or cancelled one shows what it was about: its lines are set aside."""
    status = {agreement.id: agreement.status for agreement in agreements}
    lines: dict[str, list[AgreementLine]] = {agreement_id: [] for agreement_id in status}
    for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id.in_(status),
                                                       AgreementLine.state.in_(("live", "void")))):
        if line.state == "live" or status[line.agreement_id] in ("lost", "cancelled"):
            lines[line.agreement_id].append(line)
    return lines


def _answers(db: Session, lines: dict[str, list[AgreementLine]],
             agreements: list[Agreement],
             at: dt.datetime | None = None) -> dict[str, list[tuple[cover.CoverAnswer, dt.date]]]:
    """What the rules say today of each place (a product at the site that counts) of each of these contracts."""
    joined = clients.cover_lines(db, {line.client_product_id for a in agreements for line in lines[a.id]})
    families = {(one.counts_at, one.product_id): one.family for one in joined.values()}
    found: dict[tuple[str, str], list[cover.Cover]] = {}
    for one in cover.covers(db, {member for family in families.values() for member in family}):
        if one.agreement_id:
            found.setdefault((one.agreement_id, one.row.client_product_id), []).append(one)

    answers = {}
    for agreement in agreements:
        here = {}  # lines at joined sites are one place and get one answer
        for line in lines[agreement.id]:
            place = joined[line.client_product_id]
            here[place.counts_at, place.product_id] = place
        answers[agreement.id] = []
        for place in here.values():
            today = cover.today_in(place.time_zone) if at is None else cover.today_in(place.time_zone, at)
            own = [one for member in place.family for one in found.get((agreement.id, member), ())]
            answers[agreement.id].append((cover.judge(place, own, today, "problem", {}), today))
    return answers


def _matches(number: str, client_id: str, typed: str, found: set[str]) -> bool:
    return client_id in found or re.sub(r"\s", "", typed).casefold() in number.casefold()


@dataclass(frozen=True)
class _Judged:
    """Every contract with its tab. Only the active ones have been judged yet (active or ended?)."""

    agreements: list[Agreement]
    lines: dict[str, list[AgreementLine]]
    answers: dict[str, list[tuple[cover.CoverAnswer, dt.date]]]
    standings: dict[str, Standing]
    status: dict[str, str]


def _judged(db: Session, at: dt.datetime | None = None) -> _Judged:
    agreements = db.scalars(select(Agreement)).all()
    active = [agreement for agreement in agreements if agreement.status == "active"]
    lines = _lines(db, active)
    answers = _answers(db, lines, active, at)
    standings = {a.id: _standing(a, bool(lines[a.id]), answers[a.id]) for a in active}
    status = {a.id: a.status for a in agreements}
    status.update({key: "ended" for key, one in standings.items() if one.note in ("ended", "never_started")})
    return _Judged(agreements, lines, answers, standings, status)


def _rows(db: Session, judged: _Judged, shown: list[Agreement]) -> list[Row]:
    """Reads and judges only what these rows still need."""
    lines, answers, standings = judged.lines, judged.answers, judged.standings
    lines.update(_lines(db, [a for a in shown if a.id not in lines]))
    agreed = [a for a in shown if a.status == "agreed"]
    answers.update(_answers(db, lines, agreed))
    places = clients.places(db, {line.client_product_id for a in shown for line in lines[a.id]})
    names = clients.client_names(db, [a.client_id for a in shown])

    rows = []
    for agreement in shown:
        own = [places[line.client_product_id] for line in lines[agreement.id]]
        ends = [line.end_date for line in lines[agreement.id] if line.end_date] + [agreement.end_date]
        standing = standings.get(agreement.id) or _standing(
            agreement, bool(lines[agreement.id]), answers.get(agreement.id, []))
        rows.append(Row(
            agreement.id, agreement.number, judged.status[agreement.id], agreement.client_id,
            names[agreement.client_id], tuple(sorted({place.site_name for place in own})),
            tuple(sorted({place.product_name for place in own})), standing, max(filter(None, ends), default=None),
            agreement.total, agreement.currency))
    return rows


def listed(db: Session, tab: str | None = None, typed: str = "") -> Listed:
    """The counts need only the active contracts judged; everything else is read and judged only for the rows that are
    shown. The number of queries does not grow with the number of contracts."""
    judged = _judged(db)
    status = judged.status
    counts = {name: sum(1 for found in status.values() if found == name) for name in TABS}
    matching = [a for a in judged.agreements if tab is None or status[a.id] == tab]
    if typed.strip():
        ids = clients.ids_matching(db, typed)
        matching = [a for a in matching if _matches(a.number, a.client_id, typed, ids)]
    matching.sort(key=lambda a: a.number, reverse=True)
    matching.sort(key=lambda a: TABS.index(status[a.id]))
    return Listed(counts, len(matching), _rows(db, judged, matching[:MOST_SHOWN]))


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


def _picked(db: Session, judged: _Judged, show: str, at: dt.datetime) -> list[Agreement]:
    """The one rule behind a dashboard number and its list."""
    if show == "not_covered":
        # Agreed and still waiting. One whose dates passed while it waited has nothing left to release.
        agreed = [a for a in judged.agreements if judged.status[a.id] == "agreed"]
        releasable = _releasable(db, agreed, at)
        judged.standings.update({key: Standing("waiting", "waits_release") for key in releasable})
        return [a for a in agreed if a.id in releasable]
    states = ("ending",) if show == "ending" else ("covered", "ending")
    return [a for a in judged.agreements
            if judged.status[a.id] == "active" and judged.standings[a.id].state in states]


def numbers(db: Session, at: dt.datetime) -> dict[str, int]:
    judged = _judged(db, at)
    return {show: len(_picked(db, judged, show, at)) for show in SHOWS}


def behind(db: Session, show: str, at: dt.datetime) -> tuple[int, list[Row]]:
    """The contracts a number counts: how many, and the first of them as the list shows them."""
    judged = _judged(db, at)
    found = sorted(_picked(db, judged, show, at), key=lambda a: a.number, reverse=True)
    if show == "ending":  # soonest first
        found.sort(key=lambda a: (judged.standings[a.id].on, judged.standings[a.id].days))
    return len(found), _rows(db, judged, found[:MOST_SHOWN])
