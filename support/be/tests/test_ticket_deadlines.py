"""SLA-1 and SLA-2: the two clocks of a ticket, their pauses, targets and notices. Made-up data only.

The support week is Sunday to Thursday, 09:00-17:00 in Cairo (UTC+2 in January). The default targets in minutes are
critical 60 and 480, high 240 and 960, normal 480 and 2400."""
import datetime as dt
from zoneinfo import ZoneInfo

from alembic import command
from sqlalchemy import select

from app.contracts.models import SlaTarget
from app.desk import clocks, notices
from app.desk.models_tickets import Notice, Ticket, TicketClock, TicketEvent, TicketPause
from app.migrate import alembic_config
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_ticket_life import _done, _ticket, _worker
from tests.test_ticket_notices import _about, _count, _say, her, me  # noqa: F401
from tests.test_tickets import AGENT, _open, agent  # noqa: F401

CAIRO = ZoneInfo("Africa/Cairo")


def _now() -> dt.datetime:
    """Read when a test runs: the whole suite takes long enough to turn "nearly due" into "late"."""
    return dt.datetime.now(dt.timezone.utc)


def _at(day: int, hour: int, minute: int = 0) -> dt.datetime:
    """January 2026 in Cairo. The 8th is a Thursday."""
    return dt.datetime(2026, 1, day, hour, minute, tzinfo=CAIRO)


def _calendar(holidays=()) -> clocks.Calendar:
    return clocks.Calendar([7, 1, 2, 3, 4], dt.time(9), dt.time(17), "Africa/Cairo", holidays)


def _clock(target, since, always=False, holidays=(), now=None, **more) -> clocks.Clock:
    return clocks.clock(_calendar(holidays), "solution", target, since, always, now=now or since, **more)


# ---- How time is counted ---------------------------------------------------------------------------------------------

def test_critical_counts_through_the_weekend_and_a_holiday_high_does_not():
    logged = _at(8, 16)  # Thursday, one hour before the day ends
    holiday = [(dt.date(2026, 1, 11), dt.date(2026, 1, 11))]  # the Sunday
    assert _clock(480, logged, always=True, holidays=holiday).due_at == _at(9, 0)
    assert _clock(240, logged, holidays=holiday).due_at == _at(12, 12)  # 1 h Thursday, 3 h Monday
    assert _clock(240, logged).due_at == _at(11, 12)  # without the holiday, on Sunday
    # What has been used, seen on Saturday
    assert _clock(480, logged, always=True, holidays=holiday, now=_at(10, 16)).state == clocks.OVERDUE
    saturday = _clock(240, logged, holidays=holiday, now=_at(10, 16))
    assert (saturday.state, saturday.minutes, saturday.percent) == (clocks.RUNNING, 180, 25)


def test_near_is_the_last_quarter_and_overdue_counts_support_time():
    logged = _at(5, 9)
    assert not _clock(240, logged, now=_at(5, 11, 59)).near(_at(5, 11, 59))
    near = _clock(240, logged, now=_at(5, 12))
    assert (near.near(_at(5, 12)), near.minutes, near.near_at) == (True, 60, _at(5, 12))
    late = _clock(240, logged, now=_at(6, 9, 30))
    assert (late.state, late.minutes, late.due_at) == (clocks.OVERDUE, 270, _at(5, 13))


def test_a_pause_moves_the_deadline_and_an_open_one_leaves_none():
    logged = _at(5, 9)
    ended = [clocks.Pause("client_reply", _at(5, 10), _at(6, 10))]
    assert _clock(240, logged, pauses=ended, now=_at(6, 11)).due_at == _at(6, 13)
    waiting = _clock(240, logged, pauses=[clocks.Pause("client_reply", _at(5, 10), None)], now=_at(7, 11))
    assert (waiting.state, waiting.due_at, waiting.minutes) == (clocks.PAUSED, None, 180)
    after = _clock(240, logged, pauses=[clocks.Pause("remote_access", _at(5, 14), None)], now=_at(7, 11))
    assert (after.state, after.due_at) == (clocks.OVERDUE, _at(5, 13))  # late before it waited


def test_a_stopped_clock_says_met_or_missed_and_not_authorised_is_not_started():
    logged = _at(5, 9)
    assert _clock(60, logged, done_at=_at(5, 10), now=_at(7, 9)).state == clocks.MET
    assert _clock(60, logged, done_at=_at(5, 10, 1), now=_at(7, 9)).state == clocks.MISSED
    assert _clock(60, None, now=logged).state == clocks.NOT_STARTED


# ---- On tickets ------------------------------------------------------------------------------------------------------

def _page(browser, ticket) -> dict:
    return browser.get(f"/api/desk/tickets/{ticket['id']}").json()


def _rows(db, model, ticket):
    db.expire_all()
    return list(db.scalars(select(model).where(model.ticket_id == ticket["id"])))


def test_first_reply_runs_from_first_contact_even_when_typed_later(db, agent, me, client):  # noqa: F811
    ticket = _open(agent, client, priority="critical", first_contact_at=(_now() - dt.timedelta(hours=3)).isoformat())
    first, solution = ticket["clocks"]["first_reply"], ticket["clocks"]["solution"]
    assert (first["state"], ticket["clocks"]["around_the_clock"]) == ("overdue", True)
    assert dt.datetime.fromisoformat(first["due_at"]) < _now()
    assert solution["state"] == "running" and solution["minutes"] >= 479  # from authorisation, not from the call


def test_first_reply_runs_while_waiting_and_a_reply_stops_it(db, agent, me, client):  # noqa: F811
    ticket = _open(agent, client, priority="critical")
    ticket = _done(agent, _done(agent, ticket, "take"), "wait", wait_reason="client_reply", note="Asked")
    assert ticket["clocks"]["first_reply"]["state"] == "running"
    assert (ticket["clocks"]["solution"]["state"], ticket["clocks"]["solution"]["due_at"]) == ("paused", None)
    assert [(p.reason, p.ended_at) for p in _rows(db, TicketPause, ticket)] == [("client_reply", None)]
    assert "waiting" in [line["kind"] for line in ticket["around"]["history"]]
    for _ in range(2):
        assert _say(agent, ticket, "We are looking", channel="client", direction="out",
                    came_by="phone").status_code == 200
    first = _page(agent, ticket)["clocks"]["first_reply"]
    assert (first["state"], first["replied"], first["percent"]) == ("met", True, 100)


def test_work_not_authorised_has_no_solution_clock_unless_critical(db, agent, me, client, products):  # noqa: F811
    ticket = _ticket(db, agent, client, products())  # nothing covers it
    assert ticket["clocks"]["solution"]["state"] == "not_started"
    assert ticket["clocks"]["first_reply"]["state"] == "running"
    ticket = _done(agent, ticket, "priority", priority="critical")
    assert ticket["clocks"]["solution"]["state"] == "running"
    ticket = _done(agent, ticket, "priority", priority="high")
    assert ticket["clocks"]["solution"]["state"] == "not_started"


def test_a_change_of_priority_gives_new_targets_and_keeps_the_old_in_history(db, agent, me, client):  # noqa: F811
    ticket = _open(agent, client, priority="normal")
    started = _rows(db, TicketEvent, ticket)
    assert not [e for e in started if e.kind == "targets"]
    for priority, line, around in (("critical", ("480/2400", "60/480"), True),
                                   ("high", ("60/480", "240/960"), False)):
        ticket = _done(agent, ticket, "priority", priority=priority)
        shown = ticket["around"]["history"][-1]
        assert (shown["kind"], shown["before"], shown["after"]) == ("targets", *line)
        assert ticket["clocks"]["around_the_clock"] is around


def _report(browser, ticket) -> None:
    """A critical ticket is not resolved without its incident report (OPS-3)."""
    saved = browser.put(f"/api/desk/tickets/{ticket['id']}/report",
                        json={"version": 0, "impact": "Down", "cause": "Disk", "fix": "Restart"})
    assert saved.status_code == 200, saved.text


def test_a_reopened_ticket_keeps_its_first_reply_and_goes_on_from_the_time_used(db, agent, me, client, products):  # noqa: F811
    ticket = _done(agent, _ticket(db, agent, client, products(), priority="critical"), "take")
    _report(agent, ticket)
    ticket = _done(agent, ticket, "resolve", note="Restarted the service")
    assert (ticket["clocks"]["solution"]["state"], ticket["clocks"]["first_reply"]["state"]) == ("met", "met")
    assert ticket["clocks"]["first_reply"]["replied"] is False
    row, = _rows(db, TicketClock, ticket)
    stopped = row.first_reply_at
    # Resolved two hours ago, having used one hour.
    ago = _now() - dt.timedelta(hours=2)
    db.get(Ticket, ticket["id"]).authorised_at = ago - dt.timedelta(hours=1)
    row.solved_at, row.solution_due_at = ago, ago + dt.timedelta(hours=7)
    db.commit()
    ticket = _done(agent, _page(agent, ticket), "reopen")
    solution = ticket["clocks"]["solution"]
    assert solution["state"] == "running" and 418 <= solution["minutes"] <= 420
    assert [p.reason for p in _rows(db, TicketPause, ticket)] == ["resolved"]
    assert _rows(db, TicketClock, ticket)[0].first_reply_at == stopped


def test_a_change_of_product_gives_the_new_targets_a_later_policy_does_not(db, agent, me, client, products):  # noqa: F811
    old, new = products(), products("Archive Example")
    ticket = _ticket(db, agent, client, old, priority="critical")
    times = {t.priority: t.solution_minutes for t in db.scalars(select(SlaTarget))}
    target = db.scalar(select(SlaTarget).where(SlaTarget.priority == "critical"))

    def set_to(minutes):
        target.solution_minutes = minutes
        db.commit()

    try:
        set_to(600)
        ticket = _done(agent, ticket, "work_kind", work_kind="request")  # nothing about the targets
        assert ticket["clocks"]["solution"]["minutes"] <= 480
        ticket = _done(agent, ticket, "product", product_id=new)
        assert 590 <= ticket["clocks"]["solution"]["minutes"] <= 600
        assert ticket["around"]["history"][-1]["after"] == "60/600"
    finally:
        set_to(times["critical"])


def test_deadline_notices_go_to_the_owner_or_to_everyone_once(db, agent, her, client):  # noqa: F811
    now = _now()
    late = _open(agent, client, priority="critical", first_contact_at=(now - dt.timedelta(hours=2)).isoformat())
    near = _open(agent, client, priority="critical", title="Near", first_contact_at=(
        now - dt.timedelta(minutes=50)).isoformat())
    for browser in (agent, her):  # nobody owns them
        for ticket, kind in ((late, "deadline_missed"), (near, "deadline_near")):
            found = [r for r in _about(browser, ticket) if r["kind"].startswith("deadline")]
            assert [(r["kind"], r["clock"], r["author"]) for r in found] == [(kind, "first_reply", None)]
    before = _count(her)
    assert _count(her) == before
    _done(agent, near, "take")
    notices.remind(db, AGENT["public_id"], now=now + dt.timedelta(minutes=20))
    db.commit()
    mine = [r["kind"] for r in _about(agent, near) if r["kind"].startswith("deadline")]
    assert sorted(mine) == ["deadline_missed", "deadline_near"]
    notices.remind(db, her_id := db.scalar(select(Notice.person_id).where(
        Notice.ticket_id == near["id"], Notice.person_id != AGENT["public_id"]).limit(1)),
        now=now + dt.timedelta(minutes=20))
    db.commit()
    assert [n.kind for n in _rows(db, Notice, near) if n.person_id == her_id and n.clock] == ["deadline_near"]


def test_the_list_shows_due_and_overdue(db, agent, me, client, products):  # noqa: F811
    _open(agent, client, title="Late", priority="critical", first_contact_at=(_now() - dt.timedelta(hours=2)).isoformat())
    _open(agent, client, title="Running", priority="critical")
    _ticket(db, agent, client, products(), title="Uncovered")
    found = agent.post("/api/desk/tickets/search", json={}).json()
    due = {row["title"]: row["due"] for row in found["rows"]}
    assert [row["title"] for row in found["rows"]][:2] == ["Late", "Running"]
    assert (due["Late"]["state"], due["Late"]["clock"]) == ("late", "first_reply")
    assert (due["Running"]["state"], due["Uncovered"]["clock"]) == ("due", "first_reply")
    assert found["counts"]["overdue"] >= 1
    overdue = agent.post("/api/desk/tickets/search", json={"tab": "overdue"}).json()
    assert "Late" in [row["title"] for row in overdue["rows"]] and overdue["total"] == overdue["counts"]["overdue"]


def test_tickets_already_open_get_their_clocks_from_their_history(db, agent, me, client, products, migrated):  # noqa: F811
    ticket = _done(agent, _ticket(db, agent, client, products(), priority="critical"), "take")
    ticket = _done(agent, ticket, "wait", wait_reason="client_reply", note="Asked")
    ticket = _done(agent, ticket, "open")
    assert _say(agent, ticket, "Done soon", channel="client", direction="out", came_by="phone").status_code == 200
    ticket = _page(agent, ticket)
    _report(agent, ticket)
    ticket = _done(agent, _done(agent, ticket, "resolve", note="Fixed"), "reopen")
    ticket = _done(agent, ticket, "wait", wait_reason="remote_access", note="Asked for access")

    def kept():
        row, = _rows(db, TicketClock, ticket)
        pauses = sorted((p.reason, p.started_at, p.ended_at) for p in _rows(db, TicketPause, ticket))
        return (row.high_first, row.high_solution, row.normal_solution, row.replied, row.solved_at), pauses

    before = kept()
    db.rollback()
    cfg = alembic_config(migrated.owner_url)
    try:
        command.downgrade(cfg, "0012")
    finally:
        command.upgrade(cfg, "head")
    after = kept()
    assert after[0] == before[0]
    assert [p[0] for p in after[1]] == [p[0] for p in before[1]] == ["client_reply", "remote_access", "resolved"]
    assert [p[2] is None for p in after[1]] == [False, True, False]
    assert db.get(Ticket, ticket["id"]).authorised_at is not None
