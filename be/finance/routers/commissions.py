"""
be/finance/routers/commissions.py
Sales commissions: salespeople and the quarterly report.
- finance.commission.read (commission list, report; also the salespeople list)
- finance.customer.write may also list salespeople, to fill the customer form's salesperson picker
- finance.commission.write (create, update, deactivate salespeople)
"""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from core.permissions import AccessContext, get_access_context, require_permission
from db import get_db
from finance.commission_statement import build_statement_xlsx
from finance.schemas import (
    CommissionLine,
    CommissionPendingInvoice,
    CommissionPerformanceResponse,
    CommissionPeriodsResponse,
    CommissionQuarterReport,
    CommissionRateSet,
    CommissionStartSet,
    SalespersonCreate,
    SalespersonResponse,
    SalespersonUpdate,
    SettlementCreate,
    SettlementResponse,
)
from finance.services.commissions_service import CommissionsService, quarter_bounds

from finance.deps import get_idempotency_key, get_idempotency_service, get_reports_service
from finance.services.idempotency import IdempotencyService
from finance.services.reports_service import ReportsService

router = APIRouter(prefix="/api/finance", tags=["Finance - Commissions"])


def get_commissions_service(db: Session = Depends(get_db)) -> CommissionsService:
    return CommissionsService(db)


def _salespeople_read_guard(access: AccessContext = Depends(get_access_context)) -> AccessContext:
    perms = access.permissions
    if access.is_super_admin or "finance.commission.read" in perms or "finance.customer.write" in perms:
        return access
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Permission denied: 'finance.commission.read' required")


_salespeople_read_guard.hrflow_permission = "finance.commission.read"


@router.get("/salespeople", response_model=List[SalespersonResponse])
def list_salespeople(
    is_active: Optional[bool] = Query(None),
    access: AccessContext = Depends(_salespeople_read_guard),
    service: CommissionsService = Depends(get_commissions_service),
):
    return service.list_salespeople(is_active=is_active)


@router.post("/salespeople", response_model=SalespersonResponse, status_code=status.HTTP_201_CREATED)
def create_salesperson(
    payload: SalespersonCreate,
    current_user: dict = Depends(require_permission("finance.commission.write")),
    service: CommissionsService = Depends(get_commissions_service),
):
    return service.create_salesperson(payload)


@router.patch("/salespeople/{salesperson_id}", response_model=SalespersonResponse)
def update_salesperson(
    salesperson_id: int,
    payload: SalespersonUpdate,
    current_user: dict = Depends(require_permission("finance.commission.write")),
    service: CommissionsService = Depends(get_commissions_service),
):
    """Updates a salesperson. Deactivate with is_active=false; salespeople are never deleted (commissions keep the link)."""
    return service.update_salesperson(salesperson_id, payload)


@router.get("/commissions", response_model=List[CommissionLine])
def list_commissions(
    salesperson_id: Optional[int] = Query(None),
    year: Optional[int] = Query(None, ge=2000, le=2100),
    quarter: Optional[int] = Query(None, ge=1, le=4, description="Needs year"),
    status_filter: str = Query("accrued", alias="status", pattern="^(accrued|void|all)$"),
    current_user: dict = Depends(require_permission("finance.commission.read")),
    service: CommissionsService = Depends(get_commissions_service),
):
    start = end = None
    if year and quarter:
        start, end = quarter_bounds(year, quarter)
    elif year:
        start, end = f"{year:04d}-01-01", f"{year:04d}-12-31"
    return service.list_commissions(salesperson_id=salesperson_id, start=start, end=end, status=status_filter)


@router.get("/commissions/report", response_model=CommissionQuarterReport)
def commission_quarter_report(
    year: Optional[int] = Query(None, ge=2000, le=2100),
    quarter: Optional[int] = Query(None, ge=1, le=4),
    salesperson_id: Optional[int] = Query(None),
    current_user: dict = Depends(require_permission("finance.commission.read")),
    service: CommissionsService = Depends(get_commissions_service),
):
    """Accrued commissions earned in a calendar quarter (by the date the invoice became fully paid), per salesperson."""
    today = datetime.utcnow()
    year = year or today.year
    quarter = quarter or (today.month - 1) // 3 + 1
    return service.quarter_report(year, quarter, salesperson_id=salesperson_id)


@router.get("/commissions/periods", response_model=CommissionPeriodsResponse)
def commission_periods(
    year: Optional[int] = Query(None, ge=2000, le=2100),
    current_user: dict = Depends(require_permission("finance.commission.read")),
    service: CommissionsService = Depends(get_commissions_service),
):
    """Per salesperson and month or quarter: totals, status and what is still due; earlier unpaid periods included."""
    return service.periods(year or datetime.utcnow().year)


@router.get("/commissions/performance", response_model=CommissionPerformanceResponse)
def commission_performance(
    current_user: dict = Depends(require_permission("finance.commission.read")),
    service: CommissionsService = Depends(get_commissions_service),
):
    """Sales collected (the commission base) and commission by salesperson, customer, product, month and currency."""
    return service.performance()


@router.get("/commissions/subscriptions")
def subscription_commission_setup(
    current_user: dict = Depends(require_permission("finance.commission.read")),
    service: CommissionsService = Depends(get_commissions_service),
):
    """Start date, rates per salesperson and product, and the payments still waiting (REV-S5)."""
    return service.subscription_setup()


@router.put("/commissions/subscriptions/start-date")
def set_subscription_commission_start(
    payload: CommissionStartSet,
    current_user: dict = Depends(require_permission("finance.commission.write")),
    service: CommissionsService = Depends(get_commissions_service),
):
    return service.set_subscription_start(payload.start_date)


@router.put("/commissions/subscriptions/rates")
def set_subscription_commission_rate(
    payload: CommissionRateSet,
    current_user: dict = Depends(require_permission("finance.commission.write")),
    service: CommissionsService = Depends(get_commissions_service),
):
    return service.set_subscription_rate(payload)


@router.get("/commissions/pending-invoices", response_model=List[CommissionPendingInvoice])
def commission_pending_invoices(
    salesperson_id: Optional[int] = Query(None),
    current_user: dict = Depends(require_permission("finance.commission.read")),
    service: CommissionsService = Depends(get_commissions_service),
):
    return service.pending_invoices(salesperson_id=salesperson_id)


@router.get("/commissions/statement.xlsx")
def commission_statement_xlsx(
    salesperson_id: int = Query(...),
    period_start: str = Query(...),
    period_end: str = Query(...),
    current_user: dict = Depends(require_permission("finance.commission.read")),
    service: CommissionsService = Depends(get_commissions_service),
    reports: ReportsService = Depends(get_reports_service),
):
    period = service.statement(salesperson_id, period_start, period_end)
    email = current_user.get("email") or "user"
    content = build_statement_xlsx(period, requested_by=email, generated_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"))
    file_name = f"commission-statement-{period.salesperson_id}-{period.period_start}-{period.period_end}.xlsx"
    reports.record_export_audit(
        report_key="commission_statement",
        export_format="xlsx",
        user_email=email,
        row_count=len(period.lines),
        file_name=file_name,
        filters={"salesperson_id": period.salesperson_id, "period_start": period.period_start, "period_end": period.period_end},
    )
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{file_name}"', "Cache-Control": "no-store"},
    )


def _actor(current_user) -> str:
    return (current_user.get("email") or current_user.get("sub")) if isinstance(current_user, dict) else "user"


@router.post("/commissions/settlements", response_model=SettlementResponse, status_code=status.HTTP_201_CREATED)
def settle_commissions(
    payload: SettlementCreate,
    current_user: dict = Depends(require_permission("finance.commission.write")),
    service: CommissionsService = Depends(get_commissions_service),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    idempotency: IdempotencyService = Depends(get_idempotency_service),
):
    """Confirm that a salesperson's unsettled commissions for a month (employees) or quarter (others) were paid out. Records only; posts nothing to the ledger."""
    return idempotency.execute_idempotent(
        idempotency_key=idempotency_key,
        user_email=current_user.get("email") or "user",
        endpoint_path="/api/finance/commissions/settlements",
        operation_fn=lambda: service.settle(payload, actor=_actor(current_user)),
    )


@router.post("/commissions/settlements/{settlement_id}/undo", response_model=SettlementResponse)
def undo_commission_settlement(
    settlement_id: int,
    current_user: dict = Depends(require_permission("finance.commission.write")),
    service: CommissionsService = Depends(get_commissions_service),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    idempotency: IdempotencyService = Depends(get_idempotency_service),
):
    return idempotency.execute_idempotent(
        idempotency_key=idempotency_key,
        user_email=current_user.get("email") or "user",
        endpoint_path=f"/api/finance/commissions/settlements/{settlement_id}/undo",
        operation_fn=lambda: service.undo_settlement(settlement_id, actor=_actor(current_user)),
    )
