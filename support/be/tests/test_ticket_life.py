"""TKT-4: the life of a ticket and the changes after it is saved, through the browser API. Made-up data only."""
import datetime as dt
import threading
import uuid
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.clients.models import Client, ClientProduct, ClientSite
from app.contracts import api as contracts
from app.contracts.models import BusinessCalendar, CoverageDecision
from app.desk.models_tickets import Ticket, TicketEvent
from app.service.models import HolidayRef, StaffRef
from tests.test_clients_products import _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import pinned_today  # noqa: F401
from tests.test_tickets import AGENT, NARROW, _cloud, _has, _open, agent  # noqa: F401

CAIRO = ZoneInfo("Africa/Cairo")
NOW = dt.datetime.now(dt.timezone.utc)


def _worker(db, person_id, name, may=True) -> str:  # noqa: F811
    row = db.get(StaffRef, person_id) or StaffRef(id=person_id, email=f"{person_id}@example.test", version=1,
                                                  received_at=NOW)
    row.name, row.is_active, row.may_work_tickets = name, True, may
    db.add(row)
    db.commit()
    return person_id


@pytest.fixture()
def me(db, agent):  # noqa: F811
    return _worker(db, AGENT["public_id"], "Made Up Engineer")


@pytest.fixture()
def pacs(products):  # noqa: F811
    return products()


def _step(browser, ticket, step, **body):
    return browser.post(f"/api/desk/tickets/{ticket['id']}/steps",
                        json={"step": step, "version": ticket["version"], **body})


def _done(browser, ticket, step, **body) -> dict:
    answer = _step(browser, ticket, step, **body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _refused(browser, ticket, step, why, **body) -> None:
    answer = _step(browser, ticket, step, **body)
    assert (answer.status_code, answer.json().get("detail")) == (422, why), (step, answer.text)


def _read(browser, ticket) -> dict:
    return browser.get(f"/api/desk/tickets/{ticket['id']}").json()


def _ticket(db, browser, client, product_id="", **kw) -> dict:  # noqa: F811
    if product_id and not db.scalar(select(ClientProduct.id).where(ClientProduct.client_id == client.id,
                                                                   ClientProduct.product_id == product_id)):
        _has(db, client, product_id)
    return _open(browser, client, product_id, **kw)


def test_every_step_of_a_life(db, agent, me, client, pacs):  # noqa: F811
    ticket = _ticket(db, agent, client, pacs)
    for step, body in (("wait", {"wait_reason": "client_reply"}), ("resolve", {"note": "x"}), ("open", {}),
                       ("reopen", {})):
        _refused(agent, ticket, step, "not possible in this status", **body)

    ticket = _done(agent, ticket, "take")
    assert (ticket["status"], ticket["around"]["owner"]["id"]) == ("open", me)
    _refused(agent, ticket, "take", "not possible in this status")
    _refused(agent, ticket, "open", "not possible in this status")
    _refused(agent, ticket, "reopen", "not possible in this status")

    ticket = _done(agent, ticket, "wait", wait_reason="remote_access", note="Asked for a session")
    assert (ticket["status"], ticket["around"]["wait_reason"]) == ("waiting", "remote_access")
    ticket = _done(agent, ticket, "open")
    assert (ticket["status"], ticket["around"]["wait_reason"]) == ("open", None)

    _refused(agent, ticket, "resolve", "a note is needed", note="  ")
    ticket = _done(agent, ticket, "resolve", note="Cleared the queue")
    assert ticket["status"] == "resolved" and ticket["around"]["closes_at"]
    for step, body in (("wait", {"wait_reason": "client_reply"}), ("resolve", {"note": "x"}), ("take", {}),
                       ("open", {})):
        _refused(agent, ticket, step, "not possible in this status", **body)

    ticket = _done(agent, ticket, "reopen")
    assert ticket["status"] == "open"
    ticket = _done(agent, ticket, "close", close_reason="not_our_work", note="Their network")
    assert (ticket["status"], ticket["around"]["close_reason"]) == ("closed", "not_our_work")
    for step, body in (("take", {}), ("assign", {"person_id": me}), ("wait", {"wait_reason": "client_reply"}),
                       ("open", {}), ("resolve", {"note": "x"}), ("reopen", {}), ("close", {"close_reason": "solved"}),
                       ("duplicate", {"of_id": str(uuid.uuid4())}), ("priority", {"priority": "high"}),
                       ("work_kind", {"work_kind": "request"}), ("product", {"product_id": pacs}),
                       ("first_contact", {"first_contact_at": NOW.isoformat()})):
        _refused(agent, ticket, step, "ticket is closed", **body)

    kinds = [line["kind"] for line in ticket["around"]["history"]]
    assert kinds == ["taken", "waiting", "set_open", "resolved", "reopened", "closed"]
    assert ticket["around"]["history"][1]["note"] == "Asked for a session"
    events = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket["id"])).all()
    assert not any("Their network" in str(e.detail) for e in events)  # typed text stays in the note


def test_working_days_skip_the_weekend_and_a_holiday(db, agent):  # noqa: F811
    calendar = db.scalars(select(BusinessCalendar)).one()
    calendar.working_days, calendar.day_end, calendar.time_zone = [7, 1, 2, 3, 4], dt.time(17), "Africa/Cairo"
    db.add(HolidayRef(name="Made up day", first_day=dt.date(2027, 3, 14), last_day=dt.date(2027, 3, 14), version=1,
                      received_at=NOW))
    db.commit()
    thursday = dt.datetime(2027, 3, 11, 10, tzinfo=CAIRO)
    monday = dt.datetime(2027, 3, 1, 23, tzinfo=CAIRO)
    due = contracts.end_of_working_day_after(db, [thursday, monday], 3)
    # Friday and Saturday are the weekend and Sunday the 14th is a holiday.
    assert due[thursday] == dt.datetime(2027, 3, 17, 17, tzinfo=CAIRO)
    assert due[monday] == dt.datetime(2027, 3, 4, 17, tzinfo=CAIRO)


def test_resolved_closes_by_itself_without_a_worker(db, agent, me, client, pacs):  # noqa: F811
    ticket = _done(agent, _done(agent, _ticket(db, agent, client, pacs), "take"), "resolve", note="Fixed")
    row = db.get(Ticket, ticket["id"])
    row.status_since = NOW - dt.timedelta(days=30)
    db.commit()
    ticket = _read(agent, ticket)
    assert (ticket["status"], ticket["around"]["close_reason"]) == ("closed", "solved")
    last = ticket["around"]["history"][-1]
    assert (last["kind"], last["by"], last["reason"]) == ("closed", None, "solved")
    _refused(agent, ticket, "reopen", "ticket is closed")
    db.expire_all()
    assert db.get(Ticket, ticket["id"]).status == "resolved"  # reading and refusing wrote nothing

    follow = _open(agent, client, pacs, linked_to_id=ticket["id"])
    assert follow["around"]["linked_to"]["number"] == ticket["number"]


def test_two_people_take_at_once(db, app, hrflow, agent, me, client, pacs):  # noqa: F811
    other_id = _worker(db, NARROW["public_id"], "Second Engineer")
    other = _signed_in(app, hrflow, NARROW)
    ticket = _ticket(db, agent, client, pacs)
    start, answers = threading.Barrier(2), []

    def press(browser):
        start.wait()
        answers.append(_step(browser, ticket, "take"))

    both = [threading.Thread(target=press, args=(b,)) for b in (agent, other)]
    for one in both:
        one.start()
    for one in both:
        one.join()
    assert sorted(a.status_code for a in answers) == [200, 409]
    assert next(a for a in answers if a.status_code == 200).json()["around"]["owner"]["id"] in (me, other_id)


def test_assign_only_who_may_work_tickets(db, agent, me, client, pacs):  # noqa: F811
    may_not = _worker(db, str(uuid.uuid4()), "Front Desk", may=False)
    colleague = _worker(db, str(uuid.uuid4()), "Colleague")
    ticket = _ticket(db, agent, client, pacs)
    for person in (may_not, str(uuid.uuid4())):
        _refused(agent, ticket, "assign", "person may not work tickets", person_id=person)
    ticket = _done(agent, ticket, "assign", person_id=colleague, note="Please look")
    assert (ticket["status"], ticket["around"]["owner"]["name"]) == ("open", "Colleague")
    choices = agent.get(f"/api/desk/tickets/{ticket['id']}/choices").json()
    offered = {(a["name"], a["open"]) for a in choices["assignees"]}
    assert {("Colleague", 1), ("Made Up Engineer", 0)} <= offered and "Front Desk" not in dict(offered)


def test_a_duplicate_is_of_the_same_client(db, agent, me, client, pacs):  # noqa: F811
    first = _ticket(db, agent, client, pacs)
    second = _ticket(db, agent, client, pacs)
    elsewhere = _ticket(db, agent, _new_client(db, "Another Made Up Clinic"), pacs)
    for of in (elsewhere["id"], second["id"], str(uuid.uuid4())):
        _refused(agent, second, "duplicate", "not a ticket of this client", of_id=of)
    offered = agent.get(f"/api/desk/tickets/{second['id']}/same-client").json()
    assert [o["id"] for o in offered] == [first["id"]]
    second = _done(agent, second, "duplicate", of_id=first["id"])
    assert (second["status"], second["around"]["close_reason"]) == ("closed", "duplicate")
    assert second["around"]["duplicate_of"]["number"] == first["number"]


def test_duplicates_never_point_at_each_other(db, agent, me, client, pacs):  # noqa: F811
    a, b, c = (_ticket(db, agent, client, pacs) for _ in range(3))
    _done(agent, a, "duplicate", of_id=b["id"])
    b = _read(agent, b)
    _refused(agent, b, "duplicate", "ticket is a duplicate", of_id=a["id"])
    assert [o["id"] for o in agent.get(f"/api/desk/tickets/{c['id']}/same-client").json()] == [b["id"]]
    start, answers = threading.Barrier(2), []

    def press(ticket, of):
        start.wait()
        answers.append(_step(agent, ticket, "duplicate", of_id=of["id"]))

    both = [threading.Thread(target=press, args=pair) for pair in ((b, c), (c, b))]
    for one in both:
        one.start()
    for one in both:
        one.join()
    assert sorted(a.status_code for a in answers) == [200, 422]


def test_a_site_of_another_client_is_refused(db, agent, me, client, pacs):  # noqa: F811
    ticket = _ticket(db, agent, client, pacs)
    elsewhere = _new_client(db, "Another Made Up Clinic")
    _has(db, elsewhere, pacs)
    _refused(agent, ticket, "product", "unknown site", site_id=elsewhere.main_site, product_id=pacs)
    ticket = _done(agent, ticket, "take")
    _refused(agent, ticket, "resolve", "unknown site", note="Fixed", site_id=str(uuid.uuid4()), product_id=pacs)
    _refused(agent, ticket, "resolve", "unknown site", note="Fixed", site_id=elsewhere.main_site, product_id=pacs)


def test_a_client_with_unfinished_tickets_is_not_archived(db, agent, me, client, pacs):  # noqa: F811
    ticket = _done(agent, _ticket(db, agent, client, pacs), "take")

    def archive():
        db.expire_all()
        return agent.post(f"/api/clients/{client.id}/archive", json={"version": db.get(Client, client.id).version})

    def refused():
        answer = archive()
        assert (answer.status_code, answer.json()["detail"]) == (422, "client has open tickets"), answer.text

    refused()
    ticket = _done(agent, ticket, "resolve", note="Fixed")
    refused()
    db.get(Ticket, ticket["id"]).status_since = NOW - dt.timedelta(days=30)  # closed by itself, and nothing stored it
    db.commit()
    assert archive().status_code == 200


def test_nothing_is_finished_without_product_and_bought_through(db, agent, me, client, pacs):  # noqa: F811
    ticket = _done(agent, _ticket(db, agent, client), "take")  # "I do not know yet"
    _refused(agent, ticket, "resolve", "product is needed", note="Fixed")
    _refused(agent, ticket, "close", "product is needed", close_reason="solved")
    _cloud(db, pacs)
    _refused(agent, ticket, "resolve", "bought through is needed", note="Fixed", product_id=pacs)
    _refused(agent, ticket, "close", "bought through is needed", close_reason="solved", product_id=pacs)
    assert _read(agent, ticket)["product_name"] is None  # a refused step stores nothing
    done = _done(agent, ticket, "resolve", note="Fixed", product_id=pacs, bought="direct")
    assert (done["status"], done["bought"], done["around"]["needs_bought"]) == ("resolved", "direct", False)


def test_a_change_of_product_keeps_both_cover_answers(db, agent, me, client, products):  # noqa: F811
    old, new = products(), products("Archive Example")
    ticket = _ticket(db, agent, client, old)
    ticket = _done(agent, ticket, "product", product_id=new, note="Wrong product chosen")
    assert ticket["around"]["product_id"] == new
    checks = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket["id"],
                                                  TicketEvent.kind == "cover_checked")).all()
    assert len(checks) == 2
    decisions = [db.get(CoverageDecision, e.detail["decision_id"]) for e in checks]
    assert all(decisions) and len({d.id for d in decisions}) == 2
    change = ticket["around"]["history"][-1]
    assert (change["kind"], change["note"]) == ("product", "Wrong product chosen")

    ticket = _done(agent, ticket, "work_kind", work_kind="request")
    ticket = _done(agent, ticket, "first_contact", first_contact_at=(NOW - dt.timedelta(days=2)).isoformat())
    ticket = _done(agent, ticket, "priority", priority="critical")
    assert (ticket["work_kind"], ticket["priority"]) == ("request", "critical")
    db.expire_all()
    assert len(db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket["id"],
                                                    TicketEvent.kind == "cover_checked")).all()) == 4

def test_a_product_change_follows_a_joined_site(db, agent, me, client, products):  # noqa: F811
    old, new = products(), products("Archive Example")
    ticket = _ticket(db, agent, client, old)
    kept = str(uuid.uuid4())
    db.add(ClientSite(id=kept, client_id=client.id, name="Kept site"))
    db.commit()
    gone = db.get(ClientSite, client.main_site)
    gone.merged_into_id, gone.merged_from, gone.archived_at = kept, dt.date.today(), NOW
    db.commit()
    _has(db, client, new, site_id=kept)
    ticket = _done(agent, ticket, "product", product_id=new)
    assert (ticket["site"]["id"], ticket["around"]["site_id"], ticket["around"]["product_id"]) == (kept, kept, new)
