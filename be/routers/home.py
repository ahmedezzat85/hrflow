"""
be/routers/home.py
SIGN-6e: GET /api/home/waiting, what waits for this person on each HRFlow card of the home page (SIGN-6c).

- Only while PLATFORM_LINK_ENABLED is on; otherwise 404, as there is no home page with cards. That check runs first.
- Guarded by the keys that act on a counted item; a person with none of them gets 403, and the page then shows
  "Nothing is waiting for you" on each HRFlow card, which is true for them.
- Only the cards this person sees (hrflow_areas, admin portal), and in each only the counts whose key they hold. The
  counts follow the rule of the button that acts on the item (finance/waiting.py, services/requests_waiting.py).
- Each count runs on its own: one that fails marks its card "failed" ("cannot be checked") and the others still
  answer. The log names the count, never the person or the data.
- Contracts and Support Desk are not counted here (m2-story-plans.md, SIGN-6e "Not included").

Answer: {"cards": {"finance": {"state": "ok" | "failed", "items": [{"id": "bills_to_approve", "count": 2}]}, ...}}.
Items with a count of 0 are left out, so an "ok" card with no items has nothing waiting.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from config import Config
from core.permissions import AccessContext, hrflow_areas, require_any_permission, resolve_access
from db import get_db
from finance import waiting as finance_waiting
from logging_config import get_logger
from services import requests_waiting

logger = get_logger("main")
router = APIRouter(prefix="/api/home", tags=["Home"])

# Per card: (count id, key that acts on it, count). Order is the order shown.
_COUNTS = {
    "finance": (
        ("bills_to_approve", "finance.bill.approve",
         lambda db, ctx: finance_waiting.bills_to_approve(db, ctx.email, ctx.is_super_admin)),
        ("payment_details_to_verify", "finance.vendor_payment.verify",
         lambda db, ctx: finance_waiting.payment_details_to_verify(db)),
    ),
    "payroll": (
        ("payroll_runs_to_approve", "finance.payroll.approve",
         lambda db, ctx: finance_waiting.payroll_runs_to_approve(db, ctx.email, ctx.permissions, ctx.is_super_admin)),
    ),
    "hr": (
        ("requests_to_approve", "hr.request.write", lambda db, ctx: requests_waiting.requests_to_approve(db)),
    ),
    "system": (),
}


def _count(db: Session, ctx: AccessContext, count_id: str, fn):
    """One count in its own savepoint, so a failing one leaves the session usable for the next."""
    try:
        with db.begin_nested():
            return int(fn(db, ctx))
    except Exception:  # noqa: BLE001 - any failure only marks this count; the others still answer
        logger.warning("home waiting: the %s count failed", count_id)
        return None


def waiting_for(db: Session, ctx: AccessContext) -> dict:
    perms = set(ctx.permissions)
    areas = hrflow_areas(perms) if ctx.portal == "admin" else []
    cards = {}
    for area in areas:
        state, items = "ok", []
        for count_id, key, fn in _COUNTS.get(area, ()):
            if key not in perms:
                continue
            n = _count(db, ctx, count_id, fn)
            if n is None:
                state = "failed"
            elif n > 0:
                items.append({"id": count_id, "count": n})
        cards[area] = {"state": state, "items": items}
    return {"cards": cards}


COUNT_KEYS = tuple(sorted({key for counts in _COUNTS.values() for _, key, _ in counts}))


def _link_on():
    if not Config.PLATFORM_LINK_ENABLED:
        raise HTTPException(status_code=404, detail="Not Found")


@router.get("/waiting", dependencies=[Depends(_link_on)])
def api_home_waiting(
    request: Request,
    current_user: dict = Depends(require_any_permission(*COUNT_KEYS)),
    db: Session = Depends(get_db),
):
    ctx: AccessContext = getattr(request.state, "access_context", None) or resolve_access(db, current_user)
    return waiting_for(db, ctx)
