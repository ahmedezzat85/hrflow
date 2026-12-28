"""CON-1b: saving a deal, changing it and moving it along. Made-up clients, people, products and amounts only."""
import datetime as dt
import threading
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.clients.models import ClientProduct, ClientSite
from app.contracts import changes, deals
from app.contracts.models import (Agreement, AgreementLine, Entitlement, Event, ImportBatch, ImportRow,
                                  ManagerRequest)
from app.service import audit
from tests.test_clients_editing import editor  # noqa: F401
from tests.test_clients_page import staff  # noqa: F401  (fixture: OTHER is in the staff copy)
from tests.test_clients_products import _add, _lines, _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import OTHER, READER, _browser, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import _cover

READ, WRITE = "contracts.agreement.read", "contracts.agreement.write"
OFFICER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1b1",
               permissions=[READ, WRITE, "contracts.client.write"])
LOOKER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c1b2", permissions=[READ])
OWNER = OTHER["public_id"]
START, END = dt.date(2027, 1, 1), dt.date(2027, 12, 31)


def _id() -> str:
    return str(uuid.uuid4())


@pytest.fixture()
def officer(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, OFFICER)


def _lines_typed(client, *product_ids, **amounts) -> list[dict]:
    return [{"site_id": client.main_site, "product_id": p} | amounts for p in product_ids]


def _terms(client, *product_ids, **changed) -> dict:
    return {"owner_id": OWNER, "follow_up_on": "2027-01-10", "billed_to_id": client.id, "currency": "EGP",
            "pricing": "total", "total": "1000.00", "start_date": str(START), "end_date": str(END),
            "lines": _lines_typed(client, *product_ids)} | changed


def _new(browser, client, *product_ids, **changed):
    return browser.post("/api/agreements", json={"id": _id(), "client_id": client.id} |
                        _terms(client, *product_ids) | changed)


def _ok(response) -> dict:
    assert response.status_code == 200, response.text
    return response.json()


def _why(response) -> str:
    assert response.status_code == 422, response.text
    return response.json()["detail"]


def _step(browser, deal, step, **body):
    return browser.post(f"/api/agreements/{deal['id']}/{step}", json={"version": deal["version"]} | body)


def _put(browser, deal, client, *product_ids, **changed):
    return browser.put(f"/api/agreements/{deal['id']}",
                       json=_terms(client, *product_ids, version=deal["version"]) | changed)


def _count(db, model, *where) -> int:  # noqa: F811
    db.rollback()  # reads what the requests saved
    return db.scalar(select(func.count()).select_from(model).where(*where))


def _cover_rows(db, deal) -> list[Entitlement]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(Entitlement).join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
                           .where(AgreementLine.agreement_id == deal["id"])
                           .order_by(Entitlement.created_at, Entitlement.id)))


def _events(db, deal) -> list[str]:  # noqa: F811
    db.rollback()
    return list(db.scalars(select(Event.kind).where(Event.agreement_id == deal["id"]).order_by(Event.at, Event.id)))


def _join(db, site_id, into_id, on):  # noqa: F811
    """What moving a duplicate client does to a site it joins into another (CON-12)."""
    db.rollback()
    site = db.get(ClientSite, site_id)
    site.merged_into_id, site.merged_from = into_id, on
    site.archived_at = dt.datetime.now(dt.timezone.utc)
    for line in db.scalars(select(ClientProduct).where(ClientProduct.site_id == site_id)):
        line.archived_at = site.archived_at
    db.commit()


def _second_site(db, client, name="Made-up wing") -> str:  # noqa: F811
    site = ClientSite(id=_id(), client_id=client.id, name=name)
    db.add(site)
    db.commit()
    return site.id


# ---- Saving a deal ---------------------------------------------------------------------------------------------------

def test_a_client_an_owner_and_a_follow_up_date_are_enough(db, officer, client):  # noqa: F811
    deal = _ok(officer.post("/api/agreements", json={"id": _id(), "client_id": client.id, "owner_id": OWNER,
                                                     "follow_up_on": "2027-01-10"}))
    assert (deal["status"], deal["currency"], deal["total"], deal["lines"]) == ("proposed", "EGP", None, [])
    assert deal["number"].startswith("AGR-")
    assert officer.get(f"/api/agreements/{deal['id']}").json() == deal
    assert _events(db, deal) == ["deal_saved"]
    for missing in ("owner_id", "follow_up_on"):
        assert _why(_new(officer, client, **{missing: None})) == "owner and follow-up are needed"
    assert _why(_new(officer, client, owner_id=_id())) == "owner cannot be chosen"


def test_a_second_press_saves_once_and_another_text_is_told(db, officer, client, products):  # noqa: F811
    product, agreement_id = products(), _id()
    body = {"id": agreement_id, "client_id": client.id} | _terms(client, product)
    first = _ok(officer.post("/api/agreements", json=body))
    assert _ok(officer.post("/api/agreements", json=body)) == first
    assert officer.post("/api/agreements", json=body | {"total": "5.00"}).status_code == 409
    assert _count(db, Agreement) == 1 and _events(db, first) == ["deal_saved"]


def test_one_total_is_split_and_line_prices_are_added(db, officer, client, products):  # noqa: F811
    a, b, c = products("A"), products("B"), products("C")
    deal = _ok(_new(officer, client, a, b, c, total="100.00"))
    assert sorted(line["amount"] for line in deal["lines"]) == ["33.33", "33.33", "33.34"]
    priced = [{"site_id": client.main_site, "product_id": p, "amount": v} for p, v in ((a, "10.10"), (b, "0.20"))]
    deal = _ok(_new(officer, client, pricing="per_line", total=None, lines=priced, currency="USD"))
    assert (deal["total"], deal["currency"]) == ("10.30", "USD")
    priced[1] = priced[1] | {"amount": None}
    assert _ok(_new(officer, client, pricing="per_line", total=None, lines=priced))["total"] is None


@pytest.mark.parametrize("changed, why", [
    ({"currency": "EUR"}, "unknown currency"),
    ({"end_date": "2026-12-31"}, "end before start"),
    ({"total": None, "lines": "priced"}, "split without a total"),
    ({"pricing": "per_line"}, "total not with line prices"),
    ({"total": "1.00", "lines": "priced"}, "amounts do not fit"),
    ({"lines": "twice"}, "product twice"),
])
def test_what_cannot_be_saved(db, officer, client, products, changed, why):  # noqa: F811
    product = products()
    if changed.get("lines"):
        amounts = {"priced": [{"amount": "10.00"}], "twice": [{}, {}]}[changed["lines"]]
        changed = changed | {"lines": [_lines_typed(client, product, **a)[0] for a in amounts]}
    assert _why(_new(officer, client, product, **changed)) == why
    assert _count(db, Agreement) == 0 and _count(db, ClientProduct) == 0


@pytest.mark.parametrize("amount", [1000, 10.5, "-1", "1.005", "1e3"])
def test_money_is_text_with_at_most_two_decimals(officer, client, amount):
    assert _new(officer, client, total=amount).status_code == 422


def test_a_product_the_client_did_not_have_is_added_with_the_deal(db, officer, editor, client, products):  # noqa: F811
    had, new = products("Had"), products("New")
    _ok(_add(editor, client, had))
    deal = _ok(_new(officer, client, had, new))
    assert sorted(line["product_id"] for line in _lines(editor, client)) == sorted([had, new])
    assert len(deal["lines"]) == 2
    added = next(line for line in _lines(editor, client) if line["product_id"] == new)
    assert (added["bought"], added["installed_on"]) == ("not_set", None)


def test_a_save_that_fails_halfway_leaves_nothing(db, officer, client, products):  # noqa: F811
    fine, unsupported = products("Fine"), products("Old", supported=False)
    assert _why(_new(officer, client, fine, unsupported)) == "product cannot be chosen"
    assert _count(db, Agreement) == _count(db, ClientProduct) == _count(db, Event) == 0


def test_a_payer_who_cannot_be_billed(officer, editor, client, seller):
    assert _why(_new(officer, client, billed_to_id=_id())) == "payer cannot be chosen"
    _ok(editor.post(f"/api/clients/{seller.id}/archive", json={"version": 1}))
    assert _why(_new(officer, client, billed_to_id=seller.id)) == "payer cannot be chosen"
    assert officer.post("/api/agreements", json={"id": _id(), "client_id": _id()} | _terms(client)).status_code == 404


# ---- Changing and moving along ---------------------------------------------------------------------------------------

def test_a_proposed_deal_can_be_changed_and_a_dropped_line_is_kept(db, officer, client, products):  # noqa: F811
    a, b = products("A"), products("B")
    deal = _ok(_new(officer, client, a))
    deal = _ok(_put(officer, deal, client, b, total="50.00"))
    assert [(line["product_id"], line["amount"]) for line in deal["lines"]] == [(b, "50.00")]
    assert _count(db, AgreementLine, AgreementLine.state == "removed") == 1
    deal = _ok(_put(officer, deal, client, a, b))
    assert len(deal["lines"]) == 2


def test_agreed_holds_one_waiting_cover_per_line(db, officer, client, products):  # noqa: F811
    deal = _ok(_new(officer, client, products("A"), products("B")))
    agreed = _ok(_step(officer, deal, "agree"))
    assert agreed["status"] == "agreed" and agreed["version"] > deal["version"]
    assert [(c.kind, c.status, c.start_date, c.end_date, c.covered_from) for c in _cover_rows(db, deal)] \
        == [("annual", "waiting", START, END, None)] * 2
    assert _events(db, deal) == ["deal_saved", "agreed"]


def test_save_as_agreed_asks_for_no_follow_up(db, officer, client, products):  # noqa: F811
    product = products()
    deal = _ok(_new(officer, client, product, agreed=True, owner_id=None, follow_up_on=None))
    assert deal["status"] == "agreed" and len(_cover_rows(db, deal)) == 1 and _events(db, deal) == ["agreed"]


def test_what_is_missing_for_agreed_is_named(db, officer, client):  # noqa: F811
    deal = _ok(_new(officer, client, billed_to_id=None, total=None, start_date=None, end_date=None))
    r = _step(officer, deal, "agree")
    assert _why(r) == "not ready to agree" and r.json()["missing"] == ["products", "price", "dates", "billed_to"]
    assert officer.get(f"/api/agreements/{deal['id']}").json() == deal
    r = _new(officer, client, agreed=True)
    assert r.json()["missing"] == ["products"] and _count(db, Agreement) == 1


def test_a_price_of_zero_is_not_a_price(officer, client, products):
    r = _new(officer, client, products(), agreed=True, total="0")
    assert r.json()["missing"] == ["price"]


def test_overlapping_cover_is_refused_and_names_the_other_contract(db, officer, client, products):  # noqa: F811
    taken, free = products("Taken"), products("Free")
    first = _ok(_new(officer, client, taken, agreed=True))
    second = _ok(_new(officer, client, taken, free, start_date=str(END), end_date="2028-06-30"))
    r = _step(officer, second, "agree")
    assert _why(r) == "already covered"
    assert r.json()["clashes"] == [{"site_id": client.main_site, "product_id": taken, "kind": "annual",
                                    "agreement_id": first["id"], "number": first["number"],
                                    "start_date": str(START), "end_date": str(END)}]
    assert _count(db, Entitlement) == 1, "nothing was changed, also not for the free line"
    next_year = _ok(_put(officer, second, client, taken, free, start_date="2028-01-01", end_date="2028-12-31"))
    _ok(_step(officer, next_year, "agree"))


def test_cloud_cover_stands_in_the_way_too(db, officer, editor, client, products):  # noqa: F811
    product = products()
    _ok(_add(editor, client, product))
    line = db.scalar(select(ClientProduct))
    _cover(db, line, start=START, end=None, status="to_confirm")
    db.commit()
    r = _new(officer, client, product, agreed=True)
    assert [(c["kind"], c["number"], c["end_date"]) for c in r.json()["clashes"]] == [("cloud", None, None)]


def test_back_to_proposed_frees_the_lines(db, officer, client, products):  # noqa: F811
    product = products()
    deal = _ok(_new(officer, client, product, agreed=True))
    db.add(ManagerRequest(kind="release", agreement_id=deal["id"], asked_by=OFFICER["public_id"],
                          reason="Made-up reason"))
    db.commit()
    agreed = officer.get(f"/api/agreements/{deal['id']}").json()
    back = _ok(_step(officer, agreed, "back-to-proposed"))
    assert back["status"] == "proposed" and len(back["lines"]) == 1
    held, = _cover_rows(db, deal)
    assert (held.status, held.cancel_kind) == ("cancelled", "deal_reopened")
    assert db.scalar(select(ManagerRequest.status)) == "closed"
    other = _ok(_new(officer, client, product, agreed=True))
    assert other["status"] == "agreed", "the line is no longer held"
    assert _why(_step(officer, back, "agree")) == "already covered"
    assert _events(db, deal) == ["agreed", "back_to_proposed"]


@pytest.mark.parametrize("started", [{"status": "active", "covered_from": START, "start_kind": "release"},
                                     {"released_early": True}])
def test_no_way_back_once_cover_has_started(db, officer, client, products, started):  # noqa: F811
    deal = _ok(_new(officer, client, products(), agreed=True))
    held, = _cover_rows(db, deal)
    with audit.reason(db, "Made-up reason"):  # an early release is a manager's decision
        for name, value in started.items():
            setattr(held, name, value)
        db.commit()
    assert _why(_step(officer, deal, "back-to-proposed")) == "cover has started"
    assert officer.get(f"/api/agreements/{deal['id']}").json() == deal


def test_a_lost_deal_needs_a_reason_and_is_final(db, officer, client, products):  # noqa: F811
    product = products()
    deal = _ok(_new(officer, client, product))
    assert _why(_step(officer, deal, "lost", reason="  ")) == "reason is needed"
    lost = _ok(_step(officer, deal, "lost", reason="Made-up reason"))
    assert (lost["status"], lost["closed_reason"], lost["lines"]) == ("lost", "Made-up reason", [])
    assert _count(db, AgreementLine, AgreementLine.state == "void") == 1
    assert len(db.scalar(select(Event.detail).where(Event.kind == "lost"))["lines"]) == 1
    for step in ("agree", "back-to-proposed"):
        assert _why(_step(officer, lost, step)) == "wrong status"
    assert _why(_step(officer, lost, "lost", reason="x")) == "wrong status"
    assert _why(_put(officer, lost, client, product)) == "wrong status"


@pytest.mark.parametrize("status, refused", [
    ("proposed", ("back-to-proposed",)),
    ("agreed", ("agree", "lost", "change", "follow-up")),
    ("active", ("agree", "lost", "back-to-proposed", "change", "follow-up")),
    ("cancelled", ("agree", "lost", "back-to-proposed", "change", "follow-up")),
])
def test_every_step_not_in_the_table_is_refused(db, officer, client, products, status, refused):  # noqa: F811
    product = products()
    deal = _ok(_new(officer, client, product, agreed=status != "proposed"))
    if status in ("active", "cancelled"):  # reached by releasing and cancelling, which come later (CON-5)
        row = db.get(Agreement, deal["id"])
        row.status = status
        if status == "cancelled":
            row.closed_at, row.closed_by, row.closed_reason = dt.datetime.now(dt.timezone.utc), OWNER, "Made up"
        db.commit()
        deal = officer.get(f"/api/agreements/{deal['id']}").json()
    calls = {"agree": lambda: _step(officer, deal, "agree"), "lost": lambda: _step(officer, deal, "lost", reason="x"),
             "back-to-proposed": lambda: _step(officer, deal, "back-to-proposed"),
             "change": lambda: _put(officer, deal, client, product),
             "follow-up": lambda: officer.put(f"/api/agreements/{deal['id']}/follow-up", json={
                 "version": deal["version"], "owner_id": OWNER, "follow_up_on": "2027-02-01"})}
    for step in refused:
        assert _why(calls[step]()) == "wrong status", step
    assert officer.get(f"/api/agreements/{deal['id']}").json() == deal


def test_owner_and_follow_up_alone(officer, client, products):
    deal = _ok(_new(officer, client, products()))
    changed = _ok(officer.put(f"/api/agreements/{deal['id']}/follow-up", json={
        "version": deal["version"], "owner_id": OWNER, "follow_up_on": "2027-02-01"}))
    assert changed["version"] > deal["version"]
    assert changed == deal | {"follow_up_on": "2027-02-01", "version": changed["version"]}


def test_the_second_of_two_saves_is_told(db, officer, client, products):  # noqa: F811
    deal = _ok(_new(officer, client, products()))
    changes.touch_agreement(db, deal["id"], deal["version"])  # someone else, for example adding cover
    db.commit()
    for r in (_step(officer, deal, "agree"), _step(officer, deal, "lost", reason="x")):
        assert r.status_code == 409 and r.json()["detail"] == "changed by someone else"
    assert officer.get(f"/api/agreements/{deal['id']}").json()["status"] == "proposed"
    assert officer.post(f"/api/agreements/{_id()}/agree", json={"version": 1}).status_code == 404


def test_two_agreements_at_the_same_moment_hold_a_line_once(db, officer, client, products, app):  # noqa: F811
    product = products()
    deals_ = [_ok(_new(officer, client, product)) for _ in range(2)]
    answers = []
    threads = [threading.Thread(target=lambda d=d: answers.append(_step(officer, d, "agree").status_code))
               for d in deals_]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(answers) == [200, 422] and _count(db, Entitlement) == 1


def test_each_call_needs_its_permission(officer, app, hrflow, client, products):  # noqa: F811
    product = products()
    deal = _ok(_new(officer, client, product))
    looker = _signed_in(app, hrflow, LOOKER)
    nobody = _signed_in(app, hrflow, READER)  # clients only
    assert _ok(looker.get(f"/api/agreements/{deal['id']}")) == deal
    assert nobody.get(f"/api/agreements/{deal['id']}").status_code == 403
    for browser in (looker, nobody):
        for r in (_new(browser, client, product), _put(browser, deal, client, product),
                  _step(browser, deal, "agree"), _step(browser, deal, "back-to-proposed"),
                  _step(browser, deal, "lost", reason="x"),
                  browser.put(f"/api/agreements/{deal['id']}/follow-up", json={
                      "version": 1, "owner_id": OWNER, "follow_up_on": "2027-02-01"})):
            assert r.status_code == 403
    assert _browser(app).get(f"/api/agreements/{deal['id']}").status_code == 401


def test_the_rules_hold_without_the_browser(db, client, staff):  # noqa: F811
    with pytest.raises(deals.UnknownAgreement):
        deals.agree(db, _id(), 1)
    agreement = deals.create(db, _id(), client.id, deals.Terms(OWNER, dt.date(2027, 1, 10), None, "EGP", "total",
                                                               Decimal("5"), None, None, ()))
    assert agreement.total == Decimal("5.00")
    db.rollback()


# ---- History, joined sites, imported contracts and who saved last ----------------------------------------------------

def test_history_keeps_the_names_and_ids_as_they_were(db, officer, client, products):  # noqa: F811
    product = products("Name Then")
    deal = _ok(_new(officer, client, product, agreed=True))
    held, = _cover_rows(db, deal)
    detail = db.scalar(select(Event.detail).where(Event.agreement_id == deal["id"]))
    assert (detail["client_name"], detail["billed_to_name"]) == ("Example Hospital", "Example Hospital")
    line, = detail["lines"]
    assert line == {"line_id": deal["lines"][0]["id"], "entitlement_id": held.id, "site_id": client.main_site,
                    "site_name": "Main site", "product_id": product, "product_name": "Name Then", "amount": "1000.00"}


@pytest.mark.parametrize("amounts", [["0", "100"], ["50", "50"]])
def test_a_retry_with_the_line_twice_is_not_a_repeat(officer, client, products, amounts):
    product, agreement_id = products(), _id()
    body = {"id": agreement_id, "client_id": client.id} | _terms(client, product, total="100")
    _ok(officer.post("/api/agreements", json=body))
    body["lines"] = [_lines_typed(client, product, amount=a)[0] for a in amounts]
    assert _why(officer.post("/api/agreements", json=body)) == "product twice"


def test_a_line_of_a_joined_site_is_checked_against_the_place_it_joined(db, officer, client, products):  # noqa: F811
    product, main, wing = products(), client.main_site, _second_site(db, client)
    old = _ok(_new(officer, client, lines=[{"site_id": wing, "product_id": product}]))
    _ok(_new(officer, client, product, agreed=True, end_date="2027-03-31"))
    _join(db, wing, main, dt.date(2027, 6, 1))
    old = _ok(officer.get(f"/api/agreements/{old['id']}"))
    r = _step(officer, old, "agree")  # both periods are before the join, where the database does not compare them
    assert _why(r) == "already covered" and r.json()["clashes"][0]["site_id"] == main
    changed = _ok(_put(officer, old, client, lines=[{"site_id": wing, "product_id": product}],
                       start_date="2027-04-01"))
    assert changed["lines"][0]["id"] == old["lines"][0]["id"], "the line and its history stay where they were"
    _ok(_step(officer, changed, "agree"))
    held = _cover_rows(db, changed)[0]
    assert (held.site_id, held.guard_site_id, held.guard_from) == (wing, main, dt.date(2027, 6, 1))
    r = _new(officer, client, product, agreed=True, start_date="2027-05-01")
    assert [c["site_id"] for c in r.json()["clashes"]] == [wing], "also seen from the site it joined"


def test_cover_that_ends_before_the_join_stays_at_its_own_site(db, officer, client, products):  # noqa: F811
    product, wing = products(), _second_site(db, client)
    deal = _ok(_new(officer, client, lines=[{"site_id": wing, "product_id": product}], end_date="2027-03-31"))
    _join(db, wing, client.main_site, dt.date(2027, 6, 1))
    _ok(_step(officer, _ok(officer.get(f"/api/agreements/{deal['id']}")), "agree"))
    held, = _cover_rows(db, deal)
    assert (held.guard_site_id, held.guard_from) == (wing, None)


def test_two_lines_of_what_became_one_site_cannot_be_agreed(db, officer, client, products):  # noqa: F811
    product, wing = products(), _second_site(db, client)
    lines = [{"site_id": site, "product_id": product} for site in (wing, client.main_site)]
    deal = _ok(_new(officer, client, lines=lines))
    _join(db, wing, client.main_site, dt.date(2027, 6, 1))
    assert _why(_step(officer, _ok(officer.get(f"/api/agreements/{deal['id']}")), "agree")) == "product twice"


def test_reopening_a_contract_without_an_owner_asks_for_one(officer, client, products):
    deal = _ok(_new(officer, client, products(), agreed=True, owner_id=None, follow_up_on=None))
    for body in ({}, {"owner_id": OWNER}, {"follow_up_on": "2027-02-01"}):
        assert _why(_step(officer, deal, "back-to-proposed", **body)) == "owner and follow-up are needed"
    back = _ok(_step(officer, deal, "back-to-proposed", owner_id=OWNER, follow_up_on="2027-02-01"))
    assert (back["status"], back["owner_id"], back["follow_up_on"]) == ("proposed", OWNER, "2027-02-01")


@pytest.mark.parametrize("settlement, paid", [("hrflow_unmatched", None), ("outside", Decimal("10"))])
def test_an_invoiced_or_part_paid_import_cannot_be_reopened(db, officer, client, products, settlement,  # noqa: F811
                                                           paid):
    deal = _ok(_new(officer, client, products(), agreed=True))
    held, = _cover_rows(db, deal)
    batch = ImportBatch(file_sha256="0" * 64, imported_by=OWNER, rows_total=1, rows_created=0, rows_skipped=0,
                        rows_waiting=1)
    db.add(batch)
    db.flush()
    db.add(ImportRow(batch_id=batch.id, row_number=1, situation="made_up", result="waiting",
                     client_product_id=held.client_product_id, site_id=held.site_id, product_id=held.product_id,
                     agreement_line_id=held.agreement_line_id, entitlement_id=held.id, source_client="Made up",
                     source_site="Made up", payload_hash="0" * 64, external_ref="MADE-UP-1", currency="EGP",
                     amount=Decimal("100"), amount_paid=paid, settlement=settlement))
    db.commit()
    assert _why(_step(officer, deal, "back-to-proposed")) == "already invoiced or paid"


def test_the_one_who_saved_last_is_named_also_for_a_line(officer, app, hrflow, client, products):  # noqa: F811
    a, b = products("A"), products("B")
    deal = _ok(_new(officer, client, a))
    other = _signed_in(app, hrflow, dict(OTHER, permissions=[READ, WRITE, "contracts.client.write"]))
    _ok(_put(other, deal, client, b))  # only the lines differ
    r = _put(officer, deal, client, a)
    assert r.status_code == 409 and r.json()["saved_by"] == "Other Example"


def test_after_two_joins_the_last_day_of_joining_counts(db, officer, client, products):  # noqa: F811
    product, wing, middle = products(), _second_site(db, client), _second_site(db, client, "Made-up annex")
    deal = _ok(_new(officer, client, lines=[{"site_id": wing, "product_id": product}]))
    _join(db, wing, middle, dt.date(2027, 3, 1))
    _join(db, middle, client.main_site, dt.date(2027, 6, 1))
    _ok(_step(officer, _ok(officer.get(f"/api/agreements/{deal['id']}")), "agree"))
    held, = _cover_rows(db, deal)
    assert (held.guard_site_id, held.guard_from) == (client.main_site, dt.date(2027, 6, 1))
