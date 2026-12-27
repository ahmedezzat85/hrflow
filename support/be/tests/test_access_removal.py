"""SIGN-4a: HRFlow's access.changed message ends or marks a person's sessions in Support. The message is only a
signal; the truth comes from the renewal. HRFlow is the fake of test_sign_in.py; made-up people and keys only."""
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from platform_kit.messages import Envelope
from platform_kit.service_auth import ServiceVerifier

from app.main import create_app
from app.service import internal
from app.service import sign_in as si
from app.service.models import AppSession, RecordVersion
from tests.test_inbox import HR_PUB, hrflow as hrflow_signer
from tests.test_session_renewal import _change, _row, _signed_in
from tests.test_sign_in import DESK_ONLY, MONA, _settings, hrflow, sign_in  # noqa: F401


@pytest.fixture()
def app(app_engine, sign_in):  # noqa: F811
    verifier = ServiceVerifier("support", {"hrflow-1": ("hrflow", HR_PUB)}, internal.ALLOWED)
    return create_app(_settings(), app_engine, verifier, sign_in=sign_in)


@pytest.fixture()
def v(app, hrflow):  # noqa: F811
    """The person's access version at sign-in. Record versions stay in the shared test database, so each test
    starts above the newest one applied so far."""
    with app.state.sessions() as s:
        newest = s.scalar(select(func.max(RecordVersion.version)).where(RecordVersion.kind == "access"))
    hrflow.access_version = (newest or 0) + 1
    return hrflow.access_version


def _message(version: int, active: bool, person=MONA, record_id=None, **payload) -> Envelope:
    return Envelope(type="access.changed", schema_version=1, producer="hrflow",
                    record_id=record_id or person["public_id"], record_version=version,
                    payload={"person_id": person["public_id"], "active": active, **payload})


def _send(app, envelope: Envelope):
    client = TestClient(app)
    return client.post("/internal/v1/messages", json=envelope.to_dict(), headers=hrflow_signer.headers("support"))


def _sessions(app, person=MONA) -> list[AppSession]:
    with app.state.sessions() as s:
        return list(s.scalars(select(AppSession).where(AppSession.person_id == person["public_id"])
                              .order_by(AppSession.created_at)))


# ---- not active: every session ends -------------------------------------------------------------------------------

def test_a_person_no_longer_active_has_every_session_ended_and_others_keep_theirs(app, hrflow, v):  # noqa: F811
    first, second = _signed_in(app, hrflow), _signed_in(app, hrflow)
    other = _signed_in(app, hrflow, person=DESK_ONLY)
    r = _send(app, _message(v + 1, active=False))
    assert r.status_code == 200 and r.json()["outcome"] == "applied"
    rows = _sessions(app)
    assert len(rows) == 2 and all(row.ended_at is not None and row.renewal_credential == "" for row in rows)
    assert first.get("/api/session").status_code == 401
    assert second.get("/api/session").status_code == 401
    assert hrflow.renewals == []  # ended here, HRFlow is not asked
    assert other.get("/api/session").status_code == 200


# ---- active: marked "must renew" ----------------------------------------------------------------------------------

def test_an_active_person_is_marked_and_the_next_request_asks_hrflow_first(app, hrflow, v):  # noqa: F811
    browser = _signed_in(app, hrflow)
    assert _send(app, _message(v + 1, active=True)).json()["outcome"] == "applied"
    assert _row(app).must_renew_version == v + 1 and _row(app).ended_at is None
    hrflow.access_version, hrflow.renew_permissions = v + 1, ["desk.ticket.read"]
    me = browser.get("/api/session")
    assert me.status_code == 200 and me.json()["permissions"] == ["desk.ticket.read"]
    assert len(hrflow.renewals) == 1 and _row(app).must_renew_version is None
    assert browser.get("/api/session").status_code == 200 and len(hrflow.renewals) == 1


@pytest.mark.parametrize("answer, status", [("ended", 401), ("no_access", 403)])
def test_the_renewal_after_the_mark_ends_the_session_when_hrflow_says_so(app, hrflow, v, answer, status):  # noqa: F811
    browser = _signed_in(app, hrflow)
    _send(app, _message(v + 1, active=True))
    hrflow.renew_answer = answer
    assert browser.get("/api/session").status_code == status
    assert _row(app).ended_at is not None


def test_a_marked_session_is_refused_while_hrflow_cannot_answer_and_kept(app, hrflow, v):  # noqa: F811
    browser = _signed_in(app, hrflow)
    _send(app, _message(v + 1, active=True))
    hrflow.renew_answer = "unavailable"
    r = browser.get("/api/session")
    assert r.status_code == 503 and r.json() == {"detail": "sign-in unavailable"}
    assert _row(app).ended_at is None and _row(app).must_renew_version == v + 1
    hrflow.renew_answer, hrflow.access_version = "token", v + 1
    assert browser.get("/api/session").status_code == 200 and _row(app).must_renew_version is None


def test_a_change_the_token_already_has_marks_nothing(app, hrflow, v):  # noqa: F811
    browser = _signed_in(app, hrflow)  # signed in with access version v
    assert _send(app, _message(v + 0, active=True)).json()["outcome"] == "applied"
    assert _row(app).must_renew_version is None
    assert browser.get("/api/session").status_code == 200 and hrflow.renewals == []


# ---- late, repeated and wrong messages ----------------------------------------------------------------------------

def test_messages_out_of_order_or_repeated_change_nothing(app, hrflow, v):  # noqa: F811
    browser = _signed_in(app, hrflow)
    newer = _message(v + 3, active=True)
    assert _send(app, newer).json()["outcome"] == "applied"
    assert _send(app, newer).json()["outcome"] == "duplicate"
    assert _send(app, _message(v + 2, active=False)).json()["outcome"] == "stale"  # late: the person is active again
    assert _send(app, _message(v + 1, active=True)).json()["outcome"] == "stale"
    row = _row(app)
    assert row.ended_at is None and row.must_renew_version == v + 3
    hrflow.access_version = v + 3
    assert browser.get("/api/session").status_code == 200


def test_a_message_whose_record_is_another_person_is_refused_and_changes_nothing(app, hrflow, v):  # noqa: F811
    _signed_in(app, hrflow)
    r = _send(app, _message(v + 1, active=False, record_id=DESK_ONLY["public_id"]))
    assert r.status_code == 422
    assert _row(app).ended_at is None
    assert _send(app, _message(v + 1, active=False)).json()["outcome"] == "applied"  # not used up by the refusal


@pytest.mark.parametrize("extra", [{"email": "mona@example.test"}, {"permissions": ["desk.ticket.read"]}])
def test_the_message_carries_nothing_but_the_person_and_whether_they_are_active(app, hrflow, v, extra):  # noqa: F811
    _signed_in(app, hrflow)
    body = _message(v + 1, active=False).to_dict()
    body["payload"].update(extra)
    r = TestClient(app).post("/internal/v1/messages", json=body, headers=hrflow_signer.headers("support"))
    assert r.status_code == 422
    assert _row(app).ended_at is None


def test_only_hrflow_s_service_identity_can_send_it(app, hrflow, v):  # noqa: F811
    _signed_in(app, hrflow)
    r = TestClient(app).post("/internal/v1/messages", json=_message(v + 1, active=False).to_dict())
    assert r.status_code == 401 and _row(app).ended_at is None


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


def test_a_renewal_running_at_the_same_moment_does_not_clear_a_newer_mark(app, hrflow, sign_in, v):  # noqa: F811
    """The renewal holds the session row while it asks HRFlow; the message waits for it, then marks the session.
    HRFlow's answer predates the change, so the mark must stay and the next request renews again."""
    browser = _signed_in(app, hrflow)
    _change(app, must_renew_version=v + 1)
    hrflow.access_version = v + 1
    renew = sign_in.hrflow.renew
    outcome: dict = {}

    def deliver():
        outcome["reply"] = _send(app, _message(v + 2, active=True))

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
    assert _row(app).must_renew_version == v + 2 and _row(app).access_version == v + 1
    hrflow.access_version = v + 2
    assert browser.get("/api/session").status_code == 200
    assert len(hrflow.renewals) == 2 and _row(app).must_renew_version is None


def test_the_handler_is_registered_for_access_changed_v1():
    from app.service import inbox

    assert inbox.HANDLERS[("access.changed", 1)] is si.apply_access_change
