"""CON-3b: cover and contracts on a client's page. Made-up data only."""
from sqlalchemy import event, func

from app.clients.models import ClientSite
from app.contracts import client_cover
from app.contracts import cover as rules
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_clients_editing import editor  # noqa: F401  (fixture)
from tests.test_contracts_cover import DAY, END, START, _active, _annual, _contract, _product_line
from tests.test_contracts_tables import TODAY, WHY, _agreement, _booked, _cover, _new, line  # noqa: F401

READER = dict(public_id="5f0c1d2e-0000-4000-8000-00000000c3b1", name="Reader Example",
              permissions=["contracts.client.read", "contracts.agreement.read"])
CLIENT_ONLY = dict(public_id="5f0c1d2e-0000-4000-8000-00000000c3b3", name="Desk Example",
                   permissions=["contracts.client.read"])
LINE_KEYS = {"line_id", "result", "reason_code", "kind", "agreement_number", "covered_until", "starts_on", "ended_on",
             "refused_on", "in_subscription"}
CONTRACT_KEYS = {"id", "number", "start_date", "end_date", "status", "sites", "never_released_on", "paid_job"}
OTHER = dict(public_id="5f0c1d2e-0000-4000-8000-00000000c3b2", name="Other Example",
             permissions=["contracts.agreement.read", "desk.ticket.read"])


def _get(browser, client_id):
    return browser.get(f"/api/contracts/clients/{client_id}/cover")


def test_cover_of_each_line_and_the_contracts(db, client, line, products, seller, app, hrflow):  # noqa: F811
    wing = _new(db, ClientSite(client_id=client.id, name="East wing"))
    cloud = _product_line(db, client, products("Cloud Example"), wing.id)
    waiting = _product_line(db, client, products("Viewer Example"), wing.id)
    bare = _product_line(db, client, products("Bare Example"))
    gone = _product_line(db, client, products("Gone Example"), archived_at=func.now())

    running = _contract(db, line, status="active")
    running.billed_to_id = seller.id
    _annual(db, line, running, status="active")
    later = _contract(db, waiting, start=END + DAY, end=END + 365 * DAY)
    _annual(db, waiting, later, start=END + DAY, end=END + 365 * DAY)
    over = _contract(db, line, start=START - 400 * DAY, end=START - 40 * DAY, status="active")
    _booked(db, line, over)
    _agreement(db, line)  # a deal: not listed
    _cover(db, cloud, "cloud", TODAY, None, status="to_confirm")
    db.commit()

    found = _get(_signed_in(app, hrflow, READER), client.id).json()

    lines = {row["line_id"]: row for row in found["lines"]}
    assert gone.id not in lines
    assert [(lines[p.id]["result"], lines[p.id]["reason_code"]) for p in (line, cloud, waiting, bare)] == [
        ("covered", "active"), ("to_confirm", "to_confirm"), ("not_covered", "waits_release"),
        ("not_covered", "no_cover")]
    assert lines[line.id]["agreement_number"] == running.number
    assert lines[line.id]["covered_until"] == END.isoformat()
    main = db.get(ClientSite, client.main_site).name
    assert [(c["number"], c["status"], c["sites"]) for c in found["contracts"]] == [
        (running.number, "active", [main]), (later.number, "agreed", ["East wing"]), (over.number, "ended", [main])]
    assert found["billed_to"] == sorted([seller.name, client.name], key=str.casefold)
    # Nothing else is sent: no amounts.
    assert set(found) == {"day", "lines", "contracts", "billed_to", "of", "manage"}
    assert {key for row in found["lines"] for key in row} == LINE_KEYS
    assert {key for row in found["contracts"] for key in row} == CONTRACT_KEYS
    assert found["day"] == TODAY.isoformat()

    plain = _get(_signed_in(app, hrflow, CLIENT_ONLY), client.id).json()
    assert (plain["contracts"], plain["billed_to"]) == ([], [])
    assert {row["agreement_number"] for row in plain["lines"]} == {None}
    assert [{**row, "agreement_number": None} for row in found["lines"]] == plain["lines"]
    assert seller.name not in str(plain) and running.number not in str(plain)


def test_who_may_read_it_and_an_unknown_client(db, client, app, hrflow):  # noqa: F811
    db.commit()
    assert _get(_signed_in(app, hrflow, OTHER), client.id).status_code == 403
    reader = _signed_in(app, hrflow, READER)
    assert _get(reader, "no-such-client").status_code == 404
    assert _get(reader, "%00").status_code == 404
    empty = _get(reader, client.id).json()
    assert (empty["lines"], empty["contracts"], empty["billed_to"]) == ([], [], [])


def test_twelve_lines_take_as_many_queries_as_one(db, client, products, app, hrflow):  # noqa: F811
    reader = _signed_in(app, hrflow, READER)
    engine, counted = app.state.engine, []

    def add(number):
        product_line = _product_line(db, client, products(f"Example {number}"))
        agreement = _contract(db, product_line, status="active")
        _annual(db, product_line, agreement, status="active")
        db.commit()

    def queries():
        counted.clear()
        event.listen(engine, "before_cursor_execute", count)
        try:
            assert _get(reader, client.id).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", count)
        return len(counted)

    def count(*_):
        counted.append(1)

    add(0)
    queries()  # the first question also renews what the session needs
    one = queries()
    for number in range(1, 12):
        add(number)
    assert queries() == one


def test_ended_cover_and_a_cancelled_contract(db, client, line, app, hrflow):  # noqa: F811
    _active(db, line, "free", START, TODAY - DAY)
    closed = {"closed_at": func.now(), "closed_by": "u-1001", "closed_reason": WHY}
    cancelled = _agreement(db, line, status="cancelled", **closed)
    _booked(db, line, cancelled, state="void")
    db.commit()
    found = _get(_signed_in(app, hrflow, READER), client.id).json()
    assert [(row["reason_code"], row["ended_on"]) for row in found["lines"]] == [("ended", (TODAY - DAY).isoformat())]
    assert [(c["status"], len(c["sites"])) for c in found["contracts"]] == [("cancelled", 1)]


def test_history_follows_the_cover_at_each_sites_day(db, client, line, products, monkeypatch, app, hrflow):  # noqa: F811
    # The office is already a day ahead of the far site, where the contract's last day is still running.
    monkeypatch.setattr(rules, "today_in", lambda zone, at=None: TODAY if zone == "America/New_York" else TODAY + DAY)
    far = _new(db, ClientSite(client_id=client.id, name="Far site", time_zone="America/New_York"))
    there = _product_line(db, client, products("Far Example"), far.id)
    last = _contract(db, there, start=START, end=TODAY, status="active")
    _annual(db, there, last, start=START, end=TODAY, status="active")
    db.commit()
    reader = _signed_in(app, hrflow, READER)

    found = _get(reader, client.id).json()
    lines = {row["line_id"]: row for row in found["lines"]}
    assert lines[there.id]["result"] == "covered"
    assert [(c["number"], c["status"]) for c in found["contracts"]] == [(last.number, "active")]
    assert found["billed_to"] == [client.name]
    assert found["day"] is None  # the two sites are on different days

    monkeypatch.setattr(rules, "today_in", lambda zone, at=None: TODAY + DAY)
    found = _get(reader, client.id).json()
    assert [c["status"] for c in found["contracts"]] == ["ended"]
    assert (found["billed_to"], found["day"]) == ([], (TODAY + DAY).isoformat())


def test_an_early_end_and_an_agreed_contract_never_released(db, client, line, products, app, hrflow):  # noqa: F811
    cut = _contract(db, line, status="active", end_scheduled_on=TODAY - DAY, end_scheduled_at=func.now(),
                    end_scheduled_by="u-1001")
    _annual(db, line, cut, status="active")
    old = _product_line(db, client, products("Old Example"))
    waited = _contract(db, old, start=START - 400 * DAY, end=START - 40 * DAY)
    _annual(db, old, waited, start=START - 400 * DAY, end=START - 40 * DAY)
    # Its header has passed, but cover of one of its lines still runs.
    longer = _product_line(db, client, products("Longer Example"))
    header = _contract(db, longer, start=START - 400 * DAY, end=TODAY - 10 * DAY, status="active")
    _annual(db, longer, header, start=START, end=END, status="active")
    db.commit()

    found = _get(_signed_in(app, hrflow, READER), client.id).json()
    rows = {c["number"]: (c["status"], c["never_released_on"], c["end_date"]) for c in found["contracts"]}
    assert rows == {cut.number: ("ended", None, (TODAY - DAY).isoformat()),
                    waited.number: ("agreed", (START - 40 * DAY).isoformat(), (START - 40 * DAY).isoformat()),
                    header.number: ("active", None, (TODAY - 10 * DAY).isoformat())}
    assert found["billed_to"] == [client.name]


def test_the_answer_says_which_versions_it_is_of(db, client, line, app, hrflow):  # noqa: F811
    db.commit()
    of = _get(_signed_in(app, hrflow, READER), client.id).json()["of"]
    page = _signed_in(app, hrflow, READER).get(f"/api/clients/{client.id}").json()
    assert of["client_version"] == page["version"]
    assert {(s["id"], s["version"]) for s in of["sites"]} == {(s["id"], s["version"]) for s in page["sites"]}
    keys = ("id", "version", "site_id", "product_id")
    assert [[row[k] for k in keys] for row in of["lines"]] == [[row[k] for k in keys] for row in page["products"]]


def test_one_answer_is_of_one_moment(db, client, line, app, app_engine, hrflow, monkeypatch):  # noqa: F811
    """A contract saved while the answer is put together is not half in it."""
    db.commit()
    reader, stamp = _signed_in(app, hrflow, READER), client_cover.clients.page_stamp

    def saved_meanwhile(session, client_id):
        found = stamp(session, client_id)
        _annual(db, line, _contract(db, line, status="active"), status="active")
        db.commit()
        return found

    monkeypatch.setattr(client_cover.clients, "page_stamp", saved_meanwhile)
    found = _get(reader, client.id).json()
    assert (found["contracts"], found["lines"][0]["result"]) == ([], "not_covered")


def test_one_instant_gives_every_site_its_day(db, client, line, app, hrflow, monkeypatch):  # noqa: F811
    _annual(db, line, _contract(db, line, status="active"), status="active")
    db.commit()
    asked, today_in = [], rules.today_in

    def noted(time_zone, at=None):
        asked.append(at)
        return today_in(time_zone, at)

    monkeypatch.setattr(rules, "today_in", noted)
    assert _get(_signed_in(app, hrflow, READER), client.id).status_code == 200
    assert asked and None not in asked and len(set(asked)) == 1
