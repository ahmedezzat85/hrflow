"""MSG-3a: the tables of the clients module and the copies from HRFlow. Made-up data only."""
import datetime as dt
import logging
import sys
import uuid

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context
from app.clients.models import Client, ClientContact, ClientProduct, ClientSite, ProductRef, ProductSetting, RecentClient
from app.db import Base
from app.registry import load_all_models
from app.service.models import AuditLog, HolidayRef, StaffRef
from app.service.session import make_session_factory

NOW = dt.datetime(2027, 1, 5, 9, 30, tzinfo=dt.timezone.utc)
NEW_TABLES = {"clients.client", "clients.client_site", "clients.client_contact", "clients.client_product",
              "clients.recent_client", "clients.product_ref", "clients.product_setting", "service.staff_ref",
              "service.holiday_ref"}


@pytest.fixture()
def db(app_engine):
    """A session of the runtime login, for a made-up person."""
    token = context.set_actor(context.Actor(kind="person", person_id="u-1001"))
    with make_session_factory(app_engine)() as session:
        yield session
        session.rollback()
    context.reset_actor(token)


def _add(db, row):
    db.add(row)
    db.flush()
    return row


def _client(db, name="Made-up Clinic", **kw):
    return _add(db, Client(name=name, **kw))


def _site(db, client, name="Main site", **kw):
    return _add(db, ClientSite(client_id=client.id, name=name, **kw))


def _product(db, name="Example Viewer"):
    return _add(db, ProductRef(id=str(uuid.uuid4()), name=name, code="EX", product_type="license", is_active=True,
                               version=1, received_at=NOW))


def _line(site, product, **kw):
    return ClientProduct(**{"client_id": site.client_id, "site_id": site.id, "product_id": product.id} | kw)


def _refused(db, row, rule):
    with pytest.raises(IntegrityError, match=rule):
        with db.begin_nested():
            db.add(row)
            db.flush()


# ---- The migration ---------------------------------------------------------------------------------------------------

def test_the_migration_matches_the_models(migrated):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    load_all_models()
    owner = create_engine(migrated.owner_url)
    try:
        with owner.connect() as c:
            wanted = {"include_schemas": True, "compare_type": True, "compare_server_default": True,
                      "include_name": lambda name, kind, parent: kind != "table"
                      or f"{parent['schema_name']}.{name}" in NEW_TABLES,
                      "include_object": lambda obj, name, kind, *_: kind != "table" or obj.fullname in NEW_TABLES}
            assert NEW_TABLES <= set(Base.metadata.tables)
            assert compare_metadata(MigrationContext.configure(c, opts=wanted), Base.metadata) == []
            # Alembic does not compare check constraints.
            found = set(c.execute(text("SELECT conname FROM pg_constraint WHERE contype = 'c' AND conrelid = "
                                       "ANY(CAST(:t AS regclass[]))"), {"t": sorted(NEW_TABLES)}).scalars())
    finally:
        owner.dispose()
    from sqlalchemy import CheckConstraint

    modelled = {str(k.name) for t in NEW_TABLES for k in Base.metadata.tables[t].constraints
                if isinstance(k, CheckConstraint)}
    assert found == modelled and len(found) == 10


def test_down_and_up_again_keeps_what_was_there(migrated):
    """From the previous release with rows in it, up, down and up again. The owner is not a superuser, so this also shows
    that it can turn pg_trgm on by itself."""
    from alembic import command

    from app.migrate import alembic_config, upgrade

    owner, cfg = create_engine(migrated.owner_url), alembic_config(migrated.owner_url)
    here = text("SELECT table_schema || '.' || table_name FROM information_schema.tables "
                "WHERE table_schema IN ('clients', 'service')")
    try:
        command.downgrade(cfg, "0007")
        with owner.begin() as c:
            assert not c.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar()
            assert not NEW_TABLES & set(c.execute(here).scalars())
            c.execute(text("DROP EXTENSION IF EXISTS pg_trgm"))
            c.execute(text("INSERT INTO service.record_version VALUES ('hrflow', 'made_up', 'r-1', 7)"))
        for _ in range(2):
            upgrade(migrated.owner_url)
            upgrade(migrated.owner_url)
            with owner.begin() as c:
                assert NEW_TABLES <= set(c.execute(here).scalars())
                assert c.execute(text("SELECT version FROM service.record_version WHERE kind = 'made_up'")).scalar() == 7
                c.execute(text("INSERT INTO clients.client (id, name, name_clean) VALUES ('c-1', 'Made-up', 'made-up')"))
            command.downgrade(cfg, "0007")
    finally:
        with owner.begin() as c:
            c.execute(text("DELETE FROM service.record_version WHERE kind = 'made_up'"))
        owner.dispose()
        upgrade(migrated.owner_url)


# ---- The runtime login -----------------------------------------------------------------------------------------------

def test_the_runtime_login_can_write_every_new_table(db):
    client = _client(db, name_ar="عيادة تجريبية", legal_name="Made-up Clinic LLC", tax_number="100-200-300",
                     address="1 Example Road", city="Cairo", phone="+20 100 000 0001", note="Made-up note")
    dealer, site, product = _client(db, "Made-up Supplies", added_as_distributor=True), _site(db, client), _product(db)
    rows = [
        client, site, product,
        ClientContact(client_id=client.id, site_id=site.id, name="Mona Example", job_title="Manager",
                      phone="0100 000 0002", email="mona@example.test", is_main=True),
        _line(site, product, bought="distributor", distributor_id=dealer.id, installed_on=dt.date(2026, 3, 14)),
        ProductSetting(product_id=product.id, is_supported=True),
        RecentClient(person_id="u-1001", client_id=client.id, opened_at=NOW),
        StaffRef(id=str(uuid.uuid4()), name="Mona Example", email="mona@example.test", is_active=True, version=1,
                 received_at=NOW),
        HolidayRef(name="Example Day", first_day=dt.date(2027, 1, 7), last_day=dt.date(2027, 1, 7), version=1,
                   received_at=NOW),
    ]
    db.add_all(rows)
    db.flush()
    assert {r.__table__.fullname for r in rows} == NEW_TABLES
    client.city, client.archived_at = "Giza", NOW
    rows[-1].name = "Another Example Day"
    db.flush()
    db.expire_all()
    assert (client.city, client.version, site.time_zone) == ("Giza", 2, "Africa/Cairo")
    for row in rows[-4:]:
        db.delete(row)
    db.flush()


@pytest.mark.parametrize("table", ["client", "client_site", "client_contact", "client_product"])
def test_the_runtime_login_archives_and_never_deletes(app_engine, table):
    for statement in (f"DELETE FROM clients.{table}", f"ALTER TABLE clients.{table} ADD COLUMN x int"):
        with app_engine.connect() as c, pytest.raises(ProgrammingError, match="permission denied|must be owner"):
            c.execute(text(statement))


# ---- Rules kept by the database --------------------------------------------------------------------------------------

def test_a_client_needs_a_name_and_nothing_else(db):
    assert _client(db).version == 1
    for blank in ("", "   ", "ـَ"):
        _refused(db, Client(name=blank), "ck_client_name")


def test_one_active_line_per_site_and_product(db):
    client = _client(db)
    site, other, product = _site(db, client), _site(db, client, "Second site"), _product(db)
    first = _add(db, _line(site, product))
    _refused(db, _line(site, product), "uq_client_product_active")
    _add(db, _line(other, product))
    first.archived_at = NOW
    db.flush()
    _add(db, _line(site, product))


def test_a_site_name_is_unique_among_the_active_sites_of_a_client(db):
    client = _client(db)
    first = _site(db, client, "الفرع الرئيسي")
    _refused(db, ClientSite(client_id=client.id, name="الفرع  الرئيسى"), "uq_client_site_active_name")
    _site(db, _client(db, "Another Clinic"), "الفرع الرئيسي")
    first.archived_at = NOW
    db.flush()
    _site(db, client, "الفرع الرئيسى")


def test_one_main_contact_per_client(db):
    client = _client(db)
    first = _add(db, ClientContact(client_id=client.id, name="Mona Example", is_main=True))
    _add(db, ClientContact(client_id=client.id, name="Omar Example"))
    _refused(db, ClientContact(client_id=client.id, name="Sara Example", is_main=True), "uq_client_contact_main")
    first.archived_at = NOW
    db.flush()
    _add(db, ClientContact(client_id=client.id, name="Sara Example", is_main=True))


def test_a_contact_and_a_product_belong_to_a_site_of_the_same_client(db):
    client, other, product = _client(db), _client(db, "Another Clinic"), _product(db)
    site = _site(db, client)
    _refused(db, ClientContact(client_id=other.id, site_id=site.id, name="Mona Example"), "site_of_client")
    _refused(db, _line(site, product, client_id=other.id), "site_of_client")


def test_how_a_product_was_bought(db):
    client, dealer = _client(db), _client(db, "Made-up Supplies")
    site, product = _site(db, client), _product(db)
    for wrong, rule in ((dict(bought="distributor"), "ck_client_product_distributor"),
                        (dict(bought="direct", distributor_id=dealer.id), "ck_client_product_distributor"),
                        (dict(distributor_id=dealer.id), "ck_client_product_distributor"),
                        (dict(bought="other"), "ck_client_product_bought"),
                        (dict(bought="distributor", distributor_id=client.id), "not_through_itself")):
        _refused(db, _line(site, product, **wrong), rule)
    assert _add(db, _line(site, product)).bought == "not_set"  # not the same as direct
    _add(db, _line(site, _product(db), bought="direct"))
    _add(db, _line(site, _product(db), bought="distributor", distributor_id=dealer.id))


def test_support_is_never_invoiced_as_the_product_itself(db):
    product, other = _product(db), _product(db, "Example Support")
    _refused(db, ProductSetting(product_id=product.id, invoice_as_product_id=product.id), "ck_product_setting_invoice_as")
    setting = _add(db, ProductSetting(product_id=product.id, invoice_as_product_id=other.id))
    assert setting.is_supported is False and setting.included_in_subscription is False


def test_the_second_of_two_editors_is_refused(db, app_engine):
    client = _client(db)
    db.commit()
    with make_session_factory(app_engine)() as second:
        theirs = second.get(Client, client.id)
        client.city = "Cairo"
        db.commit()
        theirs.city = "Giza"
        with pytest.raises(StaleDataError):
            second.flush()
        second.rollback()
    db.refresh(client)
    assert (client.city, client.version) == ("Cairo", 2)


# ---- Search columns and the audit ------------------------------------------------------------------------------------

def test_cleaned_columns_follow_the_typed_values(db):
    client = _client(db, "  Al Noor   CLINIC ", name_ar="مُستشفى النّور", legal_name="Al Noor LLC", tax_number="١٠٠-200",
                     phone="0100 000 0001")
    assert (client.name_clean, client.name_ar_clean, client.legal_name_clean, client.tax_number_clean,
            client.phone_clean) == ("al noor clinic", "مستشفي النور", "al noor llc", "100200", "201000000001")
    client.name, client.name_ar, client.phone = "Al Amal", "", None
    db.flush()
    assert (client.name_clean, client.name_ar_clean, client.phone_clean) == ("al amal", None, None)
    contact = _add(db, ClientContact(client_id=client.id, name="Mona Example", phone="0020 100 000 0002"))
    assert contact.phone_clean == "201000000002"


def test_close_spellings_are_found_in_both_languages_by_the_runtime_login(db):
    for english, arabic in (("Example Radiology Center", "مركز المثال للأشعة"), ("Other Dental House", "بيت الأسنان")):
        _client(db, english, name_ar=arabic)
    for column, typed in ((Client.name_clean, "exampel radiolgy center"), (Client.name_ar_clean, "مركز المثل للاشعه")):
        score = func.similarity(column, typed)
        found = db.execute(select(Client.name, score).where(column.op("%")(typed)).order_by(score.desc())).all()
        assert found[0].name == "Example Radiology Center" and found[0][1] > 0.4
        assert "Other Dental House" not in [f.name for f in found]


def test_the_audit_keeps_old_and_new_values_but_no_notes_or_opened_clients(db):
    client = _client(db, note="Made-up private note")
    _add(db, RecentClient(person_id="u-1001", client_id=client.id, opened_at=NOW))
    client.phone, client.note = "0100 000 0001", "Another private note"
    db.flush()
    rows = db.scalars(select(AuditLog).where(AuditLog.entity_id == client.id).order_by(AuditLog.id)).all()
    assert [(r.entity, r.action, r.actor_person_id) for r in rows] == [
        ("clients.client", "insert", "u-1001"), ("clients.client", "update", "u-1001")]
    assert rows[1].changes == {"phone": {"old": None, "new": "0100 000 0001"}, "note": {"changed": True}}
    assert "private" not in repr([r.changes for r in rows]) and "name_clean" not in rows[0].changes
    assert db.scalar(select(func.count()).where(AuditLog.entity == "clients.recent_client")) == 0


def test_a_refused_contact_leaves_no_personal_details_in_the_log(db):
    """PostgreSQL quotes the whole refused row in its error."""
    from platform_kit.logs import JsonFormatter, RedactingFilter

    client = _client(db)
    try:
        _add(db, ClientContact(client_id=client.id, site_id="no-such-site", name=" ", phone="0100 000 0009",
                               email="mona@example.test", job_title="Made-up title"))
    except IntegrityError as exc:
        assert "Made-up title" in str(exc)
        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "unexpected error", (), sys.exc_info())
        assert RedactingFilter().filter(record)
        line = JsonFormatter("support").format(record)
        assert "IntegrityError" in line
        assert not [v for v in ("Made-up title", "0100 000 0009", "201000000009", "mona@") if v in line]
    else:
        pytest.fail("the contact was not refused")
