"""CON-6: the Renewals list and "Not renewing". Made-up clients, people, products and reasons only."""
import datetime as dt
import threading

import pytest
from sqlalchemy import select

from app.contracts import ending, moving, releasing, renewals, starting
from app.clients.models import ClientProduct, ClientSite
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event, SlaPolicy
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_cover import _active, _product_line
from tests.test_contracts_deals import OFFICER, READ, WRITE, _count, _id, _new, _ok, _step, _why, officer  # noqa: F401
from tests.test_contracts_move import _move
from tests.test_contracts_release import _covers, _do, contract, manager  # noqa: F401

TODAY = dt.date(2027, 3, 15)  # the sites' date in every test
START = TODAY - dt.timedelta(days=300)
URL = "/api/renewals"


@pytest.fixture(autouse=True)
def site_date(monkeypatch):
    """Today at every site. A test may move it."""
    day = [TODAY]
    for module in (releasing, starting, ending, moving):
        monkeypatch.setattr(module, "today_in", lambda zone, *at: day[0])
    return day


@pytest.fixture()
def running(manager, contract):  # noqa: F811
    """A released contract of these products, ending in `days` days."""
    def make(*names, days=20):
        return _ok(_do(manager, contract(*names, start=START, end=TODAY + dt.timedelta(days=days))))

    return make


def _list(browser, tab="yearly") -> dict:
    return _ok(browser.get(URL, params={"tab": tab}))


def _lines(browser, tab="yearly") -> list[dict]:
    return [line for row in _list(browser, tab)["rows"] for line in row["lines"]]


def _take(browser, lines, reason="The client closed this site"):
    seen = [{"entitlement_id": line["entitlement_id"], "version": line.get("version", 1),
             "agreement_version": line.get("agreement_version")} for line in lines]
    return browser.post(URL + "/not-renewing", json={"lines": seen, "reason": reason})


def _later(officer, client, old):  # noqa: F811
    """A second contract for the same product, from the day after the first ends."""
    return _ok(_new(officer, client, old["lines"][0]["product_id"], agreed=True,
                    start_date=str(TODAY + dt.timedelta(days=21)), end_date=str(TODAY + dt.timedelta(days=385))))


def test_day_60_is_listed_and_day_61_is_not_and_ended_cover_stays(officer, running, site_date):  # noqa: F811
    for name, days in (("A", 61), ("B", 60), ("C", 0)):
        running(name, days=days)
    assert [line["days_left"] for line in _lines(officer)] == [0, 60]
    site_date[0] = TODAY + dt.timedelta(days=1)
    assert [line["days_left"] for line in _lines(officer)] == [-1, 59, 60]


def test_one_row_for_a_client_with_the_total_of_its_lines(officer, client, running):  # noqa: F811
    first, second = running("A", "B", days=20), running("C", days=40)
    found = _list(officer)
    [row] = found["rows"]
    assert found["counts"] == {"yearly": 1, "free_year": 0, "cloud_free": 0}
    assert (row["client_id"], row["currency"], row["total"]) == (client.id, "EGP", "2000.00")
    assert [(line["agreement_number"], line["days_left"], line["amount"]) for line in row["lines"]] == [
        (first["number"], 20, "500.00"), (first["number"], 20, "500.00"), (second["number"], 40, "1000.00")]
    assert _list(officer, "free_year")["rows"] == []


def test_a_booked_renewal_keeps_the_line_until_it_is_released(officer, manager, db, client,  # noqa: F811
                                                              running):  # noqa: F811
    old = running("A")
    [cover] = _covers(db, old)
    new = _later(officer, client, old)
    # What saving a renewal writes (CON-6, the next part): the new line says which cover it renews.
    db.scalar(select(AgreementLine).where(AgreementLine.agreement_id == new["id"])).renews_entitlement_id = cover.id
    db.commit()
    [line] = _lines(officer)
    assert line["renewal"] == {"agreement_id": new["id"], "number": new["number"], "status": "agreed"}
    assert _why(_take(officer, [line])) == "already renewed"
    _ok(_do(manager, new))
    assert _lines(officer) == []


def test_cover_that_runs_on_without_being_a_renewal_takes_the_line_off(officer, client, running):  # noqa: F811
    _later(officer, client, running("A"))  # waits
    assert _lines(officer) == []


def test_not_renewing_keeps_who_and_why_and_changes_no_cover(officer, db, running):  # noqa: F811
    deal = running("A", "B")
    first, second = _lines(officer)
    before = [(c.id, c.status, c.end_date) for c in _covers(db, deal)]
    assert _why(_take(officer, [first], "  ")) == "reason is needed"
    answer = _ok(_take(officer, [first]))
    assert answer["reason"] == "The client closed this site"
    assert [line["entitlement_id"] for line in _lines(officer)] == [second["entitlement_id"]]
    assert [(c.id, c.status, c.end_date) for c in _covers(db, deal)] == before
    cover = db.get(Entitlement, first["entitlement_id"])
    assert (cover.not_renewing_by, cover.not_renewing_reason) == (OFFICER["public_id"], "The client closed this site")
    said = db.scalar(select(Event).where(Event.kind == "not_renewing"))
    assert (said.agreement_id, said.note, [row["entitlement_id"] for row in said.detail["lines"]]) == (
        deal["id"], "The client closed this site", [first["entitlement_id"]])
    assert _ok(_take(officer, [first])) == answer  # the second press
    assert _why(_take(officer, [first], "Another reason")) == "already taken off"
    assert _why(_take(officer, [first, second])) == "already taken off"
    assert _count(db, Event, Event.kind == "not_renewing") == 1


def test_only_what_is_on_the_list_is_taken_off_all_or_none(officer, db, running):  # noqa: F811
    running("A", days=20)
    far = running("B", days=90)
    [near] = _lines(officer)
    [later] = _covers(db, far)
    unlisted = {"entitlement_id": later.id, "version": later.version,
                "agreement_version": db.get(Agreement, far["id"]).version}
    assert _why(_take(officer, [near, unlisted])) == "not on the list"
    assert _take(officer, [near, {"entitlement_id": _id()}]).status_code == 404
    assert _lines(officer) == [near]


@pytest.mark.parametrize("permissions, reads, takes", [(["contracts.client.read"], 403, 403), ([WRITE], 403, 403), ([READ], 200, 403),
                                                       ([READ, WRITE], 200, 200)])
def test_who_may_see_and_take_off(app, hrflow, officer, running, permissions, reads, takes):  # noqa: F811
    running("A")
    lines = _lines(officer)
    browser = _signed_in(app, hrflow, dict(OTHER, permissions=permissions))
    assert browser.get(URL).status_code == reads
    assert _take(browser, lines).status_code == takes


def test_free_years_and_cloud_cover_have_a_tab_each_with_one_row_a_line(officer, db, client, products):  # noqa: F811
    for name, kind, days in (("A", "free_first_year", 10), ("B", "cloud", 30), ("C", "free", -5), ("D", "cloud", None)):
        line = _product_line(db, client, products(name))
        _active(db, line, kind, start=START, end=None if days is None else TODAY + dt.timedelta(days=days))
    db.commit()
    found = _list(officer, "cloud_free")
    assert found["counts"] == {"yearly": 0, "free_year": 1, "cloud_free": 2}  # no end date: never listed
    assert [(row["currency"], row["total"], row["lines"][0]["days_left"]) for row in found["rows"]] == [
        (None, None, -5), (None, None, 30)]
    assert [line["kind"] for line in _lines(officer, "free_year")] == ["free_first_year"]
    _ok(_take(officer, _lines(officer, "free_year")))
    assert _list(officer)["counts"] == {"yearly": 0, "free_year": 0, "cloud_free": 2}


def test_grace_that_still_counts_is_named_and_an_archived_client_is_left_out(officer, db, client,  # noqa: F811
                                                                            products, site_date):  # noqa: F811
    line = _product_line(db, client, products("A"))
    ended = _active(db, line, "cloud", start=START, end=TODAY - dt.timedelta(days=3))
    _active(db, line, "grace", start=TODAY - dt.timedelta(days=2), end=TODAY + dt.timedelta(days=5),
            grace_for_id=ended.id)
    db.commit()
    assert [row["grace_until"] for row in _lines(officer, "cloud_free")] == [str(TODAY + dt.timedelta(days=5))]
    site_date[0] = TODAY + dt.timedelta(days=6)
    assert [row["grace_until"] for row in _lines(officer, "cloud_free")] == [None]
    client.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert _lines(officer, "cloud_free") == []


def test_what_changed_after_it_was_listed_is_not_taken_off(officer, manager, db, running):  # noqa: F811
    deal = running("A", "B")
    seen = _lines(officer)
    covers = _covers(db, deal)
    covers[0].end_date -= dt.timedelta(days=5)  # as ending early would
    db.commit()
    assert _take(officer, seen).status_code == 409
    seen = _lines(officer)
    db.get(Agreement, deal["id"]).updated_at = dt.datetime.now(dt.timezone.utc)  # the contract's next version
    db.commit()
    assert _take(officer, seen).status_code == 409
    assert _count(db, Event, Event.kind == "not_renewing") == 0 and len(_lines(officer)) == 2
    seen = _lines(officer)
    _ok(_take(officer, seen[:1]))
    # A screen that showed the contract before is told.
    assert _lines(officer)[0]["agreement_version"] == seen[0]["agreement_version"] + 1
    assert _take(officer, seen[1:]).status_code == 409
    assert _take(officer, [seen[1], seen[1]]).status_code == 422


def test_only_a_whole_earlier_action_counts_as_sent_twice(officer, db, running):  # noqa: F811
    running("A", "B", "C")
    first, second, third = _lines(officer)
    _ok(_take(officer, [first, second]))
    [third] = _lines(officer)
    _ok(_take(officer, [third]))
    for part in ([first], [first, second, third]):  # a part of one action, two actions together
        assert _why(_take(officer, part)) == "already taken off"
    _ok(_take(officer, [second, first]))


def test_a_line_of_a_joined_site_is_shown_at_the_site_that_counts(officer, db, client, products):  # noqa: F811
    old = ClientSite(client_id=client.id, name="Old branch", time_zone="Africa/Cairo")
    db.add(old)
    db.commit()
    _active(db, _product_line(db, client, products("A"), old.id), "cloud", start=START, end=TODAY)
    old.merged_into_id, old.merged_from = client.main_site, TODAY - dt.timedelta(days=1)
    old.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    [line] = _lines(officer, "cloud_free")
    assert (line["site_id"], line["original_site_id"], line["original_site_name"]) == (
        client.main_site, old.id, "Old branch")
    assert line["site_name"] != "Old branch"


# ---- Renewing --------------------------------------------------------------------------------------------------------

BOOKED: dict[str, str] = {}  # by cover, the product line the form was last filled with


def _body(browser, client, lines, **changed) -> dict:
    """What the form sends: the client and product lines as `prepare` answers them, else as they are."""
    answer = _prepare(browser, lines)
    if answer.status_code == 200:
        BOOKED.update({line["entitlement_id"]: line["client_product_id"] for line in answer.json()["lines"]})
    return {"id": _id(), "client_id": client.id, "agreed": True, "billed_to_id": None, "total": "900.00",
            "end_date": str(TODAY + dt.timedelta(days=385)), "owner_id": OTHER["public_id"],
            "follow_up_on": str(TODAY), "lines": [{"entitlement_id": line["entitlement_id"], "version": line["version"],
                                                   "agreement_version": line["agreement_version"],
                                                   "client_product_id": BOOKED.get(line["entitlement_id"], _id())}
                                                  for line in lines]
            } | changed


def _renew(browser, client, lines, **changed):  # noqa: F811
    return browser.post(URL, json=_body(browser, client, lines, billed_to_id=client.id) | changed)


def _prepare(browser, lines):
    return browser.get(URL + "/prepare", params={"entitlement_id": [line["entitlement_id"] for line in lines]})


def test_the_form_is_filled_from_the_old_contracts(officer, client, running):  # noqa: F811
    running("A", days=10), running("B", days=20)
    found = _ok(_prepare(officer, _lines(officer)))
    assert (found["client_id"], found["billed_to_id"], found["currency"], found["last_total"]) == (
        client.id, client.id, "EGP", "2000.00")
    assert found["end_date"] == str(renewals._year_from(TODAY + dt.timedelta(days=11)))
    assert [(line["starts_on"], line["amount"]) for line in found["lines"]] == [
        (str(TODAY + dt.timedelta(days=11)), "1000.00"), (str(TODAY + dt.timedelta(days=21)), "1000.00")]
    assert renewals._year_from(dt.date(2028, 2, 29)) == dt.date(2029, 2, 28)


def test_a_price_for_part_of_a_year_is_not_offered_for_a_full_year(officer, manager, client, db, contract,  # noqa: F811
                                                                   products):  # noqa: F811
    """A line added for the last days of the contract: its price was for those days only."""
    end = TODAY + dt.timedelta(days=30)
    deal = _ok(_do(manager, contract("A", start=end - dt.timedelta(days=364), end=end)))
    product_line = _product_line(db, client, products("B"))
    db.add(late := AgreementLine(agreement_id=deal["id"], client_product_id=product_line.id, amount=85,
                                 start_date=TODAY, end_date=end, added_later=True, created_by=OFFICER["public_id"]))
    db.flush()
    _active(db, product_line, "annual", start=TODAY, end=end, agreement_line_id=late.id)
    db.commit()
    found = _ok(_prepare(officer, _lines(officer)))
    assert sorted((line["amount"], line["price"], line["priced_days"]) for line in found["lines"]) == [
        ("1000.00", "1000.00", None), ("85.00", "1000.00", 31)]
    assert (found["last_total"], found["total"]) == ("1085.00", "2000.00")


def test_lines_with_different_ends_start_after_each_and_end_together(officer, manager, client, db,  # noqa: F811
                                                                    running):  # noqa: F811
    first, second = running("A", days=10), running("B", days=20)
    seen = _lines(officer)
    old = [(c.id, c.end_date, c.status) for c in _covers(db, first) + _covers(db, second)]
    new = _ok(_renew(officer, client, seen))
    assert (new["status"], new["start_date"], new["end_date"]) == (
        "agreed", str(TODAY + dt.timedelta(days=11)), str(TODAY + dt.timedelta(days=385)))
    assert sorted((c.start_date, c.status) for c in _covers(db, new)) == [
        (TODAY + dt.timedelta(days=11), "waiting"), (TODAY + dt.timedelta(days=21), "waiting")]
    assert [(c.id, c.end_date, c.status) for c in _covers(db, first) + _covers(db, second)] == old
    assert [line["renewal"]["number"] for line in _lines(officer)] == [new["number"]] * 2
    # A screen that showed the old contracts before is told.
    assert _lines(officer)[0]["agreement_version"] == seen[0]["agreement_version"] + 1
    _ok(_do(manager, new))
    assert _lines(officer) == []


def test_cover_of_a_joined_site_is_renewed_at_the_site_that_counts(officer, manager, client, db,  # noqa: F811
                                                                  running):  # noqa: F811
    old = running("A")
    right = _new_client(db, "Right Example Hosp. (made-up)")
    _ok(_move(manager, client, right, [(client.main_site, right.main_site)]))
    seen = _lines(officer)
    assert [(line["site_id"], line["original_site_id"]) for line in seen] == [(right.main_site, client.main_site)]
    assert _ok(_prepare(officer, seen))["client_id"] == right.id
    new = _ok(_renew(officer, right, seen))
    [cover] = _covers(db, new)
    line = db.get(ClientProduct, cover.client_product_id)
    assert (cover.site_id, line.site_id, line.archived_at) == (right.main_site, right.main_site, None)
    assert [each["renewal"]["number"] for each in _lines(officer)] == [new["number"]]
    assert _covers(db, old)[0].site_id == client.main_site  # the old cover stays where it was made


def test_renewed_late_the_yearly_date_does_not_move(officer, client, db, running, site_date):  # noqa: F811
    running("A", days=20)
    site_date[0] = TODAY + dt.timedelta(days=80)
    new = _ok(_renew(officer, client, _lines(officer)))
    assert new["start_date"] == str(TODAY + dt.timedelta(days=21))


def test_a_line_is_renewed_once_until_that_renewal_is_lost(officer, client, running):  # noqa: F811
    running("A")
    seen = _lines(officer)
    body = _body(officer, client, seen, agreed=False, billed_to_id=client.id)
    deal = _ok(officer.post(URL, json=body))
    assert _ok(officer.post(URL, json=body)) == deal  # the second press
    assert officer.post(URL, json=body | {"total": "1.00"}).status_code == 409
    for answer in (_renew(officer, client, seen), _prepare(officer, seen)):
        assert answer.status_code == 409
        assert (answer.json()["detail"], answer.json()["number"]) == ("already renewed", deal["number"])
    _ok(_step(officer, deal, "lost", reason="They want other terms"))
    [line] = _lines(officer)
    assert line["renewal"] is None
    _ok(_renew(officer, client, [line]))


def test_a_cancelled_renewal_frees_the_line(officer, manager, client, running):  # noqa: F811
    running("A")
    new = _ok(_renew(officer, client, _lines(officer)))
    _ok(_step(manager, new, "cancel", reason="Made by mistake"))
    assert _lines(officer)[0]["renewal"] is None


def test_two_people_renewing_at_once_make_one_renewal(app, hrflow, officer, client, db, running):  # noqa: F811
    running("A")
    seen = _lines(officer)
    other = _signed_in(app, hrflow, dict(OTHER, permissions=[READ, WRITE]))
    start, answers = threading.Barrier(2), []

    def press(browser):
        start.wait()
        answers.append(_renew(browser, client, seen).status_code)

    threads = [threading.Thread(target=press, args=(browser,)) for browser in (officer, other)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(answers) == [200, 409]
    assert _count(db, AgreementLine, AgreementLine.renews_entitlement_id.is_not(None)) == 1


def test_what_cannot_be_renewed_saves_nothing(officer, client, db, running, products):  # noqa: F811
    deal = running("A", days=20)
    seen = _lines(officer)
    before = _count(db, Agreement)
    assert _why(_renew(officer, client, seen, end_date=str(TODAY + dt.timedelta(days=20)))) == "end before start"
    line = _product_line(db, client, products("C"))
    _active(db, line, "cloud", start=START, end=TODAY)
    db.commit()
    BOOKED.update({c.id: c.client_product_id for c in db.scalars(select(Entitlement))})  # the form refuses these
    assert _why(_renew(officer, client, _lines(officer, "cloud_free"))) == "cannot be renewed"
    [cover] = _covers(db, deal)
    cover.end_date -= dt.timedelta(days=5)
    db.commit()
    assert _renew(officer, client, seen).status_code == 409
    assert _renew(officer, client, seen + seen).status_code == 422
    now = _lines(officer)
    _ok(_take(officer, now))
    db.expire_all()
    taken = now[0] | {"version": db.get(Entitlement, cover.id).version,
                      "agreement_version": db.get(Agreement, deal["id"]).version}
    assert _why(_renew(officer, client, [taken])) == "not on the list"
    assert _count(db, Agreement) == before


def test_a_renewal_deal_keeps_the_day_its_lines_start(officer, client, running):  # noqa: F811
    running("A", days=20)
    deal = _ok(_renew(officer, client, _lines(officer), agreed=False))
    terms = {"version": deal["version"], "owner_id": deal["owner_id"], "follow_up_on": deal["follow_up_on"],
             "billed_to_id": client.id, "total": "950.00", "start_date": deal["start_date"],
             "end_date": deal["end_date"],
             "lines": [{"site_id": line["site_id"], "product_id": line["product_id"]} for line in deal["lines"]]}
    url = f"/api/agreements/{deal['id']}"
    for typed in (-1, 22):  # whatever is typed: a deal of renewed lines starts with the earliest of them
        saved = _ok(officer.put(url, json=terms | {"version": terms["version"],
                                                   "start_date": str(TODAY + dt.timedelta(days=typed))}))
        assert saved["start_date"] == deal["start_date"]
        terms["version"] = saved["version"]
    assert _lines(officer)[0]["renewal"]["agreement_id"] == deal["id"]


def test_a_special_sla_policy_goes_on_to_the_renewal(officer, client, db, running):  # noqa: F811
    old = running("A", days=20)
    policy = SlaPolicy(name="Made-up fast answers", is_default=False)
    db.add(policy)
    db.commit()
    db.get(Agreement, old["id"]).sla_policy_id = policy.id
    db.commit()
    new = _ok(_renew(officer, client, _lines(officer)))
    db.expire_all()
    assert db.get(Agreement, new["id"]).sla_policy_id == policy.id


@pytest.mark.parametrize("earlier, last", [(False, True), (True, False)])
def test_new_installations_are_taken_from_the_contract_that_ends_last(officer, client, db, running,  # noqa: F811
                                                                      earlier, last):
    for old, value in ((running("A", days=10), earlier), (running("B", days=20), last)):
        db.get(Agreement, old["id"]).includes_new_installations = value
        db.commit()
    new = _ok(_renew(officer, client, _lines(officer)))
    db.expire_all()
    assert db.get(Agreement, new["id"]).includes_new_installations is last


def test_a_client_moved_after_the_form_was_filled_saves_nothing(officer, manager, client, db,  # noqa: F811
                                                                products):  # noqa: F811
    # An ended free year has no contract, and a move does not change the cover: only what the form sends can tell.
    _active(db, _product_line(db, client, products("A")), "free_first_year", start=START,
            end=TODAY - dt.timedelta(days=5))
    db.commit()
    body = _body(officer, client, _lines(officer, "free_year"),
                 billed_to_id=_new_client(db, "Payer (made-up)").id)
    right = _new_client(db, "Right Example Hosp. (made-up)")
    _ok(_move(manager, client, right, [(client.main_site, right.main_site)]))
    before = _count(db, Agreement)
    assert officer.post(URL, json=body).status_code == 409
    assert officer.post(URL, json=body | {"client_id": right.id}).status_code == 409  # the old line
    assert _count(db, Agreement) == before
    _ok(officer.post(URL, json=_body(officer, right, _lines(officer, "free_year"), billed_to_id=right.id)))


def test_a_free_year_that_ends_last_does_not_drop_the_contract_terms(officer, client, db, running,  # noqa: F811
                                                                     products):  # noqa: F811
    old = running("A", days=10)
    policy = SlaPolicy(name="Made-up priority answers", is_default=False)
    db.add(policy)
    db.commit()
    contract = db.get(Agreement, old["id"])
    contract.sla_policy_id, contract.includes_new_installations = policy.id, True
    _active(db, _product_line(db, client, products("C")), "free_first_year", start=START,
            end=TODAY + dt.timedelta(days=30))
    db.commit()
    new = _ok(_renew(officer, client, _lines(officer) + _lines(officer, "free_year")))
    db.expire_all()
    saved = db.get(Agreement, new["id"])
    assert (saved.sla_policy_id, saved.includes_new_installations) == (policy.id, True)


def test_the_default_end_is_never_before_a_line_starts(officer, client, db, running, products):  # noqa: F811
    [old] = _covers(db, running("A"))
    old.start_date = old.covered_from = TODAY - dt.timedelta(days=600)
    old.end_date = TODAY - dt.timedelta(days=350)  # a year from the day after ends in 15 days
    _active(db, _product_line(db, client, products("C")), "free_first_year", start=START,
            end=TODAY + dt.timedelta(days=30))
    db.commit()
    lines = _lines(officer) + _lines(officer, "free_year")
    assert len(lines) == 2
    found = _ok(_prepare(officer, lines))
    latest = max(line["starts_on"] for line in found["lines"])
    assert found["end_date"] == str(renewals._year_from(dt.date.fromisoformat(latest)))


def test_a_second_press_is_matched_with_what_was_first_sent(officer, client, running):  # noqa: F811
    running("A")
    body = _body(officer, client, _lines(officer), agreed=False, billed_to_id=client.id)
    deal = _ok(officer.post(URL, json=body))
    other_version = [line | {"version": 777, "agreement_version": 777} for line in body["lines"]]
    assert officer.post(URL, json=body | {"lines": other_version}).status_code == 409
    edited = _ok(officer.put(f"/api/agreements/{deal['id']}", json={
        "version": deal["version"], "owner_id": deal["owner_id"], "follow_up_on": deal["follow_up_on"],
        "billed_to_id": client.id, "total": "950.00", "start_date": deal["start_date"], "end_date": deal["end_date"],
        "lines": [{"site_id": line["site_id"], "product_id": line["product_id"]} for line in deal["lines"]]}))
    assert _ok(officer.post(URL, json=body)) == edited
    assert officer.post(URL, json=body | {"total": "950.00"}).status_code == 409


def test_a_deal_whose_renewed_cover_was_shortened_is_saved_again_before_agreeing(officer, client, db,  # noqa: F811
                                                                                 running):  # noqa: F811
    old = running("A", days=20)
    deal = _ok(_renew(officer, client, _lines(officer), agreed=False))
    [cover] = _covers(db, old)
    cover.end_date -= dt.timedelta(days=15)
    db.commit()
    assert _why(_step(officer, deal, "agree")) == "renewed cover changed"
    saved = _ok(officer.put(f"/api/agreements/{deal['id']}", json={
        "version": deal["version"], "owner_id": deal["owner_id"], "follow_up_on": deal["follow_up_on"],
        "billed_to_id": client.id, "total": "900.00", "start_date": deal["start_date"], "end_date": deal["end_date"],
        "lines": [{"site_id": line["site_id"], "product_id": line["product_id"]} for line in deal["lines"]]}))
    assert saved["start_date"] == str(TODAY + dt.timedelta(days=6))
    agreed = _ok(_step(officer, saved, "agree"))
    assert [c.start_date for c in _covers(db, agreed)] == [TODAY + dt.timedelta(days=6)]


def test_lines_sent_in_another_order_are_not_a_second_press(officer, client, running):  # noqa: F811
    running("A", days=10), running("B", days=20)
    body = _body(officer, client, _lines(officer), billed_to_id=client.id, total="900.01")
    saved = _ok(officer.post(URL, json=body))
    assert officer.post(URL, json=body | {"lines": body["lines"][::-1]}).status_code == 409
    assert _ok(officer.post(URL, json=body)) == saved


def test_a_shortened_source_may_be_saved_to_end_before_the_old_start(officer, client, db,  # noqa: F811
                                                                     running):  # noqa: F811
    old = running("A", days=20)
    deal = _ok(_renew(officer, client, _lines(officer), agreed=False))
    [cover] = _covers(db, old)
    cover.end_date -= dt.timedelta(days=15)
    db.commit()
    saved = _ok(officer.put(f"/api/agreements/{deal['id']}", json={
        "version": deal["version"], "owner_id": deal["owner_id"], "follow_up_on": deal["follow_up_on"],
        "billed_to_id": client.id, "total": "900.00", "start_date": deal["start_date"],
        "end_date": str(TODAY + dt.timedelta(days=10)),
        "lines": [{"site_id": line["site_id"], "product_id": line["product_id"]} for line in deal["lines"]]}))
    assert (saved["start_date"], saved["end_date"]) == (
        str(TODAY + dt.timedelta(days=6)), str(TODAY + dt.timedelta(days=10)))


@pytest.mark.parametrize("permissions", [[READ], [WRITE]])
def test_renewing_needs_both_rights(app, hrflow, officer, client, running, permissions):  # noqa: F811
    running("A")
    seen = _lines(officer)
    browser = _signed_in(app, hrflow, dict(OTHER, permissions=permissions))
    assert _prepare(browser, seen).status_code == 403
    assert _renew(browser, client, seen).status_code == 403
