"""`/internal/v1`: calls from other services only, never routed by the front door (architecture plan, section 2).

Each endpoint is listed for the services that may call it. Anything else is refused, even with a valid identity.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from platform_kit import context
from platform_kit.service_auth import CallerIdentity, ServiceAuthError, ServiceVerifier

log = logging.getLogger("support.internal")

PREFIX = "/internal/v1"

# Which service may call which endpoint. Add a line in the same pull request as the endpoint.
ALLOWED: dict[str, set[tuple[str, str]]] = {
    "hrflow": {
        ("GET", f"{PREFIX}/ping"),
        ("POST", f"{PREFIX}/messages"),
        ("GET", f"{PREFIX}/billing/requests"),  # the daily check (BIL-6)
        ("POST", f"{PREFIX}/billing/requests/{{request_id}}/resend"),
    },
}


async def service_caller(request: Request) -> CallerIdentity:
    """Async on purpose: it runs in the request's own context, so the actor it sets reaches the request log."""
    verifier: ServiceVerifier = request.app.state.service_verifier
    route = request.scope.get("route")
    try:
        caller = verifier.verify(request.headers.get("authorization"), request.method, getattr(route, "path", ""))
    except ServiceAuthError as refused:
        log.warning("service call refused: %s", refused.reason, extra={"event": "service_call_refused"})
        raise HTTPException(status_code=refused.status, detail="service call refused")
    context.set_actor(context.Actor(kind="service", service=caller.service, person_id=caller.person_id))
    log.info("service call accepted", extra={"event": "service_call"})
    return caller


router = APIRouter(prefix=PREFIX, dependencies=[Depends(service_caller)])


@router.get("/ping")
async def ping(caller: CallerIdentity = Depends(service_caller)) -> dict:
    """Proves both services can reach and trust each other (M1 demo)."""
    return {"service": "support", "caller": caller.service, "person": caller.person_id}
