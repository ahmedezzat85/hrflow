"""The daily check of billing differences between Finance and Contracts (BIL-6).

HRFlow reads every billing request from Support, once a day and on "Check now", and compares it with what Finance holds.
One difference is kept per request, with the day it was first seen, until a check finds the two agree. Nothing here can
dismiss one. A check that cannot read all of Support changes nothing but the record of the check.

- **On its way** is not yet a difference: a request with a message still to be delivered is left as it was.
- **Send again** repeats the missing message: Support's own (`billing.requested`, `billing.cancelled`), or the current
  `billing.state` under a version above the one Support holds. Both sides apply it by their usual rules.

Nothing is logged but ids, kinds and types of errors.
"""
import logging
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from config import Config
from finance import invoice_status as inv_status
from finance.models import BillingCheckDB, BillingDifferenceDB, BillingRequestDB
from finance.services import billing_requests
from models_db import AuditLogDB
from platform_kit.messages import PARKED, PENDING, lock_record_version
from platform_link.models import PlatformOutbox, PlatformRecordVersion

SOURCE = "support"
PATH = "/internal/v1/billing/requests"
EVERY = timedelta(days=1)
RETRY = timedelta(hours=1)
CLOSED = ("refused", "withdrawn")
AMOUNTS = ("currency", "total", "paid", "withheld", "open")

log = logging.getLogger("hrflow.billing.check")


class Unreachable(Exception):
    """Support could not be read. The text is shown on the page: a short reason, never a payload."""


def make_client() -> tuple[httpx.Client, object]:
    """A client for Support and the signer of HRFlow's service identity."""
    from platform_link.link import make_signer

    if not (Config.PLATFORM_SUPPORT_URL and Config.PLATFORM_SIGNING_KEY_FILE and Config.PLATFORM_SIGNING_KEY_ID):
        raise Unreachable("The link to Contracts is not set up.")
    return httpx.Client(base_url=Config.PLATFORM_SUPPORT_URL.rstrip("/"), timeout=15), make_signer()


def _call(method: str, path: str, client, signer, **more) -> dict:
    try:
        answer = client.request(method, path, headers=signer.headers(SOURCE), **more)
    except httpx.HTTPError as failed:
        log.warning("billing check: Contracts not reached: %s", type(failed).__name__)
        raise Unreachable("Contracts could not be reached.") from None
    if answer.status_code != 200:
        log.warning("billing check: Contracts answered %s", answer.status_code)
        raise Unreachable(f"Contracts answered {answer.status_code}.")
    try:
        body = answer.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise Unreachable("Contracts sent an answer that cannot be read.")
    return body


def read_all(client, signer) -> dict[str, dict]:
    """Request id to what Support holds of it, every page."""
    found, after = {}, None
    while True:
        page = _call("GET", PATH, client, signer, params={"after": after} if after else None)
        try:
            for record in page["records"]:
                _check_record(record)
                found[record["id"]] = record
            following = page["next"]
        except (KeyError, TypeError, ValueError):
            raise Unreachable("Contracts sent an answer that cannot be read.") from None
        if following is None:
            return found
        if not isinstance(following, str) or (after is not None and following <= after):
            raise Unreachable("Contracts sent the same page again.")
        after = following


def _check_record(record: dict) -> None:
    """Every field the comparison reads, so a changed answer fails the check instead of hiding a difference."""
    texts = ("id", "agreement_number", "client_name", "state", "currency")
    if not all(isinstance(record[name], str) for name in texts):
        raise ValueError("text")
    if not isinstance(record["held_version"], int) or len(record["id"]) > 36:
        raise ValueError("version")
    record["total"], record["cancel_asked"], record["cover_waiting"]
    record["messages"]["requested"], record["messages"]["cancelled"]
    if record["copy"] is not None:
        for name in ("state", "number", "status", *AMOUNTS):
            record["copy"][name]


# --- comparing ---------------------------------------------------------------------------------------------------------

def _word(state: str, invoice: dict | None) -> str:
    if state in CLOSED:
        return state
    if invoice and invoice.get("status"):
        return invoice["status"]
    return "waiting"


def _sides(record: dict | None, row: BillingRequestDB | None, now_held: dict | None) -> tuple[dict, dict]:
    number = record["agreement_number"] if record else row.agreement_number
    contracts = {"agreement_number": number,
                 "client_name": record["client_name"] if record else str((row.request or {}).get("client_name") or ""),
                 "status": None, "number": None, "total": None, "currency": None, "held_version": 0}
    if record is not None:
        copy = record["copy"]
        status = "asked" if copy is None else _word(copy["state"], copy)
        if record["state"] in CLOSED:
            status = record["state"]
        elif record["cancel_asked"]:
            status = "cancelled"
        contracts.update(status=status, held_version=record["held_version"],
                         number=copy and copy["number"], currency=(copy or {}).get("currency") or record["currency"],
                         total=(copy or {}).get("total") or record["total"])
    finance = {"status": None, "number": None, "total": None, "currency": None}
    if now_held is not None:
        invoice = now_held["invoice"] or {}
        finance.update(status=_word(now_held["state"], invoice), number=invoice.get("number"),
                       total=invoice.get("total"), currency=invoice.get("currency"))
    return contracts, finance


def _states_differ(record: dict, held: dict) -> bool:
    """Whether Contracts' copy says something else than Finance holds now."""
    copy = record["copy"]
    if copy is None or copy["state"] != held["state"] or (record["state"] in CLOSED) != (held["state"] in CLOSED):
        return True
    invoice = held["invoice"]
    if invoice is None:
        return copy["number"] is not None
    return any(copy[name] != invoice[name] for name in ("number", "status", *AMOUNTS))


def compare(record: dict | None, row: BillingRequestDB | None, held: dict | None, parked: int,
            ) -> tuple[str, str | None, str | None] | None:
    """(kind, what differs, who sends again) or None. `held`: the state Finance holds now; `parked`: the highest
    version of a `billing.state` that is stopped. "Who" is "contracts", "finance" or None (nothing to repeat)."""
    if record is None:
        # Nothing is owed on either side when Finance has closed it or voided its invoice.
        settled = row.state in CLOSED or ((held["invoice"] or {}).get("status") == inv_status.VOID)
        return None if settled else ("unknown_to_contracts", None, None)
    messages = record["messages"]
    if row is None:
        if record["state"] != "open":
            return None
        if messages["requested"] == "parked":
            return "message_parked", None, "contracts"
        return "missing_in_finance", None, "contracts"
    if record["state"] in CLOSED and held["state"] not in CLOSED:
        # Nothing to repeat: the accountant refuses the draft. Sending Finance's state could start a closed request's cover.
        return "state_differs", "closed_in_contracts", None
    cancel_lost = (record["cancel_asked"] and record["state"] == "open" and row.cancelled_at is None
                   and row.state not in CLOSED)
    if cancel_lost:
        if messages["cancelled"] == "parked":
            return "message_parked", None, "contracts"
        return "state_differs", "cancel_not_received", "contracts"
    if parked > record["held_version"]:
        return "message_parked", None, "finance"
    invoice = held["invoice"] or {}
    paid = invoice.get("status") == inv_status.PAID and invoice.get("open") == "0.00"
    if _states_differ(record, held):
        theirs = (record["copy"] or {}).get("status")
        money = invoice.get("status") in (inv_status.PAID, inv_status.PARTIALLY_PAID) and theirs != invoice["status"]
        return "state_differs", "payment_not_shown" if money else "invoice_differs", "finance"
    if paid and record["cover_waiting"] and held["state"] not in CLOSED:
        return "cover_not_started", None, "finance"
    return None


def _outbox(db: Session, started: datetime) -> tuple[set[str], dict[str, int]]:
    """Requests whose `billing.state` is on its way or arrived during this check, and the highest stopped version."""
    since = started.replace(tzinfo=timezone.utc)
    moving, parked = set(), {}
    rows = db.query(PlatformOutbox.record_id, PlatformOutbox.state, PlatformOutbox.record_version,
                    PlatformOutbox.delivered_at).filter(PlatformOutbox.type == "billing.state",
                                                        PlatformOutbox.destination == SOURCE)
    rows = rows.filter((PlatformOutbox.state.in_((PENDING, PARKED))) | (PlatformOutbox.delivered_at >= since))
    for record_id, state, version, _ in rows:
        if state == PARKED:
            parked[record_id] = max(version, parked.get(record_id, 0))
        else:
            moving.add(record_id)
    return moving, parked


def apply(db: Session, records: dict[str, dict], started: datetime) -> None:
    """Brings the list of differences up to what was just read. The caller commits."""
    rows = {row.request_id: row for row in db.query(BillingRequestDB).filter(BillingRequestDB.source == SOURCE)}
    # Finance's states first, the outbox after: a save in between is then seen as on its way, not as a difference.
    states = {request_id: billing_requests.state_payload(db, row) for request_id, row in rows.items()}
    moving, parked = _outbox(db, started)
    open_now = {one.request_id: one for one in db.query(BillingDifferenceDB).filter(
        BillingDifferenceDB.source == SOURCE, BillingDifferenceDB.resolved_at.is_(None))}
    now = datetime.utcnow()
    for request_id in sorted(set(records) | set(rows) | set(open_now)):
        record, row = records.get(request_id), rows.get(request_id)
        # Received while Support was being read: the next check sees both sides.
        if record is None and row is not None and row.received_at >= started:
            continue
        if record is None and row is None:
            found = None
        else:
            held = states.get(request_id)
            found = compare(record, row, held, parked.get(request_id, 0))
        known = open_now.get(request_id)
        if found is None:
            if known is not None:
                known.resolved_at = now
            continue
        kind, what, sender = found
        messages = (record or {}).get("messages") or {}
        on_its_way = request_id in moving or "pending" in messages.values()
        if on_its_way and kind != "message_parked":
            continue
        contracts, finance = _sides(record, row, held)
        contracts.update(what=what, send=sender)
        if known is None:
            db.add(BillingDifferenceDB(source=SOURCE, request_id=request_id, kind=kind, source_side=contracts,
                                       finance_side=finance, first_seen_at=now, last_seen_at=now))
        else:  # the same request still differs: the day it was first seen stays
            known.kind, known.source_side, known.finance_side, known.last_seen_at = kind, contracts, finance, now
    db.flush()


def run_check(session_factory) -> bool:
    """One full check. False when it could not be done: the failure is recorded and the list is left as it was."""
    started = datetime.utcnow()
    try:
        _check(session_factory, started)
        return True
    except Unreachable as failed:
        reason = str(failed)
    except Exception as error:  # a database error's text holds values: only its type is logged
        log.error("billing check failed: %s", type(error).__name__)
        reason = "The check could not be completed. Ask a developer."
    with session_factory() as db:  # a new session: what the failed one did is rolled back
        db.add(BillingCheckDB(source=SOURCE, started_at=started, finished_at=datetime.utcnow(), ok=False,
                              error=reason[:200]))
        db.commit()
    return False


def _check(session_factory, started: datetime) -> None:
    client, signer = make_client()
    with client:
        records = read_all(client, signer)
    with session_factory() as db:
        lock_record_version(db, PlatformRecordVersion, "hrflow", "billing_check", SOURCE)  # one check at a time
        newer = db.query(BillingCheckDB.id).filter(BillingCheckDB.source == SOURCE, BillingCheckDB.ok.is_(True),
                                                   BillingCheckDB.started_at > started).first()
        if newer is None:  # a check that read later has saved already
            apply(db, records, started)
        db.add(BillingCheckDB(source=SOURCE, started_at=started, finished_at=datetime.utcnow(), ok=True))
        db.commit()


def due(db: Session, now: datetime | None = None) -> bool:
    """A day after the last good check; after a failed one, an hour later."""
    now = now or datetime.utcnow()
    checks = db.query(BillingCheckDB.started_at).filter(BillingCheckDB.source == SOURCE)
    last = checks.order_by(BillingCheckDB.started_at.desc()).first()
    good = checks.filter(BillingCheckDB.ok.is_(True)).order_by(BillingCheckDB.started_at.desc()).first()
    if good is not None and now - good[0] < EVERY:
        return False
    return last is None or now - last[0] >= RETRY


def run_if_due(session_factory) -> None:
    """For the delivery worker: a failure here never stops it."""
    try:
        with session_factory() as db:
            wanted = due(db)
        if wanted:
            run_check(session_factory)
    except Exception as error:  # a database error's text holds values: only its type is logged
        log.error("billing check failed: %s", type(error).__name__)


# --- the page ----------------------------------------------------------------------------------------------------------

def _moment(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") + "Z" if value else None


def listed(db: Session) -> dict:
    checks = db.query(BillingCheckDB).filter(BillingCheckDB.source == SOURCE).order_by(
        BillingCheckDB.started_at.desc(), BillingCheckDB.id.desc())
    last = checks.first()
    good = checks.filter(BillingCheckDB.ok.is_(True)).first()
    rows = db.query(BillingDifferenceDB).filter(
        BillingDifferenceDB.source == SOURCE, BillingDifferenceDB.resolved_at.is_(None)
    ).order_by(BillingDifferenceDB.first_seen_at, BillingDifferenceDB.id)
    differences = []
    for one in rows:
        contracts, finance = one.source_side or {}, one.finance_side or {}
        side = ("status", "number", "total", "currency")
        differences.append({
            "id": one.id, "kind": one.kind, "what": contracts.get("what"),
            "agreement_number": contracts.get("agreement_number", ""),
            "client_name": contracts.get("client_name", ""),
            "contracts": {name: contracts.get(name) for name in side},
            "finance": {name: finance.get(name) for name in side},
            "since": _moment(one.first_seen_at), "can_send": contracts.get("send") is not None,
        })
    return {"differences": differences,
            "last_good_check": _moment(good.finished_at) if good else None,
            "last_check": {"ok": bool(last.ok), "at": _moment(last.finished_at), "error": last.error} if last else None}


def send_again(db: Session, difference_id: int, *, actor: str) -> dict:
    """Repeats the message a difference lacks. It stays in the list until a check finds the two agree. Commits."""
    one = db.get(BillingDifferenceDB, difference_id)
    if one is None:
        raise HTTPException(status_code=404, detail="Difference not found")

    def refused(code: str, message: str, status: int = 409):
        return HTTPException(status_code=status, detail={"code": code, "message": message})

    if one.resolved_at is not None:
        raise refused("already_resolved", "The two agree now. Reload the list.")
    contracts = dict(one.source_side or {})
    request_id, sender = one.request_id, contracts.get("send")
    if sender is None:
        raise refused("nothing_to_send", "There is no message to send again for this one.")
    if sender == "contracts":
        try:
            client, signer = make_client()
            with client:
                answer = _call("POST", f"{PATH}/{request_id}/resend", client, signer)
        except Unreachable as failed:
            raise refused("contracts_unreachable", str(failed), 503) from None
        if not answer.get("sent"):
            raise refused("nothing_to_send", "Nothing to send; check again.")
    else:
        row = (db.query(BillingRequestDB)
               .filter(BillingRequestDB.source == SOURCE, BillingRequestDB.request_id == request_id)
               .with_for_update().populate_existing().first())
        if row is None:
            raise refused("request_gone", "Finance no longer has this request. Check again.")
        # Support drops a version it already holds, also one from before HRFlow was restored from a backup.
        row.version = max(row.version, int(contracts.get("held_version") or 0))
        db.flush()
        before = row.version
        billing_requests.send_state(db, row, changed=True)
        db.flush()
        sent = db.query(PlatformOutbox.id).filter(
            PlatformOutbox.record_id == request_id, PlatformOutbox.type == "billing.state",
            PlatformOutbox.record_version > before).first()
        if sent is None:
            db.rollback()
            raise refused("not_sendable", "The state of this request cannot be sent. Ask a developer.")
    db.add(AuditLogDB(timestamp=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), actor_email=actor,
                      action="billing_check.sent_again", target_type="billing_request", target_id=request_id,
                      details=f"difference #{one.id}: {one.kind}"))
    db.commit()
    return {"sent": True}
