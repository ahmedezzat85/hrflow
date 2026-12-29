"""
be/finance/repositories/customers_repository.py
SQLAlchemy-backed repository for finance customers.
"""
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func, or_

from finance.models import CustomerDB, SalesInvoiceDB
from finance import company_defaults as cd
from finance import invoice_status as inv_status


class CustomersRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_all(
        self,
        is_active: Optional[bool] = None,
        search: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[CustomerDB]:
        query = self.db.query(CustomerDB)
        if is_active is not None:
            query = query.filter(CustomerDB.is_active == is_active)
        if search:
            s = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    CustomerDB.name.ilike(s),
                    CustomerDB.contact_email.ilike(s),
                    CustomerDB.tax_id.ilike(s),
                )
            )
        return query.order_by(CustomerDB.name.asc()).offset(offset).limit(limit).all()

    def get_by_id(self, customer_id: int) -> Optional[CustomerDB]:
        return self.db.query(CustomerDB).filter(CustomerDB.id == customer_id).first()

    def get_by_name(self, name: str) -> Optional[CustomerDB]:
        return self.db.query(CustomerDB).filter(CustomerDB.name.ilike(name.strip())).first()

    def create(self, data: dict) -> CustomerDB:
        customer = CustomerDB(
            name=data["name"].strip(),
            legal_name=data.get("legal_name", "").strip() if data.get("legal_name") else None,
            contact_email=data.get("contact_email", "").strip() if data.get("contact_email") else None,
            contact_phone=data.get("contact_phone", "").strip() if data.get("contact_phone") else None,
            tax_id=data.get("tax_id", "").strip() if data.get("tax_id") else None,
            billing_address=data.get("billing_address", "").strip() if data.get("billing_address") else None,
            country=data.get("country").strip() if data.get("country") else cd.DEFAULT_COUNTRY,
            default_currency=data.get("default_currency").strip() if data.get("default_currency") else cd.DEFAULT_CUSTOMER_CURRENCY,
            payment_terms_days=int(data["payment_terms_days"]) if data.get("payment_terms_days") is not None else cd.DEFAULT_PAYMENT_TERMS_DAYS,
            withholding_tax_rate=float(data.get("withholding_tax_rate") or 0.0),
            is_intercompany=bool(data.get("is_intercompany", False)),
            owner=data.get("owner", "").strip() if data.get("owner") else None,
            salesperson_id=data.get("salesperson_id") or None,
            commission_rate=float(data.get("commission_rate") or 0.0),
            notes=data.get("notes", "").strip() if data.get("notes") else None,
            is_active=bool(data.get("is_active", True)),
        )
        self.db.add(customer)
        self.db.commit()
        self.db.refresh(customer)
        return customer

    def update(self, customer_id: int, data: dict) -> Optional[CustomerDB]:
        customer = self.get_by_id(customer_id)
        if not customer:
            return None

        if "name" in data and data["name"] is not None:
            customer.name = data["name"].strip()
        if "legal_name" in data:
            customer.legal_name = data["legal_name"].strip() if data["legal_name"] else None
        if "contact_email" in data:
            customer.contact_email = data["contact_email"].strip() if data["contact_email"] else None
        if "contact_phone" in data:
            customer.contact_phone = data["contact_phone"].strip() if data["contact_phone"] else None
        if "tax_id" in data:
            customer.tax_id = data["tax_id"].strip() if data["tax_id"] else None
        if "billing_address" in data:
            customer.billing_address = data["billing_address"].strip() if data["billing_address"] else None
        if "country" in data and data["country"] is not None:
            customer.country = data["country"].strip()
        if "default_currency" in data and data["default_currency"] is not None:
            customer.default_currency = data["default_currency"].strip()
        if "payment_terms_days" in data and data["payment_terms_days"] is not None:
            customer.payment_terms_days = int(data["payment_terms_days"])
        if "withholding_tax_rate" in data and data["withholding_tax_rate"] is not None:
            customer.withholding_tax_rate = float(data["withholding_tax_rate"])
        if "is_intercompany" in data and data["is_intercompany"] is not None:
            customer.is_intercompany = bool(data["is_intercompany"])
        if "owner" in data:
            customer.owner = data["owner"].strip() if data["owner"] else None
        if "salesperson_id" in data:
            customer.salesperson_id = data["salesperson_id"] or None
        if "commission_rate" in data and data["commission_rate"] is not None:
            customer.commission_rate = float(data["commission_rate"])
        if "notes" in data:
            customer.notes = data["notes"].strip() if data["notes"] else None
        if "is_active" in data and data["is_active"] is not None:
            customer.is_active = bool(data["is_active"])

        self.db.commit()
        self.db.refresh(customer)
        return customer

    def soft_delete(self, customer_id: int) -> Optional[CustomerDB]:
        return self.update(customer_id, {"is_active": False})

    def find_duplicate_candidates(
        self,
        name: Optional[str] = None,
        legal_name: Optional[str] = None,
        tax_id: Optional[str] = None,
        contact_email: Optional[str] = None,
        exclude_id: Optional[int] = None,
    ) -> List[dict]:
        import re

        def _clean_str(v: Optional[str]) -> str:
            if not v:
                return ""
            s = v.lower().strip()
            for sfx in [r"\binc\b", r"\bllc\b", r"\bcorp\b", r"\bcorporation\b", r"\bltd\b", r"\blimited\b", r"\bco\b", r"\bpartners\b"]:
                s = re.sub(sfx, "", s)
            return re.sub(r"[^a-z0-9]", "", s)

        def _clean_tax(v: Optional[str]) -> str:
            if not v:
                return ""
            return re.sub(r"[^a-z0-9]", "", v.lower().strip())

        norm_name = _clean_str(name)
        norm_legal = _clean_str(legal_name)
        norm_tax = _clean_tax(tax_id)
        norm_email = (contact_email or "").lower().strip()

        all_customers = self.db.query(CustomerDB).all()
        candidates = []
        seen_ids = set()

        for c in all_customers:
            if exclude_id and c.id == exclude_id:
                continue

            c_name = _clean_str(c.name)
            c_legal = _clean_str(c.legal_name)
            c_tax = _clean_tax(c.tax_id)
            c_email = (c.contact_email or "").lower().strip()

            matched_field = None
            if norm_name and (norm_name == c_name or (c_legal and norm_name == c_legal)):
                matched_field = "name"
            elif norm_legal and ((c_legal and norm_legal == c_legal) or norm_legal == c_name):
                matched_field = "legal_name"
            elif norm_tax and c_tax and norm_tax == c_tax:
                matched_field = "tax_id"
            elif norm_email and c_email and norm_email == c_email:
                matched_field = "contact_email"

            if matched_field and c.id not in seen_ids:
                seen_ids.add(c.id)
                candidates.append({
                    "id": c.id,
                    "name": c.name,
                    "legal_name": c.legal_name,
                    "tax_id": c.tax_id,
                    "contact_email": c.contact_email,
                    "matched_field": matched_field,
                    "is_active": c.is_active,
                })

        return candidates

    def get_last_invoiced_dates(self, customer_ids: List[int]) -> dict:
        """customer_id -> issue date of the latest issued invoice; drafts and voids are not invoicing."""
        if not customer_ids:
            return {}
        rows = (
            self.db.query(SalesInvoiceDB.customer_id, func.max(SalesInvoiceDB.issue_date))
            .filter(
                SalesInvoiceDB.customer_id.in_(customer_ids),
                SalesInvoiceDB.status.notin_((inv_status.DRAFT, inv_status.VOID)),
            )
            .group_by(SalesInvoiceDB.customer_id)
            .all()
        )
        return {customer_id: issued for customer_id, issued in rows}

    def get_open_receivables_for_customers(self, customer_ids: List[int]) -> dict:
        """
        Batch-fetches open receivables for a list of customer IDs in a single grouped query.
        Returns a dict mapping customer_id -> list of CustomerReceivableItem dicts.
        """
        if not customer_ids:
            return {}

        from datetime import date
        from sqlalchemy.orm import joinedload

        today = date.today()

        def _to_date(v):
            if not v:
                return None
            if isinstance(v, date):
                return v
            if isinstance(v, str):
                try:
                    return date.fromisoformat(v[:10])
                except Exception:
                    return None
            return None

        open_invoices_raw = (
            self.db.query(SalesInvoiceDB)
            .options(joinedload(SalesInvoiceDB.payments))
            .filter(
                SalesInvoiceDB.customer_id.in_(customer_ids),
                SalesInvoiceDB.status.in_(inv_status.OPEN_STATUSES),
            )
            .all()
        )
        seen_inv_ids = set()
        open_invoices = []
        for inv in open_invoices_raw:
            if inv.id not in seen_inv_ids:
                seen_inv_ids.add(inv.id)
                open_invoices.append(inv)

        grouped = {}
        for inv in open_invoices:
            valid_payments = [p for p in (inv.payments or []) if not getattr(p, "is_reversed", False)]
            inv_paid = inv_status.settled_amount(valid_payments)
            inv_balance = max(0.0, float(inv.total) - inv_paid)
            if inv_balance <= 0.001:
                continue

            due_dt = _to_date(inv.due_date)
            is_overdue = inv_status.is_overdue(inv.status, inv.due_date, today)

            key = (inv.customer_id, (inv.currency or "USD").upper())
            if key not in grouped:
                grouped[key] = {
                    "currency": (inv.currency or "USD").upper(),
                    "open_amount": 0.0,
                    "open_count": 0,
                    "overdue_count": 0,
                    "max_days_overdue": 0,
                }

            entry = grouped[key]
            entry["open_amount"] += inv_balance
            entry["open_count"] += 1
            if is_overdue:
                entry["overdue_count"] += 1
                if due_dt:
                    days_overdue = (today - due_dt).days
                    if days_overdue > entry["max_days_overdue"]:
                        entry["max_days_overdue"] = days_overdue

        result = {cid: [] for cid in customer_ids}
        for (cid, curr), data in grouped.items():
            data["open_amount"] = round(data["open_amount"], 2)
            result[cid].append(data)

        for cid in result:
            result[cid].sort(key=lambda x: x["currency"])

        return result
