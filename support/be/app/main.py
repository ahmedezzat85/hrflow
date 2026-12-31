"""Support service API and the built Contracts and Support Desk pages (app/pages.py)."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.engine import Engine

from platform_kit.db import make_engine
from platform_kit.logs import configure_logging
from platform_kit.service_auth import ServiceVerifier, load_trusted_keys
from platform_kit.web import CorrelationMiddleware

from app.clients import api as clients
from app.config import Settings, load_settings
from app.contracts import api as contracts
from app.desk import api as desk
from app.migrate import head_revision
from app.pages import add_pages
from app.registry import load_message_handlers
from app.request_checks import RequestChecks, public_origin
from app.service import inbox as _inbox  # noqa: F401  (adds POST /internal/v1/messages)
from app.service import internal, sign_in as sign_in_module
from app.service.session import make_session_factory


def build_verifier(settings: Settings) -> ServiceVerifier:
    """With no trusted keys configured, every internal call is refused."""
    trusted = load_trusted_keys(settings.trusted_keys_file) if settings.trusted_keys_file else {}
    return ServiceVerifier("support", trusted, internal.ALLOWED)


def _invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """Says which field is wrong and why. FastAPI's own answer also repeats what was sent, which may be personal data."""
    return JSONResponse({"detail": [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]}, status_code=422)


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    verifier: ServiceVerifier | None = None,
    pages_dir: Path | None = None,
    sign_in: "sign_in_module.SignIn | None" = None,
) -> FastAPI:
    settings = settings or load_settings()
    own_origin = public_origin(settings.public_origin, settings.environment)  # refuses to start without it
    if engine is None:
        if not settings.database_url:
            raise RuntimeError("SUPPORT_DATABASE_URL is not set")
        engine = make_engine(settings.database_url, application_name="support")

    configure_logging("support", settings.log_level)
    app = FastAPI(title="Support service", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(RequestChecks, own_origin=own_origin)
    app.add_middleware(CorrelationMiddleware)
    app.state.engine = engine
    app.state.sessions = make_session_factory(engine)
    app.state.service_verifier = verifier or build_verifier(settings)
    app.state.sign_in = sign_in or sign_in_module.build_sign_in(settings)
    app.state.files_root = settings.files_root
    app.state.file_scanner = None  # none is connected: a new file waits to be checked and cannot be opened
    load_message_handlers()
    clients.set_guard(contracts.LineGuard(), desk.SystemGuard(), desk.TicketGuard())  # clients may not call these, so handed in here
    app.include_router(internal.router)
    app.include_router(sign_in_module.router)
    app.include_router(clients.router)
    app.include_router(clients.product_router)
    app.include_router(clients.record_router)
    app.include_router(clients.distributor_router)
    app.include_router(contracts.router)
    app.include_router(contracts.import_router)
    app.include_router(contracts.move_router)
    app.include_router(contracts.grace_router)
    app.include_router(contracts.free_year_router)
    app.include_router(contracts.sla_router)
    app.include_router(contracts.dashboard_router)
    app.include_router(contracts.renewal_router)
    app.include_router(contracts.answering_router)
    app.include_router(contracts.direct_router)
    app.include_router(contracts.cover_router)
    app.include_router(contracts.document_router)
    app.include_router(desk.release_router)
    app.include_router(desk.system_router)
    app.include_router(desk.site_list_router)
    app.include_router(desk.ticket_router)
    app.include_router(desk.step_router)
    app.include_router(desk.session_router)
    app.include_router(desk.place_ticket_router)
    app.include_router(desk.thread_router)
    app.include_router(desk.file_router)
    app.include_router(desk.queue_router)
    app.include_router(desk.notice_router)
    app.include_router(desk.fault_router)
    app.include_router(contracts.billing_router)
    app.include_router(contracts.hourly_rate_router)
    app.include_router(desk.offer_router)
    app.include_router(desk.charge_router)
    app.include_router(desk.decision_router)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    expected = head_revision()

    @app.get("/api/health")
    def health() -> dict:
        """The process is up. Says nothing about the database."""
        return {"status": "ok", "service": "support"}

    @app.get("/api/health/ready")
    def ready():
        """Ready only when the database answers and its schema matches this code. The service never migrates
        itself: a pending migration keeps it not-ready until the separate migration step has run."""
        try:
            with engine.connect() as conn:
                exists = conn.execute(text("SELECT to_regclass('service.alembic_version')")).scalar()
                current = (
                    conn.execute(text("SELECT version_num FROM service.alembic_version")).scalar() if exists else None
                )
        except Exception:
            return JSONResponse({"status": "not ready", "reason": "database unavailable"}, status_code=503)
        if current != expected:
            return JSONResponse({"status": "not ready", "reason": "migrations pending"}, status_code=503)
        return {"status": "ready", "schema": current}

    add_pages(app, pages_dir)
    return app


def app_factory() -> FastAPI:
    return create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run(app_factory(), host="0.0.0.0", port=8000)
