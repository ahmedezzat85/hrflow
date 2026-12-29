"""SLA policies, support hours and the choice of a policy on a contract (CON-7). The clocks are not here (SLA-1).

A policy has a first reply and a solution time for each priority, in minutes of support hours. Standard is used by every
contract that names no other. A change to times or hours takes the "confirmed" mark away until a manager confirms
again. A policy is never deleted, only archived; contracts that use it keep it.

Every change is a manager's decision with a written reason. A record changed since the person read it raises
StaleDataError. The caller commits.
"""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, events
from app.contracts.models import PRIORITIES, Agreement, BusinessCalendar, SlaPolicy, SlaTarget
from app.service.people import names_of

CLOSED = ("lost", "cancelled")  # such a contract keeps the policy it had

# priority -> (first reply, solution), in minutes
Targets = dict[str, tuple[int, int]]


class Refused(Exception):
    """A rule is broken; `why` is a fixed text the screens know."""

    def __init__(self, why: str, priority: str | None = None):
        super().__init__(why)
        self.why, self.priority = why, priority


class Unknown(Exception):
    """No such policy or contract."""


@dataclass(frozen=True)
class Confirmed:
    by: str | None
    at: dt.datetime


@dataclass(frozen=True)
class Policy:
    id: str
    name: str
    version: int
    is_default: bool
    confirmed: Confirmed | None
    used_by: int  # contracts that name it, lost and cancelled ones not counted
    targets: Targets


@dataclass(frozen=True)
class Hours:
    version: int
    working_days: list[int]  # ISO day numbers, Monday is 1
    day_start: dt.time
    day_end: dt.time
    time_zone: str
    confirmed: Confirmed | None


# ---- Reading ---------------------------------------------------------------------------------------------------------

def _targets(db: Session, policy_ids) -> dict[str, Targets]:
    found: dict[str, Targets] = {policy_id: {} for policy_id in policy_ids}
    for row in db.scalars(select(SlaTarget).where(SlaTarget.policy_id.in_(found))):
        found[row.policy_id][row.priority] = (row.first_reply_minutes, row.solution_minutes)
    return found


def _confirmations(db: Session, rows) -> list[Confirmed | None]:
    names = names_of(db, [row.confirmed_by for row in rows if row.confirmed_at])
    return [Confirmed(names.get(row.confirmed_by), row.confirmed_at) if row.confirmed_at else None for row in rows]


def policies(db: Session) -> list[Policy]:
    """The policies that can be chosen: the default one first, then by name."""
    rows = db.scalars(select(SlaPolicy).where(SlaPolicy.archived_at.is_(None))
                      .order_by(SlaPolicy.is_default.desc(), func.lower(SlaPolicy.name))).all()
    targets = _targets(db, [row.id for row in rows])
    used = dict(db.execute(select(Agreement.sla_policy_id, func.count())
                           .where(Agreement.sla_policy_id.is_not(None), Agreement.status.not_in(CLOSED))
                           .group_by(Agreement.sla_policy_id)).all())
    return [Policy(row.id, row.name, row.version, row.is_default, confirmed, used.get(row.id, 0), targets[row.id])
            for row, confirmed in zip(rows, _confirmations(db, rows))]


def archived_names(db: Session) -> list[str]:
    return list(db.scalars(select(SlaPolicy.name).where(SlaPolicy.archived_at.is_not(None))
                           .order_by(func.lower(SlaPolicy.name))))


def _calendar(db: Session, *, lock: bool = False) -> BusinessCalendar:
    wanted = select(BusinessCalendar)  # one row, made by the migration
    if lock:
        wanted = wanted.with_for_update().execution_options(populate_existing=True)
    return db.scalars(wanted).one()


def hours(db: Session) -> Hours:
    row = _calendar(db)
    [confirmed] = _confirmations(db, [row])
    return Hours(row.version, row.working_days, row.day_start, row.day_end, row.time_zone, confirmed)


def hours_id(db: Session) -> str:
    return _calendar(db).id


# ---- Policies --------------------------------------------------------------------------------------------------------

def _checked(db: Session, name: str, targets: Targets, policy_id: str) -> str:
    """The name as saved."""
    name = " ".join(name.split())
    if not name:
        raise Refused("name is needed")
    for priority in PRIORITIES:
        first, solved = targets[priority]
        if first > solved:
            raise Refused("first reply longer than solution", priority)
    taken = db.scalar(select(SlaPolicy.id).where(SlaPolicy.archived_at.is_(None), SlaPolicy.id != policy_id,
                                                 func.lower(SlaPolicy.name) == func.lower(name)))
    if taken:
        raise Refused("name is taken")
    return name


def _why(reason: str) -> str:
    if not reason.strip():
        raise Refused("reason is needed")
    return reason


def _facts(policy_id: str, name: str, targets: Targets) -> dict:
    return {"policy_id": policy_id, "name": name,
            "targets": {priority: list(targets[priority]) for priority in PRIORITIES}}


def _locked(db: Session, policy_id: str) -> SlaPolicy:
    row = None if "\0" in policy_id else db.scalar(select(SlaPolicy).where(SlaPolicy.id == policy_id).with_for_update()
                    .execution_options(populate_existing=True))
    if row is None:
        raise Unknown
    return row


def _seen(row, version: int) -> None:
    if row.version != version:
        raise StaleDataError("changed meanwhile")


def add_policy(db: Session, policy_id: str, name: str, targets: Targets, reason: str) -> None:
    """`policy_id` is made by the browser: the same request again saves nothing more."""
    why = _why(reason)
    saved = db.get(SlaPolicy, policy_id)
    if saved:
        if saved.name == " ".join(name.split()) and _targets(db, [policy_id])[policy_id] == targets:
            return
        raise StaleDataError("another policy has this id")
    name = _checked(db, name, targets, policy_id)
    with events.decision(db, "sla_changed", why, detail=_facts(policy_id, name, targets) | {"added": True}):
        db.add(SlaPolicy(id=policy_id, name=name))
        db.flush()
        for priority in PRIORITIES:
            first, solved = targets[priority]
            db.add(SlaTarget(policy_id=policy_id, priority=priority, first_reply_minutes=first,
                             solution_minutes=solved))


def change_policy(db: Session, policy_id: str, version: int, name: str, targets: Targets, reason: str) -> None:
    why = _why(reason)
    policy = _locked(db, policy_id)
    _seen(policy, version)
    if policy.archived_at:
        raise Refused("policy is archived")
    name = _checked(db, name, targets, policy_id)
    before = _targets(db, [policy_id])[policy_id]
    if name == policy.name and targets == before:
        return  # nothing to save, and the confirmation stays
    with events.decision(db, "sla_changed", why, detail=_facts(policy_id, name, targets)):
        policy.name = name
        if targets != before:  # a new name alone leaves the confirmed times confirmed
            policy.confirmed_at = policy.confirmed_by = None
        flag_modified(policy, "name")  # a new version also when only the times changed
        for row in db.scalars(select(SlaTarget).where(SlaTarget.policy_id == policy_id)):
            row.first_reply_minutes, row.solution_minutes = targets[row.priority]


def confirm_policy(db: Session, policy_id: str, version: int, reason: str) -> None:
    why = _why(reason)
    policy = _locked(db, policy_id)
    if policy.confirmed_at and policy.version == version + 1:
        return  # the second press
    _seen(policy, version)
    if policy.archived_at:
        raise Refused("policy is archived")
    if policy.confirmed_at:
        return
    facts = _facts(policy_id, policy.name, _targets(db, [policy_id])[policy_id])
    with events.decision(db, "sla_confirmed", why, detail=facts):
        policy.confirmed_at, policy.confirmed_by = dt.datetime.now(dt.timezone.utc), context.current_actor().person_id


def archive_policy(db: Session, policy_id: str, version: int, reason: str) -> None:
    why = _why(reason)
    policy = _locked(db, policy_id)
    if policy.archived_at:
        return
    _seen(policy, version)
    if policy.is_default:
        raise Refused("the default policy stays")
    facts = _facts(policy_id, policy.name, _targets(db, [policy_id])[policy_id])
    with events.decision(db, "sla_archived", why, detail=facts):
        policy.archived_at = dt.datetime.now(dt.timezone.utc)


# ---- Support hours ---------------------------------------------------------------------------------------------------

def _hours_facts(row: BusinessCalendar) -> dict:
    return {"working_days": row.working_days, "day_start": row.day_start, "day_end": row.day_end,
            "time_zone": row.time_zone}


def change_hours(db: Session, version: int, working_days: list[int], day_start: dt.time, day_end: dt.time,
                 reason: str) -> None:
    why = _why(reason)
    if not working_days or not set(working_days) <= set(range(1, 8)):
        raise Refused("support days are needed")
    if day_start >= day_end:
        raise Refused("hours end before they start")
    row = _calendar(db, lock=True)
    _seen(row, version)
    days = sorted(set(working_days), key=lambda day: day % 7)  # the week begins on Sunday
    if (days, day_start, day_end) == (row.working_days, row.day_start, row.day_end):
        return
    facts = {"working_days": days, "day_start": day_start, "day_end": day_end, "time_zone": row.time_zone}
    with events.decision(db, "hours_changed", why, detail=facts):
        row.working_days, row.day_start, row.day_end = days, day_start, day_end
        row.confirmed_at = row.confirmed_by = None


def confirm_hours(db: Session, version: int, reason: str) -> None:
    why = _why(reason)
    row = _calendar(db, lock=True)
    if row.confirmed_at and row.version == version + 1:
        return  # the second press
    _seen(row, version)
    if row.confirmed_at:
        return
    with events.decision(db, "hours_confirmed", why, detail=_hours_facts(row)):
        row.confirmed_at, row.confirmed_by = dt.datetime.now(dt.timezone.utc), context.current_actor().person_id


# ---- A contract's policy ---------------------------------------------------------------------------------------------

def policy_of(db: Session, agreement: Agreement) -> SlaPolicy:
    """The policy the contract uses: the one it names, else the default one."""
    wanted = SlaPolicy.id == agreement.sla_policy_id if agreement.sla_policy_id else SlaPolicy.is_default
    return db.scalars(select(SlaPolicy).where(wanted)).one()


def choose(db: Session, agreement_id: str, version: int, policy_id: str, reason: str) -> None:
    why = _why(reason)
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    if client_id is None:
        raise Unknown
    clients.lock_client(db, client_id)
    agreement = db.get(Agreement, agreement_id, populate_existing=True)
    if agreement.client_id != client_id:  # moved to another client while we waited (CON-12)
        raise StaleDataError("the contract was changed meanwhile")
    before = policy_of(db, agreement)
    if before.id == policy_id:
        return  # also the second press
    changes.touch_agreement(db, agreement_id, version)
    if agreement.status in CLOSED:
        raise Refused("contract is closed")
    policy = _locked(db, policy_id)  # an archive at the same moment waits, or is seen here
    if policy.archived_at:
        raise Refused("policy is archived")
    detail = {"number": agreement.number, "client_name": clients.client_names(db, [client_id])[client_id],
              "from_policy": before.name, "to_policy": policy.name, "policy_id": policy.id}
    with events.decision(db, "contract_policy_changed", why, detail=detail, client_id=client_id,
                         agreement_id=agreement_id):
        agreement.sla_policy_id = None if policy.is_default else policy.id
