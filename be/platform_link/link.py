"""The parts that use platform_kit: identity checks, sending, receiving. Imported only when the link is on."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from platform_kit import context
from platform_kit.messages import APPLIED, ContractError, Envelope, enqueue, receive
from platform_kit.service_auth import CallerIdentity, ServiceAuthError, ServiceSigner, ServiceVerifier, load_trusted_keys

from config import Config
from finance.services import billing_requests
from platform_link.models import PlatformInbox, PlatformOutbox, PlatformRecordVersion

log = logging.getLogger("hrflow.platform_link")

PRODUCER = "hrflow"
PREFIX = "/internal/v1"
DESTINATIONS = {"support"}

# Which service may call which endpoint. Add a line in the same pull request as the endpoint.
ALLOWED: dict[str, set[tuple[str, str]]] = {
    "support": {
        ("GET", f"{PREFIX}/ping"),
        ("POST", f"{PREFIX}/messages"),
        ("GET", f"{PREFIX}/snapshot/{{kind}}"),
        ("GET", f"{PREFIX}/sign-in/keys"),
        ("POST", f"{PREFIX}/sign-in/token"),
        ("POST", f"{PREFIX}/sign-in/renew"),
        ("POST", f"{PREFIX}/sign-in/end"),
    },
}


def _ping(session, envelope: Envelope) -> None:
    """platform.ping changes nothing: the inbox row is the proof it arrived."""


HANDLERS = {
    ("platform.ping", 1): _ping,
    ("billing.requested", 1): billing_requests.handle_requested,
    ("billing.cancelled", 1): billing_requests.handle_cancelled,
}

# A repeat (or an older version) changes nothing. These messages are still answered, in case the answer never arrived.
ON_REPEAT = {("billing.requested", 1): billing_requests.answer_again}


def make_verifier() -> ServiceVerifier:
    trusted = load_trusted_keys(Config.PLATFORM_TRUSTED_KEYS_FILE) if Config.PLATFORM_TRUSTED_KEYS_FILE else {}
    return ServiceVerifier(PRODUCER, trusted, ALLOWED)


def make_signer() -> ServiceSigner:
    with open(Config.PLATFORM_SIGNING_KEY_FILE, "rb") as f:
        return ServiceSigner(PRODUCER, Config.PLATFORM_SIGNING_KEY_ID, f.read())


def send(session, *, type: str, schema_version: int, record_id: str, record_version: int, payload: dict,
         destination: str = "support") -> PlatformOutbox:
    """Adds a message to HRFlow's outbox in the caller's transaction; the worker delivers it after commit."""
    if destination not in DESTINATIONS:
        raise ValueError(f"unknown destination {destination!r}")
    envelope = Envelope(type=type, schema_version=schema_version, producer=PRODUCER, record_id=str(record_id),
                        record_version=record_version, payload=payload)
    return enqueue(session, PlatformOutbox, envelope, destination)


def build_router(verifier: ServiceVerifier, session_context, person_keys: dict | None = None,
                 person_signer=None) -> APIRouter:
    """`session_context()` gives a database session (HRFlow's get_db_context). `person_keys` is the public key set
    for person tokens (person_tokens.published_keys); without it the keys endpoint does not exist. `person_signer`
    signs the tokens a sign-in code is exchanged for (SIGN-2c) and renewed tokens (SIGN-3b); without it the token
    and renewal endpoints do not exist."""

    async def service_caller(request: Request) -> CallerIdentity:
        route = request.scope.get("route")
        try:
            caller = verifier.verify(request.headers.get("authorization"), request.method, getattr(route, "path", ""))
        except ServiceAuthError as refused:
            log.warning("service call refused: %s", refused.reason)
            raise HTTPException(status_code=refused.status, detail="service call refused")
        context.set_actor(context.Actor(kind="service", service=caller.service, person_id=caller.person_id))
        log.info("service call accepted from %s", caller.service)
        return caller

    router = APIRouter(prefix=PREFIX, dependencies=[Depends(service_caller)], include_in_schema=False)

    @router.get("/ping")
    async def ping(caller: CallerIdentity = Depends(service_caller)) -> dict:
        return {"service": PRODUCER, "caller": caller.service, "person": caller.person_id}

    from platform_link import snapshot

    @router.get("/snapshot/{kind}")
    async def send_everything(kind: str, response: Response, after: str | None = None,
                              caller: CallerIdentity = Depends(service_caller)) -> dict:
        """One page of all products, staff or holidays (MSG-3d). `after` is the `next` of the page before."""
        def run() -> dict:
            with session_context() as session:
                return snapshot.read_page(session, kind, after, PRODUCER)

        try:
            page = await run_in_threadpool(run)
        except snapshot.BadRequest:
            raise HTTPException(status_code=404, detail="no such snapshot")
        response.headers["Cache-Control"] = "no-store"
        return page

    if person_keys is not None:
        keys = {"keys": [dict(k) for k in person_keys["keys"]]}

        @router.get("/sign-in/keys")
        async def sign_in_keys(response: Response, caller: CallerIdentity = Depends(service_caller)) -> dict:
            """Public keys only. Callers cache them and ask again for an unknown key id."""
            response.headers["Cache-Control"] = "max-age=300"
            return keys

    if person_signer is not None:
        from platform_link import sign_in

        @router.post("/sign-in/token")
        async def sign_in_token(request: Request, caller: CallerIdentity = Depends(service_caller)) -> Response:
            """Exchanges a sign-in code for a person token and a renewal credential (OAuth 2, form body)."""
            body = (await request.body()).decode("utf-8", errors="replace")

            def run():
                with session_context() as session:
                    return sign_in.exchange(session, person_signer, caller.service, body)

            status, headers, content = await run_in_threadpool(run)
            return Response(content=content, status_code=status, media_type="application/json",
                            headers={k: v for k, v in headers.items() if k.lower() != "content-type"})

        @router.post("/sign-in/renew")
        async def sign_in_renew(request: Request, caller: CallerIdentity = Depends(service_caller)) -> Response:
            """A new person token for a renewal credential (OAuth 2 refresh grant, form body). The credential stays."""
            body = (await request.body()).decode("utf-8", errors="replace")

            def run():
                with session_context() as session:
                    return sign_in.renew(session, person_signer, caller.service, body)

            status, headers, content = await run_in_threadpool(run)
            return Response(content=content, status_code=status, media_type="application/json",
                            headers={k: v for k, v in headers.items() if k.lower() != "content-type"})

        from platform_link import sign_out

        @router.post("/sign-in/end")
        async def sign_in_end(request: Request, caller: CallerIdentity = Depends(service_caller)) -> Response:
            """Ends the grant of a session the service ended, or every session of the person (SIGN-4b, form body)."""
            body = (await request.body()).decode("utf-8", errors="replace")

            def run():
                with session_context() as session:
                    return sign_out.end(session, caller.service, body)

            status, content = await run_in_threadpool(run)
            return JSONResponse(content, status_code=status, headers={"Cache-Control": "no-store"})

    @router.post("/messages")
    async def receive_message(request: Request, caller: CallerIdentity = Depends(service_caller)) -> dict:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=422, detail="message is not JSON")
        try:
            envelope = Envelope.from_dict(body)
        except ContractError as bad:  # contract, field and rule only: never the refused value
            log.warning("message refused: contract %s, field %s, rule %s", bad.contract, bad.field, bad.rule,
                        extra={"event": "message_refused"})
            raise HTTPException(status_code=422, detail="message does not match its contract")
        if envelope.producer != caller.service:
            raise HTTPException(status_code=403, detail="producer does not match the calling service")
        handler = HANDLERS.get((envelope.type, envelope.schema_version))
        if handler is None:
            raise HTTPException(status_code=422, detail="message type not handled here")
        def store() -> str:  # database work runs off the event loop, so other requests are not held up
            try:
                return apply()
            except billing_requests.UnusableRequest as bad:  # for good: the sender parks it
                log.warning("message refused: type %s, rule %s", envelope.type, bad.rule,
                            extra={"event": "message_refused"})
                raise HTTPException(status_code=422, detail="message cannot be applied")
            except HTTPException:
                raise
            except billing_requests.RequestNotReceived:  # it may overtake its request: the sender tries again
                log.warning("message not applied yet: type %s", envelope.type, extra={"event": "message_deferred"})
                raise HTTPException(status_code=503, detail="message could not be applied yet") from None
            except Exception as error:  # a database error's text holds the values: only its type is logged
                log.error("message not stored: type %s, error %s", envelope.type, type(error).__name__)
                raise HTTPException(status_code=503, detail="message could not be stored") from None

        def apply() -> str:
            with context.continuing(envelope.correlation_id):
                with session_context() as session:
                    outcome = receive(session, PlatformInbox, PlatformRecordVersion, envelope, handler)
                    repeat = ON_REPEAT.get((envelope.type, envelope.schema_version))
                    if outcome != APPLIED and repeat is not None:
                        repeat(session, envelope)
                    session.commit()
                log.info("message %s %s", envelope.type, outcome)
                return outcome

        outcome = await run_in_threadpool(store)
        return {"id": envelope.id, "outcome": outcome}

    return router
