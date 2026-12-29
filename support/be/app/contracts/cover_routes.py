"""The browser API for cover. Both apps use it: the app is no limit, the person's permissions are."""
from fastapi import APIRouter, Depends, HTTPException, Request

from app.contracts import client_cover
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.client.read")

router = APIRouter(prefix="/api/contracts")


@router.get("/clients/{client_id}/cover", response_model=client_cover.ClientCover)
def read_client_cover(client_id: str, request: Request, who: SignedIn = Depends(READ)):
    """Is each product of the client covered today. The contracts, their numbers and who is billed only for a person
    who may read contracts, in either app."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        found = None if "\0" in client_id else client_cover.client_cover(
            db, client_id, with_contracts="contracts.agreement.read" in who.permissions,
            to_manage={"contracts.cover.release", "contracts.agreement.read"} <= who.permissions)
    if found is None:
        raise HTTPException(status_code=404, detail="not found")
    return found
