"""
be/tests/test_finance_bill_tax_status.py
D-065: a Taxable / Non-taxable label on vendor bills. Required when a person takes a bill out of Draft; vendor
default fills it; imports and subscription bills are never blocked; the label changes no amount.
"""
import importlib.util
import io
import itertools
import os

import pytest
import sqlalchemy as sa
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

from bill_test_helpers import create_draft, make_account, make_maker, pay
from import_test_helpers import build_zip, manifest_csv, post_import, text_pdf

BILLS = "/api/finance/bills"
VENDORS = "/api/finance/vendors"
BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_seq = itertools.count(1)


@pytest.fixture(autouse=True)
def _own_files_root(monkeypatch, tmp_path):
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(tmp_path / "files"))


def _vendor(client, cookies, default=None, name=None):
    # A vendor called Miscellaneous has no default (D-069); any other new vendor starts as Taxable
    body = {"name": name or f"Miscellaneous Tax Vendor {next(_seq)}", "category": "Operations"}
    if default:
        body["default_tax_status"] = default
    r = client.post(VENDORS, json=body, cookies=cookies)
    assert r.status_code == 201, r.text
    assert r.json()["default_tax_status"] == default
    return r.json()["id"]


def _payload(vendor_id, **extra):
    n = next(_seq)
    body = {
        "vendor_id": vendor_id, "vendor_reference": f"TAX-{n}", "issue_date": f"2025-0{1 + n % 9}-{1 + n % 28:02d}",
        "due_date": "2026-09-30", "currency": "EGP", "category": "Operations",
        "lines": [{"description": f"Item {n}", "quantity": 1, "unit_price": 100.0 + n, "line_total": 100.0 + n}],
    }
    body.update(extra)
    return body


def _get(client, cookies, bill_id):
    return client.get(f"{BILLS}/{bill_id}", cookies=cookies).json()


def _asks_for_tax_status(response):
    assert response.status_code == 422, response.text
    assert ["body", "tax_status"] in [e["loc"] for e in response.json()["detail"]], response.text


def test_a_bill_saved_as_approved_needs_a_tax_status(app_client, admin_cookies):
    vid = _vendor(app_client, admin_cookies)
    _asks_for_tax_status(app_client.post(BILLS, json=_payload(vid), cookies=admin_cookies))
    r = app_client.post(BILLS, json=_payload(vid, tax_status="non_taxable"), cookies=admin_cookies)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "approved" and r.json()["tax_status"] == "non_taxable"
    assert app_client.post(BILLS, json=_payload(vid, tax_status="exempt"), cookies=admin_cookies).status_code == 422


def test_vendor_default_fills_the_bill_and_a_choice_wins(app_client, admin_cookies):
    vid = _vendor(app_client, admin_cookies, "taxable")
    filled = app_client.post(BILLS, json=_payload(vid), cookies=admin_cookies).json()
    assert filled["tax_status"] == "taxable"
    chosen = app_client.post(BILLS, json=_payload(vid, tax_status="non_taxable"), cookies=admin_cookies).json()
    assert chosen["tax_status"] == "non_taxable"


def test_vendor_default_can_be_changed_and_cleared_without_touching_bills(app_client, admin_cookies):
    vid = _vendor(app_client, admin_cookies, "taxable")
    bill = app_client.post(BILLS, json=_payload(vid), cookies=admin_cookies).json()
    for value in ("non_taxable", None):
        r = app_client.put(f"{VENDORS}/{vid}", json={"default_tax_status": value}, cookies=admin_cookies)
        assert r.status_code == 200 and r.json()["default_tax_status"] == value, r.text
    assert _get(app_client, admin_cookies, bill["id"])["tax_status"] == "taxable"


def test_a_draft_may_be_blank_but_cannot_be_submitted_blank(app_client, admin_cookies):
    maker = make_maker()
    vid = _vendor(app_client, admin_cookies)
    draft = create_draft(app_client, maker, vid, "TAX-DRAFT", currency="EGP")
    assert draft["status"] == "draft" and draft["tax_status"] is None
    _asks_for_tax_status(app_client.post(f"{BILLS}/{draft['id']}/submit", cookies=maker))
    assert _get(app_client, admin_cookies, draft["id"])["status"] == "draft"

    # A default set on the vendor afterwards is used at submit
    app_client.put(f"{VENDORS}/{vid}", json={"default_tax_status": "taxable"}, cookies=admin_cookies)
    sent = app_client.post(f"{BILLS}/{draft['id']}/submit", cookies=maker)
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "pending_approval" and sent.json()["tax_status"] == "taxable"


def test_changeable_after_payment_without_reapproval_but_not_removable(app_client, admin_cookies):
    vid = _vendor(app_client, admin_cookies, "taxable")
    bill = app_client.post(BILLS, json=_payload(vid), cookies=admin_cookies).json()
    account = make_account(app_client, admin_cookies, "Tax Bank", number="66100001", balance=5000.0, currency="EGP")
    assert pay(app_client, admin_cookies, bill["id"], account, bill["total"]).status_code in (200, 201)
    paid = _get(app_client, admin_cookies, bill["id"])

    maker = make_maker()  # edit rights only, no approval right
    changed = app_client.put(f"{BILLS}/{bill['id']}", json={"tax_status": "non_taxable"}, cookies=maker)
    assert changed.status_code == 200, changed.text
    after = changed.json()
    assert after["tax_status"] == "non_taxable" and after["status"] == "paid"
    for field in ("total", "tax_amount", "withholding_amount", "amount_paid", "remaining_balance"):
        assert after[field] == paid[field], field

    cleared = app_client.put(f"{BILLS}/{bill['id']}", json={"tax_status": None}, cookies=admin_cookies)
    assert cleared.status_code == 400, cleared.text
    assert _get(app_client, admin_cookies, bill["id"])["tax_status"] == "non_taxable"

    from db import get_db_context
    from models_db import AuditLogDB

    with get_db_context() as db:
        entry = db.query(AuditLogDB).filter(AuditLogDB.action == "bill.tax_status_changed", AuditLogDB.target_id == str(bill["id"])).one()
        assert "taxable -> non_taxable" in entry.details


def test_list_filter_and_export(app_client, admin_cookies):
    from services.export import get_finance_bills_export_data

    vid = _vendor(app_client, admin_cookies)
    taxed = app_client.post(BILLS, json=_payload(vid, tax_status="taxable"), cookies=admin_cookies).json()
    exempt = app_client.post(BILLS, json=_payload(vid, tax_status="non_taxable"), cookies=admin_cookies).json()
    blank = create_draft(app_client, make_maker(), vid, "TAX-BLANK", currency="EGP")
    account = make_account(app_client, admin_cookies, "Export Bank", number="66100002", balance=5000.0, currency="EGP")
    assert pay(app_client, admin_cookies, taxed["id"], account, taxed["total"]).status_code in (200, 201)

    for wanted, bill in (("taxable", taxed), ("non_taxable", exempt), ("missing", blank)):
        r = app_client.get(f"{BILLS}?tax_status={wanted}", cookies=admin_cookies)
        assert r.status_code == 200, r.text
        assert [b["id"] for b in r.json()] == [bill["id"]], wanted
    assert app_client.get(f"{BILLS}?tax_status=other", cookies=admin_cookies).status_code == 400

    headers, rows = get_finance_bills_export_data()
    by_number = {row[headers.index("Bill Number")]: row for row in rows}
    assert by_number[taxed["bill_number"]][headers.index("Tax Status")] == "Taxable"
    assert by_number[taxed["bill_number"]][headers.index("Payment Method")] != ""
    assert by_number[exempt["bill_number"]][headers.index("Tax Status")] == "Non-taxable"
    assert by_number[exempt["bill_number"]][headers.index("Payment Method")] == ""


def test_uploaded_files_become_drafts_with_the_vendor_default(app_client, admin_cookies):
    _vendor(app_client, admin_cookies, "non_taxable", name="Uploadco Hosting")
    r = app_client.post(f"{BILLS}/upload", files=[("files", ("uploadco.pdf", io.BytesIO(text_pdf("Uploadco Hosting", "U-1", 50.0).replace(b" USD)", b" EGP)")), "application/pdf"))],
                        cookies=admin_cookies)
    assert r.status_code in (200, 201), r.text
    bill = r.json()["results"][0]["bill"]
    assert bill["status"] == "draft"
    assert bill["tax_status"] == ("non_taxable" if bill["vendor_id"] else None)


def test_import_reads_the_column_and_never_blocks_a_paid_row(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import BillDB, TransactionCategoryDB

    _vendor(app_client, admin_cookies, "taxable", name="Import Default Co")
    _vendor(app_client, admin_cookies, None, name="Miscellaneous Import Blank Co")
    account = make_account(app_client, admin_cookies, "Import Bank", number="66100003", balance=5000.0, currency="EGP")
    account_name = app_client.get(f"/api/finance/accounts/{account}", cookies=admin_cookies).json()["account_name"]
    with get_db_context() as db:
        category = db.query(TransactionCategoryDB).filter(TransactionCategoryDB.is_active == True).first().name  # noqa: E712

    def row(n, vendor, tax_status, paid=True):
        data = {"row_ref": f"T-{n}", "source_file": f"t{n}.pdf", "vendor_name": vendor, "bill_number": f"IMP-TAX-{n}",
                "issue_date": f"2023-03-0{n}", "due_date": f"2023-03-0{n}", "currency": "EGP", "category": category,
                "total_amount": f"{100 + n}.00", "description": "Hosting", "tax_status": tax_status,
                "paid_date": "", "paid_from_account": ""}
        if paid:
            data.update(paid_date="2023-03-09", paid_from_account=account_name)
        return data

    rows = [row(1, "Import Default Co", "Non-taxable"), row(2, "Import Default Co", ""),
            row(3, "Miscellaneous Import Blank Co", ""), row(4, "Miscellaneous Import Blank Co", "maybe", paid=False)]
    files = {f"t{n}.pdf": text_pdf("Import", f"IMP-TAX-{n}", 100.0 + n) for n in range(1, 5)}
    report = app_client.post(
        "/api/finance/imports/bills",
        files={"manifest": ("manifest.csv", io.BytesIO(manifest_csv("bills", rows)), "text/csv"),
               "archive": ("package.zip", io.BytesIO(build_zip(files)), "application/zip")},
        data={"confirm_posting": "true"}, cookies=admin_cookies,
    )
    assert report.status_code in (200, 201), report.text
    body = report.json()
    assert "tax_status_unknown" in [f["code"] for f in body["rows"][3]["findings"]], body["rows"][3]

    with get_db_context() as db:
        found = {b.id: b.tax_status for b in db.query(BillDB).all()}
    assert [found[r["created_id"]] for r in body["rows"]] == ["non_taxable", "taxable", None, None]


def test_subscription_bill_takes_the_vendor_default_and_is_never_blocked(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import BillDB, SubscriptionDB
    from finance.repositories.subscriptions_repository import SubscriptionsRepository
    from finance.schemas import SubscriptionChargeCreate

    for default in ("non_taxable", None):
        vid = _vendor(app_client, admin_cookies, default)
        with get_db_context() as db:
            sub = SubscriptionDB(vendor_id=vid, name=f"Tax SaaS {vid}", amount=50.0, currency="EGP", billing_cycle="monthly",
                                 next_renewal_date="2026-11-01", is_active=True, auto_generate_bill=True)
            db.add(sub)
            db.commit()
            sub_id = sub.id
        with get_db_context() as db:
            charge = SubscriptionsRepository(db).create_charge(
                SubscriptionChargeCreate(subscription_id=sub_id, billing_date="2026-10-01", amount=50.0, currency="EGP"),
                created_by="tester",
            )
            assert db.query(BillDB).filter(BillDB.id == charge.linked_bill_id).one().tax_status == default


# ── Migration 0086 ──────────────────────────────────────────────────────────
def _load_migration():
    path = os.path.join(BE_DIR, "migrations", "versions", "0086_bill_tax_status.py")
    spec = importlib.util.spec_from_file_location("mig_0086", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_migration_adds_empty_columns_and_runs_down(tmp_path):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE finance_bills (id INTEGER PRIMARY KEY)"))
        conn.execute(sa.text("CREATE TABLE finance_vendors (id INTEGER PRIMARY KEY)"))
        conn.execute(sa.text("INSERT INTO finance_bills (id) VALUES (1)"))
    mod = _load_migration()

    def run(step):
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                step()

    run(mod.upgrade)
    run(mod.upgrade)  # idempotent
    with engine.begin() as conn:
        assert conn.execute(sa.text("SELECT tax_status FROM finance_bills")).scalar() is None  # no backfill
        conn.execute(sa.text("UPDATE finance_bills SET tax_status = 'taxable'"))
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            conn.execute(sa.text("UPDATE finance_bills SET tax_status = 'maybe'"))
    run(mod.downgrade)
    assert "tax_status" not in [c["name"] for c in sa.inspect(engine).get_columns("finance_bills")]
    assert "default_tax_status" not in [c["name"] for c in sa.inspect(engine).get_columns("finance_vendors")]
    engine.dispose()


def test_only_egp_bills_have_a_tax_status(app_client, admin_cookies):
    vid = _vendor(app_client, admin_cookies, "taxable")
    r = app_client.post(BILLS, json=_payload(vid, currency="USD"), cookies=admin_cookies)
    assert r.status_code == 201, r.text  # not required, and the vendor default is not applied
    usd = r.json()
    assert usd["status"] == "approved" and usd["tax_status"] is None

    refused = app_client.put(f"{BILLS}/{usd['id']}", json={"tax_status": "taxable"}, cookies=admin_cookies)
    assert refused.status_code == 400 and "EGP" in refused.text, refused.text
    missing = app_client.get(BILLS, params={"tax_status": "missing"}, cookies=admin_cookies).json()
    assert usd["id"] not in [b["id"] for b in missing]

    egp = app_client.post(BILLS, json=_payload(vid), cookies=admin_cookies).json()
    changed = app_client.put(f"{BILLS}/{egp['id']}", json={"currency": "USD", "tax_status": None}, cookies=admin_cookies)
    assert changed.status_code == 200 and changed.json()["tax_status"] is None, changed.text


def test_migration_0088_clears_the_value_on_other_currencies():
    path = os.path.join(BE_DIR, "migrations", "versions", "0088_tax_status_egp_only.py")
    spec = importlib.util.spec_from_file_location("migration_0088", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "0087_voucher_numbers_2025"

    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE finance_bills (id INTEGER, currency TEXT, tax_status TEXT)"))
        conn.execute(sa.text("INSERT INTO finance_bills VALUES (1, 'EGP', 'taxable'), (2, 'USD', 'taxable'), (3, 'EUR', 'non_taxable')"))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        rows = conn.execute(sa.text("SELECT id, tax_status FROM finance_bills ORDER BY id")).fetchall()
    assert [tuple(r) for r in rows] == [(1, "taxable"), (2, None), (3, None)]
