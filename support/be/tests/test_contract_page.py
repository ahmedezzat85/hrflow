"""CON-1c: one contract's page. Made-up clients, products and amounts only."""
import datetime as dt
import uuid
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.clients.models import ClientProduct, ClientSite
from app.contracts import cover, listing
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event
from app.service import audit
from app.service.models import StaffRef
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import _new_client, client, products  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, OFFICER, _new, _ok, _second_site, _step, officer  # noqa: F401
from tests.test_contracts_list import DAY, TODAY, _activate, _cancel, _contract, _search, pinned_today  # noqa: F401
from tests.test_contracts_move import _covered, _line, _move, duplicate, manager  # noqa: F401
from tests.test_contracts_tables import _cover


def _page(browser, deal) -> dict:
    return _ok(browser.get(f"/api/agreements/{deal['id']}/page"))


def _kinds(page) -> list[str]:
    return [one["kind"] for one in page["history"]]


def test_a_proposed_deal_and_one_without_products(officer, client, products, staff):  # noqa: F811
    page = _page(officer, _contract(officer, client, products("Example PACS")))
    assert (page["status"], page["cover"]["note"], page["sla_policy_name"]) == ("proposed", "not_agreed", "Standard")
    assert page["client_name"] and page["billed_to_name"] and page["owner_name"] == "Other Example"
    [line] = page["lines"]
    assert (line["cover"]["note"], line["start_date"], line["end_date"]) == (
        "not_agreed", str(TODAY - 100 * DAY), str(TODAY + 200 * DAY))
    assert line["site_name"] and line["product_name"]
    assert _kinds(page) == ["deal_saved"] and page["history"][0]["by"] is None  # not in the staff copy

    bare = _page(officer, _ok(_new(officer, client, lines=[], total=None, start_date=None, end_date=None,
                                   billed_to_id=None)))
    assert (bare["cover"]["note"], bare["lines"], bare["end_date"], bare["total"], bare["billed_to_name"]) == (
        "no_products", [], None, None, None)


def test_agreed_active_and_ended_say_what_the_rules_say(officer, db, client, products, staff):  # noqa: F811
    deal = _contract(officer, client, products("Example PACS"), start=-100, end=-1)
    _ok(_step(officer, deal, "agree"))
    page = _page(officer, deal)
    assert (page["status"], page["cover"]["note"]) == ("agreed", "never_started")
    assert _kinds(page) == ["agreed", "deal_saved"]  # newest first

    _activate(db, deal, covered_from=TODAY - 50 * DAY)
    page = _page(officer, deal)
    assert (page["status"], page["cover"]["note"], page["lines"][0]["cover"]["note"]) == ("ended", "ended", "ended")
    assert _kinds(page) == ["agreed", "deal_saved", "cover_ran_out", "cover_started"]  # by day, newest first


def test_lost_and_cancelled_keep_their_lines_and_say_why(officer, db, client, products, staff):  # noqa: F811
    db.add(StaffRef(id=OFFICER["public_id"], name="Officer Example", email="officer@example.test", is_active=True,
                    version=1, received_at=dt.datetime.now(dt.timezone.utc)))
    db.commit()
    lost = _contract(officer, client, products("Example PACS"))
    _ok(_step(officer, lost, "lost", reason="Made-up: chose another offer"))
    page = _page(officer, lost)
    assert (page["status"], page["cover"]["note"], page["closed_reason"], page["closed_on"]) == (
        "lost", "lost", "Made-up: chose another offer", str(dt.datetime.now(ZoneInfo("Africa/Cairo")).date()))
    assert (page["closed_by_name"], page["history"][0]["by"]) == ("Officer Example",) * 2
    assert len(page["lines"]) == 1 and page["lines"][0]["cover"]["note"] == "lost"
    assert page["history"][0]["kind"] == "lost"

    cancelled = _contract(officer, client, products("Example RIS"))
    _ok(_step(officer, cancelled, "agree"))
    _cancel(db, cancelled)
    page = _page(officer, cancelled)
    assert (page["status"], page["cover"]["note"], page["closed_on"]) == ("cancelled", "cancelled", "2027-03-01")
    assert page["lines"][0]["cover"]["note"] == "cancelled"


def _later_period(db, deal, start: int, end: int, **cover_row) -> None:  # noqa: F811
    """A second period of the first line's product at its site, as adding it later would book it (CON-7)."""
    db.rollback()
    first = db.query(AgreementLine).filter(AgreementLine.agreement_id == deal["id"]).one()
    with audit.reason(db, "Made-up reason"):
        line = AgreementLine(agreement_id=deal["id"], client_product_id=first.client_product_id,
                             start_date=TODAY + start * DAY, end_date=TODAY + end * DAY, added_later=True,
                             created_by=first.created_by)
        db.add(line)
        db.flush()
        _cover(db, db.get(ClientProduct, line.client_product_id), "annual", agreement_line_id=line.id,
               start=line.start_date, end=line.end_date, **cover_row)
        db.commit()


@pytest.mark.parametrize("zone, ahead, starts, started", [
    ("Asia/Tokyo", 1, 1, True),  # the site's day has come, Cairo's has not
    ("America/New_York", -1, 0, False),  # Cairo's day has come, the site's has not
])
def test_cover_starts_on_the_day_of_its_site(officer, db, client, products, staff, monkeypatch,  # noqa: F811
                                              zone, ahead, starts, started):
    db.get(ClientSite, client.main_site).time_zone = zone
    db.commit()
    monkeypatch.setattr(cover, "today_in", lambda name: TODAY + ahead * DAY if name == zone else TODAY)
    deal = _contract(officer, client, products("Example PACS"))
    _ok(_step(officer, deal, "agree"))
    _activate(db, deal, covered_from=TODAY + starts * DAY)
    page = _page(officer, deal)
    assert page["cover"]["state"] == ("covered" if started else "waiting")
    assert [one["on"] for one in page["history"] if one["kind"] == "cover_started"] == (
        [str(TODAY + starts * DAY)] if started else [])


def test_each_period_of_one_product_says_its_own_cover(officer, db, client, products, staff):  # noqa: F811
    deal = _contract(officer, client, products("Example PACS"), start=-400, end=-10)
    _ok(_step(officer, deal, "agree"))
    _activate(db, deal)
    _later_period(db, deal, -9, 200, status="active", covered_from=TODAY - 9 * DAY)
    page = _page(officer, deal)
    assert (page["status"], page["cover"]["note"], page["cover"]["on"]) == ("active", "until", str(TODAY + 200 * DAY))
    assert {line["end_date"]: line["cover"]["note"] for line in page["lines"]} == {
        str(TODAY - 10 * DAY): "ended", str(TODAY + 200 * DAY): "until"}


def test_never_released_is_only_for_a_contract_that_never_covered(officer, db, client, products, staff):  # noqa: F811
    deal = _contract(officer, client, products("Example PACS"), start=-400, end=-200)
    _ok(_step(officer, deal, "agree"))
    _activate(db, deal)
    _later_period(db, deal, -150, -10)  # waited for release until its dates passed
    page = _page(officer, deal)
    assert (page["status"], page["cover"]["note"], page["cover"]["on"]) == ("ended", "ended", str(TODAY - 200 * DAY))
    assert _kinds(page)[-2:] == ["cover_ran_out", "cover_started"]
    assert {line["end_date"]: line["cover"]["note"] for line in page["lines"]} == {
        str(TODAY - 200 * DAY): "ended", str(TODAY - 10 * DAY): "never_started"}
    [row] = _search(officer)["rows"]
    assert (row["status"], row["cover"]) == ("ended", page["cover"])


def test_cover_ended_early_still_started(officer, db, client, products, staff):  # noqa: F811
    deal = _contract(officer, client, products("Example PACS"))
    _ok(_step(officer, deal, "agree"))
    _activate(db, deal, covered_from=TODAY - 50 * DAY)
    with audit.reason(db, "Made-up reason"):
        row = db.query(Entitlement).one()
        row.status, row.cancel_kind = "cancelled", "ended_early"
        row.ended_early_at = dt.datetime.combine(TODAY - 5 * DAY, dt.time(12), dt.timezone.utc)
        db.commit()
    page = _page(officer, deal)
    assert (page["status"], page["cover"]["note"], page["cover"]["on"]) == ("ended", "ended", str(TODAY - 5 * DAY))
    assert {one["on"] for one in page["history"] if one["kind"] == "cover_started"} == {str(TODAY - 50 * DAY)}


def test_thirty_lines_come_in_site_order_each_with_its_share(officer, db, client, products, staff):  # noqa: F811
    made = [products(f"Example product {n}") for n in (2, 1, 3)]
    sites = [ClientSite(id=str(uuid.uuid4()), client_id=client.id, name=f"Site {n:02}") for n in range(10, 0, -1)]
    db.add_all(sites)
    db.commit()
    lines = [{"site_id": site.id, "product_id": product} for site in sites for product in made]
    page = _page(officer, _ok(_new(officer, client, lines=lines, total="3000.00")))
    assert [(line["site_name"], line["product_name"]) for line in page["lines"]] == [
        (f"Site {site:02}", f"Example product {n}") for site in range(1, 11) for n in (1, 2, 3)]
    assert {line["amount"] for line in page["lines"]} == {"100.00"}


def test_who_may_read_the_page(officer, app, hrflow, client, products, staff):  # noqa: F811
    deal = _contract(officer, client, products("Example PACS"))
    assert _signed_in(app, hrflow, LOOKER).get(f"/api/agreements/{deal['id']}/page").status_code == 200
    assert _signed_in(app, hrflow, READER).get(f"/api/agreements/{deal['id']}/page").status_code == 403
    assert officer.get("/api/agreements/00000000-0000-0000-0000-000000000000/page").status_code == 404
    assert officer.get("/api/agreements/x%00/page").status_code == 404


def test_a_line_of_a_joined_site_is_shown_where_it_counts(db, manager, client, duplicate, products):  # noqa: F811
    old = _line(manager, db, duplicate, products("Example PACS"))
    _covered(db, old, kind="annual")
    agreement_id = db.scalar(select(AgreementLine.agreement_id).where(AgreementLine.client_product_id == old.id))
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))

    [line] = _ok(manager.get(f"/api/agreements/{agreement_id}/page"))["lines"]
    db.rollback()
    name = db.get(ClientSite, client.main_site).name
    assert (line["site_id"], line["site_name"]) == (client.main_site, name)
    [row] = _search(manager)["rows"]
    assert row["sites"] == [name]


def test_the_list_names_joined_sites_once(db, manager, client, duplicate, products):  # noqa: F811
    annex = _second_site(db, duplicate, "Made-up old branch")
    first = _line(manager, db, duplicate, products("Example PACS"))
    second = _line(manager, db, duplicate, products("Example RIS"), site=annex)
    deal = _ok(_new(manager, duplicate, lines=[
        {"site_id": line.site_id, "product_id": line.product_id} for line in (first, second)]))
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site), (annex, client.main_site)]))

    [row] = _search(manager)["rows"]
    db.rollback()
    assert (row["number"], row["sites"]) == (deal["number"], [db.get(ClientSite, client.main_site).name])


def _meanwhile(monkeypatch, do):
    """Someone else commits between the page's read of the contract and its read of the lines."""
    real = listing.lines_shown

    def then(*args):
        monkeypatch.setattr(listing, "lines_shown", real)
        do()
        return real(*args)

    monkeypatch.setattr(listing, "lines_shown", then)


def test_the_page_is_one_picture_of_a_changing_deal(db, officer, client, products, monkeypatch):  # noqa: F811
    deal = _contract(officer, client, products("Example PACS"))
    before = _page(officer, deal)

    def change():
        db.rollback()
        agreement = db.get(Agreement, deal["id"])
        agreement.total = agreement.total + 1000
        line = db.query(AgreementLine).filter(AgreementLine.agreement_id == agreement.id).one()
        line.amount = agreement.total
        db.add(Event(kind="deal_saved", agreement_id=agreement.id, actor_id=OFFICER["public_id"], detail={}))
        db.commit()

    _meanwhile(monkeypatch, change)
    assert _page(officer, deal) == before
    assert _page(officer, deal)["version"] == before["version"] + 1


def test_the_page_is_one_picture_while_a_client_is_moved(db, manager, client, duplicate, products,  # noqa: F811
                                                       monkeypatch):
    old = _line(manager, db, duplicate, products("Example PACS"))
    _covered(db, old, kind="annual")
    agreement_id = db.scalar(select(AgreementLine.agreement_id).where(AgreementLine.client_product_id == old.id))
    before = _page(manager, {"id": agreement_id})

    _meanwhile(monkeypatch, lambda: _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)])))
    assert _page(manager, {"id": agreement_id}) == before
    assert _page(manager, {"id": agreement_id})["client_id"] == client.id
