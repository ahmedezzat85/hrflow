"""`/internal/v1/billing/...`: HRFlow's daily check of billing differences (BIL-6). Services only."""
from fastapi import Query, Request

from app.contracts import billing_check
from app.service.internal import router


@router.get("/billing/requests")
def billing_requests(request: Request, after: str | None = Query(None, max_length=36)) -> dict:
    with request.app.state.sessions() as db:
        return billing_check.read_page(db, after)


@router.post("/billing/requests/{request_id}/resend")
def send_billing_request_again(request: Request, request_id: str) -> dict:
    with request.app.state.sessions() as db:
        sent = billing_check.send_again(db, request_id)
        db.commit()
    return {"sent": sent}
