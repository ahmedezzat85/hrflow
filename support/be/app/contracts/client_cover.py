"""The cover and the contracts shown on a client's page (CON-3b). Everything is read from the rules of CON-3a; no
amounts, so Support Desk shows the same."""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import cover as rules
from app.contracts.models import PAID_JOB, Agreement, AgreementLine, Entitlement

# Only for a contract that has no place to take a time zone from. Everything else is judged on its site's today.
OFFICE_ZONE = "Africa/Cairo"
# A deal (proposed, or lost) is not a contract yet and is not listed.
LISTED = ("active", "agreed", "cancelled")
ORDER = ("active", "agreed", "ended", "cancelled")


@dataclass(frozen=True)
class LineCover:
    line_id: str
    result: str  # covered, not_covered, to_confirm
    reason_code: str
    kind: str | None
    agreement_number: str | None
    covered_until: dt.date | None
    starts_on: dt.date | None
    ended_on: dt.date | None
    refused_on: dt.date | None
    in_subscription: bool  # its support comes with the subscription: there is no free first year to start (CON-11)


@dataclass(frozen=True)
class DirectRow:
    """Cloud or free cover that can still be changed, ended or answered (CON-13)."""

    id: str
    version: int
    kind: str  # cloud, free
    status: str  # active, to_confirm
    start_date: dt.date
    end_date: dt.date | None


@dataclass(frozen=True)
class LineManage:
    line_id: str
    today: dt.date  # at the line's site
    in_subscription: bool  # its support comes with the subscription: cloud cover, not free cover, is offered
    direct: list[DirectRow]  # earliest first


@dataclass(frozen=True)
class ContractRow:
    id: str
    number: str
    start_date: dt.date | None
    end_date: dt.date | None  # of a contract ended early: its last covered day
    status: str  # active, agreed, ended, cancelled
    sites: list[str]
    never_released_on: dt.date | None  # agreed, and its dates passed while it still waited
    paid_job: bool = False  # the work of one ticket, not a contract (PAY-1)


@dataclass(frozen=True)
class ClientCover:
    day: dt.date | None  # the today of every site shown; None when they differ, or there is no line
    lines: list[LineCover]
    contracts: list[ContractRow]
    billed_to: list[str]  # who the current contracts are billed to
    of: clients.PageStamp  # the client, sites and product lines this answers for, by version
    manage: list[LineManage] | None  # only for a person who may give and end cover


def client_cover(db: Session, client_id: str, *, with_contracts: bool, to_manage: bool = False) -> ClientCover | None:
    """The caller gives one snapshot; every site's "today" is taken from one instant. None: no such client. Without `with_contracts` (the person may not read contracts) there is no contract, number
    or payer in the answer. The number of queries does not grow with the number of lines or contracts."""
    of = clients.page_stamp(db, client_id)
    if of is None:
        return None
    at = dt.datetime.now(dt.timezone.utc)
    line_ids = [line.id for line in of.lines]
    answers = rules.check_cover_many(db, line_ids, at=at)
    places = clients.cover_lines(db, line_ids)
    days = {rules.today_in(line.time_zone, at) for line in places.values()}
    lines = [LineCover(line_id, a.result, a.reason_code, a.kind, a.agreement_number if with_contracts else None,
                       a.covered_until, a.starts_on, a.ended_on, a.refused_on, places[line_id].in_subscription)
             for line_id, a in answers.items()]
    rows, billed_to = _contracts(db, client_id, at) if with_contracts else ([], [])
    return ClientCover(days.pop() if len(days) == 1 else None, lines, rows, billed_to, of,
                       _manage(db, places, at) if to_manage else None)


def _manage(db: Session, lines: dict, at: dt.datetime) -> list[LineManage]:
    """A cover counts for its line's whole family: after a site was joined, it may sit on the line left behind."""
    found = db.execute(select(Entitlement.id, Entitlement.version, Entitlement.kind, Entitlement.status,
                              Entitlement.start_date, Entitlement.end_date, Entitlement.client_product_id)
                       .where(Entitlement.client_product_id.in_({m for line in lines.values() for m in line.family}),
                              Entitlement.kind.in_(("cloud", "free")),
                              Entitlement.status.in_(("active", "to_confirm")))
                       .order_by(Entitlement.start_date, Entitlement.id)).all()
    managed = []
    for line in lines.values():
        today = rules.today_in(line.time_zone, at)
        managed.append(LineManage(line.id, today, line.in_subscription, [
            DirectRow(row.id, row.version, row.kind, row.status, row.start_date, row.end_date) for row in found
            if row.client_product_id in line.family and (row.end_date is None or row.end_date >= today)]))
    return managed


def _contracts(db: Session, client_id: str, at: dt.datetime) -> tuple[list[ContractRow], list[str]]:
    """The client's contracts and who the current ones are billed to. A contract is over when none of its own cover
    counts any more at its site's today; its header's dates alone do not say that."""
    agreements = db.execute(select(
        Agreement.id, Agreement.number, Agreement.start_date, Agreement.end_date, Agreement.end_scheduled_on,
        Agreement.status, Agreement.billed_to_id, Agreement.kind)
        .where(Agreement.client_id == client_id, Agreement.status.in_(LISTED))).all()
    booked = db.execute(
        select(AgreementLine.agreement_id, AgreementLine.client_product_id, AgreementLine.state,
               Entitlement.status, Entitlement.start_date, Entitlement.end_date, Entitlement.capped_on)
        .outerjoin(Entitlement, (Entitlement.agreement_line_id == AgreementLine.id)
                   & (Entitlement.status != "cancelled"))
        .where(AgreementLine.agreement_id.in_([a.id for a in agreements]), AgreementLine.state != "removed")).all()
    places = clients.cover_lines(db, {row.client_product_id for row in booked})
    names = clients.site_names(db, {place.counts_at for place in places.values()})
    of_agreement: dict[str, list] = {}
    for row in booked:
        of_agreement.setdefault(row.agreement_id, []).append(row)

    rows, payers = [], set()
    for agreement in agreements:
        cut = agreement.end_scheduled_on  # ended early: nothing counts after this day
        last = cut or agreement.end_date
        status, never_released_on = agreement.status, None
        own = of_agreement.get(agreement.id, [])
        if status != "cancelled":
            # (over at its site, was released, last day) of each piece of cover that counts at all
            cover = []
            for row in own:
                if row.state != "live" or row.status is None:
                    continue
                ends = min(row.end_date, row.capped_on or dt.date.max, cut or dt.date.max)
                if row.start_date <= ends:
                    over = rules.today_in(places[row.client_product_id].time_zone, at) > ends
                    cover.append((over, row.status == "active", ends))
            if cover:
                over = all(one[0] for one in cover)
            else:  # an active contract whose cover was all taken away, or one without cover rows
                over = status == "active" or (last is not None and last < rules.today_in(OFFICE_ZONE, at))
            if over and (status == "active" or any(one[1] for one in cover)):
                status = "ended"
            elif over:
                never_released_on = max((one[2] for one in cover), default=last)
            elif agreement.billed_to_id and agreement.kind != PAID_JOB:
                payers.add(agreement.billed_to_id)
        sites = {names[places[row.client_product_id].counts_at] for row in own
                 if row.state == "live" or status == "cancelled"}
        rows.append(ContractRow(agreement.id, agreement.number, agreement.start_date, last, status,
                                sorted(sites, key=str.casefold), never_released_on,
                                agreement.kind == PAID_JOB))
    # By state as on the screen, then the newest start first.
    rows.sort(key=lambda r: r.number, reverse=True)
    rows.sort(key=lambda r: r.start_date or dt.date.min, reverse=True)
    rows.sort(key=lambda r: ORDER.index(r.status))
    return rows, sorted(clients.client_names(db, payers).values(), key=str.casefold)
