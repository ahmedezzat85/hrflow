"""SYS-1a: the base of M8. The desk tables, their rules in the database, the rights of the runtime login, version
numbers, and the guard that keeps a line with a system in place. Made-up data only."""
import datetime as dt
import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, create_engine, delete, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.clients import api as clients
from app.clients import moving
from app.clients.models import ClientProduct, ClientSite
from app.desk.models import ProductRelease, SiteSystem, VersionRecord
from app.desk.versions import version_parts
from app.db import Base
from app.registry import load_all_models
from tests.test_clients_editing import editor  # noqa: F401  (fixture)
from tests.test_clients_products import _add, _archive, _lines, _new_client, client, products  # noqa: F401
from tests.test_clients_search import app, db, hrflow, owner, sign_in  # noqa: F401

DAY = dt.date(2026, 6, 10)
NOTE = "Made-up note"


def _new(db, row):  # noqa: F811
    db.add(row)
    db.flush()
    return row


@pytest.fixture()
def line(db, client, products) -> ClientProduct:  # noqa: F811
    row = _new(db, ClientProduct(client_id=client.id, site_id=client.main_site, product_id=products()))
    db.commit()
    return row


def _release(db, product_id, number="8.1", **kw) -> ProductRelease:  # noqa: F811
    values = {"product_id": product_id, "number": number, "parts": version_parts(number), "released_on": DAY,
              "created_by": "u-1001"}
    return _new(db, ProductRelease(**values | kw))


def _system(db, line, **kw) -> SiteSystem:  # noqa: F811
    return _new(db, SiteSystem(**{"client_product_id": line.id, "created_by": "u-1001"} | kw))


def _record(db, system, release=None, kind="upgrade", **kw) -> VersionRecord:  # noqa: F811
    values = {"system_id": system.id, "kind": kind, "release_id": release and release.id, "happened_on": DAY,
              "recorded_by": "u-1001"}
    return _new(db, VersionRecord(**values | kw))


def _refused(db, make, rule):  # noqa: F811
    with pytest.raises(IntegrityError, match=rule):
        with db.begin_nested():
            make()


# ---- The migration ---------------------------------------------------------------------------------------------------

def _desk_tables() -> set[str]:
    load_all_models()
    return {name for name in Base.metadata.tables if name.startswith("desk.")}


def test_the_migration_matches_the_models(migrated):
    tables = _desk_tables()
    engine = create_engine(migrated.owner_url)
    try:
        with engine.connect() as c:
            wanted = {"include_schemas": True, "compare_type": True, "compare_server_default": True,
                      "include_name": lambda name, kind, parent: kind != "table"
                      or f"{parent['schema_name']}.{name}" in tables,
                      "include_object": lambda obj, name, kind, *_: kind != "table" or obj.fullname in tables}
            assert compare_metadata(MigrationContext.configure(c, opts=wanted), Base.metadata) == []
            # Alembic does not compare check constraints.
            found = set(c.execute(text("SELECT conname FROM pg_constraint WHERE contype = 'c' AND conrelid = "
                                       "ANY(CAST(:t AS regclass[]))"), {"t": sorted(tables)}).scalars())
    finally:
        engine.dispose()
    modelled = {str(k.name) for t in tables for k in Base.metadata.tables[t].constraints
                if isinstance(k, CheckConstraint)}
    assert found == modelled and len(tables) == 12


def test_down_and_up_again(migrated):
    from alembic import command

    from app.migrate import alembic_config

    engine = create_engine(migrated.owner_url)
    there = text("SELECT count(*) FROM pg_tables WHERE schemaname = 'desk'")
    try:
        command.downgrade(alembic_config(migrated.owner_url), "0010")
        with engine.connect() as c:
            assert c.execute(there).scalar_one() == 0
    finally:
        command.upgrade(alembic_config(migrated.owner_url), "head")
        engine.dispose()


# ---- Version numbers -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("number, parts", [("8", [8, 0, 0, 0]), ("8.1", [8, 1, 0, 0]), ("12.4.0.3", [12, 4, 0, 3])])
def test_a_version_number_has_up_to_four_parts(number, parts):
    assert version_parts(number) == parts


@pytest.mark.parametrize("number", ["", "8.", ".8", "8..1", "1.2.3.4.5", "8 SP1", "v8", "-1", "8,1", "1234567",
                                    " 8", "8\n", "٨"])
def test_anything_else_is_not_a_version_number(number):
    assert version_parts(number) is None


def test_2_10_is_after_2_9_in_the_database(db, products):  # noqa: F811
    product = products()
    for number in ("2.9", "2.10", "2.1.3", "2.2"):
        _release(db, product, number)
    ordered = db.scalars(select(ProductRelease.number).where(ProductRelease.product_id == product)
                         .order_by(ProductRelease.parts))
    assert list(ordered) == ["2.1.3", "2.2", "2.9", "2.10"]


def test_one_number_in_two_spellings_is_one_number_per_product(db, products):  # noqa: F811
    product, other = products(), products("Other Example")
    _release(db, product, "8.1")
    _refused(db, lambda: _release(db, product, "8.1.0"), "uq_product_release_number")
    _release(db, other, "8.1.0")


# ---- Rules in the database -------------------------------------------------------------------------------------------

def test_a_release_keeps_its_rules(db, products):  # noqa: F811
    product = products()
    elsewhere = _release(db, products("Other Example"))
    _refused(db, lambda: _release(db, product, state="known_fault"), "ck_product_release_fault")
    _refused(db, lambda: _release(db, product, state="known_fault", fault=" \n"), "ck_product_release_fault")
    _refused(db, lambda: _release(db, product, state="withdrawn"), "ck_product_release_state")
    _refused(db, lambda: _release(db, product, parts=[8, 1]), "ck_product_release_parts")
    _refused(db, lambda: _release(db, product, fixed_in_id=elsewhere.id), "fk_product_release_fixed_in")
    fixed = _release(db, product, "8.2")
    _release(db, product, state="known_fault", fault="Made-up fault", fixed_in_id=fixed.id)


def test_a_history_entry_keeps_its_rules(db, line):  # noqa: F811
    system = _system(db, line)
    release = _release(db, line.product_id)
    first = _record(db, system, release, kind="first_installation")
    second_system = _system(db, line, name="Second server")
    _refused(db, lambda: _record(db, system, release, kind="guess"), "ck_version_record_kind")
    _refused(db, lambda: _record(db, system, None), "ck_version_record_release")
    _refused(db, lambda: _record(db, system, release, kind="settings_change", note=NOTE), "ck_version_record_release")
    _refused(db, lambda: _record(db, system, None, kind="settings_change"), "ck_version_record_note")
    _refused(db, lambda: _record(db, system, release, kind="correction", note=NOTE), "ck_version_record_corrects")
    _refused(db, lambda: _record(db, system, release, corrects_id=first.id), "ck_version_record_corrects")
    _refused(db, lambda: _record(db, system, release, kind="correction", corrects_id=first.id),
             "ck_version_record_note")
    _refused(db, lambda: _record(db, second_system, release, kind="correction", corrects_id=first.id, note=NOTE),
             "fk_version_record_corrects")
    fixed = _record(db, system, release, kind="correction", corrects_id=first.id, note=NOTE)
    _refused(db, lambda: _record(db, system, release, kind="correction", corrects_id=first.id, note=NOTE),
             "uq_version_record_corrects_id")
    _record(db, system, release, kind="correction", corrects_id=fixed.id, note=NOTE)  # a correction can be corrected
    settings = _record(db, system, None, kind="settings_change", note=NOTE)
    _record(db, system, None, kind="correction", corrects_id=settings.id, note=NOTE)  # no version to invent


def test_history_cannot_be_changed_or_deleted_by_the_runtime_login(db, app_engine, line):  # noqa: F811
    release = _release(db, line.product_id)
    _record(db, _system(db, line), release)
    db.commit()
    for statement in ("UPDATE desk.version_record SET note = 'x'", "DELETE FROM desk.version_record",
                      "DELETE FROM desk.site_system"):
        with app_engine.connect() as c, pytest.raises(ProgrammingError, match="permission denied"):
            c.execute(text(statement))


def test_a_release_is_removed_only_while_no_history_names_it(db, line):  # noqa: F811
    used, unused = _release(db, line.product_id), _release(db, line.product_id, "8.2")
    _record(db, _system(db, line), used)
    db.commit()
    db.delete(unused)
    db.commit()
    with pytest.raises(IntegrityError, match="fk_version_record_release_id"):
        db.delete(used)
        db.commit()


# ---- The line guard (decision 4) -------------------------------------------------------------------------------------

def _shown(editor, client, product_id):  # noqa: F811
    assert _add(editor, client, product_id).status_code == 200
    return next(row for row in _lines(editor, client) if row["product_id"] == product_id)


def _change_product(editor, client, shown, product_id):  # noqa: F811
    body = {key: shown[key] for key in ("site_id", "bought", "installed_on", "version")}
    return editor.put(f"/api/clients/{client.id}/products/{shown['id']}",
                      json=body | {"product_id": product_id, "distributor_id": ""})


def _retire(db, system):  # noqa: F811
    system.no_longer_in_use_since = DAY
    db.commit()


def test_a_line_with_a_system_keeps_its_place(editor, db, client, products):  # noqa: F811
    shown = _shown(editor, client, products())
    system = _system(db, db.get(ClientProduct, shown["id"]))
    db.commit()
    refused = _archive(editor, client, shown)
    assert (refused.status_code, refused.json()["detail"]) == (422, "system is recorded")
    other = products("Other Example")
    refused = _change_product(editor, client, shown, other)
    assert (refused.status_code, refused.json()["detail"]) == (422, "line has system")
    _retire(db, system)  # its history is still read through the line
    assert _change_product(editor, client, shown, other).json()["detail"] == "line has system"
    assert _archive(editor, client, shown).status_code == 200


def test_a_site_and_a_client_with_a_system_in_use_stay(editor, db, client, products):  # noqa: F811
    shown = _shown(editor, client, products())
    system = _system(db, db.get(ClientProduct, shown["id"]))
    second = _new(db, ClientSite(client_id=client.id, name="Second site"))
    db.commit()
    seen = editor.get(f"/api/clients/{client.id}").json()
    version = {site["id"]: site["version"] for site in seen["sites"]}
    refused = editor.post(f"/api/clients/{client.id}/sites/{client.main_site}/archive",
                          json={"version": version[client.main_site]})
    assert (refused.status_code, refused.json()["detail"]) == (422, "system is recorded")
    refused = editor.post(f"/api/clients/{client.id}/archive", json={"version": seen["version"]})
    assert (refused.status_code, refused.json()["detail"]) == (422, "system is recorded")
    other = editor.post(f"/api/clients/{client.id}/sites/{second.id}/archive", json={"version": version[second.id]})
    assert other.status_code == 200
    _retire(db, system)
    seen = editor.get(f"/api/clients/{client.id}").json()
    assert editor.post(f"/api/clients/{client.id}/archive", json={"version": seen["version"]}).status_code == 200


def test_a_system_follows_its_line_through_a_move(app, db, client, products):  # noqa: F811
    """CON-12: a moved site changes client; a joined one is read at the site it was joined into."""
    right = _new_client(db, "Right Example Hospital")
    product = products()
    moved_site = _new(db, ClientSite(client_id=client.id, name="Annex"))
    joined_line = _new(db, ClientProduct(client_id=client.id, site_id=client.main_site, product_id=product))
    moved_line = _new(db, ClientProduct(client_id=client.id, site_id=moved_site.id, product_id=product))
    joined, moved = _system(db, joined_line), _system(db, moved_line)
    db.commit()
    clients.lock_for_move(db, client.id, {right.id})
    moving.move_records(db, client.id, right.id, {client.main_site: (right.main_site, DAY)})
    db.commit()

    lines = clients.cover_lines(db, [joined.client_product_id, moved.client_product_id])
    assert {line.client_id for line in lines.values()} == {right.id}
    assert lines[joined.client_product_id].counts_at == right.main_site
    assert lines[moved.client_product_id].counts_at == moved_site.id

    counting = clients.line_ids_counting_at(db, [right.main_site, moved_site.id, client.main_site])
    assert counting[joined.client_product_id] == right.main_site
    assert counting[moved.client_product_id] == moved_site.id
    assert client.main_site not in counting.values()  # a joined site holds nothing of its own

    # The line in use at the site joined into counts the system of the joined one, so it cannot be removed.
    kept = db.scalar(select(ClientProduct.id).where(ClientProduct.site_id == right.main_site,
                                                    ClientProduct.archived_at.is_(None)))
    guard_line = next(iter(clients.cover_lines(db, [kept]).values()))
    assert joined.client_product_id in guard_line.family


def test_a_system_of_a_joined_site_keeps_the_site_joined_into_in_place(editor, db, client, products):  # noqa: F811
    """CON-12: the system stays on the joined site's line, and guards the line, site and client it is read at. Also when
    that site was itself joined on into another."""
    right = _new_client(db, "Right Example Hospital")
    product = products()
    second = _new(db, ClientSite(client_id=right.id, name="Second site"))
    third = _new(db, ClientSite(client_id=right.id, name="Third site"))
    old = _new(db, ClientProduct(client_id=client.id, site_id=client.main_site, product_id=product))
    _system(db, old)
    db.commit()
    clients.lock_for_move(db, client.id, {right.id})
    moving.move_records(db, client.id, right.id, {client.main_site: (second.id, DAY)})
    db.commit()
    moving._join_lines(db, second.id, third, dt.datetime.now(dt.timezone.utc))  # a later join, second into third
    second.merged_into_id, second.merged_from = third.id, DAY
    second.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()

    seen = editor.get(f"/api/clients/{right.id}").json()
    shown = next(row for row in seen["products"] if row["site_id"] == third.id)
    assert _archive(editor, right, shown).json()["detail"] == "system is recorded"
    other = products("Other Example")
    assert _change_product(editor, right, shown, other).json()["detail"] == "line has system"
    version = next(site["version"] for site in seen["sites"] if site["id"] == third.id)
    refused = editor.post(f"/api/clients/{right.id}/sites/{third.id}/archive", json={"version": version})
    assert refused.json()["detail"] == "system is recorded"
    refused = editor.post(f"/api/clients/{right.id}/archive", json={"version": seen["version"]})
    assert refused.json()["detail"] == "system is recorded"


def test_a_line_without_a_system_is_free(editor, db, client, products):  # noqa: F811
    shown = _shown(editor, client, products())
    assert _change_product(editor, client, shown, products("Other Example")).status_code == 200
