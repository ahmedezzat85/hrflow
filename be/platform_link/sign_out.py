"""Sign-out across HRFlow and the company services (SIGN-4b). Imported only when the link is on.

| Action                                   | Ends                                                    | API tokens |
|------------------------------------------|---------------------------------------------------------|------------|
| Sign out in Contracts or Support Desk    | that Support session; Support ends its grant here       | kept       |
| Sign out in HRFlow (/api/auth/logout)    | that HRFlow session; its grants end at their next renewal | kept     |
| Sign out everywhere, the person's own    | every HRFlow session and grant of the person            | kept       |
| Sign out everywhere, by an administrator | the same, for the chosen person (system.users.manage)   | cancelled  |

Endpoints:
  POST /internal/v1/sign-in/end               Support's backend, with its service identity and the renewal
                                              credential of the session it just ended (form: token, everywhere=1)
  POST /api/auth/logout-everywhere            the browser: the person's own, from HRFlow's account menu
  POST /api/access/users/{id}/sign-out-everywhere   the Access page: an administrator's, for another person

Ending sessions also tells Support through `access.changed` (SIGN-4a, auth.revoke_user_sessions), so the person's
other Support sessions end at their next request. Every "everywhere" action is written to the audit log with who did
it and to whom. The renewal credential is never logged or returned.
"""
import logging
from datetime import datetime
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from config import Config
from db import get_db
from models_db import UserDB
from platform_link.models import AppGrant
from platform_link.sign_in import _hash

log = logging.getLogger("hrflow.platform_link.sign_out")

END_PATH = "/internal/v1/sign-in/end"
LOGOUT_EVERYWHERE_PATH = "/api/auth/logout-everywhere"
ADMIN_PATH = "/api/access/users/{user_id}/sign-out-everywhere"


def _end_grants(db: Session, user_id: int) -> None:
    db.execute(update(AppGrant).where(AppGrant.user_id == user_id, AppGrant.ended_at.is_(None))
               .values(ended_at=datetime.utcnow()).execution_options(synchronize_session=False))


def _audit(db: Session, action: str, actor_email: str, user: UserDB, details: str) -> None:
    """Staged on the same session as the change, so the action and its audit entry commit together or not at all."""
    from models_db import AuditLogDB

    db.add(AuditLogDB(timestamp=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), actor_email=actor_email,
                      action=action, target_type="user", target_id=str(user.id), details=details))


def everywhere(db: Session, user: UserDB, *, actor_email: str, by_admin: bool, via: str) -> int:
    """Ends every HRFlow session and app grant of `user` and writes the audit entry, in one transaction: a failure
    leaves nothing changed. An administrator's action also cancels the person's API tokens; the person's own keeps
    them. Returns how many HRFlow sessions were live."""
    from auth import revoke_user_sessions

    try:
        # The sessions first: `access.changed` is noted for the services where the person still has a live grant.
        ended = revoke_user_sessions(db, user.id, cancel_api_tokens=by_admin, commit=False)
        _end_grants(db, user.id)
        tokens = "API tokens cancelled" if by_admin else "API tokens kept"
        _audit(db, "user.sign_out_everywhere", actor_email, user,
               f"by={'administrator' if by_admin else 'self'}; from={via}; sessions_ended={ended}; {tokens}")
        db.commit()
    except Exception:
        db.rollback()
        raise
    log.info("signed out everywhere (%s, from %s): %d HRFlow session(s) ended",
             "administrator" if by_admin else "own", via, ended)
    return ended


# ---- Support's backend ------------------------------------------------------------------------------------------

def _form_value(form: dict, name: str) -> str | None:
    values = form.get(name) or []
    return values[0] if len(values) == 1 else None


def end(db: Session, caller_service: str, body: str) -> tuple[int, dict]:
    """A service ended a session and asks HRFlow to end its grant, or every session of the person. The renewal
    credential of that session proves which grant. Ending a grant always answers 200, also for an unknown or ended
    one, as for OAuth 2 token revocation; "everywhere" with such a credential answers 400 `invalid_grant`."""
    try:
        form = parse_qs(body, keep_blank_values=True, strict_parsing=False, max_num_fields=10)
    except ValueError:
        form = {}
    token = _form_value(form, "token")
    all_sessions = _form_value(form, "everywhere") == "1"
    if not token or len(token) > 200:
        return 400, {"error": "invalid_request"}
    grant = db.execute(select(AppGrant).where(AppGrant.renewal_hash == _hash(token))).scalar_one_or_none()
    live = grant is not None and grant.service == caller_service and grant.ended_at is None
    if not all_sessions:
        if live:
            grant.ended_at = datetime.utcnow()
            db.commit()
            log.info("sign-out from %s: its grant ended", caller_service)
        return 200, {"ended": "grant"}
    user = db.get(UserDB, grant.user_id) if live else None
    if user is None or user.archived_at is not None:
        log.info("sign-out everywhere from %s refused: grant unknown or ended", caller_service)
        return 400, {"error": "invalid_grant"}
    ended = everywhere(db, user, actor_email=user.email, by_admin=False, via=caller_service)
    return 200, {"ended": "everywhere", "hrflow_sessions": ended}


# ---- HRFlow's own screens ---------------------------------------------------------------------------------------

def build_router() -> APIRouter:
    from auth import clear_session_cookie, decode_session_token, get_current_user
    from core.permissions import require_permission

    router = APIRouter(include_in_schema=False)

    @router.post(LOGOUT_EVERYWHERE_PATH)
    def logout_everywhere(request: Request, response: Response, db: Session = Depends(get_db),
                          current_user: dict = Depends(get_current_user)):
        """The person's own "Sign out everywhere": every browser and both services. API tokens stay."""
        payload = decode_session_token(request.cookies.get(Config.SESSION_COOKIE_NAME, ""))
        if current_user.get("api_token_id") or not payload or not payload.get("sid"):
            raise HTTPException(status_code=403, detail="Sign out everywhere needs a signed-in browser.")
        user = db.get(UserDB, current_user["user_id"])
        everywhere(db, user, actor_email=user.email, by_admin=False, via="hrflow")
        clear_session_cookie(response)
        return {"message": "Signed out everywhere", "api_tokens_kept": True}

    @router.post(ADMIN_PATH)
    def admin_sign_out_everywhere(user_id: int = Path(..., description="User to sign out"),
                                  db: Session = Depends(get_db),
                                  current_user: dict = Depends(require_permission("system.users.manage"))):
        """An administrator signs a person out of every browser and both services, and cancels their API tokens."""
        if current_user.get("api_token_id"):
            raise HTTPException(status_code=403, detail="Sign out everywhere needs a signed-in browser.")
        user = db.get(UserDB, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        ended = everywhere(db, user, actor_email=current_user["email"], by_admin=True, via="hrflow")
        return {"message": "Signed out everywhere", "sessions_ended": ended, "api_tokens_cancelled": True}

    return router
