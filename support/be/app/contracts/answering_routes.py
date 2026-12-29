"""The browser API for answering what an import left waiting (CON-9b). Reading or answering it needs the right to
release cover and the rights to see contracts and clients, because it names both. An answer always has a reason. A
request answered or a client archived meanwhile answers 409; a broken rule 422. The rules are in
app/contracts/answering.py.
"""
import datetime as dt
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import answering, deals
from app.contracts.cover import DayChanged
from app.contracts.models import ManagerRequest
from app.service.api import ChangedByOther, SeenVersion, changed_by_other
from app.service.sign_in import require_permission

NEEDED = ("contracts.cover.release", "contracts.agreement.read", "contracts.client.read")

router = APIRouter(prefix="/api/requests", dependencies=[Depends(require_permission(name)) for name in NEEDED])


class Term(BaseModel):
    start_date: dt.date
    end_date: dt.date
    if_refused: str  # kept, cancelled, no_change


class Line(BaseModel):
    site_name: str
    product_name: str
    start_date: dt.date
    end_date: dt.date | None
    no_days: bool
    term: Term | None


class Waiting(BaseModel):
    id: str
    version: int
    kind: str  # grace, free
    client_id: str
    client_name: str
    agreement_id: str | None
    number: str | None
    reason: str
    by: str | None
    at: dt.datetime
    out_of_date: bool
    seen: str
    lines: list[Line]


class WaitingRequests(BaseModel):
    requests: list[Waiting]


class Answer(SeenVersion):
    seen: str = Field(pattern="^[0-9a-f]{64}$")  # of the request, as listed
    reason: str = Field(max_length=2000)


class AnswerRefused(BaseModel):
    detail: str


ANSWERS = {409: {"model": ChangedByOther}, 422: {"model": AnswerRefused}}


def _list(request: Request) -> dict:
    """In a session of its own: nothing loaded earlier, and one snapshot for all it says."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        return {"requests": [asdict(one) for one in answering.waiting(db)]}


def _answer(request: Request, request_id: str, new: Answer, accept: bool):
    if "\0" in request_id:
        raise HTTPException(status_code=404, detail="not found")
    with request.app.state.sessions() as db:
        try:
            answering.answer(db, request_id, new.version, new.seen, new.reason, accept=accept)
            db.commit()
        except (answering.UnknownRequest, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content={"detail": refused.why})
        except answering.SeenChanged:
            raise HTTPException(status_code=409, detail="the request has changed since it was listed")
        except DayChanged:
            raise HTTPException(status_code=409, detail="the day changed")
        except clients.RecordChanged as changed:
            db.rollback()  # gives the client's row free
            return changed_by_other(db, changed.model, changed.record_id)
        except StaleDataError:
            db.rollback()
            return changed_by_other(db, ManagerRequest, request_id)
    return _list(request)


@router.get("", response_model=WaitingRequests)
def read_requests(request: Request):
    return _list(request)


@router.post("/{request_id}/accept", response_model=WaitingRequests, responses=ANSWERS)
def accept_request(request_id: str, new: Answer, request: Request):
    return _answer(request, request_id, new, True)


@router.post("/{request_id}/refuse", response_model=WaitingRequests, responses=ANSWERS)
def refuse_request(request_id: str, new: Answer, request: Request):
    return _answer(request, request_id, new, False)
