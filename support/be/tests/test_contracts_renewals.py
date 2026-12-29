"""CON-6: the Renewals list and "Not renewing". Made-up clients, people, products and reasons only."""
import datetime as dt

import pytest
from sqlalchemy import select

from app.contracts import ending, releasing, starting
from app.clients.models import ClientSite
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_cover import _active, _product_line
from tests.test_contracts_deals import OFFICER, READ, WRITE, _count, _id, _new, _ok, _why, officer  # noqa: F401
from tests.test_contracts_release import _covers, _do, contract, manager  # noqa: F401

TODAY = dt.date(2027, 3, 15)  # the sites' date in every test
START = TODAY - dt.timedelta(days=300)
URL = "/api/renewals"


@pytest.fixture(autouse=True)
def site_date(monkeypatch):
    """Today at every site. A test may move it."""
    day = [TODAY]
    for module in (releasing, starting, ending):
        monkeypatch.setattr(module, "today_in", lambda zone, *at: day[0])
    return day


@pytest.fixture()
def running(manager, contract):  # noqa: F811
    """A released contract of these products, ending in `days` days."""
    def make(*names, days=20):
        return _ok(_do(manager, contract(*names, start=START, end=TODAY + dt.timedelta(days=days))))

    return make


def _list(browser, tab="yearly") -> dict:
    return _ok(browser.get(URL, params={"tab": tab}))


def _lines(browser, tab="yearly") -> list[dict]:
    return [line for row in _list(browser, tab)["rows"] for line in row["lines"]]


def _take(browser, lines, reason="The client closed this site"):
    seen = [{"entitlement_id": line["entitlement_id"], "version": line.get("version", 1),
             "agreement_version": line.get("agreement_version")} for line in lines]
    return browser.post(URL + "/not-renewing", json={"lines": seen, "reason": reason})


def _later(officer, client, old):  # noqa: F811
    """A second contract for the same product, from the day after the first ends."""
    return _ok(_new(officer, client, old["lines"][0]["product_id"], agreed=True,
                    start_date=str(TODAY + dt.timedelta(days=21)), end_date=str(TODAY + dt.timedelta(days=385))))


def test_day_60_is_listed_and_day_61_is_not_and_ended_cover_stays(officer, running, site_date):  # noqa: F811
    for name, days in (("A", 61), ("B", 60), ("C", 0)):
        running(name, days=days)
    assert [line["days_left"] for line in _lines(officer)] == [0, 60]
    site_date[0] = TODAY + dt.timedelta(days=1)
    assert [line["days_left"] for line in _lines(officer)] == [-1, 59, 60]


def test_one_row_for_a_client_with_the_total_of_its_lines(officer, client, running):  # noqa: F811
    first, second = running("A", "B", days=20), running("C", days=40)
    found = _list(officer)
    [row] = found["rows"]
    assert found["counts"] == {"yearly": 1, "free_year": 0, "cloud_free": 0}
    assert (row["client_id"], row["currency"], row["total"]) == (client.id, "EGP", "2000.00")
    assert [(line["agreement_number"], line["days_left"], line["amount"]) for line in row["lines"]] == [
        (first["number"], 20, "500.00"), (first["number"], 20, "500.00"), (second["number"], 40, "1000.00")]
    assert _list(officer, "free_year")["rows"] == []


def test_a_booked_renewal_keeps_the_line_until_it_is_released(officer, manager, db, client,  # noqa: F811
                                                              running):  # noqa: F811
    old = running("A")
    [cover] = _covers(db, old)
    new = _later(officer, client, old)
    # What saving a renewal writes (CON-6, the next part): the new line says which cover it renews.
    db.scalar(select(AgreementLine).where(AgreementLine.agreement_id == new["id"])).renews_entitlement_id = cover.id
    db.commit()
    [line] = _lines(officer)
    assert line["renewal"] == {"agreement_id": new["id"], "number": new["number"], "status": "agreed"}
    assert _why(_take(officer, [line])) == "already renewed"
    _ok(_do(manager, new))
    assert _lines(officer) == []


def test_cover_that_runs_on_without_being_a_renewal_takes_the_line_off(officer, client, running):  # noqa: F811
    _later(officer, client, running("A"))  # waits
    assert _lines(officer) == []


def test_not_renewing_keeps_who_and_why_and_changes_no_cover(officer, db, running):  # noqa: F811
    deal = running("A", "B")
    first, second = _lines(officer)
    before = [(c.id, c.status, c.end_date) for c in _covers(db, deal)]
    assert _why(_take(officer, [first], "  ")) == "reason is needed"
    answer = _ok(_take(officer, [first]))
    assert answer["reason"] == "The client closed this site"
    assert [line["entitlement_id"] for line in _lines(officer)] == [second["entitlement_id"]]
    assert [(c.id, c.status, c.end_date) for c in _covers(db, deal)] == before
    cover = db.get(Entitlement, first["entitlement_id"])
    assert (cover.not_renewing_by, cover.not_renewing_reason) == (OFFICER["public_id"], "The client closed this site")
    said = db.scalar(select(Event).where(Event.kind == "not_renewing"))
    assert (said.agreement_id, said.note, [row["entitlement_id"] for row in said.detail["lines"]]) == (
        deal["id"], "The client closed this site", [first["entitlement_id"]])
    assert _ok(_take(officer, [first])) == answer  # the second press
    assert _why(_take(officer, [first], "Another reason")) == "already taken off"
    assert _why(_take(officer, [first, second])) == "already taken off"
    assert _count(db, Event, Event.kind == "not_renewing") == 1


def test_only_what_is_on_the_list_is_taken_off_all_or_none(officer, db, running):  # noqa: F811
    running("A", days=20)
    far = running("B", days=90)
    [near] = _lines(officer)
    [later] = _covers(db, far)
    unlisted = {"entitlement_id": later.id, "version": later.version,
                "agreement_version": db.get(Agreement, far["id"]).version}
    assert _why(_take(officer, [near, unlisted])) == "not on the list"
    assert _take(officer, [near, {"entitlement_id": _id()}]).status_code == 404
    assert _lines(officer) == [near]


@pytest.mark.parametrize("permissions, reads, takes", [(["contracts.client.read"], 403, 403), ([WRITE], 403, 403), ([READ], 200, 403),
                                                       ([READ, WRITE], 200, 200)])
def test_who_may_see_and_take_off(app, hrflow, officer, running, permissions, reads, takes):  # noqa: F811
    running("A")
    lines = _lines(officer)
    browser = _signed_in(app, hrflow, dict(OTHER, permissions=permissions))
    assert browser.get(URL).status_code == reads
    assert _take(browser, lines).status_code == takes


def test_free_years_and_cloud_cover_have_a_tab_each_with_one_row_a_line(officer, db, client, products):  # noqa: F811
    for name, kind, days in (("A", "free_first_year", 10), ("B", "cloud", 30), ("C", "free", -5), ("D", "cloud", None)):
        line = _product_line(db, client, products(name))
        _active(db, line, kind, start=START, end=None if days is None else TODAY + dt.timedelta(days=days))
    db.commit()
    found = _list(officer, "cloud_free")
    assert found["counts"] == {"yearly": 0, "free_year": 1, "cloud_free": 2}  # no end date: never listed
    assert [(row["currency"], row["total"], row["lines"][0]["days_left"]) for row in found["rows"]] == [
        (None, None, -5), (None, None, 30)]
    assert [line["kind"] for line in _lines(officer, "free_year")] == ["free_first_year"]
    _ok(_take(officer, _lines(officer, "free_year")))
    assert _list(officer)["counts"] == {"yearly": 0, "free_year": 0, "cloud_free": 2}


def test_grace_that_still_counts_is_named_and_an_archived_client_is_left_out(officer, db, client,  # noqa: F811
                                                                            products, site_date):  # noqa: F811
    line = _product_line(db, client, products("A"))
    ended = _active(db, line, "cloud", start=START, end=TODAY - dt.timedelta(days=3))
    _active(db, line, "grace", start=TODAY - dt.timedelta(days=2), end=TODAY + dt.timedelta(days=5),
            grace_for_id=ended.id)
    db.commit()
    assert [row["grace_until"] for row in _lines(officer, "cloud_free")] == [str(TODAY + dt.timedelta(days=5))]
    site_date[0] = TODAY + dt.timedelta(days=6)
    assert [row["grace_until"] for row in _lines(officer, "cloud_free")] == [None]
    client.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert _lines(officer, "cloud_free") == []


def test_what_changed_after_it_was_listed_is_not_taken_off(officer, manager, db, running):  # noqa: F811
    deal = running("A", "B")
    seen = _lines(officer)
    covers = _covers(db, deal)
    covers[0].end_date -= dt.timedelta(days=5)  # as ending early would
    db.commit()
    assert _take(officer, seen).status_code == 409
    seen = _lines(officer)
    db.get(Agreement, deal["id"]).updated_at = dt.datetime.now(dt.timezone.utc)  # the contract's next version
    db.commit()
    assert _take(officer, seen).status_code == 409
    assert _count(db, Event, Event.kind == "not_renewing") == 0 and len(_lines(officer)) == 2
    seen = _lines(officer)
    _ok(_take(officer, seen[:1]))
    # A screen that showed the contract before is told.
    assert _lines(officer)[0]["agreement_version"] == seen[0]["agreement_version"] + 1
    assert _take(officer, seen[1:]).status_code == 409
    assert _take(officer, [seen[1], seen[1]]).status_code == 422


def test_only_a_whole_earlier_action_counts_as_sent_twice(officer, db, running):  # noqa: F811
    running("A", "B", "C")
    first, second, third = _lines(officer)
    _ok(_take(officer, [first, second]))
    [third] = _lines(officer)
    _ok(_take(officer, [third]))
    for part in ([first], [first, second, third]):  # a part of one action, two actions together
        assert _why(_take(officer, part)) == "already taken off"
    _ok(_take(officer, [second, first]))


def test_a_line_of_a_joined_site_is_shown_at_the_site_that_counts(officer, db, client, products):  # noqa: F811
    old = ClientSite(client_id=client.id, name="Old branch", time_zone="Africa/Cairo")
    db.add(old)
    db.commit()
    _active(db, _product_line(db, client, products("A"), old.id), "cloud", start=START, end=TODAY)
    old.merged_into_id, old.merged_from = client.main_site, TODAY - dt.timedelta(days=1)
    old.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    [line] = _lines(officer, "cloud_free")
    assert (line["site_id"], line["original_site_id"], line["original_site_name"]) == (
        client.main_site, old.id, "Old branch")
    assert line["site_name"] != "Old branch"
