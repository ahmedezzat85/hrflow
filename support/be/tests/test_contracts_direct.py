"""CON-13: cloud and free cover without a contract. Made-up clients, people and products only."""
import datetime as dt
import uuid
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event, select

from app.clients.models import ClientProduct, ProductSetting
from app.contracts import cover, decisions, direct_cover
from app.contracts.models import Agreement, Entitlement, Event
from app.service.models import HolidayRef
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import (_add, _archive, _lines, _save, client, products,  # noqa: F401
                                         seller)
from tests.test_clients_search import OTHER, READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import _count, _id, _join, _lines_typed, _new, _ok, _second_site, _why

RELEASE, READ, WRITE = "contracts.cover.release", "contracts.agreement.read", "contracts.agreement.write"
MANAGER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c131",
               permissions=[RELEASE, READ, WRITE, "contracts.client.read", "contracts.client.write"])
OFFICER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c132",
               permissions=[READ, WRITE, "contracts.client.read", "contracts.client.write"])
WHY = "Checked in the subscription list"
TODAY = dt.datetime.now(ZoneInfo("Africa/Cairo")).date()
DAY = dt.timedelta(days=1)


@pytest.fixture()
def manager(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


@pytest.fixture()
def officer(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, OFFICER)


@pytest.fixture()
def cloud(db, products) -> str:  # noqa: F811
    product = products("Cloud Example")
    db.get(ProductSetting, product).included_in_subscription = True
    db.commit()
    return product


def _rows(db, line_id) -> list[Entitlement]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(Entitlement).where(Entitlement.client_product_id == line_id)
                           .order_by(Entitlement.created_at, Entitlement.id)))


def _answer(db, line_id) -> str:  # noqa: F811
    db.rollback()
    return cover.check_cover_many(db, [line_id])[line_id].result


def _added(browser, client, product) -> str:  # noqa: F811
    line_id = _id()
    _ok(_add(browser, client, product, line_id))
    return line_id


def _version(db, line_id) -> int:  # noqa: F811
    db.rollback()
    line = db.get(ClientProduct, line_id, populate_existing=True)
    return line.version if line else 1


def _set(browser, db, line_id, kind="free", start=TODAY, end=None, **changed):  # noqa: F811
    return browser.post("/api/contracts/direct-cover", json={
        "id": _id(), "line_id": line_id, "version": _version(db, line_id), "kind": kind, "start_date": str(start),
        "end_date": str(end) if end else None, "reason": WHY} | changed)


def _step(browser, cover_row, step, **body):
    return browser.post(f"/api/contracts/direct-cover/{cover_row['id']}/{step}",
                        json={"version": cover_row["version"], "reason": WHY} | body)


def _change(browser, cover_row, start, end, **changed):
    return browser.put(f"/api/contracts/direct-cover/{cover_row['id']}", json={
        "version": cover_row["version"], "reason": WHY, "start_date": str(start),
        "end_date": str(end) if end else None} | changed)


def _waiting(browser) -> list[dict]:
    return _ok(browser.get("/api/contracts/waiting"))["rows"]


def test_a_new_cloud_client_can_be_worked_for_and_is_covered_once_confirmed(db, manager, officer, client,  # noqa: F811
                                                                             cloud):
    line = _added(officer, client, cloud)
    assert _answer(db, line) == "to_confirm"
    [row] = _waiting(manager)
    assert (row["client_name"], row["site_name"], row["product_name"]) == (client.name, "Main site", "Cloud Example")
    assert row["added_on"] == str(TODAY) and row["answer_by"] > str(TODAY) and row["late_working_days"] == 0

    done = _ok(_step(manager, row, "confirm", start_date=str(TODAY - 40 * DAY), check_note=" Billing portal "))
    assert (done["status"], done["start_date"], done["end_date"]) == ("active", str(TODAY - 40 * DAY), None)
    [saved] = _rows(db, line)
    assert (saved.covered_from, saved.check_note) == (TODAY - 40 * DAY, "Billing portal")
    assert _answer(db, line) == "covered"
    assert _waiting(manager) == []
    assert _count(db, Agreement) == 0  # no contract, so nothing to bill
    said = db.scalar(select(Event).where(Event.entitlement_id == saved.id))
    assert (said.kind, said.manager_reason) == ("cloud_confirmed", WHY)


def test_a_refused_subscription_leaves_the_product_not_covered(db, manager, officer, client, cloud):  # noqa: F811
    line = _added(officer, client, cloud)
    assert _why(_archive(officer, client, _lines(officer, client)[0])) == "cover or contract stands"
    [row] = _waiting(manager)
    assert _ok(_step(manager, row, "refuse"))["status"] == "cancelled"
    assert _answer(db, line) == "not_covered"
    assert [(c.status, c.cancel_kind) for c in _rows(db, line)] == [("cancelled", "refused")]
    assert _why(_step(manager, {"id": row["id"], "version": row["version"] + 1}, "confirm",
                      start_date=str(TODAY))) == "wrong status"
    _ok(_archive(officer, client, _lines(officer, client)[0]))  # a product added by mistake can go


def test_a_product_changed_to_a_subscription_one_waits_too_and_others_do_not(db, officer, client, products,  # noqa: F811
                                                                             cloud):
    plain = products("Archive Example")
    line = _added(officer, client, plain)
    assert _rows(db, line) == []
    _ok(_save(officer, client, _lines(officer, client)[0], installed_on="2026-03-14"))
    assert _rows(db, line) == []
    _ok(_save(officer, client, _lines(officer, client)[0], product_id=cloud))
    assert [(c.kind, c.status, c.start_date, c.end_date) for c in _rows(db, line)] == [
        ("cloud", "to_confirm", TODAY, None)]
    _ok(_save(officer, client, _lines(officer, client)[0], bought="direct"))  # saved again: still one
    assert len(_rows(db, line)) == 1


def test_a_product_added_through_a_deal_asks_for_no_confirmation(db, officer, client, cloud):  # noqa: F811
    _ok(_new(officer, client, lines=_lines_typed(client, cloud)))
    assert _count(db, Entitlement, Entitlement.status == "to_confirm") == 0


def test_only_a_manager_may_see_the_list_or_decide(db, manager, officer, client, cloud, products):  # noqa: F811
    line = _added(officer, client, cloud)
    [row] = _waiting(manager)
    assert officer.get("/api/contracts/waiting").status_code == 403
    for response in (_set(officer, db, line), _step(officer, row, "confirm", start_date=str(TODAY)),
                     _step(officer, row, "refuse"), _step(officer, row, "end", last_day=str(TODAY)),
                     _change(officer, row, TODAY, None)):
        assert response.status_code == 403
    assert [c.status for c in _rows(db, line)] == ["to_confirm"]


def test_every_action_needs_a_reason_and_the_version_seen(db, manager, officer, client, cloud, products):  # noqa: F811
    line = _added(officer, client, products())
    assert _why(_set(manager, db, line, reason="  ")) == "reason is needed"
    given = _ok(_set(manager, db, line))
    for response in (_change(manager, given, TODAY, None, reason=" "),
                     _step(manager, given, "end", last_day=str(TODAY), reason="")):
        assert _why(response) == "reason is needed"
    _ok(_change(manager, given, TODAY, TODAY + 5 * DAY))
    stale = _step(manager, given, "end", last_day=str(TODAY))
    assert stale.status_code == 409 and stale.json()["detail"] == "changed by someone else"
    assert _set(manager, db, _id()).status_code == 404


def test_cloud_cover_stands_beside_cover_of_another_product_only(db, manager, officer, client, cloud,  # noqa: F811
                                                                 products):
    annual = _added(officer, client, products("Archive Example"))
    given = _ok(_set(manager, db, annual, "free", TODAY, TODAY + 100 * DAY))
    other = _added(officer, client, cloud)  # waits for confirmation beside it
    assert [c.status for c in _rows(db, other)] == ["to_confirm"]

    for line, start in ((other, TODAY), (annual, TODAY + 100 * DAY)):
        refused = _set(manager, db, line, "cloud", start)
        assert _why(refused) == "already covered" and refused.json()["clashes"]
    deal = _ok(_new(officer, client, cloud))  # an annual contract for the cloud product cannot be agreed
    assert _why(officer.post(f"/api/agreements/{deal['id']}/agree",
                             json={"version": deal["version"]})) == "already covered"
    _ok(_set(manager, db, annual, "cloud", TODAY + 101 * DAY))  # from the day after
    assert given["status"] == "active"


def test_free_cover_may_be_changed_and_ended_and_keeps_its_history(db, manager, officer, client,  # noqa: F811
                                                                   products):
    line = _added(officer, client, products())
    new = _id()
    given = _ok(_set(manager, db, line, "free", TODAY - 10 * DAY, TODAY + 60 * DAY, id=new))
    assert _ok(_set(manager, db, line, "free", TODAY - 10 * DAY, TODAY + 60 * DAY, id=new)) == given  # sent again
    assert _why(_set(manager, db, line, "free", TODAY, None, id=new)) == "already saved otherwise"
    for other in ({"reason": "Another reason"}, {"kind": "cloud"}, {"end": TODAY + 61 * DAY}):
        terms = {"kind": "free", "end": TODAY + 60 * DAY} | {k: v for k, v in other.items() if k != "reason"}
        reason = {k: v for k, v in other.items() if k == "reason"}
        assert _why(_set(manager, db, line, start=TODAY - 10 * DAY, id=new, **terms, **reason)) == "already saved otherwise"
    assert _ok(_set(manager, db, line, "free", TODAY - 10 * DAY, TODAY + 60 * DAY, id=new, reason=f"  {WHY} ")) == given
    assert _answer(db, line) == "covered"
    assert _why(_change(manager, given, TODAY - 10 * DAY, TODAY - DAY)) == "dates"

    changed = _ok(_change(manager, given, TODAY - 20 * DAY, None))
    assert (changed["start_date"], changed["end_date"]) == (str(TODAY - 20 * DAY), None)
    assert _why(_step(manager, changed, "end", last_day=str(TODAY - DAY))) == "dates"
    ended = _ok(_step(manager, changed, "end", last_day=str(TODAY + 3 * DAY)))
    assert (ended["status"], ended["end_date"]) == ("active", str(TODAY + 3 * DAY))
    assert _why(_step(manager, ended, "end", last_day=str(TODAY + 3 * DAY))) == "dates"
    [saved] = _rows(db, line)
    assert saved.ended_early_at is not None and saved.covered_from == TODAY - 20 * DAY
    said = list(db.scalars(select(Event).where(Event.entitlement_id == new).order_by(Event.at, Event.id)))
    assert [e.kind for e in said] == ["free_given", "free_changed", "cover_ended"]
    assert said[1].detail["old_start_date"] == str(TODAY - 10 * DAY)
    for event in said[:2]:  # what the list of decisions shows, with the dates as they were set
        assert (event.detail["client_name"], event.detail["number"]) == (client.name, None)
        [shown] = event.detail["lines"]
        assert (shown["entitlement_id"], shown["site_name"], shown["end_date"]) == (
            event.entitlement_id, "Main site", event.detail["end_date"])
        assert shown["product_name"] == event.detail["product"] and shown["site_id"] and shown["product_id"]
    listed = [row for row in decisions.month_of(db, None).rows if row.decision == "free"]
    assert [(row.client_name, row.agreement_number, row.lines[0].site_name) for row in listed] == [
        (client.name, None, "Main site")] * 2


def test_cover_ended_before_it_starts_is_cancelled(db, manager, officer, client, products):  # noqa: F811
    line = _added(officer, client, products())
    given = _ok(_set(manager, db, line, "cloud", TODAY + 30 * DAY))
    assert _ok(_step(manager, given, "end", last_day=str(TODAY)))["status"] == "cancelled"
    [saved] = _rows(db, line)
    assert (saved.cancel_kind, saved.ended_early_at is not None) == ("ended_early", True)
    _ok(_set(manager, db, line, "free"))  # the days are free again


def test_free_cover_with_no_end_caps_grace(db, manager, officer, client, products):  # noqa: F811
    line = _added(officer, client, products())
    before = _ok(_set(manager, db, line, "free", TODAY, TODAY + DAY))
    _ok(_step(manager, before, "end", last_day=str(TODAY)))
    ran_out = _rows(db, line)[0]
    grace = Entitlement(id=_id(), client_product_id=line, site_id=ran_out.site_id, product_id=ran_out.product_id,
                        guard_site_id=ran_out.site_id, kind="grace", grace_for_id=ran_out.id, start_date=TODAY + DAY,
                        end_date=TODAY + 15 * DAY, status="active", covered_from=TODAY + DAY, created_by=MANAGER["public_id"])
    db.add(grace)
    db.commit()
    _ok(_set(manager, db, line, "free", TODAY + 5 * DAY))
    db.refresh(grace)
    assert grace.capped_on == TODAY + 4 * DAY


def test_cover_changed_on_a_joined_site_counts_at_the_site_that_stays(db, manager, officer, client,  # noqa: F811
                                                                       products):
    product = products()
    wing = _second_site(db, client)
    line = _id()
    _ok(_add(officer, client, product, line, site_id=wing))
    given = _ok(_set(manager, db, line))
    _join(db, wing, client.main_site, TODAY - DAY)
    assert _why(_set(manager, db, line)) == "line is archived"
    _ok(_change(manager, given, TODAY, TODAY + 30 * DAY))
    [saved] = _rows(db, line)
    assert (saved.site_id, saved.guard_site_id, saved.guard_from) == (wing, client.main_site, TODAY - DAY)


@pytest.mark.parametrize("added, today, due, late", [
    ("2027-01-03", "2027-01-03", "2027-01-04", 0),  # Sunday to Monday
    ("2027-01-07", "2027-01-10", "2027-01-11", 0),  # Thursday: Friday, Saturday and the holiday do not count
    ("2027-01-07", "2027-01-13", "2027-01-11", 2),
])
def test_the_answer_is_due_on_the_next_working_day(db, added, today, due, late):  # noqa: F811
    holiday = HolidayRef(id=_id(), first_day=dt.date(2027, 1, 10), last_day=dt.date(2027, 1, 10),
                         name="Made-up day", version=1,
                         received_at=dt.datetime.now(dt.timezone.utc))
    db.add(holiday)
    db.commit()
    try:
        _zone, works = direct_cover._working_days(db, dt.date.fromisoformat(added))
        assert direct_cover.answer_by(dt.date.fromisoformat(added), dt.date.fromisoformat(today), works) == (
            dt.date.fromisoformat(due), late)
    finally:
        db.delete(holiday)
        db.commit()


def test_an_id_taken_by_another_persons_grant_or_by_a_waiting_cover_is_refused(db, app, hrflow, manager,  # noqa: F811
                                                                              officer, client, products,  # noqa: F811
                                                                              cloud):
    second = _signed_in(app, hrflow, dict(MANAGER, public_id=OTHER["public_id"]))
    plain = _added(officer, client, products("Archive Example"))
    new = _id()
    _ok(_set(manager, db, plain, id=new))
    assert _why(_set(second, db, plain, id=new)) == "already saved otherwise"
    line = _added(officer, client, cloud)
    [waiting] = _waiting(manager)
    assert _why(_set(manager, db, line, "cloud", id=waiting["id"])) == "already saved otherwise"
    assert [c.status for c in _rows(db, line)] == ["to_confirm"]


def test_a_change_takes_no_covered_day_away(db, manager, officer, client, products):  # noqa: F811
    line = _added(officer, client, products())
    given = _ok(_set(manager, db, line, "free", TODAY, TODAY + 60 * DAY))
    assert _why(_change(manager, given, TODAY + 7 * DAY, TODAY + 60 * DAY)) == "days already covered"
    assert _answer(db, line) == "covered"

    shorter = _ok(_change(manager, given, TODAY, TODAY))
    [saved] = _rows(db, line)
    assert saved.ended_early_at is not None
    _ok(_change(manager, shorter, TODAY, TODAY + 90 * DAY))  # longer again: no longer ended early
    db.refresh(saved)
    assert saved.ended_early_at is None


def test_cover_that_has_not_started_may_start_later(db, manager, officer, client, products):  # noqa: F811
    line = _added(officer, client, products())
    given = _ok(_set(manager, db, line, "free", TODAY + 5 * DAY))
    assert _ok(_change(manager, given, TODAY + 9 * DAY, None))["start_date"] == str(TODAY + 9 * DAY)


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
def test_a_date_at_the_end_of_the_calendar_is_refused(db, manager, officer, client, cloud, products,  # noqa: F811
                                                      day):
    line = _added(officer, client, cloud)
    [waiting] = _waiting(manager)
    free = _added(officer, client, products("Archive Example"))
    given = _ok(_set(manager, db, free))
    far = dt.date.fromisoformat(day)
    for response in (_set(manager, db, free, start=far), _set(manager, db, free, end=far),
                     _change(manager, given, far, None), _change(manager, given, TODAY, far),
                     _step(manager, given, "end", last_day=day),
                     _step(manager, waiting, "confirm", start_date=day)):
        assert response.status_code == 422, response.text
    assert [c.status for c in _rows(db, line)] == ["to_confirm"]


def test_a_line_changed_to_another_product_since_it_was_read_gets_nothing(db, manager, officer, client,  # noqa: F811
                                                                          products):
    line = _added(officer, client, products("Archive Example"))
    seen = _version(db, line)
    saved = db.get(ClientProduct, line)
    saved.product_id = products("Viewer Example")
    db.commit()
    response = _set(manager, db, line, version=seen)
    assert response.status_code == 409 and response.json()["detail"] == "changed by someone else"
    assert _rows(db, line) == []


def _midnight(monkeypatch, db, model, moment, act):
    """Runs `act` while the site's day turns over at the given save. Answers with what it answered."""
    days = [TODAY]
    monkeypatch.setattr(direct_cover, "today_in", lambda zone: days[-1])

    def midnight(*_):
        days.append(TODAY + DAY)

    event.listen(model, moment, midnight)
    try:
        response = act()
    finally:
        event.remove(model, moment, midnight)
        monkeypatch.undo()
    assert len(days) > 1
    assert response.status_code == 409 and response.json() == {"detail": "the day changed"}, response.text


def _state(db, line_id) -> tuple:
    rows = _rows(db, line_id)
    return ([(r.id, r.version, r.status, r.start_date, r.end_date) for r in rows], _count(db, Event))


@pytest.mark.parametrize("case", ["give ending today", "move started cover forward", "shorten to today",
                                  "cancel cover starting today", "confirm"])
def test_midnight_at_the_site_while_saving_a_decision_saves_nothing(db, manager, client, products, cloud,  # noqa: F811
                                                                    monkeypatch, case):
    line = _added(manager, client, cloud if case == "confirm" else products())
    if case == "give ending today":
        act = lambda: _set(manager, db, line, start=TODAY - DAY, end=TODAY)  # noqa: E731
    elif case == "confirm":
        row = _rows(db, line)[0]
        held = {"id": row.id, "version": row.version}
        act = lambda: _step(manager, held, "confirm", start_date=str(TODAY))  # noqa: E731
    else:
        start = TODAY - DAY if case == "shorten to today" else TODAY + DAY
        held = _ok(_set(manager, db, line, start=start, end=TODAY + 10 * DAY))
        if case == "move started cover forward":  # by the commit it has started, and may not move later
            act = lambda: manager.put(f"/api/contracts/direct-cover/{held['id']}", json={  # noqa: E731
                "version": held["version"], "start_date": str(TODAY + 2 * DAY), "end_date": str(TODAY + 10 * DAY),
                "reason": WHY})
        elif case == "shorten to today":
            act = lambda: _step(manager, held, "end", last_day=str(TODAY))  # noqa: E731
        else:  # it starts tomorrow, so ending it today cancels it
            act = lambda: _step(manager, held, "end", last_day=str(TODAY))  # noqa: E731
    before = _state(db, line)
    _midnight(monkeypatch, db, Event, "after_insert", act)
    assert _state(db, line) == before


@pytest.mark.parametrize("covered", [False, True])
def test_midnight_while_a_product_is_added_takes_the_line_back(db, manager, client, cloud, monkeypatch,  # noqa: F811
                                                              covered):
    line = _id()
    if covered:  # the path that asks for nothing
        monkeypatch.setattr(direct_cover, "clashes_of", lambda *_: ["covered"])
        days = [TODAY, TODAY + DAY]
        monkeypatch.setattr(direct_cover, "today_in", lambda zone: days.pop(0))
        response = _add(manager, client, cloud, line)
        assert response.status_code == 409 and response.json() == {"detail": "the day changed"}
    else:
        _midnight(monkeypatch, db, Entitlement, "after_insert", lambda: _add(manager, client, cloud, line))
    db.rollback()
    assert db.get(ClientProduct, line) is None and _rows(db, line) == []


def test_ending_open_cover_keeps_the_new_end_in_the_history(db, manager, client, products):  # noqa: F811
    for start, cancelled in ((TODAY, False), (TODAY + 5 * DAY, True)):
        line = _added(manager, client, products(f"Ended {cancelled}"))
        held = _ok(_set(manager, db, line, start=start))
        _ok(_step(manager, held, "end", last_day=str(TODAY)))
        db.rollback()
        said = db.scalar(select(Event).where(Event.entitlement_id == held["id"], Event.kind == "cover_ended")).detail
        end = None if cancelled else str(TODAY)
        assert (said["end_date"], said["old_end_date"]) == (end, None)
        assert [(row["end_date"], row["old_end_date"], row["cancelled"]) for row in said["lines"]] == [
            (end, None, cancelled)]


@pytest.mark.parametrize("missing", ["contracts.client.read", "contracts.agreement.read"])
def test_the_release_right_alone_reads_and_changes_nothing(db, app, hrflow, staff, missing):  # noqa: F811
    """The answers name clients, distributors and contracts, so both read rights are needed too."""
    who = _signed_in(app, hrflow, dict(MANAGER, permissions=[p for p in MANAGER["permissions"] if p != missing]))
    body = {"version": 1, "reason": "Made-up reason"}
    assert who.get("/api/contracts/waiting").status_code == 403
    assert who.post("/api/contracts/direct-cover", json=body | {
        "id": str(uuid.uuid4()), "line_id": "x", "kind": "free", "start_date": "2026-12-01"}).status_code == 403
    assert who.put("/api/contracts/direct-cover/x", json=body | {"start_date": "2026-12-01"}).status_code == 403
    for step, more in (("end", {"last_day": "2027-01-01"}), ("confirm", {"start_date": "2026-12-01"}), ("refuse", {})):
        assert who.post(f"/api/contracts/direct-cover/x/{step}", json=body | more).status_code == 403


def test_the_client_page_offers_a_manager_what_can_still_be_acted_on(db, manager, officer, client,  # noqa: F811
                                                                     cloud):
    line = _added(officer, client, cloud)
    path = f"/api/contracts/clients/{client.id}/cover"
    assert _ok(officer.get(path))["manage"] is None
    [[row]] = [_ok(manager.get(path))["manage"]]
    assert (row["line_id"], row["today"], row["in_subscription"]) == (line, str(TODAY), True)
    [waits] = row["direct"]
    assert (waits["status"], waits["kind"], waits["start_date"], waits["end_date"]) == (
        "to_confirm", "cloud", str(TODAY), None)
    assert _waiting(manager)[0]["start_date"] == str(TODAY)
    _ok(_step(manager, waits, "refuse"))
    assert _ok(manager.get(path))["manage"][0]["direct"] == []
