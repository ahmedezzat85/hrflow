"""The browser API for the sites, contacts (CLI-2) and product lines (CLI-6) of a client. Every answer is the whole client page as it is now."""
import datetime as dt
import uuid
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.clients import contacts, product_lines, reading, sites
from app.clients.changing import UnknownClient
from app.clients.guard import DayChanged
from app.clients.records import RecordChanged, Refused
from app.clients.routes import CHANGED, WRITE, SeenVersion, Storable
from app.service.api import changed_by_other
from app.service.sign_in import SignedIn

router = APIRouter(prefix="/api")


class TimeZone(BaseModel):
    id: str
    offset_minutes: int  # from UTC, today: summer time changes it


@router.get("/time-zones", response_model=list[TimeZone])
def read_time_zones(_who: SignedIn = Depends(WRITE)):
    """The time zones a site can have."""
    now = dt.datetime.now(dt.timezone.utc)
    return [TimeZone(id=zone, offset_minutes=int(now.astimezone(ZoneInfo(zone)).utcoffset().total_seconds() // 60))
            for zone in sites.time_zones()]


class SiteFields(Storable):
    name: str = Field(max_length=255)
    city: str = Field("", max_length=100)
    address: str = Field("", max_length=500)
    time_zone: str = Field(max_length=64)
    note: str = Field("", max_length=2000)


class NewSite(SiteFields):
    id: uuid.UUID  # made by the browser, one for each site it wants to add


class SiteChange(SiteFields, SeenVersion):
    """Every field, not only the changed ones."""


class ContactFields(Storable):
    name: str = Field(max_length=255)
    phone: str = Field(max_length=50)
    job_title: str = Field("", max_length=255)
    email: str = Field("", max_length=255)
    site_id: str = Field("", max_length=36)  # empty: for all sites


class NewContact(ContactFields):
    id: uuid.UUID  # made by the browser, one for each contact it wants to add


class MainSeen(SeenVersion):
    main_seen: str | None = Field(None, pattern=r"^[0-9A-Za-z-]{1,36}$")  # the main contact on the person's screen


class ContactChange(ContactFields, MainSeen):
    """Every field, not only the changed ones."""

    make_main: bool = False


def _change(request: Request, client_id: str, change, *record_id: str):
    with request.app.state.sessions() as db:
        try:
            if any("\0" in value for value in (client_id, *record_id)):
                raise UnknownClient
            change(db, client_id, *record_id)
            db.commit()
        except UnknownClient:
            raise HTTPException(status_code=404, detail="not found")
        except Refused as refused:
            raise HTTPException(status_code=422, detail=refused.why)
        except DayChanged:  # not committed: asking again gives today's answer
            raise HTTPException(status_code=409, detail="the day changed")
        except RecordChanged as changed:
            db.rollback()  # gives the client's row free
            return changed_by_other(db, changed.model, changed.record_id)
        return reading.client_page(db, client_id)


SITES, CONTACTS = "/clients/{client_id}/sites", "/clients/{client_id}/contacts"


@router.post(SITES, response_model=reading.ClientPage, responses=CHANGED)
def add_site(client_id: str, new: NewSite, request: Request, _who: SignedIn = Depends(WRITE)):
    """The same id again answers with the site already added."""
    typed = new.model_dump(exclude={"id"})
    return _change(request, client_id, lambda db, *ids: sites.add_site(db, *ids, **typed), str(new.id))


@router.put(SITES + "/{site_id}", response_model=reading.ClientPage, responses=CHANGED)
def save_site(client_id: str, site_id: str, new: SiteChange, request: Request, _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db, *ids: sites.save_site(db, *ids, **new.model_dump()), site_id)


@router.post(SITES + "/{site_id}/archive", response_model=reading.ClientPage, responses=CHANGED)
def archive_site(client_id: str, site_id: str, seen: SeenVersion, request: Request, _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db, *ids: sites.archive_site(db, *ids, seen.version), site_id)


@router.post(CONTACTS, response_model=reading.ClientPage, responses=CHANGED)
def add_contact(client_id: str, new: NewContact, request: Request, _who: SignedIn = Depends(WRITE)):
    """The same id again answers with the contact already added."""
    typed = new.model_dump(exclude={"id"})
    return _change(request, client_id, lambda db, *ids: contacts.add_contact(db, *ids, **typed), str(new.id))


@router.put(CONTACTS + "/{contact_id}", response_model=reading.ClientPage, responses=CHANGED)
def save_contact(client_id: str, contact_id: str, new: ContactChange, request: Request,
                 _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db, *ids: contacts.save_contact(db, *ids, **new.model_dump()), contact_id)


@router.post(CONTACTS + "/{contact_id}/main", response_model=reading.ClientPage, responses=CHANGED)
def choose_main_contact(client_id: str, contact_id: str, seen: MainSeen, request: Request,
                        _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db, *ids: contacts.choose_main(db, *ids, **seen.model_dump()), contact_id)


@router.post(CONTACTS + "/{contact_id}/archive", response_model=reading.ClientPage, responses=CHANGED)
def archive_contact(client_id: str, contact_id: str, seen: SeenVersion, request: Request,
                    _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db, *ids: contacts.archive_contact(db, *ids, seen.version), contact_id)


class LineFields(Storable):
    site_id: str = Field(max_length=36)
    product_id: str = Field(max_length=36)
    bought: Literal["not_set", "direct", "distributor"]
    distributor_id: str = Field("", max_length=36)  # only with "distributor"
    installed_on: dt.date | None = None


class NewLine(LineFields):
    id: uuid.UUID  # made by the browser, one for each line it wants to add


class LineChange(LineFields, SeenVersion):
    """Every field, not only the changed ones."""


LINES = "/clients/{client_id}/products"


@router.post(LINES, response_model=reading.ClientPage, responses=CHANGED)
def add_product_line(client_id: str, new: NewLine, request: Request, _who: SignedIn = Depends(WRITE)):
    """The same id again answers with the line already added."""
    typed = new.model_dump(exclude={"id"})
    return _change(request, client_id, lambda db, *ids: product_lines.add_line(db, *ids, **typed), str(new.id))


@router.put(LINES + "/{line_id}", response_model=reading.ClientPage, responses=CHANGED)
def save_product_line(client_id: str, line_id: str, new: LineChange, request: Request,
                      _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db, *ids: product_lines.save_line(db, *ids, **new.model_dump()), line_id)


@router.post(LINES + "/{line_id}/archive", response_model=reading.ClientPage, responses=CHANGED)
def archive_product_line(client_id: str, line_id: str, seen: SeenVersion, request: Request,
                         _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db, *ids: product_lines.archive_line(db, *ids, seen.version), line_id)
