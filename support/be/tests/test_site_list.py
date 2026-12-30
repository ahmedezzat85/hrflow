"""SYS-2b and SYS-5a: the list of sites with their versions and cover. Made-up data only."""
import datetime as dt
import time
import uuid

from sqlalchemy import event, select

from app.clients.models import Client, ClientProduct, ClientSite
from app.desk.models import ProductRelease, SiteSystem, VersionRecord
from tests.test_clients_products import _new_client, client, products  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import _cover
from tests.test_systems import BOTH, LOOKER, OUTSIDER, _clean, _release, engineer, keeper  # noqa: F401


def _site(db, client_id, name, **kw) -> str:  # noqa: F811
    row = ClientSite(id=str(uuid.uuid4()), client_id=client_id, name=name, **kw)
    db.add(row)
    db.commit()
    return row.id


def _put(db, client_id, site_id, product_id, release=None, **kw) -> None:  # noqa: F811
    line = db.scalar(select(ClientProduct).where(ClientProduct.site_id == site_id,
                                                 ClientProduct.product_id == product_id))
    if line is None:
        line = ClientProduct(client_id=client_id, site_id=site_id, product_id=product_id)
        db.add(line)
        db.flush()
    system = SiteSystem(client_product_id=line.id, created_by="u-1001", **kw)
    db.add(system)
    db.flush()
    if release:
        db.add(VersionRecord(system_id=system.id, release_id=release, kind="found_on_inspection",
                             happened_on=dt.date(2026, 1, 1), recorded_by="u-1001"))
    db.commit()


def _list(browser) -> dict:
    answer = browser.get("/api/desk/sites")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _named(found: dict) -> dict[tuple, dict]:
    return {(s["client_name"], s["name"]): s for s in found["sites"]}


def test_sites_with_versions_and_cover(db, keeper, client, products):  # noqa: F811
    product = products()
    old = _release(db, product, "8.0")
    arabic = _new_client(db, "مركز تجريبي")
    branch = _site(db, arabic.id, "فرع المثال", city="مدينة")
    _put(db, client.id, client.main_site, product, old)
    _put(db, client.id, client.main_site, product)  # not recorded
    _put(db, arabic.id, branch, product, old)
    _site(db, client.id, "No system here")
    found = _list(keeper)
    sites = _named(found)
    assert set(sites) == {("Example Hospital", "Main site"), ("مركز تجريبي", "فرع المثال")}
    main = sites["Example Hospital", "Main site"]
    assert sorted((s["release_id"] or "", s["behind"]) for s in main["systems"]) == [("", None), (old, False)]
    assert [(p["product_id"], p["cover"]["result"]) for p in main["products"]] == [(product, "not_covered")]
    assert sites["مركز تجريبي", "فرع المثال"]["city"] == "مدينة"
    assert found["products"] == [{"id": product, "name": "RadView Example", "releases": [
        {"id": old, "number": "8.0", "state": "normal", "fixed_in": None}]}]

    # A new release moves the sites to "behind" at once; a system with no recorded version stays neither.
    _release(db, product, "8.1")
    main = _named(_list(keeper))["Example Hospital", "Main site"]
    assert sorted(str(s["behind"]) for s in main["systems"]) == ["None", "True"]


def test_what_is_left_out(db, keeper, client, products):  # noqa: F811
    """A system out of use, an archived site, an archived client; a joined site shows where it was joined into."""
    product = products()
    now = dt.datetime.now(dt.timezone.utc)
    _put(db, client.id, _site(db, client.id, "Retired"), product, no_longer_in_use_since=dt.date(2026, 1, 1))
    _put(db, client.id, _site(db, client.id, "Archived", archived_at=now), product)
    _put(db, client.id, _site(db, client.id, "Joined", merged_into_id=client.main_site,
                              merged_from=dt.date(2026, 1, 1), archived_at=now), product)
    gone = Client(name="Gone Example", archived_at=now)
    db.add(gone)
    db.commit()
    _put(db, gone.id, _site(db, gone.id, "Gone site"), product)
    assert list(_named(_list(keeper))) == [("Example Hospital", "Main site")]


def test_who_may_read_it(db, app, hrflow, keeper, client, products):  # noqa: F811
    product = products()
    _put(db, client.id, client.main_site, product)
    line = db.scalar(select(ClientProduct).where(ClientProduct.product_id == product))
    start = dt.date.today() - dt.timedelta(days=2)
    _cover(db, line, kind="annual", start=start, covered_from=start, status="active")
    db.commit()

    def cover(browser) -> dict:
        return _list(browser)["sites"][0]["products"][0]["cover"]

    hidden = cover(_signed_in(app, hrflow, LOOKER))
    assert (hidden["result"], hidden["agreement_id"], hidden["agreement_number"]) == ("covered", None, None)
    assert cover(keeper)["agreement_number"].startswith("T-")
    assert _signed_in(app, hrflow, OUTSIDER).get("/api/desk/sites").status_code == 403


def test_300_sites_answer_quickly_with_fixed_queries(db, keeper, app_engine, client, products):  # noqa: F811
    product = products()
    old = _release(db, product, "8.0")

    def add(count):
        for n in range(count):
            _put(db, client.id, _site(db, client.id, f"Site {uuid.uuid4().hex[:8]}"), product, old)

    def read() -> tuple[int, int, float]:
        seen = []

        def count(*args):
            seen.append(1)

        event.listen(app_engine, "before_cursor_execute", count)
        try:
            began = time.perf_counter()
            found = _list(keeper)
            return len(found["sites"]), len(seen), time.perf_counter() - began
        finally:
            event.remove(app_engine, "before_cursor_execute", count)

    add(2)
    few, queries, _ = read()
    add(298)
    many, more, seconds = read()
    assert (few, many) == (2, 300)
    assert more == queries
    assert seconds < 2


def test_a_joined_sites_line_and_what_fixes_a_fault(db, keeper, client, products):  # noqa: F811
    """One entry for a product, with the site's own line; a known fault names the version that fixes it."""
    product = products()
    old, new = _release(db, product, "8.0"), _release(db, product, "8.1")
    release = db.get(ProductRelease, old)
    release.state, release.fault, release.fixed_in_id = "known_fault", "Made-up fault", new
    db.commit()
    joined = _site(db, client.id, "Joined", merged_into_id=client.main_site, merged_from=dt.date(2026, 1, 1),
                   archived_at=dt.datetime.now(dt.timezone.utc))
    _put(db, client.id, joined, product, old)
    _put(db, client.id, client.main_site, product, new)
    own = db.scalar(select(ClientProduct.id).where(ClientProduct.site_id == client.main_site))
    found = _list(keeper)
    row = found["sites"][0]
    assert len(row["systems"]) == 2
    assert [p["cover"]["line_id"] for p in row["products"]] == [own]
    assert found["products"][0]["releases"][1]["fixed_in"] == "8.1"
