"""The browser API for moving a duplicate client (CON-12). A manager's action: `contracts.cover.release`, with a written
reason; it needs the read right too, as it names contracts and cover. A rule that is broken answers 422 with a fixed
text the screens know; anything changed since the preview answers 409 and names who changed it."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import moving
from app.contracts.cover import DayChanged
from app.contracts.models import Agreement, Entitlement
from app.service.api import ChangedByOther, Storable, changed_by_other
from app.service.sign_in import require_permission

READ = require_permission("contracts.agreement.read")
MANAGE = require_permission("contracts.cover.release")

router = APIRouter(prefix="/api/contracts", dependencies=[Depends(READ), Depends(MANAGE)])

ID = r"^[0-9A-Za-z-]{1,36}$"
MODELS = clients.MOVE_MODELS | {"agreement": Agreement, "cover": Entitlement}


class Join(BaseModel):
    """"It is the same place as ...": a site of the duplicate and one of the right client."""

    site_id: str = Field(pattern=ID)
    same_as: str = Field(pattern=ID)


class Move(BaseModel):
    duplicate_id: str = Field(pattern=ID)
    right_id: str = Field(pattern=ID)
    joins: list[Join] = Field(default=[], max_length=2000)  # sites not named are kept as separate sites

    def sites(self) -> dict[str, str]:
        sites = {join.site_id: join.same_as for join in self.joins}
        if len(sites) != len(self.joins):
            raise moving.Refused(moving.SITE_TWICE)
        return sites


class Seen(BaseModel):
    kind: str = Field(pattern="^(client|site|contact|line|agreement|cover)$")
    id: str = Field(pattern=ID)
    version: int


class Save(Move, Storable):
    seen: list[Seen] = Field(max_length=100_000)  # from the preview, as it was
    preview_id: str = Field(pattern="^[0-9a-f]{64}$")  # of that preview: these clients, joins and `seen`
    reason: str = Field(max_length=2000)


class MoveSite(BaseModel):
    id: str
    name: str
    products: int
    same_name_as: str | None  # the right client's site of this name: these two cannot both stay


class TargetSite(BaseModel):
    id: str
    name: str


class Party(BaseModel):
    id: str
    name: str
    city: str | None
    sites: int
    contacts: int
    product_lines: int


class OverlapCover(BaseModel):
    client_name: str
    line_id: str
    agreement_id: str | None
    agreement_number: str | None
    kind: str
    start_date: dt.date
    end_date: dt.date | None


class Overlap(BaseModel):
    site_name: str
    product_name: str
    covers: list[OverlapCover]


class MovePreview(BaseModel):
    duplicate: Party
    right: Party
    sites: list[MoveSite]  # of the duplicate
    right_sites: list[TargetSite]
    contracts: list[str]
    right_contracts: int
    bought_through: int
    billed_to: int
    tickets: int
    overlaps: list[Overlap]
    seen: list[Seen]
    preview_id: str  # empty when done
    done: bool


class Moved(BaseModel):
    client_id: str  # where everything is now


class MoveRefused(BaseModel):
    detail: str
    overlaps: list[Overlap] = []


def _overlaps(found) -> list[dict]:
    return [{"site_name": o.site_name, "product_name": o.product_name, "covers": [vars(c) for c in o.covers]}
            for o in found]


def _refused(refused) -> JSONResponse:
    body = MoveRefused(detail=refused.why, overlaps=_overlaps(getattr(refused, "overlaps", ())))
    return JSONResponse(status_code=422, content=body.model_dump(mode="json"))


@router.post("/move-client/preview", response_model=MovePreview, responses={422: {"model": MoveRefused}})
def preview_move(move: Move, request: Request):
    """What moving would do. Saves nothing."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        try:
            found = moving.preview(db, move.duplicate_id, move.right_id, move.sites())
        except clients.UnknownClient:
            raise HTTPException(status_code=404, detail="not found")
        except moving.Refused as refused:
            return _refused(refused)
        duplicate, right = found.duplicate, found.right
        names = {site.name_key: site.id for site in right.sites}

        def party(of) -> Party:
            return Party(id=of.id, name=of.name, city=of.city, sites=len(of.sites), contacts=of.contacts,
                         product_lines=of.lines_in_use)

        return MovePreview(
            duplicate=party(duplicate), right=party(right),
            sites=[MoveSite(id=s.id, name=s.name, products=s.products, same_name_as=names.get(s.name_key))
                   for s in duplicate.sites],
            right_sites=[TargetSite(id=s.id, name=s.name) for s in right.sites],
            contracts=found.contracts, right_contracts=found.right_contracts, bought_through=found.bought_through,
            billed_to=found.billed_to, tickets=found.tickets, overlaps=_overlaps(found.overlaps),
            seen=[Seen(**vars(s)) for s in found.seen], preview_id=found.preview_id, done=found.done)


@router.post("/move-client", response_model=Moved,
             responses={409: {"model": ChangedByOther}, 422: {"model": MoveRefused}})
def move_client(move: Save, request: Request):
    with request.app.state.sessions() as db:
        try:
            now_at = moving.move(db, move.duplicate_id, move.right_id, move.sites(),
                                 [clients.Seen(**s.model_dump()) for s in move.seen], move.preview_id, move.reason)
            db.commit()
        except clients.UnknownClient:
            raise HTTPException(status_code=404, detail="not found")
        except (moving.Refused, clients.ProductRefused) as refused:
            db.rollback()
            return _refused(refused)
        except DayChanged:  # not committed: asking again gives today's answer
            raise HTTPException(status_code=409, detail="the day changed")
        except moving.Changed as changed:
            db.rollback()  # gives the rows free
            return changed_by_other(db, MODELS[changed.kind], changed.record_id)
        except clients.RecordChanged as changed:
            db.rollback()
            return changed_by_other(db, changed.model, changed.record_id)
        except StaleDataError:
            db.rollback()
            return changed_by_other(db, clients.MOVE_MODELS["client"], move.duplicate_id)
        return Moved(client_id=now_at)
