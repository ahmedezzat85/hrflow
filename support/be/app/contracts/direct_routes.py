"""The browser API for cover without a contract (CON-13). Every action is a manager's: `contracts.cover.release`, with a
written reason, and the rights to read clients and contracts, as the answers name both. A rule that is broken answers 422 with a fixed text the screens know; "already covered" also names the
cover in the way. A save over someone else's answers 409."""
import datetime as dt
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import direct_cover
from app.contracts.deal_routes import Clash
from app.contracts.models import Entitlement
from app.service.api import ChangedByOther, SeenVersion, Storable, changed_by_other
from app.service.sign_in import SignedIn, require_permission

MANAGE = require_permission("contracts.cover.release")
READS = [Depends(require_permission(name)) for name in ("contracts.client.read", "contracts.agreement.read")]

router = APIRouter(prefix="/api/contracts", dependencies=READS)

ID = r"^[0-9A-Za-z-]{1,36}$"


# Far enough for any cover, and clear of the ends of the calendar, where "the day before" does not exist.
Day = Annotated[dt.date, Field(ge=dt.date(2000, 1, 1), le=dt.date(2100, 12, 31))]


class Why(Storable):
    reason: str = Field(max_length=2000)


class Dates(Why):
    start_date: Day
    end_date: Day | None = None


class NewCover(Dates, SeenVersion):  # `version`: the product line's, as read
    id: uuid.UUID  # made by the browser, one for each cover it wants to set
    line_id: str = Field(pattern=ID)
    kind: Literal["cloud", "free"]


class CoverChange(Dates, SeenVersion):
    pass


class EndCover(Why, SeenVersion):
    last_day: Day


class Confirm(Why, SeenVersion):
    start_date: Day
    check_note: str = Field("", max_length=300)  # "Where did you check it?"


class Refuse(Why, SeenVersion):
    pass


class DirectCover(BaseModel):
    id: str
    version: int
    line_id: str
    kind: str
    status: str
    start_date: dt.date
    end_date: dt.date | None


class CoverRefused(BaseModel):
    detail: str
    clashes: list[Clash] = []


class DirectWaiting(BaseModel):
    id: str
    version: int
    line_id: str
    client_id: str
    client_name: str
    site_name: str  # the site that counts today
    joined_from_site_name: str | None  # the site the product was added at, when it has since been joined into that one
    product_name: str
    bought: str
    distributor_name: str | None
    added_on: dt.date
    start_date: dt.date  # the day work could start, at the site; confirming from a later day leaves a gap
    added_by: str | None  # a name, when we know it
    answer_by: dt.date
    late_working_days: int  # 0: not late


class DirectWaitingList(BaseModel):
    rows: list[DirectWaiting]


SAVES = {409: {"model": ChangedByOther}, 422: {"model": CoverRefused}}


def _save(request: Request, step, cover_id: str):
    with request.app.state.sessions() as db:
        try:
            if "\0" in cover_id:
                raise direct_cover.UnknownCover
            cover = step(db)
            db.commit()
        except (direct_cover.UnknownCover, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except clients.DayChanged:  # not committed: asking again gives today's answer
            raise HTTPException(status_code=409, detail="the day changed")
        except direct_cover.Refused as refused:
            body = CoverRefused(detail=refused.why, clashes=[Clash(**vars(clash)) for clash in refused.clashes])
            return JSONResponse(status_code=422, content=body.model_dump(mode="json"))
        except clients.RecordChanged as changed:
            db.rollback()  # gives the client's row free
            return changed_by_other(db, changed.model, changed.record_id)
        except StaleDataError:
            db.rollback()
            return changed_by_other(db, Entitlement, cover_id)
        return DirectCover(id=cover.id, version=cover.version, line_id=cover.client_product_id, kind=cover.kind,
                           status=cover.status, start_date=cover.start_date, end_date=cover.end_date)


@router.get("/waiting", response_model=DirectWaitingList)
def read_waiting(request: Request, _who: SignedIn = Depends(MANAGE)):
    """Cloud subscriptions that wait for confirmation, oldest first."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # a row is never half of a move
        return {"rows": direct_cover.waiting(db)}


@router.post("/direct-cover", response_model=DirectCover, responses=SAVES)
def set_cover(new: NewCover, request: Request, _who: SignedIn = Depends(MANAGE)):
    """Cloud or free cover on a product line. The same id again answers with the cover already set."""
    cover_id = str(new.id)
    return _save(request, lambda db: direct_cover.give(db, cover_id, new.line_id, new.version, new.kind, new.start_date,
                                                       new.end_date, new.reason), cover_id)


@router.put("/direct-cover/{cover_id}", response_model=DirectCover, responses=SAVES)
def change_cover(cover_id: str, new: CoverChange, request: Request, _who: SignedIn = Depends(MANAGE)):
    return _save(request, lambda db: direct_cover.change(db, cover_id, new.version, new.start_date, new.end_date,
                                                         new.reason), cover_id)


@router.post("/direct-cover/{cover_id}/end", response_model=DirectCover, responses=SAVES)
def end_cover(cover_id: str, new: EndCover, request: Request, _who: SignedIn = Depends(MANAGE)):
    return _save(request, lambda db: direct_cover.end_cover(db, cover_id, new.version, new.last_day, new.reason),
                 cover_id)


@router.post("/direct-cover/{cover_id}/confirm", response_model=DirectCover, responses=SAVES)
def confirm_cover(cover_id: str, new: Confirm, request: Request, _who: SignedIn = Depends(MANAGE)):
    return _save(request, lambda db: direct_cover.confirm(db, cover_id, new.version, new.start_date, new.check_note,
                                                          new.reason), cover_id)


@router.post("/direct-cover/{cover_id}/refuse", response_model=DirectCover, responses=SAVES)
def refuse_cover(cover_id: str, new: Refuse, request: Request, _who: SignedIn = Depends(MANAGE)):
    return _save(request, lambda db: direct_cover.refuse(db, cover_id, new.version, new.reason), cover_id)
