#!/usr/bin/env python3
"""
scripts/migrate_file_layout.py
Migration CLI for File-Storage Root and Folder Layout (F4 / Plan §4.4).

Moves existing files from legacy paths to layout-v1 relative refs, updates database
records atomically, logs orphan files, and produces an audit CSV report.

Safety features:
- Dry-run by default (--apply required to write).
- Copy -> SHA-256 verify -> update DB record -> remove old file.
- Idempotent: skips records already at target paths.
- Reports missing files and orphan files without destructive actions.
"""
import argparse
import csv
import datetime
import hashlib
import os
import re
import sys
from typing import Dict, List, Optional, Set, Tuple

# Ensure be/ is in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
BE_DIR = os.path.join(REPO_ROOT, "be")
if BE_DIR not in sys.path:
    sys.path.insert(0, BE_DIR)

import file_layout
from config import Config
from finance import books
from finance.services import subscription_docs
from finance.services.attachment_refs import ref_taken_by_other
from db import get_db_context
from models_db import (
    EmployeeDB,
    EmployeeDocumentDB,
    CompanyDocumentDB,
    SalaryPaymentDocDB,
)
from finance.models import (
    BillDB,
    FinanceChequeDB,
    FinanceAttachmentDB,
    FinanceBankAccountDB,
    SubscriptionChargeDB,
    AccountBalanceCheckpointDB,
    BankStatementImportDB,
    LedgerTransactionDB,
    VendorDB,
    SalesInvoiceDB,
    CustomerDB,
)


def _compute_sha256(filepath: str) -> str:
    hasher = hashlib.sha256()
    with open(filepath, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


class FileMigrator:
    def __init__(self, root: Optional[str] = None, apply: bool = False, verbose: bool = False):
        self.root = os.path.abspath(root or file_layout.get_files_root())
        self.apply = apply
        self.verbose = verbose
        self.report_rows: List[Dict[str, str]] = []
        self.all_db_refs: Set[str] = set()
        self._planned_refs: Set[str] = set()  # target refs chosen earlier in this run (a dry run writes nothing yet)

    def log(self, msg: str):
        if self.verbose:
            print(msg)

    def record(self, entity_type: str, entity_id: str, old_ref: str, new_ref: str, status: str, sha256: str = "", error: str = ""):
        row = {
            "entity_type": entity_type,
            "entity_id": str(entity_id),
            "old_ref": old_ref or "",
            "new_ref": new_ref or "",
            "status": status,
            "sha256": sha256 or "",
            "error": error or "",
        }
        self.report_rows.append(row)
        if self.verbose or status not in ("already_migrated",):
            prefix = "[APPLY]" if self.apply else "[DRY-RUN]"
            print(f"{prefix} {entity_type} #{entity_id}: {status} (old='{old_ref}' -> new='{new_ref}') {error}")

    def migrate_single_record(
        self,
        entity_type: str,
        entity_id: str,
        old_ref: Optional[str],
        new_ref: str,
        db_updater_fn,
    ):
        clean_old = (old_ref or "").strip()
        if not clean_old:
            self.record(entity_type, entity_id, clean_old, new_ref, "empty_ref")
            return

        self.all_db_refs.add(clean_old)
        self.all_db_refs.add(new_ref)

        norm_old = clean_old.replace("\\", "/").lstrip("/")
        norm_new = new_ref.replace("\\", "/").lstrip("/")

        # Check if already migrated
        new_path = os.path.join(self.root, os.path.normpath(norm_new))
        if norm_old == norm_new and os.path.isfile(new_path):
            sha = _compute_sha256(new_path)
            self.record(entity_type, entity_id, clean_old, new_ref, "already_migrated", sha256=sha)
            return

        # Locate old file on disk
        old_path = None
        try:
            old_path = file_layout.resolve_path(clean_old, root=self.root, must_exist=True)
        except (FileNotFoundError, ValueError):
            old_path = None

        if not old_path or not os.path.isfile(old_path):
            self.record(entity_type, entity_id, clean_old, new_ref, "missing_disk_file", error="File not found at legacy path")
            return

        old_sha = _compute_sha256(old_path)

        if not self.apply:
            self.record(entity_type, entity_id, clean_old, new_ref, "dry_run_pending", sha256=old_sha)
            return

        # Perform migration safely
        try:
            with open(old_path, "rb") as fh:
                content = fh.read()

            file_layout.save_file(content, new_ref, root=self.root)
            new_sha = _compute_sha256(new_path)

            if old_sha != new_sha:
                if os.path.exists(new_path):
                    os.remove(new_path)
                self.record(entity_type, entity_id, clean_old, new_ref, "error", error=f"SHA-256 mismatch: old={old_sha} new={new_sha}")
                return

            # Update DB
            db_updater_fn(new_ref)

            # Remove old file if it differs from new path
            if os.path.abspath(old_path) != os.path.abspath(new_path):
                try:
                    os.remove(old_path)
                except OSError as err:
                    self.log(f"Warning: could not remove old file '{old_path}': {err}")

            self.record(entity_type, entity_id, clean_old, new_ref, "migrated", sha256=new_sha)

        except Exception as exc:
            self.record(entity_type, entity_id, clean_old, new_ref, "error", error=str(exc))

    # ------------------------------------------------------------------
    # Subscription documents and bill numbers (DOC-ID-1 slice 6, Part E)
    # ------------------------------------------------------------------
    OLD_SUBSCRIPTION_NUMBER = re.compile(r"^SUB-\d+-.+-\d{8}$")  # SUB-<id>-<Name_With_Underscores>-<yyyymmdd>

    def _same_file(self, a: str, b: str) -> bool:
        try:
            return os.path.samefile(a, b)
        except OSError:
            return os.path.abspath(a) == os.path.abspath(b)

    def _free_ref(self, db, new_ref: str, current_ref: Optional[str], att_id: Optional[int] = None) -> str:
        """The target ref for a file: `new_ref`, or with _2, _3 when another attachment row, another file already on
        disk or an earlier file of this run uses the name. A migration never overwrites and never shares a file."""
        try:
            own_path = file_layout.resolve_path(current_ref, root=self.root, must_exist=True) if current_ref else None
        except (FileNotFoundError, ValueError):
            own_path = None
        owned_by_other = ref_taken_by_other(db, att_id) if att_id is not None else (lambda r: False)

        def taken(ref: str) -> bool:
            if ref in self._planned_refs or owned_by_other(ref):
                return True
            target = os.path.join(self.root, os.path.normpath(ref))
            return os.path.exists(target) and not (own_path and self._same_file(own_path, target))

        chosen = file_layout.dedupe_ref(new_ref, taken)
        self._planned_refs.add(chosen)
        return chosen

    def run_subscription_migration(self, db) -> None:
        """Three passes, in this order: (1) every subscription charge document goes to its new name in the subscription
        folder, including the older flat <uuid>_<name> files; (2) a bill file that is a copy of its charge's document is
        removed; (3) the old SUB-<id>-... bill numbers of overseas-paid charges get the new SUB-<NAME>-<YYYY>-<MM>."""
        self._subscription_documents(db)
        self._subscription_duplicate_bill_files(db)
        self._subscription_bill_numbers(db)

    def _subscription_documents(self, db) -> None:
        atts = (
            db.query(FinanceAttachmentDB)
            .filter(
                FinanceAttachmentDB.subscription_charge_id.isnot(None),
                FinanceAttachmentDB.storage_ref.isnot(None),
                FinanceAttachmentDB.storage_ref != "",
                FinanceAttachmentDB.storage_ref != "pending",
            )
            .order_by(FinanceAttachmentDB.id.asc())
            .all()
        )
        for a in atts:
            charge = a.subscription_charge
            sub = charge.subscription if charge else None
            if sub is None:
                self.record("FinanceAttachmentDB", str(a.id), a.storage_ref, "", "skipped", error="charge or subscription missing")
                continue
            ext = os.path.splitext(a.file_name or a.storage_ref)[1].lstrip(".") or "pdf"
            new_ref = subscription_docs.proof_ref(db, sub, charge.billing_date, a.id, ext)
            new_ref = self._free_ref(db, new_ref, a.storage_ref, att_id=a.id)

            def _update_att(r, att=a):
                att.storage_ref = r
                db.commit()

            self.migrate_single_record("SubscriptionDocument", str(a.id), a.storage_ref, new_ref, _update_att)

    def _subscription_duplicate_bill_files(self, db) -> None:
        """Before the single-copy rule, an imported subscription document was stored twice: as the bill file and as the
        charge's proof. A bill file with the same SHA-256 as one of its charge's documents is removed; a different file
        is kept and reported."""
        charges = db.query(SubscriptionChargeDB).filter(SubscriptionChargeDB.linked_bill_id.isnot(None)).all()
        for charge in charges:
            bill = charge.linked_bill
            if bill is None or not bill.attachment_url:
                continue
            old_ref = bill.attachment_url
            try:
                bill_path = file_layout.resolve_path(old_ref, root=self.root, must_exist=True)
            except (FileNotFoundError, ValueError):
                self.record("BillDuplicate", str(bill.id), old_ref, "", "missing_disk_file", error="Bill file not found")
                continue
            bill_sha = _compute_sha256(bill_path)
            proofs = []
            for p in charge.attachments:
                if not p.storage_ref or p.storage_ref == "pending":
                    continue
                try:
                    proof_path = file_layout.resolve_path(p.storage_ref, root=self.root, must_exist=True)
                except (FileNotFoundError, ValueError):
                    continue
                proofs.append(proof_path)
            if not proofs:
                self.record("BillDuplicate", str(bill.id), old_ref, "", "bill_file_no_proof", sha256=bill_sha,
                            error="The charge has no document of its own; the bill file is kept")
                continue
            twin = next((pp for pp in proofs if _compute_sha256(pp) == bill_sha), None)
            if twin is None:
                self.record("BillDuplicate", str(bill.id), old_ref, "", "duplicate_differs_kept", sha256=bill_sha,
                            error="The bill file differs from the charge's document; both are kept")
                continue
            if self._same_file(bill_path, twin):
                continue
            if not self.apply:
                self.record("BillDuplicate", str(bill.id), old_ref, "", "dry_run_pending", sha256=bill_sha,
                            error="Copy of the charge's document; would be removed")
                continue
            try:
                bill.scan = None  # the bill keeps its file_fingerprint (duplicate detection)
                db.commit()
                file_layout.delete_file(old_ref, root=self.root)
                self.record("BillDuplicate", str(bill.id), old_ref, "", "duplicate_removed", sha256=bill_sha)
            except Exception as exc:
                db.rollback()
                self.record("BillDuplicate", str(bill.id), old_ref, "", "error", error=str(exc))

    def _subscription_bill_numbers(self, db) -> None:
        paying_account = books.bill_account_map(db)
        taken_in_preview: Set[str] = set()
        bills = (
            db.query(BillDB, SubscriptionChargeDB)
            .join(SubscriptionChargeDB, SubscriptionChargeDB.linked_bill_id == BillDB.id)
            .order_by(BillDB.id.asc())
            .all()
        )
        for bill, charge in bills:
            old = bill.bill_number or ""
            if not self.OLD_SUBSCRIPTION_NUMBER.match(old):
                continue
            sub = charge.subscription
            if sub is None:
                self.record("BillNumber", str(bill.id), old, "", "skipped", error="subscription missing")
                continue
            if not subscription_docs.is_overseas_account(db, paying_account.get(bill.id)):
                self.record("BillNumber", str(bill.id), old, "", "local_paid_old_number_kept",
                            error="Paid from a Local account: it needs a BILL ID, not a SUB- number; left unchanged")
                continue
            new = subscription_docs.free_subscription_bill_number(db, sub.id, sub.name, charge.billing_date)
            n = 2
            while new in taken_in_preview and n < 50:  # dry run: numbers not written yet
                new = subscription_docs.subscription_bill_number(sub.id, sub.name, charge.billing_date, suffix=n)
                n += 1
            taken_in_preview.add(new)
            if not self.apply:
                self.record("BillNumber", str(bill.id), old, new, "dry_run_pending")
                continue
            try:
                bill.bill_number = new
                db.commit()
                self.record("BillNumber", str(bill.id), old, new, "migrated")
            except Exception as exc:
                db.rollback()
                self.record("BillNumber", str(bill.id), old, new, "error", error=str(exc))

    def run_migrations(self, db, only: Optional[str] = None) -> Dict[str, int]:
        file_layout.ensure_meta(self.root)

        if only == "subscriptions":
            self.run_subscription_migration(db)
            return self.get_summary()

        # 1. Finance Bills: BILL-<YYYY>-<nnnn>.<ext> (bill-<id>__<vendor> while a bill has no ID). The file of a subscription
        # charge's bill is left to the subscription pass (it is a copy of the charge's document, or kept as it is).
        sub_bill_ids = {bid for (bid,) in db.query(SubscriptionChargeDB.linked_bill_id).filter(SubscriptionChargeDB.linked_bill_id.isnot(None)).all()}
        bills = db.query(BillDB).filter(BillDB.scan.has(FinanceAttachmentDB.storage_ref != "")).all()
        for b in bills:
            if b.id in sub_bill_ids:
                continue
            vendor_name = b.vendor.name if b.vendor else (b.suggested_vendor_name or "vendor")
            clean_name = b.attachment_name or b.attachment_url or "bill.pdf"
            ext = os.path.splitext(clean_name)[1].lstrip(".") or "pdf"
            new_ref = file_layout.build_ref(
                "bill",
                date=b.issue_date or b.created_at,
                bill_id=b.id,
                bill_number=b.bill_number,
                vendor_slug=vendor_name,
                ext=ext,
            )
            new_ref = self._free_ref(db, new_ref, b.attachment_url, att_id=b.scan.id if b.scan is not None else None)

            def _update_bill(r, bill=b):
                bill.attachment_url = r
                db.commit()

            self.migrate_single_record("BillDB", str(b.id), b.attachment_url, new_ref, _update_bill)

        # 2. Finance Attachments
        atts = db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.bill_id.is_(None), FinanceAttachmentDB.storage_ref.isnot(None), FinanceAttachmentDB.storage_ref != "", FinanceAttachmentDB.storage_ref != "pending").all()
        for a in atts:
            clean_name = a.file_name or a.storage_ref or "file.pdf"
            ext = os.path.splitext(clean_name)[1].lstrip(".") or "pdf"
            new_ref = None

            if a.cheque_id and a.cheque:
                chq = a.cheque
                acc = chq.account
                acc_folder = file_layout.build_account_folder(
                    account_id=acc.id if acc else chq.account_id,
                    bank_name=acc.bank_name if acc else None,
                    currency=acc.currency if acc else None,
                    account_name=acc.account_name if acc else None,
                )
                new_ref = file_layout.build_ref(
                    "cheque",
                    date=chq.issue_date,
                    account_folder=acc_folder,
                    cheque_number=chq.cheque_number,
                    bank_name=acc.bank_name if acc else None,
                    account_name=acc.account_name if acc else None,
                    currency=acc.currency if acc else chq.currency,
                    att_id=a.id,
                    ext=ext,
                )
            elif a.checkpoint_id:
                cp = db.query(AccountBalanceCheckpointDB).filter(AccountBalanceCheckpointDB.id == a.checkpoint_id).first()
                acc = cp.account if cp else None
                acc_folder = file_layout.build_account_folder(
                    account_id=acc.id if acc else (cp.account_id if cp else 0),
                    bank_name=acc.bank_name if acc else None,
                    currency=acc.currency if acc else None,
                    account_name=acc.account_name if acc else None,
                )
                new_ref = file_layout.build_ref(
                    "balance_checkpoint",
                    date=cp.date if cp else None,
                    account_folder=acc_folder,
                    checkpoint_id=cp.id if cp else a.checkpoint_id,
                    att_id=a.id,
                    ext=ext,
                )
            elif a.sales_invoice_id:
                inv = a.sales_invoice or db.query(SalesInvoiceDB).filter(SalesInvoiceDB.id == a.sales_invoice_id).first()
                cust_name = inv.customer.name if (inv and inv.customer) else "customer"
                new_ref = file_layout.build_ref(
                    "sales_invoice",
                    date=inv.issue_date if inv else None,
                    invoice_id=inv.id if inv else a.sales_invoice_id,
                    invoice_number=inv.invoice_number if inv else None,
                    customer_name=cust_name,
                    ext=ext,
                )
            elif a.ledger_transaction_id and a.ledger_transaction:
                tx = a.ledger_transaction
                new_ref = file_layout.build_ref(
                    "ledger_attachment",
                    date=tx.date or tx.created_at,
                    transaction_id=tx.id,
                    att_id=a.id,
                    ext=ext,
                )
            elif a.statement_import_id and a.statement_import:
                st = a.statement_import
                acc = db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == st.account_id).first()
                acc_folder = file_layout.build_account_folder(
                    account_id=acc.id if acc else st.account_id,
                    bank_name=acc.bank_name if acc else None,
                    currency=acc.currency if acc else None,
                    account_name=acc.account_name if acc else None,
                )
                new_ref = file_layout.build_ref(
                    "statement",
                    date=st.period_month,
                    account_folder=acc_folder,
                    period=st.period_month,
                    bank_name=acc.bank_name if acc else None,
                    account_name=acc.account_name if acc else None,
                    currency=acc.currency if acc else None,
                    att_id=a.id,
                    ext=ext,
                )
            elif a.subscription_charge_id:
                continue  # handled by run_subscription_migration (DOC-ID-1 Part E)
            elif a.import_batch_id:
                new_ref = file_layout.build_ref(
                    "import_batch",
                    batch_id=a.import_batch_id,
                    filename=a.file_name,
                    att_id=a.id,
                    ext=ext,
                )

            if new_ref:
                new_ref = self._free_ref(db, new_ref, a.storage_ref, att_id=a.id)

                def _update_att(r, att=a):
                    att.storage_ref = r
                    db.commit()

                self.migrate_single_record("FinanceAttachmentDB", str(a.id), a.storage_ref, new_ref, _update_att)

        # 3. Employee Documents
        emp_docs = db.query(EmployeeDocumentDB).filter(EmployeeDocumentDB.drive_file_id.isnot(None), EmployeeDocumentDB.drive_file_id != "").all()
        for ed in emp_docs:
            emp = ed.employee
            emp_name = emp.name if emp else "employee"
            new_ref = file_layout.build_ref(
                "employee_document",
                employee_id=ed.employee_id,
                employee_name=emp_name,
                filename=ed.name,
            )

            def _update_emp_doc(r, doc=ed):
                doc.drive_file_id = r
                db.commit()

            self.migrate_single_record("EmployeeDocumentDB", str(ed.id), ed.drive_file_id, new_ref, _update_emp_doc)

        # 4. Company Documents
        comp_docs = db.query(CompanyDocumentDB).filter(CompanyDocumentDB.drive_file_id.isnot(None), CompanyDocumentDB.drive_file_id != "").all()
        for cd in comp_docs:
            new_ref = file_layout.build_ref(
                "company_document",
                filename=cd.name,
            )

            def _update_comp_doc(r, doc=cd):
                doc.drive_file_id = r
                db.commit()

            self.migrate_single_record("CompanyDocumentDB", str(cd.id), cd.drive_file_id, new_ref, _update_comp_doc)

        # 5. Salary Payment Docs
        sal_docs = db.query(SalaryPaymentDocDB).filter(SalaryPaymentDocDB.drive_file_id.isnot(None), SalaryPaymentDocDB.drive_file_id != "").all()
        for sd in sal_docs:
            clean_name = sd.document_name or sd.drive_file_id or "doc.docx"
            ext = os.path.splitext(clean_name)[1].lstrip(".") or "docx"
            new_ref = file_layout.build_ref(
                "salary_payment_doc",
                year=sd.payment_year,
                month=sd.payment_month,
                doc_number=sd.invoice_number,
                filename=sd.document_name or None,  # the generated Invoice_<NAME>_<number> name, as the app stores it
                employee_id=sd.employee_id,
                employee_name=sd.employee_name,
                ext=ext,
            )
            old_docx_ref = sd.drive_file_id

            def _update_sal_doc(r, doc=sd):
                doc.drive_file_id = r
                db.commit()

            self.migrate_single_record("SalaryPaymentDocDB", str(sd.id), old_docx_ref, new_ref, _update_sal_doc)

            # The PDF next to the Word file has no database column: it lives in the month folder, the Word file in drafts/
            if ext.lower() == "docx":
                old_pdf = file_layout.pdf_ref_for_salary_doc_ref(old_docx_ref)
                try:
                    file_layout.resolve_path(old_pdf, root=self.root, must_exist=True)
                except (FileNotFoundError, ValueError):
                    continue
                new_pdf = self._free_ref(db, file_layout.pdf_ref_for_salary_doc_ref(new_ref), old_pdf)
                self.migrate_single_record("SalaryPaymentDocPdf", str(sd.id), old_pdf, new_pdf, lambda r: None)

        self.run_subscription_migration(db)
        return self.get_summary()

    def scan_orphans(self) -> int:
        """Finds files on disk under root that have no corresponding record in the database."""
        orphan_count = 0
        ignore_dirs = {"_meta", "_incoming", ".git", "__pycache__", ".pytest_cache"}

        for dirpath, dirnames, filenames in os.walk(self.root):
            rel_dir = os.path.relpath(dirpath, self.root)
            parts = rel_dir.replace("\\", "/").split("/")
            if any(p in ignore_dirs for p in parts if p and p != "."):
                continue

            for f in filenames:
                full_path = os.path.join(dirpath, f)
                rel_posix = os.path.relpath(full_path, self.root).replace("\\", "/")

                # Skip root meta files
                if rel_posix.startswith("_meta/") or rel_posix.startswith("_incoming/"):
                    continue

                if rel_posix not in self.all_db_refs:
                    # Also check if base name or normalized path is known
                    orphan_count += 1
                    sha = _compute_sha256(full_path)
                    self.record("DiskOrphan", "0", rel_posix, "", "orphan_disk_file", sha256=sha)

        return orphan_count

    def get_summary(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for r in self.report_rows:
            st = r["status"]
            counts[st] = counts.get(st, 0) + 1
        return counts

    def write_csv_report(self, report_path: Optional[str] = None) -> str:
        if not report_path:
            meta_migrations = os.path.join(self.root, "_meta", "migrations")
            os.makedirs(meta_migrations, exist_ok=True)
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            mode = "apply" if self.apply else "dryrun"
            report_path = os.path.join(meta_migrations, f"{timestamp}_{mode}_migration.csv")
        else:
            os.makedirs(os.path.dirname(os.path.abspath(report_path)), exist_ok=True)

        fieldnames = ["entity_type", "entity_id", "old_ref", "new_ref", "status", "sha256", "error"]
        with open(report_path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            for r in self.report_rows:
                writer.writerow(r)

        return report_path


def main():
    parser = argparse.ArgumentParser(description="HRFlow File Storage Layout Migration Tool (F4)")
    parser.add_argument("--apply", action="store_true", help="Perform real migration (default is dry-run)")
    parser.add_argument("--root", type=str, default=None, help="Root folder override (defaults to HRFLOW_FILES_ROOT)")
    parser.add_argument("--report", type=str, default=None, help="Path for CSV output report")
    parser.add_argument("--only", choices=["subscriptions"], default=None,
                        help="Run only one part: subscriptions = charge documents, duplicate bill files and SUB- bill numbers")
    parser.add_argument("--skip-orphans", action="store_true", help="Skip scanning disk for orphan files")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose console output")

    args = parser.parse_args()

    print(f"=== HRFlow File Storage Layout Migration CLI ===")
    print(f"Mode: {'APPLY (live migration)' if args.apply else 'DRY RUN (preview only)'}")
    print(f"Root: {args.root or file_layout.get_files_root()}")
    print("-" * 50)

    migrator = FileMigrator(root=args.root, apply=args.apply, verbose=args.verbose)

    with get_db_context() as db:
        summary = migrator.run_migrations(db, only=args.only)

    if not args.skip_orphans and not args.only:
        print("\nScanning for disk orphans...")
        migrator.scan_orphans()

    report_file = migrator.write_csv_report(args.report)

    print("\n" + "=" * 50)
    print("MIGRATION SUMMARY:")
    for status, count in sorted(migrator.get_summary().items()):
        print(f"  {status:<20}: {count}")
    print(f"\nAudit Report written to: {report_file}")
    print("=" * 50)


if __name__ == "__main__":
    main()
