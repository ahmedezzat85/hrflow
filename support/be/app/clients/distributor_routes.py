"""The browser API of the distributors (CLI-5). Reading needs `contracts.client.read`; adding one `contracts.client.write`."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.clients import distributors, reading
from app.clients.changing import UnknownClient
from app.clients.records import RecordChanged
from app.clients.routes import CHANGED, READ, WRITE
from app.service.api import changed_by_other
from app.service.sign_in import SignedIn

router = APIRouter(prefix="/api/distributors")


class DistributorList(BaseModel):
    distributors: list[distributors.DistributorRow]


@router.get("", response_model=DistributorList)
def read_distributors(request: Request, _who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        return {"distributors": distributors.listed(db)}


@router.get("/{client_id}", response_model=distributors.BoughtThrough)
def read_bought_through(client_id: str, request: Request, _who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        try:
            if "\0" in client_id:
                raise UnknownClient
            return distributors.bought_through(db, client_id)
        except UnknownClient:
            raise HTTPException(status_code=404, detail="not found")


@router.post("/{client_id}", response_model=reading.ClientPage, responses=CHANGED)
def add_distributor(client_id: str, request: Request, _who: SignedIn = Depends(WRITE)):
    """Makes an existing company a distributor. It stays a client too. An archived one is restored first."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in client_id:
                raise UnknownClient
            distributors.mark(db, client_id)
            db.commit()
        except UnknownClient:
            raise HTTPException(status_code=404, detail="not found")
        except RecordChanged as changed:
            db.rollback()
            return changed_by_other(db, changed.model, changed.record_id)
        return reading.client_page(db, client_id)
