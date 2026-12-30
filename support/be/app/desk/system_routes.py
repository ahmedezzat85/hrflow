"""The browser API of the systems installed at a site (SYS-2a). No cover amount is ever part of an answer."""
import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import history, recording, releases, systems
from app.desk.models import ProductRelease, SiteSystem, VersionRecord
from app.service.api import ChangedByOther, SeenVersion, Storable, changed_by_other, names_of
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("desk.ticket.read")
WRITE = require_permission("desk.ticket.write")
CHANGED = {409: {"model": ChangedByOther}}

router = APIRouter(prefix="/api/desk")


class SystemCover(BaseModel):
    """The cover answer of the system's product line today, as on the client's page."""

    line_id: str
    result: str
    reason_code: str
    kind: str | None
    agreement_id: str | None  # this and the number only for a person who may read contracts
    agreement_number: str | None
    covered_until: dt.date | None
    starts_on: dt.date | None
    ended_on: dt.date | None
    refused_on: dt.date | None
    in_subscription: bool


class LastChange(BaseModel):
    on: dt.date
    by: str | None  # null: the person is not in our copy of the staff


class System(BaseModel):
    id: str
    product_id: str
    product_name: str
    name: str | None
    number: str | None  # the version it is on; null: not recorded
    behind: bool | None  # a higher version exists; null: not recorded
    release_state: Literal["normal", "known_fault", "unsupported"] | None
    fault: str | None
    cover: SystemCover
    last_change: LastChange | None
    last_checked: dt.date | None  # the newest "found on inspection"
    no_longer_in_use_since: dt.date | None
    version: int


class VersionChoice(BaseModel):
    id: str
    number: str
    current: bool
    state: Literal["normal", "known_fault", "unsupported"]


class ChoosableProduct(BaseModel):
    id: str
    name: str
    at_site: bool  # not at the site: adding a system adds the product to the client
    releases: list[VersionChoice]  # highest number first


class SiteSystems(BaseModel):
    today: dt.date  # at the site
    systems: list[System]  # those no longer in use last
    products: list[ChoosableProduct]  # for "Add a system"


class NewSystem(Storable):
    id: uuid.UUID  # made by the browser, one for each system it wants to add
    product_id: str = Field(max_length=36)
    release_id: str = Field("", max_length=36)  # empty: "I do not know yet"
    installed_on: dt.date | None = None
    name: str = Field("", max_length=100)


class SystemName(SeenVersion):
    name: str = Field("", max_length=100)


def cover_of(answer: contracts.CoverAnswer, line: clients.CoverLine, with_contracts: bool) -> SystemCover:
    return SystemCover(
        line_id=line.id, result=answer.result, reason_code=answer.reason_code, kind=answer.kind,
        agreement_id=answer.agreement_id if with_contracts else None,
        agreement_number=answer.agreement_number if with_contracts else None, covered_until=answer.covered_until,
        starts_on=answer.starts_on, ended_on=answer.ended_on, refused_on=answer.refused_on,
        in_subscription=line.in_subscription)


def _choice(release: ProductRelease, place: int) -> VersionChoice:
    """`place`: among the product's releases, highest number first."""
    return VersionChoice(id=release.id, number=release.number, current=place == 0, state=release.state)


def _site(db: Session, site_id: str, who: SignedIn) -> SiteSystems:
    """Everything the pane shows. The number of queries does not grow with the number of systems or products."""
    at = systems.site(db, site_id)
    found, _ = systems.systems_at(db, site_id)
    lines = clients.cover_lines(db, {s.client_product_id for s in found})
    covers = contracts.check_cover_many(db, lines)
    places = clients.places(db, lines)
    recorded = systems.records_of(db, [s.id for s in found])
    offered = [p for p in clients.supported_products(db) if systems.choosable(p)]
    by_product: dict[str, list] = {}
    for release in releases.releases_of(db, *{line.product_id for line in lines.values()} | {p.id for p in offered}):
        by_product.setdefault(release.product_id, []).append(release)
    people = names_of(db, [r.recorded_by for records in recorded.values() for r in records])

    def shown(system: SiteSystem) -> System:
        line = lines[system.client_product_id]
        records = history.effective(recorded.get(system.id, []))
        known = by_product.get(line.product_id, [])
        release = next((r for r in known if r.id == history.version_of(recorded.get(system.id, []))), None)
        roots = history.originals(recorded.get(system.id, []))
        checked = [r.happened_on for r in records if roots[r.id].kind == systems.FOUND]
        last = records[-1] if records else None
        return System(
            id=system.id, product_id=line.product_id, product_name=places[line.id].product_name, name=system.name,
            number=release.number if release else None,
            behind=release.id != known[0].id if release else None,
            release_state=release.state if release else None, fault=release.fault if release else None,
            cover=cover_of(covers[line.id], line, "contracts.agreement.read" in who.permissions),
            last_change=LastChange(on=last.happened_on, by=people.get(last.recorded_by)) if last else None,
            last_checked=max(checked, default=None), no_longer_in_use_since=system.no_longer_in_use_since,
            version=system.version)

    at_site = clients.products_at(db, site_id)
    return SiteSystems(
        today=systems.today_at(at.time_zone),
        systems=sorted((shown(s) for s in found),
                       key=lambda s: (s.no_longer_in_use_since is not None, s.product_name.casefold())),
        products=[ChoosableProduct(id=p.id, name=p.name, at_site=p.id in at_site, releases=[
            _choice(r, place) for place, r in enumerate(by_product.get(p.id, []))])
            for p in offered])


class Entry(BaseModel):
    id: str
    kind: str
    on: dt.date
    number: str | None  # null: a change of settings
    from_number: str | None  # of an upgrade or downgrade: the version before it; of a correction: the replaced one
    note: str | None
    by: str | None
    corrected: bool  # replaced by a correction: shown struck through, counts for nothing
    of_settings: bool  # it, or what it corrects, is a change of settings: a correction of it names no version


class SystemHistory(BaseModel):
    """One system: what it runs now and every record, newest first."""

    today: dt.date  # at the site
    id: str
    product_name: str
    name: str | None
    number: str | None
    behind: bool | None
    current_number: str | None  # the product's highest
    release_state: Literal["normal", "known_fault", "unsupported"] | None
    fault: str | None
    fixed_in: str | None
    no_longer_in_use_since: dt.date | None
    entries: list[Entry]
    releases: list[VersionChoice]


class NewRecord(Storable):
    id: uuid.UUID  # made by the browser, one for each record it wants to add
    kind: Literal["first_installation", "upgrade", "downgrade", "found_on_inspection", "settings_change", "correction"]
    release_id: str = Field("", max_length=36)
    happened_on: dt.date | None = None  # not for a correction: it takes the replaced record's date
    note: str = Field("", max_length=2000)
    corrects_id: str = Field("", max_length=36)


def _history(db: Session, system_id: str) -> SystemHistory:
    system = db.get(SiteSystem, system_id)
    if system is None:
        raise systems.Unknown
    line = clients.cover_lines(db, [system.client_product_id])[system.client_product_id]
    records = systems.records_of(db, [system_id]).get(system_id, [])
    known = releases.releases_of(db, line.product_id)
    by_id = {r.id: r for r in known}
    number = {r.id: r.number for r in known}
    release = by_id.get(history.version_of(records))
    people = names_of(db, [r.recorded_by for r in records])
    roots = history.originals(records)
    replaced = {r.corrects_id for r in records}
    by_record = {r.id: r for r in records}
    counted = history.effective(records)
    before: dict[str, str] = {}  # record id to the version before it
    last = None
    for one in counted:
        if one.release_id is not None:
            if last is not None:
                before[one.id] = last
            last = one.release_id

    def entry(one: VersionRecord) -> Entry:
        if one.corrects_id is not None:
            previous = by_record[one.corrects_id].release_id
        else:
            previous = before.get(one.id) if one.kind in (recording.UPGRADE, recording.DOWNGRADE) else None
        return Entry(id=one.id, kind=one.kind, on=one.happened_on, number=number.get(one.release_id),
                     from_number=number.get(previous), note=one.note, by=people.get(one.recorded_by),
                     corrected=one.id in replaced, of_settings=roots[one.id].kind == recording.SETTINGS)

    return SystemHistory(
        today=systems.today_at(line.time_zone), id=system.id,
        product_name=clients.places(db, [line.id])[line.id].product_name, name=system.name,
        number=release.number if release else None, behind=release.id != known[0].id if release else None,
        current_number=known[0].number if known else None, release_state=release.state if release else None,
        fault=release.fault if release else None,
        fixed_in=number.get(release.fixed_in_id) if release else None,
        no_longer_in_use_since=system.no_longer_in_use_since,
        entries=[entry(r) for r in reversed(history.ordered(records))],
        releases=[_choice(r, place) for place, r in enumerate(known)])


def _known(*ids: str) -> None:
    if any("\0" in value or len(value) > 36 for value in ids):
        raise HTTPException(status_code=404, detail="not found")


def _change(request: Request, who: SignedIn, change):
    """`change` returns the site's id; the answer is what is stored there now."""
    with request.app.state.sessions() as db:
        try:
            site_id = change(db)
            db.commit()
            return _site(db, site_id, who)
        except (systems.Unknown, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except (systems.Refused, clients.ProductRefused) as refused:
            raise HTTPException(status_code=422, detail=str(getattr(refused, "why", refused)))
        except systems.NotAllowed:
            raise HTTPException(status_code=403, detail="may not add a product to a client")
        except systems.ChangedMeanwhile as changed:
            db.rollback()
            return changed_by_other(db, SiteSystem, changed.system_id)


@router.get("/sites/{site_id}/systems", response_model=SiteSystems)
def read_systems(site_id: str, request: Request, who: SignedIn = Depends(READ)):
    _known(site_id)
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        try:
            return _site(db, site_id, who)
        except systems.Unknown:
            raise HTTPException(status_code=404, detail="not found")


@router.post("/sites/{site_id}/systems", response_model=SiteSystems)
def add_system(site_id: str, new: NewSystem, request: Request, who: SignedIn = Depends(WRITE)):
    """The same id again answers with the system already added."""
    _known(site_id, new.product_id, new.release_id)
    typed = new.model_dump(exclude={"id"})

    def change(db):
        systems.add(db, site_id, str(new.id), who.person_id,
                    may_add_product="contracts.client.write" in who.permissions, **typed)
        return site_id

    return _change(request, who, change)


@router.put("/systems/{system_id}", response_model=SiteSystems, responses=CHANGED)
def rename_system(system_id: str, new: SystemName, request: Request, who: SignedIn = Depends(WRITE)):
    _known(system_id)
    return _change(request, who, lambda db: systems.rename(db, system_id, new.version, new.name))


@router.post("/systems/{system_id}/retire", response_model=SiteSystems, responses=CHANGED)
def retire_system(system_id: str, seen: SeenVersion, request: Request, who: SignedIn = Depends(WRITE)):
    """No longer in use, from today at the site."""
    _known(system_id)
    return _change(request, who, lambda db: systems.retire(db, system_id, seen.version))


@router.get("/systems/{system_id}/history", response_model=SystemHistory)
def read_history(system_id: str, request: Request, _who: SignedIn = Depends(READ)):
    _known(system_id)
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        try:
            return _history(db, system_id)
        except systems.Unknown:
            raise HTTPException(status_code=404, detail="not found")


@router.post("/systems/{system_id}/records", response_model=SystemHistory)
def add_record(system_id: str, new: NewRecord, request: Request, who: SignedIn = Depends(WRITE)):
    """The same id again answers with the record already added. There is no way to change or remove one."""
    _known(system_id, new.release_id, new.corrects_id)
    with request.app.state.sessions() as db:
        try:
            recording.record(db, system_id, str(new.id), who.person_id, **new.model_dump(exclude={"id"}))
            db.commit()
            return _history(db, system_id)
        except (systems.Unknown, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except systems.Refused as refused:
            raise HTTPException(status_code=422, detail=refused.why)
