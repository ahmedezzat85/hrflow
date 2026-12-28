"""SIGN-4a: HRFlow's access.changed message ends or marks a person's sessions in Support. The message is only a
signal; the truth comes from the renewal. HRFlow is the fake of test_sign_in.py; made-up people and keys only."""
import datetime as dt
import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from platform_kit import context
from platform_kit.messages import Envelope
from platform_kit.service_auth import ServiceVerifier

from app.main import create_app
from app.service import internal
from app.service import sign_in as si
from app.service.models import AppSession
from tests.test_inbox import HR_PUB, hrflow as hrflow_signer
from tests.test_sign_in import DESK_ONLY, MONA, _browser, _settings, _sign_in, hrflow, sign_in  # noqa: F401


@pytest.fixture()
def app(app_engine, sign_in):  # noqa: F811
    verifier = ServiceVerifier("support", {"hrflow-1": ("hrflow", HR_PUB)}, internal.ALLOWED)
    return create_app(_settings(), app_engine, verifier, sign_in=sign_in)


def _made_up(person: dict) -> dict:
    """A copy of a made-up person with a public id of its own, so sessions and record versions of other tests (and
    of other test files, which use the same people) never count here."""
    return dict(person, public_id=str(uuid.uuid4()))


@pytest.fixture()
def mona() -> dict:
    return _made_up(MONA)


@pytest.fixture()
def karim() -> dict:
    return _made_up(DESK_ONLY)


@pytest.fixture()
def v(hrflow):  # noqa: F811
    """The person's access version at sign-in. The person is new, so no version was applied for them before."""
    hrflow.access_version = 1
    return hrflow.access_version


def _message(person: dict, version: int, active: bool, record_id=None, **payload) -> Envelope:
    return Envelope(type="access.changed", schema_version=1, producer="hrflow",
                    record_id=record_id or person["public_id"], record_version=version,
                    payload={"person_id": person["public_id"], "active": active, **payload})


def _send(app, envelope: Envelope):
    client = TestClient(app)
    return client.post("/internal/v1/messages", json=envelope.to_dict(), headers=hrflow_signer.headers("support"))


def _signed_in(app, hrflow, person: dict) -> TestClient:  # noqa: F811
    browser = _browser(app)
    _, done = _sign_in(browser, hrflow, person=person)
    assert done.status_code == 302
    return browser


def _sessions(app, person: dict) -> list[AppSession]:
    with app.state.sessions() as s:
        return list(s.scalars(select(AppSession).where(AppSession.person_id == person["public_id"])
                              .order_by(AppSession.created_at)))


def _row(app, person: dict) -> AppSession:
    return _sessions(app, person)[-1]


def _change(app, person: dict, **values) -> None:
    token = context.set_actor(context.Actor(kind="system", service="support"))
    try:
        with app.state.sessions() as s:
            row = s.get(AppSession, _row(app, person).id)
            for k, value in values.items():
                setattr(row, k, value)
            s.commit()
    finally:
        context.reset_actor(token)


# ---- not active: every session ends -------------------------------------------------------------------------------

def test_a_person_no_longer_active_has_every_session_ended_and_others_keep_theirs(  # noqa: F811
        app, hrflow, v, mona, karim):
    first, second = _signed_in(app, hrflow, mona), _signed_in(app, hrflow, mona)
    other = _signed_in(app, hrflow, karim)
    r = _send(app, _message(mona, v + 1, active=False))
    assert r.status_code == 200 and r.json()["outcome"] == "applied"
    rows = _sessions(app, mona)
    assert len(rows) == 2 and all(row.ended_at is not None and row.renewal_credential == "" for row in rows)
    assert first.get("/api/session").status_code == 401
    assert second.get("/api/session").status_code == 401
    assert hrflow.renewals == []  # ended here, HRFlow is not asked
    assert other.get("/api/session").status_code == 200


# ---- active: marked "must renew" ----------------------------------------------------------------------------------

def test_an_active_person_is_marked_and_the_next_request_asks_hrflow_first(app, hrflow, v, mona):  # noqa: F811
    browser = _signed_in(app, hrflow, mona)
    assert _send(app, _message(mona, v + 1, active=True)).json()["outcome"] == "applied"
    assert _row(app, mona).must_renew_version == v + 1 and _row(app, mona).ended_at is None
    hrflow.access_version, hrflow.renew_permissions = v + 1, ["desk.ticket.read"]
    me = browser.get("/api/session")
    assert me.status_code == 200 and me.json()["permissions"] == ["desk.ticket.read"]
    assert len(hrflow.renewals) == 1 and _row(app, mona).must_renew_version is None
    assert browser.get("/api/session").status_code == 200 and len(hrflow.renewals) == 1


@pytest.mark.parametrize("answer, status", [("ended", 401), ("no_access", 403)])
def test_the_renewal_after_the_mark_ends_the_session_when_hrflow_says_so(  # noqa: F811
        app, hrflow, v, answer, status, mona):
    browser = _signed_in(app, hrflow, mona)
    _send(app, _message(mona, v + 1, active=True))
    hrflow.renew_answer = answer
    assert browser.get("/api/session").status_code == status
    assert _row(app, mona).ended_at is not None


def test_a_marked_session_is_refused_while_hrflow_cannot_answer_and_kept(app, hrflow, v, mona):  # noqa: F811
    browser = _signed_in(app, hrflow, mona)
    _send(app, _message(mona, v + 1, active=True))
    hrflow.renew_answer = "unavailable"
    r = browser.get("/api/session")
    assert r.status_code == 503 and r.json() == {"detail": "sign-in unavailable"}
    assert _row(app, mona).ended_at is None and _row(app, mona).must_renew_version == v + 1
    hrflow.renew_answer, hrflow.access_version = "token", v + 1
    assert browser.get("/api/session").status_code == 200 and _row(app, mona).must_renew_version is None


def test_a_change_the_token_already_has_marks_nothing(app, hrflow, v, mona):  # noqa: F811
    browser = _signed_in(app, hrflow, mona)  # signed in with access version v
    assert _send(app, _message(mona, v + 0, active=True)).json()["outcome"] == "applied"
    assert _row(app, mona).must_renew_version is None
    assert browser.get("/api/session").status_code == 200 and hrflow.renewals == []


# ---- late, repeated and wrong messages ----------------------------------------------------------------------------

def test_messages_out_of_order_or_repeated_change_nothing(app, hrflow, v, mona):  # noqa: F811
    browser = _signed_in(app, hrflow, mona)
    newer = _message(mona, v + 3, active=True)
    assert _send(app, newer).json()["outcome"] == "applied"
    assert _send(app, newer).json()["outcome"] == "duplicate"
    late = _message(mona, v + 2, active=False)  # late: the person is active again
    assert _send(app, late).json()["outcome"] == "stale"
    assert _send(app, _message(mona, v + 1, active=True)).json()["outcome"] == "stale"
    row = _row(app, mona)
    assert row.ended_at is None and row.must_renew_version == v + 3
    hrflow.access_version = v + 3
    assert browser.get("/api/session").status_code == 200


def test_a_message_whose_record_is_another_person_is_refused_and_changes_nothing(  # noqa: F811
        app, hrflow, v, mona, karim):
    _signed_in(app, hrflow, mona)
    r = _send(app, _message(mona, v + 1, active=False, record_id=karim["public_id"]))
    assert r.status_code == 422
    assert _row(app, mona).ended_at is None
    assert _send(app, _message(mona, v + 1, active=False)).json()["outcome"] == "applied"  # not used up by the refusal


@pytest.mark.parametrize("extra", [{"email": "mona@example.test"}, {"permissions": ["desk.ticket.read"]}])
def test_the_message_carries_nothing_but_the_person_and_whether_they_are_active(  # noqa: F811
        app, hrflow, v, extra, mona):
    _signed_in(app, hrflow, mona)
    body = _message(mona, v + 1, active=False).to_dict()
    body["payload"].update(extra)
    r = TestClient(app).post("/internal/v1/messages", json=body, headers=hrflow_signer.headers("support"))
    assert r.status_code == 422
    assert _row(app, mona).ended_at is None


def test_only_hrflow_s_service_identity_can_send_it(app, hrflow, v, mona):  # noqa: F811
    _signed_in(app, hrflow, mona)
    r = TestClient(app).post("/internal/v1/messages", json=_message(mona, v + 1, active=False).to_dict())
    assert r.status_code == 401 and _row(app, mona).ended_at is None


# ---- a renewal at the same moment -------------------------------------------------------------------------------

def _waits_for_a_session_lock(app, within: float = 10.0) -> bool:
    """True once the database reports another connection blocked on a lock while locking app_session rows."""
    blocked = text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                   "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock' "
                   "AND query ILIKE '%app_session%' AND query ILIKE '%FOR UPDATE%'")
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        with app.state.sessions() as s:
            if s.execute(blocked).scalar():
                return True
        time.sleep(0.05)
    return False


def test_a_renewal_running_at_the_same_moment_does_not_clear_a_newer_mark(app, hrflow, sign_in, v, mona):  # noqa: F811
    """The renewal holds the session row while it asks HRFlow; the message waits for it, then marks the session.
    HRFlow's answer predates the change, so the mark must stay and the next request renews again."""
    browser = _signed_in(app, hrflow, mona)
    _change(app, mona, must_renew_version=v + 1)
    hrflow.access_version = v + 1
    renew = sign_in.hrflow.renew
    outcome: dict = {}

    def deliver():
        outcome["reply"] = _send(app, _message(mona, v + 2, active=True))

    def renew_while_the_message_arrives(*args, **kwargs):
        answer = renew(*args, **kwargs)  # HRFlow's answer: access version v + 1
        sender = threading.Thread(target=deliver)
        sender.start()
        outcome["waited"] = _waits_for_a_session_lock(app)  # held back by the row lock of this renewal
        outcome["sender"] = sender
        return answer

    sign_in.hrflow.renew = renew_while_the_message_arrives
    try:
        assert browser.get("/api/session").status_code == 200
    finally:
        sign_in.hrflow.renew = renew
    outcome["sender"].join(10)
    assert outcome["waited"] is True
    assert outcome["reply"].json()["outcome"] == "applied"
    assert _row(app, mona).must_renew_version == v + 2 and _row(app, mona).access_version == v + 1
    hrflow.access_version = v + 2
    assert browser.get("/api/session").status_code == 200
    assert len(hrflow.renewals) == 2 and _row(app, mona).must_renew_version is None


# ---- access changed while the person signs in -----------------------------------------------------------------------

def _after_the_exchange(sign_in, do) -> None:  # noqa: F811
    """Runs `do` when HRFlow has answered the exchange and no session exists here yet."""
    exchange = sign_in.hrflow.exchange

    def answered(*args, **kwargs):
        answer = exchange(*args, **kwargs)
        do()
        return answer

    sign_in.hrflow.exchange = answered


def test_a_person_removed_while_signing_in_gets_no_working_session(app, hrflow, sign_in, v, mona):  # noqa: F811
    _after_the_exchange(sign_in, lambda: _send(app, _message(mona, v + 1, active=False)))
    browser = _signed_in(app, hrflow, mona)
    hrflow.renew_answer = "ended"  # as HRFlow answers for an archived person
    assert browser.get("/api/session").status_code == 401
    assert _row(app, mona).ended_at is not None


def test_permissions_changed_while_signing_in_apply_at_the_first_request(app, hrflow, sign_in, v, mona):  # noqa: F811
    _after_the_exchange(sign_in, lambda: _send(app, _message(mona, v + 1, active=True)))
    browser = _signed_in(app, hrflow, mona)
    hrflow.access_version, hrflow.renew_permissions = v + 1, ["desk.ticket.read"]
    assert browser.get("/api/session").json()["permissions"] == ["desk.ticket.read"]
    assert _row(app, mona).must_renew_version is None


def test_a_change_older_than_the_token_does_not_mark_a_new_session(app, hrflow, v, mona):  # noqa: F811
    _send(app, _message(mona, v, active=True))
    _signed_in(app, hrflow, mona)
    assert _row(app, mona).must_renew_version is None


def test_a_message_that_arrives_while_the_session_is_saved_waits_and_then_ends_it(  # noqa: F811
        app, hrflow, v, mona, monkeypatch):
    lock, outcome = si.lock_record_version, {}

    def lock_while_the_message_arrives(*args):
        row = lock(*args)
        outcome["sender"] = threading.Thread(
            target=lambda: outcome.update(reply=_send(app, _message(mona, v + 1, active=False)).json()))
        outcome["sender"].start()
        deadline = time.monotonic() + 10
        blocked = text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                       "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock' AND query ILIKE '%record_version%'")
        while not outcome.get("waited") and time.monotonic() < deadline:
            with app.state.sessions() as s:
                outcome["waited"] = bool(s.execute(blocked).scalar())
            time.sleep(0.05)
        return row

    monkeypatch.setattr(si, "lock_record_version", lock_while_the_message_arrives)
    browser = _signed_in(app, hrflow, mona)
    outcome["sender"].join(10)
    assert outcome["waited"] is True and outcome["reply"]["outcome"] == "applied"
    assert _row(app, mona).ended_at is not None
    assert browser.get("/api/session").status_code == 401


# ---- what a sign-in leaves behind ------------------------------------------------------------------------------------

def test_signing_in_again_ends_only_this_browser_s_old_session(app, hrflow, v, mona):  # noqa: F811
    other = _signed_in(app, hrflow, mona)
    browser = _signed_in(app, hrflow, mona)
    _, done = _sign_in(browser, hrflow, person=mona)
    assert done.status_code == 302
    assert [row.ended_at is not None for row in _sessions(app, mona)] == [False, True, False]
    assert len(hrflow.grants) == 2 and len(hrflow.ends) == 1
    assert browser.get("/api/session").status_code == other.get("/api/session").status_code == 200


def test_signing_in_again_works_when_hrflow_cannot_end_the_old_grant(app, hrflow, v, mona):  # noqa: F811
    browser = _signed_in(app, hrflow, mona)
    hrflow.end_answer = "unavailable"
    _, done = _sign_in(browser, hrflow, person=mona)
    assert done.status_code == 302 and browser.get("/api/session").status_code == 200


def test_a_sign_in_that_fails_after_the_exchange_leaves_no_grant(app, hrflow, v, mona, monkeypatch):  # noqa: F811
    hrflow.audience = "someone-else"
    _, refused = _sign_in(_browser(app), hrflow, person=mona)
    assert refused.status_code == 400 and hrflow.grants == {}
    hrflow.audience = "support"
    _, refused = _sign_in(_browser(app), hrflow, person=dict(mona, permissions=[]))
    assert refused.status_code == 403 and hrflow.grants == {}

    def broken(*args):
        raise RuntimeError("made-up database failure")

    monkeypatch.setattr(si, "lock_record_version", broken)
    with pytest.raises(RuntimeError):
        _sign_in(_browser(app), hrflow, person=mona)
    assert hrflow.grants == {} and _sessions(app, mona) == []


def test_sessions_over_for_30_days_are_deleted_at_a_later_sign_in(app, hrflow, v, mona, karim):  # noqa: F811
    long_ago = dt.datetime.now(dt.timezone.utc) - si.KEEP_OVER
    day = dt.timedelta(days=1)
    kept = []
    for values, stays in ((dict(ended_at=long_ago - day), False), (dict(token_expires_at=long_ago - day), False),
                          (dict(ended_at=long_ago + day), True), (dict(token_expires_at=long_ago + day), True)):
        _signed_in(app, hrflow, mona)
        _change(app, mona, **values)
        if stays:
            kept.append(_row(app, mona).id)
    _signed_in(app, hrflow, karim)
    assert [row.id for row in _sessions(app, mona)] == kept


def test_the_handler_is_registered_for_access_changed_v1():
    from app.service import inbox

    assert inbox.HANDLERS[("access.changed", 1)] is si.apply_access_change
