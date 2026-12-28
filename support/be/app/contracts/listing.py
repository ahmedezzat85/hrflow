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
from app.contracts.models import Agreement, AgreementLine
from app.contracts.numbering import CAIRO

TABS = ("proposed", "agreed", "active", "ended", "lost", "cancelled")  # also the order of the whole list
ENDING_DAYS = 30
MOST_SHOWN = 200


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
    covered = [(a.covered_until, today) for a, today in answers if a.result == cover.COVERED]
    if covered:
        until, today = max(covered, key=lambda c: c[0] or dt.date.max)
        if until is not None and (until - today).days <= ENDING_DAYS:
            return Standing("ending", "ends_in", on=until, days=(until - today).days)
        return Standing("covered", "until" if until else "no_end", on=until)
    reasons = {a.reason_code: a for a, _ in answers}
    if cover.WAITS_RELEASE in reasons:
        return Standing("waiting", "waits_release")
    for code, note in ((cover.NOT_YET, "starts_on"), (cover.STARTS_LATER, "starts_on")):
        if code in reasons:
            return Standing("waiting", note, on=reasons[code].starts_on)
    ended = [a.ended_on for a, _ in answers if a.ended_on]
    if ended:
        return Standing("none", "ended", on=max(ended))
    return Standing("none", "none")


def _matches(number: str, client_id: str, typed: str, found: set[str]) -> bool:
    return client_id in found or re.sub(r"\s", "", typed).casefold() in number.casefold()


def listed(db: Session, tab: str | None = None, typed: str = "") -> Listed:
    """Every contract is judged, because the counts of the tabs need it; the number of queries does not grow."""
    agreements = db.scalars(select(Agreement)).all()
    lines: dict[str, list[AgreementLine]] = {}
    for line in db.scalars(select(AgreementLine).where(AgreementLine.state.in_(("live", "void")))):
        lines.setdefault(line.agreement_id, []).append(line)
    for agreement in agreements:
        # A lost or cancelled contract shows what it was about: its lines are set aside, not removed.
        wanted = ("live", "void") if agreement.status in ("lost", "cancelled") else ("live",)
        lines[agreement.id] = [line for line in lines.get(agreement.id, ()) if line.state in wanted]
    product_lines = {line.client_product_id for found in lines.values() for line in found}
    places = clients.places(db, product_lines)
    joined = clients.cover_lines(db, product_lines)
    found_cover: dict[tuple[str, str], list[cover.Cover]] = {}
    for one in cover.covers(db, {member for line in joined.values() for member in line.family}):
        if one.agreement_id:
            found_cover.setdefault((one.agreement_id, one.row.client_product_id), []).append(one)

    judged = []
    for agreement in agreements:
        answers = []
        if agreement.status in ("agreed", "active"):
            for line in lines[agreement.id]:
                at = joined[line.client_product_id]
                today = cover.today_in(at.time_zone)
                own = [one for member in at.family for one in found_cover.get((agreement.id, member), ())]
                answers.append((cover.judge(at, own, today, "problem", {}), today))
        standing = _standing(agreement, bool(lines[agreement.id]), answers)
        status = "ended" if agreement.status == "active" and standing.note == "ended" else agreement.status
        judged.append((agreement, status, standing))

    counts = {name: sum(1 for _, status, _ in judged if status == name) for name in TABS}
    shown = [row for row in judged if tab is None or row[1] == tab]
    if typed.strip():
        matching = clients.ids_matching(db, typed)
        shown = [row for row in shown if _matches(row[0].number, row[0].client_id, typed, matching)]
    shown.sort(key=lambda row: row[0].number, reverse=True)
    shown.sort(key=lambda row: TABS.index(row[1]))
    names = clients.client_names(db, [agreement.client_id for agreement, _, _ in shown[:MOST_SHOWN]])

    rows = []
    for agreement, status, standing in shown[:MOST_SHOWN]:
        own = [places[line.client_product_id] for line in lines[agreement.id]]
        ends = [line.end_date for line in lines[agreement.id] if line.end_date] + [agreement.end_date]
        rows.append(Row(
            agreement.id, agreement.number, status, agreement.client_id, names[agreement.client_id],
            tuple(sorted({place.site_name for place in own})), tuple(sorted({place.product_name for place in own})),
            standing, max(filter(None, ends), default=None), agreement.total, agreement.currency))
    return Listed(counts, len(shown), rows)
