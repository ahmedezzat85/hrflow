"""Access changed at the same moment as a sign-in to Support: either the exchange sees the change, or the change sees
the new grant and sends `access.changed`. Row locks decide this, so it runs on a throwaway PostgreSQL database; made-up
data only."""
import hashlib
import os
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

pytest.importorskip("platform_kit")

from test_sign_in_codes import RETURN, _pkce, link_on  # noqa: E402,F401

ACTOR = {"email": "made-up.admin@hrflow.test", "uid": -1}


@pytest.fixture()
def pg(link_on, monkeypatch):  # noqa: F811
    admin = os.environ.get("HRFLOW_TEST_PG_ADMIN_URL")
    if not admin:
        pytest.skip("set HRFLOW_TEST_PG_ADMIN_URL to a local test PostgreSQL to run this")
    from config import Config
    from db import Base
    from platform_link import access_changed

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    monkeypatch.setattr(access_changed, "deliver", lambda ids: None)
    name = f"hrflow_access_race_{uuid.uuid4().hex[:8]}"
    admin_engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(admin.rsplit("/", 1)[0] + f"/{name}", connect_args={"options": "-c lock_timeout=20000"})
    try:
        Base.metadata.create_all(engine)
        yield sessionmaker(bind=engine, autoflush=False)
    finally:
        engine.dispose()
        with admin_engine.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()


def _person_with_code(make):
    """Returns (user id, form of the exchange request) for a made-up person with an app role and an unused code."""
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
    from models_db import AuthSessionDB, UserDB
    from platform_link.models import AppSignInCode

    verifier, challenge = _pkce()
    code, now = secrets.token_urlsafe(24), datetime.utcnow()
    with make() as db:
        user = UserDB(email="race@hrflow.test", name="Made Up Race")
        role = RoleDB(name="Made-up app role", area="apps")
        other = RoleDB(name="Made-up HRFlow role", area="hrflow")
        perm = PermissionDB(key="desk.ticket.read")
        db.add_all([user, role, other, perm])
        db.flush()
        db.add_all([RolePermissionDB(role_id=role.id, permission_id=perm.id),
                    UserRoleDB(user_id=user.id, role_id=role.id, area="apps"),
                    UserRoleDB(user_id=user.id, role_id=other.id, area="hrflow"),
                    AuthSessionDB(id="s" * 32, user_id=user.id, created_at=now, last_refreshed_at=now,
                                  absolute_expires_at=now + timedelta(days=1))])
        db.flush()
        db.add(AppSignInCode(code_hash=hashlib.sha256(code.encode()).hexdigest(), service="support", user_id=user.id,
                             auth_session_id="s" * 32, redirect_uri=RETURN, code_challenge=challenge,
                             code_challenge_method="S256", created_at=now, expires_at=now + timedelta(seconds=60)))
        db.commit()
        uid = user.id
    return uid, urlencode(dict(grant_type="authorization_code", code=code, redirect_uri=RETURN, code_verifier=verifier,
                               client_id="support"))


def _someone_waits_for_a_lock(make, within=10.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        with make() as db:
            if db.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                               "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'")).scalar():
                return True
        time.sleep(0.05)
    return False


def _in_thread(work):
    """Runs `work` at the side; returns (thread, result), where result holds "value" or "error" when it ends."""
    result = {}

    def run():
        try:
            result["value"] = work()
        except Exception as failed:  # noqa: BLE001 - reported by the test
            result["error"] = failed

    thread = threading.Thread(target=run)
    thread.start()
    return thread, result


def _archive(make, uid):
    from core.access_service import AccessService

    with make() as db:
        AccessService(db).archive_user(uid, ACTOR)


def _take_app_role(make, uid):
    from core.access_service import AccessService

    with make() as db:
        AccessService(db).set_user_role(uid, None, ACTOR, area="apps")


def _count(make, query) -> int:
    with make() as db:
        return db.execute(text(query)).scalar()


@pytest.mark.parametrize("change", [_archive, _take_app_role])
def test_a_change_during_the_exchange_waits_for_it_and_then_tells_support(pg, monkeypatch, change):
    import core.permissions as permissions
    from platform_link import sign_in
    from platform_link.person_tokens import make_person_signer

    uid, body = _person_with_code(pg)
    read = permissions.get_user_permissions
    side = {}

    def read_while_access_changes(user_id, db):
        held = read(user_id, db)
        if not side:
            side["thread"], side["result"] = _in_thread(lambda: change(pg, uid))
            side["waited"] = _someone_waits_for_a_lock(pg)
        return held

    monkeypatch.setattr(permissions, "get_user_permissions", read_while_access_changes)
    with pg() as db:
        status, _, _ = sign_in.exchange(db, make_person_signer(), "support", body)
    side["thread"].join(30)
    assert status == 200 and side["waited"] and "error" not in side["result"]
    assert _count(pg, "SELECT count(*) FROM platform_outbox WHERE type = 'access.changed'") == 1


def test_an_exchange_during_an_archive_waits_for_it_and_is_refused(pg, monkeypatch):
    import auth
    from platform_link import sign_in
    from platform_link.person_tokens import make_person_signer

    uid, body = _person_with_code(pg)
    side = {}
    cancel = auth.api_tokens.revoke_user_tokens

    def exchange():
        with pg() as db:
            return sign_in.exchange(db, make_person_signer(), "support", body)[0]

    def cancel_while_signing_in(db, user_id, **kwargs):  # the last step of an archive before its commit
        side["thread"], side["result"] = _in_thread(exchange)
        side["waited"] = _someone_waits_for_a_lock(pg)
        return cancel(db, user_id, **kwargs)

    monkeypatch.setattr(auth.api_tokens, "revoke_user_tokens", cancel_while_signing_in)
    _archive(pg, uid)
    side["thread"].join(30)
    assert side["waited"] and side["result"] == {"value": 400}
    assert _count(pg, "SELECT count(*) FROM app_grants") == 0
