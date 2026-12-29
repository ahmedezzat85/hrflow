"""The browser API for SLA policies, support hours and a contract's policy (CON-7). Who sees contracts reads them; only
a person with `contracts.sla.manage` changes them, always with a reason.

A rule that is broken answers 422 with a fixed text the screens know; a save over someone else's answers 409.
The rules are in app/contracts/sla.py. Times are whole minutes of support hours.
"""
import datetime as dt
import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import sla
from app.contracts.models import Agreement, BusinessCalendar, SlaPolicy
from app.service.api import ChangedByOther, SeenVersion, Storable, changed_by_other
from app.service.sign_in import require_permission

READ = require_permission("contracts.agreement.read")
MANAGE = require_permission("contracts.sla.manage")

router = APIRouter(prefix="/api", dependencies=[Depends(READ)])

ID = r"^[0-9A-Za-z-]{1,36}$"
LONGEST = 1_000_000  # minutes; far more than any promise


class Target(BaseModel):
    first_reply_minutes: int = Field(gt=0, le=LONGEST)
    solution_minutes: int = Field(gt=0, le=LONGEST)


class Targets(BaseModel):
    critical: Target
    high: Target
    normal: Target

    def as_pairs(self) -> sla.Targets:
        return {priority: (target.first_reply_minutes, target.solution_minutes)
                for priority, target in ((name, getattr(self, name)) for name in type(self).model_fields)}


class Confirmed(BaseModel):
    by: str | None
    at: dt.datetime


class Policy(BaseModel):
    id: str
    name: str
    version: int
    is_default: bool
    confirmed: Confirmed | None
    used_by: int
    targets: Targets


class Hours(BaseModel):
    version: int
    working_days: list[int]
    day_start: dt.time
    day_end: dt.time
    time_zone: str
    confirmed: Confirmed | None


class Sla(BaseModel):
    policies: list[Policy]
    archived_names: list[str]
    hours: Hours


class ContractPolicy(BaseModel):
    version: int  # of the contract
    policy_id: str
    name: str
    archived: bool
    choices: list[Policy]  # none for a lost or cancelled contract


class Reason(Storable):
    reason: str = Field(max_length=2000)


class PolicyTyped(Reason):
    name: str = Field(max_length=60)
    targets: Targets


class NewPolicy(PolicyTyped):
    id: uuid.UUID


class PolicyChange(PolicyTyped, SeenVersion):
    pass


class Seen(Reason, SeenVersion):
    pass


def _whole_minute(value: dt.time) -> dt.time:
    if value.tzinfo is not None or value.second or value.microsecond:
        raise ValueError("a time of day in whole minutes, without an offset")
    return value


TimeOfDay = Annotated[dt.time, AfterValidator(_whole_minute)]  # in the calendar's time zone


class HoursChange(Seen):
    working_days: list[int] = Field(max_length=7)
    day_start: TimeOfDay
    day_end: TimeOfDay


class PolicyChoice(Seen):
    policy_id: str = Field(pattern=ID)
    policy_version: int = Field(ge=1, lt=2**31)  # of the chosen policy, as read


class SlaRefused(BaseModel):
    detail: str
    priority: str | None = None


ANSWERS = {409: {"model": ChangedByOther}, 422: {"model": SlaRefused}}


def _policy(policy: sla.Policy) -> dict:
    return asdict(policy) | {"targets": {priority: {"first_reply_minutes": first, "solution_minutes": solved}
                                         for priority, (first, solved) in policy.targets.items()}}


def _page(db) -> dict:
    return {"policies": [_policy(p) for p in sla.policies(db)], "archived_names": sla.archived_names(db),
            "hours": asdict(sla.hours(db))}


def _contract(db, agreement_id: str) -> dict:
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise HTTPException(status_code=404, detail="not found")
    found = sla.policies(db, keep=agreement.sla_policy_id)  # one reading for the current policy and the choices
    named = agreement.sla_policy_id
    policy = next(p for p in found if (p.id == named if named else p.is_default))
    choices = [] if agreement.status in sla.CLOSED else [_policy(p) for p in found if not p.archived]
    return {"version": agreement.version, "policy_id": policy.id, "name": policy.name, "archived": policy.archived,
            "choices": choices}


def _conflict(db, model, record_id: str) -> JSONResponse:
    also = sla.last_change(db, record_id) if model is SlaPolicy else None
    return changed_by_other(db, model, record_id, also=also)


def _save(request: Request, step, model, record_id: str | None, answer=_page):
    with request.app.state.sessions() as db:
        try:
            step(db)
            db.commit()
        except (sla.Unknown, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except sla.Refused as refused:
            return JSONResponse(status_code=422, content={"detail": refused.why, "priority": refused.priority})
        except (StaleDataError, IntegrityError, clients.RecordChanged) as error:  # Integrity: same name or id at once
            db.rollback()
            if isinstance(error, sla.PolicyChanged):
                return _conflict(db, SlaPolicy, error.policy_id)
            return _conflict(db, model, record_id or sla.hours_id(db))
        return answer(db)


@router.get("/sla", response_model=Sla)
def read_sla(request: Request):
    with request.app.state.sessions() as db:
        return _page(db)


@router.post("/sla/policies", response_model=Sla, responses=ANSWERS, dependencies=[Depends(MANAGE)])
def add_policy(new: NewPolicy, request: Request):
    """The same id again, with the same contents, saves nothing more."""
    return _save(request, lambda db: sla.add_policy(db, str(new.id), new.name, new.targets.as_pairs(), new.reason),
                 SlaPolicy, str(new.id))


@router.put("/sla/policies/{policy_id}", response_model=Sla, responses=ANSWERS, dependencies=[Depends(MANAGE)])
def change_policy(policy_id: str, new: PolicyChange, request: Request):
    return _save(request, lambda db: sla.change_policy(db, policy_id, new.version, new.name, new.targets.as_pairs(),
                                                       new.reason), SlaPolicy, policy_id)


@router.post("/sla/policies/{policy_id}/confirm", response_model=Sla, responses=ANSWERS,
             dependencies=[Depends(MANAGE)])
def confirm_policy(policy_id: str, seen: Seen, request: Request):
    return _save(request, lambda db: sla.confirm_policy(db, policy_id, seen.version, seen.reason),
                 SlaPolicy, policy_id)


@router.post("/sla/policies/{policy_id}/archive", response_model=Sla, responses=ANSWERS,
             dependencies=[Depends(MANAGE)])
def archive_policy(policy_id: str, seen: Seen, request: Request):
    return _save(request, lambda db: sla.archive_policy(db, policy_id, seen.version, seen.reason),
                 SlaPolicy, policy_id)


@router.put("/sla/hours", response_model=Sla, responses=ANSWERS, dependencies=[Depends(MANAGE)])
def change_hours(new: HoursChange, request: Request):
    return _save(request, lambda db: sla.change_hours(db, new.version, new.working_days, new.day_start, new.day_end,
                                                      new.reason), BusinessCalendar, None)


@router.post("/sla/hours/confirm", response_model=Sla, responses=ANSWERS, dependencies=[Depends(MANAGE)])
def confirm_hours(seen: Seen, request: Request):
    return _save(request, lambda db: sla.confirm_hours(db, seen.version, seen.reason), BusinessCalendar, None)


@router.get("/agreements/{agreement_id}/sla", response_model=ContractPolicy)
def read_contract_policy(agreement_id: str, request: Request):
    if "\0" in agreement_id:
        raise HTTPException(status_code=404, detail="not found")
    with request.app.state.sessions() as db:
        return _contract(db, agreement_id)


@router.put("/agreements/{agreement_id}/sla", response_model=ContractPolicy, responses=ANSWERS,
            dependencies=[Depends(MANAGE)])
def choose_contract_policy(agreement_id: str, new: PolicyChoice, request: Request):
    if "\0" in agreement_id:
        raise HTTPException(status_code=404, detail="not found")
    return _save(request, lambda db: sla.choose(db, agreement_id, new.version, new.policy_id,
                                                    new.policy_version, new.reason),
                 Agreement, agreement_id, answer=lambda db: _contract(db, agreement_id))
