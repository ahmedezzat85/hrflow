"""CON-11: the free first year. Made-up clients, people and products only."""
import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event, select

from app.clients.models import ClientProduct, ProductSetting
from app.contracts import cover, free_year_start
from app.contracts.models import Agreement, Entitlement, Event
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import _add, _lines, client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import _count, _id, _new, _ok, _why

READ, WRITE = "contracts.agreement.read", "contracts.agreement.write"
OFFICER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c111",
               permissions=[READ, WRITE, "contracts.client.read", "contracts.client.write"])
LOOKER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c112", permissions=[READ, "contracts.client.read"])
TODAY = dt.datetime.now(ZoneInfo("Africa/Cairo")).date()
DAY = dt.timedelta(days=1)


@pytest.fixture()
def officer(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, OFFICER)


def _added(browser, client, product, **changed) -> str:  # noqa: F811
    line_id = _id()
    _ok(_add(browser, client, product, line_id, **changed))
    return line_id


def _version(db, line_id) -> int:  # noqa: F811
    db.rollback()
    line = db.get(ClientProduct, line_id, populate_existing=True)
    return line.version if line else 1


def _start(browser, db, line_id, installed_on=None, new=None, version=None):  # noqa: F811
    return browser.post("/api/contracts/free-year", json={
        "id": new or _id(), "line_id": line_id, "version": version or _version(db, line_id),
        "installed_on": str(installed_on) if installed_on else None})


def _rows(db, line_id) -> list[Entitlement]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(Entitlement).where(Entitlement.client_product_id == line_id)))


def test_the_free_year_runs_from_the_installation_date_and_bills_nothing(db, officer, client,  # noqa: F811
                                                                         products):
    installed = TODAY - 30 * DAY
    line = _added(officer, client, products(), installed_on=str(installed))
    new = _id()
    started = _ok(_start(officer, db, line, new=new))
    assert started["start_date"] == str(installed)
    [saved] = _rows(db, line)
    assert (saved.kind, saved.status, saved.covered_from) == ("free_first_year", "active", installed)
    answer = cover.check_cover_many(db, [line])[line]
    assert (answer.result, answer.kind, answer.covered_until) == ("covered", "free_first_year", saved.end_date)
    assert _count(db, Agreement) == 0
    assert db.scalar(select(Event.kind).where(Event.entitlement_id == new)) == "free_year_started"

    assert _ok(_start(officer, db, line, new=new)) == started  # the same request again
    assert _why(_start(officer, db, line, installed, new=new)) == "already saved otherwise"  # not the same request
    assert _why(_start(officer, db, line)) == "has had cover"  # asked for twice
    assert len(_rows(db, line)) == 1


@pytest.mark.parametrize("installed, last", [("2028-02-29", "2029-02-28"), ("2027-03-01", "2028-02-29")])
def test_a_leap_day_at_either_end(db, officer, client, products, monkeypatch, installed, last):  # noqa: F811
    monkeypatch.setattr(free_year_start, "today_in", lambda zone: dt.date(2027, 1, 1))  # whenever the test runs
    line = _added(officer, client, products())
    assert _ok(_start(officer, db, line, installed))["end_date"] == last


def test_a_missing_date_is_asked_for_and_saved_on_the_product(db, officer, client, products):  # noqa: F811
    line = _added(officer, client, products())
    assert _why(_start(officer, db, line)) == "installation date needed"
    assert _rows(db, line) == []
    _ok(_start(officer, db, line, TODAY))
    assert _lines(officer, client)[0]["installed_on"] == str(TODAY)


def test_a_year_that_is_over_is_refused_with_its_dates_and_saves_nothing(db, officer, client, products):  # noqa: F811
    installed = TODAY - 730 * DAY
    saved, unsaved = (_added(officer, client, products(f"Example {n}"), installed_on=d)
                      for n, d in ((1, str(installed)), (2, None)))
    for response in (_start(officer, db, saved), _start(officer, db, unsaved, installed)):
        assert _why(response) == "free year is over"
        assert response.json()["installed_on"] == str(installed) and response.json()["free_until"] < str(TODAY)
    db.rollback()
    assert db.get(ClientProduct, unsaved).installed_on is None
    assert _rows(db, saved) == _rows(db, unsaved) == []


def test_another_date_than_the_saved_one_is_refused(db, officer, client, products):  # noqa: F811
    line = _added(officer, client, products(), installed_on=str(TODAY))
    refused = _start(officer, db, line, TODAY - DAY)
    assert _why(refused) == "installation date differs" and refused.json()["installed_on"] == str(TODAY)


def test_a_second_product_bought_later_gets_its_own_year(db, officer, client, products):  # noqa: F811
    first = _added(officer, client, products("Archive Example"), installed_on=str(TODAY - 100 * DAY))
    _ok(_start(officer, db, first))
    second = _added(officer, client, products("Viewer Example"), installed_on=str(TODAY))
    assert _ok(_start(officer, db, second))["start_date"] == str(TODAY)


def test_a_subscription_product_and_booked_cover_get_no_free_year(db, officer, client, products):  # noqa: F811
    cloud, plain = products("Cloud Example"), products("Archive Example")
    db.get(ProductSetting, cloud).included_in_subscription = True
    db.commit()
    assert _why(_start(officer, db, _added(officer, client, cloud), TODAY)) == "support is included"
    deal = _ok(_new(officer, client, plain, start_date=str(TODAY + 400 * DAY), end_date=str(TODAY + 700 * DAY)))
    _ok(officer.post(f"/api/agreements/{deal['id']}/agree", json={"version": deal["version"]}))
    line = _lines(officer, client)
    [booked] = [row["id"] for row in line if row["product_id"] == plain]
    assert _why(_start(officer, db, booked, TODAY)) == "has had cover"


@pytest.mark.parametrize("status, cancel_kind, ran, why", [
    ("cancelled", "deal_lost", False, None),
    ("cancelled", "ended_early", True, "has had cover"),
    ("cancelled", "ended_early", None, "earlier cover unclear"),
])
def test_cancelled_cover_counts_only_if_it_had_started(db, officer, client, products,  # noqa: F811
                                                       status, cancel_kind, ran, why):
    line = _added(officer, client, products(), installed_on=str(TODAY))
    saved = db.get(ClientProduct, line)
    db.add(Entitlement(id=_id(), client_product_id=line, site_id=saved.site_id, product_id=saved.product_id,
                       guard_site_id=saved.site_id, kind="free", start_date=TODAY - 50 * DAY, end_date=TODAY,
                       status=status, cancel_kind=cancel_kind, covered_from=TODAY - 50 * DAY,
                       ended_early_at=dt.datetime.now(dt.timezone.utc) if ran else None,
                       created_by=OFFICER["public_id"]))
    db.commit()
    response = _start(officer, db, line)
    if why:
        assert _why(response) == why
    else:
        _ok(response)


def test_only_staff_who_record_contracts_may_start_it(db, app, hrflow, officer, client, products):  # noqa: F811
    line = _added(officer, client, products(), installed_on=str(TODAY))
    assert _start(_signed_in(app, hrflow, LOOKER), db, line).status_code == 403
    assert _rows(db, line) == []
    assert _start(officer, db, _id()).status_code == 404
    for day in ("0001-01-01", "9999-12-31"):
        assert _start(officer, db, line, day).status_code == 422


def test_a_line_changed_to_another_product_since_it_was_read_gets_nothing(db, officer, client,  # noqa: F811
                                                                          products):
    line = _added(officer, client, products("Archive Example"))
    seen = _version(db, line)
    saved = db.get(ClientProduct, line)
    saved.product_id = products("Viewer Example")
    db.commit()
    response = _start(officer, db, line, TODAY, version=seen)
    assert response.status_code == 409 and response.json()["detail"] == "changed by someone else"
    assert _rows(db, line) == [] and db.get(ClientProduct, line).installed_on is None


def test_saving_a_missing_date_also_needs_the_right_to_change_clients(db, app, hrflow, officer, client,  # noqa: F811
                                                                      products):
    recorder = _signed_in(app, hrflow, dict(OFFICER, public_id=OTHER["public_id"],
                                            permissions=[READ, WRITE, "contracts.client.read"]))
    unsaved = _added(officer, client, products("Archive Example"))
    assert _start(recorder, db, unsaved, TODAY).status_code == 403
    assert _rows(db, unsaved) == [] and db.get(ClientProduct, unsaved).installed_on is None
    saved = _added(officer, client, products("Viewer Example"), installed_on=str(TODAY))
    _ok(_start(recorder, db, saved))


def test_a_saved_date_out_of_range_is_refused_and_breaks_nothing(db, officer, client, products):  # noqa: F811
    line = _added(officer, client, products(), installed_on="9999-12-31")
    assert _why(_start(officer, db, line)) == "installation date out of range"
    assert _rows(db, line) == []
    assert cover.check_cover_many(db, [line])[line].result == "not_covered"


def test_the_id_of_an_imported_free_year_is_not_repeated(db, officer, client, products):  # noqa: F811
    line = _added(officer, client, products(), installed_on=str(TODAY))
    new = _id()
    _ok(_start(officer, db, line, new=new))
    said = db.scalar(select(Event.detail).where(Event.entitlement_id == new))
    other = _id()  # as CON-9b leaves it: the same event, without what was typed
    second = _added(officer, client, products("Viewer Example"), installed_on=str(TODAY))
    saved = db.get(ClientProduct, second)
    db.add(Entitlement(id=other, client_product_id=second, site_id=saved.site_id, product_id=saved.product_id,
                       guard_site_id=saved.site_id, kind="free_first_year", start_date=TODAY, end_date=TODAY + 364 * DAY,
                       status="active", covered_from=TODAY, created_by=OFFICER["public_id"]))
    db.flush()
    db.add(Event(kind="free_year_started", actor_id=OFFICER["public_id"], client_id=client.id, entitlement_id=other,
                 detail={k: said[k] for k in ("start_date", "end_date")}))
    db.commit()
    assert _why(_start(officer, db, second, new=other)) == "already saved otherwise"


def test_work_for_one_ticket_is_not_cover(db, officer, client, products):  # noqa: F811
    line = _added(officer, client, products(), installed_on=str(TODAY))
    saved = db.get(ClientProduct, line)
    db.add(Entitlement(id=_id(), client_product_id=line, site_id=saved.site_id, product_id=saved.product_id,
                       guard_site_id=saved.site_id, kind="on_demand", start_date=TODAY, end_date=TODAY, status="active",
                       covered_from=TODAY, created_by=OFFICER["public_id"]))
    db.commit()
    _ok(_start(officer, db, line))


@pytest.mark.parametrize("model, moment", [(ClientProduct, "before_update"), (Event, "before_insert"),
                                           (Event, "after_insert")])
def test_midnight_at_the_site_while_saving_saves_nothing(db, officer, client, products, monkeypatch,  # noqa: F811
                                                         model, moment):
    days = [dt.date(2027, 1, 1)]  # the last day of this free year
    monkeypatch.setattr(free_year_start, "today_in", lambda zone: days[-1])
    line = _added(officer, client, products())
    new, version, installed = _id(), _version(db, line), dt.date(2026, 1, 2)
    history = _count(db, Event)

    def midnight(*_):
        days.append(dt.date(2027, 1, 2))

    event.listen(model, moment, midnight)
    try:
        response = _start(officer, db, line, installed, new=new, version=version)
    finally:
        event.remove(model, moment, midnight)
    assert response.status_code == 409 and response.json() == {"detail": "the day changed"} and len(days) > 1
    assert _rows(db, line) == [] and _count(db, Event) == history
    saved = db.get(ClientProduct, line)
    assert (saved.version, saved.installed_on) == (version, None)
    assert _why(_start(officer, db, line, installed, new=new)) == "free year is over"  # asked again

    days.append(dt.date(2027, 1, 1))
    first = _ok(_start(officer, db, line, installed, new=new))
    days.append(dt.date(2027, 1, 2))
    assert _ok(_start(officer, db, line, installed, new=new, version=version)) == first  # a repeat stays one
