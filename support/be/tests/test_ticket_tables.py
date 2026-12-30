"""TKT-0: the base of M9. The ticket tables' rules in the database, the rights of the runtime login, ticket numbers,
what the audit keeps, and tickets moving with a duplicate client (CON-12). Made-up data only."""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.clients.models import ClientProduct, ClientSite
from app.contracts import moving
from app.desk.models_tickets import Mention, Notice, Ticket, TicketEvent, TicketFile, TicketMessage
from app.desk.numbering import next_number
from app.service.audit import NOT_AUDITED
from app.service.models import AuditLog, StaffRef, StoredFile
from app.service.session import make_session_factory
from tests.test_clients_page import staff  # noqa: F401  (fixture)
from tests.test_clients_products import _add, _new_client, _save, client, products  # noqa: F401
from tests.test_clients_products import _refused as _turned_down
from tests.test_clients_search import app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import _ok
from tests.test_contracts_move import _move, _preview, duplicate, manager  # noqa: F401
from tests.test_desk_tables import _new

NOW = dt.datetime.now(dt.timezone.utc)
SECRET_WORDS = "Made-up words that stay out of the audit"


@pytest.fixture()
def line(db, client, products) -> ClientProduct:  # noqa: F811
    row = _new(db, ClientProduct(client_id=client.id, site_id=client.main_site, product_id=products()))
    db.commit()
    return row


def _ticket(db, client=None, line=None, **kw) -> Ticket:  # noqa: F811
    values = {"number": next_number(db), "title": "Made-up fault", "came_by": "phone", "work_kind": "problem",
              "priority": "normal", "first_contact_at": NOW, "created_by": "u-1001",
              "client_id": client and client.id, "site_id": client and client.main_site,
              "client_product_id": line and line.id}
    return _new(db, Ticket(**values | kw))


def _message(db, ticket, **kw) -> TicketMessage:  # noqa: F811
    values = {"ticket_id": ticket.id, "channel": "team", "text": "Made-up note", "author_id": "u-1001"}
    return _new(db, TicketMessage(**values | kw))


def _file(db, ticket, **kw) -> TicketFile:  # noqa: F811
    stored = _new(db, StoredFile(
        id=kw.pop("stored_id"), module="desk", record_id=ticket.id, display_name="made-up.txt",
        content_type="text/plain", size_bytes=1, sha256="0" * 64, storage_key=kw.pop("key"), scan_status="pending",
        created_at=NOW))
    values = {"ticket_id": ticket.id, "stored_file_id": stored.id, "no_patient_details": True, "added_by": "u-1001"}
    return _new(db, TicketFile(**values | kw))


def _refused(db, make, rule):  # noqa: F811
    with pytest.raises(IntegrityError, match=rule):
        with db.begin_nested():
            make()
            db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


# ---- The rules in the database ---------------------------------------------------------------------------------------

def test_a_ticket_may_miss_the_client_or_product_but_not_when_closed(db, client, line):  # noqa: F811
    unknown = _ticket(db)
    siteless = _ticket(db, client, site_id=None)
    no_product = _ticket(db, client)
    db.commit()
    assert unknown.status == "new" and unknown.version == 1 and unknown.status_since
    closed = {"status": "closed", "close_reason": "solved"}
    for make in (lambda: _ticket(db, **closed), lambda: _ticket(db, client, **closed)):
        _refused(db, make, "ck_ticket_to_confirm")
    _ticket(db, client, line, **closed)
    assert siteless.client_product_id is None and no_product.client_product_id is None


def test_a_ticket_refuses_what_does_not_fit(db, client, line):  # noqa: F811
    other = _new_client(db, "Other Example Hospital")
    for kw, rule in (
            ({"title": "  "}, "ck_ticket_title"),
            ({"came_by": "fax"}, "ck_ticket_came_by"),
            ({"work_kind": "planned"}, "ck_ticket_work_kind"),
            ({"priority": "low"}, "ck_ticket_priority"),
            ({"status": "waiting", "owner_id": "u-1001"}, "ck_ticket_waiting"),
            ({"close_reason": "solved"}, "ck_ticket_closed"),
            ({"status": "closed", "close_reason": "duplicate"}, "ck_ticket_duplicate"),
            ({"owner_id": "u-1001"}, "ck_ticket_new_owner"),
            ({"client_id": None}, "ck_ticket_place"),
            ({"client_id": other.id}, "fk_ticket_site_of_client")):
        _refused(db, lambda: _ticket(db, client, line, **kw), rule)
    theirs = _new(db, ClientProduct(client_id=other.id, site_id=other.main_site, product_id=line.product_id))
    annex = _new(db, ClientSite(client_id=client.id, name="Annex"))
    at_annex = _new(db, ClientProduct(client_id=client.id, site_id=annex.id, product_id=line.product_id))
    for wrong in (theirs, at_annex):  # another client's line, and another site's line
        _refused(db, lambda: _ticket(db, client, wrong), "fk_ticket_line_at_site")
    first = _ticket(db, client, line)
    _refused(db, lambda: _ticket(db, client, line, id=first.id[::-1], linked_to_id=first.id[::-1]),
             "ck_ticket_linked")
    _ticket(db, client, line, linked_to_id=first.id)
    _refused(db, lambda: _ticket(db, client, line, duplicate_of_id=first.id), "ck_ticket_duplicate")
    _refused(db, lambda: _ticket(db, client, line, number=first.number), "uq_ticket_number")
    _ticket(db, client, line, status="closed", close_reason="duplicate", duplicate_of_id=first.id)


def test_the_thread_refuses_what_does_not_fit(db, client, line):  # noqa: F811
    ticket, other = _ticket(db, client, line), _ticket(db, client, line)
    message = _message(db, ticket, channel="client", direction="in")
    _refused(db, lambda: _message(db, ticket, channel="client"), "ck_ticket_message_side")
    _refused(db, lambda: _message(db, ticket, direction="out"), "ck_ticket_message_side")
    _refused(db, lambda: _message(db, ticket, text=" \n"), "ck_ticket_message_text")
    _message(db, ticket, text=None)  # an entry that carries a file
    _file(db, ticket, message_id=message.id, stored_id="00000000-0000-4000-8000-0000000000f1", key="made-up-1")
    _file(db, ticket, stored_id="00000000-0000-4000-8000-0000000000f2", key="made-up-2")
    _refused(db, lambda: _file(db, other, message_id=message.id, stored_id="00000000-0000-4000-8000-0000000000f3",
                               key="made-up-3"), "fk_ticket_file_message")
    _refused(db, lambda: _file(db, ticket, no_patient_details=False, stored_id="00000000-0000-4000-8000-0000000000f4",
                               key="made-up-4"), "ck_ticket_file_no_patient_details")
    _new(db, Mention(message_id=message.id, person_id="u-1002"))
    _refused(db, lambda: _new(db, Mention(message_id=message.id, person_id="u-1002")), "uq_mention")
    _refused(db, lambda: _new(db, Notice(person_id="u-1002", ticket_id=ticket.id, kind="deadline")), "ck_notice_kind")


def test_a_person_may_not_work_tickets_until_hrflow_says_so(db):  # noqa: F811
    person = _new(db, StaffRef(id="u-made-up", name="Made-up Person", email="made-up@example.test", is_active=True,
                               version=1, received_at=NOW))
    db.refresh(person)
    assert person.may_work_tickets is False


def test_a_line_with_a_ticket_keeps_its_product_and_site(db, manager, client, products):  # noqa: F811
    annex = _new(db, ClientSite(client_id=client.id, name="Annex")).id
    db.commit()
    used = _ok(_add(manager, client, products()))["products"][0]
    _ticket(db, client, db.get(ClientProduct, used["id"]))
    db.commit()
    for change in ({"site_id": annex}, {"product_id": products("Other")}):
        assert _turned_down(_save(manager, client, used, **change)) == "line has ticket"
    assert _save(manager, client, used, bought="direct").status_code == 200  # the rest can still change


# ---- The runtime login -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("statement", [
    *(f"UPDATE desk.{table} SET id = id" for table in ("ticket_message", "ticket_event", "ticket_file", "mention")),
    *(f"DELETE FROM desk.{table}"
      for table in ("ticket_message", "ticket_event", "ticket_file", "mention", "ticket", "notice", "ticket_number"))])
def test_the_runtime_login_cannot_change_or_delete_history(app_engine, statement):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with app_engine.begin() as c:
            c.execute(text(statement))


def test_the_runtime_login_updates_tickets_notices_and_the_counter(db, client, line):  # noqa: F811
    ticket = _ticket(db, client, line)
    notice = _new(db, Notice(person_id="u-1002", ticket_id=ticket.id, kind="assigned"))
    db.commit()
    ticket.priority, notice.read_at = "high", NOW
    next_number(db)
    db.commit()
    assert ticket.version == 2


# ---- Numbers ---------------------------------------------------------------------------------------------------------

def test_a_number_carries_the_year_in_cairo(db):  # noqa: F811
    eve = dt.datetime(2030, 12, 31, 22, 30, tzinfo=dt.timezone.utc)  # already 2031 in Cairo
    assert next_number(db, eve) == "SUP-2031-0001"
    assert next_number(db, eve) == "SUP-2031-0002"
    db.rollback()
    assert next_number(db, eve) == "SUP-2031-0001"  # a save that failed gives its number back


def test_numbers_do_not_collide_when_two_are_made_at_once(owner, app_engine):  # noqa: F811
    factory = make_session_factory(app_engine)
    when = dt.datetime(2032, 6, 1, tzinfo=dt.timezone.utc)

    def take(_) -> str:
        with factory() as session:
            number = next_number(session, when)
            session.commit()
            return number

    with ThreadPoolExecutor(max_workers=8) as pool:
        numbers = sorted(pool.map(take, range(24)))
    assert numbers == [f"SUP-2032-{n:04d}" for n in range(1, 25)]


# ---- The audit -------------------------------------------------------------------------------------------------------

def test_the_audit_never_keeps_what_was_typed(db, client, line):  # noqa: F811
    ticket = _ticket(db, client, line, title=SECRET_WORDS, description=SECRET_WORDS)
    _message(db, ticket, text=SECRET_WORDS)
    _new(db, TicketEvent(ticket_id=ticket.id, kind="closed", detail={"reason": "solved"}, note=SECRET_WORDS))
    db.commit()
    rows = db.scalars(select(AuditLog).where(AuditLog.entity.like("desk.ticket%"))).all()
    assert {row.entity for row in rows} >= {"desk.ticket", "desk.ticket_message", "desk.ticket_event"}
    assert SECRET_WORDS not in str([(row.changes, row.reason) for row in rows])
    assert "desk.ticket_number" in NOT_AUDITED


# ---- Moving a duplicate client (CON-12) ------------------------------------------------------------------------------

def _tickets(db) -> list[tuple]:  # noqa: F811
    db.rollback()
    return sorted(db.execute(select(Ticket.number, Ticket.client_id, Ticket.site_id, Ticket.version)))


@pytest.mark.parametrize("joined", [True, False])
def test_a_duplicate_clients_tickets_move_with_it(db, manager, client, duplicate, products, joined):  # noqa: F811
    theirs = _new(db, ClientProduct(client_id=duplicate.id, site_id=duplicate.main_site, product_id=products()))
    db.commit()
    moved = [_ticket(db, duplicate, theirs, status="closed", close_reason="solved"),
             _ticket(db, duplicate, theirs), _ticket(db, duplicate, site_id=None)]
    kept = _ticket(db, client)
    db.commit()
    moved_ids, kept_id = [t.id for t in moved], kept.id
    joins = [(duplicate.main_site, client.main_site)] if joined else []
    if not joined:  # two sites of one name cannot both stay
        db.get(ClientSite, duplicate.main_site).name = "Annex"
        db.commit()
    before = _tickets(db)
    found = _ok(_preview(manager, duplicate, client, joins))
    assert found["tickets"] == 3 and _tickets(db) == before
    _ok(_move(manager, duplicate, client, joins, found["seen"]))
    db.expire_all()
    for ticket_id in moved_ids:
        ticket = db.get(Ticket, ticket_id)
        assert ticket.client_id == client.id and ticket.version == 2
        assert ticket.site_id in (duplicate.main_site, None)  # as logged, also where the site was joined
    assert db.get(Ticket, moved_ids[0]).client_product_id == theirs.id
    assert db.get(Ticket, kept_id).version == 1
    assert db.scalar(select(AuditLog.changes).where(AuditLog.entity == "desk.ticket", AuditLog.action == "update",
                                                    AuditLog.entity_id == moved_ids[0])) == {
        "client_id": {"old": duplicate.id, "new": client.id}}


def test_a_move_that_fails_leaves_the_tickets(db, manager, client, duplicate, monkeypatch):  # noqa: F811
    _ticket(db, duplicate)
    db.commit()
    before = _tickets(db)
    seen = _ok(_preview(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))["seen"]
    real, calls = moving._days, []

    def midnight_passes(*args):  # found at the end of a move, after everything was written
        calls.append(1)
        days = real(*args)
        return days if len(calls) == 1 else {}

    monkeypatch.setattr(moving, "_days", midnight_passes)
    answer = _move(manager, duplicate, client, [(duplicate.main_site, client.main_site)], seen)
    assert answer.status_code == 409 and len(calls) == 2
    assert _tickets(db) == before
