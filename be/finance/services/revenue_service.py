"""
be/finance/services/revenue_service.py
Revenue sources and "Record revenue receipt" (X4, D-029/D-030).

A revenue receipt is a money_in ledger row on any company account with a revenue source, optional product and
customer, the period it covers, memo-only gross and fee amounts, a reference and an optional attachment.
Receipts are never deleted; a mistake is corrected with a reversal row.
"""
import os
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import HTTPException, UploadFile
from sqlalchemy import or_
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from finance import books, cash_basis, revenue, stripe_rows
from finance.services import subscription_commissions
from finance.models import (
    SalespersonDB,
    CustomerDB,
    FinanceAttachmentDB,
    FinanceBankAccountDB,
    LedgerTransactionDB,
    ProductDB,
    RevenueSourceDB,
    TransactionCategoryDB,
)
from finance.repositories.ledger_repository import LedgerRepository
from finance.schemas import (
    MoneyInProductResponse,
    MoneyInProductUpdate,
    RevenueReceiptCreate,
    RevenueReceiptResponse,
    RevenueReceiptReverse,
    RevenueSourceCreate,
    RevenueSourceResponse,
    RevenueSourceUpdate,
)
from finance.services.subscriptions_service import FINANCE_UPLOADS_DIR
from repositories.sql.audit import SqlAuditRepository
import file_layout

RECEIPT_SOURCE = "revenue_receipt"
REVERSAL_SOURCE = "revenue_receipt_reversal"
MAX_FILE_BYTES = 15 * 1024 * 1024


def _valid_date(value: Optional[str], field: str) -> None:
    if value is None:
        return
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field} must be YYYY-MM-DD")


class RevenueService:
    def __init__(self, db: Session):
        self.db = db

    # ---------------- sources
    def list_sources(self, is_active: Optional[bool] = None) -> List[RevenueSourceResponse]:
        revenue.ensure_sources(self.db)
        q = self.db.query(RevenueSourceDB)
        if is_active is not None:
            q = q.filter(RevenueSourceDB.is_active == is_active)
        return [RevenueSourceResponse.model_validate(s) for s in q.order_by(RevenueSourceDB.sort_order, RevenueSourceDB.id).all()]

    def create_source(self, payload: RevenueSourceCreate) -> RevenueSourceResponse:
        revenue.ensure_sources(self.db)
        code = payload.code.strip().lower().replace(" ", "_")
        if self.db.query(RevenueSourceDB).filter(RevenueSourceDB.code == code).first():
            raise HTTPException(status_code=400, detail=f"Revenue source code '{code}' already exists")
        src = RevenueSourceDB(code=code, name=payload.name.strip(), sort_order=payload.sort_order, is_active=payload.is_active, is_system=False)
        self.db.add(src)
        self.db.commit()
        self.db.refresh(src)
        return RevenueSourceResponse.model_validate(src)

    def update_source(self, source_id: int, payload: RevenueSourceUpdate) -> RevenueSourceResponse:
        src = self.db.query(RevenueSourceDB).filter(RevenueSourceDB.id == source_id).first()
        if not src:
            raise HTTPException(status_code=404, detail=f"Revenue source {source_id} not found")
        data = payload.model_dump(exclude_unset=True)
        if src.is_system and data.get("is_active") is False:
            raise HTTPException(status_code=400, detail="The Invoice source is used by invoice receipts and cannot be deactivated")
        if data.get("name"):
            src.name = data["name"].strip()
        if data.get("sort_order") is not None:
            src.sort_order = data["sort_order"]
        if data.get("is_active") is not None:
            src.is_active = data["is_active"]
        self.db.commit()
        self.db.refresh(src)
        return RevenueSourceResponse.model_validate(src)

    # ---------------- receipts
    def _to_response(self, tx: LedgerTransactionDB) -> RevenueReceiptResponse:
        scope = books.resolve(self.db, None)
        src = self.db.query(RevenueSourceDB).filter(RevenueSourceDB.id == tx.revenue_source_id).first() if tx.revenue_source_id else None
        prod = self.db.query(ProductDB).filter(ProductDB.id == tx.product_id).first() if tx.product_id else None
        cust = self.db.query(CustomerDB).filter(CustomerDB.id == tx.customer_id).first() if tx.customer_id else None
        att = (
            self.db.query(FinanceAttachmentDB)
            .filter(FinanceAttachmentDB.ledger_transaction_id == tx.id)
            .order_by(FinanceAttachmentDB.id.desc())
            .first()
        )
        return RevenueReceiptResponse(
            id=tx.id,
            account_id=tx.account_id,
            account_name=tx.account.account_name if tx.account else None,
            book_code=scope.book_of(tx.account_id),
            date=tx.date,
            amount=tx.amount,
            currency=tx.currency,
            direction=tx.direction,
            revenue_source_id=tx.revenue_source_id,
            revenue_source_name=src.name if src else None,
            product_id=tx.product_id,
            product_name=prod.name if prod else None,
            customer_id=tx.customer_id,
            customer_name=cust.name if cust else None,
            period_start=tx.period_start,
            period_end=tx.period_end,
            memo_gross_amount=tx.memo_gross_amount,
            memo_fee_amount=tx.memo_fee_amount,
            reference=tx.reference or "",
            description=tx.description or "",
            is_reversal=tx.source == REVERSAL_SOURCE,
            has_attachment=att is not None,
            attachment_name=att.file_name if att else None,
            created_at=tx.created_at,
            created_by=tx.created_by,
        )

    def _get_receipt(self, receipt_id: int) -> LedgerTransactionDB:
        tx = self.db.query(LedgerTransactionDB).filter(
            LedgerTransactionDB.id == receipt_id,
            LedgerTransactionDB.source.in_([RECEIPT_SOURCE, REVERSAL_SOURCE]),
        ).first()
        if not tx:
            raise HTTPException(status_code=404, detail=f"Revenue receipt {receipt_id} not found")
        return tx

    def create_receipt(self, payload: RevenueReceiptCreate, created_by: Optional[str] = None) -> RevenueReceiptResponse:
        revenue.ensure_sources(self.db)
        _valid_date(payload.date, "date")
        _valid_date(payload.period_start, "period_start")
        _valid_date(payload.period_end, "period_end")
        if payload.period_start and payload.period_end and payload.period_end < payload.period_start:
            raise HTTPException(status_code=400, detail="period_end cannot precede period_start")

        account = self.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == payload.account_id).first()
        if not account:
            raise HTTPException(status_code=404, detail=f"Account {payload.account_id} not found")
        if not account.is_active:
            raise HTTPException(status_code=400, detail=f"Account '{account.account_name}' is inactive")
        # D-020: entries are in the account currency; exchange happens only through FX transfers
        if (payload.currency or "").upper() != (account.currency or "").upper():
            raise HTTPException(status_code=400, detail={
                "code": "currency_mismatch",
                "message": f"The receipt currency ({payload.currency.upper()}) must match the account currency ({account.currency}). Use an FX transfer to exchange currencies.",
            })

        src = self.db.query(RevenueSourceDB).filter(RevenueSourceDB.id == payload.revenue_source_id).first()
        if not src:
            raise HTTPException(status_code=404, detail=f"Revenue source {payload.revenue_source_id} not found")
        if not src.is_active:
            raise HTTPException(status_code=400, detail=f"Revenue source '{src.name}' is inactive")
        if src.code == revenue.INVOICE:
            raise HTTPException(status_code=400, detail="Invoice receipts are recorded against the invoice, not as a revenue receipt")

        if payload.product_id:
            prod = self.db.query(ProductDB).filter(ProductDB.id == payload.product_id).first()
            if not prod:
                raise HTTPException(status_code=404, detail=f"Product {payload.product_id} not found")
            if not prod.is_active:
                raise HTTPException(status_code=400, detail=f"Product '{prod.name}' is inactive")
        if payload.customer_id and not self.db.query(CustomerDB).filter(CustomerDB.id == payload.customer_id).first():
            raise HTTPException(status_code=404, detail=f"Customer {payload.customer_id} not found")
        if payload.salesperson_id:
            person = self.db.get(SalespersonDB, payload.salesperson_id)
            if not person or not person.is_active:
                raise HTTPException(status_code=400, detail="Choose an active salesperson")

        rev_cat = self.db.query(TransactionCategoryDB).filter(TransactionCategoryDB.name == "Revenue").first()
        try:
            tx = LedgerRepository(self.db).create_transaction(
                payload.account_id,
                {
                    "date": payload.date,
                    "amount": payload.amount,
                    "direction": "in",
                    "currency": account.currency,
                    "entry_type": "money_in",
                    "category_id": rev_cat.id if rev_cat else None,
                    "reference": payload.reference or "",
                    "description": payload.description or f"Revenue receipt: {src.name}",
                    "source": RECEIPT_SOURCE,
                },
                created_by=created_by,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        tx.revenue_source_id = src.id
        tx.product_id = payload.product_id
        tx.customer_id = payload.customer_id
        tx.period_start = payload.period_start
        tx.period_end = payload.period_end
        tx.memo_gross_amount = payload.memo_gross_amount
        tx.memo_fee_amount = payload.memo_fee_amount
        subscription_commissions.record_sale(self.db, tx, payload.salesperson_id, customer_id=payload.customer_id)
        self.db.commit()
        self.db.refresh(tx)
        return self._to_response(tx)

    def list_receipts(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        revenue_source_id: Optional[int] = None,
        product_id: Optional[int] = None,
        customer_id: Optional[int] = None,
        book: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[RevenueReceiptResponse]:
        scope = books.resolve(self.db, book)
        q = self.db.query(LedgerTransactionDB).filter(LedgerTransactionDB.source.in_([RECEIPT_SOURCE, REVERSAL_SOURCE]))
        q = scope.filter(q, LedgerTransactionDB.account_id)
        if date_from:
            q = q.filter(LedgerTransactionDB.date >= date_from)
        if date_to:
            q = q.filter(LedgerTransactionDB.date <= date_to)
        if revenue_source_id:
            q = q.filter(LedgerTransactionDB.revenue_source_id == revenue_source_id)
        if product_id:
            q = q.filter(LedgerTransactionDB.product_id == product_id)
        if customer_id:
            q = q.filter(LedgerTransactionDB.customer_id == customer_id)
        rows = q.order_by(LedgerTransactionDB.date.desc(), LedgerTransactionDB.id.desc()).offset(offset).limit(limit).all()
        return [self._to_response(t) for t in rows]

    def get_receipt(self, receipt_id: int) -> RevenueReceiptResponse:
        return self._to_response(self._get_receipt(receipt_id))

    @staticmethod
    def _reversal_date(value: Optional[str], receipt_date: str) -> str:
        """The reversal's own date, with the rules of the invoice receipt reversal (INV-REFUND-1): a real
        YYYY-MM-DD date, not in the future, not before the receipt. Default today. The closed-month lock applies
        through the ledger posting."""
        today = datetime.utcnow().strftime("%Y-%m-%d")
        if value is None or value == "":
            return today
        try:
            if len(value) != 10 or datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d") != value:
                raise ValueError
        except (ValueError, TypeError):
            raise HTTPException(status_code=400, detail="The reversal date must be a date in the form YYYY-MM-DD")
        if value > today:
            raise HTTPException(status_code=400, detail="The reversal date cannot be in the future")
        if receipt_date and value < str(receipt_date):
            raise HTTPException(status_code=400, detail=f"The reversal date cannot be before the receipt date ({receipt_date})")
        return value

    def reverse_receipt(self, receipt_id: int, payload: RevenueReceiptReverse, created_by: Optional[str] = None) -> RevenueReceiptResponse:
        orig = self._get_receipt(receipt_id)
        if orig.source != RECEIPT_SOURCE:
            raise HTTPException(status_code=400, detail="A reversal cannot be reversed")
        already = self.db.query(LedgerTransactionDB).filter(
            LedgerTransactionDB.source == REVERSAL_SOURCE,
            LedgerTransactionDB.reference == f"REV-{orig.id}",
        ).first()
        if already:
            raise HTTPException(status_code=400, detail="This receipt has already been reversed")
        if self.db.query(LedgerTransactionDB.id).filter(
                LedgerTransactionDB.source == REVERSAL_SOURCE,
                LedgerTransactionDB.reference.like(f"REV-{orig.id}-P%")).first():
            raise HTTPException(status_code=400, detail="Part of this receipt was already refunded, so it cannot be reversed in full")
        rev_date = self._reversal_date(payload.reversal_date, orig.date)
        try:
            rev = LedgerRepository(self.db).create_transaction(
                orig.account_id,
                {
                    "date": rev_date,
                    "amount": orig.amount,
                    "direction": "out",
                    "currency": orig.currency,
                    "entry_type": "money_out",
                    "category_id": orig.category_id,
                    "reference": f"REV-{orig.id}",
                    "description": f"Reversal of revenue receipt #{orig.id}: {payload.reason.strip()}",
                    "source": REVERSAL_SOURCE,
                },
                created_by=created_by,
            )
        except IntegrityError:
            # Another request reversed it between the check above and this insert (unique index, migration 0083)
            self.db.rollback()
            raise HTTPException(status_code=400, detail="This receipt has already been reversed")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        for field in ("revenue_source_id", "product_id", "customer_id", "period_start", "period_end", "memo_gross_amount", "memo_fee_amount"):
            setattr(rev, field, getattr(orig, field))
        stripe_rows.return_fee(self.db, orig.id, rev_date, created_by)  # REV-S3: an imported fee goes back too
        subscription_commissions.take_back(self.db, orig.id, float(orig.amount), rev_date)  # REV-S5
        self.db.commit()
        self.db.refresh(rev)
        return self._to_response(rev)

    # ---------------- product tag on money already recorded (REV-S1)
    def set_money_in_product(self, tx_id: int, payload: MoneyInProductUpdate, actor: Optional[str] = None) -> MoneyInProductResponse:
        """Product (and optionally source) of a money-in row that has no invoice. Amounts and balances never change."""
        tx = self.db.query(LedgerTransactionDB).filter(LedgerTransactionDB.id == tx_id).first()
        if not tx:
            raise HTTPException(status_code=404, detail=f"Transaction {tx_id} not found")
        if tx.linked_invoice_id:
            raise HTTPException(status_code=409, detail="This money pays an invoice: set the product on the invoice's lines")
        kind = None
        if tx.category_id:
            row = self.db.query(TransactionCategoryDB.kind).filter(TransactionCategoryDB.id == tx.category_id).first()
            kind = row[0] if row else None
        side = cash_basis.classify(tx, kind, has_category=tx.category_id is not None)
        if tx.direction != "in" or tx.source in cash_basis.REVERSAL_SOURCES or not side or side[0] != cash_basis.REVENUE:
            raise HTTPException(status_code=409, detail="Only money received as revenue can carry a product")

        sent = payload.model_fields_set
        before = (tx.product_id, tx.revenue_source_id)
        if "product_id" in sent and payload.product_id != tx.product_id:
            if payload.product_id is not None:
                revenue.taggable_product(self.db, payload.product_id)
            tx.product_id = payload.product_id
            self.db.flush()
            subscription_commissions.accrue_waiting(self.db, tx.id)  # REV-S5: it may have waited for a product
        if "revenue_source_id" in sent and payload.revenue_source_id != tx.revenue_source_id:
            if payload.revenue_source_id is not None:
                src = self.db.query(RevenueSourceDB).filter(RevenueSourceDB.id == payload.revenue_source_id).first()
                if not src:
                    raise HTTPException(status_code=404, detail=f"Revenue source {payload.revenue_source_id} not found")
                if not src.is_active or src.code == revenue.INVOICE:
                    raise HTTPException(status_code=400, detail=f"Revenue source '{src.name}' cannot be used here")
            tx.revenue_source_id = payload.revenue_source_id
        changed = before != (tx.product_id, tx.revenue_source_id)
        if changed:
            # A reversed receipt: its reversing row carries the same tags, so the two still net to nothing per product
            if tx.source == RECEIPT_SOURCE:
                for rev in self.db.query(LedgerTransactionDB).filter(
                        LedgerTransactionDB.source == REVERSAL_SOURCE,
                        or_(LedgerTransactionDB.reference == f"REV-{tx.id}", LedgerTransactionDB.reference.like(f"REV-{tx.id}-P%"))):
                    rev.product_id, rev.revenue_source_id = tx.product_id, tx.revenue_source_id
            self.db.commit()
            try:
                SqlAuditRepository().log(
                    "ledger.product_set", actor or "user", "ledger_transaction", tx.id,
                    f"product {before[0] or 'none'} -> {tx.product_id or 'none'}; source {before[1] or 'none'} -> {tx.revenue_source_id or 'none'}",
                )
            except Exception:
                pass
        product = self.db.query(ProductDB).filter(ProductDB.id == tx.product_id).first() if tx.product_id else None
        source = self.db.query(RevenueSourceDB).filter(RevenueSourceDB.id == tx.revenue_source_id).first() if tx.revenue_source_id else None
        return MoneyInProductResponse(
            id=tx.id, product_id=tx.product_id, product_name=product.name if product else None,
            revenue_source_id=tx.revenue_source_id, revenue_source_name=source.name if source else None,
        )

    # ---------------- attachment (the existing ledger attachment link)
    async def upload_attachment(self, receipt_id: int, file: UploadFile, uploaded_by: Optional[str] = None) -> RevenueReceiptResponse:
        tx = self._get_receipt(receipt_id)
        if not file or not file.filename:
            raise HTTPException(status_code=400, detail="A valid file is required.")
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file cannot be empty.")
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds the 15 MB limit.")
        name = os.path.basename(file.filename)
        clean_ext = os.path.splitext(name)[1].lstrip(".")
        att = FinanceAttachmentDB(
            ledger_transaction_id=tx.id, file_name=name, file_size=len(content),
            mime_type=file.content_type or "application/octet-stream", storage_ref="pending",
            uploaded_at=datetime.utcnow(), uploaded_by=uploaded_by,
        )
        self.db.add(att)
        self.db.flush()
        ref = file_layout.build_ref(
            "ledger_attachment",
            date=tx.date or tx.created_at,
            transaction_id=tx.id,
            att_id=att.id,
            ext=clean_ext,
        )
        file_layout.save_file(content, ref)
        att.storage_ref = ref
        self.db.commit()
        return self._to_response(tx)

    def get_attachment_file(self, receipt_id: int):
        tx = self._get_receipt(receipt_id)
        att = (
            self.db.query(FinanceAttachmentDB)
            .filter(FinanceAttachmentDB.ledger_transaction_id == tx.id)
            .order_by(FinanceAttachmentDB.id.desc())
            .first()
        )
        if not att:
            raise HTTPException(status_code=404, detail="Attachment not found")
        try:
            file_path = file_layout.resolve_path(att.storage_ref, must_exist=True)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Attachment not found")
        return file_path, att.file_name, att.mime_type or "application/octet-stream"
