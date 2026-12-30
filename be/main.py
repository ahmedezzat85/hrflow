"""
main.py
HRFlow backend - FastAPI REST API on a SQL database (SQLAlchemy + Alembic), with
employee documents and company-wide documents (Document Hub) in a file store
(Google Drive or the local files root). Google Sheets is an export destination only.

This file is intentionally thin: it wires up the app, security/logging
middleware, and includes each domain's router. Endpoint logic lives in
routers/*.py, and shared cross-router helpers live in deps.py and
services/*.py. See docs/analysis/architecture-review-plan.md for the
router-decomposition rationale (this refactor is a pure structural move -
no behavior change from the previous single-file main.py).
"""
import time
from sqlalchemy.exc import IntegrityError
import uuid
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from auth import set_session_cookie
from config import Config
from finance.period_lock import PeriodClosedError
from logging_config import setup_logging, get_logger

from routers import auth as auth_router
from routers import employees as employees_router
from routers import documents as documents_router
from routers import requests as requests_router
from routers import vacations as vacations_router
from routers import holidays as holidays_router
from routers import history_import as history_import_router
from routers import insurance as insurance_router
from routers import salary as salary_router
from routers import system as system_router
from routers import salary_payment_docs as salary_payment_docs_router
from routers import employee_bank_accounts as employee_bank_accounts_router
from routers import social_insurance as social_insurance_router
from routers import tax_method as tax_method_router
from routers import export as export_router
from routers import access as access_router

from finance.routers import sales_invoices as finance_sales_invoices_router
from finance.routers import bills as finance_bills_router
from finance.routers import payroll as finance_payroll_router
from finance.routers import bank_accounts as finance_bank_accounts_router
from finance.routers import subscriptions as finance_subscriptions_router
from finance.routers import reports as finance_reports_router
from finance.routers import customers as finance_customers_router
from finance.routers import vendors as finance_vendors_router
from finance.routers import categories as finance_categories_router
from finance.routers import products as finance_products_router
from finance.routers import commissions as finance_commissions_router
from finance.routers import revenue as finance_revenue_router
from finance.routers import payment_types as finance_payment_types_router
from finance.routers import transactions as finance_transactions_router
from finance.routers import transfers as finance_transfers_router
from finance.routers import cheques as finance_cheques_router
from finance.routers import statements as finance_statements_router
from finance.routers import rules as finance_rules_router
from finance.routers import activity as finance_activity_router
from finance.routers import observability as finance_observability_router
from finance.routers import statutory as finance_statutory_router
from finance.routers import compensation_plans as finance_compensation_plans_router
from finance.routers import imports as finance_imports_router
from finance.routers import company as finance_company_router
from analytics import router as analytics_router



# Re-exported here so existing code/tests that reach into main.py for
# these pure-logic helpers (e.g. be/tests/test_salary_logic.py) keep
# working unmodified after the router split. New code should import
# them from their real homes (routers.insurance / services.uploads)
# instead.
from routers.insurance import compute_consumption as _compute_consumption
from services.uploads import (
    safe_content_disposition_filename as _safe_content_disposition_filename,
    detect_file_signature as _detect_file_signature,
)

setup_logging()
logger = get_logger("main")

# Fails fast (before the app accepts any traffic) if security-critical
# settings are missing or unsafe. See docs/analysis/security-analysis-plan.md
# (Phase 1) and config.py's Config.validate() for details.
Config.validate()

_docs_kwargs = (dict(docs_url=None, redoc_url=None, openapi_url=None) if Config.IS_PRODUCTION else {})
app = FastAPI(title="HRFlow API", version="2.12.0",
              description="HR and finance management backend - SQL database, Google Drive or local document storage, Sign in with Google.",
              **_docs_kwargs)

origins = ["*"] if Config.ALLOWED_ORIGINS == "*" else Config.ALLOWED_ORIGINS.split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

logger.info(
    "HRFlow API starting up (version=2.12.0, environment=%s, allowed_origins=%s)",
    Config.ENVIRONMENT, origins,
)

try:
    from db import init_db
    init_db()
except Exception as _init_err:
    logger.error("Database initialization failed: %s", _init_err, exc_info=True)

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://accounts.google.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
    "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' https://accounts.google.com; "
    "frame-src https://accounts.google.com blob:; "
    "frame-ancestors 'self';"
)

@app.exception_handler(IntegrityError)
async def database_rule_handler(request: Request, exc: IntegrityError):
    """A database constraint refused the write (a malformed date, a duplicate, a missing reference...). Answer 409 with a plain
    message instead of a 500; the details go to the log, never to the client."""
    logger.warning("Database rule refused %s %s: %s", request.method, request.url.path, str(getattr(exc, "orig", exc))[:300])
    return JSONResponse(status_code=409, content={"detail": "The data breaks a rule of the database (for example a date that is not "
                                                            "YYYY-MM-DD, a duplicate, or a reference to something that does not exist)."})


@app.exception_handler(PeriodClosedError)
async def closed_period_handler(request: Request, exc: PeriodClosedError):
    """A ledger posting into a closed reconciliation month reached the flush-time lock (finance/period_lock.py)
    without the service turning it into an HTTP error first. Same 400 and message the posting paths give."""
    logger.warning("Closed-period lock refused %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=400, content={"detail": str(exc)})


_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def refuse_cross_site_writes(request: Request, call_next):
    """CSRF guard (audit 2026-11, L-2). The session cookie is SameSite=Lax, which stops other sites; this also stops
    a sibling subdomain or a misconfigured proxy. A state-changing request that carries the session cookie and an
    Origin header must come from this site or from ALLOWED_ORIGINS. Requests without an Origin (non-browser clients)
    and API-token requests (no cookie) are unaffected. Skipped when ALLOWED_ORIGINS is "*" (local prototyping)."""
    if (request.method in _UNSAFE_METHODS and Config.ALLOWED_ORIGINS != "*"
            and Config.SESSION_COOKIE_NAME in request.cookies):
        origin = request.headers.get("origin")
        if origin:
            from urllib.parse import urlsplit
            allowed = {o.strip().rstrip("/") for o in Config.ALLOWED_ORIGINS.split(",") if o.strip()}
            same_site = urlsplit(origin).netloc.lower() == (request.headers.get("host") or "").lower()
            if not same_site and origin.rstrip("/") not in allowed:
                logger.warning("Refused cross-site %s %s from origin %s", request.method, request.url.path, origin)
                return JSONResponse(status_code=403, content={"detail": "Cross-site request refused."})
    return await call_next(request)


@app.middleware("http")
async def refuse_cross_site_reads(request: Request, call_next):
    """SIGN-5b, link on only: a page on another hostname cannot read under /api (browser_reads.py). Skipped, like
    the write check, when ALLOWED_ORIGINS is "*" (local prototyping; refused in production)."""
    if Config.PLATFORM_LINK_ENABLED and Config.ALLOWED_ORIGINS != "*":
        from browser_reads import allowed_origins, read_refusal
        headers = {k: request.headers[k] for k in ("origin", "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest")
                   if k in request.headers}
        reason = read_refusal(request.method, request.url.path, headers, request.headers.get("host", ""),
                              allowed_origins(Config.ALLOWED_ORIGINS))
        if reason:
            logger.warning("Refused cross-site %s %s: %s", request.method, request.url.path, reason)
            return JSONResponse(status_code=403, content={"detail": "Cross-site request refused."})
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = _CSP_POLICY
    if Config.IS_PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

@app.middleware("http")
async def renew_session_cookie(request: Request, call_next):
    """get_current_user leaves a renewed session token on request.state when Google confirmed the session;
    it is handed to the browser here so it also reaches streamed and file responses."""
    response = await call_next(request)
    renewed = getattr(request.state, "refreshed_session_token", None)
    if renewed:
        set_session_cookie(response, renewed[0], renewed[1])
    return response


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Logs every request with a correlation id, status code and duration.
    Propagates client correlation IDs across logging and diagnostics.
    On unhandled exceptions, logs the full traceback and returns a 500 so
    the client never sees an opaque 502 without a trace in the logs."""
    correlation_id = request.headers.get("X-Correlation-ID") or request.headers.get("X-Request-ID")
    request_id = correlation_id if correlation_id else uuid.uuid4().hex[:8]
    start = time.time()
    logger.info("[%s] --> %s %s", request_id, request.method, request.url.path)
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = round((time.time() - start) * 1000, 1)
        logger.exception("[%s] Unhandled exception while processing %s %s (after %sms)", request_id, request.method, request.url.path, duration_ms)
        return JSONResponse(status_code=500, content={"detail": "Internal server error. Check backend logs for request id " + request_id})
    duration_ms = round((time.time() - start) * 1000, 1)
    log_fn = logger.warning if response.status_code >= 400 else logger.info
    log_fn("[%s] <-- %s %s %s (%sms)", request_id, request.method, request.url.path, response.status_code, duration_ms)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Correlation-ID"] = request_id
    return response

app.include_router(auth_router.router)
app.include_router(employees_router.router)
app.include_router(documents_router.router)
app.include_router(requests_router.router)
app.include_router(vacations_router.router)
app.include_router(holidays_router.router)
app.include_router(history_import_router.router)
app.include_router(insurance_router.router)
app.include_router(salary_router.router)
app.include_router(system_router.router)
app.include_router(salary_payment_docs_router.router)
app.include_router(salary_payment_docs_router.compat_router)
app.include_router(employee_bank_accounts_router.router)
app.include_router(social_insurance_router.router)
app.include_router(tax_method_router.router)
app.include_router(export_router.router)
app.include_router(access_router.router)

# Finance Module
app.include_router(finance_sales_invoices_router.router)
app.include_router(finance_bills_router.router)
app.include_router(finance_payroll_router.router)
app.include_router(finance_bank_accounts_router.router)
app.include_router(finance_subscriptions_router.router)
app.include_router(finance_reports_router.router)
app.include_router(finance_customers_router.router)
app.include_router(finance_vendors_router.router)
app.include_router(finance_categories_router.router)
app.include_router(finance_products_router.router)
app.include_router(finance_commissions_router.router)
app.include_router(finance_revenue_router.router)
app.include_router(finance_payment_types_router.router)
app.include_router(finance_transactions_router.router)
app.include_router(finance_transfers_router.router)
app.include_router(finance_cheques_router.router)
app.include_router(finance_statements_router.router)
app.include_router(finance_rules_router.router)
app.include_router(finance_activity_router.router)
app.include_router(finance_observability_router.router)
app.include_router(finance_statutory_router.router)
app.include_router(finance_compensation_plans_router.router)
app.include_router(finance_imports_router.router)
app.include_router(finance_company_router.router)
app.include_router(analytics_router.router)

# Link to the Support service (MSG-1d). Mounted only when PLATFORM_LINK_ENABLED is on; off, nothing here runs.
if Config.PLATFORM_LINK_ENABLED:
    from db import get_db_context
    from platform_link.link import build_router, make_verifier
    from platform_link.person_tokens import make_person_signer, published_keys
    from platform_link.sign_in import build_authorize_router

    _person_signer = make_person_signer()
    app.include_router(build_router(make_verifier(), get_db_context, published_keys(_person_signer), _person_signer))
    app.include_router(build_authorize_router())  # GET /api/auth/app/authorize, the browser's sign-in step (SIGN-2c)
    from routers import home as home_router

    app.include_router(home_router.router)  # GET /api/home/waiting, what waits on each home card (SIGN-6e)
    from platform_link.sign_out import build_router as build_sign_out_router
    app.include_router(build_sign_out_router())  # sign out everywhere, own and by an administrator (SIGN-4b)
    from finance.routers import billing as finance_billing_router
    app.include_router(finance_billing_router.router)  # /api/finance/billing, payer matching (BIL-7)
    app.include_router(finance_billing_router.request_router)  # refusing a request (BIL-2a), reissuing (BIL-5)
    logger.info("Platform link on: /internal/v1 accepts calls from listed services")




