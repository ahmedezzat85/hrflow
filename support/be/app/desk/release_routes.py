"""The browser API of a product's versions (SYS-1). Note and fault texts are never logged."""
import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import installed, releases
from app.desk.models import ProductRelease
from app.service.api import ChangedByOther, SeenVersion, Storable, changed_by_other
from app.service.sign_in import SignedIn, require_any, require_permission

READ = require_any("desk.ticket.read", "desk.release.manage")
WRITE = require_permission("desk.release.manage")
CHANGED = {409: {"model": ChangedByOther}}

router = APIRouter(prefix="/api/desk")


class VersionProduct(BaseModel):
    id: str
    name: str
    code: str
    current: str | None  # the highest version number; null: no version yet


class VersionProductList(BaseModel):
    products: list[VersionProduct]


class ReleasedVersion(BaseModel):
    id: str
    number: str
    released_on: dt.date
    note: str | None
    state: Literal["normal", "known_fault", "unsupported"]
    fault: str | None
    fixed_in_id: str | None
    current: bool
    sites: int  # with a system in use on this version
    version: int


class ProductVersions(BaseModel):
    id: str
    name: str
    code: str
    can_add: bool  # supported and not archived
    releases: list[ReleasedVersion]  # highest number first
    installed_sites: int  # with a system of the product in use
    recorded_sites: int  # with a system whose version is recorded: a higher release puts each behind
    behind_sites: int
    unrecorded_sites: int  # with a system whose version is not recorded


class ReleaseFields(Storable):
    number: str = Field(max_length=30)
    released_on: dt.date
    note: str = Field("", max_length=2000)


class NewRelease(ReleaseFields):
    id: uuid.UUID  # made by the browser, one for each version it wants to add


class ReleaseChange(ReleaseFields, SeenVersion):
    """Every field, not only the changed ones."""

    state: Literal["normal", "known_fault", "unsupported"]
    fault: str = Field("", max_length=500)
    fixed_in_id: str = Field("", max_length=36)


def _versions(db: Session, product_id: str) -> ProductVersions:
    found = releases.product(db, product_id)
    rows = releases.releases_of(db, product_id)
    here = [one for one in installed.in_use(db) if one.line.product_id == product_id]

    def sites(match) -> int:
        return len({one.line.counts_at for one in here if match(one.release_id)})

    return ProductVersions(id=found.id, name=found.name, code=found.code, can_add=releases.can_add(found),
                           installed_sites=sites(lambda _: True),
                           recorded_sites=sites(lambda release: release is not None),
                           behind_sites=sites(lambda release: release is not None and release != rows[0].id),
                           unrecorded_sites=sites(lambda release: release is None),
                           releases=[ReleasedVersion(id=r.id, number=r.number, released_on=r.released_on, note=r.note,
                                             state=r.state, fault=r.fault, fixed_in_id=r.fixed_in_id,
                                             current=place == 0, sites=sites(lambda release, r=r: release == r.id),
                                             version=r.version)
                                     for place, r in enumerate(rows)])


def _change(request: Request, change):
    """`change` returns the product's id; the answer is its versions as stored now."""
    with request.app.state.sessions() as db:
        try:
            product_id = change(db)
            db.commit()
            return _versions(db, product_id)
        except releases.Unknown:
            raise HTTPException(status_code=404, detail="not found")
        except releases.Refused as refused:
            raise HTTPException(status_code=422, detail=refused.why)
        except releases.ChangedMeanwhile as changed:
            db.rollback()
            return changed_by_other(db, ProductRelease, changed.release_id)


def _known(*ids: str) -> None:
    if any("\0" in value or len(value) > 36 for value in ids):
        raise HTTPException(status_code=404, detail="not found")


@router.get("/products", response_model=VersionProductList)
def list_version_products(request: Request, _who: SignedIn = Depends(READ)):
    """The products that have versions, or may get them: not those whose support is in the subscription."""
    with request.app.state.sessions() as db:
        products = [p for p in clients.supported_products(db) if not p.included_in_subscription]
        current: dict[str, str] = {}
        for release in releases.releases_of(db, *[p.id for p in products]):
            current.setdefault(release.product_id, release.number)
        return {"products": [VersionProduct(id=p.id, name=p.name, code=p.code, current=current.get(p.id))
                             for p in products if releases.can_add(p) or p.id in current]}


@router.get("/products/{product_id}/releases", response_model=ProductVersions)
def read_releases(product_id: str, request: Request, _who: SignedIn = Depends(READ)):
    _known(product_id)
    with request.app.state.sessions() as db:
        try:
            return _versions(db, product_id)
        except releases.Unknown:
            raise HTTPException(status_code=404, detail="not found")


@router.post("/products/{product_id}/releases", response_model=ProductVersions)
def add_release(product_id: str, new: NewRelease, request: Request, who: SignedIn = Depends(WRITE)):
    """The same id again answers with the version already added."""
    _known(product_id)
    typed = new.model_dump(exclude={"id"})

    def change(db):
        releases.add(db, product_id, str(new.id), who.person_id, state="normal", fault="", fixed_in_id="", **typed)
        return product_id

    return _change(request, change)


@router.put("/releases/{release_id}", response_model=ProductVersions, responses=CHANGED)
def save_release(release_id: str, new: ReleaseChange, request: Request, _who: SignedIn = Depends(WRITE)):
    _known(release_id)
    return _change(request, lambda db: releases.save(db, release_id, **new.model_dump()))


@router.post("/releases/{release_id}/remove", response_model=ProductVersions, responses=CHANGED)
def remove_release(release_id: str, seen: SeenVersion, request: Request, _who: SignedIn = Depends(WRITE)):
    _known(release_id)
    return _change(request, lambda db: releases.remove(db, release_id, seen.version))
