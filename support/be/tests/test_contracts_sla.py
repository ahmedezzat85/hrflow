"""CON-7: SLA policies, support hours and a contract's policy, through the API. Made-up data only.

Tickets come with M9, which stores its own copy of the times: a change here cannot reach them.
"""
import uuid

import pytest
from sqlalchemy import event as sql_event, select, text

from app.contracts.models import Agreement, Event, SlaPolicy, SlaTarget
from app.service.models import AuditLog
from tests.test_clients_page import staff  # noqa: F401  (fixture)
from tests.test_clients_products import client, products  # noqa: F401  (fixtures)
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, READ, WRITE, _new, _ok, _step, officer  # noqa: F401

MANAGE = "contracts.sla.manage"
MANAGER = dict(OTHER, permissions=[READ, WRITE, MANAGE])
SECOND_MANAGER = dict(MANAGER, public_id="5f0c1d2e-0000-4000-8000-00000000c1a9", name="Second Example")
WHY = "Made-up reason"


@pytest.fixture(autouse=True)
def starting_values(owner):  # noqa: F811
    """The policy and hours of the migration, as it leaves them, before and after each test."""
    def reset():
        with owner.begin() as connection:
            connection.execute(text("UPDATE contracts.agreement SET sla_policy_id = NULL"))
            connection.execute(text("DELETE FROM contracts.sla_target WHERE policy_id IN "
                                    "(SELECT id FROM contracts.sla_policy WHERE NOT is_default)"))
            connection.execute(text("DELETE FROM contracts.sla_policy WHERE NOT is_default"))
            connection.execute(text("UPDATE contracts.sla_policy SET name = 'Standard', confirmed_at = NULL, "
                                    "confirmed_by = NULL"))
            for priority, first, solved in (("critical", 60, 480), ("high", 240, 960), ("normal", 480, 2400)):
                connection.execute(text("UPDATE contracts.sla_target SET first_reply_minutes = :first, "
                                        "solution_minutes = :solved WHERE priority = :priority"),
                                   {"first": first, "solved": solved, "priority": priority})
            connection.execute(text("UPDATE contracts.business_calendar SET working_days = '[7,1,2,3,4]', "
                                    "day_start = '09:00', day_end = '17:00', confirmed_at = NULL, confirmed_by = NULL"))

    reset()
    yield
    reset()


@pytest.fixture()
def manager(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


def _times(critical=(30, 240), high=(120, 480), normal=(240, 1440)) -> dict:
    return {name: {"first_reply_minutes": first, "solution_minutes": solved}
            for name, (first, solved) in (("critical", critical), ("high", high), ("normal", normal))}


def _page(browser) -> dict:
    return _ok(browser.get("/api/sla"))


def _named(page, name="Standard") -> dict:
    return next(policy for policy in page["policies"] if policy["name"] == name)


def _add(browser, name="Priority", policy_id=None, **changes):
    body = {"id": policy_id or str(uuid.uuid4()), "name": name, "targets": _times(), "reason": WHY} | changes
    return browser.post("/api/sla/policies", json=body)


def _act(browser, policy, action, **body):
    return browser.post(f"/api/sla/policies/{policy['id']}/{action}",
                        json={"version": policy["version"], "reason": WHY} | body)


def _change(browser, policy, **changes):
    body = {"version": policy["version"], "name": policy["name"], "targets": policy["targets"], "reason": WHY}
    return browser.put(f"/api/sla/policies/{policy['id']}", json=body | changes)


def _choice(version, policy, **changes) -> dict:
    return {"version": version, "policy_id": policy["id"], "policy_version": policy["version"],
            "reason": WHY} | changes


def _events(db, kind) -> list[Event]:
    db.rollback()
    return list(db.scalars(select(Event).where(Event.kind == kind).order_by(Event.at)))


def test_the_starting_values_are_not_confirmed(manager):
    page = _page(manager)
    [standard] = page["policies"]
    assert (standard["name"], standard["is_default"], standard["confirmed"]) == ("Standard", True, None)
    assert standard["targets"] == _times((60, 480), (240, 960), (480, 2400))
    hours = page["hours"]
    assert (hours["working_days"], hours["day_start"], hours["day_end"], hours["time_zone"], hours["confirmed"]) == (
        [7, 1, 2, 3, 4], "09:00:00", "17:00:00", "Africa/Cairo", None)


def test_a_policy_is_added_confirmed_and_loses_the_mark_when_its_times_change(manager, db):
    policy_id = str(uuid.uuid4())
    _ok(_add(manager, policy_id=policy_id))
    page = _ok(_add(manager, policy_id=policy_id))  # the second press
    assert [p["name"] for p in page["policies"]] == ["Standard", "Priority"]
    priority = _named(page, "Priority")
    assert len(_events(db, "sla_changed")) == 1
    confirmed = _named(_ok(_act(manager, priority, "confirm")), "Priority")
    assert confirmed["confirmed"]["by"] is not None
    _ok(_act(manager, priority, "confirm"))  # the second press saves nothing more
    assert len(_events(db, "sla_confirmed")) == 1
    renamed = _named(_ok(_change(manager, confirmed, name="Gold")), "Gold")
    assert renamed["confirmed"] and renamed["version"] > confirmed["version"]
    changed = _named(_ok(_change(manager, renamed, targets=_times(normal=(240, 2000)))), "Gold")
    assert changed["confirmed"] is None and changed["version"] > renamed["version"]
    assert changed["targets"]["normal"]["solution_minutes"] == 2000
    assert _events(db, "sla_changed")[-1].manager_reason == WHY
    reasons = db.scalars(select(AuditLog.reason).where(AuditLog.entity == SlaTarget.__table__.fullname)).all()
    assert WHY in reasons
    answer = _change(manager, renamed, name="Silver")  # read before the last change
    assert answer.status_code == 409 and answer.json()["detail"] == "changed by someone else"


@pytest.mark.parametrize("changes,why,priority", [
    (dict(targets=_times(high=(481, 480))), "first reply longer than solution", "high"),
    (dict(name="  standard "), "name is taken", None),
    (dict(name="   "), "name is needed", None),
    (dict(reason=" "), "reason is needed", None),
])
def test_what_is_refused(manager, db, changes, why, priority):
    answer = _add(manager, **changes)
    assert (answer.status_code, answer.json()) == (422, {"detail": why, "priority": priority})
    db.rollback()
    assert db.scalars(select(SlaPolicy.name)).all() == ["Standard"]


def test_a_first_reply_as_long_as_the_solution_is_allowed_and_zero_is_not(manager):
    _ok(_add(manager, targets=_times(critical=(240, 240))))
    assert _add(manager, "Other", targets=_times(critical=(0, 240))).status_code == 422


def test_a_policy_in_use_is_archived_and_the_contract_keeps_it(manager, officer, db, client, products):  # noqa: F811
    priority = _named(_ok(_add(manager)), "Priority")
    deal = _ok(_new(officer, client, products("A"), agreed=True))
    address = f"/api/agreements/{deal['id']}/sla"
    before = _ok(manager.get(address))
    assert (before["name"], [c["name"] for c in before["choices"]]) == ("Standard", ["Standard", "Priority"])
    body = _choice(before["version"], priority)
    chosen = _ok(manager.put(address, json=body))
    assert (chosen["name"], chosen["archived"]) == ("Priority", False) and chosen["version"] > before["version"]
    _ok(manager.put(address, json=body))  # the second press
    [event] = _events(db, "contract_policy_changed")
    assert (event.agreement_id, event.detail["from_policy"], event.detail["to_policy"]) == (
        deal["id"], "Standard", "Priority")
    assert _named(_page(manager), "Priority")["used_by"] == 1

    standard = _named(_page(manager))
    refused = _act(manager, standard, "archive")
    assert (refused.status_code, refused.json()["detail"]) == (422, "the default policy stays")
    page = _ok(_act(manager, priority, "archive"))
    assert ([p["name"] for p in page["policies"]], page["archived_names"]) == (["Standard"], ["Priority"])
    kept = _ok(manager.get(address))
    assert (kept["name"], kept["archived"], [c["name"] for c in kept["choices"]]) == ("Priority", True, ["Standard"])
    gone = _change(manager, priority | {"version": priority["version"] + 1})
    assert gone.json()["detail"] == "policy is archived"

    back = _ok(manager.put(address, json=_choice(kept["version"], standard)))
    assert back["name"] == "Standard"
    db.rollback()
    assert db.get(Agreement, deal["id"]).sla_policy_id is None  # the default is not stored
    again = manager.put(address, json=_choice(back["version"], priority))
    assert (again.status_code, again.json()["detail"]) == (422, "policy is archived")
    _ok(_add(manager))  # the name is free again


def test_a_contract_changed_meanwhile_or_closed_keeps_its_policy(manager, officer, client, products):  # noqa: F811
    priority = _named(_ok(_add(manager)), "Priority")
    deal = _ok(_new(officer, client, products("A")))
    address = f"/api/agreements/{deal['id']}/sla"
    old = _ok(manager.get(address))["version"]
    lost = _ok(_step(officer, deal, "lost", reason=WHY))
    answer = manager.put(address, json=_choice(old, priority))
    assert answer.status_code == 409
    answer = manager.put(address, json=_choice(lost["version"], priority))
    assert (answer.status_code, answer.json()["detail"]) == (422, "contract is closed")
    assert _ok(manager.get(address))["choices"] == []


def _hours(browser, **changes):
    body = {"version": _page(browser)["hours"]["version"], "working_days": [1, 2, 7], "day_start": "08:00",
            "day_end": "16:30", "reason": WHY}
    return browser.put("/api/sla/hours", json=body | changes)


def test_support_hours_are_changed_and_confirmed(manager, db):
    version = _page(manager)["hours"]["version"]
    confirmed = _ok(manager.post("/api/sla/hours/confirm", json={"version": version, "reason": WHY}))["hours"]
    _ok(manager.post("/api/sla/hours/confirm", json={"version": version, "reason": WHY}))
    assert confirmed["confirmed"] and len(_events(db, "hours_confirmed")) == 1
    changed = _ok(_hours(manager))["hours"]
    assert (changed["working_days"], changed["day_end"], changed["confirmed"]) == ([7, 1, 2], "16:30:00", None)
    assert _events(db, "hours_changed")[-1].detail["day_start"] == "08:00:00"
    assert _hours(manager, version=version).status_code == 409


@pytest.mark.parametrize("changes,why", [
    (dict(working_days=[]), "support days are needed"),
    (dict(working_days=[8]), "support days are needed"),
    (dict(day_start="16:30"), "hours end before they start"),
    (dict(reason=""), "reason is needed"),
])
def test_wrong_support_hours_are_refused(manager, changes, why):
    answer = _hours(manager, **changes)
    assert (answer.status_code, answer.json()["detail"]) == (422, why)


def test_only_a_manager_changes_and_only_who_sees_contracts_reads(
        app, hrflow, staff, officer, client, products):  # noqa: F811
    deal = _ok(_new(officer, client, products("A")))
    looker = _signed_in(app, hrflow, LOOKER)
    for browser in (looker, officer):
        page = _page(browser)
        standard = page["policies"][0]
        _ok(browser.get(f"/api/agreements/{deal['id']}/sla"))
        for answer in (_add(browser), _change(browser, standard), _act(browser, standard, "confirm"),
                       _act(browser, standard, "archive"), _hours(browser),
                       browser.post("/api/sla/hours/confirm", json={"version": 1, "reason": WHY}),
                       browser.put(f"/api/agreements/{deal['id']}/sla",
                                   json=_choice(deal["version"], standard))):
            assert answer.status_code == 403
    nobody = _signed_in(app, hrflow, dict(OTHER, permissions=["contracts.client.read"]))
    assert nobody.get("/api/sla").status_code == 403


def test_unknown_things_are_not_found(manager):
    ghost = {"id": "no-such-policy", "version": 1}
    assert _act(manager, ghost, "confirm").status_code == 404
    assert _act(manager, {"id": "bad%00id", "version": 1}, "archive").status_code == 404
    assert manager.get("/api/agreements/no-such-contract/sla").status_code == 404


def _contract_of(officer, client, products):  # noqa: F811
    deal = _ok(_new(officer, client, products("A")))
    return f"/api/agreements/{deal['id']}/sla"


def test_a_policy_edited_after_the_contract_screen_was_opened_is_not_assigned(
        manager, officer, db, client, products):  # noqa: F811
    priority = _named(_ok(_add(manager)), "Priority")
    address = _contract_of(officer, client, products)
    seen = _ok(manager.get(address))
    _ok(_change(manager, priority, targets=_times(critical=(300, 600))))
    answer = manager.put(address, json=_choice(seen["version"], priority))
    assert answer.status_code == 409
    assert answer.json()["saved_by"] and answer.json()["minutes_ago"] == 0
    assert _events(db, "contract_policy_changed") == []
    assert _ok(manager.get(address))["name"] == "Standard"
    fresh = _named(_page(manager), "Priority")
    _ok(manager.put(address, json=_choice(seen["version"], fresh)))
    [event] = _events(db, "contract_policy_changed")
    standard = _named(_page(manager))
    assert [event.detail[key] for key in ("from_policy_id", "from_policy_version", "to_policy_id",
                                          "to_policy_version")] == [
        standard["id"], standard["version"], fresh["id"], fresh["version"]]


def test_the_audit_keeps_the_true_old_and_new_values(manager, db):
    priority = _named(_ok(_add(manager)), "Priority")

    def last(entity):
        db.rollback()
        return db.scalars(select(AuditLog.changes).where(AuditLog.entity == entity.__table__.fullname)
                          .order_by(AuditLog.id.desc()).limit(1)).one()

    renamed = _named(_ok(_change(manager, priority, name="Gold")), "Gold")
    assert last(SlaPolicy)["name"] == {"old": "Priority", "new": "Gold"}
    changed = _named(_ok(_change(manager, renamed, targets=_times(normal=(240, 2000)))), "Gold")
    assert changed["version"] == renamed["version"] + 1
    assert last(SlaPolicy)["name"] == {"old": "Priority", "new": "Gold"}  # no second, made-up rename
    assert last(SlaTarget)["solution_minutes"] == {"old": 1440, "new": 2000}


@pytest.mark.parametrize("start", ["08:00Z", "08:00+02:00", "08:00:30", "08:00:00.5"])
def test_a_time_with_an_offset_or_seconds_is_refused(manager, db, start):
    for changes in (dict(day_start=start), dict(day_end=start.replace("08", "18")),
                    dict(day_start=start, day_end=start.replace("08", "18"))):
        assert _hours(manager, **changes).status_code == 422
    assert _events(db, "hours_changed") == []


def test_only_the_same_press_again_counts_as_done(manager, app, hrflow, db):  # noqa: F811
    other = _signed_in(app, hrflow, SECOND_MANAGER)
    priority = _named(_ok(_add(manager)), "Priority")
    hours = {"version": _page(manager)["hours"]["version"], "reason": WHY}
    for send in (lambda browser, **body: _act(browser, priority, "confirm", **body),
                 lambda browser, **body: browser.post("/api/sla/hours/confirm", json=hours | body)):
        _ok(send(manager))
        _ok(send(manager))
        assert send(manager, reason="Another made-up reason").status_code == 409
        assert send(other).status_code == 409
    confirmed = _named(_page(manager), "Priority")
    _ok(_act(manager, confirmed, "archive"))
    _ok(_act(manager, confirmed, "archive"))
    assert _act(manager, confirmed, "archive", reason="Another made-up reason").status_code == 409
    assert _act(other, confirmed, "archive").status_code == 409
    answer = _act(manager, priority, "confirm")  # confirmed by this person, then archived
    assert (answer.status_code, answer.json()["detail"]) == (422, "policy is archived")
    assert [len(_events(db, kind)) for kind in ("sla_confirmed", "hours_confirmed", "sla_archived")] == [1, 1, 1]


def test_only_the_same_choice_again_counts_as_done(manager, app, hrflow, officer, db, client, products):  # noqa: F811
    other = _signed_in(app, hrflow, SECOND_MANAGER)
    priority = _named(_ok(_add(manager)), "Priority")
    address = _contract_of(officer, client, products)
    body = _choice(_ok(manager.get(address))["version"], priority)
    _ok(manager.put(address, json=body))
    _ok(manager.put(address, json=body))
    assert manager.put(address, json=body | {"reason": "Another made-up reason"}).status_code == 409
    assert other.put(address, json=body).status_code == 409
    assert len(_events(db, "contract_policy_changed")) == 1


def test_a_choice_on_one_contract_is_no_repeat_for_another_or_for_another_policy_version(
        manager, app, hrflow, officer, db, client, products):  # noqa: F811
    other = _signed_in(app, hrflow, SECOND_MANAGER)
    priority = _named(_ok(_add(manager)), "Priority")
    first, second = (f"/api/agreements/{_ok(_new(officer, client, products(code)))['id']}/sla" for code in "AB")
    version = _ok(manager.get(first))["version"]
    assert _ok(manager.get(second))["version"] == version
    _ok(other.put(second, json=_choice(version, priority)))  # another person assigns B
    assert manager.put(second, json=_choice(version, priority)).status_code == 409
    _ok(manager.put(first, json=_choice(version, priority)))  # the same start version and reason, on A
    assert manager.put(second, json=_choice(version, priority)).status_code == 409
    assert manager.put(first, json=_choice(version, priority, policy_version=99)).status_code == 409
    _ok(manager.put(first, json=_choice(version, priority)))
    assert len(_events(db, "contract_policy_changed")) == 2


def test_the_contract_screen_reads_its_policy_and_the_choices_at_once(
        manager, officer, app, client, products):  # noqa: F811
    priority = _named(_ok(_add(manager)), "Priority")
    address = _contract_of(officer, client, products)
    _ok(manager.put(address, json=_choice(_ok(manager.get(address))["version"], priority)))
    _ok(_act(manager, priority, "archive"))
    read = []

    def note(conn, cursor, statement, *args):
        if "FROM contracts.sla_policy" in statement:
            read.append(statement)

    engine = app.state.sessions.kw["bind"]
    sql_event.listen(engine, "before_cursor_execute", note)
    try:
        answer = _ok(manager.get(address))
    finally:
        sql_event.remove(engine, "before_cursor_execute", note)
    assert (answer["name"], answer["archived"], [c["name"] for c in answer["choices"]]) == (
        "Priority", True, ["Standard"])
    assert len(read) == 1
