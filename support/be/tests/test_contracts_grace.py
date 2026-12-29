"""CON-5a: grace and the monthly list of manager decisions. Made-up clients, people, products and reasons only."""
import datetime as dt
import threading

import pytest
from sqlalchemy import event, select

from platform_kit import context

from app.clients import api as clients
from app.contracts import decisions, grace, releasing, starting
from app.contracts.models import Entitlement, Event
from app.service import audit
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import READ, WRITE, _count, _new, _why, officer  # noqa: F401
from tests.test_contracts_release import (MANAGER, RELEASE, TODAY, _covers, _do, _ok, _state,  # noqa: F401
                                          contract, manager)

END = TODAY + dt.timedelta(days=10)  # inside the last 30 days


def day(days: int) -> dt.date:
    """So many days after the cover's last day."""
    return END + dt.timedelta(days=days)


@pytest.fixture(autouse=True)
def site_date(monkeypatch):
    """Today at every site. A test may move it."""
    today = [TODAY]
    for module in (releasing, starting, grace):
        monkeypatch.setattr(module, "today_in", lambda zone: today[0])
    return today


@pytest.fixture()
def covered(manager, contract):  # noqa: F811
    """A contract whose cover runs and ends on END."""
    def make(*names, end=END, **terms):
        deal = contract(*names, end=end, **terms)
        _ok(_do(manager, deal))
        return deal

    return make


@pytest.fixture()
def renew(officer, manager, client):  # noqa: F811
    """A new contract for the same product at the same site, released at once."""
    def make(deal, start, end):
        renewal = _ok(_new(officer, client, deal["lines"][0]["product_id"], agreed=True, start_date=str(start),
                           end_date=str(end)))
        _ok(_do(manager, renewal))
        return renewal

    return make


def _grace(browser, deal):
    return _ok(browser.get("/api/grace", params={"client_id": deal["client_id"]}))


def _give(browser, covers, until, reason="Renewal is being signed"):
    return browser.post("/api/grace", json={
        "covers": [{"entitlement_id": c["entitlement_id"], "version": c["version"]} for c in covers],
        "until": str(until), "reason": reason})


def _given(db):  # noqa: F811
    db.rollback()
    return list(db.scalars(select(Entitlement).where(Entitlement.kind == "grace").order_by(Entitlement.id)))


def test_grace_runs_from_the_day_after_the_cover_ends_for_at_most_30_days(manager, db, covered, site_date):  # noqa: F811
    deal = covered("A", "B")
    offered = _grace(manager, deal)["covers"]
    assert [(c["ends_on"], c["earliest_until"], c["latest_until"], c["given"], c["agreement_id"]) for c in offered] == [
        (str(END), str(day(1)), str(day(30)), None, deal["id"])] * 2
    assert _why(_give(manager, offered, day(31))) == "grace date not allowed"
    assert _why(_give(manager, offered, END)) == "grace date not allowed"
    assert _why(_give(manager, offered, day(30), " ")) == "reason is needed"
    assert _given(db) == []
    after = _ok(_give(manager, offered, day(30)))["covers"]
    assert [(c["given"]["until"], c["given"]["by"] is not None) for c in after] == [(str(day(30)), True)] * 2
    assert {(g.start_date, g.covered_from, g.end_date, g.status, g.capped_on) for g in _given(db)} == {
        (day(1), day(1), day(30), "active", None)}
    event = db.scalar(select(Event).where(Event.kind == "grace_given"))
    assert (event.manager_reason, event.agreement_id, event.detail["until"], len(event.detail["lines"])) == (
        "Renewal is being signed", deal["id"], str(day(30)), 2)
    assert _state(manager, deal)["version"] > deal["version"]


def test_grace_given_after_the_end_still_runs_from_the_day_after_it(manager, db, covered, site_date):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    site_date[0] = day(12)
    assert _why(_give(manager, offered, day(11))) == "grace date not allowed"  # already past
    _ok(_give(manager, offered, day(20)))
    assert [(g.covered_from, g.end_date) for g in _given(db)] == [(day(1), day(20))]


def test_grace_is_offered_only_from_30_days_before_the_end_until_30_days_after(manager, db, covered,  # noqa: F811
                                                                              site_date):
    deal = covered(end=TODAY + dt.timedelta(days=31))
    assert _grace(manager, deal)["covers"] == []
    [cover] = _covers(db, deal)
    seen, end = [{"entitlement_id": cover.id, "version": cover.version}], cover.end_date
    assert _why(_give(manager, seen, end + dt.timedelta(days=5))) == "not the time for grace"
    site_date[0] = end + dt.timedelta(days=31)
    assert _grace(manager, deal)["covers"] == []
    assert _why(_give(manager, seen, end + dt.timedelta(days=30))) == "not the time for grace"
    site_date[0] = end + dt.timedelta(days=30)
    _ok(_give(manager, seen, end + dt.timedelta(days=30)))


def test_a_day_that_turns_over_while_saving_gives_no_grace(manager, db, covered, site_date, monkeypatch):  # noqa: F811
    offered = _grace(manager, covered())["covers"]
    events_before = _count(db, Event)
    today = [TODAY]
    monkeypatch.setattr(grace, "today_in", lambda zone: today[0])

    def midnight(*_):
        today[0] = day(1)

    event.listen(Event, "before_insert", midnight)  # the last thing written
    try:
        response = _give(manager, offered, day(20))
        assert (response.status_code, response.json()) == (409, {"detail": "the day changed"})
    finally:
        event.remove(Event, "before_insert", midnight)
    assert _given(db) == [] and _count(db, Event) == events_before


def test_two_covers_of_one_zone_are_judged_on_one_day(manager, db, covered, monkeypatch):  # noqa: F811
    offered = _grace(manager, covered("A", "B"))["covers"]
    looks = iter([TODAY])  # midnight passes right after the first look
    monkeypatch.setattr(grace, "today_in", lambda zone: next(looks, day(1)))
    response = _give(manager, offered, day(20))
    assert (response.status_code, response.json()) == (409, {"detail": "the day changed"})
    assert _given(db) == []


def test_grace_is_given_once_and_a_second_press_saves_nothing_more(manager, db, covered):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    _ok(_give(manager, offered, day(10)))
    _ok(_give(manager, offered, day(10)))
    assert len(_given(db)) == 1 and _count(db, Event, Event.kind == "grace_given") == 1
    assert _why(_give(manager, offered, day(20))) == "grace already given"
    assert _why(_give(manager, offered, day(10), "Another reason")) == "grace already given"


def _decided(db, like: Event, **changed):  # noqa: F811
    """One more event, as another part of the system would write it."""
    kept = {name: getattr(like, name) for name in ("actor_id", "kind", "client_id", "manager_reason", "detail")}
    actor = context.set_actor(context.Actor(kind="person", person_id=like.actor_id))
    try:
        with audit.reason(db, "A made-up decision"):
            db.add(Event(**kept | changed))
            db.commit()
    finally:
        context.reset_actor(actor)


def test_a_second_press_passes_over_an_imported_grace_with_the_same_reason(manager, db, covered):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    _ok(_give(manager, offered, day(10)))
    saved = db.scalar(select(Event).where(Event.kind == "grace_given"))
    _decided(db, saved, detail={"start_date": "2020-01-01", "end_date": "2020-01-30"},
             at=dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc))
    _ok(_give(manager, offered, day(10)))
    assert len(_given(db)) == 1


def test_the_monthly_list_reads_the_events_of_imports_and_of_free_cover(manager, db, covered):  # noqa: F811
    deal = covered()
    [cover] = _covers(db, deal)
    saved = db.scalar(select(Event).where(Event.kind == "released"))
    name, site, product = (saved.detail["client_name"], saved.detail["lines"][0]["site_name"],
                           saved.detail["lines"][0]["product_name"])
    at = dt.datetime(2020, 2, 10, tzinfo=dt.timezone.utc)
    _decided(db, saved, at=at, detail={}, agreement_id=saved.agreement_id, entitlement_id=cover.id)  # imported
    _decided(db, saved, at=at - dt.timedelta(days=1), kind="free_given",  # free cover without a contract
             detail={"site": "A site", "product": "A product", "start_date": "2020-02-01", "end_date": None})
    imported, free = _ok(manager.get("/api/manager-decisions", params={"month": "2020-02"}))["rows"]
    assert (imported["client_name"], imported["agreement_number"], imported["lines"]) == (
        name, deal["number"], [{"site_name": site, "product_name": product, "end_date": str(END), "no_days": False}])
    assert (free["client_name"], free["agreement_number"], free["lines"]) == (
        name, None, [{"site_name": "A site", "product_name": "A product", "end_date": None,
                                   "no_days": False}])


def test_waiting_cover_and_an_older_version_get_no_grace(manager, db, contract, covered):  # noqa: F811
    waiting = contract("A", end=END)
    [cover] = _covers(db, waiting)
    seen = [{"entitlement_id": cover.id, "version": cover.version}]
    assert _why(_give(manager, seen, day(5))) == "no grace for this cover"
    assert _grace(manager, waiting)["covers"] == []
    _ok(_do(manager, waiting))
    assert _give(manager, seen, day(5)).status_code == 409
    assert _give(manager, [{"entitlement_id": "nothing", "version": 1}], day(5)).status_code == 404
    other = covered("B", end=day(3))
    both = _grace(manager, waiting)["covers"]
    assert {c["agreement_id"] for c in both} == {waiting["id"], other["id"]}
    assert _why(_give(manager, both, day(20))) == "different end dates"
    assert _given(db) == []


def test_no_grace_when_the_renewal_covers_from_the_next_day(manager, db, covered, renew):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    renew(deal, day(1), day(365))
    assert _grace(manager, deal)["covers"] == []
    assert _why(_give(manager, offered, day(10))) == "already renewed"


def test_a_renewal_replaces_the_grace_days_it_covers(manager, db, covered, renew):  # noqa: F811
    deal = covered()
    _ok(_give(manager, _grace(manager, deal)["covers"], day(30)))
    renew(deal, day(8), day(365))  # starts during the grace days
    assert [(g.end_date, g.capped_on) for g in _given(db)] == [(day(30), day(7))]
    assert [c["given"]["until"] for c in _grace(manager, deal)["covers"]] == [str(day(7))]


def test_grace_reaches_no_further_than_the_day_before_a_later_renewal(manager, db, covered, renew):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    renew(deal, day(4), day(8))  # a short one
    [now] = _grace(manager, deal)["covers"]
    assert (now["earliest_until"], now["latest_until"]) == (str(day(1)), str(day(3)))
    assert _why(_give(manager, offered, day(4))) == "grace date not allowed"
    _ok(_give(manager, offered, day(3)))
    assert [(g.end_date, g.capped_on) for g in _given(db)] == [(day(3), None)]


def test_no_grace_once_the_days_before_a_renewal_are_past(manager, db, covered, renew, site_date):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    renew(deal, day(4), day(8))
    site_date[0] = day(14)  # after that renewal too
    assert [c for c in _grace(manager, deal)["covers"] if c["agreement_id"] == deal["id"]] == []
    assert _why(_give(manager, offered, day(20))) == "already renewed"
    assert _given(db) == []


def test_cover_released_ahead_of_its_start_gets_no_grace_until_it_has_run(manager, db, covered,  # noqa: F811
                                                                         site_date):
    deal = covered(start=TODAY + dt.timedelta(days=3))
    [cover] = _covers(db, deal)
    seen = [{"entitlement_id": cover.id, "version": cover.version}]
    assert _grace(manager, deal)["covers"] == []
    assert _why(_give(manager, seen, day(5))) == "no grace for this cover"
    site_date[0] = TODAY + dt.timedelta(days=3)
    _ok(_give(manager, _grace(manager, deal)["covers"], day(5)))


def _standing(db, like, kind, start, end) -> Entitlement:  # noqa: F811
    """Active cover without a contract line, at the place of another cover."""
    same = ("client_product_id", "site_id", "product_id", "guard_site_id", "created_by")
    cover = Entitlement(**{name: getattr(like, name) for name in same}, kind=kind, status="active", start_date=start,
                        covered_from=start, end_date=end)
    actor = context.set_actor(context.Actor(kind="person", person_id=like.created_by))
    try:
        db.add(cover)
        db.commit()
    finally:
        context.reset_actor(actor)
    return cover


def test_open_ended_cloud_cover_cuts_grace(manager, db, covered):  # noqa: F811
    deal = covered()
    [ending] = _covers(db, deal)
    cloud = _standing(db, ending, "cloud", day(8), None)
    assert [c["latest_until"] for c in _grace(manager, deal)["covers"]] == [str(day(7))]
    # And the other way round, grace saved first: what a start of open-ended cover does to it.
    line = clients.cover_lines(db, [ending.client_product_id])[ending.client_product_id]
    grace_row = Entitlement(client_product_id=ending.client_product_id, grace_for_id=ending.id, start_date=day(1),
                            end_date=day(30))
    starting.cap_grace([grace_row], line, cloud)
    assert grace_row.capped_on == day(7)


def test_the_number_of_queries_does_not_grow_with_the_number_of_covers(manager, app, db, covered):  # noqa: F811
    def selects(deal) -> int:
        seen = []

        def note(_conn, _cursor, statement, *_args):
            seen.append(statement.lstrip().startswith(("SELECT", "WITH")))

        event.listen(app.state.engine, "before_cursor_execute", note)
        try:
            assert _grace(manager, deal)["covers"]
        finally:
            event.remove(app.state.engine, "before_cursor_execute", note)
        return sum(seen)

    one = selects(covered("A"))
    assert selects(covered("B", "C", "D")) == one


def test_a_free_first_year_gets_grace_alone_and_without_a_contract(manager, db, contract):  # noqa: F811
    deal = contract("A", "B", start=day(1), end=day(365))  # waiting: only lends its product lines
    for line in _covers(db, deal):
        _standing(db, line, "free_first_year", TODAY - dt.timedelta(days=355), END)
    years = _grace(manager, deal)["covers"]
    assert [(y["agreement_id"], y["agreement_number"]) for y in years] == [(None, None)] * 2
    assert _why(_give(manager, years, day(10))) == "not one contract"
    _ok(_give(manager, years[:1], day(10)))  # the next contract starts the day after: nothing renews it yet
    assert db.scalar(select(Event.agreement_id).where(Event.kind == "grace_given")) is None
    assert len(_given(db)) == 1


def test_two_managers_at_once_give_one_grace(manager, app, hrflow, db, covered):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    second = _signed_in(app, hrflow, MANAGER)
    answers = []
    pressed = [threading.Thread(target=lambda b=b: answers.append(_give(b, offered, day(10))))
               for b in (manager, second)]
    for thread in pressed:
        thread.start()
    for thread in pressed:
        thread.join(30)
    assert [answer.status_code for answer in answers] == [200, 200]
    assert len(_given(db)) == 1 and _count(db, Event, Event.kind == "grace_given") == 1


@pytest.mark.parametrize("permissions", [[READ, WRITE], [WRITE, RELEASE], [READ]])
def test_grace_and_the_monthly_list_are_for_managers(manager, app, hrflow, db, covered, permissions):  # noqa: F811
    deal = covered()
    offered = _grace(manager, deal)["covers"]
    other = _signed_in(app, hrflow, dict(OTHER, permissions=permissions))
    assert other.get("/api/grace", params={"client_id": deal["client_id"]}).status_code == 403
    assert _give(other, offered, day(10)).status_code == 403
    assert other.get("/api/manager-decisions").status_code == 403
    assert _given(db) == []


def test_the_monthly_list_names_who_decided_what_and_why(officer, manager, db, contract, monkeypatch):  # noqa: F811
    asked = contract("B", end=END)
    _ok(_do(officer, asked, "release/ask"))
    request = _state(manager, asked)["request"]
    _ok(_do(manager, asked, "release/keep-waiting", request_id=request["id"]))  # not listed: no cover changed
    deal = contract("A", end=END)
    _ok(_do(manager, deal))
    _ok(_give(manager, [c for c in _grace(manager, deal)["covers"]], day(14)))
    listed = _ok(manager.get("/api/manager-decisions"))
    assert listed["month"] == listed["this_month"]
    assert [(r["decision"], r["agreement_number"], r["reason"], [line["end_date"] for line in r["lines"]])
            for r in listed["rows"]] == [
        ("grace", deal["number"], "Renewal is being signed", [str(day(14))]),
        ("release", deal["number"], "Signed copy received", [str(END)])]
    assert all(r["client_name"] and r["by"] and r["lines"][0]["product_name"] for r in listed["rows"])
    assert _ok(manager.get("/api/manager-decisions", params={"month": "2001-01"}))["rows"] == []
    assert manager.get("/api/manager-decisions", params={"month": "2027-13"}).status_code == 422


def test_a_month_is_a_month_of_the_cairo_calendar(manager, db, covered):  # noqa: F811
    covered()
    event = db.scalar(select(Event).where(Event.kind == "released"))
    _decided(db, event, at=dt.datetime(2020, 5, 31, 22, 30, tzinfo=dt.timezone.utc))  # June in Cairo
    assert [row.day for row in decisions.month_of(db, "2020-06").rows] == [dt.date(2020, 6, 1)]
    assert decisions.month_of(db, "2020-05").rows == []


def test_the_contract_page_says_each_lines_grace_and_keeps_the_term(manager, db, covered, renew, site_date):  # noqa: F811
    deal = covered("PACS", "RIS")
    page = lambda: manager.get(f"/api/agreements/{deal['id']}/page").json()
    said = lambda: [(line["grace_from"], line["grace_until"]) for line in page()["lines"]]
    assert said() == [(None, None)] * 2
    one = _grace(manager, deal)["covers"][:1]
    _ok(_give(manager, one, day(20)))
    assert sorted(said(), key=str) == sorted([(str(day(1)), str(day(20))), (None, None)], key=str)
    assert page()["end_date"] == str(END)
    site_date[0] = day(21)  # over: nothing more is said of it
    assert said() == [(None, None)] * 2
