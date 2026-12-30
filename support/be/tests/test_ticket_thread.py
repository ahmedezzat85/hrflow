"""TKT-5: the client conversation and the team discussion of a ticket. Made-up data only."""
import datetime as dt
import uuid

from sqlalchemy import select

from app.clients.models import ClientProduct
from app.desk.models_tickets import Mention, Ticket, TicketEvent, TicketMessage
from app.service.models import AuditLog, StaffRef
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_tickets import AGENT, LOOKER, _open, agent  # noqa: F401

COLLEAGUE = dict(AGENT, public_id="5f0c1d2e-0000-4000-8000-00000000d105", name="Salma Example")
NOBODY = str(uuid.UUID(int=7))


def _url(ticket: dict, what: str = "messages") -> str:
    return f"/api/desk/tickets/{ticket['id']}/{what}"


def _entry(channel="team", text="Seen it.", **kw) -> dict:
    body = {"id": str(uuid.uuid4()), "channel": channel, "text": text}
    if channel == "client":
        body["direction"] = kw.get("direction", "out")
        if body["direction"] == "in":
            body["how"] = "phone"
    return body | kw


def _add(browser, ticket, *args, **kw) -> dict:
    answer = browser.post(_url(ticket), json=_entry(*args, **kw))
    assert answer.status_code == 200, answer.text
    return answer.json()


def _read(browser, ticket) -> dict:
    answer = browser.get(_url(ticket, "thread"))
    assert answer.status_code == 200, answer.text
    return answer.json()


def _status(db, ticket, status, since=None, **more) -> None:
    db.rollback()
    row = db.get(Ticket, ticket["id"])
    row.status, row.status_since = status, since or dt.datetime.now(dt.timezone.utc)
    row.wait_reason = "client_reply" if status == "waiting" else None
    row.close_reason = more.get("close_reason")
    db.commit()


def _now_status(db, ticket) -> str:
    db.rollback()
    return db.get(Ticket, ticket["id"]).status


def test_a_team_comment_is_never_in_the_client_conversation(db, agent, client):  # noqa: F811
    ticket = _open(agent, client)
    _add(agent, ticket, "team", "Internal: check the disk")
    _add(agent, ticket, "client", "We are looking into it")
    answer = _add(agent, ticket, "client", "It is still slow", direction="in", how="chat")
    assert [e["text"] for e in answer["client"]] == ["It is still slow", "We are looking into it"]  # newest first
    assert [(e["direction"], e["how"]) for e in answer["client"]] == [("in", "chat"), ("out", None)]
    assert [e["text"] for e in answer["team"]] == ["Internal: check the disk"]
    assert answer["status"] == ticket["status"]


def test_what_was_typed_is_kept_as_it_is_and_nowhere_else(db, agent, client):  # noqa: F811
    ticket = _open(agent, client)
    typed = ["<img src=x onerror=alert(1)> & <b>bold</b>", "الصور بطيئة جدا\nمنذ الصباح", "long " * 1999 + "end"]
    for words in typed:
        _add(agent, ticket, "client", words, direction="in")
        _add(agent, ticket, "team", words)
    answer = _read(agent, ticket)
    assert sorted(e["text"] for e in answer["client"]) == sorted(typed)
    assert sorted(e["text"] for e in answer["team"]) == sorted(typed)
    db.rollback()
    elsewhere = str([(row.changes, row.reason) for row in db.scalars(select(AuditLog))]) \
        + str([(e.detail, e.note) for e in db.scalars(select(TicketEvent))])
    assert not any(part in elsewhere for part in ("onerror", "الصور", "long long"))


def test_the_same_entry_is_added_once(db, agent, client):  # noqa: F811
    ticket = _open(agent, client)
    body = _entry("client", "Called them back", direction="in")
    for _ in range(2):
        answer = agent.post(_url(ticket), json=body)
        assert answer.status_code == 200, answer.text
    assert len(answer.json()["client"]) == 1
    changed = agent.post(_url(ticket), json=body | {"text": "Other words"})
    assert (changed.status_code, changed.json()["detail"]) == (422, "already added")
    for other in ({"how": "email"}, {"said_at": "2027-01-04T08:00:00Z"}):
        changed = agent.post(_url(ticket), json=body | other)
        assert (changed.status_code, changed.json()["detail"]) == (422, "already added"), other
    note = _entry(text="Noted")
    assert agent.post(_url(ticket), json=note).status_code == 200
    assert agent.post(_url(ticket), json=note | {"mentions": [NOBODY]}).json()["detail"] == "already added"


def test_what_the_client_said_reopens_a_resolved_ticket(db, agent, client):  # noqa: F811
    ticket = _open(agent, client)
    _status(db, ticket, "resolved")
    assert _add(agent, ticket, "team", "They may call")["status"] == "resolved"
    assert _add(agent, ticket, "client", "Glad it works")["status"] == "resolved"  # we wrote, they did not
    assert _add(agent, ticket, "client", "It broke again", direction="in")["status"] == "open"
    assert _now_status(db, ticket) == "open"
    kinds = [e.kind for e in db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket["id"]))]
    assert "reopened" in kinds and "message_logged" in kinds


def test_a_closed_ticket_is_never_reopened(db, agent, client, products):  # noqa: F811
    line = ClientProduct(client_id=client.id, site_id=client.main_site, product_id=products("RadView Example"))
    db.add(line)
    db.commit()
    ticket = _open(agent, client, line.product_id)
    for since, status, reason in ((None, "closed", "solved"),
                                  (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30), "resolved", None)):
        _status(db, ticket, status, since, close_reason=reason)
        assert _read(agent, ticket)["status"] == "closed"
        for direction in ("in", "out"):
            answer = agent.post(_url(ticket), json=_entry("client", "Hello?", direction=direction))
            assert (answer.status_code, answer.json()["detail"]) == (422, "ticket is closed"), answer.text
        assert _add(agent, ticket, "team", "Open a linked one")["status"] == "closed"
    assert _read(agent, ticket)["client"] == []


def test_logging_a_reply_leaves_a_waiting_ticket_waiting(db, agent, client):  # noqa: F811
    ticket = _open(agent, client)
    _status(db, ticket, "waiting")
    assert _add(agent, ticket, "client", "Here are the times", direction="in")["status"] == "waiting"
    assert _now_status(db, ticket) == "waiting"

def test_mentions_are_only_of_people_who_may_work_tickets(db, app, hrflow, agent, client):  # noqa: F811
    colleague = _signed_in(app, hrflow, COLLEAGUE)
    ticket = _open(agent, client)
    for other in db.scalars(select(StaffRef)):  # earlier tests leave people in the shared database
        other.may_work_tickets = False
    for person in (AGENT, COLLEAGUE):
        db.merge(StaffRef(id=person["public_id"], name=person["name"], email="someone@example.com", is_active=True,
                          may_work_tickets=True, version=1, received_at=dt.datetime.now(dt.timezone.utc)))
    db.commit()
    assert [p["id"] for p in _read(agent, ticket)["people"]] == [COLLEAGUE["public_id"]]  # never oneself

    answer = agent.post(_url(ticket), json=_entry(text="@Someone look", mentions=[NOBODY]))
    assert (answer.status_code, answer.json()["detail"]) == (422, "cannot be mentioned")
    db.rollback()
    assert list(db.scalars(select(TicketMessage))) == [] and list(db.scalars(select(Mention))) == []

    twice = [COLLEAGUE["public_id"]] * 2
    mine = _add(agent, ticket, "team", "@Salma Example please look", mentions=twice)["team"][0]
    assert [m["id"] for m in mine["mentions"]] == [COLLEAGUE["public_id"]] and not mine["mentions_me"]
    assert _read(colleague, ticket)["team"][0]["mentions_me"]
    wrong = agent.post(_url(ticket), json=_entry("client", "Hi", mentions=twice))
    assert wrong.status_code == 422


def test_who_may_read_and_write(db, app, hrflow, agent, client):  # noqa: F811
    ticket = _open(agent, client)
    looker = _signed_in(app, hrflow, LOOKER)
    assert _read(looker, ticket)["people"] == []
    assert looker.post(_url(ticket), json=_entry()).status_code == 403
    missing = {"id": str(uuid.uuid4())}
    assert agent.get(_url(missing, "thread")).status_code == 404
    assert agent.post(_url(missing), json=_entry()).status_code == 404
    for bad in (_entry(text="   "), _entry("client", direction="in", how=None), _entry(direction="out"),
                _entry(text="x" * 10001)):
        assert agent.post(_url(ticket), json=bad).status_code == 422
    later = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).isoformat()
    answer = agent.post(_url(ticket), json=_entry("client", "Hi", direction="in", said_at=later))
    assert (answer.status_code, answer.json()["detail"]) == (422, "said later than now")
