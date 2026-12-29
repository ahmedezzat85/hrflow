"""CON-9b: saving the spreadsheet, through the API. Made-up clients and products only."""
import base64
import datetime as dt
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event as sql_event, func, select, text

from app.clients.models import Client, ClientProduct, ClientSite, ProductSetting
from app.contracts import billing, decisions, import_save
from app.contracts.models import (Agreement, AgreementLine, Entitlement, Event, ImportBatch, ImportRow as Receipt,
                                  ManagerRequest, ManagerRequestTarget)
from app.service.models import AuditLog
from tests.test_clients_products import products  # noqa: F401  (fixture)
from tests.test_clients_search import _client, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contract_import_preview import (OFFICER, _cloud, _covered, _row, _site, manager, officer, pacs,  # noqa: F401
                                                today)
from tests.test_contract_import_rows import workbook


@pytest.fixture(autouse=True)
def no_batches(owner):  # noqa: F811
    """Import batches hang on no client, so emptying the clients leaves them."""
    with owner.begin() as connection:
        connection.execute(text("TRUNCATE contracts.import_batch CASCADE"))


@pytest.fixture(autouse=True)
def cover_today(monkeypatch):
    """Cover starts on the fixed day too."""
    day = lambda _zone: dt.date(2026, 12, 28)  # noqa: E731
    for module in ("starting", "import_save"):
        monkeypatch.setattr(f"app.contracts.{module}.today_in", day)


def _file(*rows) -> str:
    return base64.b64encode(workbook(*rows)).decode()


def _checked(browser, file, choices=None) -> dict:
    answer = browser.post("/api/contracts/import/preview", json={"file": file, "choices": choices or {}})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _send(browser, file, seen, batch=None, choices=None):
    return browser.post("/api/contracts/import", json={"file": file, "seen": seen, "id": batch or str(uuid.uuid4()),
                                                        "choices": choices or {}})


def _import(browser, *rows) -> dict:
    file = _file(*rows)
    answer = _send(browser, file, _checked(browser, file)["seen"])
    assert answer.status_code == 200, answer.text
    return answer.json()


def _all(db, model, *order) -> list:
    db.expire_all()
    return list(db.scalars(select(model).order_by(*order)))


def _number(db, *models) -> list[int]:
    db.expire_all()
    return [db.scalar(select(func.count()).select_from(model)) for model in models]


SAVED = (Client, ClientSite, ClientProduct, Agreement, AgreementLine, Entitlement, ImportBatch, Receipt,
         ManagerRequest, Event)


def _paid(**changes) -> dict:
    return _row(**dict(situation="Paid outside HRFlow", reference="T-1", paid_date="2026-12-01",
                       start_date="2026-12-01", end_date="2027-11-30") | changes)


def _rows_of_every_situation() -> list[dict]:
    """One client for each, so that each result is easy to find."""
    return [
        _paid(client="Paid Hospital"),
        _row(client="Invoice Hospital", situation="Invoice is in HRFlow", reference="INV-1", amount=None,
             currency=None),
        _row(client="Part Hospital", situation="Invoiced, not fully paid", reference="INV-2", amount_paid=400),
        _row(client="Grace Hospital", situation="Expired, in grace", start_date="2025-12-01", end_date="2026-11-30",
             grace_end_date="2026-12-30", reason="Renewal agreed"),
        _row(client="Waiting Hospital"),
        _cloud(client="Cloud Hospital", start_date="2026-03-03"),
        _cloud(client="Free Hospital", situation="Free, by our decision", start_date=None, end_date="2027-06-30"),
        _cloud(client="Year Hospital", situation="Free first year", start_date="2026-03-14", reason=None),
    ]


def _by_client(db) -> dict:
    """Client name to its cover rows."""
    db.expire_all()
    found: dict = {}
    for name, cover in db.execute(select(Client.name, Entitlement)
                                  .join(ClientProduct, ClientProduct.client_id == Client.id)
                                  .join(Entitlement, Entitlement.client_product_id == ClientProduct.id)
                                  .order_by(Entitlement.start_date)):
        found.setdefault(name, []).append(cover)
    return found


def test_a_manager_imports_every_situation(db, manager, pacs):  # noqa: F811
    answer = _import(manager, *_rows_of_every_situation())
    assert answer == {"imported": 8, "covered": 5, "waiting_for_manager": 0, "not_covered_yet": 3,
                      "not_covered_clients": ["Invoice Hospital", "Part Hospital", "Waiting Hospital"],
                      "already_here": 0, "changed": 0, "contracts_created": 5, "without_contract": 3}
    cover = _by_client(db)
    paid = cover["Paid Hospital"][0]
    assert (paid.status, paid.start_kind, paid.covered_from) == ("active", "paid_outside", dt.date(2026, 12, 1))
    assert [c.status for name in ("Invoice Hospital", "Part Hospital", "Waiting Hospital")
            for c in cover[name]] == ["waiting"] * 3
    source, grace = cover["Grace Hospital"]
    assert (source.kind, source.status, grace.kind, grace.status, grace.grace_for_id) == (
        "annual", "active", "grace", "active", source.id)
    assert (grace.start_date, grace.end_date) == (dt.date(2026, 12, 1), dt.date(2026, 12, 30))
    cloud, free, year = (cover[f"{name} Hospital"][0] for name in ("Cloud", "Free", "Year"))
    assert (cloud.status, cloud.covered_from, cloud.end_date) == ("active", dt.date(2026, 3, 3), None)
    assert (free.status, free.start_date, free.end_date) == ("active", dt.date(2026, 12, 28), dt.date(2027, 6, 30))
    assert (year.status, year.end_date) == ("active", dt.date(2027, 3, 13))
    assert {line.installed_on for line in _all(db, ClientProduct)} == {None, dt.date(2026, 3, 14)}
    contracts = {db.get(Client, a.client_id).name: a for a in _all(db, Agreement)}
    assert {name: (a.status, a.pricing, a.total) for name, a in contracts.items()} == {
        "Paid Hospital": ("active", "per_line", 1000), "Invoice Hospital": ("agreed", "from_invoice", None),
        "Part Hospital": ("agreed", "per_line", 1000), "Grace Hospital": ("active", "per_line", 1000),
        "Waiting Hospital": ("agreed", "per_line", 1000)}
    receipts = {r.situation: r for r in _all(db, Receipt)}
    for situation, settlement in (("hrflow_invoice", "hrflow_unmatched"), ("part_paid", "outside"),
                                  ("paid_outside", "outside"), ("not_invoiced", None)):
        assert receipts[situation].settlement == settlement and receipts[situation].agreement_line_id
    reasons = {e.kind: e.manager_reason for e in _all(db, Event) if e.manager_reason}
    assert reasons == {"grace_given": "Renewal agreed", "cloud_set": "Seen on the list", "free_given": "Seen on the list"}
    granted = {e.kind: e.entitlement_id for e in _all(db, Event) if e.manager_reason}
    assert granted == {"grace_given": grace.id, "cloud_set": cloud.id, "free_given": free.id}
    facts = {e.kind: e.detail for e in _all(db, Event) if e.manager_reason}
    assert facts["grace_given"]["client_name"] == "Grace Hospital" and facts["grace_given"]["number"]
    assert facts["grace_given"]["until"] == facts["grace_given"]["end_date"] == "2026-12-30"
    assert facts["free_given"]["number"] is None
    for kind, named in (("grace_given", source.id), ("cloud_set", cloud.id), ("free_given", free.id)):
        line, = facts[kind]["lines"]
        assert (line["entitlement_id"], line["site_name"], line["product_name"]) == (named, "Main site", "RadView PACS")
        assert line["site_id"] and line["product_id"] and line["end_date"] == facts[kind]["end_date"]
    listed = {d.decision: d for d in decisions.month_of(db, None).rows if d.client_name == "Grace Hospital"}
    assert [(line.site_name, line.product_name) for line in listed["grace"].lines] == [("Main site", "RadView PACS")]
    for cover, why in ((source, "Renewal agreed"), (grace, "Renewal agreed"), (cloud, "Seen on the list")):
        assert db.scalars(select(AuditLog.reason).where(AuditLog.entity_id == cover.id,
                                                        AuditLog.action == "insert")).all() == [why]
    assert _number(db, ManagerRequest) == [0]


def test_an_officers_rows_for_a_manager_wait_without_cover(db, officer, pacs):  # noqa: F811
    released = _row(client="Early Hospital", release_early="Yes", reason="Work has started", start_date="2026-12-01")
    answer = _import(officer, *_rows_of_every_situation(), released)
    assert (answer["imported"], answer["waiting_for_manager"], answer["covered"]) == (9, 4, 2)
    cover = _by_client(db)
    assert [c.status for c in cover["Grace Hospital"]] == ["pending_approval"] * 2
    assert cover["Cloud Hospital"][0].status == cover["Free Hospital"][0].status == "pending_approval"
    assert cover["Early Hospital"][0].status == "waiting" and not cover["Early Hospital"][0].released_early
    requests = {r.kind: r for r in _all(db, ManagerRequest)}
    assert sorted(requests) == ["cloud", "free", "grace", "release"]
    assert requests["cloud"].agreement_id is None and requests["release"].agreement_id
    targets = _all(db, ManagerRequestTarget)
    assert sum(t.request_id == requests["grace"].id for t in targets) == 2
    assert all(t.entitlement_version == db.get(Entitlement, t.entitlement_id).version for t in targets)
    assert not [e for e in _all(db, Event) if e.manager_reason]


def test_a_manager_releases_a_row_early_with_its_reason(db, manager, pacs):  # noqa: F811
    _import(manager, _row(release_early="Yes", reason="Work has started", start_date="2026-12-01"))
    cover, = _all(db, Entitlement)
    assert (cover.status, cover.released_early, cover.covered_from) == ("active", True, dt.date(2026, 12, 28))
    released, = [e for e in _all(db, Event) if e.kind == "released"]
    assert released.manager_reason == "Work has started" and released.entitlement_id == cover.id
    assert released.detail["lines"][0]["covered_from"] == "2026-12-28"
    assert released.detail["client_name"] == "Example Hospital" and released.detail["number"]
    assert {"entitlement_id", "site_id", "site_name", "product_id", "product_name", "end_date"} <= set(
        released.detail["lines"][0])


def test_a_corrected_file_replaces_the_open_request_with_one_naming_all_its_cover(db, officer, pacs, products):  # noqa: F811
    products("RadView RIS")
    first = _row(release_early="Yes", reason="Work has started", start_date="2026-12-01")
    second = first | {"product": "RadView RIS", "reason": "Also this one"}
    _import(officer, first)
    _import(officer, first, second)
    old, new = sorted(_all(db, ManagerRequest), key=lambda r: r.status != "closed")
    assert (old.status, old.answer_reason, new.status) == ("closed", "replaced by an import", "open")
    assert new.reason == "Work has started; Also this one"
    assert sum(t.request_id == new.id for t in _all(db, ManagerRequestTarget)) == 2


def test_a_manager_can_answer_the_release_an_import_asked_for(db, app, hrflow, officer, manager, pacs):  # noqa: F811
    _import(officer, _row(release_early="Yes", reason="Work has started", start_date="2026-12-01"))
    asked, = [e for e in _all(db, Event) if e.kind == "release_asked"]
    request, = _all(db, ManagerRequest)
    assert asked.detail["request_id"] == request.id and asked.detail["lines"][0]["product_name"] == "RadView PACS"
    contract, = _all(db, Agreement)
    answerer = _signed_in(app, hrflow, dict(
        OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c905",
        permissions=["contracts.agreement.read", "contracts.cover.release"]))
    answer = answerer.post(f"/api/agreements/{contract.id}/release",
                           json={"version": contract.version, "reason": "Checked", "request_id": request.id})
    assert answer.status_code == 200, answer.text
    cover, = _all(db, Entitlement)
    assert cover.status == "active" and _all(db, ManagerRequest)[0].status == "accepted"


def test_grace_stops_where_a_saved_renewal_begins(db, manager, pacs):  # noqa: F811
    _import(manager, _paid(contract_reference="C-2", start_date="2026-12-11", end_date="2027-12-10",
                           paid_date="2026-12-11"))
    _import(manager, _row(situation="Expired, in grace", start_date="2025-12-01", end_date="2026-11-30",
                          grace_end_date="2026-12-30", reason="Renewal agreed"))
    grace, = [c for c in _all(db, Entitlement) if c.kind == "grace"]
    assert grace.capped_on == dt.date(2026, 12, 10)


def test_a_row_paid_after_its_period_keeps_line_and_receipt_but_no_cover(db, manager, pacs):  # noqa: F811
    answer = _import(manager, _paid(start_date="2025-01-01", end_date="2025-12-31", paid_date="2026-02-01"))
    assert (answer["imported"], answer["covered"], answer["not_covered_yet"]) == (1, 0, 1)
    assert _number(db, AgreementLine, Entitlement) == [1, 0]
    receipt, = _all(db, Receipt)
    assert receipt.agreement_line_id and receipt.settlement == "outside"


def test_one_contract_keeps_the_end_date_of_each_row_and_a_corrected_file_adds_to_it(db, manager, pacs, products):  # noqa: F811
    products("RadView RIS"), products("RadView Mobile")
    rows = [_paid(), _paid(product="RadView RIS", end_date="2027-06-30", amount=500)]
    _import(manager, *rows)
    contract, = _all(db, Agreement)
    assert (contract.total, contract.end_date) == (1500, dt.date(2027, 11, 30))
    assert sorted(line.end_date for line in _all(db, AgreementLine)) == [dt.date(2027, 6, 30), dt.date(2027, 11, 30)]
    before = contract.version
    answer = _import(manager, *rows, _paid(product="RadView Mobile", amount=200, end_date="2028-01-31"))
    assert (answer["imported"], answer["already_here"], answer["contracts_created"]) == (1, 2, 0)
    contract, = _all(db, Agreement)
    assert (contract.total, contract.end_date) == (1700, dt.date(2028, 1, 31)) and contract.version > before
    assert _number(db, Client, ClientSite, AgreementLine) == [1, 1, 3]


def test_no_row_joins_a_reopened_deal_and_an_ended_cover_cannot_be_released(db, manager, pacs, products):  # noqa: F811
    products("RadView RIS")
    _import(manager, _row())
    contract, = _all(db, Agreement)
    contract.status, contract.owner_id, contract.follow_up_on = "proposed", "u-1001", dt.date(2027, 1, 10)
    db.commit()
    problems = _checked(manager, _file(_row(product="RadView RIS")))["rows"][0]["problems"]
    assert problems[0]["message"].endswith("is a proposed deal again. Agree it first")
    old = _row(contract_reference="C-9", start_date="2025-01-01", end_date="2025-12-31", release_early="Yes",
               reason="Late", site="East wing")
    problems = _checked(manager, _file(old))["rows"][0]["problems"]
    assert [p["message"] for p in problems] == ["Ended before today, so it cannot be released"]


def test_the_same_file_again_creates_nothing(db, officer, pacs):  # noqa: F811
    rows = _rows_of_every_situation() + [_row(client="Buyer Hospital", bought_through="Delta Medical Supplies")]
    _import(officer, *rows)
    before = _number(db, *SAVED)
    checked = _checked(officer, _file(*rows))
    assert checked["counts"] == {"already_here": 9} and not checked["choices"]
    answer = _import(officer, *rows)
    assert (answer["imported"], answer["already_here"]) == (0, 9)
    after = _number(db, *SAVED)
    # only a batch, its receipts and the record of the request are added
    assert after[:6] + after[8:] == before[:6] + [before[8], before[9] + 1]


def test_a_distributor_is_added_once_and_pays(db, manager, pacs):  # noqa: F811
    _import(manager, _row(bought_through="Delta Medical Supplies"))
    clients = {c.name: c for c in _all(db, Client)}
    distributor = clients["Delta Medical Supplies"]
    assert distributor.added_as_distributor and not clients["Example Hospital"].added_as_distributor
    line, = _all(db, ClientProduct)
    assert (line.bought, line.distributor_id) == ("distributor", distributor.id)
    assert _all(db, Agreement)[0].billed_to_id == distributor.id
    assert {s.client_id: s.name for s in _all(db, ClientSite)}[distributor.id] == "Main site"


@pytest.mark.parametrize("bought, after", [("not_set", "distributor"), ("direct", "direct")])
def test_only_a_way_of_buying_not_set_is_filled_in(db, manager, pacs, bought, after):  # noqa: F811
    client = _client(db, "Example Hospital")
    site = _site(db, client)
    db.add(ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=site.id, product_id=pacs, bought=bought))
    db.commit()
    _import(manager, _row(bought_through="Delta Medical Supplies"))
    line, = _all(db, ClientProduct)
    assert line.bought == after


def test_a_file_with_an_error_or_an_open_choice_saves_nothing(db, manager, pacs):  # noqa: F811
    file = _file(_row(), _row(site="East wing", product="Unknown"))
    assert _send(manager, file, _checked(manager, file)["seen"]).status_code == 422
    for _ in range(2):
        _client(db, "Twice Hospital")
    file = _file(_row(client="Twice Hospital"))
    assert _send(manager, file, _checked(manager, file)["seen"]).status_code == 422
    assert _number(db, Agreement, ImportBatch, Receipt) == [0, 0, 0]


def test_what_changed_since_the_check_must_be_checked_again(db, app, hrflow, manager, pacs):  # noqa: F811
    file = _file(_row())
    seen = _checked(manager, file)["seen"]
    _covered(db, pacs)  # someone else saves the client and its cover
    assert _send(manager, file, seen).status_code == 409
    assert _number(db, Client, Agreement, ImportBatch) == [1, 0, 0]


def test_a_second_press_answers_what_the_first_saved(db, manager, officer, pacs):  # noqa: F811
    file, batch = _file(_row()), str(uuid.uuid4())
    seen = _checked(manager, file)["seen"]
    first, second = _send(manager, file, seen, batch), _send(manager, file, seen, batch)
    assert first.status_code == 200 and second.json() == first.json()
    assert _send(officer, file, seen, batch).status_code == 409  # another person's batch
    assert _number(db, Agreement, ImportBatch) == [1, 1]


def test_two_people_importing_at_once_create_it_once(db, officer, manager, pacs, monkeypatch):  # noqa: F811
    file = _file(_row())
    seen = [_checked(browser, file)["seen"] for browser in (officer, manager)]
    save = import_save._save

    def slow(*args):
        time.sleep(0.5)  # the other import arrives while this one is not committed yet
        return save(*args)

    monkeypatch.setattr(import_save, "_save", slow)
    with ThreadPoolExecutor(2) as both:
        answers = list(both.map(lambda pair: _send(pair[0], file, pair[1]), zip((officer, manager), seen)))
    assert sorted(a.status_code for a in answers) == [200, 409]
    assert _number(db, Client, Agreement, AgreementLine, ImportBatch) == [1, 1, 1, 1]


def test_a_failure_on_the_last_row_leaves_nothing(db, manager, pacs, monkeypatch):  # noqa: F811
    receipt = import_save._receipt

    def fails_at_the_end(session, batch, item):
        if item.row.client == "Year Hospital":
            raise RuntimeError("made to fail")
        receipt(session, batch, item)

    monkeypatch.setattr(import_save, "_receipt", fails_at_the_end)
    with pytest.raises(RuntimeError):
        _import(manager, *_rows_of_every_situation())
    assert _number(db, *SAVED) == [0] * len(SAVED)


@pytest.mark.parametrize("changed", [
    {"start_date": "2027-02-01"}, {"contract_reference": "C-2"}, {"client": "Other Hospital"},
    {"site": "East wing"}, {"bought_through": "Another Supplies"}])
def test_the_check_of_one_file_does_not_let_another_be_saved(db, manager, pacs, changed):  # noqa: F811
    seen = _checked(manager, _file(_row(bought_through="Delta Medical Supplies")))["seen"]
    other = _file(_row(**{"bought_through": "Delta Medical Supplies"} | changed))
    assert _send(manager, other, seen).status_code == 409
    assert _number(db, Client, Agreement, ImportBatch) == [0, 0, 0]


def test_a_changed_way_of_buying_on_the_client_must_be_checked_again(db, manager, pacs):  # noqa: F811
    client = _client(db, "Example Hospital")
    site = _site(db, client)
    line = ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=site.id, product_id=pacs, bought="not_set")
    db.add(line)
    db.commit()
    file = _file(_row())
    seen = _checked(manager, file)["seen"]
    line.bought = "direct"  # no warning either way, but not what was checked
    db.commit()
    assert _send(manager, file, seen).status_code == 409


def test_a_replaced_request_keeps_what_it_asked_about(db, officer, pacs, products):  # noqa: F811
    products("RadView RIS")
    first = _row(release_early="Yes", reason="Work has started", start_date="2026-12-01")
    _import(officer, first)
    asked, = _all(db, ManagerRequestTarget)
    cover = db.get(Entitlement, asked.entitlement_id)
    both = _file(first, first | {"product": "RadView RIS"})
    seen = _checked(officer, both)["seen"]
    cover.end_date = dt.date(2027, 6, 30)  # shortened after it was asked about
    db.commit()
    assert _send(officer, both, seen).status_code == 409
    assert _send(officer, both, _checked(officer, both)["seen"]).status_code == 200
    new, = [r for r in _all(db, ManagerRequest) if r.status == "open"]
    kept, = [t for t in _all(db, ManagerRequestTarget) if t.request_id == new.id and t.entitlement_id == cover.id]
    assert (kept.entitlement_version, kept.proposed_end) == (asked.entitlement_version, dt.date(2027, 12, 31))
    assert db.get(Entitlement, cover.id).version > kept.entitlement_version


def test_a_press_is_repeated_only_as_it_was_and_answers_as_it_did(db, manager, pacs):  # noqa: F811
    _client(db, "Example Hospitals")
    file, batch = _file(_row()), str(uuid.uuid4())
    checked = _checked(manager, file)
    choice, = checked["choices"]
    first = _send(manager, file, checked["seen"], batch)
    assert first.status_code == 200 and first.json()["covered"] == 0
    other = _send(manager, file, checked["seen"], batch, choices={choice["key"]: "new"})
    assert other.status_code == 409
    cover, = _all(db, Entitlement)
    cover.status, cover.covered_from, cover.start_kind = "active", dt.date(2027, 1, 1), "payment"  # paid since
    cover.start_date = cover.covered_from = dt.date(2026, 12, 1)
    db.commit()
    assert _send(manager, file, checked["seen"], batch).json() == first.json()


def test_cover_that_begins_later_is_not_counted_as_covered(db, manager, pacs):  # noqa: F811
    answer = _import(manager, _paid(start_date="2027-03-01", end_date="2028-02-28"),
                     _cloud(client="Cloud Hospital", start_date="2027-01-01"))
    assert (answer["covered"], answer["not_covered_yet"]) == (0, 2)


@pytest.mark.parametrize("cloud_first", [True, False])
def test_grace_stops_where_cloud_cover_of_the_same_file_begins(db, manager, pacs, cloud_first):  # noqa: F811
    grace = _row(situation="Expired, in grace", start_date="2025-12-01", end_date="2026-11-30",
                 grace_end_date="2026-12-30", reason="Renewal agreed")
    cloud = _cloud(start_date="2026-12-11")
    _import(manager, *([cloud, grace] if cloud_first else [grace, cloud]))
    saved, = [c for c in _all(db, Entitlement) if c.kind == "grace"]
    assert saved.capped_on == dt.date(2026, 12, 10)


def test_the_amounts_of_one_contract_must_fit_together(db, manager, pacs, products):  # noqa: F811
    products("RadView RIS")
    huge = [_row(amount=600_000_000_000), _row(product="RadView RIS", amount=600_000_000_000)]
    file = _file(*huge)
    checked = _checked(manager, file)
    assert checked["counts"] == {"error": 2}
    assert "too large" in checked["rows"][0]["problems"][0]["message"]
    assert _send(manager, file, checked["seen"]).status_code == 422
    _import(manager, huge[0])
    with_saved = _file(*huge)
    assert _checked(manager, with_saved)["counts"] == {"already_here": 1, "error": 1}
    assert _send(manager, with_saved, _checked(manager, with_saved)["seen"]).status_code == 422
    assert _number(db, ImportBatch) == [1]


@pytest.mark.parametrize("end, grace_end", [("2026-12-31", "2027-01-20"), ("2026-12-28", "2027-01-20"),
                                            ("2026-11-30", "2026-12-30")])
def test_a_grace_row_counts_once_while_its_old_period_or_grace_covers_today(db, manager, pacs, end,  # noqa: F811
                                                                            grace_end):
    answer = _import(manager, _row(situation="Expired, in grace", start_date="2026-01-01", end_date=end,
                                   grace_end_date=grace_end, reason="Renewal agreed"))
    assert (answer["imported"], answer["covered"], answer["not_covered_yet"]) == (1, 1, 0)


def test_2000_rows_are_saved_in_under_a_minute(db, manager, pacs):  # noqa: F811
    rows = [_paid(client=f"Hospital {n // 4}", site=f"Site {n}", contract_reference=f"C-{n // 4}")
            for n in range(2000)]
    file = _file(*rows)
    seen = _checked(manager, file)["seen"]
    started = time.monotonic()
    answer = _send(manager, file, seen)
    print(f"2000 rows saved in {time.monotonic() - started:.1f}s")
    assert answer.status_code == 200 and answer.json()["covered"] == 2000
    assert time.monotonic() - started < 60


def test_adding_to_the_client_records_needs_the_right_to_edit_clients(db, app, hrflow, manager, pacs):  # noqa: F811
    agreements_only = _signed_in(app, hrflow, dict(
        OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c904", permissions=["contracts.agreement.write"]))
    file = _file(_row())
    refused = _send(agreements_only, file, _checked(agreements_only, file)["seen"])
    assert refused.status_code == 403 and "may not do" in refused.json()["detail"]
    assert not _number(db, Client, Agreement, ImportBatch, Receipt)[0]
    assert set(_number(db, Client, Agreement, ImportBatch, Receipt)) == {0}
    _import(manager, _row())
    # The client, site and product are there now: a further contract needs only the right to record agreements.
    later = _row(contract_reference="C-2", start_date="2028-01-01", end_date="2028-12-31")
    assert _import(agreements_only, later)["contracts_created"] == 1

@pytest.mark.parametrize("renamed", ["client", "site"])
def test_a_rename_of_where_the_rows_go_asks_to_check_again(db, manager, pacs, renamed):  # noqa: F811
    _import(manager, _row())
    file = _file(_row(client="EXAMPLE HOSPITAL", site="main site", contract_reference="C-2", start_date="2028-01-01",
                      end_date="2028-12-31"))
    seen = _checked(manager, file)["seen"]
    record = db.scalar(select(Client if renamed == "client" else ClientSite))
    record.name = record.name.lower()  # still the same name to the matching
    db.commit()
    before = _number(db, *SAVED)
    assert _send(manager, file, seen).status_code == 409
    assert _number(db, *SAVED) == before
    assert _send(manager, file, _checked(manager, file)["seen"]).status_code == 200


def test_without_the_right_to_see_clients_the_result_names_them_as_the_file_does(db, app, hrflow,  # noqa: F811
                                                                                manager, pacs):
    _import(manager, _row())
    agreements_only = _signed_in(app, hrflow, dict(
        OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c907", permissions=["contracts.agreement.write"]))
    later = _row(client="EXAMPLE HOSPITAL", contract_reference="C-2", start_date="2028-01-01", end_date="2028-12-31")
    assert _import(agreements_only, later)["not_covered_clients"] == ["EXAMPLE HOSPITAL"]


@pytest.mark.parametrize("renamed", [False, True])
def test_a_first_answer_given_again_after_the_right_is_gone_names_no_saved_client(db, app, hrflow,  # noqa: F811
                                                                                 manager, pacs, renamed):  # noqa: F811
    _import(manager, _row())
    file = _file(_row(client="EXAMPLE HOSPITAL", contract_reference="C-2", start_date="2028-01-01",
                      end_date="2028-12-31"))
    person = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c909")
    batch = str(uuid.uuid4())
    reader = _signed_in(app, hrflow, person)
    seen = _checked(reader, file)["seen"]
    first = _send(reader, file, seen, batch).json()
    assert first["not_covered_clients"] == ["Example Hospital"]
    if renamed:
        db.scalar(select(Client)).name = "Example Hospital East"
        db.commit()
    without = _signed_in(app, hrflow, person | {"permissions": ["contracts.agreement.write"]})
    again = _send(without, file, seen, batch)
    assert again.status_code == 200, again.text
    assert again.json() == first | {"not_covered_clients": ["EXAMPLE HOSPITAL"]}


@pytest.mark.parametrize("kept_rows", [True, False])
def test_a_repeated_answer_without_the_right_names_only_the_clients_without_cover(db, app, hrflow,  # noqa: F811
                                                                                 manager, pacs,  # noqa: F811
                                                                                 kept_rows, monkeypatch):
    _import(manager, _row())
    file = _file(_row(client="EXAMPLE HOSPITAL", contract_reference="C-2", start_date="2028-01-01",
                      end_date="2028-12-31"),
                 _paid(client="Delta Clinic", contract_reference="C-3"))
    person = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c90a")
    batch = str(uuid.uuid4())
    reader = _signed_in(app, hrflow, person)
    seen = _checked(reader, file)["seen"]
    if not kept_rows:  # an answer kept before the rows were
        record = import_save.events.record
        monkeypatch.setattr(import_save.events, "record", lambda db, kind, **more: record(db, kind, **more | {
            "detail": {key: value for key, value in more["detail"].items() if key != "uncovered_rows"}}
            if kind == "imported" and "batch" in more.get("detail", {}) else more))
    first = _send(reader, file, seen, batch).json()
    assert (first["covered"], first["not_covered_clients"]) == (1, ["Example Hospital"])
    db.scalar(select(Client).where(Client.name == "Example Hospital")).name = "Example Hospital East"
    db.commit()
    without = _signed_in(app, hrflow, person | {"permissions": ["contracts.agreement.write"]})
    again = _send(without, file, seen, batch)
    assert again.status_code == 200, again.text
    assert again.json() == first | {"not_covered_clients": ["EXAMPLE HOSPITAL"] if kept_rows else []}


# Note for CON-13: an import records what is already sold, so it must not make "to confirm" cloud cover. Once
# `product_lines.add_line` takes `sold`, `clients.import_save.add_product` passes sold=True, and a test here checks
# that an imported subscription product gets only the cover its row says.


@pytest.mark.parametrize("modules", [("starting", "import_save"), ("import_save",)],
                         ids=["before the cover starts", "after the cover has started"])
@pytest.mark.parametrize("row", [
    dict(release_early="Yes", reason="Asked to start", start_date="2026-12-01", end_date="2026-12-28"),
    dict(situation="Free, by our decision", start_date=None, end_date="2027-06-30", reference=None, amount=None,
         currency=None, reason="Seen on the list"),
], ids=["released on its last day", "free with no start date"])
def test_midnight_passing_while_saving_saves_nothing(db, manager, pacs, monkeypatch, row, modules):  # noqa: F811
    file = _file(_row(**row))
    checked = _checked(manager, file)
    assert checked["rows"][0]["status"] == "ready", checked
    before = _number(db, *SAVED)
    for module in modules:  # the preview under the lock still sees the 28th
        monkeypatch.setattr(f"app.contracts.{module}.today_in", lambda _zone: dt.date(2026, 12, 29))
    answer = _send(manager, file, checked["seen"])
    assert answer.status_code == 409, answer.text
    assert _number(db, *SAVED) == before


@pytest.mark.parametrize("kind", ["released", "imported"])
def test_midnight_passing_as_an_event_is_written_saves_nothing(db, manager, pacs, monkeypatch, kind):  # noqa: F811
    file = _file(_row(release_early="Yes", reason="Asked to start", start_date="2026-12-01", end_date="2026-12-28"))
    seen = _checked(manager, file)["seen"]
    before = _number(db, *SAVED)
    passed = []

    def midnight(_mapper, _connection, written):
        if written.kind == kind:
            passed.append(kind)
            for module in ("starting", "import_save"):
                monkeypatch.setattr(f"app.contracts.{module}.today_in", lambda _zone: dt.date(2026, 12, 29))

    sql_event.listen(Event, "before_insert", midnight)
    try:
        answer = _send(manager, file, seen)
    finally:
        sql_event.remove(Event, "before_insert", midnight)
    assert passed and answer.status_code == 409, answer.text
    assert _number(db, *SAVED) == before


def test_an_imported_subscription_product_is_not_asked_to_be_confirmed(db, manager, pacs):  # noqa: F811
    db.get(ProductSetting, pacs).included_in_subscription = True
    db.commit()
    _import(manager, _cloud(client="Cloud Hospital", start_date="2026-03-03"), _row(client="Waiting Hospital"))
    cover = _by_client(db)
    assert {name: [(c.kind, c.status) for c in rows] for name, rows in cover.items()} == {
        "Cloud Hospital": [("cloud", "active")], "Waiting Hospital": [("annual", "waiting")]}


@pytest.mark.parametrize("later", ["Paid outside HRFlow", "Invoiced, not fully paid", "Invoice is in HRFlow"])
def test_a_row_imported_again_as_invoiced_is_no_longer_asked_for(db, manager, pacs, later):  # noqa: F811
    _import(manager, _row())
    agreement, = _all(db, Agreement)
    assert billing.due(db, agreement.id).lines
    changes = dict(situation=later, reference="INV-9")
    if later == "Paid outside HRFlow":
        changes["paid_date"] = "2026-12-01"
    elif later == "Invoiced, not fully paid":
        changes["amount_paid"] = 400
    else:
        changes |= {"amount": None, "currency": None}
    db.rollback()
    assert _import(manager, _row(**changes))["changed"] == 1
    db.rollback()
    assert billing.due(db, agreement.id).lines == [] and billing.listed(db).rows == []
