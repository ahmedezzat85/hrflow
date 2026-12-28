"""CON-5b: ending cover before its date, and cancelling a contract that never started. Made-up data only."""
import datetime as dt

import pytest
from sqlalchemy import select

from app.contracts import ending_early, grace, releasing, starting
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event, ManagerRequest
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import READ, WRITE, _count, _new, _why, officer  # noqa: F401
from tests.test_contracts_release import (RELEASE, TODAY, _covers, _do, _ok, _state,  # noqa: F401
                                          contract, manager)

END = TODAY + dt.timedelta(days=200)


@pytest.fixture(autouse=True)
def site_date(monkeypatch):
    """Today at every site. A test may move it."""
    today = [TODAY]
    for module in (releasing, starting, grace, ending_early):
        monkeypatch.setattr(module, "today_in", lambda zone: today[0])
    return today


@pytest.fixture()
def running(manager, contract):  # noqa: F811
    """A contract whose cover runs until END."""
    def make(*names, end=END, **terms):
        deal = contract(*names, end=end, **terms)
        return _ok(_do(manager, deal))

    return make


def _ending(browser, deal):
    return _ok(browser.get(f"/api/agreements/{deal['id']}/end"))


def _end(browser, deal, last_day=None, path="end", reason="The site closed", **body):
    body |= {"version": _ending(browser, deal)["version"], "reason": reason}
    if last_day is not None:
        body["last_day"] = str(last_day)
    return browser.post(f"/api/agreements/{deal['id']}/{path}", json=body)


def _agreement(db, deal) -> Agreement:  # noqa: F811
    db.rollback()
    return db.get(Agreement, deal["id"])


def test_one_line_of_three_ends_on_the_chosen_day(manager, db, running):  # noqa: F811
    deal = running("A", "B", "C")
    offered = _ending(manager, deal)
    assert (offered["earliest_day"], offered["can_cancel"], len(offered["lines"])) == (str(TODAY), False, 3)
    chosen = offered["lines"][0]["line_id"]
    last = TODAY + dt.timedelta(days=19)
    after = _ok(_end(manager, deal, last, line_ids=[chosen]))
    assert (after["status"], after["total"], after["end_date"]) == ("active", deal["total"], deal["end_date"])
    covers = {c.agreement_line_id: c for c in _covers(db, deal)}
    assert covers.pop(chosen).end_date == last
    assert [(c.end_date, c.ended_early_at) for c in covers.values()] == [(END, None)] * 2
    assert _agreement(db, deal).end_scheduled_on is None
    event = db.scalar(select(Event).where(Event.kind == "cover_ended"))
    [line] = event.detail["lines"]
    assert (event.manager_reason, line["old_end_date"], line["end_date"], line["cancelled"]) == (
        "The site closed", str(END), str(last), False)


def test_the_whole_contract_ends_today_and_the_product_is_free_from_the_next_day(manager, db, running,  # noqa: F811
                                                                                officer, client):  # noqa: F811
    deal = running()
    _ok(_end(manager, deal, TODAY))
    [cover] = _covers(db, deal)
    assert (cover.status, cover.end_date, cover.covered_from) == ("active", TODAY, TODAY)
    assert cover.ended_early_at is not None
    assert (_agreement(db, deal).status, _agreement(db, deal).end_scheduled_on) == ("active", TODAY)
    product = deal["lines"][0]["product_id"]
    again = dict(agreed=True, end_date=str(END))
    assert _why(_new(officer, client, product, start_date=str(TODAY), **again)) == "already covered"
    _ok(_new(officer, client, product, start_date=str(TODAY + dt.timedelta(days=1)), **again))
    assert _why(_end(manager, deal, TODAY + dt.timedelta(days=5))) == "nothing to end"


def test_dates_reasons_and_lines_that_are_refused(manager, db, running):  # noqa: F811
    deal = running()
    assert _why(_end(manager, deal, TODAY - dt.timedelta(days=1))) == "date before today"
    assert _why(_end(manager, deal, TODAY, reason="  ")) == "reason is needed"
    assert _why(_end(manager, deal, TODAY, line_ids=["not-a-line"])) == "unknown line"
    assert _why(_end(manager, deal, END)) == "nothing to end"
    assert _why(_end(manager, deal, path="cancel")) == "cover has started"
    assert [c.end_date for c in _covers(db, deal)] == [END]
    assert _count(db, Event, Event.kind.in_(("cover_ended", "contract_cancelled"))) == 0


def test_a_contract_that_never_started_is_cancelled_at_once(officer, manager, db, contract):  # noqa: F811
    deal = contract("A", "B", end=END)
    _ok(_do(officer, deal, "release/ask"))
    assert _ending(manager, deal)["can_cancel"]
    after = _ok(_end(manager, deal, path="cancel", reason="Ordered twice"))
    assert after["status"] == "cancelled" and after["total"] == deal["total"]
    assert {(c.status, c.cancel_kind, c.end_date) for c in _covers(db, deal)} == {
        ("cancelled", "contract_cancelled", END)}
    saved = _agreement(db, deal)
    assert (saved.closed_reason, saved.end_scheduled_on) == ("Ordered twice", None)
    assert set(db.scalars(select(AgreementLine.state).where(AgreementLine.agreement_id == deal["id"]))) == {"void"}
    assert db.scalar(select(ManagerRequest.status)) == "closed"
    assert db.scalar(select(Event.kind).where(Event.manager_reason == "Ordered twice")) == "contract_cancelled"
    assert _ending(manager, deal)["lines"] == []
    assert _why(_end(manager, deal, TODAY)) == "wrong status"


def test_a_line_released_for_a_later_day_is_cancelled_and_the_rest_runs(manager, db, running,  # noqa: F811
                                                                      site_date):
    deal = running(start=TODAY + dt.timedelta(days=10))
    assert _ending(manager, deal)["can_cancel"]
    assert _ok(_end(manager, deal, TODAY + dt.timedelta(days=30)))["status"] == "active"
    [cover] = _covers(db, deal)
    assert (cover.status, cover.end_date) == ("active", TODAY + dt.timedelta(days=30))
    assert _ok(_end(manager, deal, TODAY + dt.timedelta(days=5)))["status"] == "cancelled"
    assert _agreement(db, deal).end_scheduled_on is None


@pytest.mark.parametrize("days_after_end, capped, cancelled", [(-5, None, True), (10, 10, False)])
def test_grace_ends_with_the_contract(manager, db, running, site_date, days_after_end, capped,  # noqa: F811
                                      cancelled):
    end = TODAY + dt.timedelta(days=10)
    deal = running(end=end)
    [offered] = _ok(manager.get("/api/grace", params={"client_id": deal["client_id"]}))["covers"]
    _ok(manager.post("/api/grace", json={
        "covers": [{"entitlement_id": offered["entitlement_id"], "version": offered["version"]}],
        "until": str(end + dt.timedelta(days=30)), "reason": "Renewal is being signed"}))
    last = end + dt.timedelta(days=days_after_end)
    site_date[0] = max(TODAY, last)
    _ok(_end(manager, deal, last))
    db.rollback()
    given = db.scalar(select(Entitlement).where(Entitlement.kind == "grace"))
    assert (given.status == "cancelled") == cancelled
    assert given.capped_on == (None if capped is None else end + dt.timedelta(days=capped))
    assert (given.ended_early_at is not None) == cancelled


def test_an_old_version_is_refused(manager, db, running):  # noqa: F811
    deal = running()
    body = {"version": _ending(manager, deal)["version"], "reason": "Once", "last_day": str(TODAY)}
    _ok(manager.post(f"/api/agreements/{deal['id']}/end", json=body))
    assert manager.post(f"/api/agreements/{deal['id']}/end", json=body).status_code == 409


@pytest.mark.parametrize("permissions", [[READ, WRITE], [WRITE, RELEASE]])
def test_only_a_manager_who_can_read_may_end_or_cancel(manager, app, hrflow, db, contract,  # noqa: F811
                                                       permissions):
    deal = contract()
    version = _state(manager, deal)["version"]
    other = _signed_in(app, hrflow, dict(OTHER, permissions=permissions))
    body = {"version": version, "reason": "No"}
    assert other.get(f"/api/agreements/{deal['id']}/end").status_code == 403
    assert other.post(f"/api/agreements/{deal['id']}/end", json=body | {"last_day": str(TODAY)}).status_code == 403
    assert other.post(f"/api/agreements/{deal['id']}/cancel", json=body).status_code == 403
    assert [c.status for c in _covers(db, deal)] == ["waiting"]
