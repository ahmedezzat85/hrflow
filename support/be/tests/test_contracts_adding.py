"""CON-4: sites and products added to an active contract."""
import datetime as dt

import pytest
from sqlalchemy import event, select

from app.clients import api as clients
from app.contracts import adding, releasing, starting
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _client, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import READ, WRITE, _count, _id, _new, _ok, _why, officer  # noqa: F401
from tests.test_contracts_release import END, START, TODAY, _covers, _do, contract, manager  # noqa: F401


@pytest.fixture(autouse=True)
def site_date(monkeypatch):
    """Today at every site. A test may move it."""
    today = [TODAY]
    for module in (releasing, starting, adding):
        monkeypatch.setattr(module, "today_in", lambda zone: today[0])
    return today


@pytest.fixture()
def running(manager, contract):  # noqa: F811
    """A released contract of product A, total 1000."""
    def make(*names, **dates):
        return _ok(_do(manager, contract(*names, **dates)))

    return make


def _line(client, product_id, **changed) -> dict:  # noqa: F811
    return {"id": _id(), "site_id": client.main_site, "product_id": product_id, "amount": "300.00",
            "starts_on": str(TODAY)} | changed


def _add(browser, deal, *lines, **body):
    return browser.post(f"/api/agreements/{deal['id']}/lines",
                        json={"version": deal["version"], "lines": list(lines)} | body)


def _agreement(db, deal) -> Agreement:  # noqa: F811
    db.rollback()
    return db.get(Agreement, deal["id"])


def _rows(db, deal):  # noqa: F811
    db.rollback()
    return [(line.client_product_id, line.amount, line.start_date, line.end_date, line.added_later)
            for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == deal["id"])
                                   .order_by(AgreementLine.created_at, AgreementLine.id))]


def _cover(db, deal):  # noqa: F811
    return {c.id: (c.status, c.start_date, c.end_date, c.covered_from, c.version) for c in _covers(db, deal)}


def test_an_added_line_waits_raises_the_total_and_changes_nothing_else(officer, manager, db, client,  # noqa: F811
                                                                         products, running):
    deal = running()
    rows, cover = _rows(db, deal), _cover(db, deal)
    line = _line(client, products("B"))
    saved = _ok(_add(officer, deal, line))
    assert (saved["total"], saved["version"] > deal["version"], len(saved["lines"])) == ("1300.00", True, 2)
    assert _rows(db, deal)[:1] == rows
    assert _rows(db, deal)[1][1:] == (300, TODAY, END, True)
    after = _cover(db, deal)
    assert {key: after[key] for key in cover} == cover
    [new] = [c for c in _covers(db, deal) if c.id not in cover]
    assert (new.status, new.start_date, new.end_date, new.covered_from) == ("waiting", TODAY, END, None)
    said = db.scalar(select(Event).where(Event.kind == "lines_added"))
    [told] = [row for row in said.detail["lines"] if row["entitlement_id"]]
    assert (told["start_date"], told["end_date"]) == (str(TODAY), str(END))
    assert [row["entitlement_id"] for row in said.detail["lines"] if row["entitlement_id"]] == [new.id]

    assert _ok(_add(officer, deal, line)) == saved  # the second press
    assert _why_or_status(_add(officer, deal, line | {"amount": "301.00"})) == 409

    assert _ok(_do(manager, saved))["status"] == "active"  # its own release, later than the first
    assert _covers(db, deal) and {c.status for c in _covers(db, deal)} == {"active"}
    assert {key: _cover(db, deal)[key] for key in cover} == cover


def _why_or_status(response):
    return response.json()["detail"] if response.status_code == 422 else response.status_code


def test_dates_products_and_contracts_that_take_no_line(officer, db, client, products, running,  # noqa: F811
                                                        contract, site_date):  # noqa: F811
    product_a, product_b = products("A2"), products("B")
    deal = running()
    assert _why(_add(officer, deal, _line(client, product_b, end_date=str(END + dt.timedelta(days=1))))) == (
        "date after the contract ends")
    assert _why(_add(officer, deal, _line(client, product_b, end_date=str(TODAY - dt.timedelta(days=1))))) == (
        "date before the start")
    assert _why(_add(officer, deal, _line(client, product_b), _line(client, product_b))) == "product twice"
    on_it = deal["lines"][0]["product_id"]
    refused = _add(officer, deal, _line(client, on_it), _line(client, product_a))
    assert _why(refused) == "already covered" and refused.json()["clashes"][0]["number"] == deal["number"]
    assert len(_rows(db, deal)) == 1 and _agreement(db, deal).total == 1000
    not_running = contract("C")
    assert _why(_add(officer, not_running, _line(client, product_b))) == "wrong status"
    site_date[0] = after = END + dt.timedelta(days=1)
    assert _why(_add(officer, deal, _line(client, product_b, starts_on=str(after)))) == "date before the start"
    site_date[0] = END  # on the last day
    _ok(_add(officer, deal, _line(client, product_b, starts_on=str(END))))
    assert _rows(db, deal)[1][2:4] == (END, END)


def test_a_contract_ended_early_takes_no_line(officer, manager, db, client, products, running):  # noqa: F811
    deal = running()
    ended = _ok(_do(manager, deal, "end", last_day=str(TODAY + dt.timedelta(days=3))))
    assert _why(_add(officer, ended, _line(client, products("B")))) == "contract was ended"


def test_a_new_site_comes_with_its_line_or_not_at_all(officer, db, client, products, running):  # noqa: F811
    deal, product = running(), products("B")
    site = {"id": _id(), "name": "North annex", "time_zone": "Africa/Cairo"}
    line = _line(client, product, site_id=site["id"])
    lines_before = len(clients.lines_in_use(db, client.id))
    assert _why(_add(officer, deal, line, new_site=site | {"time_zone": "Mars/Base"})) == "unknown time zone"
    bad = line | {"end_date": str(END + dt.timedelta(days=1))}
    assert _why(_add(officer, deal, bad, new_site=site)) == "date after the contract ends"
    db.rollback()
    assert len(clients.lines_in_use(db, client.id)) == lines_before
    assert clients.site_time_zones(db, {site["id"]}) == {}
    saved = _ok(_add(officer, deal, line, new_site=site))
    assert site["id"] in {row["site_id"] for row in saved["lines"]}
    assert _ok(_add(officer, deal, line, new_site=site)) == saved


def test_the_price_offered_is_for_the_days_left(officer, client, products, running, site_date):  # noqa: F811
    deal = running()  # 1000 for 331 days, to 9 January 2028
    site_date[0] = dt.date(2027, 7, 1)
    on_it, other = deal["lines"][0]["product_id"], products("B")

    def offered(**params):
        return officer.get(f"/api/agreements/{deal['id']}/lines/suggestion", params=params)

    zone = {"time_zone": "Africa/Cairo"}
    answer = _ok(offered(product_id=other, site_id=client.main_site))
    assert answer == {"currency": "EGP", "starts_on": "2027-07-01", "ends_on": str(END), "days": 193, "amount": "600.00"}
    assert _ok(offered(product_id=on_it, **zone))["amount"] == "600.00"  # a new site
    assert _ok(offered(product_id=other, end_date="2027-07-01", **zone))["amount"] is None  # rounds to nothing
    assert _why(offered(product_id=other, end_date=str(END + dt.timedelta(days=1)), **zone)) == "date after the contract ends"


def test_an_older_version_is_refused(officer, db, client, products, running):  # noqa: F811
    deal = running()
    _ok(_add(officer, deal, _line(client, products("B"))))
    assert _add(officer, deal, _line(client, products("C"))).status_code == 409
    assert len(_rows(db, deal)) == 2


def test_a_price_is_offered_only_for_a_site_of_this_client_or_a_planned_zone(officer, db, client,  # noqa: F811
                                                                            products, running, monkeypatch):  # noqa: F811
    deal, product = running(), products("B")
    monkeypatch.setattr(adding, "today_in", lambda zone: TODAY + dt.timedelta(days=zone == "Asia/Tokyo"))

    def offered(**params):
        return officer.get(f"/api/agreements/{deal['id']}/lines/suggestion", params={"product_id": product} | params)

    assert _ok(offered(time_zone="Asia/Tokyo"))["starts_on"] == str(TODAY + dt.timedelta(days=1))
    for params in ({}, {"time_zone": "Mars/Base"}):
        assert _why(offered(**params)) == "unknown time zone"
    assert _why(offered(site_id=_id())) == "unknown site"
    other = _client(db, "Another Example Hospital")
    elsewhere = _id()
    clients.add_site(db, other.id, elsewhere, name="Elsewhere", time_zone="Africa/Cairo", city="", address="", note="")
    db.commit()
    assert _why(offered(site_id=elsewhere)) == "unknown site"


@pytest.mark.parametrize("change", ["site name", "site zone", "site left out", "buying", "amount", "end date",
                                    "one row only", "a row more", "another person"])
def test_only_the_very_same_save_again_is_a_second_press(officer, app, hrflow, db, client, products,  # noqa: F811
                                                         running, change):  # noqa: F811
    deal = running()
    site = {"id": _id(), "name": "North annex", "time_zone": "Africa/Cairo"}
    lines = [_line(client, products("B"), site_id=site["id"]), _line(client, products("C"))]
    saved = _ok(_add(officer, deal, *lines, new_site=site))
    assert _ok(_add(officer, deal, *lines[::-1], new_site=site)) == saved
    browser, body = officer, {"new_site": site}
    if change.startswith("site "):
        body = {} if change == "site left out" else {"new_site": site | (
            {"name": "South annex"} if change == "site name" else {"time_zone": "Asia/Tokyo"})}
    elif change == "buying":
        lines[0]["bought"] = "direct"
    elif change == "amount":
        lines[0]["amount"] = "301.00"
    elif change == "end date":
        lines[0]["end_date"] = str(END)
    elif change == "one row only":
        lines = lines[:1]
    elif change == "a row more":
        lines.append(_line(client, products("D")))
    else:
        browser = _signed_in(app, hrflow, dict(OTHER, permissions=[READ, WRITE, "contracts.client.write"]))
    assert _add(browser, deal, *lines, **body).status_code == 409
    assert len(_rows(db, deal)) == 3


def test_what_cannot_be_saved_as_sent_is_refused(officer, db, client, products, running):  # noqa: F811
    deal, one = running(), _id()
    b, c = products("B"), products("C")
    assert _why(_add(officer, deal, _line(client, b, id=one), _line(client, c, id=one))) == "line twice"
    assert _add(officer, deal, _line(client, b, currency="EGP")).status_code == 422
    assert _add(officer, deal, _line(client, b), currency="EGP").status_code == 422
    taken = str(db.scalar(select(AgreementLine.id)))
    assert _add(officer, deal, _line(client, b, id=taken)).status_code == 409  # the id of another line
    assert len(_rows(db, deal)) == 1


def test_an_id_taken_at_the_same_moment_is_a_conflict(officer, db, client, products, running,  # noqa: F811
                                                      monkeypatch):
    deal = running()
    monkeypatch.setattr(adding, "_saved_before", lambda *_: False)  # it was not there when looked for
    taken = str(db.scalar(select(AgreementLine.id)))
    assert _add(officer, deal, _line(client, products("B"), id=taken)).status_code == 409
    assert len(_rows(db, deal)) == 1


def test_midnight_between_the_price_and_the_save_saves_nothing(officer, db, client, products,  # noqa: F811
                                                              running, site_date):  # noqa: F811
    deal, line = running(), _line(client, products("B"), end_date=str(TODAY))
    site_date[0] = TODAY + dt.timedelta(days=1)
    response = _add(officer, deal, line)
    assert (response.status_code, response.json()) == (409, {"detail": "the day changed"})
    assert len(_rows(db, deal)) == 1


@pytest.mark.parametrize("when", ["right after the first look", "as the event is written"])
def test_a_day_that_turns_over_while_saving_adds_nothing(officer, db, client, products, running,  # noqa: F811
                                                         monkeypatch, when):
    deal, tomorrow = running(), TODAY + dt.timedelta(days=1)
    lines = [_line(client, products("B")), _line(client, products("C"))]  # two lines of one zone
    today, looks = [TODAY], iter([TODAY])

    def midnight(*_):
        today[0] = tomorrow

    monkeypatch.setattr(adding, "today_in", (lambda zone: next(looks, tomorrow)) if when.startswith("right")
                        else lambda zone: today[0])
    if not when.startswith("right"):
        event.listen(Event, "before_insert", midnight)
    try:
        response = _add(officer, deal, *lines)
        assert (response.status_code, response.json()) == (409, {"detail": "the day changed"})
    finally:
        if event.contains(Event, "before_insert", midnight):
            event.remove(Event, "before_insert", midnight)
    assert len(_rows(db, deal)) == 1 and _agreement(db, deal).total == 1000
    assert _count(db, Entitlement) == 1


@pytest.mark.parametrize("permissions, products_allowed", [([WRITE], False), ([READ], False), ([READ, WRITE], True)])
def test_who_may_add(app, hrflow, db, client, products, running, permissions, products_allowed):  # noqa: F811
    deal = running()
    browser = _signed_in(app, hrflow, dict(OTHER, permissions=permissions))
    response = _add(browser, deal, _line(client, products("B")))  # a product the client does not have yet
    assert response.status_code == 403
    assert len(_rows(db, deal)) == 1
    if products_allowed:  # reading and writing suffice for a product the client has, not for a new one
        site = {"id": _id(), "name": "North annex", "time_zone": "Africa/Cairo"}
        line = _line(client, deal["lines"][0]["product_id"], site_id=site["id"])
        assert _add(browser, deal, line, new_site=site).status_code == 403
