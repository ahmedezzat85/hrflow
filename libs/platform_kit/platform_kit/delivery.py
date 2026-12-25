"""Delivering outbox messages (MSG-1c).

The worker takes due messages one at a time, each in its own short transaction with the row locked
(FOR UPDATE SKIP LOCKED), so two workers never send the same message at once and a crash loses nothing:
an unfinished attempt simply stays pending.

- Delivered: kept as `delivered`, deleted after 90 days by `cleanup`.
- Failed (network, timeout, 5xx, 429): retried with growing waits (10 s doubling, at most 15 min, with jitter).
- Set-up problems (401, 403, 404, 405, no address): retried the same way, with a warning each time, because they
  are fixed by correcting keys or settings, not by changing the message.
- Refused by the receiver as invalid (other 4xx), or still failing 24 hours after it was written: `parked`, with
  an alert.
- A parked message is sent again with `resend`. The screen for this comes with MSG-3.
"""
import datetime as dt
import logging
import random
from dataclasses import dataclass

from sqlalchemy import delete, select

from platform_kit.messages import DELIVERED, PARKED, PENDING

log = logging.getLogger("platform_kit.delivery")

FIRST_WAIT = dt.timedelta(seconds=10)
LONGEST_WAIT = dt.timedelta(minutes=15)
PARK_AFTER = dt.timedelta(hours=24)
KEEP_DELIVERED = dt.timedelta(days=90)


@dataclass(frozen=True)
class Delivered:
    pass


@dataclass(frozen=True)
class Failed:
    reason: str


@dataclass(frozen=True)
class Refused:
    reason: str


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def next_wait(attempts: int, rng=random.random) -> dt.timedelta:
    """Wait before attempt number `attempts + 1`; attempts counts the failures so far (1 or more)."""
    base = min(FIRST_WAIT * (2 ** max(attempts - 1, 0)), LONGEST_WAIT)
    return base * (0.8 + 0.4 * rng())


def _log_alert(row, reason: str) -> None:
    log.error("message parked: %s %s to %s: %s", row.type, row.id, row.destination, reason[:200],
              extra={"event": "message_parked"})


@dataclass
class Report:
    delivered: int = 0
    failed: int = 0
    parked: int = 0


class Worker:
    """`sender(envelope_dict, destination)` returns Delivered, Failed or Refused. `alert(row, reason)` is called
    for every parked message (default: an ERROR log line with event "message_parked")."""

    def __init__(self, session_factory, outbox_model, producer: str, sender, alert=_log_alert, clock=utcnow,
                 park_after: dt.timedelta = PARK_AFTER):
        self.sessions, self.model, self.producer = session_factory, outbox_model, producer
        self.sender, self.alert, self.clock, self.park_after = sender, alert, clock, park_after

    def _due(self, session, message_id: str | None):
        m = self.model
        stmt = select(m).where(m.state == PENDING)
        if message_id:
            stmt = stmt.where(m.id == message_id)
        else:
            stmt = stmt.where(m.next_attempt_at <= self.clock()).order_by(m.next_attempt_at)
        return session.scalars(stmt.limit(1).with_for_update(skip_locked=True)).first()

    def _attempt(self, session, row) -> str:
        try:
            result = self.sender(row.envelope(self.producer).to_dict(), row.destination)
        except Exception as exc:  # a bug in the sender must not stop the worker
            result = Failed(f"{type(exc).__name__}")
        now = self.clock()
        if isinstance(result, Delivered):
            row.state, row.delivered_at, row.last_error = DELIVERED, now, None
            return "delivered"
        row.attempts += 1
        row.last_error = result.reason[:500]
        created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=dt.timezone.utc)
        if isinstance(result, Refused) or now - created >= self.park_after:
            row.state, row.parked_at = PARKED, now
            self.alert(row, result.reason)
            return "parked"
        row.next_attempt_at = now + next_wait(row.attempts)
        return "failed"

    def run_once(self, batch: int = 50) -> Report:
        """Sends up to `batch` due messages and returns what happened."""
        report = Report()
        for _ in range(batch):
            with self.sessions() as session:
                row = self._due(session, None)
                if row is None:
                    break
                outcome = self._attempt(session, row)
                session.commit()
            setattr(report, outcome, getattr(report, outcome) + 1)
        return report

    def send_now(self, message_id: str) -> str | None:
        """Tries one message at once, after the transaction that wrote it has committed (urgent messages such as
        access removal). If it fails, the worker retries it as usual. Returns the outcome, or None if another
        worker holds it or it is no longer pending."""
        with self.sessions() as session:
            row = self._due(session, message_id)
            if row is None:
                return None
            outcome = self._attempt(session, row)
            session.commit()
            return outcome


def resend(session, outbox_model, message_id: str, clock=utcnow) -> bool:
    """Puts a parked message back in the queue. The caller commits. Returns False if it is not parked."""
    row = session.get(outbox_model, message_id, with_for_update=True)
    if row is None or row.state != PARKED:
        return False
    now = clock()
    row.state, row.attempts, row.next_attempt_at = PENDING, 0, now
    row.parked_at, row.last_error, row.created_at = None, None, now  # a fresh 24 hours before parking again
    return True


def cleanup(session, outbox_model, clock=utcnow, keep: dt.timedelta = KEEP_DELIVERED) -> int:
    """Deletes delivered messages older than 90 days. Parked and pending ones are never deleted."""
    m = outbox_model
    result = session.execute(delete(m).where(m.state == DELIVERED, m.delivered_at < clock() - keep))
    return result.rowcount or 0


class HttpSender:
    """Posts a message to the receiving service's /internal/v1/messages with this service's identity."""

    RETRY_STATUSES = {408, 425, 429}
    SETUP_STATUSES = {401, 403, 404, 405}

    def __init__(self, urls: dict[str, str], signer, client=None, timeout: float = 10.0):
        import httpx

        self.urls, self.signer = urls, signer
        self.client = client or httpx.Client(timeout=timeout)

    def __call__(self, envelope: dict, destination: str):
        import httpx

        base = self.urls.get(destination)
        if not base:
            return self._setup_problem(destination, f"no address for {destination}")
        try:
            r = self.client.post(f"{base.rstrip('/')}/internal/v1/messages", json=envelope,
                                 headers=self.signer.headers(destination))
        except httpx.TimeoutException:
            return Failed("timeout")
        except httpx.HTTPError as exc:
            return Failed(type(exc).__name__)
        if 200 <= r.status_code < 300:
            return Delivered()
        if r.status_code in self.RETRY_STATUSES or r.status_code >= 500:
            return Failed(f"HTTP {r.status_code}")
        if r.status_code in self.SETUP_STATUSES:
            return self._setup_problem(destination, f"HTTP {r.status_code}")
        return Refused(f"HTTP {r.status_code}")

    @staticmethod
    def _setup_problem(destination: str, reason: str) -> Failed:
        log.warning("delivery to %s failed with %s: check the keys, the address and that the link is on there",
                    destination, reason, extra={"event": "delivery_setup_problem"})
        return Failed(f"{reason} (set-up)")
