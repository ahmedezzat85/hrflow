"""TKT-0b: with a person, HRFlow tells Support whether they may work tickets (`desk.ticket.write`), in the staff message
and in "send everything", and sends them again when a role or their roles change. Made-up data only."""
import threading
import uuid

import pytest

pytest.importorskip("platform_kit")

from platform_kit.messages import Envelope, example  # noqa: E402
from test_access_changed import ACTOR, _role, _service  # noqa: E402
from test_record_changes import _sent, link, make  # noqa: E402,F401
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on  # noqa: E402,F401

WRITE, READ, OTHER = "desk.ticket.write", "desk.ticket.read", "contracts.client.read"


def _person(make, role_id=None, **kw):
    """A made-up person, with an app role when one is given: returns (user id, public id)."""
    from core.rbac_models import UserRoleDB
    from models_db import UserDB

    with make() as db:
        user = UserDB(email=f"{uuid.uuid4().hex[:8]}@hrflow.test", name="Made-up Person", **kw)
        db.add(user)
        db.flush()
        if role_id:
            db.add(UserRoleDB(user_id=user.id, role_id=role_id, area="apps"))
        db.commit()
        return user.id, user.public_id


def _new_role(make, *keys):
    with make() as db:
        return _role(db, *keys)


def _flags(make, public_id):
    """(version, may work tickets) of each staff message about the person. Each follows the contract."""
    return [(v, p["may_work_tickets"]) for _k, v, p in _sent(make, public_id, "staff.changed")]


def _set_keys(make, role_id, *keys):
    with make() as db:
        _service(db).update_role(role_id, None, None, list(keys), ACTOR["email"])


def test_giving_and_removing_a_persons_role_sends_the_answer(make):
    agent, reader = _new_role(make, WRITE, READ), _new_role(make, READ)
    with make() as db:
        hrflow = _role(db, "hr.employee.read", area="hrflow")  # without an employee, one role must stay
    uid, public_id = _person(make, reader)
    for role_id, area in ((hrflow, "hrflow"), (agent, "apps"), (agent, "apps"), (None, "apps")):
        with make() as db:
            _service(db).set_user_role(uid, role_id, ACTOR, area=area)
    # the HRFlow role gives nothing; giving the same role twice sends nothing the second time
    assert _flags(make, public_id) == [(1, False), (2, False), (3, True), (4, False)]


def test_a_new_person_with_the_role_is_sent_as_yes(make):
    agent = _new_role(make, WRITE, READ)
    with make() as db:
        made = _service(db).create_external_user(f"{uuid.uuid4().hex[:8]}@hrflow.test", "New Example", agent,
                                                 ACTOR["email"])
    with make() as db:
        from models_db import UserDB
        public_id = db.get(UserDB, made["id"]).public_id
    assert _flags(make, public_id) == [(1, True)]


def test_a_role_change_sends_everyone_who_holds_it_and_nobody_else(make):
    role = _new_role(make, READ)
    holders = [_person(make, role)[1] for _ in range(3)]
    bystander = _person(make, _new_role(make, WRITE, READ))[1]
    _set_keys(make, role, WRITE)
    _set_keys(make, role, WRITE, OTHER)  # another permission: nothing to tell
    _set_keys(make, role, OTHER)
    for public_id in holders:
        assert _flags(make, public_id) == [(1, False), (2, True), (3, False)]
    assert _flags(make, bystander) == [(1, True)]


def test_nothing_but_the_yes_or_no_is_sent(make):
    _uid, public_id = _person(make, _new_role(make, WRITE, READ, OTHER))
    [(_kind, _version, payload)] = _sent(make, public_id)
    assert set(payload) == {"name", "email", "active", "may_work_tickets"}


def test_an_archived_or_deleted_person_may_not_work_tickets(make):
    from models_db import UserDB

    agent = _new_role(make, WRITE, READ)
    uid, public_id = _person(make, agent)
    with make() as db:
        _service(db).archive_user(uid, ACTOR)
    _set_keys(make, agent, WRITE, OTHER)
    _set_keys(make, agent, OTHER)  # an archived holder is sent again, still as no
    assert _flags(make, public_id)[0] == (1, True)
    assert [flag for _v, flag in _flags(make, public_id)[1:]] == [False, False]
    gone, gone_public = _person(make, _new_role(make, WRITE, READ))
    with make() as db:
        db.delete(db.get(UserDB, gone))
        db.commit()
    assert _flags(make, gone_public) == [(1, True), (2, False)]


def test_send_everything_carries_the_same_answer(make):
    from platform_link import snapshot

    agent = _new_role(make, WRITE, READ)
    yes = _person(make, agent)[1]
    no = _person(make, _new_role(make, READ))[1]
    found, after = {}, None
    while True:
        with make() as db:
            page = snapshot.read_page(db, "staff", after, "hrflow")
        found |= {r["record_id"]: Envelope.from_dict(r).payload["may_work_tickets"] for r in page["records"]}
        after = page["next"]
        if after is None:
            break
    assert (found[yes], found[no]) == (True, False)


def test_the_message_has_the_fields_of_the_shared_example(make):
    _uid, public_id = _person(make, _new_role(make, WRITE, READ))
    [(_kind, _version, payload)] = _sent(make, public_id)
    assert set(payload) == set(example("staff.changed.v1")["payload"])


def test_with_the_link_off_a_role_change_writes_and_sends_nothing(make, monkeypatch):
    from config import Config
    from models_db import UserDB

    role = _new_role(make, READ)
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", False)
    uid, public_id = _person(make, role)
    _set_keys(make, role, WRITE)
    with make() as db:
        _service(db).set_user_role(uid, _role(db, WRITE, READ), ACTOR)
    with make() as db:
        assert db.get(UserDB, uid).record_version == 1
    assert _sent(make, public_id) == []


def test_giving_a_role_while_it_gains_the_key_on_postgresql(pg):  # noqa: F811
    """The role change holds the role, so the person given it at the same moment is not left with the old answer."""
    from core.access_service import AccessService
    from platform_link.models import PlatformOutbox

    role = _new_role(pg, READ)
    keep = _new_role(pg, READ)
    uid, public_id = _person(pg, keep)
    given, errors = threading.Event(), []

    def give():
        try:
            with pg() as db:
                AccessService(db).set_user_role(uid, role, ACTOR)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        given.set()

    thread = threading.Thread(target=give)
    with pg() as db:
        commit = db.commit

        def commit_late():
            thread.start()
            assert not given.wait(1), "the role was given while its permissions were changing"
            commit()

        db.commit = commit_late
        AccessService(db).update_role(role, None, None, [WRITE], ACTOR["email"])
    thread.join(20)
    assert given.is_set() and not errors, errors
    with pg() as db:
        rows = db.query(PlatformOutbox).filter(PlatformOutbox.record_id == public_id).order_by(
            PlatformOutbox.record_version).all()
        assert rows[-1].payload["may_work_tickets"] is True
