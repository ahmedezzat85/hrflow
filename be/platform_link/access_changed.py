"""Access removal (SIGN-4a): tells the Support service when a person's access changed, so it takes effect there
within a minute instead of at the end of the 1-hour token.

    note(db, user_id)   call it in the transaction that changes the access, before its commit

Causes: the user is archived or deleted (also through their employee); their role changes; the permissions of their
role change (for the Employee role: of everyone linked to an employee); an existing user is linked to a new employee; one or all of their HRFlow sessions end, also when Google ends one. Only people with a live Support
grant get a message.

At the commit, one `access.changed` v1 message per person is added to the outbox in the same transaction: the
person's public id and whether they are active, nothing else. Its record version is `users.access_version`, raised
by one with every message. After the commit the message is sent at once in the background (`send_now`), so the
administrator does not wait; if that fails, the worker retries. The message is only a signal: Support asks HRFlow
for the truth at its next renewal, so a late, repeated or lost message does no harm.

A sign-in at the same moment: `note` locks the person's row before it looks for a live grant, and the code exchange
(sign_in.use_code) locks the same row before it reads the person and makes the grant. So either the exchange sees the
change, or the change sees the new grant and sends its message.

With PLATFORM_LINK_ENABLED off, `note` does nothing: nothing is written and platform_kit is not imported.
"""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from sqlalchemy import event, select, update

from config import Config

log = logging.getLogger("hrflow.platform_link.access")

MESSAGE_TYPE, SCHEMA_VERSION, SERVICE = "access.changed", 1, "support"
_NOTED, _SENT, _LISTENING = "sign_4a_noted", "sign_4a_sent", "sign_4a_listening"


def _live_grant_filter(service: str):
    """Users with a grant of the service that is not ended, from an HRFlow session neither ended nor past its end."""
    from models_db import AuthSessionDB
    from platform_link.models import AppGrant

    return (select(AppGrant.user_id).join(AuthSessionDB, AuthSessionDB.id == AppGrant.auth_session_id)
            .where(AppGrant.service == service, AppGrant.ended_at.is_(None),
                   AuthSessionDB.revoked_at.is_(None), AuthSessionDB.absolute_expires_at > datetime.utcnow()))


def note(db, user_id: int | None) -> None:
    """Notes that this person's access changes in the current transaction. Checked now, before the change ends their
    sessions; the message itself is written at the commit, with the state then."""
    note_many(db, [user_id])


def note_many(db, user_ids) -> None:
    """`note` for many people at once (a role's holders): locks their rows, always in the same order, then one query
    finds those with a live grant."""
    if not Config.PLATFORM_LINK_ENABLED:
        return
    noted = db.info.setdefault(_NOTED, {})
    wanted = {u for u in user_ids if u is not None and u not in noted}
    if not wanted:
        return
    from models_db import UserDB
    from platform_link.models import AppGrant

    db.execute(select(UserDB.id).where(UserDB.id.in_(wanted)).order_by(UserDB.id).with_for_update(key_share=True)).all()
    live = _live_grant_filter(SERVICE).where(AppGrant.user_id.in_(wanted))
    rows = db.execute(select(UserDB.id, UserDB.public_id, UserDB.access_version).where(UserDB.id.in_(live))).all()
    for user_id, public_id, version in rows:
        noted[user_id] = (public_id, version or 0)  # kept in case the user is deleted
    if rows and not db.info.get(_LISTENING):
        db.info[_LISTENING] = True
        event.listen(db, "before_commit", _write_messages)
        event.listen(db, "after_commit", _after_commit)
        event.listen(db, "after_rollback", _forget)


def _write_messages(db) -> None:
    noted = db.info.pop(_NOTED, None)
    if not noted:
        return
    from models_db import UserDB
    from platform_link.link import send

    db.flush()
    sent = db.info.setdefault(_SENT, [])
    for user_id, (public_id, version_before) in noted.items():
        raised = db.execute(update(UserDB).where(UserDB.id == user_id)
                            .values(access_version=UserDB.access_version + 1)
                            .returning(UserDB.access_version, UserDB.archived_at)
                            .execution_options(synchronize_session=False)).first()
        if raised is None:  # deleted in this transaction
            version, active = version_before + 1, False
        else:
            version, active = raised.access_version, raised.archived_at is None
            user = db.identity_map.get(db.identity_key(UserDB, user_id))
            if user is not None:
                db.expire(user, ["access_version"])
        row = send(db, type=MESSAGE_TYPE, schema_version=SCHEMA_VERSION, record_id=public_id,
                   record_version=version, payload={"person_id": public_id, "active": active})
        sent.append(row.id)
    db.flush()
    log.info("access change noted for %d person(s)", len(noted), extra={"event": "access_changed"})


def _after_commit(db) -> None:
    ids = db.info.pop(_SENT, None)
    if not ids:
        return
    try:
        deliver(ids)
    except Exception as exc:  # the change is committed; the messages stay pending for the worker
        log.warning("access change not handed to the background (%s): the worker retries", type(exc).__name__,
                    extra={"event": "access_send_now"})


def _forget(db) -> None:
    db.info.pop(_NOTED, None)
    db.info.pop(_SENT, None)


# ---- delivery right after the commit ----------------------------------------------------------------------------

_executor: ThreadPoolExecutor | None = None
_worker = None
_guard = threading.Lock()


def _get_worker():
    global _worker
    with _guard:
        if _worker is None:
            if not (Config.PLATFORM_SUPPORT_URL and Config.PLATFORM_SIGNING_KEY_FILE and Config.PLATFORM_SIGNING_KEY_ID):
                return None  # the worker delivers it
            from platform_kit.delivery import HttpSender, Worker
            from db import get_session_factory
            from platform_link.link import PRODUCER, make_signer
            from platform_link.models import PlatformOutbox

            sender = HttpSender({SERVICE: Config.PLATFORM_SUPPORT_URL}, make_signer())
            _worker = Worker(get_session_factory(), PlatformOutbox, PRODUCER, sender)
        return _worker


def send_now(message_ids: list[str]) -> None:
    """Tries each message once. Whatever fails stays pending for the worker."""
    try:
        worker = _get_worker()
        if worker is None:
            return
        for message_id in message_ids:
            outcome = worker.send_now(message_id)
            log.info("access change sent now: %s", outcome or "already taken", extra={"event": "access_send_now"})
    except Exception as exc:  # never fails the change; the worker retries
        log.warning("access change not sent now (%s): the worker retries", type(exc).__name__,
                    extra={"event": "access_send_now"})


def _in_background(message_ids: list[str]) -> None:
    global _executor
    with _guard:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="access-send")
    _executor.submit(send_now, list(message_ids))


deliver = _in_background  # tests replace it
