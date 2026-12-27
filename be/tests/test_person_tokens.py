"""SIGN-2b: HRFlow signs person tokens for the Support service and publishes their public keys. Off by default and
invisible; HRFlow's own API never accepts a person token. Made-up data only."""
import contextlib
import json
import os
import subprocess
import sys
import uuid

import pytest

pytest.importorskip("platform_kit")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

from platform_kit.person_auth import PersonAuthError, PersonVerifier  # noqa: E402
from platform_kit.service_auth import ServiceSigner, ServiceVerifier  # noqa: E402

BE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _keys():
    k = Ed25519PrivateKey.generate()
    return (
        k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
    )


SUPPORT_KEY, SUPPORT_PUB = _keys()
support = ServiceSigner("support", "support-1", SUPPORT_KEY)


@pytest.fixture()
def person_key(tmp_path, monkeypatch):
    from config import Config

    private, public = _keys()
    path = tmp_path / "person.pem"
    path.write_bytes(private)
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_FILE", str(path))
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_ID", "hrflow-person-new")
    monkeypatch.setattr(Config, "PLATFORM_PERSON_PREVIOUS_KEYS_FILE", "")
    return public


def _client(person_keys):
    from platform_link import link

    verifier = ServiceVerifier("hrflow", {"support-1": ("support", SUPPORT_PUB)}, link.ALLOWED)

    @contextlib.contextmanager
    def no_db():
        yield None

    app = FastAPI()
    app.include_router(link.build_router(verifier, no_db, person_keys))
    return TestClient(app)


def _support_verifier(client):
    return PersonVerifier("support", lambda: client.get("/internal/v1/sign-in/keys",
                                                        headers=support.headers("hrflow")).json())


def test_off_the_keys_endpoint_does_not_exist_and_platform_kit_is_not_loaded(app_client, tmp_path):
    from config import Config

    assert Config.PLATFORM_LINK_ENABLED is False
    assert app_client.get("/internal/v1/sign-in/keys", headers=support.headers("hrflow")).status_code == 404
    env = {k: v for k, v in os.environ.items() if not k.startswith("PLATFORM_")}
    env.update(PLATFORM_LINK_ENABLED="false", DATABASE_URL=f"sqlite:///{tmp_path / 'off.db'}")
    probe = ("import sys, main; "
             "assert not [r for r in main.app.routes if getattr(r, 'path', '').startswith('/internal')]; "
             "assert not [m for m in sys.modules if m.startswith('platform_kit')], 'platform_kit was imported'; "
             "assert 'platform_link.person_tokens' not in sys.modules")
    done = subprocess.run([sys.executable, "-c", probe], cwd=BE, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


@pytest.mark.parametrize("key_file,key_id,message", [
    ("", "hrflow-person-1", "PLATFORM_PERSON_SIGNING_KEY_FILE"),
    ("KEY", "", "PLATFORM_PERSON_SIGNING_KEY_ID"),
    ("/nonexistent/person.pem", "hrflow-person-1", "readable file"),
])
def test_on_without_a_person_signing_key_refuses_to_start(monkeypatch, tmp_path, key_file, key_id, message):
    from config import Config

    if key_file == "KEY":
        key_file = str(tmp_path / "person.pem")
        open(key_file, "wb").write(_keys()[0])
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    monkeypatch.setattr(Config, "PLATFORM_TRUSTED_KEYS_FILE", "/run/secrets/made-up.json")
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_FILE", key_file)
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_ID", key_id)
    with pytest.raises(RuntimeError, match=message):
        Config.validate()


def test_an_unusable_key_file_stops_the_signer(monkeypatch, tmp_path):
    from config import Config
    from platform_link.person_tokens import make_person_signer

    bad = tmp_path / "bad.pem"
    bad.write_text("not a key")
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_FILE", str(bad))
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_ID", "hrflow-person-1")
    with pytest.raises(ValueError):
        make_person_signer()
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_ID", "")
    with pytest.raises(RuntimeError):
        make_person_signer()


def test_the_keys_endpoint_needs_a_service_identity_and_shows_public_keys_only(person_key):
    from platform_link.person_tokens import make_person_signer, published_keys

    client = _client(published_keys(make_person_signer()))
    assert client.get("/internal/v1/sign-in/keys").status_code == 401
    assert client.get("/internal/v1/sign-in/keys", headers=support.headers("support")).status_code == 401
    r = client.get("/internal/v1/sign-in/keys", headers=support.headers("hrflow"))
    assert r.status_code == 200
    (key,) = r.json()["keys"]
    assert key["kid"] == "hrflow-person-new" and set(key) == {"kty", "crv", "x", "kid", "alg", "use"}
    assert "PRIVATE" not in r.text


def _user(db, name="Mona Example", email=None, archived=False):
    from datetime import datetime
    from models_db import UserDB

    user = UserDB(email=email or f"{uuid.uuid4().hex[:8]}@hrflow.test", name=name,
                  archived_at=datetime(2026, 12, 1) if archived else None)
    db.add(user)
    db.commit()
    return user


def test_a_person_token_carries_only_app_permissions_and_is_checked_by_support(app_client, person_key, monkeypatch):
    from db import get_db_context
    from platform_link import person_tokens
    from platform_link.person_tokens import make_person_signer, person_token, published_keys

    monkeypatch.setattr(person_tokens, "get_user_permissions",
                        lambda uid, db: {"hr.employees.view", "finance.bills.view", "contracts.view", "desk.reply"})
    signer = make_person_signer()
    with get_db_context() as db:
        user = _user(db)
        token = person_token(db, signer, user, grant_id="grant-1")
        public_id, uid, email = user.public_id, user.id, user.email
    person = _support_verifier(_client(published_keys(signer))).verify(token)
    assert person.public_id == public_id and person.name == "Mona Example"
    assert person.permissions == {"contracts.view", "desk.reply"}
    assert person.grant_id == "grant-1" and person.access_version == 0
    import jwt

    claims = jwt.decode(token, options={"verify_signature": False})
    assert email not in json.dumps(claims) and str(uid) not in (claims["sub"],)
    assert not {"email", "role", "roles", "uid", "employee_id"} & set(claims)


def test_the_real_permissions_are_read_from_the_database(app_client, person_key):
    """Rows are inserted here, so the test needs no app catalog; the app keys used are ones the catalog
    (SIGN-1a) knows, so they survive its check of unknown app keys. A real HR key must stay out."""
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
    from db import get_db_context
    from platform_link.person_tokens import make_person_signer, person_token, published_keys

    signer = make_person_signer()
    with get_db_context() as db:
        role = RoleDB(name=f"Made-up desk role {uuid.uuid4().hex[:6]}")
        db.add(role)
        db.flush()
        for key in ("desk.ticket.read", "contracts.client.read", "hr.employee.read"):
            perm = db.query(PermissionDB).filter(PermissionDB.key == key).first() or PermissionDB(key=key)
            db.add(perm)
            db.flush()
            db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
        user = _user(db)
        db.add(UserRoleDB(user_id=user.id, role_id=role.id))
        db.commit()
        token = person_token(db, signer, user, grant_id="grant-2")
    perms = _support_verifier(_client(published_keys(signer))).verify(token).permissions
    assert {"desk.ticket.read", "contracts.client.read"} <= perms
    assert "hr.employee.read" not in perms
    assert all(p.startswith(("contracts.", "desk.")) for p in perms)


def test_archived_users_and_unknown_services_get_no_token(app_client, person_key):
    from db import get_db_context
    from platform_link.person_tokens import make_person_signer, person_token

    signer = make_person_signer()
    with get_db_context() as db:
        with pytest.raises(PermissionError):
            person_token(db, signer, _user(db, archived=True), grant_id="g")
        with pytest.raises(ValueError):
            person_token(db, signer, _user(db), grant_id="g", audience="reports")


def test_both_keys_are_published_and_work_during_a_change(app_client, person_key, tmp_path, monkeypatch):
    from config import Config
    from db import get_db_context
    from platform_kit.person_auth import PersonSigner
    from platform_link.person_tokens import make_person_signer, person_token, published_keys

    old_private, old_public = _keys()
    previous = tmp_path / "previous.json"
    previous.write_text(json.dumps([{"kid": "hrflow-person-old", "public_key_pem": old_public.decode()}]))
    monkeypatch.setattr(Config, "PLATFORM_PERSON_PREVIOUS_KEYS_FILE", str(previous))
    new_signer, old_signer = make_person_signer(), PersonSigner("hrflow-person-old", old_private)
    client = _client(published_keys(new_signer))
    keys = client.get("/internal/v1/sign-in/keys", headers=support.headers("hrflow")).json()["keys"]
    assert [k["kid"] for k in keys] == ["hrflow-person-new", "hrflow-person-old"]
    verifier = _support_verifier(client)
    with get_db_context() as db:
        user = _user(db)
        for signer in (old_signer, new_signer):
            assert verifier.verify(person_token(db, signer, user, grant_id="g")).public_id == user.public_id


def test_hrflow_refuses_a_person_token_and_support_refuses_hrflow_sessions(app_client, person_key, admin_cookies):
    from config import Config
    from db import get_db_context
    from platform_link.person_tokens import make_person_signer, person_token, published_keys

    signer = make_person_signer()
    with get_db_context() as db:
        token = person_token(db, signer, _user(db), grant_id="g")
    assert app_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    app_client.cookies.clear()
    app_client.cookies.set(Config.SESSION_COOKIE_NAME, token)
    assert app_client.get("/api/auth/me").status_code == 401
    app_client.cookies.clear()
    with pytest.raises(PersonAuthError):
        _support_verifier(_client(published_keys(signer))).verify(admin_cookies[Config.SESSION_COOKIE_NAME])
    with pytest.raises(PersonAuthError):  # HRFlow's service identity is not a person token either
        _support_verifier(_client(published_keys(signer))).verify(support.token("support"))


def test_new_users_get_a_public_id_and_access_version_zero(app_client):
    from db import get_db_context

    with get_db_context() as db:
        a, b = _user(db), _user(db)
        assert a.access_version == 0 and b.access_version == 0
        assert str(uuid.UUID(a.public_id)) == a.public_id and a.public_id != b.public_id


def _upgrade_with_users(url, monkeypatch, like_production):
    """Production was built before 0013 added model columns to existing tables, so its users table has neither
    column; a database built by migrations gets both from 0013, empty and without rules. Both must end the same."""
    from alembic import command
    from alembic.config import Config as AlembicConfig
    import config as hr_config

    monkeypatch.setattr(hr_config.Config, "DATABASE_URL", url)
    cfg = AlembicConfig(os.path.join(BE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BE, "migrations"))
    command.upgrade(cfg, "0094_platform_link_tables")
    engine = create_engine(url)
    with engine.begin() as c:
        if like_production:
            c.execute(text("ALTER TABLE users DROP COLUMN public_id"))
            c.execute(text("ALTER TABLE users DROP COLUMN access_version"))
        role_id = c.execute(text("SELECT id FROM roles WHERE system_key = 'hr_admin'")).scalar()
        for i in range(1, 6):
            c.execute(text("INSERT INTO users (id, email, name) VALUES (:i, :e, :n)"),
                      {"i": 9000 + i, "e": f"made-up{i}@hrflow.test", "n": f"Made Up {i}"})
        c.execute(text("INSERT INTO user_roles (user_id, role_id) VALUES (9001, :r)"), {"r": role_id})
    command.upgrade(cfg, "0095_user_public_id")
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, public_id, access_version FROM users WHERE id > 9000")).fetchall()
        kept_role = c.execute(text("SELECT COUNT(*) FROM user_roles WHERE user_id = 9001")).scalar()
    cols = {col["name"]: col for col in inspect(engine).get_columns("users")}
    indexes = {i["name"]: i for i in inspect(engine).get_indexes("users")}
    with engine.begin() as c, pytest.raises(Exception):
        c.execute(text("UPDATE users SET public_id = (SELECT public_id FROM users WHERE id = 9001) WHERE id = 9002"))
    command.downgrade(cfg, "0094_platform_link_tables")
    after_down = {col["name"] for col in inspect(engine).get_columns("users")}
    command.upgrade(cfg, "head")
    engine.dispose()
    return rows, kept_role, cols, indexes, after_down


def _check_migration(rows, kept_role, cols, indexes, after_down):
    assert len(rows) == 5 and len({r[1] for r in rows}) == 5
    assert all(str(uuid.UUID(r[1])) == r[1] and r[2] == 0 for r in rows)
    assert kept_role == 1
    assert cols["public_id"]["nullable"] is False and cols["access_version"]["nullable"] is False
    assert indexes["ix_users_public_id"]["unique"]
    assert not {"public_id", "access_version"} & after_down


@pytest.mark.parametrize("like_production", [True, False])
def test_migration_gives_every_existing_user_their_own_public_id(tmp_path, monkeypatch, like_production):
    _check_migration(*_upgrade_with_users(f"sqlite:///{tmp_path / 'mig.db'}", monkeypatch, like_production))


@pytest.mark.parametrize("like_production", [True, False])
def test_migration_on_a_throwaway_postgresql_database(monkeypatch, like_production):
    admin = os.environ.get("HRFLOW_TEST_PG_ADMIN_URL")
    if not admin:
        pytest.skip("set HRFLOW_TEST_PG_ADMIN_URL to a local test PostgreSQL to run this")
    name = f"hrflow_mig_{uuid.uuid4().hex[:8]}"
    admin_engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        url = admin.rsplit("/", 1)[0] + f"/{name}"
        _check_migration(*_upgrade_with_users(url, monkeypatch, like_production))
    finally:
        with admin_engine.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()
