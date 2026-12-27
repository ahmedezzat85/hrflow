"""ASGI middleware: one correlation id per request, and one log line per request without its query string."""
import logging
import time

from platform_kit import context
from platform_kit.logs import mark_logged

log = logging.getLogger("platform_kit.request")

HEADER = b"x-correlation-id"


class CorrelationMiddleware:
    """Accepts a caller's X-Correlation-Id if it is well formed, otherwise makes one, and returns it.
    Logs method, path and status only: never the query string, headers or body. An unexpected error is logged once,
    with the tracking id."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(HEADER, b"").decode("latin-1")
        cid = context.accept_correlation_id(incoming)
        token = context.set_correlation_id(cid)
        actor_token = context.set_actor(None)  # each request starts with nobody; auth sets who it is
        started = time.monotonic()
        status = {"code": 500}

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                message.setdefault("headers", [])
                message["headers"] = list(message["headers"]) + [(HEADER, cid.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception as exc:
            # Logged here, once, while the tracking id is still set; the server's own report comes after it is
            # cleared and is dropped (platform_kit.logs).
            log.error("unexpected error", exc_info=exc,
                      extra={"event": "unexpected_error", "method": scope.get("method"), "path": scope.get("path")})
            mark_logged(exc)
            raise
        finally:
            log.info(
                "request",
                extra={
                    "event": "request",
                    "method": scope.get("method"),
                    "path": scope.get("path"),
                    "status": status["code"],
                    "duration_ms": round((time.monotonic() - started) * 1000, 1),
                },
            )
            context.reset_actor(actor_token)
            context.reset_correlation_id(token)
