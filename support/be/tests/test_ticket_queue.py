"""TKT-3: the list of tickets, its tabs, search and order, through the browser API. Made-up data only."""
import datetime as dt
import time
import uuid

import pytest
from sqlalchemy import String, event, literal, select

from app.clients.models import ClientSite
from app.desk import queue
from app.desk.models_tickets import Ticket, TicketClock
from tests.test_clients_products import _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_tickets import AGENT, OUTSIDER, _open

BASE = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)


@pytest.fixture()
def agent(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, AGENT)


def _ask(browser, **ask) -> dict:
    answer = browser.post("/api/desk/tickets/search", json=ask)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _titles(browser, **ask) -> list[str]:
    return [row["title"] for row in _ask(browser, **ask)["rows"]]


def _set(db, page, *, hours=None, **values) -> None:
    ticket = db.get(Ticket, page["id"])
    for name, value in values.items():
        setattr(ticket, name, value)
    if hours is not None:
        ticket.status_since = BASE + dt.timedelta(hours=hours)
    db.commit()


def _desk(db, agent, client) -> None:
    """Six tickets of one client: title, priority, hours since the start of its state, and the state."""
    mine = AGENT["public_id"]
    other = "5f0c1d2e-0000-4000-8000-00000000d1ff"
    for title, priority, hours, values in (
            ("normal old", "normal", 1, {}),
            ("high new", "high", 5, {"owner_id": mine, "status": "open"}),
            ("critical", "critical", 9, {"owner_id": other, "status": "open"}),
            ("high old", "high", 2, {"owner_id": mine, "status": "waiting", "wait_reason": "client_reply"}),
            ("done early", "critical", 3, {"status": "resolved", "resolution": "Made-up answer"}),
            ("done late", "normal", 4, {"status": "resolved", "resolution": "Made-up answer", "owner_id": mine})):
        # A first contact long ago: every clock is overdue, so the order does not depend on when the test runs.
        _set(db, _open(agent, client, title=title, priority=priority), hours=hours,
             first_contact_at=BASE + dt.timedelta(hours=hours), **values)


def test_order_and_each_tab_holds_its_count(db, agent, client):  # noqa: F811
    _desk(db, agent, client)
    expected = {"open": ["critical", "high old", "high new", "normal old"], "mine": ["high old", "high new"],
                "unassigned": ["normal old"], "waiting": ["high old"],
                "overdue": ["critical", "high old", "high new", "normal old"], "done": ["done late", "done early"]}
    for tab, titles in expected.items():
        found = _ask(agent, tab=tab)
        assert [row["title"] for row in found["rows"]] == titles, tab
        assert found["counts"] == {name: len(rows) for name, rows in expected.items()}
        assert found["total"] == len(titles) and found["page"] == 1
    high = _ask(agent, priority="high")
    assert [row["title"] for row in high["rows"]] == ["high old", "high new"]
    assert high["counts"] == {"mine": 2, "unassigned": 0, "waiting": 1, "open": 2, "overdue": 2, "done": 0}


def test_a_row_holds_what_the_list_shows(db, agent, client, products):  # noqa: F811
    line_product = products("RadView Example")
    page = _open(agent, client, line_product)
    (row,) = _ask(agent)["rows"]
    assert row == {
        "id": page["id"], "number": page["number"], "title": "Images are slow", "client_name": client.name,
        "site_name": "Main site", "product_name": "RadView Example", "status": "new", "wait_reason": None,
        "priority": "normal", "owned": False, "owner_name": None, "cover": "not_covered", "may_start": False,
        "paid": "not_priced", "since": row["since"], "due": row["due"]}
    _set(db, page, priority="critical")  # a critical one starts whatever its cover
    assert _ask(agent)["rows"][0]["may_start"] is True
    _open(agent, client, title="No product")
    unknown = next(row for row in _ask(agent)["rows"] if row["title"] == "No product")
    assert (unknown["cover"], unknown["may_start"], unknown["product_name"]) == ("to_confirm", True, None)


def test_the_columns_sort(db, agent, client):  # noqa: F811
    _desk(db, agent, client)
    by_title = ["critical", "high new", "high old", "normal old"]
    assert _titles(agent, sort="title") == by_title
    assert _titles(agent, sort="title", descending=True) == by_title[::-1]
    by_deadline = ["critical", "high old", "high new", "normal old"]
    assert _titles(agent, sort="due") == by_deadline
    assert _titles(agent, sort="due", descending=True) == by_deadline[::-1]
    for sort in ("number", "status", "priority", "owner", "cover", "start"):
        for descending in (False, True):
            assert sorted(_titles(agent, sort=sort, descending=descending)) == by_title, sort
    assert _titles(agent, sort="owner")[-1] == "normal old"  # nobody last


def test_search_by_number_client_site_and_words(db, agent, client):  # noqa: F811
    other = _new_client(db, "Sample Clinic")
    branch = str(uuid.uuid4())
    db.add(ClientSite(id=branch, client_id=other.id, name="فرع المعادي"))
    db.commit()
    first = _open(agent, client, title="Images are slow", description="The viewer stops after login")
    second = _open(agent, other, title="الطابعة لا تعمل", description="مشكلة في الأشعة", site_id=branch)

    def ids(text):
        return {row["id"] for row in _ask(agent, text=text)["rows"]}

    only_first, only_second = {first["id"]}, {second["id"]}
    short = first["number"].removeprefix("SUP-")
    for text in (first["number"], first["number"].lower(), short):
        assert ids(text) == only_first, text
    assert ids("example hosp") == only_first
    assert ids("sample") == only_second
    assert ids("المعادى") == only_second  # the site, spelled the other way
    assert ids("viewer login") == only_first  # words, in the description
    assert ids("SLOW images") == only_first
    assert ids("الطابعه") == ids("الاشعه") == ids("الأَشِعَّة") == only_second
    assert ids("viewer printer") == ids("-") == ids("100%") == set()
    assert ids("   ") == only_first | only_second
    nothing = _ask(agent, text="no such words")
    assert set(nothing["counts"].values()) == {0} and nothing["total"] == 0


def test_stored_text_is_compared_cleaned(db):  # noqa: F811
    """Every mark that is dropped and every letter that counts as another, also in a text not yet normalized."""
    marked = "".join(f"\u0628{mark}" for mark in queue._DROPPED)
    presented = "\ufee3\ufeb8\ufedc\ufee0\ufe94"  # "problem" typed as Arabic presentation forms
    for stored, expected in ((marked, "\u0628" * len(queue._DROPPED)), (presented, "\u0645\u0634\u0643\u0644\u0647"),
                             (queue._SAME_FROM + " ABC", queue._SAME_TO + " abc"), (None, "")):
        assert db.scalar(select(queue._plain(literal(stored, String)))) == expected


def test_a_resolved_ticket_past_its_days_shows_closed(db, agent, client):  # noqa: F811
    _desk(db, agent, client)
    early = _ask(agent, tab="done", text="done early")["rows"][0]
    _set(db, early, status_since=dt.datetime.now(dt.timezone.utc))  # just resolved; the other one long ago
    done = _ask(agent, tab="done")
    assert {row["title"]: row["status"] for row in done["rows"]} == {"done early": "resolved", "done late": "closed"}
    assert done["counts"]["done"] == 2 and done["counts"]["open"] == 4
    assert _titles(agent, tab="done", sort="status", descending=True) == ["done late", "done early"]


def test_reading_needs_the_permission(db, app, hrflow, client):  # noqa: F811
    outsider = _signed_in(app, hrflow, OUTSIDER)
    assert outsider.post("/api/desk/tickets/search", json={}).status_code == 403


def test_two_thousand_tickets_answer_quickly(db, app, agent, client, app_engine):  # noqa: F811
    page = _open(agent, client)
    first = db.get(Ticket, page["id"])
    copied = {c.name: getattr(first, c.name) for c in Ticket.__table__.columns}
    description = "A made-up description of a made-up problem with the viewer. " * 20
    db.add_all([Ticket(**copied | {
        "id": str(uuid.uuid4()), "number": f"SUP-2026-{10_000 + i}", "title": f"Made-up ticket {i}",
        "description": description, "priority": ("normal", "high", "critical")[i % 3],
        "status_since": BASE + dt.timedelta(minutes=i), "first_contact_at": BASE + dt.timedelta(minutes=i),
        "authorised_at": BASE + dt.timedelta(minutes=i)}) for i in range(1999)])  # one object each: writes are audited
    db.commit()
    kept = db.get(TicketClock, page["id"])
    clock = {c.name: getattr(kept, c.name) for c in TicketClock.__table__.columns}
    db.add_all([TicketClock(**clock | {"ticket_id": i})
                for i in db.scalars(select(Ticket.id).where(Ticket.id != page["id"]))])
    db.commit()
    assert len(db.scalars(select(Ticket.id)).all()) == 2000

    statements = []

    def seen(conn, cursor, statement, *rest):
        statements.append(statement)

    engine = app.state.sessions.kw["bind"]
    event.listen(engine, "before_cursor_execute", seen)
    try:
        counted = {}
        for name, ask in (("plain", {}), ("searched", {"text": "viewer problem"}), ("Arabic", {"text": "مشكلة الأشعة"}), ("sorted", {"sort": "cover"}), ("overdue", {"tab": "overdue"}),
                          ("last", {"page": 999})):
            statements.clear()
            started = time.perf_counter()
            found = _ask(agent, **ask)
            assert time.perf_counter() - started < 2, name
            assert found["total"] == {"searched": 1999, "Arabic": 0, "overdue": 1999}.get(name, 2000), name
            counted[name] = len(statements)
        assert found["page"] == 2000 // queue.PAGE_SIZE
        statements.clear()
        _ask(agent, priority="normal", page=14)  # a page of 17 rows asks as often as one of 50
        assert len(statements) == counted["plain"]
    finally:
        event.remove(engine, "before_cursor_execute", seen)
