"""CON-9a, the part that needs no saved data: the template, the safe reader and the row checks. Made-up data only."""
import zipfile
from datetime import date, datetime
from decimal import Decimal as D
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from app.contracts import import_file
from app.contracts.import_file import ImportFileError, read_sheet
from app.contracts.import_rows import check_rows
from app.contracts.import_template import COLUMNS, SITUATIONS, build_template

CURRENCIES = ("EGP", "USD")
YEAR = dict(client="Cedar Gate Hospital", site="East wing", product="RadView Enterprise PACS", contract_reference="C-1",
            situation="Not invoiced yet", start_date=datetime(2026, 7, 1), end_date=datetime(2027, 6, 30),
            currency="EGP", amount=90000)
CLOUD = dict(client="Cedar Gate Hospital", site="Outpatient clinic", product="RadView Cloud Image Exchange",
             situation="Cloud subscription", start_date="3 March 2026", reason="Seen on the subscription list")


def workbook(*rows, headings=None) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "Contracts"
    sheet.append(headings or [column.title for column in COLUMNS])
    for row in rows:
        assert set(row) <= {column.key for column in COLUMNS}
        sheet.append([row.get(column.key) for column in COLUMNS])
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def checked(*rows):
    return check_rows(read_sheet(workbook(*rows)), CURRENCIES)


def messages(**changes):
    row = {key: value for key, value in {**YEAR, **changes}.items() if value is not None}
    return [problem.message for problem in checked(row)[0].problems]


def test_the_rows_of_the_accepted_sample_have_no_problem():
    rows = checked(
        YEAR,
        CLOUD,
        dict(client="Olive Court Clinic", site="Main site", product="RadView Worklist", situation="Free first year",
             start_date=date(2026, 3, 14)),
        dict(client="Nile Reed Clinic", site="Main site", product="RadView Billing Bridge",
             situation="Free, by our decision", end_date=date(2027, 6, 30), reason="Agreed with the client"),
        dict(client="Stonebridge Hospital", site="Main site", product="RadView Dictation", contract_reference="S-9",
             situation="Invoice is in HRFlow", reference="INV-2026-0117", start_date="01/06/2026",
             end_date="31/05/2027", currency="usd", amount="2,000"),
    )
    assert [row.problems for row in rows] == [[]] * 5
    assert [row.number for row in rows] == [2, 3, 4, 5, 6]
    assert rows[0].amount == D("90000.00") and rows[0].start_date == date(2026, 7, 1)
    assert rows[4].currency == "USD" and rows[4].end_date == date(2027, 5, 31) and rows[4].payer == "Stonebridge Hospital"


def test_each_situation_with_what_it_needs():
    outside = dict(situation="Paid outside HRFlow", reference="R-7", paid_date="2026-07-20")
    assert messages(**outside) == []
    assert messages(**outside, amount_paid=90000) == []
    assert messages(situation="Invoiced, not fully paid", reference="R-7", amount_paid=0) == []
    assert messages(situation="Expired, in grace", grace_end_date="2027-07-30", reason="Renewal is being signed") == []
    assert messages(situation="Invoice is in HRFlow", reference="INV-1", amount=None, currency=None) == []
    assert messages(release_early="Yes", reason="Purchase order received") == []
    assert messages(situation="Invoice is in HRFlow", reference="INV-1", amount=None) == []  # the amount is in HRFlow


@pytest.mark.parametrize(
    "changes, expected",
    [
        (dict(client=None), "Client is missing"),
        (dict(site="  "), "Site is missing"),
        (dict(product=None), "Product is missing"),
        (dict(situation=None), "Situation is missing"),
        (dict(situation="Yearly"), "Unknown situation. Choose one from the list"),
        (dict(contract_reference=None), "Contract reference is missing"),
        (dict(start_date=None), "Start date is missing"),
        (dict(end_date=None), "End date is missing"),
        (dict(end_date="31/08/2025"), "Ends before it starts"),
        (dict(start_date="July 2026"), "Not a date. Type it as 2026-07-01 or 01/07/2026"),
        (dict(start_date=46204), "Not a date. Type it as 2026-07-01 or 01/07/2026"),
        (dict(start_date="01/07/26"), "Not a date. Type it as 2026-07-01 or 01/07/2026"),
        (dict(amount=None), "Amount is missing"),
        (dict(currency=None), "Currency is missing"),
        (dict(currency="EUR"), "The currency must be one of: EGP, USD"),
        (dict(amount=-1), "Not an amount. Type digits only, for example 90000 or 90,000.50"),
        (dict(amount="90,50"), "Not an amount. Type digits only, for example 90000 or 90,000.50"),
        (dict(amount=10.005), "An amount can have at most two decimals."),
        (dict(amount="=45000*2"), "Has a formula. Type the value instead"),
        (dict(client="x" * 256), "Too long"),
        (dict(client="#N/A"), "Has an Excel error. Type the value instead"),
        (dict(site="\u0640\u0640"), "Has nothing to read"),
        (dict(contract_reference="\u0640"), "Has nothing to read"),
        (dict(situation="Paid outside HRFlow", reference="#REF!", paid_date="2026-07-01"),
         "Has an Excel error. Type the value instead"),
        (dict(situation="Invoice is in HRFlow", reference="INV-1", currency=None), "Currency is missing"),
        (dict(situation="Paid outside HRFlow", paid_date="2026-07-01"), "Invoice or payment reference is missing"),
        (dict(situation="Paid outside HRFlow", reference="R"), "Paid date is missing"),
        (dict(situation="Paid outside HRFlow", reference="R", paid_date="2026-07-01", amount_paid=1),
         "Paid in full means the amount paid is the amount"),
        (dict(situation="Invoiced, not fully paid", reference="R"), "Amount paid is missing"),
        (dict(situation="Invoiced, not fully paid", reference="R", amount_paid=90000),
         "Not fully paid means the amount paid is less than the amount"),
        (dict(situation="Expired, in grace", reason="r"), "Grace end date is missing"),
        (dict(situation="Expired, in grace", reason="r", grace_end_date="2027-07-31"),
         "Grace ends 1 to 30 days after the end date"),
        (dict(situation="Expired, in grace", reason="r", grace_end_date="2027-06-30"),
         "Grace ends 1 to 30 days after the end date"),
        (dict(situation="Expired, in grace", grace_end_date="2027-07-01"), "Reason is missing"),
        (dict(release_early="Yes"), "Reason is missing"),
        (dict(release_early="maybe"), "Type Yes, or leave it empty"),
        (dict(reason="why"), "Reason is not used for this situation. Leave it empty"),
        (dict(reference="R"), "Invoice or payment reference is not used for this situation. Leave it empty"),
    ],
)
def test_each_mistake_is_named(changes, expected):
    assert messages(**changes) == [expected]


@pytest.mark.parametrize("changes, expected", [
    (dict(start_date=None), "Start date is missing"),
    (dict(reason=None), "Reason is missing"),
    (dict(amount=0), "Amount is not used for this situation. Leave it empty"),
    (dict(release_early="Yes"), "Release early is not used for this situation. Leave it empty"),
])
def test_cover_without_a_price(changes, expected):
    row = {key: value for key, value in {**CLOUD, **changes}.items() if value is not None}
    assert [p.message for p in checked(row)[0].problems] == [expected]


def test_dates_stored_as_iso_dates_are_read():
    book = Workbook(iso_dates=True)
    sheet = book.active
    sheet.append([column.title for column in COLUMNS])
    values = {**YEAR, "start_date": date(2026, 7, 1), "end_date": date(2027, 6, 30)}
    sheet.append([values.get(column.key) for column in COLUMNS])
    out = BytesIO()
    book.save(out)
    row = check_rows(read_sheet(out.getvalue()), CURRENCIES)[0]
    assert row.problems == [] and (row.start_date, row.end_date) == (date(2026, 7, 1), date(2027, 6, 30))


@pytest.mark.parametrize("paid, no_cover", [("2027-06-30", False), ("2027-07-01", True), ("2026-01-01", False)])
def test_a_row_paid_after_its_cover_ended_is_accepted_and_marked(paid, no_cover):
    row = checked(dict(YEAR, situation="Paid outside HRFlow", reference="R-7", paid_date=paid))[0]
    assert row.problems == [] and row.no_cover is no_cover


def test_every_problem_of_a_row_is_listed_with_its_column():
    row = checked(dict(client="A", amount="x"))[0]
    assert {p.column for p in row.problems} == {"Site", "Product", "Situation", "Amount"}


def test_arabic_names_are_kept_as_typed_and_compared_as_one_spelling():
    first = dict(YEAR, client="مستشفى الأمل", site="المبنى الرئيسي")
    second = dict(first, client="مستشفي  الامل")
    rows = checked(first, second)
    assert rows[0].client == "مستشفى الأمل" and rows[0].problems == []
    assert "as row 2" in rows[1].problems[0].message


def test_one_contract_has_one_currency_and_one_payer():
    other = dict(YEAR, product="RadView Dictation")
    assert "one currency; row 2 has EGP" in checked(YEAR, dict(other, currency="USD"))[1].problems[0].message
    assert "one payer; row 2" in checked(YEAR, dict(other, billed_to="Sahara Medical"))[1].problems[0].message
    another_contract = dict(other, currency="USD", contract_reference="C-2")
    assert checked(YEAR, another_contract)[1].problems == []


def test_two_rows_cannot_cover_the_same_days():
    last_day = dict(YEAR, contract_reference="C-2", start_date="2027-06-30", end_date="2028-06-29")
    assert "overlaps row 2" in checked(YEAR, last_day)[1].problems[0].message
    assert checked(YEAR, dict(last_day, start_date="2027-07-01"))[1].problems == []
    open_cloud = dict(CLOUD, site=YEAR["site"], product=YEAR["product"], start_date="2026-01-01")
    assert "overlaps row 3" in checked(YEAR, open_cloud)[0].problems[0].message


def test_the_template_reads_back_with_its_lists():
    book = load_workbook(BytesIO(build_template(CURRENCIES)))
    sheet = book["Contracts"]
    assert [cell.value for cell in sheet[1]] == [column.title for column in COLUMNS]
    assert len(sheet.data_validations.dataValidation) == 3
    assert {s.title for s in SITUATIONS} <= {row[0].value for row in book["How to fill"].iter_rows()}
    with pytest.raises(ImportFileError, match="no rows"):
        read_sheet(build_template(CURRENCIES))
    sheet.append([YEAR.get(column.key) for column in COLUMNS])
    out = BytesIO()
    book.save(out)
    assert check_rows(read_sheet(out.getvalue()), CURRENCIES)[0].problems == []


def test_2000_rows_are_read_and_one_more_is_refused():
    rows = [dict(YEAR, site=f"Site {n}") for n in range(2000)]
    assert len(checked(*rows)) == 2000
    with pytest.raises(ImportFileError, match="more than 2,000 rows"):
        read_sheet(workbook(*rows, YEAR))


def test_files_that_cannot_be_used():
    with pytest.raises(ImportFileError, match="not an Excel file"):
        read_sheet(b"Client,Site\n")
    with pytest.raises(ImportFileError, match="larger than 5 MB"):
        read_sheet(b"0" * (import_file.MAX_BYTES + 1))
    empty_zip = BytesIO()
    with zipfile.ZipFile(empty_zip, "w") as packed:
        packed.writestr("notes.txt", "not a workbook")
    with pytest.raises(ImportFileError, match="cannot be read"):
        read_sheet(empty_zip.getvalue())
    with pytest.raises(ImportFileError, match="Columns are missing"):
        read_sheet(workbook(headings=["Client", "Site"]))
    with pytest.raises(ImportFileError, match="unknown or repeated"):
        read_sheet(workbook(headings=[c.title for c in COLUMNS] + ["Client"]))


def test_a_file_that_unpacks_to_too_much_is_refused_before_it_is_read(monkeypatch):
    packed = BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("xl/sharedStrings.xml", b"0" * (import_file.MAX_UNPACKED_BYTES + 1))
    assert len(packed.getvalue()) < 100_000
    monkeypatch.setattr(import_file, "load_workbook", lambda *a, **k: pytest.fail("the file was opened"))
    with pytest.raises(ImportFileError, match="unpacks to more"):
        read_sheet(packed.getvalue())


def test_xml_entities_are_refused():
    source, bomb = BytesIO(workbook(YEAR)), BytesIO()
    with zipfile.ZipFile(source) as old, zipfile.ZipFile(bomb, "w") as new:
        for part in old.infolist():
            content = old.read(part)
            if part.filename == "xl/workbook.xml":
                content = b'<!DOCTYPE x [<!ENTITY a "aaaa">]>' + content
            new.writestr(part, content)
    with pytest.raises(ImportFileError, match="cannot be read"):
        read_sheet(bomb.getvalue())
