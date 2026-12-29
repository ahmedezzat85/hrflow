"""CON-5b: ending cover before its date, and cancelling a contract that never started. Made-up data only."""
import datetime as dt
from decimal import Decimal

import pytest
from sqlalchemy import event, select

from platform_kit import context

from app.contracts import billing, ending_early, grace, releasing, starting
from app.clients.models import ClientProduct
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event, ManagerRequest
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import (OWNER, READ, WRITE, _count, _new, _put, _step, _why,  # noqa: F401
                                        officer)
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


def _change(db, cover, **days):  # noqa: F811
    actor = context.set_actor(context.Actor(kind="person", person_id=cover.created_by))
    try:
        for name, day in days.items():
            setattr(cover, name, day)
        db.commit()
    finally:
        context.reset_actor(actor)


def _agreement(db, deal) -> Agreement:  # noqa: F811
    db.rollback()
    return db.get(Agreement, deal["id"])


def test_one_line_of_three_ends_on_the_chosen_day(manager, db, running):  # noqa: F811
    deal = running("A", "B", "C")
    offered = _ending(manager, deal)
    assert (offered["earliest_day"], offered["can_cancel"], len(offered["lines"])) == (str(TODAY), False, 3)
    assert all(line["starts_on"] and line["starts_on"] <= str(TODAY) for line in offered["lines"])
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
    assert _why(_end(manager, deal, TODAY + dt.timedelta(days=5))) == "date after the end"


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


def _grace(browser, deal):
    return _ok(browser.get("/api/grace", params={"client_id": deal["client_id"]}))["covers"]


def _give(browser, covers, until):
    return browser.post("/api/grace", json={
        "covers": [{"entitlement_id": c["entitlement_id"], "version": c["version"]} for c in covers],
        "until": str(until), "reason": "Renewal is being signed"})


@pytest.mark.parametrize("days_after_end, capped, cancelled", [(-5, None, True), (0, None, True), (10, 10, False)])
def test_grace_ends_with_the_contract_and_the_history_says_so(manager, db, running, site_date,  # noqa: F811
                                                             days_after_end, capped, cancelled):
    end = TODAY + dt.timedelta(days=10)
    deal = running(end=end)
    offered = _grace(manager, deal)
    _ok(_give(manager, offered, end + dt.timedelta(days=30)))
    last = end + dt.timedelta(days=days_after_end)
    site_date[0] = max(TODAY, min(last, end + dt.timedelta(days=10)))
    _ok(_end(manager, deal, last))
    db.rollback()
    given = db.scalar(select(Entitlement).where(Entitlement.kind == "grace"))
    assert (given.status == "cancelled") == cancelled
    assert given.capped_on == (None if capped is None else end + dt.timedelta(days=capped))
    assert given.ended_early_at is not None
    [line] = db.scalar(select(Event.detail).where(Event.kind == "cover_ended"))["lines"]
    said = line["grace"]
    assert (said["grace_id"], said["old_end_date"], said["cancelled"]) == (
        given.id, str(end + dt.timedelta(days=30)), cancelled)
    assert said["end_date"] == (None if cancelled else str(last)) and said["ended_at"]
    assert (line["old_end_date"], line["end_date"]) == (str(end + dt.timedelta(days=30)), str(last))
    if cancelled:  # not offered, not shown as given, and the same press again is not "saved"
        assert _grace(manager, deal) == []
        assert _why(_give(manager, offered, end + dt.timedelta(days=30))) == "grace already given"


def test_the_scheduled_last_day_is_the_real_one_and_binds_grace(manager, db, running, site_date):  # noqa: F811
    end = TODAY + dt.timedelta(days=10)
    deal = running("A", "B", end=end)
    a_line, b_line = (line["line_id"] for line in _ending(manager, deal)["lines"])
    short, whole, shorter = (TODAY + dt.timedelta(days=days) for days in (1, 10, 2))
    _ok(_end(manager, deal, short, line_ids=[a_line]))
    assert _agreement(db, deal).end_scheduled_on is None
    assert _why(_end(manager, deal, whole)) == "nothing to end"  # the whole contract, past every end
    _ok(_end(manager, deal, TODAY + dt.timedelta(days=8)))
    assert _agreement(db, deal).end_scheduled_on == TODAY + dt.timedelta(days=8)
    _ok(_end(manager, deal, shorter, line_ids=[b_line]))
    assert _agreement(db, deal).end_scheduled_on == shorter


def test_a_whole_end_on_the_expiry_day_of_one_line_leaves_it_no_grace(manager, db, running):  # noqa: F811
    end = TODAY + dt.timedelta(days=10)
    deal = running("A", "B", end=end)
    offered = _grace(manager, deal)
    a_line = _ending(manager, deal)["lines"][0]["line_id"]
    [a_cover] = [c for c in _covers(db, deal) if c.agreement_line_id == a_line]
    _change(db, a_cover, end_date=end + dt.timedelta(days=30))
    _ok(_end(manager, deal, end))  # shortens A; B ends that day anyway
    assert _agreement(db, deal).end_scheduled_on == end
    assert _grace(manager, deal) == []
    unchanged = [c for c in offered if c["entitlement_id"] != a_cover.id]  # B's cover is as it was seen
    assert _why(_give(manager, unchanged, end + dt.timedelta(days=15))) == "contract was ended"


def test_what_is_over_is_neither_offered_nor_touched(manager, db, contract, site_date):  # noqa: F811
    deal = contract("A", "B", end=END)
    over, open_one = _covers(db, deal)
    _change(db, over, end_date=TODAY - dt.timedelta(days=1))  # waited until it was over
    [offered] = _ending(manager, deal)["lines"]
    assert offered["line_id"] == open_one.agreement_line_id
    assert _why(_end(manager, deal, TODAY, line_ids=[over.agreement_line_id])) == "nothing to end"
    assert _ok(_end(manager, deal, TODAY))["status"] == "cancelled"  # nothing that was ever cover is left


@pytest.mark.parametrize("path", ["end", "cancel"])
@pytest.mark.parametrize("when", ["while the day is looked at", "as the event is written"])
def test_a_day_that_turns_over_while_saving_refuses_all_of_it(manager, db, running, monkeypatch, path,  # noqa: F811
                                                              when):
    tomorrow = TODAY + dt.timedelta(days=1)
    deal = running("A", "B", start=tomorrow)  # released, starts tomorrow; two lines of one zone
    body = {"version": _ending(manager, deal)["version"], "reason": "At midnight"}
    if path == "end":
        body["last_day"] = str(TODAY)
    today = [TODAY]

    def midnight(*_):
        today[0] = tomorrow

    looks = iter([TODAY])
    monkeypatch.setattr(ending_early, "today_in", (lambda zone: next(looks, tomorrow))
                        if when == "while the day is looked at" else lambda zone: today[0])
    if when == "as the event is written":
        event.listen(Event, "before_insert", midnight)
    try:
        response = manager.post(f"/api/agreements/{deal['id']}/{path}", json=body)
        assert (response.status_code, response.json()) == (409, {"detail": "the day changed"})
    finally:
        if event.contains(Event, "before_insert", midnight):
            event.remove(Event, "before_insert", midnight)
    assert [(c.status, c.end_date) for c in _covers(db, deal)] == [("active", END)] * 2
    assert _agreement(db, deal).status == "active"
    assert _count(db, Event, Event.kind.in_(("cover_ended", "contract_cancelled"))) == 0


def test_an_end_after_the_cover_ends_changes_nothing(manager, db, running):  # noqa: F811
    deal = running("A", "B")
    paid, waiting = _covers(db, deal)
    _change(db, waiting, status="waiting", covered_from=None)
    assert _why(_end(manager, deal, END + dt.timedelta(days=100))) == "date after the end"
    assert [(c.status, c.end_date) for c in _covers(db, deal)] == [(c.status, END) for c in (paid, waiting)]
    assert _agreement(db, deal).end_scheduled_on is None
    assert _count(db, Event, Event.kind.in_(("cover_ended", "contract_cancelled"))) == 0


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


def test_the_page_keeps_a_cancelled_line_and_its_share_in_sight(manager, db, running):  # noqa: F811
    deal = running("A", "B", start=TODAY + dt.timedelta(days=10))
    chosen = _ending(manager, deal)["lines"][0]["line_id"]
    after = _ok(_end(manager, deal, TODAY + dt.timedelta(days=5), line_ids=[chosen]))
    assert (after["status"], after["total"]) == ("active", deal["total"])

    page = _ok(manager.get(f"/api/agreements/{deal['id']}/page"))
    shares = {line["id"]: line for line in page["lines"]}
    assert len(shares) == 2 and sum(Decimal(line["amount"]) for line in shares.values()) == Decimal(page["total"])
    assert shares[chosen]["cover"] == {"state": "none", "note": "line_cancelled", "on": None, "days": None}
    assert [line["cover"]["note"] for key, line in shares.items() if key != chosen] != ["line_cancelled"]


def test_a_repriced_deal_drops_the_line_cancelled_under_the_old_terms(manager, officer, db, client,  # noqa: F811
                                                                      products, contract):  # noqa: F811
    deal = contract("A", "B", start=TODAY + dt.timedelta(days=10), end=END)
    chosen = _ending(manager, deal)["lines"][0]["line_id"]
    _ok(_end(manager, deal, TODAY + dt.timedelta(days=5), line_ids=[chosen]))
    both = [line["product_id"] for line in deal["lines"]]
    gone = db.get(ClientProduct, db.get(AgreementLine, chosen).client_product_id).product_id
    remaining = next(p for p in both if p != gone)

    now = _ok(officer.get(f"/api/agreements/{deal['id']}"))
    back = _ok(_step(officer, now, "back-to-proposed", owner_id=OWNER, follow_up_on="2027-04-01"))
    # Back to proposed alone changes no terms: the cancelled share is still part of the total.
    assert len(_ok(officer.get(f"/api/agreements/{deal['id']}/page"))["lines"]) == 2
    saved = _ok(_put(officer, back, client, remaining, currency="USD", total="100.00", start_date=deal["start_date"],
                     end_date=deal["end_date"]))

    page = _ok(officer.get(f"/api/agreements/{deal['id']}/page"))
    assert [(line["product_id"], line["amount"]) for line in page["lines"]] == [(remaining, "100.00")]
    db.rollback()
    assert db.get(AgreementLine, chosen).state == "removed"
    assert "cover_ended" in [past["kind"] for past in page["history"]]

    # The product added again shows once.
    _ok(_put(officer, saved, client, *both, currency="USD", total="200.00", start_date=deal["start_date"],
             end_date=deal["end_date"]))
    page = _ok(officer.get(f"/api/agreements/{deal['id']}/page"))
    assert sorted(line["product_id"] for line in page["lines"]) == sorted(both)


def test_a_line_ended_early_can_still_be_billed_and_says_the_day(manager, db, running):  # noqa: F811
    deal = running("A", "B")
    offered = _ending(manager, deal)
    before = billing.due(db, deal["id"])
    assert [line.ended_on for line in before.lines] == [None, None]
    db.rollback()
    _ok(_end(manager, deal, TODAY + dt.timedelta(days=30), line_ids=[offered["lines"][0]["line_id"]]))
    db.rollback()
    due = billing.due(db, deal["id"])
    days = {line.line_id: line.ended_on for line in due.lines}
    assert days[offered["lines"][0]["line_id"]] == TODAY + dt.timedelta(days=30)
    assert list(days.values()).count(None) == 1 and due.total == before.total
    row, = billing.listed(db).rows
    assert row.ended_on == [TODAY + dt.timedelta(days=30)]
