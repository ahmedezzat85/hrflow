"""MSG-3a: public ids and versions for the products, staff and holidays HRFlow will tell other services about.
Made-up data only."""
import os
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import create_engine, inspect, text

BE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BEFORE, THIS = "0100_user_public_id_default", "0101_record_versions"


def _check_migration(url, monkeypatch, like_production):
    """Up, down and up again with rows in place. Production lacks the new columns before 0101; a database built by
    migrations already has them from 0013 (which makes the products table whole, and adds the users column without its
    rule). Both must end the same."""
    from alembic import command
    from alembic.config import Config as AlembicConfig
    import config as hr_config

    monkeypatch.setattr(hr_config.Config, "DATABASE_URL", url)
    cfg = AlembicConfig(os.path.join(BE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BE, "migrations"))
    command.upgrade(cfg, BEFORE)
    engine = create_engine(url)
    add_product = text("INSERT INTO finance_products (id, name, code, product_type, default_currency, is_active) "
                       "VALUES (:i, :n, :n, 'license', 'USD', :a)")
    try:
        with engine.begin() as c:
            if like_production:
                c.execute(text("DROP INDEX ix_finance_products_public_id"))
                for table, column in (("finance_products", "public_id"), ("finance_products", "record_version"),
                                      ("users", "record_version")):
                    c.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
                c.execute(text("DROP TABLE holiday_list_version"))
            for i in range(9001, 9004):
                if like_production:
                    c.execute(add_product, {"i": i, "n": f"EX-{i}", "a": True})
                else:
                    c.execute(text("INSERT INTO finance_products (id, name, code, product_type, default_currency, is_active, "
                                   "public_id) VALUES (:i, :n, :n, 'license', 'USD', :a, :p)"),
                              {"i": i, "n": f"EX-{i}", "a": True, "p": str(uuid.uuid4())})
            c.execute(text("INSERT INTO users (id, email, name, public_id) VALUES (9001, 'made-up@hrflow.test', 'Made Up', "
                           "'11111111-1111-4111-8111-111111111111')"))
            c.execute(text("INSERT INTO holidays (id, name, start_date, end_date) "
                           "VALUES (9001, 'Example Day', '2027-01-07', '2027-01-07')"))
        for _ in range(2):
            command.upgrade(cfg, THIS)
            with engine.connect() as c:
                products = c.execute(text("SELECT public_id, record_version FROM finance_products WHERE id > 9000")).fetchall()
                assert len({p[0] for p in products}) == 3
                assert all(str(uuid.UUID(p[0])) == p[0] and p[1] == 1 for p in products)
                assert c.execute(text("SELECT record_version FROM users WHERE id = 9001")).scalar() == 1
                assert c.execute(text("SELECT id, version FROM holiday_list_version")).fetchall() == [(1, 1)]
                assert c.execute(text("SELECT name FROM holidays WHERE id = 9001")).scalar() == "Example Day"
            for table, column in (("finance_products", "public_id"), ("finance_products", "record_version"),
                                  ("users", "record_version"), ("holiday_list_version", "version")):
                assert {x["name"]: x for x in inspect(engine).get_columns(table)}[column]["nullable"] is False
            for wrong in ("UPDATE finance_products SET public_id = (SELECT public_id FROM finance_products WHERE id = 9001) "
                          "WHERE id = 9002", "INSERT INTO holiday_list_version (id, version) VALUES (2, 1)"):
                with engine.begin() as c, pytest.raises(Exception, match="(?i)unique|check"):
                    c.execute(text(wrong))
            if engine.dialect.name == "postgresql":  # an earlier release leaves the new columns out (DEP-1)
                with engine.begin() as c:
                    c.execute(add_product, {"i": 8000, "n": "EX-8000", "a": True})
                    made = c.execute(text("DELETE FROM finance_products WHERE id = 8000 "
                                          "RETURNING public_id, record_version")).one()
                assert str(uuid.UUID(made[0])) == made[0] and made[1] == 1
            command.downgrade(cfg, BEFORE)
            seen = inspect(engine)
            assert not {"public_id", "record_version"} & {x["name"] for x in seen.get_columns("finance_products")}
            assert "record_version" not in {x["name"] for x in seen.get_columns("users")}
            assert "holiday_list_version" not in seen.get_table_names()
        command.upgrade(cfg, "head")
    finally:
        engine.dispose()


@pytest.mark.parametrize("like_production", [True, False])
def test_migration_on_sqlite(tmp_path, monkeypatch, like_production):
    _check_migration(f"sqlite:///{tmp_path / 'mig.db'}", monkeypatch, like_production)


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
        _check_migration(admin.rsplit("/", 1)[0] + f"/{name}", monkeypatch, like_production)
    finally:
        with admin_engine.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()


def test_with_the_link_off_products_staff_and_holidays_work_as_before(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import ProductDB
    from models_db import HolidayListVersionDB, UserDB

    def ok(answer):
        assert answer.status_code in (200, 201), answer.text
        body = answer.json()
        assert not {"public_id", "record_version"} & set(body), body
        return body

    def outbox():
        with get_db_context() as db:
            return db.execute(text("SELECT COUNT(*) FROM platform_outbox")).scalar()

    def holidays_version():
        with get_db_context() as db:
            return db.query(HolidayListVersionDB.version).scalar()

    before, holidays_before, code = outbox(), holidays_version(), uuid.uuid4().hex[:8]
    product = ok(app_client.post("/api/finance/products", cookies=admin_cookies, json={
        "name": f"Example {code}", "code": code, "product_type": "license", "default_currency": "USD"}))
    ok(app_client.patch(f"/api/finance/products/{product['id']}", cookies=admin_cookies, json={"name": f"Renamed {code}"}))
    holiday = ok(app_client.post("/api/holidays", cookies=admin_cookies, json={
        "name": f"Example {code}", "start_date": "2031-03-03", "end_date": "2031-03-03"}))
    app_client.delete(f"/api/holidays/{holiday['id']}", cookies=admin_cookies).raise_for_status()
    with get_db_context() as db:
        user = UserDB(email=f"{code}@hrflow.test", name="Made Up")
        db.add(user)
        db.commit()
        user.name = "Made Up Again"
        db.commit()
        row = db.get(ProductDB, product["id"])
        assert row.name == f"Renamed {code}" and str(uuid.UUID(row.public_id)) == row.public_id
        # The versions rise also while the link is off (MSG-3b), so the first "send everything" carries a new number.
        assert (row.record_version, user.record_version) == (2, 2)
        db.delete(user)
        db.delete(row)
        db.commit()
    assert outbox() == before
    assert holidays_version() == holidays_before + 2


def test_with_the_link_off_the_new_tables_load_no_platform_code(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PLATFORM_")}
    env.update(PLATFORM_LINK_ENABLED="false", DATABASE_URL=f"sqlite:///{tmp_path / 'off.db'}")
    probe = ("import sys, models_db, finance.models, routers.holidays, finance.routers.products; "
             "assert not [m for m in sys.modules if m.startswith('platform_kit')], 'platform_kit was imported'")
    done = subprocess.run([sys.executable, "-c", probe], cwd=BE, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


def test_the_messages_never_hold_what_support_must_not_get():
    """Support checks the same examples in support/be/tests/test_m3_contracts.py."""
    messages = pytest.importorskip("platform_kit.messages")
    never = {"product.changed.v1": ("default_unit_price", "default_receiving_account_id", "description"),
             "staff.changed.v1": ("role", "permissions", "employee_id"), "holidays.changed.v1": ("created_by",)}
    for name, fields in never.items():
        example = messages.example(name)
        messages.Envelope.from_dict(example)
        for field in fields:
            wrong = [example["payload"] | {field: "x"}]
            if name == "holidays.changed.v1":
                days = example["payload"]["holidays"]
                wrong.append({"holidays": [days[0] | {field: "x"}, *days[1:]]})
            for payload in wrong:
                with pytest.raises(messages.ContractError):
                    messages.Envelope.from_dict(example | {"payload": payload})


def test_everything_hrflow_can_store_fits_in_a_message():
    messages = pytest.importorskip("platform_kit.messages")
    from finance.models import ProductDB
    from models_db import HolidayDB, UserDB

    def fields(name):
        return messages._validator(name).schema["properties"]

    product, staff = fields("product.changed.v1"), fields("staff.changed.v1")
    day = fields("holidays.changed.v1")["holidays"]["items"]["properties"]
    for rule, column in ((product["name"], ProductDB.name), (product["code"], ProductDB.code),
                         (product["type"], ProductDB.product_type), (staff["name"], UserDB.name),
                         (staff["email"], UserDB.email), (day["name"], HolidayDB.name)):
        assert rule["maxLength"] >= column.type.length, column
