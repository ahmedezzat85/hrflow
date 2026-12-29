"""The browser API for "Start the free year" (CON-11). A rule that is broken answers 422 with a fixed text the screens
know; a product line changed since it was read, or midnight passing at the site while saving, answers 409."""
import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.clients import api as clients
from app.contracts import free_year_start
from app.service.api import ChangedByOther, SeenVersion, changed_by_other
from app.service.sign_in import SignedIn, require_permission

WRITE = require_permission("contracts.agreement.write")

router = APIRouter(prefix="/api/contracts")

ID = r"^[0-9A-Za-z-]{1,36}$"
# Far enough for any cover, and clear of the ends of the calendar.
Day = Annotated[dt.date, Field(ge=dt.date(2000, 1, 1), le=dt.date(2100, 12, 31))]


class NewFreeYear(SeenVersion):  # `version`: the product line's, as read
    id: uuid.UUID  # made by the browser, one for each free year it wants to start
    line_id: str = Field(pattern=ID)
    installed_on: Day | None = None  # asked for when the product line has no installation date


class FreeYear(BaseModel):
    id: str
    line_id: str
    start_date: dt.date
    end_date: dt.date


class FreeYearRefused(BaseModel):
    detail: str
    installed_on: dt.date | None = None
    free_until: dt.date | None = None


@router.post("/free-year", response_model=FreeYear,
             responses={409: {"model": ChangedByOther}, 422: {"model": FreeYearRefused}})
def start_free_year(new: NewFreeYear, request: Request, who: SignedIn = Depends(WRITE)):
    """One year of cover from the installation date, without a contract. The same id again answers with the year already
    started."""
    with request.app.state.sessions() as db:
        try:
            cover = free_year_start.start(db, str(new.id), new.line_id, new.version, new.installed_on,
                                          may_save_date="contracts.client.write" in who.permissions)
            db.commit()
        except (free_year_start.UnknownLine, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except free_year_start.MayNotSaveDate:
            raise HTTPException(status_code=403, detail="no access")
        except free_year_start.DayChanged:
            raise HTTPException(status_code=409, detail="the day changed")
        except free_year_start.Refused as refused:
            body = FreeYearRefused(detail=refused.why, installed_on=refused.installed_on,
                                   free_until=refused.free_until)
            return JSONResponse(status_code=422, content=body.model_dump(mode="json"))
        except clients.RecordChanged as changed:
            db.rollback()  # gives the client's row free
            return changed_by_other(db, changed.model, changed.record_id)
        return FreeYear(id=cover.id, line_id=cover.client_product_id, start_date=cover.start_date,
                        end_date=cover.end_date)
