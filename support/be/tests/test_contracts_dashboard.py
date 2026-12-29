"""CON-8: the Contracts dashboard, through the API. Made-up clients, products and amounts only."""
import datetime as dt
import uuid

import pytest
from sqlalchemy import select

from app.clients.models import ClientProduct
from app.contracts import cover, dashboard, dashboard_routes, ending, releasing, starting
from app.contracts.models import AgreementLine, Entitlement, ManagerRequest
from app.contracts.numbering import CAIRO
from app.service import audit
from tests.test_clients_page import staff  # noqa: F401  (fixture)
from tests.test_clients_products import client, products  # noqa: F401  (fixtures)
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, OFFICER, READ, WRITE, _join, _new, _ok, _second_site, _step, officer  # noqa: F401

TODAY = dt.datetime.now(dt.timezone.utc).date()
DAY = dt.timedelta(days=1)
RELEASE = "contracts.cover.release"
MANAGER = dict(OTHER, permissions=[READ, WRITE, RELEASE])
SHOWS = ("covered", "not_covered", "ending")
REAL_TODAY_IN = cover.today_in


@pytest.fixture(autouse=True)
def pinned_today(monkeypatch):
    for module in (cover, releasing, starting):
        monkeypatch.setattr(module, "today_in", lambda _zone, _at=None: TODAY)
    monkeypatch.setattr(ending, "today_in", lambda _zone, _at=None: TODAY)


@pytest.fixture()
def manager(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


@pytest.fixture()
def contract(officer, client, products):  # noqa: F811
    made: dict[str, str] = {}

    def make(name="A", start=-100, end=200, agreed=True, **changed):
        product = made.setdefault(name, products(name))
        return _ok(_new(officer, client, product, agreed=agreed, start_date=str(TODAY + start * DAY),
                        end_date=str(TODAY + end * DAY), **changed))

    return make


def _read(browser) -> dict:
    """The dashboard; every number is checked against the list it opens."""
    page = _ok(browser.get("/api/dashboard"))
    for show in SHOWS:
        behind = _ok(browser.get("/api/dashboard/contracts", params={"show": show}))
        assert page[show] == behind["total"] == len(behind["rows"]), show
    return page


def _kinds(page) -> list[tuple[str, str | None]]:
    return [(item["kind"], item["number"]) for item in page["attention"]]


def _numbers(page) -> tuple[int, int, int]:
    return page["covered"], page["not_covered"], page["ending"]


def _release(browser, deal, path="release"):
    address = f"/api/agreements/{deal['id']}/release"
    version = _ok(browser.get(address))["version"]
    target = address if path == "release" else f"{address}/{path}"
    return _ok(browser.post(target, json={"version": version, "reason": "Made-up reason"}))


def test_an_empty_day(manager):
    page = _read(manager)
    assert (_numbers(page), page["attention"], page["today"]) == ((0, 0, 0), [], str(cover.today_in("Africa/Cairo")))


def test_a_follow_up_shows_from_its_day_until_the_deal_is_closed(officer, contract):  # noqa: F811
    due = contract("A", agreed=False, follow_up_on=str(TODAY))
    contract("B", agreed=False, follow_up_on=str(TODAY + DAY))
    page = _read(officer)
    assert _kinds(page) == [("follow_up", due["number"])]
    [item] = page["attention"]
    assert (item["on"], item["client_name"], item["sites"], item["lines"]) == (
        str(TODAY), "Example Hospital", ["Main site"], 1)
    _ok(_step(officer, due, "lost", reason="Made-up reason"))
    assert _read(officer)["attention"] == []


def test_a_release_request_waits_and_then_is_released_not_paid(officer, manager, db, contract):  # noqa: F811
    deal = contract()
    assert _numbers(_read(manager)) == (0, 1, 0)
    _release(officer, deal, "ask")
    [item] = _read(manager)["attention"]
    asked_on = db.scalar(select(ManagerRequest.asked_at)).astimezone(CAIRO).date()
    assert (item["kind"], item["number"], item["on"]) == ("release_asked", deal["number"], str(asked_on))
    assert _read(officer)["attention"] == []  # an officer cannot answer it

    _release(manager, deal)
    for browser in (manager, officer):
        page = _read(browser)
        assert (_numbers(page), _kinds(page)) == ((1, 0, 0), [("released_unpaid", deal["number"])])
        assert page["attention"][0]["on"] is not None


def test_ending_soon_shows_until_a_renewal_is_booked(officer, manager, contract):  # noqa: F811
    soon, later = contract("A", end=19), contract("B", end=31)
    last = contract("C", end=30)
    for deal in (soon, later, last):
        _release(manager, deal)
    page = _read(officer)
    assert _numbers(page) == (3, 0, 2)
    ending_lines = [item for item in page["attention"] if item["kind"] == "ending"]
    assert [(i["number"], i["days"]) for i in ending_lines] == [(soon["number"], 19), (last["number"], 30)]
    rows = _ok(officer.get("/api/dashboard/contracts", params={"show": "ending"}))["rows"]
    assert [row["number"] for row in rows] == [soon["number"], last["number"]]

    contract("A", start=20, end=384)  # the renewal, agreed and waiting
    page = _read(officer)
    assert [i["number"] for i in page["attention"] if i["kind"] == "ending"] == [last["number"]]
    assert _numbers(page) == (3, 1, 2)  # the number counts the contract, renewed or not


def test_cover_without_a_contract_that_ends_soon_names_the_client(app, hrflow, officer, db, contract):  # noqa: F811
    deal = contract(agreed=False, follow_up_on=str(TODAY + 5 * DAY))
    _ok(_step(officer, deal, "lost", reason="Made-up reason"))
    db.rollback()
    line = db.scalar(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"]))
    used = db.get(ClientProduct, line.client_product_id)
    with audit.reason(db, "Made-up reason"):
        db.add(Entitlement(
            id=str(uuid.uuid4()), client_product_id=line.client_product_id, site_id=used.site_id,
            product_id=used.product_id, guard_site_id=used.site_id, kind="free", start_date=TODAY - 10 * DAY,
            end_date=TODAY + 3 * DAY, status="active", covered_from=TODAY - 10 * DAY, start_kind="direct",
            created_by=OFFICER["public_id"]))
        db.commit()
    assert _read(officer)["attention"] == []  # without the right to see clients it would lead nowhere
    seeing = _signed_in(app, hrflow, dict(OTHER, permissions=[READ, WRITE, "contracts.client.read"]))
    page = _read(seeing)
    [item] = page["attention"]
    assert (item["kind"], item["number"], item["agreement_id"], item["days"]) == ("ending", None, None, 3)
    assert (item["client_name"], item["sites"], _numbers(page)) == ("Example Hospital", ["Main site"], (0, 0, 0))


def test_an_agreement_whose_dates_passed_while_it_waited_is_not_counted(officer, contract):  # noqa: F811
    deal = contract(start=-400, end=-30)
    assert _numbers(_read(officer)) == (0, 0, 0)
    rows = _ok(officer.post("/api/agreements/search", json={"tab": "agreed"}))["rows"]
    assert [row["number"] for row in rows] == [deal["number"]]  # the Agreed tab is as before


def test_a_later_period_waits_behind_cover_that_awaits_approval(officer, manager, db, contract):  # noqa: F811
    deal = contract(start=100, end=465)
    db.rollback()
    line = db.scalar(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"]))
    used = db.get(ClientProduct, line.client_product_id)
    with audit.reason(db, "Made-up reason"):  # as an officer's import leaves an earlier term in grace
        db.add(Entitlement(
            id=str(uuid.uuid4()), client_product_id=used.id, site_id=used.site_id, product_id=used.product_id,
            guard_site_id=used.site_id, kind="free", start_date=TODAY - 10 * DAY, end_date=TODAY + 50 * DAY,
            status="pending_approval", created_by=OFFICER["public_id"]))
        db.commit()
    assert _numbers(_read(manager)) == (0, 1, 0)
    [row] = _ok(manager.get("/api/dashboard/contracts", params={"show": "not_covered"}))["rows"]
    assert (row["number"], row["cover"]["note"]) == (deal["number"], "waits_release")
    _release(manager, deal)
    assert _numbers(_read(manager))[1] == 0


@pytest.mark.parametrize("order", (1, -1))
def test_the_fewest_days_left_counts_where_two_sites_end_on_one_date(monkeypatch, db, order):  # noqa: F811
    def ends(site, days):
        return ending.EndingCover(site, "client", "line", "site", "product", "annual", "agreement", "N-1",
                                  TODAY + 9 * DAY, days, False, False)

    monkeypatch.setattr(dashboard, "ending_soon", lambda *_args, **_kwargs: [ends("a", 9), ends("b", 8)][::order])
    monkeypatch.setattr(dashboard.clients, "site_names", lambda _db, _ids: {"site": "S"})
    [item] = dashboard._ending(db, dt.datetime.now(dt.timezone.utc))
    assert item.days == 8


def test_one_request_takes_every_day_at_the_same_instant(monkeypatch, officer, contract):  # noqa: F811
    contract(agreed=False, follow_up_on=str(TODAY + DAY))
    for module in (cover, ending):
        monkeypatch.setattr(module, "today_in", REAL_TODAY_IN)
    late = dt.datetime.combine(TODAY, dt.time(23, 30), dt.timezone.utc)  # already the next day in Cairo
    monkeypatch.setattr(dashboard_routes, "_now", lambda: late)
    page = _read(officer)
    assert (page["today"], [i["kind"] for i in page["attention"]]) == (str(TODAY + DAY), ["follow_up"])


def test_who_only_reads_gets_the_numbers_and_no_lines(app, hrflow, officer, manager, contract):  # noqa: F811
    deal = contract(end=10)
    _release(manager, deal)
    contract("B", agreed=False, follow_up_on=str(TODAY))
    looker = _signed_in(app, hrflow, LOOKER)
    page = _read(looker)
    assert (_numbers(page), page["attention"]) == ((1, 0, 1), [])
    assert [i["kind"] for i in _read(officer)["attention"]] == ["follow_up", "ending", "released_unpaid"]


def test_only_who_sees_contracts_reads_and_only_the_three_lists(app, hrflow, officer):  # noqa: F811
    nobody = _signed_in(app, hrflow, dict(OTHER, permissions=["contracts.client.read"]))
    assert nobody.get("/api/dashboard").status_code == 403
    assert nobody.get("/api/dashboard/contracts", params={"show": "covered"}).status_code == 403
    assert officer.get("/api/dashboard/contracts", params={"show": "all"}).status_code == 422


def test_cover_of_an_archived_client_is_not_ending(officer, db, client, contract):  # noqa: F811
    deal = contract(end=10, agreed=True)
    line = db.scalar(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"]))
    cover_row = db.scalar(select(Entitlement).where(Entitlement.agreement_line_id == line.id))
    cover_row.status, cover_row.covered_from = "active", cover_row.start_date
    db.commit()
    assert [i["kind"] for i in _ok(officer.get("/api/dashboard"))["attention"]] == ["ending"]
    client.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert _ok(officer.get("/api/dashboard"))["attention"] == []


def test_a_joined_site_is_named_as_the_site_it_counts_at(officer, manager, db, client, contract):  # noqa: F811
    asked, ending_one = contract("A"), contract("B", end=19)
    waiting = contract("C", agreed=False, follow_up_on=str(TODAY))
    released = contract("D")
    _release(officer, asked, "ask")
    _release(manager, ending_one)
    _release(manager, released)
    new = _second_site(db, client, "Made-up new branch")
    _join(db, client.main_site, new, TODAY)
    lines = _read(manager)["attention"]
    named = {(i["kind"], i["number"]): i["sites"] for i in lines}
    for expected in (("release_asked", asked), ("follow_up", waiting), ("ending", ending_one),
                     ("released_unpaid", released)):
        assert named[expected[0], expected[1]["number"]] == ["Made-up new branch"], expected[0]
