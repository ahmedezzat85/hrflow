"""The browser API of the clients module. Both apps use it; reading needs `contracts.client.read`."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.clients import search
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.client.read")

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


@router.post("/search", response_model=ClientSearchAnswer)
def search_clients(wanted: ClientSearch, request: Request, who: SignedIn = Depends(READ)):
    """Clients by name, Arabic name, legal name or phone; with no text, those this person opened last. It changes
    nothing. It is a POST so that the typed name or number is in the body: addresses end up in logs and histories."""
    with request.app.state.sessions() as db:
        return search.find_clients(db, who.person_id, wanted.text, wanted.include_archived)


@router.post("/{client_id}/opened", status_code=204)
def client_opened(client_id: str, request: Request, who: SignedIn = Depends(READ)) -> None:
    """The person opened this client: it comes first in their "Opened last". Apart from reading the client, because a GET
    never writes (app/request_checks.py)."""
    with request.app.state.sessions() as db:
        if "\0" in client_id or not search.mark_opened(db, who.person_id, client_id):
            raise HTTPException(status_code=404, detail="not found")
        db.commit()
