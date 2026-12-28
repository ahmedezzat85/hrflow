"""The browser API of the clients module. Both apps use it. Reading needs `contracts.client.read`; what only serves adding
a client, and every change, needs `contracts.client.write`."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.clients import adding, changing, reading, search, similar
from app.clients.models import Client
from app.clients.records import RecordChanged, Refused
from app.service.api import ChangedByOther, changed_by_other
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.client.read")
WRITE = require_permission("contracts.client.write")

router = APIRouter(prefix="/api/clients")


class ClientSearch(BaseModel):
    text: str = Field("", max_length=search.LONGEST_TEXT)
    include_archived: bool = False


class ClientRow(BaseModel):
    id: str
    name: str
    name_ar: str | None
    city: str | None
    phone: str | None
    main_contact: str | None
    archived: bool


class ClientSearchAnswer(BaseModel):
    # With a text: all that match, while `clients` holds only the first ones.
    total: int
    clients: list[ClientRow]
    exact: bool  # one of them has exactly the typed name or number


@router.post("/search", response_model=ClientSearchAnswer)
def search_clients(wanted: ClientSearch, request: Request, who: SignedIn = Depends(READ)):
    """Clients by name, Arabic name, legal name or phone; with no text, those this person opened last. It changes
    nothing. It is a POST so that the typed name or number is in the body: addresses end up in logs and histories."""
    with request.app.state.sessions() as db:
        return search.find_clients(db, who.person_id, wanted.text, wanted.include_archived)


class NewClient(BaseModel):
    """What is typed so far; every field may be empty. As long as the columns of the client."""

    name: str = Field("", max_length=255)
    name_ar: str = Field("", max_length=255)
    legal_name: str = Field("", max_length=255)
    tax_number: str = Field("", max_length=50)
    phone: str = Field("", max_length=50)


class SimilarRow(BaseModel):
    id: str
    name: str
    city: str | None
    archived: bool


class SimilarAnswer(BaseModel):
    clients: list[SimilarRow]


@router.post("/similar", response_model=SimilarAnswer)
def similar_clients(new: NewClient, request: Request, who: SignedIn = Depends(WRITE)):
    """Clients, also archived ones, that look like the one being added; the closest first. Only a hint: it changes and
    blocks nothing. A POST for the same reason as the search."""
    with request.app.state.sessions() as db:
        return {"clients": similar.find_similar(db, **new.model_dump())}


@router.post("/{client_id}/opened", status_code=204)
def client_opened(client_id: str, request: Request, who: SignedIn = Depends(READ)) -> None:
    """The person opened this client: it comes first in their "Opened last". Apart from reading the client, because a GET
    never writes (app/request_checks.py)."""
    with request.app.state.sessions() as db:
        if "\0" in client_id or not search.mark_opened(db, who.person_id, client_id):
            raise HTTPException(status_code=404, detail="not found")
        db.commit()


@router.get("/added-last", response_model=list[reading.AddedClient])
def clients_added_last(request: Request, _who: SignedIn = Depends(READ)):
    """The clients added last, newest first, without archived ones."""
    with request.app.state.sessions() as db:
        return reading.added_last(db)


@router.get("/{client_id}", response_model=reading.ClientPage)
def read_client(client_id: str, request: Request, _who: SignedIn = Depends(READ)):
    """One client with its sites and contacts, for the client page of both apps."""
    with request.app.state.sessions() as db:
        page = None if "\0" in client_id else reading.client_page(db, client_id)
    if page is None:
        raise HTTPException(status_code=404, detail="not found")
    return page


class Storable(BaseModel):
    @field_validator("*")
    @classmethod
    def _storable(cls, value):
        if isinstance(value, str) and "\0" in value:
            raise ValueError("this character cannot be stored")
        return value


class SeenVersion(Storable):
    version: int = Field(ge=1, lt=2**31)  # as read


class ClientDetails(SeenVersion):
    """Every detail of the client, not only the changed ones. Only the name is required."""

    name: str = Field(max_length=255)
    name_ar: str = Field("", max_length=255)
    legal_name: str = Field("", max_length=255)
    tax_number: str = Field("", max_length=50)
    address: str = Field("", max_length=500)
    city: str = Field("", max_length=100)
    phone: str = Field("", max_length=50)
    note: str = Field("", max_length=2000)


CHANGED = {409: {"model": ChangedByOther}}


def _change(request: Request, client_id: str, change):
    """Makes the change and answers with the client as it is now; 409 when someone else saved it first."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in client_id:
                raise changing.UnknownClient
            change(db)
            db.commit()
        except changing.UnknownClient:
            raise HTTPException(status_code=404, detail="not found")
        except changing.NoName:
            raise HTTPException(status_code=422, detail="name is needed")
        except adding.NotAddedByYou:
            raise HTTPException(status_code=403, detail="added by someone else")
        except changing.ChangedMeanwhile:
            return changed_by_other(db, Client, client_id)
        except RecordChanged as changed:
            return changed_by_other(db, changed.model, changed.record_id)
        except Refused as refused:
            raise HTTPException(status_code=422, detail=refused.why)
        return reading.client_page(db, client_id)


@router.put("/{client_id}", response_model=reading.ClientPage, responses=CHANGED)
def save_client(client_id: str, new: ClientDetails, request: Request, _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db: changing.save_details(db, client_id, **new.model_dump()))


@router.post("/{client_id}/archive", response_model=reading.ClientPage, responses=CHANGED)
def archive_client(client_id: str, seen: SeenVersion, request: Request, _who: SignedIn = Depends(WRITE)):
    """Hides the client from the search. Nothing is deleted."""
    return _change(request, client_id, lambda db: changing.set_archived(db, client_id, seen.version, True))


@router.post("/{client_id}/restore", response_model=reading.ClientPage, responses=CHANGED)
def restore_client(client_id: str, seen: SeenVersion, request: Request, _who: SignedIn = Depends(WRITE)):
    return _change(request, client_id, lambda db: changing.set_archived(db, client_id, seen.version, False))


class AddClient(Storable):
    id: uuid.UUID  # made by the browser, one for each client it wants to add
    name: str = Field(max_length=255)
    phone: str = Field("", max_length=50)


@router.post("", response_model=reading.ClientPage)
def add_client(new: AddClient, request: Request, who: SignedIn = Depends(WRITE)):
    """Adds a client with its first site. The same id again answers with the client already added."""
    return _change(request, str(new.id),
                   lambda db: adding.add_client(db, who.person_id, str(new.id), new.name, new.phone))


class FirstContact(SeenVersion):
    """The whole of both fields, not only what changed."""

    phone: str = Field("", max_length=50)
    contact_id: uuid.UUID  # made by the browser, one for each client it adds
    contact_name: str = Field("", max_length=255)
    contact_version: int = Field(0, ge=0, lt=2**31)  # as read; 0: not saved yet


@router.put("/{client_id}/first-contact", response_model=reading.ClientPage, responses=CHANGED)
def save_first_contact(client_id: str, new: FirstContact, request: Request, who: SignedIn = Depends(WRITE)):
    """The optional phone and contact name of a client this person added."""
    fields = new.model_dump() | {"contact_id": str(new.contact_id)}
    return _change(request, client_id, lambda db: adding.save_first_contact(db, who.person_id, client_id, **fields))
