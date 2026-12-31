"""TKT-7: notices to staff, through the browser API. Made-up data only."""
import datetime as dt
import uuid
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.contracts.models import BusinessCalendar
from app.desk import notices
from app.desk.models_tickets import Notice, Ticket, TicketMessage
from app.service.models import HolidayRef
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_ticket_life import _done, _worker
from tests.test_tickets import AGENT, OUTSIDER, _open, agent  # noqa: F401

CAIRO = ZoneInfo("Africa/Cairo")
COLLEAGUE = dict(AGENT, public_id="5f0c1d2e-0000-4000-8000-00000000d107", name="Salma Example")
ME, HER = AGENT["public_id"], COLLEAGUE["public_id"]


@pytest.fixture()
def me(db, agent):  # noqa: F811
    return _worker(db, ME, "Made Up Engineer")


@pytest.fixture()
def her(db, app, hrflow, me):  # noqa: F811
    browser = _signed_in(app, hrflow, COLLEAGUE)
    _worker(db, HER, "Salma Example")
    return browser


def _list(browser, **body) -> dict:
    answer = browser.post("/api/desk/notices/search", json=body)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _about(browser, ticket) -> list[dict]:
    return [row for row in _list(browser)["rows"] if row["ticket_id"] == ticket["id"]]


def _count(browser) -> int:
    answer = browser.post("/api/desk/notices/count")
    assert answer.status_code == 200, answer.text
    return answer.json()["unread"]


def _say(browser, ticket, text, **more):
    body = {"id": str(uuid.uuid4()), "channel": "team", "text": text} | more
    return browser.post(f"/api/desk/tickets/{ticket['id']}/messages", json=body)


def test_a_new_ticket_tells_everyone_else_who_works_tickets(db, agent, her, client):  # noqa: F811
    third = _worker(db, str(uuid.uuid4()), "Third Engineer")
    gone = _worker(db, str(uuid.uuid4()), "Former Engineer", may=False)
    ticket = _open(agent, client)
    told = list(db.scalars(select(Notice.person_id).where(Notice.ticket_id == ticket["id"])))
    assert {HER, third} <= set(told) and len(told) == len(set(told))
    assert ME not in told and gone not in told
    assert _about(agent, ticket) == []

    row, = _about(her, ticket)
    assert (row["kind"], row["number"], row["author"], row["owned"], row["read"]) == \
        ("new_ticket", ticket["number"], "Made Up Engineer", False, False)


def test_assigned_to_you_and_not_by_you(db, agent, her, client):  # noqa: F811
    ticket = _open(agent, client)
    ticket = _done(agent, ticket, "take")  # my own action
    assert _about(agent, ticket) == []
    ticket = _done(agent, ticket, "assign", person_id=HER, note="Yours")
    row = _about(her, ticket)[0]
    assert (row["kind"], row["author"], row["owned"]) == ("assigned", "Made Up Engineer", True)
    assert [r["kind"] for r in _about(her, ticket)] == ["assigned", "new_ticket"]
    assert _about(agent, ticket) == []


def test_mentioned_once_each_and_never_yourself(db, agent, her, client):  # noqa: F811
    ticket = _open(agent, client)
    body = {"id": str(uuid.uuid4()), "mentions": [HER, ME]}
    text = "@Salma Example please look, @Made Up Engineer"
    for _ in range(2):  # the same entry sent again
        assert _say(agent, ticket, text, **body).status_code == 200
    rows = [r for r in _about(her, ticket) if r["kind"] == "mentioned"]
    assert [(r["author"], r["text"]) for r in rows] == [("Made Up Engineer", text)]
    assert {m["name"] for m in rows[0]["mentions"]} == {"Salma Example", "Made Up Engineer"}
    assert _about(agent, ticket) == []


def test_opening_the_ticket_reads_its_notices(db, agent, her, client):  # noqa: F811
    first, second = _open(agent, client), _open(agent, client, title="Second")
    before = _count(her)
    assert _say(agent, first, "@Salma Example", mentions=[HER]).status_code == 200
    assert _count(her) == before + 1

    answer = her.post("/api/desk/notices/read", json={"ticket_id": first["id"]})
    assert answer.json() == {"unread": before - 1}
    assert [r["read"] for r in _about(her, first)] == [True, True]
    assert [r["read"] for r in _about(her, second)] == [False]
    assert _list(her)["unread"] == before - 1
    # Somebody else's opening reads nothing of mine.
    assert agent.post("/api/desk/notices/read", json={"ticket_id": second["id"]}).status_code == 200
    assert _count(her) == before - 1


def test_without_the_permission_there_are_no_notices(app, hrflow, agent, her, client):  # noqa: F811
    _open(agent, client)
    outsider = _signed_in(app, hrflow, OUTSIDER)
    for path, body in (("search", {}), ("count", None), ("read", {"ticket_id": str(uuid.uuid4())})):
        assert outsider.post(f"/api/desk/notices/{path}", json=body).status_code == 403, path


def _wait_since(db, ticket, since: dt.datetime, owner_id: str = ME) -> None:  # noqa: F811
    db.rollback()
    row = db.get(Ticket, ticket["id"])
    row.status, row.wait_reason, row.status_since, row.owner_id = "waiting", "client_reply", since, owner_id
    db.commit()


def _reminders(db, ticket, now: dt.datetime, person: str = ME) -> list[dt.datetime]:  # noqa: F811
    db.rollback()
    notices.remind(db, person, now=now)
    db.commit()
    return list(db.scalars(select(Notice.created_at).where(Notice.ticket_id == ticket["id"],
                                                           Notice.kind == "waiting_reminder")
                           .order_by(Notice.created_at)))


def test_one_reminder_after_three_working_days(db, agent, me, client):  # noqa: F811
    calendar = db.scalars(select(BusinessCalendar)).one()
    calendar.working_days, calendar.day_end, calendar.time_zone = [7, 1, 2, 3, 4], dt.time(17), "Africa/Cairo"
    db.add(HolidayRef(name="Made up day", first_day=dt.date(2031, 3, 9), last_day=dt.date(2031, 3, 9), version=1,
                      received_at=dt.datetime.now(dt.timezone.utc)))
    db.commit()
    ticket = _open(agent, client)
    thursday = dt.datetime(2031, 3, 6, 10, tzinfo=CAIRO)
    _wait_since(db, ticket, thursday)
    # Friday and Saturday are the weekend and Sunday the 9th is a holiday.
    due = dt.datetime(2031, 3, 12, 17, tzinfo=CAIRO)
    assert _reminders(db, ticket, due - dt.timedelta(minutes=1)) == []
    assert _reminders(db, ticket, due, person=HER) == []  # not the owner
    assert _reminders(db, ticket, due + dt.timedelta(hours=1)) == [due]
    assert _reminders(db, ticket, due + dt.timedelta(days=30)) == [due]
    row = next(r for r in _about(agent, ticket) if r["kind"] == "waiting_reminder")
    assert (row["author"], row["wait_reason"], row["read"]) == (None, "client_reply", False)

    # Set waiting again later: one more.
    _wait_since(db, ticket, dt.datetime(2031, 4, 6, 10, tzinfo=CAIRO))
    assert len(_reminders(db, ticket, dt.datetime(2031, 5, 1, tzinfo=CAIRO))) == 2


def test_anything_logged_starts_the_three_days_again(db, agent, me, client):  # noqa: F811
    ticket = _open(agent, client)
    _wait_since(db, ticket, dt.datetime(2031, 3, 2, 10, tzinfo=CAIRO))
    db.add(TicketMessage(ticket_id=ticket["id"], channel="team", text="Called them", author_id=ME,
                         sent_at=dt.datetime(2031, 3, 20, 10, tzinfo=CAIRO)))
    db.commit()
    assert _reminders(db, ticket, dt.datetime(2031, 3, 21, tzinfo=CAIRO)) == []
    assert len(_reminders(db, ticket, dt.datetime(2031, 4, 1, tzinfo=CAIRO))) == 1


def test_no_reminder_after_the_reply(db, agent, me, client):  # noqa: F811
    ticket = _done(agent, _done(agent, _open(agent, client), "take"), "wait", wait_reason="client_reply")
    assert _say(agent, ticket, "Here it is", channel="client", direction="in", how="email").status_code == 200
    assert _reminders(db, ticket, dt.datetime(2031, 5, 1, tzinfo=CAIRO)) == []


@pytest.mark.parametrize("said_at, why", [("9999-12-31T23:00:00-05:00", "said later than now"),
                                          ("0001-01-01T00:00:00+05:00", "said too long ago")])
def test_a_time_at_the_edge_of_the_calendar_is_refused(agent, me, client, said_at, why):  # noqa: F811
    ticket = _open(agent, client)
    answer = _say(agent, ticket, "Then", channel="client", direction="in", how="phone", said_at=said_at)
    assert (answer.status_code, answer.json()["detail"]) == (422, why), answer.text
