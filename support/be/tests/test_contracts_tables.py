"""CON-1a: the base of M5. The tables, their rules in the database, the rights of the runtime login, contract numbers,
events and the guard that keeps lines with cover in place. Made-up data only."""
import datetime as dt
import threading
import uuid
from contextlib import contextmanager
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, create_engine, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.clients import changing, guard
from app.clients.models import Client, ClientProduct, ClientSite
from app.contracts import changes, ending, events, line_guard, numbering, starting
from app.contracts import cover as rules
from app.contracts.models import (Agreement, AgreementLine, AgreementNumber, CoverageDecision, Entitlement, Event,
                                  ManagerRequest, SlaPolicy, SlaTarget)
from app.db import Base
from app.registry import load_all_models
from app.service import audit
from app.service.session import make_session_factory
from app.service.models import AuditLog
from tests.test_clients_editing import editor  # noqa: F401  (fixture)
from tests.test_clients_products import _add, _archive, _lines, client, products  # noqa: F401
from tests.test_clients_search import app, db, hrflow, owner, sign_in  # noqa: F401

TODAY = dt.datetime.now(numbering.CAIRO).date()
YEAR = dt.timedelta(days=365)
DAY = dt.timedelta(days=1)
WHY = "Made-up reason"


@pytest.fixture(autouse=True)
def pinned_today(monkeypatch):
    """TODAY is fixed when the tests are loaded, so it stays the day at Cairo sites also when midnight passes during a
    run. Sites of other time zones keep their own day."""
    for module, name in ((rules, "today_in"), (ending, "today_in"), (starting, "today_in"), (line_guard, "_today")):
        real = getattr(module, name)
        monkeypatch.setattr(module, name, lambda zone, *at, real=real: TODAY if zone == numbering.CAIRO.key else real(zone, *at))


def _new(db, row):  # noqa: F811
    db.add(row)
    db.flush()
    return row


@pytest.fixture()
def line(db, client, products) -> ClientProduct:  # noqa: F811
    row = _new(db, ClientProduct(client_id=client.id, site_id=client.main_site, product_id=products()))
    db.commit()
    return row


def _agreement(db, line, **kw) -> Agreement:  # noqa: F811
    return _new(db, Agreement(**{"number": f"T-{uuid.uuid4().hex[:10]}", "client_id": line.client_id,
                                 "created_by": "u-1001"} | kw))


def _booked(db, line, agreement=None, **kw) -> AgreementLine:  # noqa: F811
    agreement = agreement or _agreement(db, line)
    return _new(db, AgreementLine(**{"agreement_id": agreement.id, "client_product_id": line.id,
                                     "created_by": "u-1001"} | kw))


def _cover(db, line, kind="cloud", start=TODAY, end=TODAY + YEAR, **kw) -> Entitlement:  # noqa: F811
    if kind == "annual" and "agreement_line_id" not in kw:
        kw["agreement_line_id"] = _booked(db, line).id
    values = {"client_product_id": line.id, "site_id": line.site_id, "product_id": line.product_id,
              "guard_site_id": line.site_id, "kind": kind, "start_date": start, "end_date": end,
              "status": "waiting", "created_by": "u-1001"}
    return _new(db, Entitlement(**values | kw))


def _refused(db, make, rule):  # noqa: F811
    with pytest.raises(IntegrityError, match=rule):
        with db.begin_nested():
            make()


# ---- The migration ---------------------------------------------------------------------------------------------------

def _contract_tables() -> set[str]:
    load_all_models()
    return {name for name in Base.metadata.tables if name.startswith("contracts.")}


def test_the_migration_matches_the_models(migrated):
    tables = _contract_tables()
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
    assert found == modelled and len(tables) == 13


def test_the_seeds_are_there_and_not_confirmed(db):  # noqa: F811
    policy = db.scalar(select(SlaPolicy).where(SlaPolicy.is_default))
    assert (policy.name, policy.confirmed_at) == ("Standard", None)
    targets = {t.priority: (t.first_reply_minutes, t.solution_minutes)
               for t in db.scalars(select(SlaTarget).where(SlaTarget.policy_id == policy.id))}
    assert targets == {"critical": (60, 480), "high": (240, 960), "normal": (480, 2400)}
    hours = db.execute(text("SELECT working_days, day_start, day_end, time_zone, confirmed_at "
                            "FROM contracts.business_calendar")).one()
    assert tuple(hours) == ([7, 1, 2, 3, 4], dt.time(9), dt.time(17), "Africa/Cairo", None)


def test_down_and_up_again(migrated):
    from alembic import command

    from app.migrate import alembic_config

    engine = create_engine(migrated.owner_url)
    gone = text("SELECT count(*) FROM pg_tables WHERE schemaname = 'contracts'")
    try:
        command.downgrade(alembic_config(migrated.owner_url), "0008")
        with engine.connect() as c:
            assert c.execute(gone).scalar_one() == 0
    finally:
        command.upgrade(alembic_config(migrated.owner_url), "head")
        engine.dispose()


# ---- Overlap ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("second", ["annual", "cloud", "free", "free_first_year"])
@pytest.mark.parametrize("first", ["annual", "cloud", "free", "free_first_year"])
def test_standing_cover_never_overlaps(db, line, first, second):  # noqa: F811
    if first == second == "free_first_year":
        pytest.skip("only one free first year at all")
    _cover(db, line, first)
    _refused(db, lambda: _cover(db, line, second, start=TODAY + YEAR, end=TODAY + 2 * YEAR),  # the last day is included
             "ex_entitlement_overlap")
    _cover(db, line, second, start=TODAY + YEAR + DAY, end=TODAY + 2 * YEAR)


def test_open_end_runs_for_ever_and_other_cover_does_not_count(db, line):  # noqa: F811
    first = _cover(db, line, end=None)
    _refused(db, lambda: _cover(db, line, "free", start=TODAY + 50 * YEAR, end=None), "ex_entitlement_overlap")
    _cover(db, line, "grace", end=TODAY + 29 * DAY, grace_for_id=first.id)
    _cover(db, line, "on_demand")
    _cover(db, line, status="cancelled", cancel_kind="refused")


def test_moved_cover_is_checked_only_from_the_day_it_counts_at_the_new_site(db, client, line):  # noqa: F811
    other = _new(db, ClientSite(client_id=client.id, name="Second site"))
    there = _new(db, ClientProduct(client_id=client.id, site_id=other.id, product_id=line.product_id))
    _cover(db, there, end=TODAY + YEAR)
    # Cover of the first site that counts at the second only after what is there has ended.
    _cover(db, line, guard_site_id=other.id, guard_from=TODAY + YEAR + DAY, end=TODAY + 2 * YEAR)
    _refused(db, lambda: _cover(db, line, "free", guard_site_id=other.id, guard_from=TODAY + YEAR,
                                start=TODAY, end=TODAY + YEAR), "ex_entitlement_overlap")
    _refused(db, lambda: _cover(db, line, guard_site_id=other.id), "ck_entitlement_guard")


# ---- What the database itself refuses --------------------------------------------------------------------------------

def test_a_line_with_cover_keeps_its_site_and_product(db, client, line, products):  # noqa: F811
    _cover(db, line)
    db.commit()
    other = products("Other Example")

    def move():
        db.get(ClientProduct, line.id).product_id = other
        db.flush()

    _refused(db, move, "fk_entitlement_client_product_id_client_product")


def test_cover_of_a_contract_line_is_for_the_same_product_line(db, client, line, products):  # noqa: F811
    other = _new(db, ClientProduct(client_id=client.id, site_id=client.main_site,
                                   product_id=products("Other Example")))
    booked = _booked(db, other)
    _refused(db, lambda: _cover(db, line, "annual", agreement_line_id=booked.id),
             "fk_entitlement_agreement_line_id_agreement_line")


@pytest.mark.parametrize("values,rule", [
    (dict(kind="annual", agreement_line_id=None), "ck_entitlement_line"),
    (dict(kind="annual", end_date=None), "ck_entitlement_(open_end|line)"),
    (dict(kind="free_first_year", end_date=None), "ck_entitlement_open_end"),
    (dict(kind="grace", end_date=TODAY), "ck_entitlement_grace_source"),
    (dict(status="active"), "ck_entitlement_active"),
    (dict(status="cancelled"), "ck_entitlement_cancelled"),
    (dict(end_date=TODAY - DAY), "ck_entitlement_dates|range"),
])
def test_cover_that_makes_no_sense_is_refused(db, line, values, rule):  # noqa: F811
    with pytest.raises(Exception, match=rule):
        _cover(db, line, **{"kind": values.pop("kind", "cloud")} | (
            {"end": values.pop("end_date")} if "end_date" in values else {}) | values)


def test_an_agreed_contract_needs_payer_dates_and_total(db, line):  # noqa: F811
    _refused(db, lambda: _agreement(db, line, status="agreed"), "ck_agreement_agreed")
    _refused(db, lambda: _agreement(db, line, status="lost", closed_by="u-1001",
                                    closed_at=dt.datetime.now(dt.timezone.utc)), "ck_agreement_closed")
    kept = _agreement(db, line, status="agreed", billed_to_id=line.client_id, start_date=TODAY,
                      end_date=TODAY + YEAR, total=Decimal("1000.10"), currency="USD")
    db.expire(kept)
    assert (kept.total, kept.currency) == (Decimal("1000.10"), "USD")


@pytest.mark.parametrize("kind,actor,reason", [
    ("released", "u-1001", None), ("released", "u-1001", " \n\t"), ("released", None, WHY), ("agreed", "u-1001", WHY),
])
def test_the_database_wants_a_person_and_a_reason_for_a_managers_decision(db, kind, actor, reason):  # noqa: F811
    _refused(db, lambda: _new(db, Event(kind=kind, actor_id=actor, manager_reason=reason)), "ck_event_reason")


def test_a_coverage_answer_and_a_closed_request_name_who(db, line):  # noqa: F811
    _refused(db, lambda: _new(db, CoverageDecision(
        client_product_id=line.id, site_id=line.site_id, product_id=line.product_id, day=TODAY, work_kind="problem",
        result="covered", reason_code="made_up")), "ck_coverage_decision_decider")
    _refused(db, lambda: _new(db, ManagerRequest(kind="release", reason=WHY, asked_by="u-1001", status="accepted",
                                                 answered_by="u-1001", answered_at=dt.datetime.now(dt.timezone.utc))),
             "ck_manager_request_answer")


# ---- Events and audit ------------------------------------------------------------------------------------------------

def test_a_managers_decision_is_an_event_and_audited_with_the_reason(db, line):  # noqa: F811
    cover = _cover(db, line)
    db.commit()
    with events.decision(db, "released", f"  {WHY} ", client_id=line.client_id, entitlement_id=cover.id):
        cover.released_early = True
    db.commit()
    event = db.scalar(select(Event).where(Event.entitlement_id == cover.id))
    assert (event.actor_id, event.manager_reason) == ("u-1001", WHY)
    logged = db.scalars(select(AuditLog).where(AuditLog.entity_id.in_([cover.id, event.id]))).all()
    assert [r.reason for r in logged if r.entity == "contracts.entitlement"][-1] == WHY
    assert {r.reason for r in logged if r.entity == "contracts.event"} == {WHY}
    assert events.record(db, "not_renewing", note="Made-up", entitlement_id=cover.id).manager_reason is None


def test_an_early_release_needs_a_reason(db, line):  # noqa: F811
    cover = _cover(db, line)
    db.commit()
    with pytest.raises(audit.AuditError):
        cover.released_early = True
        db.flush()
    db.rollback()


@pytest.mark.parametrize("reason", ["", "   "])
def test_no_reason_no_decision(db, reason):  # noqa: F811
    ran = []
    with pytest.raises(audit.AuditError):
        with events.decision(db, "released", reason):
            ran.append(True)
    assert not ran


def test_events_are_written_for_a_person_only(db):  # noqa: F811
    token = context.set_actor(context.Actor(kind="service", service="made-up-job"))
    try:
        with pytest.raises(audit.AuditError):
            events.record(db, "imported")
        with pytest.raises(audit.AuditError):
            with events.decision(db, "released", WHY):
                pass
    finally:
        context.reset_actor(token)
    with pytest.raises(ValueError):
        events.record(db, "released")


def _events(db, cover) -> int:  # noqa: F811
    return len(db.scalars(select(Event.id).where(Event.entitlement_id == cover.id)).all())


@pytest.mark.parametrize("failure", ["in the block, before a save", "in the block, after a save", "at the save"])
def test_a_failed_decision_changes_nothing_even_when_the_error_is_caught(db, line, failure):  # noqa: F811
    cover = _cover(db, line)
    db.commit()
    with pytest.raises((ValueError, IntegrityError)):
        with events.decision(db, "released", WHY, entitlement_id=cover.id):
            cover.released_early = True
            if failure == "at the save":
                cover.status = "active"  # without covered_from
            else:
                if failure == "in the block, after a save":
                    db.flush()
                raise ValueError("a made-up rule")
    db.commit()
    assert audit.AUDIT_REASON_KEY not in db.info
    assert (cover.released_early, cover.status, _events(db, cover)) == (False, "waiting", 0)
    assert not db.scalars(select(AuditLog).where(AuditLog.entity_id == cover.id, AuditLog.reason == WHY)).all()
    with events.decision(db, "released", WHY, entitlement_id=cover.id):  # the session is still usable
        cover.released_early = True
    db.commit()
    assert (cover.released_early, _events(db, cover)) == (True, 1)


def test_dates_and_amounts_in_an_event_are_kept_as_text(db):  # noqa: F811
    facts = {"end": TODAY, "lines": [{"amount": Decimal("1000.10")}]}
    kept = {"end": TODAY.isoformat(), "lines": [{"amount": "1000.10"}]}
    plain = events.record(db, "imported", detail=facts)
    with events.decision(db, "hours_changed", WHY, detail=facts):
        pass
    db.commit()
    for event in db.scalars(select(Event)).all():
        if event.id == plain.id or event.kind == "hours_changed":
            db.refresh(event)
            assert event.detail == kept


def test_a_change_of_a_line_alone_is_seen_by_who_saves_the_contract_later(db, line):  # noqa: F811
    booked = _booked(db, line)
    agreement = db.get(Agreement, booked.agreement_id)
    db.commit()
    seen = agreement.version
    changes.touch_agreement(db, agreement.id, seen)
    booked.amount = Decimal("5")
    db.commit()
    assert agreement.version == seen + 1
    with pytest.raises(StaleDataError):
        changes.touch_agreement(db, agreement.id, seen)


# ---- Archiving while a contract is being written ------------------------------------------------------------------

@contextmanager
def _session(app_engine):
    with make_session_factory(app_engine)() as session:
        yield session


def _waits(work):
    """Runs `work` beside the test and checks that it is held back; returns a call that gives its outcome."""
    outcome = []

    def run():
        context.set_actor(context.Actor(kind="person", person_id="u-1002"))
        try:
            outcome.append(work())
        except Exception as failed:  # handed to the test
            outcome.append(failed)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(0.5)
    assert thread.is_alive(), outcome

    def done():
        thread.join(10)
        assert not thread.is_alive()
        return outcome[0]

    return done


def _write_contract(db, client_id, payer_id) -> None:  # noqa: F811
    """What every contract writer does: the clients' locks in the order of their ids, then the rows."""
    for locked in sorted({client_id, payer_id}):
        clients.lock_client(db, locked)
    _new(db, Agreement(number=f"T-{uuid.uuid4().hex[:10]}", client_id=client_id, billed_to_id=payer_id,
                       created_by="u-1001"))


@pytest.mark.parametrize("archived", ["client", "payer"])
@pytest.mark.parametrize("first", ["the contract", "the archive"])
def test_archiving_and_writing_a_contract_wait_for_each_other(db, app, app_engine, client, first, archived):  # noqa: F811
    payer = _payer(db)
    db.commit()
    target = client.id if archived == "client" else payer.id
    with _session(app_engine) as writer, _session(app_engine) as archiver:
        seen = writer.get(Client, target)  # read before the lock, as a screen's request may
        version = seen.version

        def archive():
            changing.set_archived(archiver, target, version, True)

        def write():
            _write_contract(writer, client.id, payer.id)

        if first == "the contract":
            write()
            done = _waits(archive)
            writer.commit()
            assert isinstance(done(), guard.Refused)
        else:
            archive()
            done = _waits(write)
            archiver.commit()
            assert isinstance(done(), clients.RecordChanged)
            assert seen.archived_at is not None  # the old copy was read again
    db.rollback()
    assert bool(db.scalar(select(Agreement.id))) == (first == "the contract")


def test_an_archive_with_an_old_copy_of_the_client_says_it_changed(db, app, app_engine, client):  # noqa: F811
    with _session(app_engine) as archiver:
        seen = archiver.get(Client, client.id)  # held, as by a request that showed it first
        version = seen.version
        db.get(Client, client.id).note = "Made-up note"
        db.commit()
        with pytest.raises(changing.ChangedMeanwhile):
            changing.set_archived(archiver, client.id, version, True)


# ---- Rights of the runtime login -------------------------------------------------------------------------------------

ADD_ONLY = {"coverage_decision", "event", "import_batch", "import_row", "manager_request_target"}


def test_the_runtime_login_cannot_delete_and_cannot_change_what_is_add_only(app_engine):
    for name in sorted(_contract_tables()):
        column = Base.metadata.tables[name].columns.keys()[0]
        statements = [f"DELETE FROM {name}"]
        if name.split(".")[1] in ADD_ONLY:
            statements.append(f"UPDATE {name} SET {column} = {column}")
        for statement in statements:
            with pytest.raises(ProgrammingError, match="permission denied"):
                with app_engine.begin() as c:
                    c.execute(text(statement))
        if name.split(".")[1] not in ADD_ONLY:
            with app_engine.begin() as c:
                c.execute(text(f"UPDATE {name} SET {column} = {column} WHERE false"))


# ---- Contract numbers ------------------------------------------------------------------------------------------------

def test_numbers_go_by_the_year_in_cairo_and_two_people_get_two(db, app_engine):  # noqa: F811
    late = dt.datetime(2190, 12, 31, 23, 0, tzinfo=dt.timezone.utc)  # already the next year in Cairo
    assert numbering.next_number(db, late) == "AGR-2191-0001"
    taken = []

    def other():
        with make_session_factory(app_engine)() as session:
            taken.append(numbering.next_number(session, late))
            session.commit()

    waiting = threading.Thread(target=other)
    waiting.start()
    waiting.join(0.5)
    assert waiting.is_alive() and not taken  # held until the first one commits
    db.commit()
    waiting.join(10)
    assert taken == ["AGR-2191-0002"]
    assert db.get(AgreementNumber, 2191).last == 2


# ---- The guard on lines, sites and clients ---------------------------------------------------------------------------

def _line_on_page(browser, client, products):
    assert _add(browser, client, products()).status_code == 200
    return _lines(browser, client)[0]


def _stored(db, shown) -> ClientProduct:  # noqa: F811
    return db.get(ClientProduct, shown["id"])


def _archive_client(browser, client, db):  # noqa: F811
    version = db.execute(select(Client.version).where(Client.id == client.id)).scalar_one()
    db.rollback()
    return browser.post(f"/api/clients/{client.id}/archive", json={"version": version})


@pytest.mark.parametrize("hangs", ["cover_today", "cover_ends_today", "cover_later", "waiting_open_end", "deal"])
def test_a_line_with_cover_or_an_open_contract_stays(db, editor, client, products, hangs):  # noqa: F811
    shown = _line_on_page(editor, client, products)
    line = _stored(db, shown)
    if hangs == "deal":
        _booked(db, line)
    else:
        start, end = {"cover_today": (TODAY - DAY, TODAY + DAY), "cover_ends_today": (TODAY - DAY, TODAY),
                      "cover_later": (TODAY + DAY, TODAY + YEAR), "waiting_open_end": (TODAY - YEAR, None)}[hangs]
        _cover(db, line, start=start, end=end)
    db.commit()
    for answer in (_archive(editor, client, shown), _archive_client(editor, client, db)):
        assert (answer.status_code, answer.json()["detail"]) == (422, "cover or contract stands")
    assert len(_lines(editor, client)) == 1


def test_the_product_of_a_line_with_old_cover_is_fixed_but_it_can_be_removed(db, editor, client, products):  # noqa: F811
    shown = _line_on_page(editor, client, products)
    _cover(db, _stored(db, shown), start=TODAY - YEAR, end=TODAY - DAY)
    db.commit()
    body = {key: shown[key] for key in ("site_id", "bought", "installed_on", "version")}
    answer = editor.put(f"/api/clients/{client.id}/products/{shown['id']}",
                        json=body | {"product_id": products("Other Example"), "distributor_id": ""})
    assert (answer.status_code, answer.json()["detail"]) == (422, "line has cover")
    assert _archive(editor, client, shown).status_code == 200


def test_a_site_with_cover_stays(db, editor, client, products):  # noqa: F811
    other = _new(db, ClientSite(client_id=client.id, name="Second site"))
    there = _new(db, ClientProduct(client_id=client.id, site_id=other.id, product_id=products()))
    cover = _cover(db, there)
    db.commit()
    url = f"/api/clients/{client.id}/sites/{other.id}/archive"
    answer = editor.post(url, json={"version": other.version})
    assert (answer.status_code, answer.json()["detail"]) == (422, "cover or contract stands")
    cover.status, cover.cancel_kind = "cancelled", "refused"
    db.commit()
    assert editor.post(url, json={"version": other.version}).status_code == 200


def test_a_payer_of_an_open_contract_stays(db, editor, client, products):  # noqa: F811
    shown = _line_on_page(editor, client, products)
    payer = _new(db, Client(name="Made-up Payer"))
    _new(db, ClientSite(client_id=payer.id, name="Main site"))
    _agreement(db, _stored(db, shown), billed_to_id=payer.id)
    db.commit()
    answer = _archive_client(editor, payer, db)
    assert (answer.status_code, answer.json()["detail"]) == (422, "cover or contract stands")


def _payer(db) -> Client:  # noqa: F811
    payer = _new(db, Client(name=f"Made-up Payer {uuid.uuid4().hex[:6]}"))
    _new(db, ClientSite(client_id=payer.id, name="Main site"))
    return payer


def _active(db, line, payer, header_end, cover_end, **kw) -> None:  # noqa: F811
    """An active contract with one line; its cover ends on `cover_end`, whatever the contract's own dates say."""
    agreement = _agreement(db, line, status="active", billed_to_id=payer.id, start_date=TODAY - YEAR,
                           end_date=header_end, total=Decimal("100"), **kw)
    booked = _booked(db, line, agreement, start_date=TODAY - YEAR, end_date=TODAY + YEAR, added_later=True)
    _cover(db, line, "annual", start=TODAY - YEAR, end=cover_end, agreement_line_id=booked.id)


def test_a_payer_stays_while_a_later_added_line_is_covered(db, editor, client, products):  # noqa: F811
    line = _stored(db, _line_on_page(editor, client, products))
    payer = _payer(db)
    _active(db, line, payer, header_end=TODAY - 8 * DAY, cover_end=TODAY + 18 * DAY)
    db.commit()
    answer = _archive_client(editor, payer, db)
    assert (answer.status_code, answer.json()["detail"]) == (422, "cover or contract stands")


def test_cover_cut_off_yesterday_holds_nothing_whatever_the_lines_say(db, editor, client, products):  # noqa: F811
    shown = _line_on_page(editor, client, products)
    payer = _payer(db)
    _active(db, _stored(db, shown), payer, header_end=TODAY + YEAR, cover_end=TODAY - DAY,
            end_scheduled_on=TODAY - DAY, end_scheduled_by="u-1001", end_scheduled_at=dt.datetime.now(dt.timezone.utc))
    db.commit()
    assert _archive(editor, client, shown).status_code == 200
    assert _archive_client(editor, payer, db).status_code == 200
    assert _archive_client(editor, client, db).status_code == 200


@pytest.mark.parametrize("zone,refused", [("Pacific/Pago_Pago", True), ("Pacific/Kiritimati", False)])
def test_the_last_day_is_that_of_the_covered_site(db, editor, client, products, zone, refused):  # noqa: F811
    """The two zones are never on the same date."""
    line = _stored(db, _line_on_page(editor, client, products))
    db.get(ClientSite, client.main_site).time_zone = zone
    payer = _payer(db)
    end = dt.datetime.now(ZoneInfo("Pacific/Pago_Pago")).date()
    _active(db, line, payer, header_end=end, cover_end=end)
    db.commit()
    assert _archive_client(editor, payer, db).status_code == (422 if refused else 200)


@pytest.mark.parametrize("hangs", ["deal", "past_cover"])
def test_what_hangs_on_a_joined_site_holds_the_surviving_line(db, editor, client, products, hangs):  # noqa: F811
    shown = _line_on_page(editor, client, products)
    survivor = _stored(db, shown)
    # Two joins one after the other: first -> second -> the main site.
    sites = []
    for name, into in (("Second", client.main_site), ("First", None)):
        sites.append(_new(db, ClientSite(client_id=client.id, name=name, merged_from=TODAY,
                                         merged_into_id=into or sites[0].id, archived_at=dt.datetime.now(dt.timezone.utc))))
    earlier = _new(db, ClientProduct(client_id=client.id, site_id=sites[1].id, product_id=survivor.product_id,
                                     archived_at=dt.datetime.now(dt.timezone.utc)))
    if hangs == "deal":
        _booked(db, earlier)
    else:
        _cover(db, earlier, start=TODAY - YEAR, end=TODAY - DAY)
    db.commit()
    body = {key: shown[key] for key in ("site_id", "bought", "installed_on", "version")}
    changed = editor.put(f"/api/clients/{client.id}/products/{shown['id']}",
                         json=body | {"product_id": products("Other Example"), "distributor_id": ""})
    assert (changed.status_code, changed.json()["detail"]) == (
        422, "cover or contract stands" if hangs == "deal" else "line has cover")
    assert _archive(editor, client, shown).status_code == (422 if hangs == "deal" else 200)


def test_without_a_guard_nothing_is_archived(db, client, line, monkeypatch):  # noqa: F811
    monkeypatch.setattr(guard, "_guard", None)
    with pytest.raises(RuntimeError):
        guard.check("lines_archive", db, [])
