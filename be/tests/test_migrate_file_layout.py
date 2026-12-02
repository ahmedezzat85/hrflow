"""
be/tests/test_migrate_file_layout.py
Unit and integration tests for F4 file layout migration tool (scripts/migrate_file_layout.py).
"""
import os
import sys
import pytest

# Ensure scripts/ is accessible
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import file_layout
from migrate_file_layout import FileMigrator, _compute_sha256
from finance.models import BillDB, VendorDB, FinanceAttachmentDB, FinanceChequeDB, FinanceBankAccountDB
from models_db import EmployeeDB, EmployeeDocumentDB, CompanyDocumentDB, SalaryPaymentDocDB
from db import get_db_context


@pytest.fixture
def db_session(app_client):
    with get_db_context() as session:
        yield session


def test_dry_run_leaves_files_untouched_and_reports_pending(db_session, monkeypatch, tmp_path):
    root = tmp_path / "files_root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))

    # Create legacy file in legacy uploads directory
    legacy_dir = tmp_path / "legacy_bills"
    monkeypatch.setenv("BILL_UPLOADS_DIR", str(legacy_dir))
    legacy_dir.mkdir()
    legacy_file = legacy_dir / "old_bill_123.pdf"
    content = b"%PDF-1.4 dummy bill content for dry run"
    legacy_file.write_bytes(content)

    # Create DB record pointing to legacy file
    vendor = VendorDB(name="Acme Corp", category="Software")
    db_session.add(vendor)
    db_session.flush()

    bill = BillDB(
        bill_number="BILL-DRY-01",
        vendor_id=vendor.id,
        issue_date="2026-04-10",
        due_date="2026-05-10",
        currency="USD",
        total=100.0,
        status="approved",
        attachment_url=str(legacy_file),
        attachment_name="old_bill_123.pdf",
    )
    db_session.add(bill)
    db_session.commit()

    migrator = FileMigrator(root=str(root), apply=False)
    summary = migrator.run_migrations(db_session)

    assert summary.get("dry_run_pending") == 1

    # In dry run, DB record must NOT be updated
    db_session.refresh(bill)
    assert bill.attachment_url == str(legacy_file)

    # Legacy file must still exist
    assert legacy_file.exists()

    # Target path under root must NOT exist yet
    expected_ref = file_layout.build_ref("bill", date="2026-04-10", bill_id=bill.id, bill_number="BILL-DRY-01", vendor_slug="Acme Corp", ext="pdf")
    target_path = root / expected_ref
    assert not target_path.exists()


def test_apply_migration_moves_file_verifies_sha256_and_updates_db(db_session, monkeypatch, tmp_path):
    root = tmp_path / "files_root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))

    # Create legacy file
    legacy_dir = tmp_path / "legacy_bills"
    monkeypatch.setenv("BILL_UPLOADS_DIR", str(legacy_dir))
    legacy_dir.mkdir()
    legacy_file = legacy_dir / "old_bill_apply.pdf"
    content = b"%PDF-1.4 real migration content with unique hash"
    legacy_file.write_bytes(content)
    orig_sha = _compute_sha256(str(legacy_file))

    vendor = VendorDB(name="Vercel", category="Hosting")
    db_session.add(vendor)
    db_session.flush()

    bill = BillDB(
        bill_number="BILL-APPLY-01",
        vendor_id=vendor.id,
        issue_date="2026-05-15",
        due_date="2026-06-15",
        currency="USD",
        total=250.0,
        status="approved",
        attachment_url=str(legacy_file),
        attachment_name="old_bill_apply.pdf",
    )
    db_session.add(bill)
    db_session.commit()

    migrator = FileMigrator(root=str(root), apply=True)
    summary = migrator.run_migrations(db_session)

    assert summary.get("migrated") == 1

    # DB record must now have relative layout-v1 ref
    db_session.refresh(bill)
    expected_ref = file_layout.build_ref("bill", date="2026-05-15", bill_id=bill.id, bill_number="BILL-APPLY-01", vendor_slug="Vercel", ext="pdf")
    assert bill.attachment_url == expected_ref

    # Target file must exist and match original SHA-256
    target_path = root / expected_ref
    assert target_path.exists()
    assert _compute_sha256(str(target_path)) == orig_sha

    # Legacy file must have been deleted
    assert not legacy_file.exists()


def test_idempotent_rerun_reports_already_migrated(db_session, monkeypatch, tmp_path):
    root = tmp_path / "files_root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))

    # Set up already migrated bill
    ref = file_layout.build_ref("bill", date="2026-06-01", bill_id=99, bill_number="BILL-AWS-01", vendor_slug="AWS", ext="pdf")
    target_path = root / ref
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_bytes(b"AWS invoice content")

    vendor = VendorDB(name="AWS", category="Cloud")
    db_session.add(vendor)
    db_session.flush()

    bill = BillDB(
        id=99,
        bill_number="BILL-AWS-01",
        vendor_id=vendor.id,
        issue_date="2026-06-01",
        due_date="2026-07-01",
        currency="USD",
        total=500.0,
        status="approved",
        attachment_url=ref,
        attachment_name="bill.pdf",
    )
    db_session.add(bill)
    db_session.commit()

    migrator = FileMigrator(root=str(root), apply=True)
    summary = migrator.run_migrations(db_session)

    assert summary.get("already_migrated") == 1
    assert summary.get("migrated", 0) == 0


def test_missing_disk_file_reported_without_crashing(db_session, monkeypatch, tmp_path):
    root = tmp_path / "files_root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))

    vendor = VendorDB(name="Ghost Vendor", category="Unknown")
    db_session.add(vendor)
    db_session.flush()

    bill = BillDB(
        bill_number="BILL-GHOST-01",
        vendor_id=vendor.id,
        issue_date="2026-07-01",
        due_date="2026-08-01",
        currency="USD",
        total=50.0,
        status="draft",
        attachment_url="/non/existent/path/to/ghost.pdf",
        attachment_name="ghost.pdf",
    )
    db_session.add(bill)
    db_session.commit()

    migrator = FileMigrator(root=str(root), apply=True)
    summary = migrator.run_migrations(db_session)

    assert summary.get("missing_disk_file") == 1


def test_scan_orphans_detects_untracked_files_without_deleting(db_session, monkeypatch, tmp_path):
    root = tmp_path / "files_root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))

    # Create an orphan file under root
    orphan_dir = root / "untracked_folder"
    orphan_dir.mkdir()
    orphan_file = orphan_dir / "random_orphan.pdf"
    orphan_file.write_bytes(b"orphan data")

    migrator = FileMigrator(root=str(root), apply=True)
    # Run migrations first so known refs are populated
    migrator.run_migrations(db_session)
    orphan_count = migrator.scan_orphans()

    assert orphan_count >= 1
    assert any(r["status"] == "orphan_disk_file" and "random_orphan.pdf" in r["old_ref"] for r in migrator.report_rows)
    # Crucial rule: orphan file must NOT be deleted
    assert orphan_file.exists()


def test_csv_report_generation(db_session, monkeypatch, tmp_path):
    root = tmp_path / "files_root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))

    migrator = FileMigrator(root=str(root), apply=False)
    migrator.record("TestEntity", "1", "old/path", "new/path", "dry_run_pending", sha256="abc123sha")

    report_path = tmp_path / "audit_report.csv"
    generated_path = migrator.write_csv_report(str(report_path))

    assert os.path.exists(generated_path)
    content = report_path.read_text(encoding="utf-8")
    assert "entity_type,entity_id,old_ref,new_ref,status,sha256,error" in content
    assert "TestEntity,1,old/path,new/path,dry_run_pending,abc123sha" in content


# ── Subscription documents and bill numbers (DOC-ID-1 slice 6, Part E) ───────────────────────────────────────
def _settled_subscription_bill(app_client, admin_cookies, book, name):
    """A subscription charge settled by an Already paid bill; returns (subscription, charge, bill_id)."""
    from test_finance_books import _account
    from test_finance_subscriptions_v2 import _sub, _charges, S

    acc = _account(app_client, admin_cookies, f"{name} Acc", "USD", book=book, opening=5000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1, name=name)
    app_client.get(S, cookies=admin_cookies)
    ch = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"]), key=lambda c: c["billing_date"])[0]
    body = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "already_paid_bill", "amount": 100.0}, cookies=admin_cookies).json()
    return sub, ch, body["linked_bill_id"]


def _old_state(db, bill_id, charge, sub, legacy_file, bill_copy_ref, bill_copy_bytes, root):
    """Rewrite the bill and charge into how the data looked before slice 5: old SUB number, flat legacy proof, bill copy."""
    bill = db.query(BillDB).filter(BillDB.id == bill_id).one()
    bill.bill_number = f"SUB-{sub['id']}-{sub['name'].replace(' ', '_')}-{charge['billing_date'].replace('-', '')}"
    att = FinanceAttachmentDB(
        subscription_charge_id=charge["id"], file_name="receipt.pdf", file_size=len(legacy_file.read_bytes()),
        mime_type="application/pdf", storage_ref=str(legacy_file), uploaded_by="t@x.test",
    )
    db.add(att)
    (root / bill_copy_ref).parent.mkdir(parents=True, exist_ok=True)
    (root / bill_copy_ref).write_bytes(bill_copy_bytes)
    bill.attachment_url = bill_copy_ref
    bill.attachment_name = "receipt.pdf"
    bill.file_fingerprint = "fingerprint-kept"
    db.commit()
    return att.id


def test_subscription_migration_moves_documents_removes_the_copy_and_renames_the_number(app_client, admin_cookies, monkeypatch, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    monkeypatch.setenv("FINANCE_UPLOADS_DIR", str(legacy))
    sub, ch, bill_id = _settled_subscription_bill(app_client, admin_cookies, "overseas", "Google Cloud")
    content = b"%PDF-1.4 same document in two places"
    legacy_file = legacy / "0123abcd_receipt.pdf"
    legacy_file.write_bytes(content)
    year, month = ch["billing_date"][:4], ch["billing_date"][5:7]
    copy_ref = f"finance/{year}/bills/{year}-{month}/bill-{bill_id}__vendor.pdf"

    with get_db_context() as db:
        att_id = _old_state(db, bill_id, ch, sub, legacy_file, copy_ref, content, root)

        # dry run changes nothing
        dry = FileMigrator(root=str(root), apply=False)
        dry.run_migrations(db, only="subscriptions")
        assert {r["entity_type"] for r in dry.report_rows} >= {"SubscriptionDocument", "BillDuplicate", "BillNumber"}
        assert legacy_file.exists() and (root / copy_ref).exists()
        assert db.query(BillDB).filter(BillDB.id == bill_id).one().bill_number.startswith(f"SUB-{sub['id']}-")

        live = FileMigrator(root=str(root), apply=True)
        live.run_migrations(db, only="subscriptions")
        statuses = {(r["entity_type"], r["status"]) for r in live.report_rows}
        assert ("SubscriptionDocument", "migrated") in statuses
        assert ("BillDuplicate", "duplicate_removed") in statuses
        assert ("BillNumber", "migrated") in statuses

        db.expire_all()
        att = db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.id == att_id).one()
        mon = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][int(month) - 1]
        assert att.storage_ref == f"finance/{year}/subscriptions/{sub['id']}-google-cloud/SUB-GOOGLECLOUD-{month}-{mon}-{year}.pdf"
        assert (root / att.storage_ref).read_bytes() == content and not legacy_file.exists()
        bill = db.query(BillDB).filter(BillDB.id == bill_id).one()
        assert bill.bill_number == f"SUB-GOOGLECLOUD-{year}-{month}"
        assert bill.attachment_url is None and bill.file_fingerprint == "fingerprint-kept"
        assert not (root / copy_ref).exists()

        # a second run finds nothing left to do
        again = FileMigrator(root=str(root), apply=True)
        again.run_migrations(db, only="subscriptions")
        assert not [r for r in again.report_rows if r["status"] in ("migrated", "duplicate_removed", "dry_run_pending", "error")]


def test_subscription_migration_keeps_a_bill_file_that_differs_and_never_overwrites(app_client, admin_cookies, monkeypatch, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    monkeypatch.setenv("FINANCE_UPLOADS_DIR", str(legacy))
    sub, ch, bill_id = _settled_subscription_bill(app_client, admin_cookies, "overseas", "Mongo DB")
    legacy_file = legacy / "aa_receipt.pdf"
    legacy_file.write_bytes(b"%PDF-1.4 proof")
    year, month = ch["billing_date"][:4], ch["billing_date"][5:7]
    copy_ref = f"finance/{year}/bills/{year}-{month}/bill-{bill_id}__vendor.pdf"
    mon = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"][int(month) - 1]
    target = root / f"finance/{year}/subscriptions/{sub['id']}-mongo-db/SUB-MONGODB-{month}-{mon}-{year}.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"an unrelated file already on disk")  # not owned by any database row

    with get_db_context() as db:
        att_id = _old_state(db, bill_id, ch, sub, legacy_file, copy_ref, b"%PDF-1.4 a different bill file", root)
        live = FileMigrator(root=str(root), apply=True)
        live.run_migrations(db, only="subscriptions")
        statuses = {(r["entity_type"], r["status"]) for r in live.report_rows}
        assert ("BillDuplicate", "duplicate_differs_kept") in statuses
        db.expire_all()
        att = db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.id == att_id).one()
        assert att.storage_ref.endswith("_2.pdf") and (root / att.storage_ref).read_bytes() == b"%PDF-1.4 proof"
        assert target.read_bytes() == b"an unrelated file already on disk"  # not overwritten
        assert db.query(BillDB).filter(BillDB.id == bill_id).one().attachment_url == copy_ref  # kept


def test_subscription_migration_leaves_the_old_number_of_a_local_paid_bill(app_client, admin_cookies, monkeypatch, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))
    sub, ch, bill_id = _settled_subscription_bill(app_client, admin_cookies, "local", "Local Tool")
    with get_db_context() as db:
        bill = db.query(BillDB).filter(BillDB.id == bill_id).one()
        old = f"SUB-{sub['id']}-Local_Tool-{ch['billing_date'].replace('-', '')}"
        bill.bill_number = old
        db.commit()
        live = FileMigrator(root=str(root), apply=True)
        live.run_migrations(db, only="subscriptions")
        assert ("BillNumber", "local_paid_old_number_kept") in {(r["entity_type"], r["status"]) for r in live.report_rows}
        db.expire_all()
        assert db.query(BillDB).filter(BillDB.id == bill_id).one().bill_number == old


# ── Cheques, statements, sales invoices and bills (DOC-ID-1 slice 4) ─────────────────────────────────────────
def _finance_fixture(db):
    from finance.models import BankStatementImportDB, CustomerDB, SalesInvoiceDB

    acc = FinanceBankAccountDB(account_name="Main", bank_name="Arab Bank", account_number="111", currency="EGP")
    db.add(acc)
    cust = CustomerDB(name="Edusoft")
    db.add(cust)
    db.flush()
    chq = FinanceChequeDB(cheque_number="0127295", account_id=acc.id, issue_date="2026-01-26", amount=100.0, payee="X", fiscal_year=2026, currency="EGP")
    st = BankStatementImportDB(account_id=acc.id, period_month="2026-01")
    inv = SalesInvoiceDB(customer_id=cust.id, invoice_number="25060002", issue_date="2026-04-02", due_date="2026-05-02")
    db.add_all([chq, st, inv])
    db.flush()
    return acc, chq, st, inv


def test_migrates_cheque_statement_and_invoice_scans_to_the_new_names(db_session, monkeypatch, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))
    monkeypatch.setenv("FINANCE_UPLOADS_DIR", str(legacy))
    acc, chq, st, inv = _finance_fixture(db_session)
    files = {"front.jpg": b"front scan", "back.jpg": b"back scan", "stmt.pdf": b"statement", "inv.pdf": b"invoice scan"}
    for name, data in files.items():
        (legacy / name).write_bytes(data)
    rows = [
        FinanceAttachmentDB(cheque_id=chq.id, file_name="front.jpg", file_size=10, mime_type="image/jpeg", storage_ref=str(legacy / "front.jpg")),
        FinanceAttachmentDB(cheque_id=chq.id, file_name="back.jpg", file_size=9, mime_type="image/jpeg", storage_ref=str(legacy / "back.jpg")),
        FinanceAttachmentDB(statement_import_id=st.id, file_name="stmt.pdf", file_size=9, mime_type="application/pdf", storage_ref=str(legacy / "stmt.pdf")),
        FinanceAttachmentDB(sales_invoice_id=inv.id, file_name="inv.pdf", file_size=12, mime_type="application/pdf", storage_ref=str(legacy / "inv.pdf")),
    ]
    db_session.add_all(rows)
    db_session.commit()
    ids = [r.id for r in rows]

    dry = FileMigrator(root=str(root), apply=False)
    dry.run_migrations(db_session)
    planned = [r["new_ref"] for r in dry.report_rows if r["entity_type"] == "FinanceAttachmentDB"]
    assert len(planned) == 4 and len(set(planned)) == 4  # the two cheque scans do not plan the same name
    assert all((legacy / n).exists() for n in files)

    live = FileMigrator(root=str(root), apply=True)
    live.run_migrations(db_session)
    db_session.expire_all()
    refs = {i: db_session.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.id == i).one().storage_ref for i in ids}
    folder = f"finance/2026/cheques/{acc.id}-arab-bank-egp"
    assert refs[ids[0]] == f"{folder}/ARABBANK_CHQ_0127295_EGP_JAN-26-2026.jpg"
    assert refs[ids[1]] == f"{folder}/ARABBANK_CHQ_0127295_EGP_JAN-26-2026_2.jpg"
    assert refs[ids[2]] == f"finance/2026/statements/{acc.id}-arab-bank-egp/ARABBANK_STATEMENT_EGP_01-JAN-2026.pdf"
    assert refs[ids[3]] == "finance/2026/sales-invoices/2026-04/INV-25060002__edusoft.pdf"
    for i, name in zip(ids, files):
        assert (root / refs[i]).read_bytes() == files[name]
    assert not any((legacy / n).exists() for n in files)

    again = FileMigrator(root=str(root), apply=True)
    again.run_migrations(db_session)
    assert not [r for r in again.report_rows if r["status"] in ("migrated", "dry_run_pending", "error")]


def test_bill_file_takes_its_bill_id_and_a_subscription_bill_is_left_to_its_own_pass(db_session, monkeypatch, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(root))
    monkeypatch.setenv("BILL_UPLOADS_DIR", str(legacy))
    (legacy / "a.pdf").write_bytes(b"ordinary bill")
    (legacy / "b.pdf").write_bytes(b"subscription bill copy")
    vendor = VendorDB(name="Acme Corp", category="Software")
    db_session.add(vendor)
    db_session.flush()
    ordinary = BillDB(bill_number="BILL-2026-0007", vendor_id=vendor.id, issue_date="2026-03-05", due_date="2026-04-05", currency="USD",
                      total=10.0, status="approved", attachment_url=str(legacy / "a.pdf"), attachment_name="a.pdf")
    subscription = BillDB(bill_number="SUB-GITHUB-2026-03", vendor_id=vendor.id, issue_date="2026-03-05", due_date="2026-03-05", currency="USD",
                          total=10.0, status="paid", attachment_url=str(legacy / "b.pdf"), attachment_name="b.pdf")
    db_session.add_all([ordinary, subscription])
    db_session.flush()
    from finance.models import SubscriptionChargeDB, SubscriptionDB
    sub = SubscriptionDB(vendor_id=vendor.id, name="GitHub", amount=10.0, currency="USD", billing_cycle="monthly", next_renewal_date="2026-04-05")
    db_session.add(sub)
    db_session.flush()
    db_session.add(SubscriptionChargeDB(subscription_id=sub.id, billing_date="2026-03-05", amount=10.0, currency="USD", status="settled", linked_bill_id=subscription.id))
    db_session.commit()

    FileMigrator(root=str(root), apply=True).run_migrations(db_session)
    db_session.expire_all()
    assert db_session.query(BillDB).filter(BillDB.id == ordinary.id).one().attachment_url == "finance/2026/bills/2026-03/BILL-2026-0007.pdf"
    assert (root / "finance/2026/bills/2026-03/BILL-2026-0007.pdf").read_bytes() == b"ordinary bill"
    # the subscription bill's file is not renamed into the bills folder
    assert db_session.query(BillDB).filter(BillDB.id == subscription.id).one().attachment_url == str(legacy / "b.pdf")
    assert (legacy / "b.pdf").exists()
