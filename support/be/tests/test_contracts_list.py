"""CON-1c: the contract list. Made-up clients, products and amounts only."""
import datetime as dt
import itertools
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.clients import api as clients
from app.contracts import cover, listing
from app.contracts.models import Agreement, AgreementLine, Entitlement
from app.service import audit
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import _new_client, client, products  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import LOOKER, _new, _ok, _step, officer  # noqa: F401

TODAY = dt.datetime.now(dt.timezone.utc).date()
DAY = dt.timedelta(days=1)


@pytest.fixture(autouse=True)
def pinned_today(monkeypatch):
    """Every site's day is the day the tests count from, also around midnight."""
    monkeypatch.setattr(cover, "today_in", lambda _zone: TODAY)


def _search(browser, **wanted) -> dict:
    return _ok(browser.post("/api/agreements/search", json=wanted))


def _contract(browser, client, product, start=-100, end=200, **changed) -> dict:  # noqa: F811
    return _ok(_new(browser, client, product, start_date=str(TODAY + start * DAY), end_date=str(TODAY + end * DAY),
                    **changed))


def _activate(db, deal, covered_from=None):  # noqa: F811
    """What releasing early does (CON-5a)."""
    db.rollback()
    with audit.reason(db, "Made-up reason"):
        db.get(Agreement, deal["id"]).status = "active"
        for cover in db.scalars(select(Entitlement)):
            if cover.status == "waiting":
                cover.status, cover.released_early = "active", True
                cover.covered_from, cover.start_kind = covered_from or cover.start_date, "release"
        db.commit()


def _cancel(db, deal):  # noqa: F811
    """What cancelling does (CON-5b): the contract closed, its lines set aside and their cover cancelled."""
    db.rollback()
    with audit.reason(db, "Made-up reason"):
        row = db.get(Agreement, deal["id"])
        row.status, row.closed_at = "cancelled", dt.datetime(2027, 2, 28, 23, 0, tzinfo=dt.timezone.utc)
        row.closed_reason, row.closed_by = "Made-up reason", row.owner_id or row.updated_by
        lines = db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == row.id)).all()
        for line in lines:
            line.state = "void"
        for cover in db.scalars(select(Entitlement).where(
                Entitlement.agreement_line_id.in_([line.id for line in lines]))):
            if cover.status == "waiting":
                cover.status, cover.cancel_kind = "cancelled", "contract_cancelled"
        db.commit()


def test_each_status_has_its_tab_and_cover_words(db, officer, client, products):  # noqa: F811
    a, b, c, d, e = (products(name) for name in "ABCDE")
    active = _contract(officer, client, a, agreed=True)
    _activate(db, active)
    ending = _contract(officer, client, b, end=10, agreed=True)
    _activate(db, ending)
    ended = _contract(officer, client, c, start=-100, end=-1, agreed=True)
    _activate(db, ended)
    agreed = _contract(officer, client, d, agreed=True)
    proposed = _contract(officer, client, e)
    bare = _ok(_new(officer, client))
    lost = _ok(_step(officer, _contract(officer, client, e), "lost", reason="Made-up reason"))
    cancelled = _contract(officer, client, products("F"), agreed=True)
    _cancel(db, cancelled)
    cloud_only = _new_client(db, "Cloud Only Sample")  # no contract: in no tab, and no number to find

    found = _search(officer)
    assert found["counts"] == {"proposed": 2, "agreed": 1, "active": 2, "ended": 1, "lost": 1, "cancelled": 1,
                              "paid_jobs": 0}
    assert found["total"] == 8
    assert cloud_only.id not in {row["client_id"] for row in found["rows"]}
    assert _search(officer, text="Cloud Only")["rows"] == []
    rows = {row["id"]: row for row in found["rows"]}
    assert [row["status"] for row in found["rows"]] == [
        "proposed", "proposed", "agreed", "active", "active", "ended", "lost", "cancelled"]
    says = {key: (row["cover"]["state"], row["cover"]["note"], row["cover"]["days"]) for key, row in rows.items()}
    assert says[active["id"]] == ("covered", "until", None)
    assert says[ending["id"]] == ("ending", "ends_in", 10)
    assert says[ended["id"]] == ("none", "ended", None)
    assert says[agreed["id"]] == ("waiting", "waits_release", None)
    assert says[proposed["id"]] == ("none", "not_agreed", None)
    assert says[cancelled["id"]] == ("none", "cancelled", None)
    assert rows[cancelled["id"]]["cover"]["on"] == "2027-03-01"  # Cairo's date of the moment it was closed
    assert says[bare["id"]] == ("none", "no_products", None)
    assert says[lost["id"]] == ("none", "lost", None)
    assert rows[lost["id"]]["products"] == ["E"] and rows[lost["id"]]["sites"] == ["Main site"]
    for tab, count in found["counts"].items():
        assert _search(officer, tab=tab)["total"] == count


def test_search_by_number_or_client_in_both_languages(db, officer, client, products):  # noqa: F811
    other = _new_client(db, "Sample Imaging")
    other.name_ar = "مركز العينة"
    db.commit()
    first = _ok(_new(officer, client))
    second = _ok(_new(officer, other))
    for text, expected in (("example hosp", first), ("العينة", second), (second["number"][-4:], second),
                           (first["number"].lower(), first)):
        assert [row["id"] for row in _search(officer, text=text)["rows"]] == [expected["id"]], text
    nothing = _search(officer, text="AGR-1999-0900")
    assert (nothing["rows"], nothing["total"], nothing["counts"]["proposed"]) == ([], 0, 2)


def test_thirty_lines_are_one_row(officer, client, products):
    deal = _ok(_new(officer, client, *(products(f"Product {n:02}") for n in range(30)), total="3000"))
    row, = _search(officer)["rows"]
    assert row["id"] == deal["id"] and len(row["products"]) == 30


def test_the_list_needs_the_permission_to_read_contracts(app, hrflow, db, staff):  # noqa: F811
    assert _search(_signed_in(app, hrflow, LOOKER))["total"] == 0
    assert _signed_in(app, hrflow, READER).post("/api/agreements/search", json={}).status_code == 403


def _in_every_order(status, answers):
    agreement = SimpleNamespace(status=status)
    told = {listing.standing(agreement, True, list(order)) for order in itertools.permutations(answers)}
    assert len(told) == 1
    return told.pop()


def _answer(result, reason, today=TODAY, **more):
    return cover.CoverAnswer(result, reason, **more), today


def test_the_cover_column_does_not_depend_on_the_order_of_lines():
    later = [_answer("not_covered", cover.STARTS_LATER, starts_on=TODAY + days * DAY) for days in (19, 5)]
    assert _in_every_order("agreed", later).on == TODAY + 5 * DAY
    # One last day, two sites whose days differ: the fewest days left, so amber wherever one site is within 30 days.
    until = TODAY + 31 * DAY
    two_sites = [_answer("covered", cover.ACTIVE, day, covered_until=until) for day in (TODAY, TODAY + DAY)]
    assert _in_every_order("active", two_sites) == listing.Standing("ending", "ends_in", until, 30)


def test_an_agreement_never_released_says_so(db, officer, client, products):  # noqa: F811
    _contract(officer, client, products("A"), end=-1, agreed=True)
    row, = _search(officer)["rows"]
    assert (row["status"], row["cover"]["note"], row["cover"]["on"]) == ("agreed", "never_started", str(TODAY - DAY))


def test_judging_goes_through_each_booking_once(monkeypatch):
    """Guard: going through every booking for every contract took seconds with thousands of contracts."""
    read = []

    class Booking:
        def __init__(self, n):
            self.n, self.client_product_id = n, str(n)

        @property
        def agreement_id(self):
            read.append(self.n)
            return str(self.n)

    class Db:
        def execute(self, _query):
            return SimpleNamespace(all=lambda: [Booking(n) for n in range(200)])

    at = SimpleNamespace(counts_at="site", product_id="product", time_zone="Africa/Cairo", family=())
    monkeypatch.setattr(clients, "cover_lines", lambda _db, ids: {one: at for one in ids})
    monkeypatch.setattr(cover, "covers", lambda _db, _ids: [])
    agreements = [SimpleNamespace(id=str(n)) for n in range(200)]
    listing.judged(Db(), {one.id: [] for one in agreements}, agreements)
    assert len(read) == 200


def test_only_active_contracts_are_judged_for_rows_not_shown(db, officer, client, products, monkeypatch):  # noqa: F811
    active = _contract(officer, client, products("A"), agreed=True)
    _activate(db, active)
    _contract(officer, client, products("B"), agreed=True)
    _ok(_new(officer, client, products("C")))
    judged, judge = [], cover.judge
    monkeypatch.setattr(cover, "judge", lambda *args: judged.append(args[0].product_id) or judge(*args))
    assert _search(officer, tab="proposed")["total"] == 1 and len(judged) == 1
    assert _search(officer)["total"] == 3 and len(judged) == 3  # the active one and the agreed one


def test_the_clients_page_starts_with_those_with_a_contract_or_a_deal(db, app, hrflow, officer, client,  # noqa: F811
                                                                      products):  # noqa: F811
    """Who is on it: an agreed or active contract that has not ended, else a proposed deal. No one else."""
    reads = _signed_in(app, hrflow, dict(LOOKER, public_id="5f0c1d2e-0000-4000-8000-00000000c1e2",
                                         permissions=["contracts.agreement.read", "contracts.client.read"]))
    second, third = _new_client(db, "Beta Sample"), _new_client(db, "Gamma Sample")
    _new_client(db, "Cloud Only Sample")
    product = products("A")
    _activate(db, _contract(officer, client, product, end=-1, agreed=True))  # ended: the deal below shows
    deal = _ok(_new(officer, client, follow_up_on="2027-01-12"))
    _ok(_new(officer, client, follow_up_on="2027-02-12"))
    _contract(officer, second, product, end=100, agreed=True)
    longest = _contract(officer, second, products("B"), end=300, agreed=True)
    _ok(_new(officer, second))  # a contract wins over a deal
    _ok(_step(officer, _ok(_new(officer, third)), "lost", reason="Made-up reason"))

    found = _ok(reads.get("/api/agreements/clients"))
    assert found["total"] == 2
    rows = {row["client_id"]: row for row in found["rows"]}
    assert (rows[client.id]["stands"], rows[client.id]["number"], rows[client.id]["follow_up_on"]) == (
        "proposed", deal["number"], "2027-01-12")
    assert (rows[second.id]["stands"], rows[second.id]["number"], rows[second.id]["until"]) == (
        "contract", longest["number"], str(TODAY + 300 * DAY))
    assert [row["name"] for row in found["rows"]] == sorted(row["name"] for row in found["rows"])

    for number, rights in enumerate((["contracts.client.read"], ["contracts.agreement.read"])):
        half = _signed_in(app, hrflow, dict(LOOKER, public_id=f"5f0c1d2e-0000-4000-8000-00000000c1e{number}",
                                            permissions=rights))
        assert half.get("/api/agreements/clients").status_code == 403, rights
