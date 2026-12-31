"""OPS-3: incident reports and shared faults, through the browser API. Made-up data only."""
import datetime as dt
import json
import uuid

import pytest
from sqlalchemy import select, text

from app.clients import api as clients, moving
from app.clients.models import ClientContact
from app.desk.models_tickets import Ticket, TicketMessage
from tests.test_clients_products import _new_client, client, products  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import TODAY, pinned_today  # noqa: F401
from tests.test_ticket_life import _done, _refused, me  # noqa: F401
from tests.test_tickets import AGENT, LOOKER, _has, _open, agent  # noqa: F401

NEEDED = "incident report is needed"
NAMES = "names a client"


@pytest.fixture(autouse=True)
def no_faults(owner, me):  # noqa: F811
    """A shared fault has no client, so emptying the clients leaves it."""
    with owner.begin() as c:
        c.execute(text("TRUNCATE desk.shared_fault CASCADE"))


@pytest.fixture()
def product(products):  # noqa: F811
    return products("RadView Example")


def _client(db, product, name, contact):  # noqa: F811
    found = _new_client(db, name)
    person = ClientContact(client_id=found.id, name=contact)
    db.add(person)
    db.commit()
    _has(db, found, product)
    found.contact = person.id
    return found


@pytest.fixture()
def two(db, product):  # noqa: F811
    return (_client(db, product, "Northgate Example Clinic", "Mona Sample"),
            _client(db, product, "Lakeside Example Imaging", "Karim Sample"))


def _ticket(agent, client, product, **kw):  # noqa: F811
    kw.setdefault("priority", "critical")
    ticket = _open(agent, client, product, contact_id=getattr(client, "contact", ""), **kw)
    return _done(agent, ticket, "take")


def _read(browser, ticket):
    return browser.get(f"/api/desk/tickets/{ticket['id']}").json()


def _report(browser, ticket):
    answer = browser.get(f"/api/desk/tickets/{ticket['id']}/report")
    assert answer.status_code == 200, answer.text
    return answer.json()


def _write(browser, ticket, **kw):
    body = {"version": _report(browser, ticket)["version"], "impact": "Images could not be opened",
            "cause": "The disk was full", "fix": "Old files were removed"} | kw
    return browser.put(f"/api/desk/tickets/{ticket['id']}/report", json=body)


def _ok(answer):
    assert answer.status_code == 200, answer.text
    return answer.json()


def _why(answer, why, status=422):
    assert (answer.status_code, answer.json()["detail"]) == (status, why), answer.text


def _start(browser, product, tickets, **kw):
    body = {"id": str(uuid.uuid4()), "title": "Images do not open", "product_id": product,
            "lead_id": AGENT["public_id"], "ticket_ids": [t["id"] for t in tickets]} | kw
    return browser.post("/api/desk/faults", json=body), body


def _fault(browser, product, tickets):
    return _ok(_start(browser, product, tickets)[0])


def _cause(browser, fault, **kw):
    body = {"version": _ok(browser.get(f"/api/desk/faults/{fault['id']}"))["version"], "summary": "A short outage",
            "cause": "A certificate ran out", "fix": "A new certificate", "actions": "Watch the date"} | kw
    return browser.put(f"/api/desk/faults/{fault['id']}/report", json=body)


def _history(browser, ticket):
    return [line["kind"] for line in _read(browser, ticket)["around"]["history"]]


def test_a_critical_ticket_is_not_solved_without_its_report(db, agent, two, product):  # noqa: F811
    ticket = _ticket(agent, two[0], product)
    _refused(agent, ticket, "resolve", NEEDED, note="Fixed")
    _refused(agent, ticket, "close", NEEDED, close_reason="solved")
    assert _read(agent, ticket)["status"] == "open"  # nothing of the refused step was kept
    assert _report(agent, ticket)["needed"] and not _report(agent, ticket)["complete"]

    page = _ok(_write(agent, ticket))
    assert page["complete"] and page["version"] == 1 and page["started_at"] == ticket["first_contact_at"]
    assert _ok(_write(agent, ticket, version=0))["version"] == 1  # the second press
    assert _write(agent, ticket, version=0, fix="Another").status_code == 409
    assert _history(agent, ticket).count("report") == 1
    assert _done(agent, _read(agent, ticket), "resolve", note="Fixed")["status"] == "resolved"


def test_other_tickets_and_reasons_need_no_report(db, agent, two, product):  # noqa: F811
    high = _ticket(agent, two[0], product, priority="high")
    assert _done(agent, high, "resolve", note="Fixed")["status"] == "resolved"
    cancelled = _ticket(agent, two[0], product)
    assert _done(agent, cancelled, "close", close_reason="cancelled")["status"] == "closed"
    _why(_write(agent, high), "ticket takes no report")


def test_report_times_and_who_may_write(db, agent, two, product, app, hrflow):  # noqa: F811
    ticket = _ticket(agent, two[0], product)
    now = dt.datetime.now(dt.timezone.utc)
    _why(_write(agent, ticket, fixed_at=(now + dt.timedelta(hours=1)).isoformat()), "time is later than now")
    _why(_write(agent, ticket, started_at=now.isoformat(), fixed_at=(now - dt.timedelta(hours=1)).isoformat()),
         "fixed before it started")
    assert _write(agent, ticket, impact="  ").status_code == 422
    looker = _signed_in(app, hrflow, LOOKER)
    assert _report(looker, ticket)["version"] == 0
    assert _write(looker, ticket).status_code == 403
    assert _start(looker, product, [ticket])[0].status_code == 403
    assert looker.get(f"/api/desk/tickets/{ticket['id']}/fault-choices").status_code == 403
    assert looker.get("/api/desk/faults").status_code == 200
    assert looker.get(f"/api/desk/faults/{uuid.uuid4()}").status_code == 404


def test_tickets_are_added_and_removed_once(db, agent, two, product):  # noqa: F811
    first, second = _ticket(agent, two[0], product), _ticket(agent, two[1], product)
    choices = _ok(agent.get(f"/api/desk/tickets/{first['id']}/fault-choices"))
    assert {t["id"] for t in choices["tickets"]} == {first["id"], second["id"]} and choices["product_id"] == product

    answer, body = _start(agent, product, [first])
    fault = _ok(answer)
    assert (fault["number"], fault["tickets"], fault["clients"], fault["open"]) == ("SF-001", 1, 1, True)
    assert _ok(agent.post("/api/desk/faults", json=body))["number"] == "SF-001"  # the second press
    _why(agent.post("/api/desk/faults", json=body | {"title": "Something else"}), "already added")
    _ok(_cause(agent, fault))

    url = f"/api/desk/faults/{fault['id']}/tickets"
    for _ in range(2):
        assert _ok(agent.post(url, json={"ticket_id": second["id"]}))["tickets"] == 2
    assert _history(agent, second).count("fault_added") == 1
    here = _read(agent, second)["around"]
    assert (here["fault"]["number"], here["fault"]["tickets"]) == ("SF-001", 2)
    assert _report(agent, second)["cause"] == "A certificate ran out"  # copied when it joined
    assert not _report(agent, second)["complete"]  # impact is written for each client
    other = _fault(agent, product, [_ticket(agent, two[0], product)])
    _why(agent.post(f"/api/desk/faults/{other['id']}/tickets", json={"ticket_id": second["id"]}),
         "in another shared fault")

    for _ in range(2):
        assert _ok(agent.post(f"{url}/{second['id']}/remove"))["tickets"] == 1
    assert _history(agent, second).count("fault_removed") == 1
    assert _read(agent, second)["around"]["fault"] is None and _report(agent, second)["cause"] == ""


def test_one_cause_report_goes_to_every_ticket(db, agent, two, product):  # noqa: F811
    tickets = [_ticket(agent, two[i % 2], product, title=f"Ticket {i}") for i in range(2)]
    _ok(_write(agent, tickets[0]))
    fault = _fault(agent, product, tickets)
    _ok(_cause(agent, fault))
    for ticket in tickets:
        found = _report(agent, ticket)
        assert (found["cause"], found["fix"]) == ("A certificate ran out", "A new certificate")
    assert _report(agent, tickets[0])["impact"] == "Images could not be opened"
    assert _ok(_cause(agent, fault, version=1))["version"] == 2  # the second press changes nothing
    assert _cause(agent, fault, version=1, fix="Another").status_code == 409


@pytest.mark.parametrize("said", ["Northgate Example Clinic", "karim   sample"])
def test_no_text_for_one_client_names_another(db, agent, two, product, said):  # noqa: F811
    first, second = _ticket(agent, two[0], product), _ticket(agent, two[1], product)
    fault = _fault(agent, product, [first, second])
    text_ = f"Like at {said}, the service stopped."
    _why(_cause(agent, fault, summary=text_), NAMES)
    _why(agent.post(f"/api/desk/faults/{fault['id']}/update", json={"id": str(uuid.uuid4()), "text": text_}), NAMES)
    other = second if said.startswith("North") else first
    _why(_write(agent, other, impact=text_), NAMES)
    own = first if other is second else second
    _ok(_write(agent, own, impact=text_))  # a client's own name is no other client's
    _why(_start(agent, product, [_ticket(agent, two[0], product), _ticket(agent, two[1], product)], title=text_)[0],
         NAMES)


def test_what_was_written_before_joining_is_flagged(db, agent, two, product):  # noqa: F811
    first, second = _ticket(agent, two[0], product), _ticket(agent, two[1], product)
    _ok(_write(agent, first, impact="Lakeside Example Imaging called about it too"))
    assert _report(agent, first)["names_other_client"] == []
    _fault(agent, product, [first, second])
    assert _report(agent, first)["names_other_client"] == ["Lakeside Example Imaging"]

    lone = _fault(agent, product, [_ticket(agent, two[0], product)])
    _ok(_cause(agent, lone, summary="Seen at Lakeside Example Imaging before"))
    _why(agent.post(f"/api/desk/faults/{lone['id']}/tickets",
                    json={"ticket_id": _ticket(agent, two[1], product)["id"]}), NAMES)


def test_five_tickets_are_updated_at_once(db, agent, product):  # noqa: F811
    tickets = [_ticket(agent, _client(db, product, f"Example Centre {n}", f"Person {n} Sample"), product)
               for n in "ABCDE"]
    fault = _fault(agent, product, tickets)
    body = {"id": str(uuid.uuid4()), "text": "We are working on it."}
    for _ in range(2):  # the second press adds nothing
        assert _ok(agent.post(f"/api/desk/faults/{fault['id']}/update", json=body)) == {"tickets": 5}
    db.rollback()
    sent = list(db.scalars(select(TicketMessage).where(TicketMessage.direction == "out")))
    assert sorted(m.ticket_id for m in sent) == sorted(t["id"] for t in tickets)
    page = _ok(agent.get(f"/api/desk/faults/{fault['id']}"))
    assert all(t["last_reply_at"] for t in page["ticket_list"])

    _done(agent, _read(agent, tickets[0]), "close", close_reason="cancelled")
    assert _ok(agent.post(f"/api/desk/faults/{fault['id']}/update",
                          json={"id": str(uuid.uuid4()), "text": "Nearly there."})) == {"tickets": 4}
    for ticket in tickets:  # no client's ticket holds another client's name
        for other in tickets:
            if other is not ticket:
                said = json.dumps(_ok(agent.get(f"/api/desk/tickets/{ticket['id']}/thread"))["client"])
                assert other["client"]["name"] not in said
    page = _ok(agent.get(f"/api/desk/faults/{fault['id']}"))
    assert (page["working"], page["tickets"], page["open"]) == (1, 5, True)
    (row,) = _ok(agent.get("/api/desk/faults"))
    assert (row["product_name"], row["tickets"]) == ("RadView Example", 5)


def test_a_moved_duplicate_client_keeps_its_fault_and_report(db, agent, two, product):  # noqa: F811
    duplicate, right = two
    ticket = _ticket(agent, duplicate, product)
    _ok(_write(agent, ticket))
    fault = _fault(agent, product, [ticket])
    db.rollback()
    clients.lock_for_move(db, duplicate.id, {right.id})
    moving.move_records(db, duplicate.id, right.id, {duplicate.main_site: (right.main_site, TODAY)})
    db.commit()
    db.expire_all()
    assert db.get(Ticket, ticket["id"]).client_id == right.id
    page = _ok(agent.get(f"/api/desk/faults/{fault['id']}"))
    assert page["ticket_list"][0]["client"] == right.name
    assert _report(agent, ticket)["complete"]
