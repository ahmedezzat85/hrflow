"""OPS-1 and OPS-2: remote sessions and the version recorded from a ticket, through the browser API. Made-up data only."""
import datetime as dt
import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.desk.models import VersionRecord
from app.desk.models_sessions import WorkSession
from app.desk.models_tickets import TicketEvent, TicketMessage
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import pinned_today  # noqa: F401
from tests.test_systems import _clean, _release  # noqa: F401
from tests.test_ticket_life import CAIRO, _done, _read, _refused, _ticket, _worker, me  # noqa: F401
from tests.test_tickets import LOOKER, _cloud, _covered, _has, agent  # noqa: F401

SECOND = dict(LOOKER, public_id="5f0c1d2e-0000-4000-8000-00000000d105",
              permissions=["desk.ticket.read", "desk.ticket.write"])


@pytest.fixture()
def pacs(db, products):  # noqa: F811
    product = products()
    return product, _release(db, product, "8.0"), _release(db, product, "8.1")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _covered_ticket(db, browser, client, product_id, **kw) -> dict:  # noqa: F811
    _covered(db, _has(db, client, product_id))
    return _done(browser, _ticket(db, browser, client, product_id, **kw), "take")


def _url(ticket, tail="sessions") -> str:
    return f"/api/desk/tickets/{ticket['id']}/{tail}"


def _view(browser, ticket) -> dict:
    answer = browser.get(_url(ticket))
    assert answer.status_code == 200, answer.text
    return answer.json()


def _start(browser, ticket, session_id=None, **kw):
    body = {"id": session_id or str(uuid.uuid4()), "tool": "remote_desktop", "agreed": True,
            "no_patient_screens": True} | kw
    return browser.post(_url(ticket), json=body)


def _end(browser, ticket, session_id, summary="Cleared the queue", **kw):
    return browser.post(_url(ticket, f"sessions/{session_id}/end"), json={"summary": summary} | kw)


def _past(browser, ticket, minutes, session_id=None, **kw):
    ended = _now() - dt.timedelta(hours=1)
    body = {"id": session_id or str(uuid.uuid4()), "tool": "phone_only", "summary": "Talked it through",
            "started_at": (ended - dt.timedelta(minutes=minutes)).isoformat(), "ended_at": ended.isoformat()} | kw
    return browser.post(_url(ticket, "sessions/past"), json=body)


def _change(kind, release_id, system_id="") -> dict:
    return {"record_id": str(uuid.uuid4()), "kind": kind, "release_id": release_id, "system_id": system_id}


def _ok(answer) -> dict:
    assert answer.status_code == 200, answer.text
    return answer.json()


def _no(answer, why, status=422):
    assert (answer.status_code, answer.json()["detail"]) == (status, why), answer.text


def _kinds(db, ticket) -> list[str]:
    db.rollback()
    return [e.kind for e in db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket["id"])
                                       .order_by(TicketEvent.created_at))]


def _records(db, ticket) -> list[VersionRecord]:
    db.rollback()
    return list(db.scalars(select(VersionRecord).where(VersionRecord.ticket_id == ticket["id"])))


def test_start_and_end(db, agent, me, client, pacs):  # noqa: F811
    ticket = _covered_ticket(db, agent, client, pacs[0])
    ticket = _done(agent, ticket, "wait", wait_reason="remote_access")
    assert agent.post(_url(ticket), json={"id": str(uuid.uuid4()), "tool": "screen_share",
                                          "agreed": True}).status_code == 422
    assert _start(agent, ticket, agreed=False).status_code == 422
    session_id = str(uuid.uuid4())
    view = _ok(_start(agent, ticket, session_id))
    assert [(s["id"], s["ended_at"], s["mine"]) for s in view["sessions"]] == [(session_id, None, True)]
    assert _read(agent, ticket)["status"] == "open"  # no longer waiting
    assert len(_ok(_start(agent, ticket, session_id))["sessions"]) == 1  # a second press
    _no(_end(agent, ticket, session_id, summary="  "), "a summary is needed")

    view = _ok(_end(agent, ticket, session_id))
    assert view["sessions"][0]["summary"] == "Cleared the queue" and view["sessions"][0]["ended_at"]
    events = _kinds(db, ticket)
    _ok(_end(agent, ticket, session_id))  # a second press
    _no(_end(agent, ticket, session_id, summary="Something else"), "session already ended")
    assert _kinds(db, ticket) == events
    assert events.count("session_started") == events.count("session_ended") == 1
    notes = db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket["id"],
                                                   TicketMessage.channel == "team")).all()
    assert [n.text for n in notes] == ["Cleared the queue"]


def test_one_running_timer_for_a_person(db, app, hrflow, agent, me, client, pacs):  # noqa: F811
    first = _covered_ticket(db, agent, client, pacs[0])
    second = _done(agent, _ticket(db, agent, client, pacs[0]), "take")
    session_id = str(uuid.uuid4())
    _ok(_start(agent, first, session_id))
    _no(_start(agent, first), "a session is already running")
    _no(_start(agent, second), "a session is already running")
    assert _view(agent, second)["running_elsewhere"] == {"id": first["id"], "name": first["number"]}

    other = _signed_in(app, hrflow, SECOND)
    _worker(db, SECOND["public_id"], "Second Engineer")
    _ok(_start(other, second))  # someone else's timer is their own

    db.rollback()
    db.add(WorkSession(id=str(uuid.uuid4()), ticket_id=second["id"], engineer_id=me, tool="phone_only",
                       started_at=_now(), created_by=me))
    with pytest.raises(IntegrityError):  # the database holds it too
        db.commit()
    db.rollback()
    with pytest.raises(ProgrammingError):  # and no session is deleted
        db.execute(text("DELETE FROM desk.work_session"))
    db.rollback()


def test_a_forgotten_timer(db, agent, me, client, pacs):  # noqa: F811
    ticket = _covered_ticket(db, agent, client, pacs[0])
    session_id = str(uuid.uuid4())
    _ok(_start(agent, ticket, session_id))
    _done(agent, ticket, "resolve", note="Fixed")  # ending stays possible whatever became of the ticket
    started, ended = _now() - dt.timedelta(hours=20), _now() - dt.timedelta(hours=18)
    _no(_end(agent, ticket, session_id, ended_at=(_now() + dt.timedelta(hours=1)).isoformat()),
        "time is later than now")
    _no(_end(agent, ticket, session_id, started_at=started.isoformat(),
             ended_at=(started - dt.timedelta(minutes=1)).isoformat()), "end is before start")
    view = _ok(_end(agent, ticket, session_id, started_at=started.isoformat(), ended_at=ended.isoformat()))
    assert view["total_seconds"] == 7200
    moved = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket["id"],
                                                 TicketEvent.kind == "session_times")).one()
    assert moved.detail["to"].startswith(started.isoformat()[:16]) and moved.detail["from"]


def test_corrected_times_keep_the_old_ones(db, agent, me, client, pacs):  # noqa: F811
    ticket = _covered_ticket(db, agent, client, pacs[0])
    session = _ok(_past(agent, ticket, 30))["sessions"][0]
    ended = dt.datetime.fromisoformat(session["ended_at"].replace("Z", "+00:00"))
    body = {"version": session["version"], "started_at": (ended - dt.timedelta(minutes=45)).isoformat(),
            "ended_at": ended.isoformat()}
    url = _url(ticket, f"sessions/{session['id']}")
    view = _ok(agent.put(url, json=body))
    assert view["total_seconds"] == 45 * 60
    _ok(agent.put(url, json=body))  # a second press
    assert _kinds(db, ticket).count("session_times") == 1
    stale = agent.put(url, json=body | {"started_at": (ended - dt.timedelta(minutes=50)).isoformat()})
    assert stale.status_code == 409
    _no(agent.put(url, json=body | {"version": view["sessions"][0]["version"],
                                    "started_at": (ended + dt.timedelta(minutes=1)).isoformat()}),
        "end is before start")


def test_total_over_several_sessions(db, agent, me, client, pacs):  # noqa: F811
    ticket = _covered_ticket(db, agent, client, pacs[0])
    session_id = str(uuid.uuid4())
    for minutes, given in ((25, session_id), (35, None)):
        _ok(_past(agent, ticket, minutes, given))
    running = _ok(_start(agent, ticket))
    assert (len(running["sessions"]), running["total_seconds"]) == (3, 3600)


def test_work_may_not_start(db, agent, me, client, pacs):  # noqa: F811
    ticket = _done(agent, _ticket(db, agent, client, pacs[0]), "take")  # no cover: not covered
    assert _view(agent, ticket)["may_start"] is False
    _no(_start(agent, ticket), "work may not start")
    _no(_past(agent, ticket, 10), "work may not start")
    ticket = _done(agent, ticket, "priority", priority="critical")  # critical work never waits for cover
    assert _view(agent, ticket)["may_start"] is True
    _ok(_start(agent, ticket))


def test_who_and_when(db, app, hrflow, agent, me, client, pacs):  # noqa: F811
    _covered(db, _has(db, client, pacs[0]))
    ticket = _ticket(db, agent, client, pacs[0])
    _no(_start(agent, ticket), "not possible in this status")  # taken first
    looker = _signed_in(app, hrflow, LOOKER)
    assert _view(looker, ticket)["sessions"] == []
    for answer in (_start(looker, ticket), _past(looker, ticket, 5), _end(looker, ticket, str(uuid.uuid4())),
                   looker.post(_url(ticket, "version"), json=_change("first_installation", pacs[2]))):
        assert answer.status_code == 403, answer.text
    ticket = _done(agent, ticket, "close", close_reason="not_our_work")
    _no(_start(agent, ticket), "ticket is closed")
    _no(_past(agent, ticket, 5), "ticket is closed")


def test_an_upgrade_is_not_resolved_without_a_version_record(db, agent, me, client, pacs):  # noqa: F811
    product, old, new = pacs
    ticket = _covered_ticket(db, agent, client, product, work_kind="upgrade")
    _refused(agent, ticket, "resolve", "a version record is needed", note="Upgraded")
    _refused(agent, ticket, "close", "a version record is needed", close_reason="solved")
    assert _read(agent, ticket)["status"] == "open"
    assert _view(agent, ticket)["versions"]["missing"] is True

    first = _change("first_installation", old)
    view = _ok(agent.post(_url(ticket, "version"), json=first))
    _ok(agent.post(_url(ticket, "version"), json=first))  # a second press
    assert len(_records(db, ticket)) == 1
    assert view["versions"]["missing"] is False and view["versions"]["systems"][0]["number"] == "8.0"
    assert _done(agent, ticket, "resolve", note="Upgraded")["status"] == "resolved"


def test_upgrade_and_rollback_from_the_end_of_a_session(db, agent, me, client, pacs):  # noqa: F811
    product, old, new = pacs
    ticket = _covered_ticket(db, agent, client, product, work_kind="upgrade")
    system = _ok(agent.post(_url(ticket, "version"), json=_change("first_installation", old)))["versions"]["systems"][0]
    session_id = str(uuid.uuid4())
    _ok(_start(agent, ticket, session_id))
    up = _change("upgrade", new, system["id"])
    view = _ok(_end(agent, ticket, session_id, change=up))
    assert view["versions"]["systems"][0]["number"] == "8.1"
    _ok(_end(agent, ticket, session_id, change=up))
    assert len(_records(db, ticket)) == 2

    session_id = str(uuid.uuid4())
    _ok(_start(agent, ticket, session_id))
    _no(_end(agent, ticket, session_id, change=_change("upgrade", old, system["id"])), "upgrade is not higher")
    assert _view(agent, ticket)["sessions"][-1]["ended_at"] is None  # nothing of a refused end is kept
    view = _ok(_end(agent, ticket, session_id, change=_change("downgrade", old, system["id"])))
    assert view["versions"]["systems"][0]["number"] == "8.0"
    assert sorted(r.kind for r in _records(db, ticket)) == ["downgrade", "first_installation", "upgrade"]


def test_a_cloud_product_has_no_version(db, agent, me, client, pacs):  # noqa: F811
    product, old, _ = pacs
    _cloud(db, product)
    ticket = _covered_ticket(db, agent, client, product, work_kind="upgrade")
    assert _view(agent, ticket)["versions"] is None
    _no(agent.post(_url(ticket, "version"), json=_change("first_installation", old)), "the product has no version")
    assert _done(agent, ticket, "resolve", note="Done")["status"] == "resolved"


def test_a_resolved_ticket_cannot_become_an_upgrade_without_a_record(db, agent, me, client, pacs):  # noqa: F811
    ticket = _covered_ticket(db, agent, client, pacs[0])
    ticket = _done(agent, ticket, "resolve", note="Fixed")
    _refused(agent, ticket, "work_kind", "a version record is needed", work_kind="upgrade")
    assert _read(agent, ticket)["work_kind"] == "problem"
