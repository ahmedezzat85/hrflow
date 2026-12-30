"""The list of sites with a recorded system (SYS-2b) and what the version report filters on (SYS-5a): one answer with
every site, its versions and its cover today. The page filters it, so the numbers it shows always match its rows."""
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import installed, releases
from app.desk.system_routes import READ, SystemCover, cover_of
from app.service.sign_in import SignedIn

router = APIRouter(prefix="/api/desk")


class ListedSystem(BaseModel):
    product_id: str
    release_id: str | None  # null: not recorded
    behind: bool | None


class ListedLine(BaseModel):
    """One product of a site that has a system in use, and its cover today."""

    product_id: str
    product_name: str
    cover: SystemCover


class SiteRow(BaseModel):
    id: str
    name: str
    city: str | None
    client_id: str
    client_name: str
    client_name_ar: str | None
    client_city: str | None
    systems: list[ListedSystem]
    products: list[ListedLine]


class ListedRelease(BaseModel):
    id: str
    number: str
    state: Literal["normal", "known_fault", "unsupported"]
    fixed_in: str | None


class ListedProduct(BaseModel):
    id: str
    name: str
    releases: list[ListedRelease]  # highest number first


class SiteList(BaseModel):
    sites: list[SiteRow]  # by client, then site
    products: list[ListedProduct]  # those installed somewhere


@router.get("/sites", response_model=SiteList)
def read_sites(request: Request, who: SignedIn = Depends(READ)):
    """A fixed number of queries however many sites there are."""
    with Session(request.app.state.engine) as db:
        found = installed.in_use(db)
        sites = clients.listed_sites(db, {one.line.counts_at for one in found})
        found = [one for one in found if one.line.counts_at in sites]
        covers = contracts.check_cover_many(db, {one.line.id for one in found})
        names = clients.places(db, covers.keys())
        product_ids = {one.line.product_id for one in found}
        by_product: dict[str, list] = {}
        for release in releases.releases_of(db, *product_ids):
            by_product.setdefault(release.product_id, []).append(release)
        with_contracts = "contracts.agreement.read" in who.permissions

        by_site: dict[str, list[installed.Installed]] = {}
        for one in found:
            by_site.setdefault(one.line.counts_at, []).append(one)

        def behind(one: installed.Installed) -> bool | None:
            return None if one.release_id is None else one.release_id != by_product[one.line.product_id][0].id

        def row(site: clients.ListedSite) -> SiteRow:
            here = by_site[site.id]
            # One line for each product: the site's own before that of a joined site.
            lines = {one.line.product_id: one.line
                     for one in sorted(here, key=lambda o: o.line.site_id == site.id)}
            return SiteRow(
                id=site.id, name=site.name, city=site.city, client_id=site.client_id, client_name=site.client_name,
                client_name_ar=site.client_name_ar, client_city=site.client_city,
                systems=[ListedSystem(product_id=o.line.product_id, release_id=o.release_id, behind=behind(o))
                         for o in here],
                products=sorted((ListedLine(product_id=product_id, product_name=names[line.id].product_name,
                                            cover=cover_of(covers[line.id], line, with_contracts))
                                 for product_id, line in lines.items()), key=lambda p: p.product_name.casefold()))

        def product(product_id: str, name: str) -> ListedProduct:
            known = by_product.get(product_id, [])
            number = {r.id: r.number for r in known}
            return ListedProduct(id=product_id, name=name, releases=[
                ListedRelease(id=r.id, number=r.number, state=r.state, fixed_in=number.get(r.fixed_in_id))
                for r in known])

        rows = sorted((row(site) for site in sites.values() if site.id in by_site),
                      key=lambda s: (s.client_name.casefold(), s.name.casefold(), s.id))
        product_names = {p.product_id: p.product_name for r in rows for p in r.products}
        return SiteList(sites=rows, products=sorted((product(i, n) for i, n in product_names.items()),
                                                    key=lambda p: p.name.casefold()))
