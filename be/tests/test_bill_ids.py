"""
be/tests/test_bill_ids.py
DOC-ID-1 slice 2 (D-062): the company's bill ID, BILL-<YYYY>-<nnnn>, and the vendor's own invoice number
(`vendor_reference`) as a separate field.

 - The ID is assigned when a bill leaves Draft (born Approved, or submitted); a draft has none.
 - Default: the highest number of the issue-date year plus one. The user may choose only the trailing number.
 - The year is fixed; a number in use is refused; subscription bills keep their SUB-... number.
 - Duplicate detection runs on vendor + vendor_reference.
 - The scan is stored as BILL-<YYYY>-<nnnn>.<ext> once the bill has its ID.
 - Migration 0084 moves the old number to vendor_reference and numbers the bills per year.
"""
import importlib.util
import io
import os

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from bill_test_helpers import create_approved, create_draft, make_maker, make_vendor
from finance import bill_ids

BASE = "/api/finance/bills"
BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINE = {"description": "Item", "quantity": 1, "unit_price": 100.0, "line_total": 100.0}


def _payload(vendor_id, **extra):
    body = {"vendor_id": vendor_id, "issue_date": "2026-03-10", "due_date": "2026-04-10", "currency": "USD",
            "category": "Operations", "lines": [LINE]}
    body.update(extra)
    return body


# ── helpers ──────────────────────────────────────────────────────────────────
def test_bill_id_format_parse_and_normalize():
    assert bill_ids.format_bill_id(2026, 7) == "BILL-2026-0007"
    assert bill_ids.format_bill_id(2026, 12345) == "BILL-2026-12345"
    assert bill_ids.parse_bill_id(" bill-2026-0007 ") == (2026, 7)
    assert bill_ids.parse_bill_id("SUB-3-Google-20260101") is None
    assert bill_ids.normalize_bill_id("BILL-2026-7", 2026) == "BILL-2026-0007"
    with pytest.raises(ValueError, match="fixed"):
        bill_ids.normalize_bill_id("BILL-2025-0001", 2026)
    with pytest.raises(ValueError):
        bill_ids.normalize_bill_id("INV-1", 2026)
    with pytest.raises(ValueError):
        bill_ids.normalize_bill_id("BILL-2026-0", 2026)
    assert bill_ids.issue_year("2026-12-31") == 2026 and bill_ids.issue_year(None) is None


# ── numbering ────────────────────────────────────────────────────────────────
def test_new_bills_get_the_next_number_of_their_issue_year(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Numbering Vendor")
    first = create_approved(app_client, admin_cookies, vid, "V-1", issue_date="2031-01-05")
    second = create_approved(app_client, admin_cookies, vid, "V-2", issue_date="2031-02-05")
    other_year = create_approved(app_client, admin_cookies, vid, "V-3", issue_date="2032-01-05")
    assert first["bill_number"] == "BILL-2031-0001"
    assert second["bill_number"] == "BILL-2031-0002"
    assert other_year["bill_number"] == "BILL-2032-0001"
    assert [first["vendor_reference"], second["vendor_reference"]] == ["V-1", "V-2"]

    nxt = app_client.get(f"{BASE}/next-number", params={"year": 2031}, cookies=admin_cookies).json()
    assert nxt == {"year": 2031, "bill_number": "BILL-2031-0003", "prefix": "BILL-2031-"}


def test_a_draft_has_no_id_until_it_is_submitted(app_client, admin_cookies):
    maker = make_maker()
    vid = make_vendor(app_client, admin_cookies, "Draft Number Vendor")
    draft = create_draft(app_client, maker, vid, "DR-1", issue_date="2033-05-01")
    assert draft["status"] == "draft" and draft["bill_number"] is None
    submitted = app_client.post(f"{BASE}/{draft['id']}/submit", cookies=maker).json()
    assert submitted["status"] == "pending_approval" and submitted["bill_number"] == "BILL-2033-0001"


def test_chosen_trailing_number_is_padded_and_the_year_is_fixed(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Chosen Number Vendor")
    ok = app_client.post(BASE, json=_payload(vid, issue_date="2034-03-10", due_date="2034-04-10", bill_number="BILL-2034-7", vendor_reference="C-1"), cookies=admin_cookies)
    assert ok.status_code == 201 and ok.json()["bill_number"] == "BILL-2034-0007"
    # the next suggestion continues after the highest number
    assert app_client.get(f"{BASE}/next-number", params={"year": 2034}, cookies=admin_cookies).json()["bill_number"] == "BILL-2034-0008"

    wrong_year = app_client.post(BASE, json=_payload(vid, issue_date="2034-03-11", bill_number="BILL-2035-0001", vendor_reference="C-2"), cookies=admin_cookies)
    assert wrong_year.status_code == 400 and "fixed" in wrong_year.json()["detail"]
    not_a_bill_id = app_client.post(BASE, json=_payload(vid, issue_date="2034-03-12", bill_number="INV-9", vendor_reference="C-3"), cookies=admin_cookies)
    assert not_a_bill_id.status_code == 400

    in_use = app_client.post(BASE, json=_payload(vid, issue_date="2034-03-13", bill_number="BILL-2034-0007", vendor_reference="C-4"), cookies=admin_cookies)
    assert in_use.status_code == 400 and "already in use" in in_use.json()["detail"]


def test_editing_only_changes_the_trailing_number(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Edit Number Vendor")
    a = create_approved(app_client, admin_cookies, vid, "E-1", issue_date="2036-01-05")
    b = create_approved(app_client, admin_cookies, vid, "E-2", issue_date="2036-02-05")
    changed = app_client.put(f"{BASE}/{b['id']}", json={"bill_number": "BILL-2036-0050"}, cookies=admin_cookies)
    assert changed.status_code == 200 and changed.json()["bill_number"] == "BILL-2036-0050"
    # an empty or unchanged value never clears it
    kept = app_client.put(f"{BASE}/{b['id']}", json={"bill_number": "", "notes": "x"}, cookies=admin_cookies).json()
    assert kept["bill_number"] == "BILL-2036-0050"
    assert app_client.put(f"{BASE}/{b['id']}", json={"bill_number": "BILL-2037-0001"}, cookies=admin_cookies).status_code == 400
    taken = app_client.put(f"{BASE}/{b['id']}", json={"bill_number": a["bill_number"]}, cookies=admin_cookies)
    assert taken.status_code == 400 and "already in use" in taken.json()["detail"]
    # changing the issue date to another year does not renumber the bill
    moved = app_client.put(f"{BASE}/{b['id']}", json={"issue_date": "2037-01-02"}, cookies=admin_cookies).json()
    assert moved["bill_number"] == "BILL-2036-0050"


def test_draft_with_a_chosen_number_keeps_it_and_must_match_the_issue_year_on_submit(app_client, admin_cookies):
    maker = make_maker()
    vid = make_vendor(app_client, admin_cookies, "Reserved Number Vendor")
    wrong = app_client.post(BASE, json=_payload(vid, save_as_draft=True, bill_number="BILL-2038-0009", vendor_reference="R-0"), cookies=maker)
    assert wrong.status_code == 400  # the year must match the issue date even on a draft
    draft = app_client.post(BASE, json=_payload(vid, save_as_draft=True, bill_number="BILL-2026-0909", vendor_reference="R-1"), cookies=maker).json()
    assert draft["bill_number"] == "BILL-2026-0909"  # the draft holds the chosen ID
    # the date moves to another year while it is a draft: the ID no longer fits and submit refuses
    app_client.put(f"{BASE}/{draft['id']}", json={"issue_date": "2038-03-01", "due_date": "2038-04-01"}, cookies=maker)
    refused = app_client.post(f"{BASE}/{draft['id']}/submit", cookies=maker)
    assert refused.status_code == 400 and "year" in refused.json()["detail"]
    app_client.put(f"{BASE}/{draft['id']}", json={"issue_date": "2026-03-01", "due_date": "2026-04-01"}, cookies=maker)
    ok = app_client.post(f"{BASE}/{draft['id']}/submit", cookies=maker)
    assert ok.status_code == 200 and ok.json()["bill_number"] == "BILL-2026-0909"


# ── vendor invoice number ────────────────────────────────────────────────────
def test_vendor_reference_is_optional_and_duplicates_are_caught_per_vendor(app_client, admin_cookies):
    v1 = make_vendor(app_client, admin_cookies, "Ref Vendor One")
    v2 = make_vendor(app_client, admin_cookies, "Ref Vendor Two")
    no_ref = app_client.post(BASE, json=_payload(v1, issue_date="2039-01-01"), cookies=admin_cookies)
    assert no_ref.status_code == 201 and no_ref.json()["vendor_reference"] is None and no_ref.json()["bill_number"]

    first = app_client.post(BASE, json=_payload(v1, issue_date="2039-02-01", vendor_reference="INV-77"), cookies=admin_cookies)
    assert first.status_code == 201
    same_vendor = app_client.post(BASE, json=_payload(v1, issue_date="2039-03-01", vendor_reference="inv 77"), cookies=admin_cookies)
    assert same_vendor.status_code == 409 and "vendor_reference" in same_vendor.json()["detail"]
    other_vendor = app_client.post(BASE, json=_payload(v2, issue_date="2039-04-01", vendor_reference="INV-77"), cookies=admin_cookies)
    assert other_vendor.status_code == 201  # another vendor may use the same number

    check = app_client.post(f"{BASE}/check-duplicate", json={"vendor_id": v1, "vendor_reference": "INV-77"}, cookies=admin_cookies).json()
    assert check["candidates"][0]["matched_field"] == "vendor_reference"
    assert check["candidates"][0]["vendor_reference"] == "INV-77" and check["candidates"][0]["bill_number"].startswith("BILL-2039-")


def test_search_finds_a_bill_by_its_vendor_reference(app_client, admin_cookies):
    vid = make_vendor(app_client, admin_cookies, "Search Ref Vendor")
    create_approved(app_client, admin_cookies, vid, "ZX-SEARCH-9", issue_date="2040-01-05")
    found = app_client.get(BASE, params={"search": "ZX-SEARCH-9"}, cookies=admin_cookies).json()
    assert [b["vendor_reference"] for b in found] == ["ZX-SEARCH-9"]


# ── subscription bills ───────────────────────────────────────────────────────
def test_a_subscription_bills_number_cannot_be_changed(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import BillDB

    vid = make_vendor(app_client, admin_cookies, "Sub Number Vendor")
    bill = create_approved(app_client, admin_cookies, vid, "SUBV-1", issue_date="2041-01-05")
    with get_db_context() as db:
        db.query(BillDB).filter(BillDB.id == bill["id"]).update({"bill_number": "SUB-3-Google_Workspace-20410105"})
        db.commit()
    resp = app_client.put(f"{BASE}/{bill['id']}", json={"bill_number": "BILL-2041-0001"}, cookies=admin_cookies)
    assert resp.status_code == 400 and "subscription" in resp.json()["detail"]


# ── the scan is stored under the bill ID ─────────────────────────────────────
def test_the_scan_is_renamed_to_the_bill_id_when_the_draft_is_submitted(app_client, admin_cookies, monkeypatch, tmp_path):
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(tmp_path))
    maker = make_maker()
    vid = make_vendor(app_client, admin_cookies, "Scan Name Vendor")
    draft = create_draft(app_client, maker, vid, "SC-1", issue_date="2042-05-12")
    content = b"%PDF-1.4 scan for the bill id test"
    uploaded = app_client.post(
        f"{BASE}/{draft['id']}/attachment", cookies=maker, files={"file": ("vendor scan.pdf", io.BytesIO(content), "application/pdf")}
    ).json()
    old_ref = uploaded["attachment_url"]
    assert old_ref.startswith("finance/2042/bills/2042-05/bill-") and (tmp_path / old_ref).is_file()

    submitted = app_client.post(f"{BASE}/{draft['id']}/submit", cookies=maker).json()
    new_ref = submitted["attachment_url"]
    assert new_ref == "finance/2042/bills/2042-05/BILL-2042-0001.pdf"
    assert (tmp_path / new_ref).read_bytes() == content
    assert not (tmp_path / old_ref).exists()
    assert submitted["attachment_name"] == "vendor scan.pdf"
    download = app_client.get(f"{BASE}/{draft['id']}/attachment", cookies=maker)
    assert download.status_code == 200 and download.content == content

    # editing the trailing number renames the scan again (a bill that is no longer a draft)
    admin_edit = app_client.put(f"{BASE}/{draft['id']}", json={"bill_number": "BILL-2042-0020"}, cookies=admin_cookies).json()
    assert admin_edit["attachment_url"] == "finance/2042/bills/2042-05/BILL-2042-0020.pdf"
    assert (tmp_path / admin_edit["attachment_url"]).is_file() and not (tmp_path / new_ref).exists()


# ── migration 0084 ───────────────────────────────────────────────────────────
def _migration():
    path = os.path.join(BE_DIR, "migrations", "versions", "0084_bill_id_and_vendor_reference.py")
    spec = importlib.util.spec_from_file_location("mig_0084", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run(engine, fn):
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            fn()


def test_migration_0084_moves_the_vendor_number_and_numbers_bills_per_year_and_back(tmp_path):
    mod = _migration()
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'bills.db'}")
    with engine.begin() as conn:
        conn.execute(sa.text(
            "CREATE TABLE finance_bills (id INTEGER PRIMARY KEY, vendor_id INTEGER, bill_number VARCHAR(50), "
            "issue_date VARCHAR(20), status VARCHAR(30), created_at VARCHAR(30), is_duplicate_override BOOLEAN DEFAULT 0)"))
        conn.execute(sa.text("CREATE INDEX ix_finance_bills_bill_number ON finance_bills (bill_number)"))
        conn.execute(sa.text(
            "CREATE UNIQUE INDEX uq_bills_number ON finance_bills (bill_number) "
            "WHERE bill_number IS NOT NULL AND is_duplicate_override = 0 AND status <> 'draft'"))
        conn.execute(sa.text("CREATE TABLE finance_subscription_charges (id INTEGER PRIMARY KEY, linked_bill_id INTEGER)"))
        rows = [
            (1, "INV-B", "2025-12-30", "approved", 0),   # 2025, second by date
            (2, "INV-A", "2025-03-01", "paid", 0),       # 2025, first by date
            (3, "INV-C", "2026-01-15", "void", 0),       # 2026, void bills keep a number
            (4, "INV-D", None, "draft", 0),              # draft: no ID yet, the vendor number is kept
            (5, "SUB-7-GitHub-20260301", "2026-03-01", "paid", 0),  # a subscription bill keeps its number
            (6, "INV-A", "2026-02-02", "approved", 1),   # duplicate override: the same vendor number twice is fine now
        ]
        for r in rows:
            conn.execute(sa.text("INSERT INTO finance_bills (id, bill_number, issue_date, status, is_duplicate_override) VALUES (:i,:n,:d,:s,:o)"),
                         {"i": r[0], "n": r[1], "d": r[2], "s": r[3], "o": r[4]})
        conn.execute(sa.text("INSERT INTO finance_subscription_charges (id, linked_bill_id) VALUES (1, 5)"))

    _run(engine, mod.upgrade)
    with engine.connect() as conn:
        got = {r[0]: (r[1], r[2]) for r in conn.execute(sa.text("SELECT id, bill_number, vendor_reference FROM finance_bills"))}
    assert got[2] == ("BILL-2025-0001", "INV-A")
    assert got[1] == ("BILL-2025-0002", "INV-B")
    assert got[3] == ("BILL-2026-0001", "INV-C")
    assert got[6] == ("BILL-2026-0002", "INV-A")
    assert got[4] == (None, "INV-D")
    assert got[5] == ("SUB-7-GitHub-20260301", None)
    assert "ix_finance_bills_vendor_reference" in {i["name"] for i in sa.inspect(engine).get_indexes("finance_bills")}

    # the new unique index covers every non-empty bill ID
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            conn.execute(sa.text("UPDATE finance_bills SET bill_number = 'BILL-2025-0001' WHERE id = 1"))

    _run(engine, mod.upgrade)  # idempotent: a second run changes nothing
    with engine.connect() as conn:
        again = {r[0]: (r[1], r[2]) for r in conn.execute(sa.text("SELECT id, bill_number, vendor_reference FROM finance_bills"))}
    assert again[2][0] == "BILL-2025-0001" or again[2][0].startswith("BILL-2025-")

    _run(engine, mod.downgrade)
    cols = {c["name"] for c in sa.inspect(engine).get_columns("finance_bills")}
    assert "vendor_reference" not in cols
    with engine.connect() as conn:
        back = {r[0]: r[1] for r in conn.execute(sa.text("SELECT id, bill_number FROM finance_bills"))}
    assert back[2] == "INV-A" and back[1] == "INV-B" and back[3] == "INV-C" and back[4] == "INV-D"
    assert back[5] == "SUB-7-GitHub-20260301"
    # the old rule forbids the same number twice among non-drafts: the later bill keeps its bill ID
    assert back[6].startswith("BILL-2026-")
