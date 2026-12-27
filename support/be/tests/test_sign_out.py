"""SIGN-4b: signing out of Contracts and Support Desk, and signing out everywhere. HRFlow is the fake of
test_sign_in.py; made-up people and keys only."""
import io
import logging
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.service import sign_in as si
from app.service.models import AppSession, AuditLog
from tests.origins import TEST_ORIGIN
from tests.test_session_renewal import _signed_in
from tests.test_sign_in import DESK_ONLY, MONA, app, hrflow, sign_in  # noqa: F401

CHANGE = {"Origin": TEST_ORIGIN}


@pytest.fixture()
def mona():
    """A fresh made-up person per test: sessions stay in the shared test database."""
    return dict(MONA, public_id=str(uuid.uuid4()))


def _live(app, person) -> list[AppSession]:  # noqa: F811
    with app.state.sessions() as s:
        return list(s.scalars(select(AppSession).where(AppSession.person_id == person["public_id"],
                                                       AppSession.ended_at.is_(None))))


def _cleared(response) -> bool:
    return any(h.startswith(f"{si.SESSION_COOKIE}=") and "Max-Age=0" in h
               for h in response.headers.get_list("set-cookie"))


def test_signing_out_ends_the_session_for_both_apps_and_leaves_hrflow_and_other_browsers(app, hrflow, mona):  # noqa: F811
    here, other = _signed_in(app, hrflow, person=mona), _signed_in(app, hrflow, person=mona)
    assert len(_live(app, mona)) == 2
    r = here.post("/api/session/end", headers=CHANGE)
    assert r.status_code == 200 and r.json() == {"signed_out": "apps"}
    assert _cleared(r) and r.headers["cache-control"] == "no-store"
    assert len(_live(app, mona)) == 1
    assert here.get("/api/session").status_code == 401  # Contracts and Support Desk share the session
    assert other.get("/api/session").status_code == 200
    assert [e.get("everywhere") for e in hrflow.ends] == [None]  # HRFlow only ends this session's grant
    assert len(hrflow.grants) == 1


def test_signing_out_works_when_hrflow_does_not_answer(app, hrflow, mona):  # noqa: F811
    here = _signed_in(app, hrflow, person=mona)
    hrflow.end_answer = "unavailable"
    r = here.post("/api/session/end", headers=CHANGE)
    assert r.json() == {"signed_out": "apps"} and _live(app, mona) == []


def test_signing_out_without_a_session_just_clears_the_cookie(app, hrflow, mona):  # noqa: F811
    from tests.test_sign_in import _browser
    r = _browser(app).post("/api/session/end", headers=CHANGE)
    assert r.status_code == 200 and _cleared(r) and hrflow.ends == []


def test_sign_out_needs_the_own_origin(app, hrflow, mona):  # noqa: F811
    here = _signed_in(app, hrflow, person=mona)
    for path in ("/api/session/end", "/api/session/end-everywhere"):
        assert here.post(path, headers={"Origin": "https://evil.example"}).status_code == 403
        assert here.post(path).status_code == 403
    assert len(_live(app, mona)) == 1


def test_signing_out_everywhere_ends_every_session_of_the_person_and_only_theirs(app, hrflow, mona):  # noqa: F811
    here, other = _signed_in(app, hrflow, person=mona), _signed_in(app, hrflow, person=mona)
    desk_only = dict(DESK_ONLY, public_id=str(uuid.uuid4()))
    karim = _signed_in(app, hrflow, person=desk_only)
    r = here.post("/api/session/end-everywhere", headers=CHANGE)
    assert r.status_code == 200 and r.json() == {"signed_out": "everywhere"} and _cleared(r)
    assert [e.get("everywhere") for e in hrflow.ends] == ["1"]
    assert _live(app, mona) == [] and other.get("/api/session").status_code == 401
    assert karim.get("/api/session").status_code == 200 and len(_live(app, desk_only)) == 1
    assert [p["public_id"] for _, p in hrflow.grants.values()] == [desk_only["public_id"]]


@pytest.mark.parametrize("failure", ["unavailable", "down"])
def test_everywhere_says_plainly_when_hrflow_did_not_answer(app, hrflow, failure, mona):  # noqa: F811
    here, other = _signed_in(app, hrflow, person=mona), _signed_in(app, hrflow, person=mona)
    if failure == "down":
        hrflow.raise_error = httpx.ConnectError("made-up: no route")
    else:
        hrflow.end_answer = "unavailable"
    r = here.post("/api/session/end-everywhere", headers=CHANGE)
    assert r.status_code == 200 and r.json() == {"signed_out": "here_only"} and _cleared(r)
    assert here.get("/api/session").status_code == 401  # this browser is signed out first
    hrflow.raise_error, hrflow.end_answer = None, "ok"
    assert other.get("/api/session").status_code == 200  # the others stay, and the screen says so


def test_everywhere_without_a_session_is_401(app, hrflow, mona):  # noqa: F811
    from tests.test_sign_in import _browser
    assert _browser(app).post("/api/session/end-everywhere", headers=CHANGE).status_code == 401
    assert hrflow.ends == []


def test_sign_out_is_audited_and_no_secret_reaches_the_answer_or_the_log(app, hrflow, mona):  # noqa: F811
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logging.getLogger().addHandler(handler)
    root_level = logging.getLogger().level
    logging.getLogger().setLevel(logging.INFO)
    try:
        here = _signed_in(app, hrflow, person=mona)
        session_id = here.cookies.get(si.SESSION_COOKIE)
        credential = next(iter(hrflow.grants))
        r = here.post("/api/session/end-everywhere", headers=CHANGE)
    finally:
        logging.getLogger().removeHandler(handler)
        logging.getLogger().setLevel(root_level)
    logs = stream.getvalue()
    assert "signed out everywhere" in logs
    for secret in (session_id, credential):
        assert secret not in logs and secret not in r.text
    with app.state.sessions() as s:
        row = s.scalars(select(AppSession).where(AppSession.person_id == mona["public_id"])
                        .order_by(AppSession.created_at.desc())).first()
        assert row.renewal_credential == "" and row.ended_at is not None
        audit = s.scalars(select(AuditLog).where(AuditLog.entity_id == str(row.id))
                          .order_by(AuditLog.id.desc())).first()
        assert audit.actor_person_id == mona["public_id"]
        assert credential not in str(audit.changes) and session_id not in str(audit.changes)


def _reasons(app, person) -> list[str | None]:  # noqa: F811
    with app.state.sessions() as s:
        ids = [str(r.id) for r in s.scalars(select(AppSession).where(AppSession.person_id == person["public_id"]))]
        return sorted(a.reason or "" for a in s.scalars(select(AuditLog).where(AuditLog.entity_id.in_(ids),
                                                                              AuditLog.action == "update")))


def _break_credential(app, person) -> None:  # noqa: F811
    from platform_kit import context

    context.set_actor(context.Actor(kind="person", person_id=person["public_id"]))
    with app.state.sessions() as s:
        for row in s.scalars(select(AppSession).where(AppSession.person_id == person["public_id"])):
            row.renewal_credential = "made-up unreadable value"
        s.commit()


@pytest.mark.parametrize("path, kind", [("/api/session/end", "apps"), ("/api/session/end-everywhere", "here_only")])
def test_an_unreadable_credential_still_signs_out_here(app, hrflow, mona, path, kind):  # noqa: F811
    here = _signed_in(app, hrflow, person=mona)
    _break_credential(app, mona)
    r = here.post(path, headers=CHANGE)
    assert r.status_code == 200 and r.json() == {"signed_out": kind} and _cleared(r)
    assert _live(app, mona) == [] and hrflow.ends == []


def test_each_sign_out_is_audited_with_its_own_reason(app, hrflow, mona):  # noqa: F811
    _signed_in(app, hrflow, person=mona).post("/api/session/end", headers=CHANGE)
    assert _reasons(app, mona) == [si.SIGN_OUT_REASON]


def test_everywhere_is_audited_also_when_hrflow_did_not_answer(app, hrflow, mona):  # noqa: F811
    here, _ = _signed_in(app, hrflow, person=mona), _signed_in(app, hrflow, person=mona)
    hrflow.end_answer = "unavailable"
    assert here.post("/api/session/end-everywhere", headers=CHANGE).json() == {"signed_out": "here_only"}
    assert _reasons(app, mona) == [si.EVERYWHERE_REASON]
    hrflow.end_answer = "ok"
    again = _signed_in(app, hrflow, person=mona)
    assert again.post("/api/session/end-everywhere", headers=CHANGE).json() == {"signed_out": "everywhere"}
    assert _reasons(app, mona) == sorted([si.EVERYWHERE_REASON, si.EVERYWHERE_REASON, si.EVERYWHERE_OTHERS_REASON])
