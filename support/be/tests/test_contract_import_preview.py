"""CON-9a: the preview of the import against what is saved, through the API. Made-up clients and products only."""
import base64
import datetime as dt
import time
import uuid
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import event, func, select

from app.clients import api as clients
from app.clients.models import Client, ClientProduct, ClientSite, ProductSetting
from app.contracts import import_preview
from app.contracts.free_year import free_year_end
from app.contracts.import_preview import PreviewRow, payload_hash
from app.contracts.import_rows import ImportRow
from app.contracts.import_template import MAX_ROWS
from app.contracts.models import Agreement, Entitlement, ImportBatch, ImportRow as Receipt
from app.service.models import AuditLog
from tests.test_clients_products import products  # noqa: F401  (fixture)
from tests.test_clients_search import _client, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contract_import_rows import workbook

OFFICER = dict(public_id="5f0c1d2e-0000-4000-8000-00000000c901", name="Officer Example",
               permissions=["contracts.agreement.write", "contracts.client.write", "contracts.client.read"])
MANAGER = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c902", name="Manager Example",
               permissions=OFFICER["permissions"] + ["contracts.cover.release"])
READER = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c903", permissions=["contracts.agreement.read"])


@pytest.fixture(autouse=True)
def today(monkeypatch):
    """The day of the preview, fixed so that the dates below keep their meaning."""
    def set_to(day: str) -> None:
        monkeypatch.setattr(import_preview, "_today", lambda _zone: dt.date.fromisoformat(day))

    set_to("2026-12-28")
    return set_to


@pytest.fixture()
def officer(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, OFFICER)


@pytest.fixture()
def manager(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


@pytest.fixture()
def pacs(products):  # noqa: F811
    return products("RadView PACS")


def _site(db, client, name="Main site", **kw) -> ClientSite:  # noqa: F811
    site = ClientSite(id=str(uuid.uuid4()), client_id=client.id, name=name, **kw)
    db.add(site)
    db.commit()
    return site


def _row(**changes) -> dict:
    row = dict(client="Example Hospital", site="Main site", product="RadView PACS", contract_reference="C-1",
               situation="Not invoiced yet", start_date="2027-01-01", end_date="2027-12-31", currency="EGP",
               amount=1000) | changes
    return {key: value for key, value in row.items() if value is not None}


def _cloud(**changes) -> dict:
    return _row(**dict(situation="Cloud subscription", contract_reference=None, end_date=None, currency=None,
                       amount=None, reason="Seen on the list") | changes)


def _post(browser, *rows, **body):
    file = base64.b64encode(workbook(*rows)).decode()
    return browser.post("/api/contracts/import/preview", json={"file": file} | body)


def _preview(browser, *rows, **body) -> dict:
    r = _post(browser, *rows, **body)
    assert r.status_code == 200, r.text
    return r.json()


def _messages(answer, row=0) -> list[str]:
    return [p["message"] for p in answer["rows"][row]["problems"]]


def _statuses(answer) -> list[str]:
    return [row["status"] for row in answer["rows"]]


def _line(db, product_id, name="Example Hospital"):  # noqa: F811
    client = _client(db, name)
    site = _site(db, client)
    line = ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=site.id, product_id=product_id)
    db.add(line)
    db.commit()
    return client, site, line


def _covered(db, product_id, name="Example Hospital", kind="cloud", start=dt.date(2027, 1, 1), end=None):  # noqa: F811
    client, site, line = _line(db, product_id, name)
    cover = Entitlement(client_product_id=line.id, site_id=site.id, product_id=product_id, guard_site_id=site.id,
                        kind=kind, start_date=start, end_date=end, status="waiting", created_by="u-1001")
    db.add(cover)
    db.commit()
    return client, site, line, cover


def _counts(db) -> list[int]:  # noqa: F811
    db.rollback()
    tables = (Client, ClientSite, ClientProduct, Agreement, Entitlement, ImportBatch, Receipt, AuditLog)
    return [db.scalar(select(func.count()).select_from(t)) for t in tables]


def test_a_new_client_is_previewed_and_nothing_is_written(db, officer, pacs):  # noqa: F811
    before = _counts(db)
    answer = _preview(officer, _row(), _row(site="Branch", situation="Paid outside HRFlow", reference="R-1",
                                              paid_date="2027-01-05"))
    assert _statuses(answer) == ["not_covered_yet", "ready"] and answer["choices"] == []
    assert answer["counts"] == {"not_covered_yet": 1, "ready": 1}
    assert answer["rows"][0]["amount"] == "1000.00" and answer["rows"][0]["start_date"] == "2027-01-01"
    assert [row["situation_key"] for row in answer["rows"]] == ["not_invoiced", "paid_outside"]
    assert _counts(db) == before


def test_who_may_start_cover_decides_whether_a_row_waits(db, officer, manager, pacs):  # noqa: F811
    rows = (_cloud(), _row(site="Branch", release_early="Yes", reason="Order received"),
            _row(site="Old", situation="Expired, in grace", grace_end_date="2028-01-10", reason="Signing"))
    assert _statuses(_preview(officer, *rows)) == ["waits_for_manager"] * 3
    assert _statuses(_preview(manager, *rows)) == ["ready"] * 3


def test_only_a_person_who_may_change_contracts_gets_the_template_and_the_preview(db, app, hrflow, officer):  # noqa: F811
    assert _post(_signed_in(app, hrflow, READER), _row()).status_code == 403
    assert _signed_in(app, hrflow, READER).get("/api/contracts/import/template").status_code == 403
    r = officer.get("/api/contracts/import/template")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert load_workbook(BytesIO(r.content)).sheetnames == ["Contracts", "How to fill"]


def test_a_file_that_cannot_be_used_is_said_plainly(officer):
    for file in ("not base64!", "ملف", base64.b64encode(b"Client,Site").decode()):
        r = officer.post("/api/contracts/import/preview", json={"file": file})
        assert (r.status_code, r.json()["detail"]) == (422, "This is not an Excel file (.xlsx).")


def test_unknown_and_unsupported_products(db, officer, pacs, products):  # noqa: F811
    products("RadView Viewer", supported=False)
    answer = _preview(officer, _row(product="RadView Portal"), _row(product="radview  viewer"))
    assert _messages(answer) == ["Unknown product. Products come from HRFlow"]
    assert _messages(answer, 1) == ["This product is not marked as one we support"]
    assert _statuses(answer) == ["error", "error"]


def test_a_similar_client_is_a_choice_with_the_saved_one_preselected(db, officer, pacs):  # noqa: F811
    saved = _client(db, "Cedar Gate Hospital", city="Mansoura")
    rows = (_row(client="Cedar Gate Hosp."), _row(client="Cedar Gate Hosp.", site="Branch"))
    answer = _preview(officer, *rows)
    [choice] = answer["choices"]
    assert (choice["name"], choice["rows"], choice["chosen"]) == ("Cedar Gate Hosp.", [2, 3], saved.id)
    assert choice["options"] == [{"id": saved.id, "name": "Cedar Gate Hospital", "city": "Mansoura", "code": None,
                                  "added": None, "sites": []}]
    assert _preview(officer, *rows, choices={choice["key"]: "new"})["choices"][0]["chosen"] == "new"
    for wrong in ({choice["key"]: str(uuid.uuid4())}, {"another name": "new"}):
        assert _post(officer, *rows, choices=wrong).status_code == 409


def test_two_spellings_of_one_saved_client_are_one_client(db, officer, pacs):  # noqa: F811
    _client(db, "Cedar Gate Hospital", name_ar="مستشفى بوابة الأرز")
    answer = _preview(officer, _row(client="Cedar Gate Hospital"),
                      _row(client="مستشفي بوابه الارز", site="Branch", currency="USD"))
    assert answer["choices"] == []
    assert _messages(answer, 1) == ["One contract has one currency; row 2 has EGP"]


def test_two_clients_with_one_name_need_a_person(db, officer, pacs):  # noqa: F811
    first, second = _client(db, "Example Hospital", city="A"), _client(db, "Example Hospital", city="B")
    answer = _preview(officer, _row())
    assert answer["choices"][0]["chosen"] is None and {o["id"] for o in answer["choices"][0]["options"]} == {
        first.id, second.id}
    assert _messages(answer) == ["More than one client fits the name Example Hospital. Choose one on this page"]
    assert _statuses(_preview(officer, _row(), choices={"example hospital": second.id})) == ["not_covered_yet"]


def test_saved_cover_refuses_a_second_one_and_a_free_year(db, officer, pacs):  # noqa: F811
    _covered(db, pacs)
    answer = _preview(officer, _row(), _row(situation="Free first year", contract_reference=None, currency=None,
                                              amount=None, end_date=None, start_date="2025-01-01"))
    assert _messages(answer) == ["Already covered at this site with no end date"]
    assert "gets no free year" in _messages(answer, 1)[-1]
    before = _preview(officer, _row(start_date="2026-01-01", end_date="2026-12-31"))
    assert _messages(before) == []


def test_a_moved_client_and_a_joined_site_lead_to_the_ones_that_took_them_over(db, officer, pacs):  # noqa: F811
    right = _client(db, "Right Hospital")
    main = _site(db, right)
    now = dt.datetime.now(dt.timezone.utc)
    _client(db, "Old Name Hospital", archived_at=now, moved_to_id=right.id)
    _site(db, right, "East wing", archived_at=now, merged_into_id=main.id, merged_from=dt.date(2027, 1, 1))
    answer = _preview(officer, _row(client="Old Name Hospital", site="East wing"),
                      _row(client="Right Hospital", site="Main site", contract_reference="C-2"))
    assert "overlaps row 2" in _messages(answer, 1)[0]


def test_the_rows_show_where_they_would_be_saved(db, officer, pacs):  # noqa: F811
    right = _client(db, "Right Hospital")
    main = _site(db, right)
    now = dt.datetime.now(dt.timezone.utc)
    _client(db, "Old Name Hospital", archived_at=now, moved_to_id=right.id)
    _site(db, right, "East wing", archived_at=now, merged_into_id=main.id, merged_from=dt.date(2027, 1, 1))
    answer = _preview(officer, _row(client="Old Name Hospital", site="East wing"),
                      _row(client="New Clinic", site="First floor", contract_reference="C-2"),
                      _row(client="NEW CLINIC", site="first floor", contract_reference="C-3", start_date="2029-01-01",
                           end_date="2029-12-31"))
    shown = [(r["client"], r["site"], r["file_client"], r["file_site"]) for r in answer["rows"]]
    assert shown == [("Right Hospital", "Main site", "Old Name Hospital", "East wing"),
                     ("New Clinic", "First floor", None, None),
                     ("New Clinic", "First floor", "NEW CLINIC", "first floor")]


def test_clients_of_one_name_and_city_can_be_told_apart(db, officer, pacs):  # noqa: F811
    first, second = _client(db, "Example Hospital", city="A"), _client(db, "Example Hospital", city="A")
    _site(db, first, "North wing")
    options = _preview(officer, _row())["choices"][0]["options"]
    by_id = {o["id"]: o for o in options}
    assert [(by_id[c.id]["code"], by_id[c.id]["sites"]) for c in (first, second)] == [
        (first.id[:8], ["North wing"]), (second.id[:8], [])]
    assert all(o["added"] for o in options)
    second.city = "B"
    db.commit()
    assert {(o["code"], o["added"]) for o in _preview(officer, _row())["choices"][0]["options"]} == {(None, None)}


def test_the_grace_day_and_the_free_year_end_of_the_file_are_shown(db, officer, pacs):  # noqa: F811
    grace = dict(situation="Expired, in grace", reason="Signing")
    free = dict(situation="Free first year", contract_reference=None, currency=None, amount=None,
                start_date="2027-02-01")
    rows = _preview(officer, _row(**grace, grace_end_date="2028-01-05"),
                    _row(site="B", **grace, grace_end_date="2028-01-30"),
                    _row(site="C", **free, end_date="2027-03-01"), _row(site="D", **free, end_date=None),
                    _row(site="E", **free, end_date="soon"))["rows"]
    assert [r["grace_end_date"] for r in rows[:2]] == ["2028-01-05", "2028-01-30"]
    assert [r["end_date"] for r in rows[2:]] == ["2027-03-01", "2028-01-31", None]


def test_without_the_right_to_see_clients_the_preview_keeps_to_the_file(db, app, hrflow, officer,  # noqa: F811
                                                                       pacs):
    right = _client(db, "Right Hospital")
    now = dt.datetime.now(dt.timezone.utc)
    _client(db, "Old Name Hospital", archived_at=now, moved_to_id=right.id)
    first, second = _client(db, "Twin Clinic", city="Cairo"), _client(db, "Twin Clinic", city="Giza")
    _site(db, first, "Hidden wing")
    blind = _signed_in(app, hrflow, dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c906",
                                         permissions=["contracts.agreement.write"]))
    answer = _preview(blind, _row(client="Old Name Hospital", site="East wing"), _row(client="Twin Clinic"))
    assert [(r["client"], r["site"], r["file_client"], r["file_site"]) for r in answer["rows"]] == [
        ("Old Name Hospital", "East wing", None, None), ("Twin Clinic", "Main site", None, None)]
    options = {o["id"]: o for o in answer["choices"][0]["options"]}
    assert options == {c.id: {"id": c.id, "name": "Twin Clinic", "city": None, "code": c.id[:8], "added": None,
                              "sites": []} for c in (first, second)}
    assert "Right Hospital" not in str(answer) and "Hidden wing" not in str(answer)


def test_two_ids_that_start_alike_still_get_different_codes(db, officer, pacs):  # noqa: F811
    ids = ["abcdabcd-1000-4000-8000-000000000001", "abcdabcd-2000-4000-8000-000000000002"]
    for client_id in ids:
        _client(db, "Twin Clinic", id=client_id)
    options = _preview(officer, _row(client="Twin Clinic"))["choices"][0]["options"]
    assert sorted(o["code"] for o in options) == ["abcdabcd-1", "abcdabcd-2"]


def test_archived_client_and_site_are_not_quietly_used(db, officer, pacs):  # noqa: F811
    now = dt.datetime.now(dt.timezone.utc)
    _client(db, "Gone Clinic", archived_at=now)
    client = _client(db, "Example Hospital")
    _site(db, client, "Closed", archived_at=now)
    answer = _preview(officer, _row(client="Gone Clinic"), _row(site="Closed"))
    assert _messages(answer) == ["A client with this name is archived. Restore it first"]
    assert _messages(answer, 1) == ["This site is archived. Restore it first"]


def test_a_row_imported_before_is_already_here_or_changed(db, officer, pacs):  # noqa: F811
    client, site, line, cover = _covered(db, pacs, kind="free")
    saved = ImportRow(2, situation="free", reason="Seen on the list", start_date=dt.date(2027, 1, 1))
    batch = ImportBatch(file_sha256="0" * 64, imported_by="u-1001", rows_total=1, rows_created=1, rows_skipped=0,
                        rows_waiting=0)
    db.add(batch)
    db.flush()
    db.add(Receipt(batch_id=batch.id, row_number=2, situation="free", result="created", client_product_id=line.id,
                   site_id=site.id, product_id=pacs, start_date=saved.start_date, source_client="old spelling",
                   source_site="main site", payload_hash=payload_hash(PreviewRow(
                       saved, product_id=pacs, payer_id=client.id))))
    db.commit()
    free = _cloud(situation="Free, by our decision", client="Old Spelling")
    answer = _preview(officer, free)
    assert _statuses(answer) == ["already_here"] and answer["choices"][0]["chosen"] == client.id
    changed = _preview(officer, dict(free, reason="Another reason"))
    assert _statuses(changed) == ["changed"] and "imported before" in changed["rows"][0]["notes"][0]


def test_a_reference_of_a_saved_contract_joins_it_when_currency_and_payer_agree(db, officer, pacs):  # noqa: F811
    client = _client(db, "Example Hospital")
    db.add(Agreement(number="AGR-2027-0001", client_id=client.id, billed_to_id=client.id, external_ref="C-1",
                     currency="EGP", created_by="u-1001", status="agreed", total=1000,
                     start_date=dt.date(2027, 1, 1), end_date=dt.date(2027, 12, 31)))
    db.commit()
    assert _preview(officer, _row())["rows"][0]["notes"] == ["Joins contract AGR-2027-0001"]
    answer = _preview(officer, _row(currency="USD", billed_to="Zeta Trading"))
    assert _messages(answer) == ["Contract AGR-2027-0001 is in EGP", "Contract AGR-2027-0001 has another payer"]


@pytest.mark.parametrize("start, end", [("2026-03-14", "2027-03-13"), ("2028-02-29", "2029-02-28"),
                                        ("2027-02-28", "2028-02-27"), ("2027-03-01", "2028-02-29")])
def test_the_free_first_year_lasts_one_year(start, end):
    assert free_year_end(dt.date.fromisoformat(start)) == dt.date.fromisoformat(end)


def test_a_client_cannot_buy_through_itself(db, officer, pacs):  # noqa: F811
    assert _messages(_preview(officer, _row(bought_through="Example Hospital"))) == [
        "A client cannot buy through itself"]


def test_a_payer_that_cannot_be_used_is_named_in_its_own_column(db, officer, pacs):  # noqa: F811
    _client(db, "Gone Trading", archived_at=dt.datetime.now(dt.timezone.utc))
    [problem] = _preview(officer, _row(billed_to="Gone Trading"))["rows"][0]["problems"]
    assert problem["column"] == "Billed to"


def test_a_full_file_is_checked_quickly(db, officer, pacs):  # noqa: F811
    _covered(db, pacs)
    rows = [_row(client=f"Made-up Client {n:04}", contract_reference=f"R-{n}") for n in range(MAX_ROWS)]
    started = time.monotonic()
    assert _preview(officer, *rows)["counts"]
    assert time.monotonic() - started < 60


def test_a_free_year_comes_only_before_all_other_cover_of_the_file(db, officer, pacs):  # noqa: F811
    free = _row(situation="Free first year", contract_reference=None, currency=None, amount=None, end_date=None,
                start_date="2029-01-01")
    assert _messages(_preview(officer, free, _row()))[0] == (
        "Row 3 covers this product earlier, so there is no free year")


def _receipt(db, line, name, start):  # noqa: F811
    batch = ImportBatch(file_sha256=uuid.uuid4().hex * 2, imported_by="u-1001", rows_total=1, rows_created=1,
                        rows_skipped=0, rows_waiting=0)
    db.add(batch)
    db.flush()
    db.add(Receipt(batch_id=batch.id, row_number=2, situation="free", result="created", client_product_id=line.id,
                   site_id=line.site_id, product_id=line.product_id, start_date=start, source_client=name,
                   source_site="main site", payload_hash="0" * 64))
    db.commit()


def test_an_earlier_import_never_chooses_between_clients_by_itself(db, officer, pacs):  # noqa: F811
    first, _, line, _ = _covered(db, pacs, name="Twin Hospital")
    other, _, second_line, _ = _covered(db, pacs, name="Another Hospital")
    _receipt(db, line, "old name", dt.date(2027, 1, 1))
    _receipt(db, second_line, "old name", dt.date(2027, 1, 1))
    _receipt(db, line, "another hospital", dt.date(2028, 1, 1))  # that name is now exactly another client
    for name, column, row in (("Old Name", "Client", _row(client="Old Name")),
                              ("Another Hospital", "Client", _row(client="Another Hospital")),
                              ("Old Name", "Billed to", _row(billed_to="Old Name")),
                              ("Old Name", "Bought through", _row(bought_through="Old Name"))):
        answer = _preview(officer, row)
        [choice] = [c for c in answer["choices"] if c["name"] == name]
        assert choice["chosen"] is None and {o["id"] for o in choice["options"]} == {first.id, other.id}
        [problem] = answer["rows"][0]["problems"]
        assert problem["column"] == column and "Choose one" in problem["message"]


def _free(**changes) -> dict:
    return _row(**dict(situation="Free, by our decision", contract_reference=None, start_date=None, end_date=None,
                       currency=None, amount=None, reason="Seen on the list") | changes)


def _first_year(**changes) -> dict:
    return _free(**dict(situation="Free first year", reason=None, start_date="2028-01-01") | changes)


def test_free_cover_without_a_start_date_starts_today(db, manager, pacs):  # noqa: F811
    answer = _preview(manager, _free(), _row(start_date="2026-01-01", end_date="2029-12-31"))
    assert "overlaps row 3" in _messages(answer)[0]  # the year started first
    assert _messages(_preview(manager, _free(end_date="2026-01-01"))) == ["Ends before today, when it would start"]


def test_a_row_that_covers_no_day_blocks_neither_cover_nor_a_free_year(db, officer, pacs):  # noqa: F811
    late = _row(situation="Paid outside HRFlow", reference="R-1", start_date="2027-01-01", end_date="2027-12-31",
                paid_date="2028-03-01")
    answer = _preview(officer, late, _row(contract_reference="C-2", start_date="2027-06-01"), _first_year())
    assert _messages(answer) == [] and _messages(answer, 1) == []
    assert _messages(answer, 2) == ["Row 3 covers this product earlier, so there is no free year"]
    assert _messages(_preview(officer, late, _first_year()), 1) == []


def test_a_free_year_follows_the_product_and_the_installation_date(db, officer, pacs, products):  # noqa: F811
    cloud = products("RadView Cloud")
    db.get(ProductSetting, cloud).included_in_subscription = True
    db.commit()
    _, _, line = _line(db, pacs)
    line.installed_on = dt.date(2028, 2, 1)
    db.commit()
    answer = _preview(officer, _first_year(product="RadView Cloud", site="Branch"),
                      _first_year(site="Old", start_date="2020-01-01"), _first_year())
    assert _messages(answer) == ["Support is included with this product, so there is no free year"]
    assert _messages(answer, 1) == ["This free year ended on 31/12/2020"]
    assert _messages(answer, 2) == ["The client's page says installed on 01/02/2028. "
                                    "A free year starts on the installation date"]
    assert _messages(_preview(officer, _first_year(start_date="2028-02-01"))) == []


def test_without_the_right_to_see_clients_nothing_saved_about_one_is_said(db, app, hrflow, officer, pacs):  # noqa: F811
    agreements_only = _signed_in(app, hrflow, dict(
        OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c908", permissions=["contracts.agreement.write"]))
    _client(db, "Gone Clinic", archived_at=dt.datetime.now(dt.timezone.utc))
    client, _, line = _line(db, pacs)
    _site(db, client, "Closed", archived_at=dt.datetime.now(dt.timezone.utc))
    seller = _client(db, "Seller Example")
    line.installed_on, line.bought, line.distributor_id = dt.date(2028, 2, 1), "distributor", seller.id
    db.commit()
    rows = (_row(client="Gone Clinic"), _row(site="Closed"),
            _row(situation="Free first year", contract_reference=None, currency=None, amount=None, end_date=None,
                 start_date="2028-01-01"))
    full, plain = _preview(officer, *rows), _preview(agreements_only, *rows)
    assert _statuses(plain) == _statuses(full) == ["error"] * 3  # the same checks
    assert "01/02/2028" in _messages(full, 2)[0] and any("bought another way" in n for n in full["rows"][2]["notes"])
    assert [_messages(plain, n) for n in range(3)] == [
        [f"{what} cannot be imported here. Ask someone who can see clients"]
        for what in ("This client", "This site", "A free year on this date")]
    assert plain["rows"][2]["notes"] == []


def test_saved_cover_of_a_joined_site_counts_before_the_day_of_joining(db, officer, pacs):  # noqa: F811
    client, main, _ = _line(db, pacs)
    now = dt.datetime.now(dt.timezone.utc)
    east = _site(db, client, "East wing")
    old = ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=east.id, product_id=pacs)
    db.add(old)
    db.flush()
    db.add(Entitlement(client_product_id=old.id, site_id=east.id, product_id=pacs, guard_site_id=main.id,
                       guard_from=dt.date(2029, 1, 1), kind="cloud", start_date=dt.date(2027, 1, 1),
                       end_date=dt.date(2029, 12, 31), status="waiting", created_by="u-1001"))
    east.archived_at, east.merged_into_id, east.merged_from = now, main.id, dt.date(2029, 1, 1)
    db.commit()
    answer = _preview(officer, _row(start_date="2028-01-01", end_date="2028-12-31"))
    assert _messages(answer) == ["Already covered at this site until 31/12/2029"]


@pytest.mark.parametrize("bought, through, noted", [
    ("direct", None, False), ("direct", "Zeta Supplies", True), ("distributor", None, True),
    ("distributor", "Saved Trading", False), ("distributor", "Zeta Supplies", True), ("not_set", None, False)])
def test_another_way_of_buying_is_noted_and_not_changed(db, officer, pacs, bought, through, noted):  # noqa: F811
    saved = _client(db, "Saved Trading")
    _, _, line, _ = _covered(db, pacs, end=dt.date(2026, 12, 31), start=dt.date(2026, 1, 1))
    line.bought, line.distributor_id = bought, saved.id if bought == "distributor" else None
    db.commit()
    notes = _preview(officer, _row(bought_through=through))["rows"][0]["notes"]
    assert any("another way" in note for note in notes) == noted


def test_similar_names_are_asked_for_together(db, officer, pacs, app_engine):  # noqa: F811
    saved = _client(db, "Cedar Gate Hospital")
    asked = []

    def count(*_args):
        asked.append(1)

    def queries(n):
        asked.clear()
        rows = [_row(client=f"Made-up Client {i}", contract_reference=f"R-{i}") for i in range(n)]
        answer = _preview(officer, _row(client="Cedar Gate Hosp."), *rows)
        assert answer["choices"][0]["chosen"] == saved.id
        return len(asked)

    event.listen(app_engine, "before_cursor_execute", count)
    try:
        assert queries(400) == queries(2)
    finally:
        event.remove(app_engine, "before_cursor_execute", count)


def test_rows_joining_saved_contracts_are_read_together(db, officer, pacs, app_engine):  # noqa: F811
    for i in range(40):
        client = _client(db, f"Made-up Client {i}")
        db.add(Agreement(id=str(uuid.uuid4()), number=f"CTR-2026-{i + 1:04d}", client_id=client.id,
                         billed_to_id=client.id, currency="EGP", pricing="per_line", total=1000,
                         start_date=dt.date(2026, 1, 1), end_date=dt.date(2026, 12, 31), status="agreed",
                         external_ref=f"R-{i}", created_by="u-1001"))
    db.commit()
    asked = []

    def count(*_args):
        asked.append(1)

    def queries(n):
        asked.clear()
        answer = _preview(officer, *[_row(client=f"Made-up Client {i}", contract_reference=f"R-{i}")
                                     for i in range(n)])
        assert all(any("Joins contract" in note for note in row["notes"]) for row in answer["rows"])
        return len(asked)

    event.listen(app_engine, "before_cursor_execute", count)
    try:
        assert queries(40) == queries(2)
    finally:
        event.remove(app_engine, "before_cursor_execute", count)


def test_asking_for_many_names_at_once_finds_what_one_at_a_time_finds(db):  # noqa: F811
    for name, arabic in (("Cedar Gate Hospital", "مستشفى بوابة الأرز"), ("Cedar Gate Clinic", None),
                         ("Al Noor Center", None), ("Sunrise Medical", None), ("Unit 14", None)):
        _client(db, name, name_ar=arabic)
    typed = ["Cedar Gate Hosp.", "بوابه الارز", "Al Nour Centre", "Sun Rise", "Unit 15", "Medical Center", "Zeta", "-"]
    together = clients.find_similar_names(db, typed)
    assert together == {name: clients.find_similar(db, name) for name in typed}
    assert together["Sun Rise"] and together["بوابه الارز"]


def test_only_the_line_in_use_says_when_a_product_was_installed(db, officer, pacs):  # noqa: F811
    client, main, line = _line(db, pacs)
    now = dt.datetime.now(dt.timezone.utc)
    db.add(ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=main.id, product_id=pacs,
                         installed_on=dt.date(2027, 3, 1), archived_at=now))
    east = _site(db, client, "East wing", archived_at=now, merged_into_id=main.id, merged_from=dt.date(2027, 1, 1))
    db.add(ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=east.id, product_id=pacs,
                         installed_on=dt.date(2027, 5, 1), archived_at=now))
    db.commit()
    # No date on the line in use: the sheet says when it was installed.
    assert _messages(_preview(officer, _first_year())) == []
    line.installed_on = dt.date(2028, 1, 1)
    db.commit()
    assert _messages(_preview(officer, _first_year())) == []
    assert _messages(_preview(officer, _first_year(start_date="2028-02-01"))) == [
        "The client's page says installed on 01/01/2028. A free year starts on the installation date"]


@pytest.mark.parametrize("kind, starts, ended, counts", [
    ("contract_cancelled", "2026-12-30", None, False),  # released for later and cancelled first
    ("ended_early", "2026-12-30", "2026-12-28", False),
    ("ended_early", "2026-06-01", "2026-12-28", True),
    ("replaced", "2026-12-30", "2026-12-28", False),
    ("replaced", "2026-06-01", "2026-12-28", True),
    ("replaced", "2026-12-30", None, None),  # no end time stored: it cannot be told
    ("ended_early", "2026-06-01", None, None),
    ("replaced", None, None, False),
    ("refused", None, None, False)])
def test_cancelled_cover_is_judged_the_same_before_and_after_its_start(  # noqa: F811
        db, officer, pacs, today, kind, starts, ended, counts):
    _, main, line = _line(db, pacs)
    db.add(Entitlement(client_product_id=line.id, site_id=main.id, product_id=pacs, guard_site_id=main.id,
                       kind="cloud", start_date=dt.date(2026, 1, 1), status="cancelled", cancel_kind=kind,
                       covered_from=starts and dt.date.fromisoformat(starts),
                       ended_early_at=ended and dt.datetime.fromisoformat(f"{ended}T12:00:00+00:00"),
                       created_by="u-1001"))
    db.commit()
    expected = {True: ["This product has had cover here, so it gets no free year"], False: [],
                None: ["Cancelled cover here has no recorded end, so a free year cannot be checked. "
                       "Ask for the record to be corrected"]}[counts]
    for day in ("2026-12-28", "2026-12-31"):
        today(day)
        assert _messages(_preview(officer, _first_year(start_date="2026-12-01"))) == expected, day


def test_a_stale_new_client_is_refused_once_the_name_is_saved(db, officer, pacs):  # noqa: F811
    _client(db, "Example Hospital")
    rows = [_row(client="Example Hosp.")]
    key = _preview(officer, *rows)["choices"][0]["key"]
    assert _preview(officer, *rows, choices={key: "new"})["choices"][0]["chosen"] == "new"
    _client(db, "Example Hosp.")  # saved between the two checks: it is now the one exact match
    assert _post(officer, *rows, choices={key: "new"}).status_code == 409
    assert _preview(officer, *rows)["choices"] == []


def test_a_free_first_year_shows_the_end_of_the_file_or_its_own_and_refuses_another(db, officer, pacs):  # noqa: F811
    free = dict(situation="Free first year", contract_reference=None, currency=None, amount=None, start_date="2028-03-14")
    answer = _preview(officer, _row(**free, end_date=None), _row(site="Two", **free | {"end_date": "2029-03-13"}),
                      _row(site="Three", **free | {"end_date": "2030-01-01"}))
    assert [row["end_date"] for row in answer["rows"]] == ["2029-03-13", "2029-03-13", "2030-01-01"]
    assert _statuses(answer)[2] == "error" and "error" not in _statuses(answer)[:2]
    assert _messages(answer, 2) == ["A free first year ends on 13/03/2029. Leave it empty or type that day"]
