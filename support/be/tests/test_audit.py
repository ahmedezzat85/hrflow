"""BASE-4: who, what and when for every change, kept by the per-field rules, and never changed afterwards."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import Boolean, Numeric, String, Text, create_engine, delete, insert, select, text, update
from sqlalchemy.orm import load_only
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from platform_kit import context
from app.db import Base
from app.registry import load_all_models
from app.service import audit
from app.service.audit import Rule
from app.service.models import AuditLog
from app.service.session import make_session_factory


class DemoBase(DeclarativeBase):
    pass


class Demo(DemoBase):
    """A made-up table with one column per rule."""

    __tablename__ = "audit_demo"
    __table_args__ = {"schema": "service"}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, info={"audit": Rule.KEY})
    price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), info={"audit": Rule.VALUE})
    status: Mapped[str | None] = mapped_column(String(20), info={"audit": Rule.VALUE})
    waived: Mapped[str | None] = mapped_column(String(10), info={"audit": Rule.DECISION})
    released: Mapped[bool] = mapped_column(Boolean, default=False, info={"audit": Rule.DECISION})
    note: Mapped[str | None] = mapped_column(Text, info={"audit": Rule.TEXT})
    connection: Mapped[str | None] = mapped_column(Text, info={"audit": Rule.SECRET})
    file_key: Mapped[str | None] = mapped_column(String(200), info={"audit": Rule.FILE})
    api_token: Mapped[str | None] = mapped_column(String(200), info={"audit": Rule.NEVER})


@pytest.fixture(scope="module")
def demo_table(migrated):
    owner = create_engine(migrated.owner_url)
    DemoBase.metadata.create_all(owner)  # by the owner, so the default grants give the runtime login row access
    yield
    DemoBase.metadata.drop_all(owner)
    owner.dispose()


@pytest.fixture()
def sessions(app_engine, demo_table):
    return make_session_factory(app_engine)


@pytest.fixture()
def person():
    token = context.set_actor(context.Actor(kind="person", person_id="u-1001"))
    cid = context.set_correlation_id("test-correlation-0001")
    yield
    context.reset_correlation_id(cid)
    context.reset_actor(token)


def _rows(session, entity_id):
    return session.scalars(
        select(AuditLog).where(AuditLog.entity_id == str(entity_id)).order_by(AuditLog.id)
    ).all()


def test_every_field_of_every_table_has_a_rule():
    load_all_models()
    assert audit.missing_rules(Base) == []


def test_a_field_without_a_rule_fails():
    class B(DeclarativeBase):
        pass

    class Forgot(B):
        __tablename__ = "forgot"
        id: Mapped[int] = mapped_column(primary_key=True, info={"audit": Rule.KEY})
        amount: Mapped[int]

    assert audit.missing_rules(B) == ["forgot.amount"]


def test_each_rule_keeps_only_what_it_should(sessions, person):
    with sessions() as s:
        d = Demo(price=Decimal("100.5000"), status="draft", note="patient John has a fault",
                 connection="host=10.0.0.5 user=admin pass=x", file_key="tickets/a.pdf", api_token="tok-SECRET")
        s.add(d)
        s.commit()
        d.price = Decimal("120.0000")
        d.status = "agreed"
        d.note = "changed text with patient data"
        d.connection = "host=10.0.0.6"
        d.api_token = "tok-OTHER"
        s.commit()
        rows = _rows(s, d.id)

    assert [r.action for r in rows] == ["insert", "update"]
    created, changed = rows[0].changes, rows[1].changes
    assert created["price"] == {"old": None, "new": "100.5000"}
    assert changed["price"] == {"old": "100.5000", "new": "120.0000"}
    assert changed["status"] == {"old": "draft", "new": "agreed"}
    assert changed["note"] == {"changed": True}
    assert changed["connection"] == {"changed": True}
    assert "api_token" not in created and "api_token" not in changed
    assert "file_key" not in changed and created["file_key"] == {"changed": True}
    flat = repr([r.changes for r in rows])
    for secret in ("John", "patient", "10.0.0", "tok-", "tickets/a.pdf"):
        assert secret not in flat
    assert rows[1].actor_kind == "person" and rows[1].actor_person_id == "u-1001"
    assert rows[1].correlation_id == "test-correlation-0001"
    assert rows[1].at is not None


def test_a_decision_needs_a_person_and_a_reason(sessions, person):
    with sessions() as s:
        d = Demo(status="unpaid")
        s.add(d)
        s.commit()
        d.waived = "yes"
        with pytest.raises(audit.AuditError, match="reason"):
            s.flush()
        s.rollback()

        d = s.get(Demo, d.id)
        with audit.reason(s, "long-standing client, approved by phone"):
            d.waived = "yes"
        s.commit()
        last = _rows(s, d.id)[-1]
    assert last.action == "decision"
    assert last.reason == "long-standing client, approved by phone"
    assert last.changes["waived"] == {"old": None, "new": "yes"}


def test_a_new_record_with_no_decision_needs_no_reason(sessions, person):
    with sessions() as s:
        a, b = Demo(status="unpaid"), Demo(status="unpaid", released=False)
        s.add_all([a, b])
        s.commit()
        assert [r.action for r in _rows(s, a.id)] == ["insert"]
        assert _rows(s, b.id)[0].changes["released"] == {"old": None, "new": False}
        s.add(Demo(released=True))
        with pytest.raises(audit.AuditError, match="reason"):
            s.flush()


def test_the_old_value_is_right_even_when_it_was_not_loaded(sessions, person):
    with sessions() as s:
        d = Demo(price=Decimal("100"))
        s.add(d)
        s.commit()
        mid = d.id
    with sessions() as s:
        d = s.scalars(select(Demo).options(load_only(Demo.id)).where(Demo.id == mid)).one()
        d.price = Decimal("250")
        s.commit()
        assert _rows(s, mid)[-1].changes["price"] == {"old": "100.0000", "new": "250"}
        s.expire(d, ["price"])
        d.price = Decimal("300")
        s.commit()
        assert _rows(s, mid)[-1].changes["price"] == {"old": "250.0000", "new": "300"}


def test_bulk_changes_to_audited_tables_are_refused(sessions, person):
    with sessions() as s:
        d = Demo(price=Decimal("100"))
        s.add(d)
        s.commit()
        for stmt in (update(Demo).where(Demo.id == d.id).values(price=Decimal("300"), waived="yes"),
                     delete(Demo).where(Demo.id == d.id)):
            with pytest.raises(audit.AuditError, match="bulk changes"):
                s.execute(stmt)
            s.rollback()
        assert s.get(Demo, d.id).price == Decimal("100")


def test_every_other_way_of_writing_audited_rows_is_refused(sessions, person):
    with sessions() as s:
        d = Demo(price=Decimal("100"), status="open")
        s.add(d)
        s.commit()
        count = lambda: s.scalar(select(text("count(*)")).select_from(Demo))  # noqa: E731
        before = count()
        attempts = [
            lambda: s.execute(insert(Demo).values(id=uuid.uuid4(), price=Decimal("1"))),
            lambda: s.execute(insert(Demo), [{"id": uuid.uuid4(), "price": Decimal("2")}]),
            lambda: s.bulk_save_objects([Demo(id=uuid.uuid4(), price=Decimal("3"))]),
            lambda: s.bulk_insert_mappings(Demo, [{"id": uuid.uuid4(), "price": Decimal("4")}]),
            lambda: s.bulk_update_mappings(Demo, [{"id": d.id, "price": Decimal("5")}]),
            lambda: s.connection().execute(update(Demo.__table__).where(Demo.__table__.c.id == d.id)
                                           .values(price=Decimal("6"))),
            lambda: s.connection().execute(insert(Demo.__table__).values(id=uuid.uuid4(), price=Decimal("7"))),
            lambda: s.connection().execute(delete(Demo.__table__).where(Demo.__table__.c.id == d.id)),
        ]
        for attempt in attempts:
            with pytest.raises(audit.AuditError, match="bulk changes to service.audit_demo are not audited"):
                attempt()
            s.rollback()
        assert count() == before and s.get(Demo, d.id).price == Decimal("100")
        # The audited way still works and is still recorded.
        d = s.get(Demo, d.id)
        d.price = Decimal("150")
        s.commit()
        assert [r.action for r in _rows(s, d.id)] == ["insert", "update"]


def test_audited_sessions_must_use_the_audited_session_class(app_engine):
    from sqlalchemy.orm import sessionmaker

    with pytest.raises(audit.AuditError, match="AuditedSession"):
        audit.install(sessionmaker(bind=app_engine))


def test_a_decision_by_a_service_is_refused(sessions):
    token = context.set_actor(context.Actor(kind="service", service="hrflow"))
    try:
        with sessions() as s:
            d = Demo(waived="no")
            s.add(d)
            with pytest.raises(audit.AuditError, match="person"):
                with audit.reason(s, "automatic"):
                    pass
    finally:
        context.reset_actor(token)


def test_a_change_without_an_actor_is_refused(sessions):
    with sessions() as s:
        s.add(Demo(status="draft"))
        with pytest.raises(audit.AuditError, match="who"):
            s.flush()


def test_viewing_connection_details_is_recorded_without_the_content(sessions, person):
    with sessions() as s:
        d = Demo(connection="anydesk 123 456 789 pw=xyz")
        s.add(d)
        s.commit()
        audit.record_view(s, d, "connection")
        s.commit()
        last = _rows(s, d.id)[-1]
        with pytest.raises(audit.AuditError):
            audit.record_view(s, d, "status")
    assert last.action == "view" and last.changes == {"connection": {"viewed": True}}


def test_deleting_a_record_is_recorded(sessions, person):
    with sessions() as s:
        d = Demo(status="draft", price=Decimal("5"))
        s.add(d)
        s.commit()
        s.delete(d)
        s.commit()
        last = _rows(s, d.id)[-1]
    assert last.action == "delete"
    assert last.changes["status"] == {"old": "draft", "new": None}


def test_the_runtime_login_cannot_change_or_delete_audit_rows(app_engine, sessions, person):
    with sessions() as s:
        s.add(Demo(status="x"))
        s.commit()
    for statement in ("UPDATE service.audit_log SET reason = 'edited'", "DELETE FROM service.audit_log",
                      "TRUNCATE service.audit_log"):
        with app_engine.connect() as c:
            with pytest.raises(ProgrammingError, match="permission denied"):
                c.execute(text(statement))


def test_not_even_the_owner_can_rewrite_audit_rows(migrated, sessions, person):
    with sessions() as s:
        s.add(Demo(status="y"))
        s.commit()
    owner = create_engine(migrated.owner_url)
    try:
        for statement in ("UPDATE service.audit_log SET reason = 'edited'", "DELETE FROM service.audit_log"):
            with owner.connect() as c:
                with pytest.raises(DBAPIError, match="audit rows can only be added"):
                    c.execute(text(statement))
    finally:
        owner.dispose()


def test_only_the_audit_writes_through_the_raw_connection():
    """Writing through session.connection() skips the audit, so only the audit itself may do it."""
    import pathlib

    app = pathlib.Path(__file__).resolve().parents[1] / "app"
    offenders = [str(p.relative_to(app)) for p in app.rglob("*.py")
                 if ".connection()" in p.read_text(encoding="utf-8") and p.name != "audit.py"]
    assert offenders == []
