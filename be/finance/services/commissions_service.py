"""
be/finance/services/commissions_service.py
Sales commissions: accrual when an invoice becomes fully paid, voiding when a receipt reversal un-pays it,
salesperson management, and the quarterly report.

Rules:
- Commission is earned on the invoice's net subtotal (VAT excluded) at the customer's rate when the invoice becomes Paid.
- Rate and base are snapshotted on the commission row; later customer changes never rewrite it.
- One accrued row per invoice. A receipt reversal that leaves the invoice un-paid voids the row (kept for audit).
- Amounts stay in the invoice currency (no conversion); reports total each currency separately.
- A customer without a salesperson, or with a 0 rate, earns nothing.
"""
from calendar import monthrange
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from finance.invoice_status import OPEN_STATUSES
from finance.services import subscription_commissions
from finance.models import CommissionPolicyDB, CommissionRateDB, CommissionSettlementDB, CustomerDB, ProductDB, SalesCommissionDB, SalesInvoiceDB, SalesInvoiceLineDB, SalespersonDB
from finance.schemas import (
    CommissionLine,
    CommissionPendingInvoice,
    CommissionPerformancePerson,
    CommissionPerformanceResponse,
    CommissionPerformanceRow,
    CommissionPeriod,
    CommissionPeriodsResponse,
    CommissionStatementPeriod,
    CommissionQuarterReport,
    CommissionSalespersonReport,
    CommissionTotal,
    SalespersonCreate,
    SalespersonResponse,
    SalespersonUpdate,
    SettlementCreate,
    SettlementResponse,
)

SETTLED = "settled"
UNDONE = "undone"
ACCRUED = "accrued"
VOID = "void"


def commission_amount(base: float, rate: float) -> float:
    return round(float(base or 0.0) * float(rate or 0.0) / 100.0, 2)


def accrue_for_paid_invoice(db: Session, invoice: SalesInvoiceDB, earned_date: str) -> Optional[SalesCommissionDB]:
    """Create the commission for an invoice that just became Paid. Caller owns the commit. Idempotent per invoice."""
    customer = db.query(CustomerDB).filter(CustomerDB.id == invoice.customer_id).first()
    if not customer or not customer.salesperson_id or not (customer.commission_rate or 0) > 0:
        return None
    existing = (
        db.query(SalesCommissionDB)
        .filter(SalesCommissionDB.invoice_id == invoice.id, SalesCommissionDB.status == ACCRUED)
        .first()
    )
    if existing:
        return existing
    base = round(float(invoice.subtotal or 0.0), 2)
    row = SalesCommissionDB(
        salesperson_id=customer.salesperson_id,
        customer_id=customer.id,
        invoice_id=invoice.id,
        currency=invoice.currency,
        base_amount=base,
        rate=float(customer.commission_rate),
        amount=commission_amount(base, customer.commission_rate),
        earned_date=str(earned_date)[:10],
        status=ACCRUED,
    )
    db.add(row)
    return row


def void_for_invoice(db: Session, invoice_id: int, reason: str) -> int:
    """Void the accrued commission of an invoice that is no longer fully paid. Caller owns the commit."""
    rows = (
        db.query(SalesCommissionDB)
        .filter(SalesCommissionDB.invoice_id == invoice_id, SalesCommissionDB.status == ACCRUED)
        .all()
    )
    for r in rows:
        r.status = VOID
        r.void_reason = reason
        r.voided_at = datetime.utcnow()
    return len(rows)


def quarter_bounds(year: int, quarter: int) -> Tuple[str, str]:
    if quarter not in (1, 2, 3, 4):
        raise HTTPException(status_code=400, detail="quarter must be 1, 2, 3 or 4")
    first_month = (quarter - 1) * 3 + 1
    last_month = first_month + 2
    return f"{year:04d}-{first_month:02d}-01", f"{year:04d}-{last_month:02d}-{monthrange(year, last_month)[1]:02d}"


def today() -> date:
    return date.today()


def period_of(frequency: str, earned_date: str) -> Tuple[str, str]:
    """The calendar month (monthly salespeople) or quarter that a commission earned on this date belongs to."""
    year, month = int(earned_date[:4]), int(earned_date[5:7])
    if frequency == "monthly":
        return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{monthrange(year, month)[1]:02d}"
    return quarter_bounds(year, (month - 1) // 3 + 1)


def _split_cents(value: float, weights: List[float]) -> List[int]:
    """Share an amount over the weights, in cents, so that the parts always add up to the amount exactly."""
    cents, total = round(value * 100), sum(weights)
    parts, done, running = [], 0, 0.0
    for weight in weights:
        running += weight
        upto = round(cents * running / total)
        parts.append(upto - done)
        done = upto
    return parts


def _totals(lines: List[CommissionLine]) -> List[CommissionTotal]:
    acc: Dict[str, List[float]] = {}
    for ln in lines:
        t = acc.setdefault(ln.currency, [0, 0.0, 0.0])
        t[0] += 1
        t[1] += ln.base_amount
        t[2] += ln.amount
    return [
        CommissionTotal(currency=c, count=v[0], base_amount=round(v[1], 2), amount=round(v[2], 2))
        for c, v in sorted(acc.items())
    ]


class CommissionsService:
    def __init__(self, db: Session):
        self.db = db

    # --- salespeople ---------------------------------------------------------------------------------------
    def _salesperson_response(self, sp: SalespersonDB, customer_count: int = 0) -> SalespersonResponse:
        employee_name = None
        if sp.employee_id:
            from models_db import EmployeeDB
            emp = self.db.query(EmployeeDB).filter(EmployeeDB.id == sp.employee_id).first()
            employee_name = emp.name if emp else None
        return SalespersonResponse(
            id=sp.id, name=sp.name, email=sp.email, employee_id=sp.employee_id, notes=sp.notes,
            settlement_frequency=sp.settlement_frequency or "quarterly",
            employee_name=employee_name, is_active=sp.is_active, customer_count=customer_count, created_at=sp.created_at,
        )

    def _check_employee(self, employee_id: Optional[int]) -> None:
        if employee_id:
            from models_db import EmployeeDB
            if not self.db.query(EmployeeDB).filter(EmployeeDB.id == employee_id).first():
                raise HTTPException(status_code=404, detail=f"Employee {employee_id} not found")

    def _name_taken(self, name: str, exclude_id: Optional[int] = None) -> bool:
        q = self.db.query(SalespersonDB).filter(func.lower(SalespersonDB.name) == name.strip().lower())
        if exclude_id:
            q = q.filter(SalespersonDB.id != exclude_id)
        return q.first() is not None

    def list_salespeople(self, is_active: Optional[bool] = None) -> List[SalespersonResponse]:
        q = self.db.query(SalespersonDB)
        if is_active is not None:
            q = q.filter(SalespersonDB.is_active == is_active)
        counts = dict(
            self.db.query(CustomerDB.salesperson_id, func.count(CustomerDB.id))
            .filter(CustomerDB.salesperson_id.isnot(None), CustomerDB.is_active == True)  # noqa: E712
            .group_by(CustomerDB.salesperson_id)
            .all()
        )
        return [self._salesperson_response(sp, counts.get(sp.id, 0)) for sp in q.order_by(SalespersonDB.name).all()]

    def create_salesperson(self, payload: SalespersonCreate) -> SalespersonResponse:
        if self._name_taken(payload.name):
            raise HTTPException(status_code=400, detail=f"A salesperson named '{payload.name}' already exists")
        self._check_employee(payload.employee_id)
        sp = SalespersonDB(
            name=payload.name.strip(),
            email=(payload.email or "").strip() or None,
            employee_id=payload.employee_id or None,
            notes=(payload.notes or "").strip() or None,
            settlement_frequency=payload.settlement_frequency or ("monthly" if payload.employee_id else "quarterly"),
        )
        self.db.add(sp)
        self.db.flush()
        self._apply_rates(sp.id, payload.rates)
        self.db.commit()
        self.db.refresh(sp)
        return self._salesperson_response(sp)

    def update_salesperson(self, salesperson_id: int, payload: SalespersonUpdate) -> SalespersonResponse:
        sp = self.db.query(SalespersonDB).filter(SalespersonDB.id == salesperson_id).first()
        if not sp:
            raise HTTPException(status_code=404, detail=f"Salesperson {salesperson_id} not found")
        data = payload.model_dump(exclude_unset=True)
        if data.get("name") is not None:
            if self._name_taken(data["name"], exclude_id=sp.id):
                raise HTTPException(status_code=400, detail=f"A salesperson named '{data['name']}' already exists")
            sp.name = data["name"].strip()
        if "email" in data:
            sp.email = (data["email"] or "").strip() or None
        if "employee_id" in data:
            self._check_employee(data["employee_id"])
            sp.employee_id = data["employee_id"] or None
        if "notes" in data:
            sp.notes = (data["notes"] or "").strip() or None
        if data.get("settlement_frequency"):
            sp.settlement_frequency = data["settlement_frequency"]
        if data.get("is_active") is not None:
            sp.is_active = bool(data["is_active"])
        self._apply_rates(sp.id, payload.rates)
        self.db.commit()
        self.db.refresh(sp)
        return self._salesperson_response(sp)

    # --- commissions ---------------------------------------------------------------------------------------
    def list_commissions(
        self,
        salesperson_id: Optional[int] = None,
        start: Optional[str] = None,
        end: Optional[str] = None,
        status: Optional[str] = ACCRUED,
    ) -> List[CommissionLine]:
        q = (
            self.db.query(SalesCommissionDB, SalespersonDB.name, CustomerDB.name, SalesInvoiceDB.invoice_number)
            .join(SalespersonDB, SalespersonDB.id == SalesCommissionDB.salesperson_id)
            .outerjoin(CustomerDB, CustomerDB.id == SalesCommissionDB.customer_id)
            .outerjoin(SalesInvoiceDB, SalesInvoiceDB.id == SalesCommissionDB.invoice_id)
        )
        if salesperson_id:
            q = q.filter(SalesCommissionDB.salesperson_id == salesperson_id)
        if status and status != "all":
            q = q.filter(SalesCommissionDB.status == status)
        if start:
            q = q.filter(SalesCommissionDB.earned_date >= start)
        if end:
            q = q.filter(SalesCommissionDB.earned_date <= end)
        q = q.order_by(SalespersonDB.name, SalesCommissionDB.earned_date, SalesInvoiceDB.invoice_number)
        return [
            CommissionLine(
                id=c.id, salesperson_id=c.salesperson_id, salesperson_name=sp_name, customer_id=c.customer_id,
                customer_name=cust_name or c.subscriber_name or "Subscriber", invoice_id=c.invoice_id,
                receipt_transaction_id=c.receipt_transaction_id,
                invoice_number=inv_no or f"Subscription #{c.receipt_transaction_id or c.id}", currency=c.currency,
                base_amount=c.base_amount, rate=c.rate, amount=c.amount, earned_date=c.earned_date,
                status=c.status, void_reason=c.void_reason, settlement_id=c.settlement_id,
            )
            for c, sp_name, cust_name, inv_no in q.all()
        ]

    # --- subscription payments (REV-S5) --------------------------------------------------------------------
    def subscription_setup(self) -> Dict:
        people = {p.id: p.name for p in self.db.query(SalespersonDB).all()}
        products = {p.id: p.name for p in self.db.query(ProductDB).all()}
        rates = [{"salesperson_id": r.salesperson_id, "salesperson_name": people.get(r.salesperson_id, ""),
                  "product_id": r.product_id, "product_name": products.get(r.product_id, ""), "rate": float(r.rate)}
                 for r in self.db.query(CommissionRateDB).all()]
        return {
            "start_date": subscription_commissions.start_date(self.db),
            "rates": sorted(rates, key=lambda r: (r["salesperson_name"].lower(), r["product_name"].lower())),
            "waiting": [{**w, "product_name": products.get(w["product_id"])} for w in subscription_commissions.waiting(self.db)],
        }

    def set_subscription_start(self, value: Optional[str]) -> Dict:
        value = self._parse(value, "start_date").isoformat() if value else None
        policy = self.db.query(CommissionPolicyDB).first()
        if policy is None:
            policy = CommissionPolicyDB()
            self.db.add(policy)
        policy.start_date = value
        self.db.flush()
        subscription_commissions.accrue_waiting(self.db)
        self.db.commit()
        return self.subscription_setup()

    def set_subscription_rate(self, payload) -> Dict:
        if not self.db.get(SalespersonDB, payload.salesperson_id):
            raise HTTPException(status_code=404, detail=f"Salesperson {payload.salesperson_id} not found")
        if not self.db.get(ProductDB, payload.product_id):
            raise HTTPException(status_code=404, detail=f"Product {payload.product_id} not found")
        self._store_rate(payload.salesperson_id, payload.product_id, payload.rate)
        subscription_commissions.accrue_waiting(self.db)
        self.db.commit()
        return self.subscription_setup()

    def _store_rate(self, salesperson_id: int, product_id: int, rate: Optional[float]) -> None:
        row = self.db.query(CommissionRateDB).filter(CommissionRateDB.salesperson_id == salesperson_id,
                                                     CommissionRateDB.product_id == product_id).first()
        if rate is None:
            if row:
                self.db.delete(row)
        elif row:
            row.rate = rate
        else:
            self.db.add(CommissionRateDB(salesperson_id=salesperson_id, product_id=product_id, rate=rate))
        self.db.flush()

    def _apply_rates(self, salesperson_id: int, rates) -> None:
        """The rates saved with a salesperson, in the same commit; waiting payments are then earned."""
        if rates is None:
            return
        for item in rates:
            if not self.db.get(ProductDB, item.product_id):
                raise HTTPException(status_code=404, detail=f"Product {item.product_id} not found")
            self._store_rate(salesperson_id, item.product_id, item.rate)
        subscription_commissions.accrue_waiting(self.db)

    # --- settlement ----------------------------------------------------------------------------------------
    @staticmethod
    def _period_label(start: str, end: str) -> str:
        months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        s, e = int(start[5:7]), int(end[5:7])
        return f"{months[s - 1]} {start[:4]}" if s == e else f"Q{(s - 1) // 3 + 1} {start[:4]}"

    @staticmethod
    def _parse(value: str, field: str) -> date:
        try:
            return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail=f"{field} must be a date (YYYY-MM-DD)")

    def _check_period(self, frequency: str, start: str, end: str) -> None:
        s, e = self._parse(start, "period_start"), self._parse(end, "period_end")
        if frequency == "monthly":
            ok = s.day == 1 and e == date(s.year, s.month, monthrange(s.year, s.month)[1])
        else:
            ok = s.day == 1 and s.month in (1, 4, 7, 10) and e == date(s.year, s.month + 2, monthrange(s.year, s.month + 2)[1])
        if not ok:
            raise HTTPException(
                status_code=400,
                detail=f"This salesperson is settled {frequency}: the period must be a whole calendar {'month' if frequency == 'monthly' else 'quarter'}",
            )

    def _settlement_response(self, st: CommissionSettlementDB) -> SettlementResponse:
        rows = self.list_commissions(salesperson_id=st.salesperson_id, status="all")
        lines = [r for r in rows if r.settlement_id == st.id]
        return SettlementResponse(
            id=st.id, salesperson_id=st.salesperson_id, period_start=st.period_start, period_end=st.period_end,
            settled_date=st.settled_date, reference=st.reference, notes=st.notes, settled_by=st.settled_by,
            status=st.status, line_count=len(lines), totals=_totals(lines),
        )

    def settle(self, payload: SettlementCreate, actor: Optional[str] = None) -> SettlementResponse:
        sp = self.db.query(SalespersonDB).filter(SalespersonDB.id == payload.salesperson_id).first()
        if not sp:
            raise HTTPException(status_code=404, detail=f"Salesperson {payload.salesperson_id} not found")
        self._check_period(sp.settlement_frequency or "quarterly", payload.period_start, payload.period_end)
        self._parse(payload.settled_date, "settled_date")
        if self._parse(payload.period_end, "period_end") >= today():
            raise HTTPException(status_code=400, detail=f"This period has not ended yet: it can be marked as paid after {payload.period_end[:10]}")
        rows = (
            self.db.query(SalesCommissionDB)
            .filter(
                SalesCommissionDB.salesperson_id == sp.id,
                SalesCommissionDB.status == ACCRUED,
                SalesCommissionDB.settlement_id.is_(None),
                SalesCommissionDB.earned_date >= payload.period_start,
                SalesCommissionDB.earned_date <= payload.period_end,
            )
            .all()
        )
        if not rows:
            raise HTTPException(status_code=400, detail="Nothing to settle: no unsettled commissions in this period")
        st = CommissionSettlementDB(
            salesperson_id=sp.id, period_start=payload.period_start, period_end=payload.period_end,
            settled_date=payload.settled_date[:10], reference=(payload.reference or "").strip() or None,
            notes=(payload.notes or "").strip() or None, settled_by=actor, status=SETTLED,
        )
        self.db.add(st)
        self.db.flush()
        for r in rows:
            r.settlement_id = st.id
        self.db.commit()
        self.db.refresh(st)
        return self._settlement_response(st)

    def undo_settlement(self, settlement_id: int, actor: Optional[str] = None) -> SettlementResponse:
        st = self.db.query(CommissionSettlementDB).filter(CommissionSettlementDB.id == settlement_id).first()
        if not st:
            raise HTTPException(status_code=404, detail=f"Settlement {settlement_id} not found")
        if st.status != SETTLED:
            raise HTTPException(status_code=409, detail="This settlement was already undone")
        for r in self.db.query(SalesCommissionDB).filter(SalesCommissionDB.settlement_id == st.id).all():
            r.settlement_id = None
        st.status = UNDONE
        st.undone_at = datetime.utcnow()
        st.undone_by = actor
        self.db.commit()
        self.db.refresh(st)
        return self._settlement_response(st)

    # --- periods (Analytics, D-068) --------------------------------------------------------------------------
    def _statement_periods(self, lines: List[CommissionLine]) -> List[CommissionStatementPeriod]:
        people = {sp.id: sp for sp in self.db.query(SalespersonDB).all()}
        grouped: Dict[Tuple[int, str, str], List[CommissionLine]] = {}
        for ln in lines:
            frequency = people[ln.salesperson_id].settlement_frequency or "quarterly"
            grouped.setdefault((ln.salesperson_id, *period_of(frequency, ln.earned_date)), []).append(ln)
        # Settlements are found through the rows they cover, so a later change of frequency cannot hide one
        ids = {ln.settlement_id for ln in lines if ln.settlement_id}
        settlements = {}
        if ids:
            for st in self.db.query(CommissionSettlementDB).filter(CommissionSettlementDB.id.in_(ids)).all():
                settlements[st.id] = self._settlement_response(st)
        now = today().isoformat()
        periods = []
        for (sid, start, end), group in grouped.items():
            unsettled = [ln for ln in group if ln.settlement_id is None]
            state = "paid" if not unsettled else ("in_progress" if end >= now else "to_pay")
            periods.append(CommissionStatementPeriod(
                salesperson_id=sid, salesperson_name=group[0].salesperson_name,
                settlement_frequency=people[sid].settlement_frequency or "quarterly",
                period_start=start, period_end=end, label=self._period_label(start, end), status=state,
                totals=_totals(group), due=_totals(unsettled), unsettled_count=len(unsettled), lines=group,
                settlements=[settlements[i] for i in sorted({ln.settlement_id for ln in group if ln.settlement_id})],
            ))
        periods.sort(key=lambda p: p.salesperson_name.lower())
        periods.sort(key=lambda p: p.period_end, reverse=True)
        return periods

    def periods(self, year: int) -> CommissionPeriodsResponse:
        """The year's periods, plus every earlier one still unpaid so that nothing owed is hidden."""
        every = self._statement_periods(self.list_commissions(status=ACCRUED))
        shown = [p for p in every if p.period_start[:4] == f"{year:04d}" or (p.unsettled_count and p.period_start[:4] < f"{year:04d}")]
        paid_ids = {
            row.id for row in self.db.query(CommissionSettlementDB.id).filter(
                CommissionSettlementDB.status == SETTLED,
                CommissionSettlementDB.settled_date >= f"{year:04d}-01-01",
                CommissionSettlementDB.settled_date <= f"{year:04d}-12-31",
            )
        }
        due = lambda state: _totals([ln for p in every if p.status == state for ln in p.lines if ln.settlement_id is None])
        return CommissionPeriodsResponse(
            year=year,
            years=sorted({int(p.period_start[:4]) for p in every} | {today().year}, reverse=True),
            periods=shown,
            to_pay=due("to_pay"),
            paid_in_year=_totals([ln for p in every for ln in p.lines if ln.settlement_id in paid_ids]),
            in_progress=due("in_progress"),
        )

    def statement(self, salesperson_id: int, period_start: str, period_end: str) -> CommissionStatementPeriod:
        start, end = self._parse(period_start, "period_start").isoformat(), self._parse(period_end, "period_end").isoformat()
        lines = self.list_commissions(salesperson_id=salesperson_id, status=ACCRUED)
        for period in self._statement_periods(lines):
            if period.period_start == start and period.period_end == end:
                return period
        raise HTTPException(status_code=404, detail="No commissions for this salesperson and period")

    def pending_invoices(self, salesperson_id: Optional[int] = None) -> List[CommissionPendingInvoice]:
        q = (
            self.db.query(SalesInvoiceDB, CustomerDB, SalespersonDB)
            .join(CustomerDB, CustomerDB.id == SalesInvoiceDB.customer_id)
            .join(SalespersonDB, SalespersonDB.id == CustomerDB.salesperson_id)
            .filter(SalesInvoiceDB.status.in_(OPEN_STATUSES), CustomerDB.commission_rate > 0)
        )
        if salesperson_id:
            q = q.filter(SalespersonDB.id == salesperson_id)
        return [
            CommissionPendingInvoice(
                invoice_id=inv.id, invoice_number=inv.invoice_number, customer_name=cust.name,
                salesperson_id=sp.id, salesperson_name=sp.name, issue_date=str(inv.issue_date)[:10],
                due_date=str(inv.due_date)[:10] if inv.due_date else None, status=inv.status, currency=inv.currency,
                base_amount=round(float(inv.subtotal or 0.0), 2), rate=float(cust.commission_rate),
                expected_amount=commission_amount(inv.subtotal, cust.commission_rate),
            )
            for inv, cust, sp in q.order_by(SalesInvoiceDB.issue_date, SalesInvoiceDB.invoice_number).all()
        ]

    def performance(self) -> CommissionPerformanceResponse:
        """Accrued commissions for the Sales performance view (D-068). Each commission is split over its invoice's lines
        by their share of the subtotal to give products, so the parts add up to the commission row."""
        lines = self.list_commissions(status=ACCRUED)
        products = {p.id: p.name for p in self.db.query(ProductDB).all()}
        invoice_lines: Dict[int, List[Tuple[Optional[int], float]]] = {}
        invoice_ids = {ln.invoice_id for ln in lines if ln.invoice_id}
        receipt_products = dict(self.db.query(SalesCommissionDB.id, SalesCommissionDB.product_id)
                                .filter(SalesCommissionDB.invoice_id.is_(None)).all())
        if invoice_ids:
            for row in self.db.query(SalesInvoiceLineDB).filter(SalesInvoiceLineDB.invoice_id.in_(invoice_ids)).order_by(SalesInvoiceLineDB.id):
                invoice_lines.setdefault(row.invoice_id, []).append((row.product_id, float(row.line_total or 0.0)))
        grouped: Dict[Tuple, List] = {}
        for ln in lines:
            parts = invoice_lines.get(ln.invoice_id) or []
            if sum(weight for _, weight in parts) <= 0:
                parts = [(receipt_products.get(ln.id), 1.0)]
            weights = [weight for _, weight in parts]
            for (product_id, _), base, amount in zip(parts, _split_cents(ln.base_amount, weights), _split_cents(ln.amount, weights)):
                key = (ln.earned_date[:7], ln.salesperson_id, ln.customer_id, product_id, ln.currency,
                       "" if ln.customer_id else ln.customer_name)
                cell = grouped.setdefault(key, [ln.salesperson_name, ln.customer_name, 0, 0])
                cell[2] += base
                cell[3] += amount
        rows = [
            CommissionPerformanceRow(
                month=month, salesperson_id=sid, salesperson_name=cell[0], customer_id=customer_id, customer_name=cell[1],
                product_id=product_id, product_name=products.get(product_id, "Untagged revenue"), currency=currency,
                base_amount=cell[2] / 100, amount=cell[3] / 100,
            )
            for (month, sid, customer_id, product_id, currency, _), cell in sorted(grouped.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] or 0, kv[0][3] or 0, kv[0][4], kv[0][5]))
        ]
        # Active salespeople, and anyone else who has earned something
        earned = {ln.salesperson_id for ln in lines}
        people = [
            CommissionPerformancePerson(id=sp.id, name=sp.name, is_active=bool(sp.is_active))
            for sp in self.db.query(SalespersonDB).order_by(SalespersonDB.name).all()
            if sp.is_active or sp.id in earned
        ]
        return CommissionPerformanceResponse(salespeople=people, rows=rows)

    # --- report --------------------------------------------------------------------------------------------
    def quarter_report(self, year: int, quarter: int, salesperson_id: Optional[int] = None) -> CommissionQuarterReport:
        start, end = quarter_bounds(year, quarter)
        lines = self.list_commissions(salesperson_id=salesperson_id, start=start, end=end, status=ACCRUED)
        freq = {sp.id: sp.settlement_frequency or "quarterly" for sp in self.db.query(SalespersonDB).all()}
        settlements = (
            self.db.query(CommissionSettlementDB)
            .filter(CommissionSettlementDB.status == SETTLED, CommissionSettlementDB.period_start >= start, CommissionSettlementDB.period_end <= end)
            .all()
        )
        grouped: Dict[int, List[CommissionLine]] = {}
        for ln in lines:
            grouped.setdefault(ln.salesperson_id, []).append(ln)

        def period_of(sid: int, earned: str) -> Tuple[str, str]:
            if freq.get(sid) == "monthly":
                y, m = int(earned[:4]), int(earned[5:7])
                return f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{monthrange(y, m)[1]:02d}"
            return start, end

        people = []
        for sid, group in grouped.items():
            by_period: Dict[Tuple[str, str], List[CommissionLine]] = {}
            for ln in group:
                by_period.setdefault(period_of(sid, ln.earned_date), []).append(ln)
            periods = []
            for (ps, pe), plines in sorted(by_period.items()):
                sts = [self._settlement_response(s) for s in settlements if s.salesperson_id == sid and s.period_start == ps and s.period_end == pe]
                periods.append(CommissionPeriod(
                    period_start=ps, period_end=pe, label=self._period_label(ps, pe), totals=_totals(plines), lines=plines,
                    unsettled_count=sum(1 for l in plines if l.settlement_id is None), settlements=sts,
                ))
            people.append(CommissionSalespersonReport(
                salesperson_id=sid, salesperson_name=group[0].salesperson_name, settlement_frequency=freq.get(sid, "quarterly"),
                totals=_totals(group), lines=group, periods=periods,
            ))
        people.sort(key=lambda p: p.salesperson_name.lower())
        return CommissionQuarterReport(
            year=year, quarter=quarter, period_start=start, period_end=end, salespeople=people, grand_totals=_totals(lines)
        )
