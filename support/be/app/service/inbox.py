"""Receiving messages from HRFlow: POST /internal/v1/messages (MSG-1b).

Each message type has one handler. A handler changes only the tables of the module that owns that data, through
that module's api; the audit records the calling service and the person behind the change.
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

    outcome = await run_in_threadpool(store)
    return {"id": envelope.id, "outcome": outcome}
