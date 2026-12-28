"""CON-5a: releasing cover early, asking for it and answering. Made-up clients, people, products and reasons only."""
import datetime as dt
import threading

import pytest
from sqlalchemy import select

from app.contracts import releasing, starting
from app.contracts.models import AgreementLine, Entitlement, Event, ManagerRequest
from app.service import audit
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import (LOOKER, OFFICER, READ, WRITE, _count, _new, _ok, _step, _why,  # noqa: F401
                                        officer)

RELEASE = "contracts.cover.release"
MANAGER = dict(OTHER, permissions=[READ, WRITE, RELEASE])
TODAY = dt.date(2027, 3, 15)  # the sites' date in every test, whatever the date and zone of the machine
START, END = TODAY - dt.timedelta(days=30), TODAY + dt.timedelta(days=300)


@pytest.fixture(autouse=True)
def site_date(monkeypatch):
    """Today at every site. A test may move it."""
    day = [TODAY]
    for module in (releasing, starting):
        monkeypatch.setattr(module, "today_in", lambda zone: day[0])
    return day


@pytest.fixture()
def manager(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


@pytest.fixture()
def contract(officer, client, products):  # noqa: F811
    def make(*names, start=START, end=END):
        return _ok(_new(officer, client, *(products(n) for n in names or ("A",)), agreed=True,
                        start_date=str(start), end_date=str(end)))

    return make


def _state(browser, deal):
    return _ok(browser.get(f"/api/agreements/{deal['id']}/release"))


def _do(browser, deal, path="release", **body):
    return browser.post(f"/api/agreements/{deal['id']}/{path}",
                        json={"version": _state(browser, deal)["version"], "reason": "Signed copy received"} | body)


def _covers(db, deal) -> list[Entitlement]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(Entitlement).join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
                           .where(AgreementLine.agreement_id == deal["id"])
                           .order_by(Entitlement.id)))


def test_a_release_covers_from_today_and_is_kept_with_its_reason(manager, db, contract):  # noqa: F811
    deal = contract("A", "B")
    before = _state(manager, deal)
    assert [line["starts_on"] for line in before["waiting"]] == [str(TODAY)] * 2 and not before["started_before"]
    assert _ok(_do(manager, deal))["status"] == "active"
    assert {(c.status, c.covered_from, c.released_early, c.start_kind) for c in _covers(db, deal)} == {
        ("active", TODAY, True, "release")}
    event = db.scalar(select(Event).where(Event.kind == "released"))
    assert (event.manager_reason, event.actor_id, len(event.detail["lines"])) == (
        "Signed copy received", MANAGER["public_id"], 2)
    after = _state(manager, deal)
    assert after["waiting"] == [] and after["started_before"]
    assert _why(_do(manager, deal)) == "nothing to release"


def test_a_contract_that_starts_later_is_covered_from_its_start(manager, db, contract):  # noqa: F811
    later = TODAY + dt.timedelta(days=10)
    deal = contract(start=later)
    _ok(_do(manager, deal))
    [cover] = _covers(db, deal)
    assert cover.covered_from == later


def test_ended_cover_and_a_missing_reason_are_refused(manager, db, contract):  # noqa: F811
    ended = contract(start=TODAY - dt.timedelta(days=60), end=TODAY - dt.timedelta(days=1))
    assert _why(_do(manager, ended)) == "nothing to release"
    deal = contract("B")
    assert _why(_do(manager, deal, reason="  ")) == "reason is needed"
    assert _count(db, Event, Event.kind == "released") == 0 and _covers(db, deal)[0].status == "waiting"


def test_who_may_release_ask_and_read(officer, manager, app, hrflow, db, contract):  # noqa: F811
    deal = contract()
    version = {"version": _state(officer, deal)["version"], "reason": "Please"}
    looker = _signed_in(app, hrflow, LOOKER)
    path = f"/api/agreements/{deal['id']}/release"
    assert officer.post(path, json=version).status_code == 403
    assert officer.post(f"{path}/keep-waiting", json=version | {"request_id": "x"}).status_code == 403
    assert looker.post(f"{path}/ask", json=version).status_code == 403
    assert looker.get(path).status_code == 200
    assert _count(db, ManagerRequest) == 0 and _covers(db, deal)[0].status == "waiting"


def test_an_officer_asks_and_the_manager_releases(officer, manager, db, contract):  # noqa: F811
    deal = contract()
    seen = _state(officer, deal)["version"]
    ask = {"version": seen, "reason": "The client starts on Sunday"}
    _ok(officer.post(f"/api/agreements/{deal['id']}/release/ask", json=ask))
    _ok(officer.post(f"/api/agreements/{deal['id']}/release/ask", json=ask))  # a second press
    assert _count(db, ManagerRequest) == 1
    assert _why(_do(officer, deal, "release/ask", reason="Again")) == "already asked"
    asked = _state(manager, deal)["request"]
    assert (asked["reason"], asked["out_of_date"]) == ("The client starts on Sunday", False)
    _ok(_do(manager, deal, request_id=asked["id"]))
    request = db.scalar(select(ManagerRequest))
    assert (request.status, request.answered_by, request.answer_reason) == (
        "accepted", MANAGER["public_id"], "Signed copy received")
    assert _state(officer, deal)["request"] is None
    assert _why(_do(manager, deal, request_id=asked["id"])) == "already answered"


def test_keep_waiting_answers_once_and_one_may_ask_again(officer, manager, db, contract):  # noqa: F811
    deal = contract()
    _ok(_do(officer, deal, "release/ask", reason="First"))
    request_id = _state(manager, deal)["request"]["id"]
    _ok(_do(manager, deal, "release/keep-waiting", reason="Wait for the advance", request_id=request_id))
    after = _state(officer, deal)
    assert after["request"] is None and after["kept"]["reason"] == "Wait for the advance"
    assert _covers(db, deal)[0].status == "waiting"
    assert _why(_do(manager, deal, "release/keep-waiting", request_id=request_id)) == "already answered"
    assert _why(_do(manager, deal, request_id=request_id)) == "already answered"
    _ok(_do(officer, deal, "release/ask", reason="Second"))
    assert _state(officer, deal)["kept"] is None


def test_a_request_is_not_accepted_once_its_cover_changed(officer, manager, db, contract):  # noqa: F811
    deal = contract()
    _ok(_do(officer, deal, "release/ask"))
    request_id = _state(manager, deal)["request"]["id"]
    [cover] = _covers(db, deal)
    with audit.reason(db, "made-up correction"):  # any change of a cover gives it a new version
        cover.end_date -= dt.timedelta(days=1)
    db.commit()
    assert _state(manager, deal)["request"]["out_of_date"]
    assert _why(_do(manager, deal, request_id=request_id)) == "request is out of date"
    assert _covers(db, deal)[0].status == "waiting"


def test_back_to_proposed_closes_the_request(officer, manager, db, contract):  # noqa: F811
    deal = contract()
    _ok(_do(officer, deal, "release/ask"))
    current = _ok(officer.get(f"/api/agreements/{deal['id']}"))
    _ok(_step(officer, current, "back-to-proposed"))
    db.rollback()
    assert db.scalar(select(ManagerRequest.status)) == "closed"
    assert _why(_do(manager, deal)) == "wrong status"


def test_two_managers_at_once_release_once(manager, app, hrflow, db, contract):  # noqa: F811
    deal = contract()
    other = _signed_in(app, hrflow, dict(OFFICER, permissions=[READ, RELEASE]))
    body = {"version": _state(manager, deal)["version"], "reason": "At once"}
    answers = []
    presses = [threading.Thread(target=lambda b=b: answers.append(
        b.post(f"/api/agreements/{deal['id']}/release", json=body).status_code)) for b in (manager, other)]
    for press in presses:
        press.start()
    for press in presses:
        press.join(30)
    assert sorted(answers) == [200, 409]
    assert _count(db, Event, Event.kind == "released") == 1


def test_the_contract_and_its_prices_are_not_answered_without_the_read_right(officer, app, hrflow, db,  # noqa: F811
                                                                            contract):
    deal = contract()
    _ok(_do(officer, deal, "release/ask"))
    state = _state(officer, deal)
    body = {"version": state["version"], "reason": "Now", "request_id": state["request"]["id"]}
    blind = _signed_in(app, hrflow, dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c5a1",
                                         permissions=[WRITE, RELEASE]))
    for path in ("release", "release/ask", "release/keep-waiting"):
        assert blind.post(f"/api/agreements/{deal['id']}/{path}", json=body).status_code == 403, path
    assert _covers(db, deal)[0].status == "waiting" and db.scalar(select(ManagerRequest.status)) == "open"


def _change(db, cover, **days):  # noqa: F811
    """A made-up correction of a cover: any change gives it a new version."""
    with audit.reason(db, "made-up correction"):
        cover.end_date += dt.timedelta(**days)
    db.commit()


def test_a_release_without_the_request_never_accepts_a_stale_one(officer, manager, db, contract):  # noqa: F811
    deal = contract("A", "B")
    ask = {"version": _state(officer, deal)["version"], "reason": "Please"}
    _ok(officer.post(f"/api/agreements/{deal['id']}/release/ask", json=ask))
    _change(db, _covers(db, deal)[0], days=-1)
    # The same words again are no second press any more.
    assert officer.post(f"/api/agreements/{deal['id']}/release/ask", json=ask).status_code == 409
    assert _why(_do(officer, deal, "release/ask", reason="Please")) == "already asked"
    _ok(_do(manager, deal))
    request = db.scalar(select(ManagerRequest))
    assert request.status == "closed"
    assert "request_id" not in db.scalar(select(Event.detail).where(Event.kind == "released"))


def test_a_request_with_a_cover_that_has_ended_cannot_be_accepted(officer, manager, db, site_date,  # noqa: F811
                                                                  contract):
    deal = contract("A", "B")
    _change(db, _covers(db, deal)[0], days=-295)  # one ends five days from today
    _ok(_do(officer, deal, "release/ask"))
    site_date[0] = TODAY + dt.timedelta(days=10)
    state = _state(manager, deal)
    assert state["request"]["out_of_date"] and [line["asked"] for line in state["waiting"]] == [True]
    assert _why(_do(manager, deal, request_id=state["request"]["id"])) == "request is out of date"
    assert {c.status for c in _covers(db, deal)} == {"waiting"}
    _ok(_do(manager, deal))
    assert sorted(c.status for c in _covers(db, deal)) == ["active", "waiting"]
    assert db.scalar(select(ManagerRequest.status)) == "closed"


def test_the_answer_keep_waiting_records_what_was_asked_for(officer, manager, db, site_date, contract):  # noqa: F811
    deal = contract("A", "B")
    _change(db, _covers(db, deal)[0], days=-295)
    site_date[0] = TODAY + dt.timedelta(days=10)  # one has ended: only the other is asked for
    _ok(_do(officer, deal, "release/ask"))
    site_date[0] = TODAY
    state = _state(manager, deal)
    assert sorted(line["asked"] for line in state["waiting"]) == [False, True]
    request_id = state["request"]["id"]
    _ok(_do(manager, deal, "release/keep-waiting", request_id=request_id))
    detail = db.scalar(select(Event.detail).where(Event.kind == "release_kept_waiting"))
    assert detail["request_id"] == request_id
    asked_for = [cover.id for cover in _covers(db, deal) if cover.end_date == END]
    assert [line["entitlement_id"] for line in detail["lines"]] == asked_for and len(asked_for) == 1
