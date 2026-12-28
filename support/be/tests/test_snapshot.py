"""MSG-3d: `python -m app.snapshot` fills an empty copy and repairs a damaged one from all that HRFlow holds. HRFlow is
a stand-in that answers the call with pages of two. Made-up data only."""
import threading
import uuid

import httpx
import pytest
from sqlalchemy import select

from platform_kit import context, messages
from platform_kit.messages import APPLIED, STALE, Envelope, receive
from platform_kit.service_auth import ServiceVerifier
from app import snapshot
from app.clients.models import ProductRef
from app.config import Settings
from app.registry import load_message_handlers
from app.service import inbox
from app.service.models import AuditLog, Inbox, RecordVersion, StaffRef
from tests.test_access_removal import _change, _message as access, _row, _send, _signed_in  # noqa: F401
from tests.test_access_removal import app, mona, v  # noqa: F401
from tests.test_hrflow_copies import _copy, _day, _holidays, _message, holiday_version, sessions  # noqa: F401
from tests.test_inbox import _keys
from tests.test_sign_in import hrflow, sign_in  # noqa: F401

SUPPORT_KEY, SUPPORT_PUB = _keys()
CALL = ("GET", "/internal/v1/snapshot/{kind}")
KIND = {"product.changed": "products", "staff.changed": "staff", "holidays.changed": "holidays"}


class HRFlow:
    """Holds the newest message of every record and answers page by page. `on_page(number)` runs before each answer has
    left, `after_reading(number)` when its content is already fixed."""

    def __init__(self):
        self.records, self.asked, self.not_sent = {}, [], []
        self.on_page = self.after_reading = lambda number: None
        self.verifier = ServiceVerifier("hrflow", {"support-1": ("support", SUPPORT_PUB)}, {"support": {CALL}})

    def has(self, *envelopes):
        for envelope in envelopes:
            self.records[envelope.record_id] = envelope

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.verifier.verify(request.headers.get("authorization"), *CALL)
        kind, after = request.url.path.rsplit("/", 1)[1], request.url.params.get("after", "")
        self.asked.append((kind, after))
        self.on_page(len(self.asked))
        rows = [r for i, r in sorted(self.records.items()) if KIND[r.type] == kind and i > after]
        page = {"records": [r.to_dict() for r in rows[:2]], "not_sent": self.not_sent,
                "next": rows[1].record_id if len(rows) > 2 else None}
        self.after_reading(len(self.asked))
        return httpx.Response(200, json=page)


@pytest.fixture()
def there():
    return HRFlow()


@pytest.fixture()
def run(app_engine, tmp_path, there):
    key = tmp_path / "support.pem"
    key.write_bytes(SUPPORT_KEY)
    settings = Settings(environment="test", public_origin="", database_url="unused", migration_database_url="",
                        app_role="x", hrflow_internal_url="http://hrflow.test", signing_key_file=str(key),
                        signing_key_id="support-1")

    def start(*args, answer=None):
        client = httpx.Client(base_url="http://hrflow.test", transport=httpx.MockTransport(answer or there.answer))
        return snapshot.main(list(args), settings, app_engine, client)

    return start


def _deliver(sessions, envelope):  # noqa: F811
    """A normal message, as the inbox applies it."""
    load_message_handlers()
    token = context.set_actor(context.Actor(kind="service", service="hrflow"))
    try:
        with sessions() as s:
            outcome = receive(s, Inbox, RecordVersion, envelope, inbox.HANDLERS[(envelope.type, 1)])
            s.commit()
            return outcome
    finally:
        context.reset_actor(token)


def _damage(sessions, envelope, **values):  # noqa: F811
    """Changes a copy by hand; its version stays."""
    model = ProductRef if envelope.type == "product.changed" else StaffRef
    token = context.set_actor(context.Actor(kind="system", service="support"))
    try:
        with sessions() as s:
            row = s.get(model, envelope.record_id)
            for name, value in values.items():
                setattr(row, name, value)
            if not values:
                s.delete(row)
            s.commit()
    finally:
        context.reset_actor(token)


def _held(sessions, kind, record_id):  # noqa: F811
    with sessions() as s:
        return s.scalar(select(RecordVersion.version).where(RecordVersion.kind == kind,
                                                            RecordVersion.record_id == record_id))


# ---- fill and repair -------------------------------------------------------------------------------------------------

def test_an_empty_copy_is_filled_with_all_three_kinds(run, there, sessions, holiday_version):  # noqa: F811
    products = [_message("product.changed", n + 1, name=f"Example {n}") for n in range(5)]
    staff = [_message("staff.changed", 3), _message("staff.changed", 1, active=False)]
    there.has(*products, *staff, _message("holidays.changed", holiday_version, holidays=[_day("Day", "2031-01-07")]))
    assert run() == 0
    for n, product in enumerate(products):
        assert _copy(sessions, product) == (f"Example {n}", "license", True, n + 1)
    assert [_copy(sessions, person)[2:] for person in staff] == [(True, 3), (False, 1)]
    assert _holidays(sessions) == [("Day", "2031-01-07", "2031-01-07", holiday_version)]
    assert [kind for kind, _after in there.asked] == ["products"] * 3 + ["staff", "holidays"]
    # Normal messages go on from the version of the copy
    assert _deliver(sessions, _message("product.changed", 5, products[4].record_id)) == STALE
    assert _deliver(sessions, _message("product.changed", 6, products[4].record_id)) == APPLIED


@pytest.mark.parametrize("kind", ["product.changed", "staff.changed"])
@pytest.mark.parametrize("damage", [{"name": "Damaged", "is_active": False}, {}])
def test_a_copy_damaged_by_hand_is_repaired(run, there, sessions, kind, damage):  # noqa: F811
    good = _message(kind, 4)
    assert _deliver(sessions, good) == APPLIED
    right = _copy(sessions, good)
    _damage(sessions, good, **damage)
    assert _deliver(sessions, _message(kind, 4, good.record_id)) == STALE  # a normal message repairs nothing
    there.has(good)
    assert run(KIND[kind]) == 0
    assert _copy(sessions, good) == right and _held(sessions, kind.split(".")[0], good.record_id) == 4
    with sessions() as s:
        last = s.scalars(select(AuditLog).where(AuditLog.entity_id == good.record_id)
                         .order_by(AuditLog.id.desc())).first()
        assert (last.actor_kind, last.actor_service) == ("system", "support")


def test_only_the_named_kinds_are_read(run, there):
    assert run("holidays", "staff", "holidays", answer=lambda r: there.asked.append(r.url.path) or httpx.Response(
        200, json={"records": [], "not_sent": [], "next": None})) == 0
    assert [path.rsplit("/", 1)[1] for path in there.asked] == ["staff", "holidays"]
    with pytest.raises(SystemExit):
        run("employees")


# ---- changes during the run ------------------------------------------------------------------------------------------

def test_changes_during_the_run_are_not_lost(run, there, sessions):  # noqa: F811
    """While a page is on its way, one of its records changes; between pages, one already read and a new one."""
    rows = sorted((_message("product.changed", 1, name="Old") for _ in range(5)), key=lambda m: m.record_id)
    there.has(*rows)
    new_id = "0" + str(uuid.uuid4())[1:]  # before the place the run has reached
    changes = {1: [_message("product.changed", 2, rows[0].record_id, name="New")],
               2: [_message("product.changed", 2, rows[1].record_id, name="New"),
                   _message("product.changed", 1, new_id, name="New")]}

    def deliver(number):
        for change in changes.get(number, ()):
            assert _deliver(sessions, change) == APPLIED

    there.after_reading = deliver
    assert run("products") == 0
    names = [_copy(sessions, row)[0] for row in rows]
    assert names == ["New", "New", "Old", "Old", "Old"]
    assert _copy(sessions, changes[2][1])[0] == "New"


def test_a_page_waits_for_a_message_that_is_being_applied(run, there, sessions):  # noqa: F811
    old = _message("staff.changed", 1, name="Old")
    new = _message("staff.changed", 2, old.record_id, name="New")
    assert _deliver(sessions, old) == APPLIED
    there.has(old)
    token = context.set_actor(context.Actor(kind="service", service="hrflow"))
    try:
        with sessions() as s:
            receive(s, Inbox, RecordVersion, new, inbox.HANDLERS[("staff.changed", 1)])
            codes = []
            runner = threading.Thread(target=lambda: codes.append(run("staff")))
            runner.start()
            runner.join(1)
            assert runner.is_alive()
            s.commit()
    finally:
        context.reset_actor(token)
    runner.join(20)
    assert codes == [0] and _copy(sessions, old)[0] == "New"


# ---- stopped runs ----------------------------------------------------------------------------------------------------

def test_a_run_that_stopped_can_be_started_again(run, there, sessions, capsys):  # noqa: F811
    rows = sorted((_message("product.changed", 1) for _ in range(5)), key=lambda m: m.record_id)
    there.has(*rows)

    def breaks(number):
        if number == 2:
            raise httpx.ReadTimeout("made-up")

    there.on_page = breaks
    assert run("products") == 1
    assert "could not be reached (ReadTimeout)" in capsys.readouterr().out
    assert _held(sessions, "product", rows[1].record_id) == 1 and _held(sessions, "product", rows[4].record_id) is None
    there.on_page = lambda number: None
    assert run("products") == 0
    assert _held(sessions, "product", rows[4].record_id) == 1


@pytest.mark.parametrize("answer, text", [
    (httpx.Response(404), "HRFlow answered 404"),
    (httpx.Response(200, text="a page"), "not a page of records"),
    (httpx.Response(200, json={"records": [], "not_sent": [], "next": "same"}), "the same page again"),
])
def test_an_answer_that_cannot_be_used_stops_the_run(run, capsys, answer, text):
    assert run("products", answer=lambda request: answer) == 1
    assert text in capsys.readouterr().out


@pytest.mark.parametrize("wrong", [
    {"records": [None]}, {"records": {"Secret": 1}}, {"records": "Secret"}, {"records": [{"record_id": "Secret name"}]},
    {"records": [{"record_id": ["Secret"]}]}, {"records": [{}]}, {"not_sent": "Secret"}, {"not_sent": [7]},
    {"not_sent": ["Secret name"]}, {"not_sent": None}, {"next": []}, {"next": 7}, {"next": ""}, {"next": "Secret name"},
    None,
])
def test_a_page_of_the_wrong_shape_stops_the_run_before_it_is_used(run, sessions, capsys, wrong):  # noqa: F811
    good = _message("product.changed")
    page = [] if wrong is None else {"records": [good.to_dict()], "not_sent": [], "next": None} | wrong
    assert run("products", answer=lambda request: httpx.Response(200, json=page)) == 1
    assert capsys.readouterr().out == ("Stopped. products: HRFlow's answer is not a page of records. "
                                       "What was stored stays; start the command again.\n")
    assert _held(sessions, "product", good.record_id) is None


def test_a_record_of_another_kind_is_not_stored(run, sessions, capsys):  # noqa: F811
    person = _message("staff.changed")
    page = {"records": [person.to_dict()], "not_sent": [], "next": None}
    assert run("products", answer=lambda request: httpx.Response(200, json=page)) == 1
    assert "another kind" in capsys.readouterr().out and _held(sessions, "staff", person.record_id) is None


# ---- what a person must look at --------------------------------------------------------------------------------------

def test_records_that_only_support_holds_are_listed_and_kept(run, there, sessions, capsys):  # noqa: F811
    ours, both = _message("staff.changed", 2, name="Secret Name"), _message("staff.changed", 2, name="Secret Name")
    for envelope in (ours, both):
        assert _deliver(sessions, envelope) == APPLIED
    there.has(both)
    arrives = _message("staff.changed", 1, name="Secret Name")
    there.after_reading = lambda number: _deliver(sessions, arrives)
    assert run("staff") == 0
    out = capsys.readouterr().out
    assert "only in Support" in out and ours.record_id in out
    assert both.record_id not in out and arrives.record_id not in out and "Secret Name" not in out
    assert _copy(sessions, ours)[0] == "Secret Name"


def test_records_that_cannot_be_stored_are_listed_by_id_and_the_others_are_stored(  # noqa: F811
        run, there, sessions, holiday_version, capsys):
    good, bad = _message("product.changed"), _message("product.changed")
    bad.payload["name"] = "Secret " * 60
    there.has(good, bad)
    there.not_sent = ["made-up-id-1"]
    assert run("products") == 1
    out = capsys.readouterr().out
    assert bad.record_id in out and "made-up-id-1" in out and "Secret" not in out
    assert _copy(sessions, good)[3] == 1
    there.not_sent = []
    there.has(_message("holidays.changed", holiday_version, holidays=[_day("Secret", "2031-02-30")]))
    assert run("holidays") == 1
    assert "Secret" not in capsys.readouterr().out
    assert _held(sessions, "holidays", "holidays") != holiday_version


# ---- after HRFlow was restored from a backup -------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["product.changed", "staff.changed"])
def test_after_a_restore_new_changes_arrive_again(run, there, sessions, kind):  # noqa: F811
    record = _message(kind, 9, name="Before the restore")
    assert _deliver(sessions, record) == APPLIED
    there.has(_message(kind, 3, record.record_id, name="Restored"))
    assert run(KIND[kind]) == 0  # an ordinary repair keeps the newer version
    assert _copy(sessions, record)[0] == "Before the restore"
    assert _deliver(sessions, _message(kind, 4, record.record_id)) == STALE

    # A change after the restore that arrives before its page is stored, is newer than that page
    change = _message(kind, 4, record.record_id, name="Changed after it")
    there.after_reading = lambda number: _deliver(sessions, change)
    assert run(KIND[kind], "--after-restore") == 1  # nothing should arrive during this run, so it asks for another
    assert (_copy(sessions, record)[0], _copy(sessions, record)[3]) == ("Changed after it", 4)
    there.after_reading = lambda number: None
    there.has(change)
    assert run(KIND[kind], "--after-restore") == 0
    assert _deliver(sessions, _message(kind, 5, record.record_id, name="Next")) == APPLIED


@pytest.mark.parametrize("page", [1, 2])  # before and after its own page is stored
@pytest.mark.parametrize("known", [True, False])
def test_an_old_message_during_the_run_is_reported_and_the_next_run_puts_it_right(  # noqa: F811
        run, there, sessions, capsys, page, known):
    rows = sorted((_message("product.changed", 3, name="Restored") for _ in range(3)), key=lambda m: m.record_id)
    record = rows[0] if known else _message("product.changed", 9)  # or one that HRFlow no longer has
    assert _deliver(sessions, _message("product.changed", 8, record.record_id)) == APPLIED
    there.has(*rows)
    late = _message("product.changed", 9, record.record_id, name="Secret Name")
    there.after_reading = lambda number: number == page and _deliver(sessions, late)
    assert run("products", "--after-restore") == 1
    out = capsys.readouterr().out
    assert out.endswith("1 changed by a message during this run. Stop HRFlow's delivery and run this again:\n"
                        f"  {record.record_id}\n")
    assert "Secret Name" not in out and _held(sessions, "product", record.record_id) == 9

    there.after_reading = lambda number: None  # HRFlow's delivery is stopped
    assert run("products") == 0 and _held(sessions, "product", record.record_id) == 9  # an ordinary run keeps it
    assert run("products", "--after-restore") == 0
    if known:
        assert (_copy(sessions, record)[0], _copy(sessions, record)[3]) == ("Restored", 3)
        assert _deliver(sessions, _message("product.changed", 4, record.record_id, name="Next")) == APPLIED
    else:
        assert _held(sessions, "product", record.record_id) == 0


def _no_connection(number):
    raise httpx.ConnectError("made-up")


def test_all_versions_are_forgotten_before_hrflow_is_asked(run, there, sessions, holiday_version, capsys):  # noqa: F811
    held = [_message("product.changed", 9), _message("staff.changed", 9),
            _message("holidays.changed", holiday_version + 5)]
    for envelope in held:
        assert _deliver(sessions, envelope) == APPLIED
    there.on_page = _no_connection
    assert run("--after-restore") == 1
    assert [_held(sessions, m.type.split(".")[0], m.record_id) for m in held] == [0, 0, 0]
    assert there.asked == [("products", "")] and capsys.readouterr().out.startswith("staff: ")


def test_after_a_restore_the_holiday_list_arrives_again(run, there, sessions, holiday_version):  # noqa: F811
    assert _deliver(sessions, _message("holidays.changed", holiday_version + 5)) == APPLIED
    there.has(_message("holidays.changed", 2, holidays=[_day("Restored Day", "2031-04-01")]))
    assert run("holidays", "--after-restore") == 0
    assert _holidays(sessions) == [("Restored Day", "2031-04-01", "2031-04-01", 2)]
    assert _deliver(sessions, _message("holidays.changed", 3, holidays=[])) == APPLIED


# ---- access messages after a restore ---------------------------------------------------------------------------------

@pytest.fixture()
def restored(app, hrflow, v, mona, run):  # noqa: F811
    """Mona is signed in to Support, which has applied her access change 7. HRFlow is back at version 1."""
    browser = _signed_in(app, hrflow, mona)
    assert _send(app, access(mona, 7, active=True)).json()["outcome"] == "applied"
    hrflow.access_version = 7
    assert browser.get("/api/session").status_code == 200
    hrflow.access_version = 1
    return browser


def test_after_a_restore_an_access_change_ends_the_session_again(app, hrflow, mona, run, restored):  # noqa: F811
    assert run("staff") == 0  # an ordinary repair keeps the rule for access messages
    assert _held(app.state.sessions, "access", mona["public_id"]) == 7 and _row(app, mona).access_version == 7
    assert run("staff", "--after-restore") == 0
    assert _held(app.state.sessions, "access", mona["public_id"]) == 0
    assert _send(app, access(mona, 2, active=False)).json()["outcome"] == "applied"
    assert _row(app, mona).ended_at is not None and restored.get("/api/session").status_code == 401


def test_the_sign_ins_are_marked_even_when_the_products_cannot_be_read(  # noqa: F811
        app, hrflow, run, there, restored):
    asked = len(hrflow.renewals)
    there.on_page = _no_connection
    assert run("--after-restore") == 1 and there.asked == [("products", "")]
    assert restored.get("/api/session").status_code == 200 and len(hrflow.renewals) == asked + 1


def test_an_access_message_during_the_run_is_reported(app, mona, run, there, restored, capsys):  # noqa: F811
    there.after_reading = lambda number: _send(app, access(mona, 8, active=True))
    assert run("staff", "--after-restore") == 1
    assert mona["public_id"] in capsys.readouterr().out
    there.after_reading = lambda number: None
    assert run("staff", "--after-restore") == 0


def test_after_a_restore_every_session_asks_hrflow_at_its_next_request(app, hrflow, mona, run, restored):  # noqa: F811
    asked = len(hrflow.renewals)
    assert run("staff", "--after-restore") == 0
    hrflow.renew_permissions = ["desk.ticket.read"]
    assert restored.get("/api/session").json()["permissions"] == ["desk.ticket.read"]
    assert restored.get("/api/session").status_code == 200 and len(hrflow.renewals) == asked + 1  # once
    assert _row(app, mona).access_version == 1
    assert _send(app, access(mona, 2, active=True)).json()["outcome"] == "applied"
    assert _row(app, mona).must_renew_version == 2


@pytest.mark.parametrize("answer, status", [("ended", 401), ("no_access", 403)])
def test_after_a_restore_a_session_hrflow_does_not_know_ends(  # noqa: F811
        app, hrflow, mona, run, restored, answer, status):
    assert run("staff", "--after-restore") == 0
    hrflow.renew_answer = answer
    assert restored.get("/api/session").status_code == status and _row(app, mona).ended_at is not None


def test_after_a_restore_a_person_without_any_change_yet(app, hrflow, mona, run, restored):  # noqa: F811
    """HRFlow counts from 0; the first change is 1."""
    hrflow.access_version = 0
    assert run("staff", "--after-restore") == 0
    assert restored.get("/api/session").status_code == 200 and _row(app, mona).must_renew_version is None
    assert _send(app, access(mona, 1, active=True)).json()["outcome"] == "applied"
    assert _row(app, mona).must_renew_version == 1


def test_an_old_access_message_that_arrives_late_never_gives_access(app, hrflow, mona, run, restored):  # noqa: F811
    assert run("staff", "--after-restore") == 0
    assert _send(app, access(mona, 6, active=True)).json()["outcome"] == "applied"  # from before the restore
    # Newer changes look older now, but the session asks HRFlow at every request until HRFlow's number has passed it
    assert _send(app, access(mona, 2, active=False)).json()["outcome"] == "stale"
    hrflow.renew_answer = "no_access"
    assert restored.get("/api/session").status_code == 403 and _row(app, mona).ended_at is not None
    # An ended session stays ended, and an old "not active" only asks for a new sign-in
    assert _send(app, access(mona, 8, active=True)).json()["outcome"] == "applied"
    assert restored.get("/api/session").status_code == 401
    hrflow.renew_answer = "token"
    again = _signed_in(app, hrflow, mona)
    assert _send(app, access(mona, 9, active=False)).json()["outcome"] == "applied"
    assert again.get("/api/session").status_code == 401
    assert _signed_in(app, hrflow, mona).get("/api/session").status_code == 200
