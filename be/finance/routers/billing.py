"""
be/finance/routers/billing.py
Billing requests from Contracts, as Finance handles them. Matching a payer (BIL-7):
 - finance.invoice.read and finance.customer.read  (waiting requests, the matching window)
 - finance.customer.write                          (match a payer, correct a match)
Refusing a request (BIL-2a), reissuing its voided invoice (BIL-5) and confirming a link to an invoice Finance has
(BIL-3d), on `request_router`: finance.invoice.write.
The daily check (BIL-6), also on `request_router`: finance.invoice.read to see, finance.invoice.write to act.
Mounted only when PLATFORM_LINK_ENABLED is on (main.py, the link block); off, the routes do not exist.
"""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from core.permissions import get_current_user_permissions, require_permission
from db import get_db, get_session_factory
from finance.schemas import CustomerCreate
from finance.services import billing_requests, invoice_linking, payer_matching
from platform_link import billing_check

router = APIRouter(
    prefix="/api/finance/billing", tags=["Finance - Billing from Contracts"],
    dependencies=[Depends(require_permission("finance.invoice.read")),
                  Depends(require_permission("finance.customer.read"))],
)


request_router = APIRouter(prefix="/api/finance/billing", tags=["Finance - Billing from Contracts"])


class RefusalRequest(BaseModel):
    reason: str = Field(..., max_length=2000)

    @field_validator("reason")
    @classmethod
    def required(cls, value: str) -> str:
        value = value.strip()
        if not value or any(c == "\x00" or "\ud800" <= c <= "\udfff" for c in value):
            raise ValueError("Say what Contracts should change.")
        return value


@request_router.post("/requests/{request_id}/refuse")
def refuse_request(
    request_id: int,
    payload: RefusalRequest,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    db: Session = Depends(get_db),
):
    actor = current_user.get("email") or current_user.get("sub") or "user"
    return billing_requests.refuse(db, request_id, reason=payload.reason, actor=actor)


class ReissueRequest(BaseModel):
    invoice_id: int  # the voided invoice to replace, so that a second press makes nothing


@request_router.post("/requests/{request_id}/reissue")
def reissue_invoice(
    request_id: int,
    payload: ReissueRequest,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    db: Session = Depends(get_db),
):
    actor = current_user.get("email") or current_user.get("sub") or "user"
    return billing_requests.reissue(db, request_id, invoice_id=payload.invoice_id, actor=actor)


@request_router.get("/differences", dependencies=[Depends(require_permission("finance.invoice.read"))])
def differences(db: Session = Depends(get_db)):
    return billing_check.listed(db)


@request_router.post("/differences/check", dependencies=[Depends(require_permission("finance.invoice.write"))])
def check_now(db: Session = Depends(get_db)):
    billing_check.run_check(get_session_factory())
    return billing_check.listed(db)


@request_router.post("/differences/{difference_id}/send-again")
def send_difference_again(
    difference_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    db: Session = Depends(get_db),
):
    actor = current_user.get("email") or current_user.get("sub") or "user"
    return billing_check.send_again(db, difference_id, actor=actor)


class LinkRequest(BaseModel):
    invoice_id: int  # the invoice the window showed
    accepted_warnings: list[str] = Field(default_factory=list, max_length=5)  # what differs, as the person confirmed


@router.get("/links")
def waiting_links(db: Session = Depends(get_db)):
    return invoice_linking.waiting(db)


@router.get("/requests/{request_id}/link")
def compare_link(request_id: int, db: Session = Depends(get_db)):
    return invoice_linking.compare(db, request_id)


@request_router.post("/requests/{request_id}/link")
def confirm_link(
    request_id: int,
    payload: LinkRequest,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    held: set = Depends(get_current_user_permissions),
    db: Session = Depends(get_db),
):
    actor = current_user.get("email") or current_user.get("sub") or "user"
    return invoice_linking.confirm(db, request_id, invoice_id=payload.invoice_id, actor=actor,
                                   may_match="finance.customer.write" in held,
                                    accepted=payload.accepted_warnings)


class PayerMatchRequest(BaseModel):
    customer_id: Optional[int] = None
    new_customer: Optional[CustomerCreate] = None
    expected_customer_id: Optional[int] = None  # the match the screen showed; None when it showed none

    @model_validator(mode="after")
    def one_choice(self):
        if (self.customer_id is None) == (self.new_customer is None):
            raise ValueError("Choose a customer or enter a new one.")
        return self


@router.get("/waiting")
def waiting_requests(db: Session = Depends(get_db)):
    return payer_matching.waiting(db)


@router.get("/matches")
def payer_matches(db: Session = Depends(get_db)):
    return payer_matching.matches(db)


@router.get("/requests/{request_id}/payer")
def payer_of_request(request_id: int, db: Session = Depends(get_db)):
    return payer_matching.payer_of(db, request_id)


@router.post("/requests/{request_id}/match")
def match_payer(
    request_id: int,
    payload: PayerMatchRequest,
    current_user: dict = Depends(require_permission("finance.customer.write")),
    db: Session = Depends(get_db),
):
    actor = current_user.get("email") or current_user.get("sub") or "user"
    return payer_matching.match_payer(
        db, request_id, actor=actor, customer_id=payload.customer_id, new_customer=payload.new_customer,
        expected_customer_id=payload.expected_customer_id,
    )
