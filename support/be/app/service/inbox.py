"""Receiving messages from HRFlow: POST /internal/v1/messages (MSG-1b).

Each message type has one handler. A module registers its own in its `handlers.py`, which
app.registry.load_message_handlers imports, so this module knows no other. A handler changes only the tables of the
module that owns that data, through that module's api; the audit records the calling service and the person behind the
change.
"""
import logging

from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from platform_kit import context
from platform_kit.messages import ContractError, Envelope, receive
from platform_kit.service_auth import CallerIdentity

from app.service.internal import router, service_caller
from app.service.models import Inbox, RecordVersion
from app.service.sign_in import apply_access_change

log = logging.getLogger("support.inbox")


def _ping(session, envelope: Envelope) -> None:
    """platform.ping changes nothing: the inbox row is the proof it arrived."""


HANDLERS = {
    ("platform.ping", 1): _ping,
    ("access.changed", 1): apply_access_change,  # SIGN-4a
}


class CannotStore(ValueError):
    """The message follows its contract, but Support cannot hold what it says. It is refused and changes nothing; the
    sender parks it. The text is logged: a position and a rule, never a value from the message."""


def register(message_type: str, schema_version: int):
    """Makes the function the handler of one message type: `handler(session, envelope)`, in the inbox transaction."""
    def add(handler):
        if HANDLERS.setdefault((message_type, schema_version), handler) is not handler:
            raise RuntimeError(f"{message_type} v{schema_version} has two handlers")
        return handler
    return add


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

    sessions = request.app.state.sessions

    def store() -> str:  # database work runs off the event loop, so other requests are not held up
        with context.continuing(envelope.correlation_id):
            with sessions() as session:
                outcome = receive(session, Inbox, RecordVersion, envelope, handler)
                session.commit()
            log.info("message %s %s", envelope.type, outcome, extra={"event": "message_received"})
            return outcome

    try:
        outcome = await run_in_threadpool(store)
    except CannotStore as bad:
        log.error("message not stored: %s %s version %d: %s", envelope.type, envelope.id, envelope.record_version, bad,
                  extra={"event": "message_not_stored"})
        raise HTTPException(status_code=422, detail="message cannot be stored")
    return {"id": envelope.id, "outcome": outcome}
