"""MSG-3b: every change of a product, a staff member or a public holiday raises its version, and with the link on sends
one message in the same transaction. Made-up data only."""
import ast
import os
import re
import threading
import uuid
from datetime import datetime

import pytest

pytest.importorskip("platform_kit")

from sqlalchemy import event  # noqa: E402

from platform_kit.messages import Envelope  # noqa: E402
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import BE, link_on  # noqa: E402,F401


@pytest.fixture()
def link(app_client, monkeypatch):
    """Turns the link on for the save hooks. Nothing is delivered."""
    from config import Config
    from platform_link import access_changed

    monkeypatch.setattr(access_changed, "deliver", lambda ids: None)
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    return app_client


@pytest.fixture()
def make(link):
    from db import get_session_factory

    return get_session_factory()


def _sent(make, record_id, kind=None):
    """(type, version, payload) of each message about the record, oldest first. Each must follow its contract."""
    from platform_link.models import PlatformOutbox

    with make() as db:
        rows = db.query(PlatformOutbox).filter(PlatformOutbox.record_id == record_id)
        rows = rows.order_by(PlatformOutbox.record_version, PlatformOutbox.type).all()
        for r in rows:
            Envelope.from_dict(r.envelope("hrflow").to_dict())
            assert (r.schema_version, r.destination) == (1, "support")
        return [(r.type, r.record_version, r.payload) for r in rows if kind in (None, r.type)]


def _product(**kw):
    from finance.models import ProductDB

    code = uuid.uuid4().hex[:8].upper()
    return ProductDB(**{"name": f"Example {code}", "code": code, "product_type": "license", "default_currency": "USD",
                        "is_active": True} | kw)


def _user(**kw):
    from models_db import UserDB

    return UserDB(**{"email": f"{uuid.uuid4().hex[:8]}@hrflow.test", "name": "Mona Example"} | kw)


def _holiday(name="Example Day", day="2031-03-03"):
    from models_db import HolidayDB

    return HolidayDB(name=name, start_date=day, end_date=day, created_by="admin@hrflow.test")


def _saved(make, row):
    """Saves a new record: returns (its id, its public id)."""
    with make() as db:
        db.add(row)
        db.commit()
        return row.id, getattr(row, "public_id", None)


def _edit(make, model, row_id, **values):
    with make() as db:
        row = db.get(model, row_id)
        for key, value in values.items():
            setattr(row, key, value)
        db.commit()
        return row.record_version


# ---- one message for each change -------------------------------------------------------------------------------------

def test_a_product_is_sent_when_created_edited_archived_and_restored(link, make, admin_cookies):
    from db import get_db_context
    from finance.models import ProductDB

    code = uuid.uuid4().hex[:8].upper()
    url = "/api/finance/products"
    answer = link.post(url, cookies=admin_cookies, json={
        "name": "Example Viewer", "code": code, "product_type": "license", "default_currency": "USD",
        "default_price": 10})
    assert answer.status_code == 201, answer.text
    for change in ({"name": "Example Viewer 2"}, {"is_active": False}, {"is_active": True},
                   {"default_price": 20.0, "default_currency": "EUR"},  # not sent
                   {"name": "Example Viewer 2"}):  # not a change
        assert link.patch(f"{url}/{answer.json()['id']}", cookies=admin_cookies, json=change).status_code == 200
    with get_db_context() as db:
        public_id = db.get(ProductDB, answer.json()["id"]).public_id
    first = {"name": "Example Viewer", "code": code, "type": "license", "active": True}
    second = first | {"name": "Example Viewer 2"}
    assert _sent(make, public_id) == [("product.changed", 1, first), ("product.changed", 2, second),
                                      ("product.changed", 3, second | {"active": False}),
                                      ("product.changed", 4, second)]


def test_a_product_with_an_empty_name_code_and_type_is_saved_and_sent(make):
    """HRFlow stores a name of only spaces as empty: the message must not stop a save that worked before."""
    from finance.models import ProductDB

    row_id, public_id = _saved(make, _product(name="", code="", product_type=""))
    with make() as db:
        db.delete(db.get(ProductDB, row_id))  # the code is unique: leaves the empty one free
        db.commit()
    content = {"name": "", "code": "", "type": "", "active": True}
    assert _sent(make, public_id) == [("product.changed", 1, content),
                                      ("product.changed", 2, content | {"active": False})]


def test_the_holiday_page_refuses_dates_that_the_message_could_not_carry(link, make, admin_cookies):
    """One bad day would stop the whole list, so none may enter."""
    def add(first, last):
        return link.post("/api/holidays", cookies=admin_cookies,
                         json={"name": "Example Day", "start_date": first, "end_date": last}).status_code

    for first, last in (("2031-02-30", "2031-03-01"), ("2031-03-04", "2031-03-03"), ("03/03/2031", "03/03/2031")):
        assert add(first, last) == 422


def test_a_person_is_sent_when_added_edited_archived_restored_and_deleted(make):
    from models_db import UserDB

    row_id, public_id = _saved(make, _user(name=None, email=f"{uuid.uuid4().hex}@hrflow.test"))
    _edit(make, UserDB, row_id, name="Mona Example")
    _edit(make, UserDB, row_id, archived_at=datetime.utcnow(), archived_by="admin@hrflow.test")
    _edit(make, UserDB, row_id, archived_at=datetime(2030, 1, 1))  # still archived: nothing changes for others
    _edit(make, UserDB, row_id, archived_at=None)
    with make() as db:
        db.delete(db.get(UserDB, row_id))
        db.commit()
    sent = _sent(make, public_id)
    assert [(kind, version, p["name"], p["active"]) for kind, version, p in sent] == [
        ("staff.changed", 1, "", True), ("staff.changed", 2, "Mona Example", True),
        ("staff.changed", 3, "Mona Example", False), ("staff.changed", 4, "Mona Example", True),
        ("staff.changed", 5, "Mona Example", False)]
    assert all(set(p) == {"name", "email", "active", "may_work_tickets"} for _k, _v, p in sent)


def test_the_holidays_are_sent_as_one_list(link, make, admin_cookies):
    from models_db import HolidayListVersionDB

    def version():
        with make() as db:
            return db.query(HolidayListVersionDB.version).scalar()

    before = version()
    body = {"name": "Example Day", "start_date": "2031-03-03", "end_date": "2031-03-04"}
    made = link.post("/api/holidays", cookies=admin_cookies, json=body).json()["id"]
    url = f"/api/holidays/{made}"
    assert link.put(url, cookies=admin_cookies, json=body).status_code == 200  # saved again unchanged: nothing
    assert link.put(url, cookies=admin_cookies, json=body | {"name": "Other Day"}).status_code == 200
    assert link.delete(url, cookies=admin_cookies).status_code == 200
    assert version() == before + 3
    sent = [(v, p["holidays"]) for _k, v, p in _sent(make, "holidays") if v > before]
    day = {"name": "Example Day", "first_day": "2031-03-03", "last_day": "2031-03-04"}
    assert [v for v, _list in sent] == [before + 1, before + 2, before + 3]
    assert day in sent[0][1] and day | {"name": "Other Day"} in sent[1][1] and day not in sent[1][1]
    assert not [d for d in sent[2][1] if d["name"] in ("Example Day", "Other Day")]
    assert all(set(d) == {"name", "first_day", "last_day"} for _v, days in sent for d in days)


def test_an_employee_page_change_of_the_email_reaches_support(link, make, admin_cookies):
    from models_db import UserDB

    tag = uuid.uuid4().hex[:8]
    made = link.post("/api/employees", cookies=admin_cookies, json={
        "name": "Omar Example", "email": f"{tag}@hrflow.test", "legal_name": "Omar Example", "phone": "01000000000",
        "address_line_1": "1 Made-up Street"})
    assert made.status_code in (200, 201), made.text
    with make() as db:
        public_id = db.query(UserDB.public_id).filter(UserDB.employee_id == made.json()["id"]).scalar()
    changed = link.put(f"/api/employees/{made.json()['id']}", cookies=admin_cookies,
                       json={"email": f"{tag}.new@hrflow.test"})
    assert changed.status_code == 200, changed.text
    assert [(v, p["email"]) for _k, v, p in _sent(make, public_id)] == [
        (1, f"{tag}@hrflow.test"), (2, f"{tag}.new@hrflow.test")]


def test_archiving_a_person_sends_the_staff_change_and_the_access_change(link_on, monkeypatch):  # noqa: F811
    """The two listeners write in one transaction, each once and each with its own version."""
    from config import Config
    from db import get_session_factory
    from models_db import UserDB
    from platform_link import access_changed
    from test_access_changed import ACTOR, _service, _signed_in_to_support

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    monkeypatch.setattr(access_changed, "deliver", lambda ids: None)
    uid, _sid, _answer = _signed_in_to_support(link_on)
    make = get_session_factory()
    with make() as db:
        user = db.get(UserDB, uid)
        public_id, access, record = user.public_id, user.access_version, user.record_version
        _service(db).archive_user(uid, ACTOR)
    assert [(v, p["active"]) for _k, v, p in _sent(make, public_id, "staff.changed")][-1] == (record + 1, False)
    assert _sent(make, public_id, "access.changed") == [
        ("access.changed", access + 1, {"person_id": public_id, "active": False})]
    with make() as db:
        user = db.get(UserDB, uid)
        assert (user.access_version, user.record_version) == (access + 1, record + 1)


# ---- transactions ----------------------------------------------------------------------------------------------------

def test_several_saves_in_one_transaction_send_one_message(make):
    with make() as db:
        row = _product(name="One")
        db.add(row)
        db.flush()
        row.name = "Two"
        db.flush()
        row.name = "Three"
        db.commit()
        public_id = row.public_id
    assert [(v, p["name"]) for _k, v, p in _sent(make, public_id)] == [(3, "Three")]


def test_a_rollback_sends_nothing_and_leaves_nothing_behind(make):
    from finance.models import ProductDB

    row_id, public_id = _saved(make, _product(name="Kept"))
    with make() as db:
        row = db.get(ProductDB, row_id)
        row.name = "Undone"
        db.flush()
        db.rollback()
        db.get(ProductDB, row_id).default_price = 5  # the same session goes on with a change that is not sent
        db.commit()
        db.get(ProductDB, row_id).name = "Closed"
        db.flush()
        db.close()
        db.commit()
    assert [(v, p["name"]) for _k, v, p in _sent(make, public_id)] == [(1, "Kept")]


def test_savepoints(make):
    """A change inside a savepoint that is undone is not sent; the changes around it are, in one message each."""
    from finance.models import ProductDB

    first, second, third = (_saved(make, _product(name="Before")) for _ in range(3))
    with make() as db:
        db.get(ProductDB, first[0]).name = "Outside"  # not flushed before the savepoint begins
        outer = db.begin_nested()
        db.get(ProductDB, second[0]).name = "Undone"
        with db.begin_nested():  # kept by itself, then undone with the outer one
            db.get(ProductDB, third[0]).name = "Undone"
        outer.rollback()
        with db.begin_nested():
            db.get(ProductDB, second[0]).code = f"S{uuid.uuid4().hex[:6]}"
        db.commit()
    assert [(v, p["name"]) for _k, v, p in _sent(make, first[1])] == [(1, "Before"), (2, "Outside")]
    assert [(v, p["name"]) for _k, v, p in _sent(make, second[1])] == [(1, "Before"), (2, "Before")]
    assert [v for _k, v, _p in _sent(make, third[1])] == [1]


@pytest.mark.parametrize("end, sent", [
    ("close", False), ("rollback", False), ("close the outer one", False), ("session rollback", False),
    ("release", True), ("commit with it open", True), ("release, then close the outer one", False)])
def test_a_delete_in_a_savepoint_is_sent_only_when_it_happened(make, end, sent):
    from finance.models import ProductDB

    row_id, public_id = _saved(make, _product())
    with make() as db:
        outer = db.begin_nested()
        inner = db.begin_nested()
        db.delete(db.get(ProductDB, row_id))
        db.flush()
        if end == "close":
            inner.close()
        elif end == "rollback":
            inner.rollback()
        elif end == "session rollback":
            db.rollback()
        elif end.startswith("release"):
            inner.commit()
        if end.endswith("close the outer one"):
            if inner.is_active:
                inner.close()
            outer.close()
        db.commit()
    with make() as db:
        assert (db.get(ProductDB, row_id) is None) is sent
    assert [(v, p["active"]) for _k, v, p in _sent(make, public_id)] == [(1, True)] + [(2, False)] * sent


@pytest.mark.parametrize("depth", [0, 1, 2, 3])
@pytest.mark.parametrize("flushed", [True, False])
def test_a_begin_block_that_ends_with_an_open_savepoint_saves_nothing(make, depth, flushed):
    """SQLAlchemy gives no moment to write the message then, so the change is refused. Without one it is saved."""
    from finance.models import ProductDB

    row_id, public_id = _saved(make, _product(name="Kept"))

    def rename(db, name, levels):
        with db.begin():
            for _ in range(levels):
                db.begin_nested()
            db.get(ProductDB, row_id).name = name
            if flushed:
                db.flush()

    with make() as db:
        if depth:
            with pytest.raises(RuntimeError, match="savepoint is still open"):
                rename(db, "Lost", depth)
        with make() as other:
            assert other.get(ProductDB, row_id).name == "Kept"
        assert [v for _k, v, _p in _sent(make, public_id)] == [1]
        rename(db, "Renamed", 0)  # the same session works again
    assert [(v, p["name"]) for _k, v, p in _sent(make, public_id)] == [(1, "Kept"), (2, "Renamed")]


def test_an_open_savepoint_is_no_problem_while_the_link_is_off(make, monkeypatch):
    from config import Config
    from finance.models import ProductDB

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", False)
    row_id, _public_id = _saved(make, _product())
    with make() as db, db.begin():
        db.begin_nested()
        db.get(ProductDB, row_id).name = "Renamed"
    with make() as db:
        assert (db.get(ProductDB, row_id).name, db.get(ProductDB, row_id).record_version) == ("Renamed", 2)


@pytest.mark.parametrize("fails_at", [1, 2])
def test_a_message_that_cannot_be_written_stops_the_change(make, monkeypatch, fails_at):
    """Of two changes the first or the second message fails. Trying the commit again is refused until a rollback."""
    from finance.models import ProductDB
    from platform_link import link as link_module

    rows, send, calls = [_saved(make, _product(name="Kept")) for _ in range(2)], link_module.send, []

    def broken(*args, **kw):
        calls.append(1)
        if len(calls) == fails_at:
            raise RuntimeError("made-up failure")
        return send(*args, **kw)

    def rename(db, name):
        for row_id, _public_id in rows:
            db.get(ProductDB, row_id).name = name

    def state():
        with make() as other:
            return [(other.get(ProductDB, r).name, [(v, p["name"]) for _k, v, p in _sent(make, public_id)])
                    for r, public_id in rows]

    monkeypatch.setattr(link_module, "send", broken)
    with make() as db:
        rename(db, "Lost")
        with pytest.raises(RuntimeError, match="made-up failure"):
            db.commit()
        for _ in range(2):
            with pytest.raises(RuntimeError, match="roll back"):
                db.commit()
        db.rollback()
        assert state() == [("Kept", [(1, "Kept")])] * 2
        rename(db, "Second try")
        db.commit()
    assert state() == [("Second try", [(1, "Kept"), (2, "Second try")])] * 2


# ---- two people at once, on PostgreSQL -------------------------------------------------------------------------------

def _at_once(first, second):
    """Runs `second` in a thread between the save and the commit of `first`, and checks that it had to wait."""
    done, errors = threading.Event(), []

    def run():
        try:
            second()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        done.set()

    thread = threading.Thread(target=run)
    with first() as db:
        db.flush()
        thread.start()
        assert not done.wait(1), "the second save did not wait for the first"
        db.commit()
    thread.join(20)
    assert done.is_set() and not errors, errors


def test_two_people_editing_one_product_get_two_versions(pg):  # noqa: F811
    from finance.models import ProductDB

    row_id, public_id = _saved(pg, _product(name="Before", code="OLD"))
    with pg() as late:
        stale = late.get(ProductDB, row_id)  # read before the first save
        assert stale.record_version == 1

        def first():
            db = pg()
            db.get(ProductDB, row_id).name = "After"
            return db

        def second():
            stale.code = "NEW"
            late.commit()

        _at_once(first, second)
    assert [(v, p["name"], p["code"]) for _k, v, p in _sent(pg, public_id)] == [
        (1, "Before", "OLD"), (2, "After", "OLD"), (3, "After", "NEW")]


@pytest.mark.parametrize("second_change", ["add", "delete the same"])
def test_two_people_changing_the_holidays_get_two_versions(pg, second_change):  # noqa: F811
    from models_db import HolidayDB

    row_id, _none = _saved(pg, _holiday("First Day", "2031-01-01"))

    def first():
        db = pg()
        db.get(HolidayDB, row_id).name = "Renamed Day"
        return db

    def second():
        with pg() as db:
            if second_change == "add":
                db.add(_holiday("Second Day", "2031-02-02"))
            else:
                db.delete(db.get(HolidayDB, row_id))
            db.commit()

    _at_once(first, second)
    last = ["Renamed Day", "Second Day"] if second_change == "add" else []
    assert [(v, [d["name"] for d in p["holidays"]]) for _k, v, p in _sent(pg, "holidays")] == [
        (2, ["First Day"]), (3, ["Renamed Day"]), (4, last)]


# ---- link off --------------------------------------------------------------------------------------------------------

def test_with_the_link_off_versions_rise_and_a_normal_save_costs_the_same(make, monkeypatch):
    from config import Config
    from db import get_engine
    from finance.models import ProductDB
    from models_db import UserDB

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", False)
    statements = []

    def note(_conn, _cursor, statement, *_rest):
        statements.append(statement)

    def writes(run):
        statements.clear()
        run()
        return [re.sub(r"\s+", " ", s).split(" SET ")[0].split(" (")[0] for s in statements
                if not s.startswith("SELECT")]

    event.listen(get_engine(), "before_cursor_execute", note)
    try:
        product, person, holiday = _product(), _user(), _holiday()
        assert writes(lambda: _saved(make, product)) == ["INSERT INTO finance_products", "INSERT INTO audit_log"]
        assert writes(lambda: _saved(make, person)) == ["INSERT INTO users"]
        assert writes(lambda: _saved(make, holiday)) == ["UPDATE holiday_list_version", "INSERT INTO holidays"]
        with make() as db:
            product_id, user_id = db.query(ProductDB.id).order_by(ProductDB.id.desc()).first()[0], \
                db.query(UserDB.id).order_by(UserDB.id.desc()).first()[0]
        audited = ["UPDATE finance_products", "INSERT INTO audit_log"]
        assert writes(lambda: _edit(make, ProductDB, product_id, default_price=5)) == audited
        assert not [s for s in statements if s.startswith("UPDATE") and "record_version" in s]
        assert writes(lambda: _edit(make, ProductDB, product_id, name="Renamed")) == audited
        assert writes(lambda: _edit(make, UserDB, user_id, name="Renamed")) == ["UPDATE users"]
    finally:
        event.remove(get_engine(), "before_cursor_execute", note)
    with make() as db:
        rows = db.get(ProductDB, product_id), db.get(UserDB, user_id)
        assert [r.record_version for r in rows] == [2, 2]
        assert [_sent(make, r.public_id) for r in rows] == [[], []]


def test_the_finance_audit_trail_shows_no_version(make):
    """The version is counted by the system, not decided by a person."""
    from finance.models import ProductDB
    from models_db import AuditLogDB

    row_id, _public_id = _saved(make, _product(name="Before"))
    _edit(make, ProductDB, row_id, name="After")
    with make() as db:
        details = [d for (d,) in db.query(AuditLogDB.details).filter(
            AuditLogDB.target_type == "finance_products", AuditLogDB.target_id == str(row_id))]
    assert len(details) == 2 and not [d for d in details if "record_version" in d or "public_id" in d]


# ---- code that would go around the listener --------------------------------------------------------------------------

MODELS, TABLES = {"UserDB", "ProductDB", "HolidayDB"}, "users|finance_products|holidays"
WRITE_SQL = re.compile(rf"""(?ix)\b(?:insert\s+into|update|delete\s+from|merge\s+into|truncate(?:\s+table)?|copy)\s+
                       (?:only\s+)?(?:["'`]?\w+["'`]?\s*\.\s*)?["'`]?(?:{TABLES})\b""")
WRITES = {"update", "insert", "delete"}
BULK = {"bulk_save_objects", "bulk_insert_mappings", "bulk_update_mappings"}
# file -> how many: the access message raises access_version, which is not a sent field. note_people raises the
# version itself and notes the message (TKT-0b).
KNOWN = {"platform_link/access_changed.py": 1, "platform_link/record_changes.py": 1}


def _names(node) -> set:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}


def _start(node):
    """The variable a chain of calls starts from: `q` in q.filter(...).order_by(...)."""
    while isinstance(node, (ast.Attribute, ast.Call)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return getattr(node, "id", None)


def _aliases(tree) -> tuple[set, set, set]:
    """Other names in the file for the three models and their tables, for update/insert/delete, and for queries."""
    tables, writes, queries = set(MODELS), set(WRITES), set()
    given = [(alias.asname, ast.Name(alias.name)) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
             for alias in n.names if alias.asname]
    for n in ast.walk(tree):
        targets = n.targets if isinstance(n, ast.Assign) else \
            [n.target] if isinstance(n, (ast.AnnAssign, ast.NamedExpr)) and n.value else []
        given += [(t.id, n.value) for t in targets if isinstance(t, ast.Name)]
    before = None
    while before != (before := (len(tables), len(writes), len(queries))):  # an alias of an alias needs another round
        for name, value in given:
            names = _names(value)
            plain = not any(isinstance(n, ast.Call) for n in ast.walk(value))
            last = getattr(value, "attr", getattr(value, "id", None))
            if plain and (last in tables or last == "__table__" and names & tables):
                tables.add(name)
            elif plain and last in writes:
                writes.add(name)
            elif names & tables and names & {"query", "__table__", "aliased"} or _start(value) in queries:
                queries.add(name)
    return tables, writes, queries


def _writes_around_the_session(source: str) -> list[int]:
    """Lines with SQL text, bulk calls, or update/insert/delete statements that write one of the three tables."""
    tree, found = ast.parse(source), set()
    tables, writes, queries = _aliases(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "?" for v in node.values)
        else:
            text = node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""
        if WRITE_SQL.search(text):
            found.add(node.lineno)
        if not isinstance(node, ast.Call):
            continue
        called_on = node.func.value if isinstance(node.func, ast.Attribute) else None
        name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        if name in BULK:
            found.add(node.lineno)
        elif name in writes:
            if called_on is not None and (_names(called_on) & tables and _names(called_on) & {"query", "__table__"}
                                          or _start(called_on) in tables | queries):
                found.add(node.lineno)
            target = node.args[0] if node.args else next(
                (k.value for k in node.keywords if k.arg in ("table", "entity")), None)
            through_session = called_on is not None and _names(called_on) & {"db", "session"}  # db.delete(row)
            if target is not None and _names(target) & tables and not through_session:
                found.add(node.lineno)
    return sorted(found)


@pytest.mark.parametrize("line, refused", [
    ("db.execute(text('UPDATE users SET name = 1'))", True),
    ("db.execute(text(f'DELETE FROM  holidays WHERE id = {x}'))", True),
    ("db.execute(update(UserDB).where(UserDB.id == 1).values(name='x'))", True),
    ("db.execute(sa.insert(models.ProductDB).values(name='x'))", True),
    ("db.query(HolidayDB).filter(HolidayDB.id == 1).delete()", True),
    ("q = db.query(UserDB)\nq.update({'name': 'x'})", True),
    ("ProductDB.__table__.update().values(name='x')", True),
    ("db.bulk_save_objects(rows)", True),
    ("t = UserDB.__table__\ndb.execute(update(t).values(name='x'))", True),
    ("t = UserDB.__table__\nt2 = t\ndb.execute(t2.delete())", True),
    ("from models_db import UserDB as Person\ndb.execute(update(Person).values(name='x'))", True),
    ("from models_db import UserDB as Person\nq = db.query(Person)\nq2 = q.filter()\nq2.delete()", True),
    ("import models_db as m\ndb.execute(update(m.UserDB).values(name='x'))", True),
    ("from sqlalchemy import update as change\ndb.execute(change(UserDB).values(name='x'))", True),
    ("from sqlalchemy.dialects.postgresql import insert as pg_insert\npg_insert(HolidayDB)", True),
    ("db.execute(text('UPDATE \"public\".\"users\" SET name = 1'))", True),
    ("db.execute(text('INSERT INTO public . holidays VALUES (1)'))", True),
    ("from models_db import UserRoleDB as Link\ndb.execute(update(Link).values(area='x'))", False),
    ("db.delete(user)", False),
    ("db.delete(db.get(UserDB, 1))", False),
    ("q = db.query(UserDB)\nq.filter(UserDB.id == 1).delete()", True),
    ("user = db.query(UserDB).first()\ndb.query(UserRoleDB).filter(UserRoleDB.user_id == user.id).delete()", False),
    ("db.execute(text('UPDATE user_roles SET area = 1'))", False),
])
def test_the_check_below_knows_what_goes_around_the_session(line, refused):
    assert bool(_writes_around_the_session(line)) is refused


def test_no_code_changes_these_tables_around_the_session():
    """Bulk statements and direct SQL skip platform_link/record_changes.py, so Support would never hear of the change.
    Load the row and change it through the session. Migrations are not checked: Support gets their result with "send
    everything" (MSG-3d)."""
    found = {}
    for folder, dirs, files in os.walk(BE):
        dirs[:] = [d for d in dirs if d not in ("tests", "migrations", "__pycache__", "venv", ".venv", "node_modules")]
        for name in files:
            if name.endswith(".py"):
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as fh:
                    lines = _writes_around_the_session(fh.read())
                if lines:
                    found[os.path.relpath(path, BE).replace(os.sep, "/")] = lines
    assert {path: len(lines) for path, lines in found.items()} == KNOWN, found
