"""SIGN-3b: Support renews its sessions at HRFlow and records the last real action. HRFlow is the fake of
test_sign_in.py. Made-up people and keys only; nothing talks to Google or a real HRFlow."""
import dataclasses
import datetime as dt
import io
import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from platform_kit import context
from platform_kit.logs import configure_logging

from app.service import sign_in as si
from app.service.models import AppSession, AuditLog
from tests.test_sign_in import (HRFLOW, MONA, SUPPORT, _browser, _latest, _sign_in, app, hrflow,  # noqa: F401
                                sign_in)

UTC = dt.timezone.utc


def _now() -> dt.datetime:
    return dt.datetime.now(UTC)


def _change(app, **values) -> None:
    token = context.set_actor(context.Actor(kind="system", service="support"))
    try:
        with app.state.sessions() as s:
            row = _latest(s)
            for k, v in values.items():
                setattr(row, k, v)
            s.commit()
    finally:
        context.reset_actor(token)


def _row(app) -> AppSession:
    with app.state.sessions() as s:
        return _latest(s)


def _signed_in(app, hrflow, person=MONA) -> TestClient:
    browser = _browser(app)
    _, done = _sign_in(browser, hrflow, person=person)
    assert done.status_code == 302
    return browser


def _due(app, left=dt.timedelta(minutes=4)) -> None:
    _change(app, token_expires_at=_now() + left)


# ---- when it renews ---------------------------------------------------------------------------------------------

def test_a_token_with_more_than_5_minutes_left_is_not_renewed(app, hrflow):
    browser = _signed_in(app, hrflow)
    assert browser.get("/api/session").status_code == 200
    assert hrflow.renewals == []


def test_a_token_with_under_5_minutes_left_is_renewed_and_the_new_permissions_apply(app, hrflow):
    browser = _signed_in(app, hrflow)
    before = _row(app)
    _due(app)
    hrflow.renew_permissions = ["contracts.client.read"]
    hrflow.access_version = 8
    me = browser.get("/api/session")
    assert me.status_code == 200
    assert me.json() == {
        "name": "Mona Example",
        "permissions": ["contracts.client.read"],
        "hrflow_areas": ["finance", "hr"],
        "hrflow_url": HRFLOW,
    }
    assert len(hrflow.renewals) == 1
    after = _row(app)
    assert after.token_expires_at > _now() + dt.timedelta(minutes=55)
    assert after.access_version == 8 and after.permissions == ["contracts.client.read"]
    assert after.renewal_credential == before.renewal_credential  # the credential is not replaced
    assert browser.get("/api/contracts/items/c-1").status_code == 403  # the old Contracts permission is gone
    assert len(hrflow.renewals) == 1  # the new token is good for an hour


def test_changed_hrflow_areas_arrive_with_a_renewal(app, hrflow):
    browser = _signed_in(app, hrflow)
    assert browser.get("/api/session").json()["hrflow_areas"] == ["finance", "hr"]
    _due(app)
    hrflow.renew_areas = ["hr", "payroll"]
    assert browser.get("/api/session").json()["hrflow_areas"] == ["hr", "payroll"]
    assert _row(app).hrflow_areas == ["hr", "payroll"] and len(hrflow.renewals) == 1


def test_a_token_that_has_run_out_is_renewed_instead_of_signing_out(app, hrflow):
    browser = _signed_in(app, hrflow)
    _change(app, token_expires_at=_now() - dt.timedelta(hours=3))
    assert browser.get("/api/session").status_code == 200
    assert len(hrflow.renewals) == 1 and _row(app).ended_at is None


def test_a_session_marked_must_renew_is_renewed_at_once_and_a_newer_mark_stays(app, hrflow):
    browser = _signed_in(app, hrflow)
    _change(app, must_renew_version=8)
    hrflow.access_version = 8
    assert browser.get("/api/session").status_code == 200
    assert len(hrflow.renewals) == 1 and _row(app).must_renew_version is None
    _change(app, must_renew_version=10)
    hrflow.access_version = 9  # HRFlow's answer predates the newer change
    assert browser.get("/api/session").status_code == 200
    assert _row(app).must_renew_version == 10
    assert browser.get("/api/session").status_code == 200
    assert len(hrflow.renewals) == 3  # renewed again, as the mark is still there


# ---- the four answers -------------------------------------------------------------------------------------------

def test_session_ended_at_hrflow_ends_this_session_with_401_signed_out(app, hrflow):
    browser = _signed_in(app, hrflow)
    _due(app)
    hrflow.renew_answer = "ended"
    r = browser.get("/api/session")
    assert r.status_code == 401 and r.json() == {"detail": "signed out"}
    row = _row(app)
    assert row.ended_at is not None and row.renewal_credential == ""
    assert browser.get("/api/session").status_code == 401
    assert len(hrflow.renewals) == 1  # an ended session does not ask again


def test_no_app_permission_left_ends_this_session_with_403_no_access(app, hrflow):
    browser = _signed_in(app, hrflow)
    _due(app)
    hrflow.renew_answer = "no_access"
    r = browser.get("/api/contracts/items/c-1")
    assert r.status_code == 403 and r.json() == {"detail": "no access"}
    assert _row(app).ended_at is not None
    assert browser.get("/api/session").status_code == 401


@pytest.mark.parametrize("failure", ["unavailable", "unreachable"])
def test_hrflow_unavailable_continues_until_the_token_runs_out_then_503_and_the_session_is_kept(app, hrflow, failure):
    browser = _signed_in(app, hrflow)
    _due(app)
    if failure == "unavailable":
        hrflow.renew_answer = "unavailable"
    else:
        hrflow.raise_error = httpx.ConnectError("made-up: no route")
    assert browser.get("/api/session").status_code == 200  # still valid: continues with what it had
    _change(app, token_expires_at=_now() - dt.timedelta(seconds=1))
    r = browser.get("/api/contracts/items/c-1")
    assert r.status_code == 503 and r.json() == {"detail": "sign-in unavailable"}
    assert _row(app).ended_at is None
    hrflow.renew_answer, hrflow.raise_error = "token", None
    assert browser.get("/api/contracts/items/c-1").json() == {"id": "c-1"}  # continues once HRFlow is back


def test_a_token_that_runs_out_while_hrflow_is_asked_gives_503_and_the_session_is_kept(app, hrflow, sign_in):
    browser = _signed_in(app, hrflow)
    expires = _now() + dt.timedelta(minutes=1)
    _change(app, token_expires_at=expires)
    hrflow.renew_answer = "unavailable"
    # every reading before HRFlow is asked is still in time; every reading after it is past the expiry
    before, after = expires - dt.timedelta(seconds=5), expires + dt.timedelta(seconds=1)
    app.state.sign_in = dataclasses.replace(sign_in, clock=lambda: after if hrflow.renewals else before)
    r = browser.get("/api/session")
    assert r.status_code == 503 and r.json() == {"detail": "sign-in unavailable"}
    assert len(hrflow.renewals) == 1 and _row(app).ended_at is None


def test_a_session_marked_must_renew_gets_503_while_hrflow_is_unavailable(app, hrflow):
    browser = _signed_in(app, hrflow)
    _change(app, must_renew_version=8)  # the token itself is good for almost an hour
    hrflow.renew_answer = "unavailable"
    r = browser.get("/api/session")
    assert r.status_code == 503 and r.json() == {"detail": "sign-in unavailable"}
    assert _row(app).ended_at is None and _row(app).must_renew_version == 8
    hrflow.renew_answer, hrflow.access_version = "token", 8
    assert browser.get("/api/session").status_code == 200 and _row(app).must_renew_version is None


def test_a_renewed_token_for_another_grant_ends_the_session(app, hrflow):
    browser = _signed_in(app, hrflow)
    _change(app, grant_id="g-someone-else")
    _due(app)
    assert browser.get("/api/session").status_code == 401
    assert _row(app).ended_at is not None


def test_a_renewed_token_hrflow_did_not_sign_keeps_the_session_until_it_runs_out(app, hrflow, monkeypatch):
    browser = _signed_in(app, hrflow)
    _due(app)
    monkeypatch.setattr(hrflow, "audience", "contracts")  # a token for another service is refused
    assert browser.get("/api/session").status_code == 200
    assert _row(app).ended_at is None


# ---- one renewal at a time --------------------------------------------------------------------------------------

def _together(app, browser, n=20, background=False):
    cookies = dict(browser.cookies)
    results, barrier = [], threading.Barrier(n)
    headers = {si.BACKGROUND_HEADER: "1"} if background else {}

    def one():
        client = TestClient(app, base_url=SUPPORT, follow_redirects=False, cookies=cookies)
        barrier.wait()
        results.append(client.get("/api/session", headers=headers).status_code)

    threads = [threading.Thread(target=one) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    return results


def test_20_requests_at_once_cause_one_renewal(app, hrflow):
    browser = _signed_in(app, hrflow)
    _due(app)
    hrflow.renew_delay = 0.3
    assert _together(app, browser) == [200] * 20
    assert len(hrflow.renewals) == 1


@pytest.mark.parametrize("left", [dt.timedelta(minutes=4), -dt.timedelta(seconds=1)])
def test_20_requests_at_once_while_hrflow_is_unavailable_make_one_attempt_and_the_next_request_recovers(
        app, hrflow, left, monkeypatch):
    browser = _signed_in(app, hrflow)
    _due(app, left)
    hrflow.renew_answer = "unavailable"
    joined, all_joined, lock = [], threading.Event(), threading.Lock()
    join = si._join_flight

    def counted_join(row_id):
        flight = join(row_id)
        with lock:
            joined.append(flight)
            if len(joined) == 20:
                all_joined.set()
        return flight

    monkeypatch.setattr(si, "_join_flight", counted_join)
    hrflow.renew_gate = all_joined  # HRFlow answers only once all 20 wait on the same renewal
    expected = 200 if left > dt.timedelta(0) else 503
    assert _together(app, browser) == [expected] * 20
    assert sum(leading for _, leading in joined) == 1
    hrflow.renew_gate = None
    assert len(hrflow.renewals) == 1
    assert si._flights == {}  # nothing is kept per session after a renewal
    hrflow.renew_answer = "token"
    assert browser.get("/api/session").status_code == 200
    assert len(hrflow.renewals) == 2 and _row(app).token_expires_at > _now() + dt.timedelta(minutes=55)


def test_one_renewal_also_between_processes(app, hrflow, monkeypatch):
    """Each request leads its own renewal here, as if each ran in another process: the row lock still lets one
    renew."""
    browser = _signed_in(app, hrflow)
    _due(app)
    hrflow.renew_delay = 0.3
    monkeypatch.setattr(si, "_join_flight", lambda row_id: (si._Flight(), True))
    assert _together(app, browser, n=5) == [200] * 5
    assert len(hrflow.renewals) == 1


# ---- last action ------------------------------------------------------------------------------------------------

def _at(app, sign_in, when):
    app.state.sign_in = dataclasses.replace(sign_in, clock=lambda: when)


def test_the_last_action_is_saved_at_most_once_a_minute_and_a_background_refresh_does_not_count(app, hrflow, sign_in):
    browser = _signed_in(app, hrflow)
    start = _row(app).last_action_at
    _at(app, sign_in, start + dt.timedelta(seconds=30))
    assert browser.get("/api/session").status_code == 200
    assert _row(app).last_action_at == start  # under a minute: not saved again
    _at(app, sign_in, start + dt.timedelta(seconds=90))
    assert browser.get("/api/session", headers={si.BACKGROUND_HEADER: "1"}).status_code == 200
    assert _row(app).last_action_at == start  # a background refresh is not an action
    assert browser.get("/api/session").status_code == 200
    assert _row(app).last_action_at == start + dt.timedelta(seconds=90)


def test_20_requests_at_once_save_the_last_action_once(app, hrflow, app_engine):
    from sqlalchemy import event

    browser = _signed_in(app, hrflow)
    _change(app, last_action_at=_now() - dt.timedelta(minutes=5))
    writes = []

    def count(conn, cursor, statement, *args):
        if statement.lstrip().upper().startswith("UPDATE SERVICE.APP_SESSION"):
            writes.append(statement)

    event.listen(app_engine, "before_cursor_execute", count)
    try:
        assert _together(app, browser) == [200] * 20
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
    assert len(writes) == 1 and hrflow.renewals == []
    assert _now() - _row(app).last_action_at < dt.timedelta(seconds=30)


def test_each_renewal_sends_the_last_action_and_a_background_renewal_does_not_move_it(app, hrflow, sign_in):
    browser = _signed_in(app, hrflow)
    acted = _row(app).last_action_at
    later = acted + dt.timedelta(minutes=10)
    _at(app, sign_in, later)
    _change(app, token_expires_at=later + dt.timedelta(minutes=2))
    assert browser.get("/api/session", headers={si.BACKGROUND_HEADER: "1"}).status_code == 200
    (sent,) = hrflow.renewals
    assert sent["last_action_at"] == str(int(acted.timestamp()))
    assert _row(app).last_action_at == acted
    _change(app, token_expires_at=later + dt.timedelta(minutes=2))
    assert browser.get("/api/session").status_code == 200
    assert hrflow.renewals[1]["last_action_at"] == str(int(later.timestamp()))


def test_20_background_requests_at_once_renew_once_and_do_not_move_the_last_action(app, hrflow):
    browser = _signed_in(app, hrflow)
    _change(app, last_action_at=_now() - dt.timedelta(minutes=30))
    acted = _row(app).last_action_at
    _due(app)
    assert _together(app, browser, background=True) == [200] * 20
    assert len(hrflow.renewals) == 1 and _row(app).last_action_at == acted


# ---- secrets and audit ------------------------------------------------------------------------------------------

def test_the_renewal_credential_and_tokens_never_reach_the_browser_or_the_log(app, hrflow, sign_in):
    stream = io.StringIO()
    configure_logging("support-test", "DEBUG", stream)
    browser = _signed_in(app, hrflow)
    replies = []
    for answer in ("token", "unavailable", "ended"):
        _due(app)
        hrflow.renew_answer = answer
        r = browser.get("/api/session")
        replies.append(r.text + json.dumps(dict(r.headers)))
    first, renewed = hrflow.issued
    credential = first["refresh_token"]
    tokens = [first["access_token"], renewed["access_token"]]
    assert renewed["refresh_token"] == credential and hrflow.renewals[0]["refresh_token"] == credential
    logs = stream.getvalue()
    # positive control: the renewal's own log lines are there
    assert '"session_renewed"' in logs and '"renewal_unavailable"' in logs and '"session_end"' in logs
    for secret in [credential, *tokens]:
        assert secret not in stream.getvalue()
        assert all(secret not in reply for reply in replies)
    with app.state.sessions() as s:
        rows = [json.dumps({c.name: str(getattr(r, c.name)) for c in AppSession.__table__.columns})
                for r in s.scalars(select(AppSession))]
        audit = [json.dumps(a.changes) for a in s.scalars(select(AuditLog))]
    assert all(credential not in r for r in rows + audit)


def test_a_permission_change_at_renewal_is_audited_with_the_person_and_last_action_is_not(app, hrflow, sign_in):
    browser = _signed_in(app, hrflow)
    row_id = _row(app).id
    _due(app)
    hrflow.renew_permissions = ["desk.ticket.read"]
    assert browser.get("/api/session").status_code == 200
    _at(app, sign_in, _now() + dt.timedelta(minutes=2))
    assert browser.get("/api/session").status_code == 200
    with app.state.sessions() as s:
        entries = list(s.scalars(select(AuditLog).where(AuditLog.entity_id == row_id, AuditLog.action == "update")))
    assert len(entries) == 1
    (entry,) = entries
    assert entry.actor_kind == "person" and entry.actor_person_id == MONA["public_id"]
    assert set(entry.changes) == {"permissions"}
