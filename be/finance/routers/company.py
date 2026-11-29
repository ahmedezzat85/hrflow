"""
be/finance/routers/company.py
The company's legal entities and record defaults for the browser forms (audit 2026-11, M-9). Read-only: the values
live in finance/company_defaults.py.
"""
from fastapi import APIRouter, Depends

from core.permissions import require_any_permission
from finance import company_defaults

router = APIRouter(prefix="/api/finance", tags=["Finance - Company"])


@router.get("/company-defaults")
def get_company_defaults(
    current_user: dict = Depends(require_any_permission(
        "finance.bill.read", "finance.invoice.read", "finance.customer.read", "finance.vendor.read",
        "finance.account.read",
    )),
):
    """Legal entities a bill can belong to, the form's default entity, and the defaults a new customer or vendor
    starts with."""
    return company_defaults.as_dict()
