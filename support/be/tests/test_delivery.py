"""MSG-1c: messages are delivered, retried with growing waits, parked with an alert, and can be resent."""
import datetime as dt
import threading
import time
import uuid

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text

from platform_kit import context, delivery
from platform_kit.delivery import Delivered, Failed, HttpSender, Refused, Worker
from platform_kit.messages import Envelope, enqueue
from platform_kit.service_auth import ServiceSigner, ServiceVerifier
from app import worker as worker_cli
from app.config import Settings
from app.main import create_app
from app.service import internal, messages as support_messages
from app.service.models import Inbox, Outbox
from app.service.session import make_session_factory
from tests.origins import TEST_ORIGIN


class Clock:
    def __init__(self):
        self.now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=1)

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += dt.timedelta(**kw)


class FakeSender:
    def __init__(self, *results):
        self.results, self.sent = list(results), []

    def __call__(self, envelope, destination):
        self.sent.append((envelope["id"], destination))
        return self.results.pop(0) if self.results else Delivered()


@pytest.fixture()
def sessions(app_engine, migrated):
    owner = create_engine(migrated.owner_url)
    with owner.begin() as c:
        c.execute(text("DELETE FROM service.outbox"))
    owner.dispose()
    token = context.set_actor(context.Actor(kind="person", person_id="u-1"))
    yield make_session_factory(app_engine)
    context.reset_actor(token)


def _queue(sessions, note="hello") -> str:
    with sessions() as s:
        row = support_messages.send(s, type="platform.ping", schema_version=1, record_id=str(uuid.uuid4()),
                                    record_version=1, payload={"note": note})
        s.commit()
        return row.id


def _row(sessions, mid) -> Outbox:
    with sessions() as s:
        return s.get(Outbox, mid)


def _worker(sessions, sender, clock, alerts=None):
    return Worker(sessions, Outbox, "support", sender, clock=clock,
                  alert=(lambda row, reason: alerts.append((row.id, reason))) if alerts is not None else delivery._log_alert)


def test_a_due_message_is_delivered_and_kept_as_delivered(sessions):
    mid, clock, sender = _queue(sessions), Clock(), FakeSender()
    report = _worker(sessions, sender, clock).run_once()
    assert (report.delivered, report.failed, report.parked) == (1, 0, 0)
    assert sender.sent == [(mid, "hrflow")]
    row = _row(sessions, mid)
    assert row.state == "delivered" and row.delivered_at is not None and row.last_error is None
    assert _worker(sessions, sender, clock).run_once().delivered == 0  # never sent twice


def test_a_failure_is_retried_later_with_growing_waits(sessions):
    mid, clock = _queue(sessions), Clock()
    sender = FakeSender(Failed("HTTP 503"), Failed("timeout"))
    w = _worker(sessions, sender, clock)
    assert w.run_once().failed == 1
    first = _row(sessions, mid)
    assert first.state == "pending" and first.attempts == 1 and first.last_error == "HTTP 503"
    wait1 = first.next_attempt_at - clock()
    assert dt.timedelta(seconds=7) <= wait1 <= dt.timedelta(seconds=13)
    assert w.run_once().failed == 0 and len(sender.sent) == 1  # not due yet
    clock.advance(seconds=13)
    assert w.run_once().failed == 1
    wait2 = _row(sessions, mid).next_attempt_at - clock()
    assert dt.timedelta(seconds=15) <= wait2 <= dt.timedelta(seconds=25)
    clock.advance(seconds=25)
    assert w.run_once().delivered == 1


def test_waits_grow_but_never_pass_fifteen_minutes():
    waits = [delivery.next_wait(n, rng=lambda: 1.0) for n in range(1, 20)]
    assert waits == sorted(waits)
    assert max(waits) <= dt.timedelta(minutes=15) * 1.2


def test_a_refused_message_is_parked_at_once_with_an_alert(sessions):
    mid, clock, alerts = _queue(sessions), Clock(), []
    report = _worker(sessions, FakeSender(Refused("HTTP 422")), clock, alerts).run_once()
    assert report.parked == 1
    row = _row(sessions, mid)
    assert row.state == "parked" and row.parked_at is not None and row.last_error == "HTTP 422"
    assert alerts == [(mid, "HTTP 422")]


def test_a_message_still_failing_after_24_hours_is_parked(sessions):
    mid, clock, alerts = _queue(sessions), Clock(), []
    w = _worker(sessions, FakeSender(*[Failed("HTTP 500")] * 50), clock, alerts)
    w.run_once()
    clock.advance(hours=23, minutes=59)
    w.run_once()
    assert _row(sessions, mid).state == "pending" and alerts == []
    clock.advance(minutes=20)
    w.run_once()
    assert _row(sessions, mid).state == "parked" and alerts == [(mid, "HTTP 500")]


def test_the_default_alert_is_an_error_log_without_the_payload(sessions, caplog):
    mid, clock = _queue(sessions, note="made-up secret-free note"), Clock()
    with caplog.at_level("ERROR", logger="platform_kit.delivery"):
        _worker(sessions, FakeSender(Refused("HTTP 400")), clock).run_once()
    [record] = caplog.records
    assert record.event == "message_parked" and mid in record.getMessage()
    assert "made-up" not in record.getMessage()


def test_a_parked_message_can_be_resent_and_is_then_delivered(sessions):
    mid, clock = _queue(sessions), Clock()
    sender = FakeSender(Refused("HTTP 422"))
    _worker(sessions, sender, clock, []).run_once()
    with sessions() as s:
        assert delivery.resend(s, Outbox, mid, clock=clock) is True
        s.commit()
    row = _row(sessions, mid)
    assert row.state == "pending" and row.attempts == 0 and row.last_error is None
    assert _worker(sessions, sender, clock).run_once().delivered == 1
    with sessions() as s:  # only parked messages can be resent
        assert delivery.resend(s, Outbox, mid) is False
        assert delivery.resend(s, Outbox, str(uuid.uuid4())) is False


def test_a_crashing_sender_counts_as_a_failure_not_a_stopped_worker(sessions):
    mid, clock = _queue(sessions), Clock()

    def broken(envelope, destination):
        raise RuntimeError("made-up bug with details")

    assert _worker(sessions, broken, clock).run_once().failed == 1
    assert _row(sessions, mid).last_error == "RuntimeError"


def test_cleanup_deletes_only_delivered_messages_older_than_90_days(sessions):
    old, recent, parked, pending = (_queue(sessions) for _ in range(4))
    clock = Clock()
    with sessions() as s:
        long_ago = clock() - dt.timedelta(days=91)
        for mid, state, at in ((old, "delivered", long_ago), (recent, "delivered", clock()),
                               (parked, "parked", None), (pending, "pending", None)):
            row = s.get(Outbox, mid)
            row.state, row.delivered_at = state, at
            if state == "parked":
                row.parked_at, row.created_at = long_ago, long_ago
            if state == "pending":
                row.created_at = long_ago
        s.commit()
        assert delivery.cleanup(s, Outbox, clock=clock) == 1
        s.commit()
        left = set(s.scalars(select(Outbox.id)))
    assert left == {recent, parked, pending}


def test_two_workers_never_send_the_same_message_at_once(sessions):
    ids = {_queue(sessions) for _ in range(6)}
    clock, lock, sent = Clock(), threading.Lock(), []

    def slow(envelope, destination):
        time.sleep(0.05)
        with lock:
            sent.append(envelope["id"])
        return Delivered()

    workers = [_worker(sessions, slow, clock) for _ in range(3)]
    threads = [threading.Thread(target=w.run_once) for w in workers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(sent) == sorted(ids)


def test_send_now_tries_one_message_immediately(sessions):
    mid, other = _queue(sessions), _queue(sessions)
    sender = FakeSender()
    assert _worker(sessions, sender, Clock()).send_now(mid) == "delivered"
    assert sender.sent == [(mid, "hrflow")]
    assert _row(sessions, other).state == "pending"
    assert _worker(sessions, sender, Clock()).send_now(mid) is None


def _keys():
    k = Ed25519PrivateKey.generate()
    return (
        k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
    )


@pytest.mark.parametrize("status,kind", [(200, Delivered), (202, Delivered), (400, Refused), (409, Refused),
                                         (422, Refused), (401, Failed), (403, Failed), (404, Failed),
                                         (405, Failed), (408, Failed), (429, Failed), (500, Failed),
                                         (503, Failed)])
def test_http_answers_map_to_delivered_retry_or_refused(status, kind):
    key, _ = _keys()
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(status)

    sender = HttpSender({"hrflow": "http://hrflow.test/"}, ServiceSigner("support", "support-1", key),
                        client=httpx.Client(transport=httpx.MockTransport(answer)))
    env = Envelope(type="platform.ping", schema_version=1, producer="support", record_id="r",
                   record_version=1, payload={"note": "made-up"}).to_dict()
    assert isinstance(sender(env, "hrflow"), kind)
    assert str(seen[0].url) == "http://hrflow.test/internal/v1/messages"
    assert seen[0].headers["authorization"].startswith("Bearer ")


def test_network_errors_timeouts_and_missing_addresses_are_retried():
    key, _ = _keys()

    def boom(request):
        raise httpx.ConnectTimeout("made-up")

    sender = HttpSender({"hrflow": "http://hrflow.test"}, ServiceSigner("support", "support-1", key),
                        client=httpx.Client(transport=httpx.MockTransport(boom)))
    assert sender({"id": "x"}, "hrflow") == Failed("timeout")

    def down(request):
        raise httpx.ConnectError("made-up")

    sender.client = httpx.Client(transport=httpx.MockTransport(down))
    assert sender({"id": "x"}, "hrflow") == Failed("ConnectError")
    assert sender({"id": "x"}, "elsewhere") == Failed("no address for elsewhere (set-up)")


def test_end_to_end_a_signed_message_reaches_the_receiver_once(sessions, app_engine):
    """The real path: outbox, worker, signed HTTP call, receiver's identity check and inbox.
    Here the Support service receives its own outbox, posing as HRFlow (the only allowed sender)."""
    key, pub = _keys()
    receiver = TestClient(create_app(
        Settings(environment="test", public_origin=TEST_ORIGIN, database_url="unused", migration_database_url="", app_role="x"),
        app_engine, ServiceVerifier("support", {"hrflow-1": ("hrflow", pub)}, internal.ALLOWED)))
    with sessions() as s:
        env = Envelope(type="platform.ping", schema_version=1, producer="hrflow", record_id=str(uuid.uuid4()),
                       record_version=1, payload={"note": "made-up"})
        mid = enqueue(s, Outbox, env, "support").id
        s.commit()
    sender = HttpSender({"support": "http://testserver"}, ServiceSigner("hrflow", "hrflow-1", key), client=receiver)
    w = Worker(sessions, Outbox, "hrflow", sender, clock=Clock())
    assert w.run_once().delivered == 1
    with sessions() as s:
        assert s.get(Inbox, mid) is not None
        row = s.get(Outbox, mid)
        row.state = "pending"  # a lost acknowledgement: the same message is sent again
        s.commit()
    assert w.run_once().delivered == 1  # the receiver answers OK and changes nothing
    with sessions() as s:
        assert len(s.scalars(select(Inbox).where(Inbox.message_id == mid)).all()) == 1


def test_the_worker_command_runs_once_resends_and_cleans_up(sessions, app_engine, migrated, caplog):
    mid = _queue(sessions)
    settings = Settings(environment="test", public_origin=TEST_ORIGIN, database_url=migrated.app_url, migration_database_url="", app_role="x")
    assert worker_cli.main(["--once"], settings, app_engine, FakeSender(Refused("HTTP 422"))) == 0
    assert _row(sessions, mid).state == "parked"
    assert worker_cli.main(["--resend", mid], settings, app_engine) == 0
    assert worker_cli.main(["--resend", mid], settings, app_engine) == 1
    assert worker_cli.main(["--once"], settings, app_engine, FakeSender()) == 0
    assert _row(sessions, mid).state == "delivered"
    assert worker_cli.main(["--cleanup"], settings, app_engine) == 0
    with pytest.raises(SystemExit, match="SUPPORT_HRFLOW_INTERNAL_URL"):
        worker_cli.main(["--once"], settings, app_engine)


def test_the_worker_command_uses_its_log_level_and_name(app_engine, migrated):
    import logging

    settings = Settings(environment="test", public_origin=TEST_ORIGIN, database_url=migrated.app_url, migration_database_url="", app_role="x",
                        log_level="WARNING")
    root = logging.getLogger()
    before = root.level
    try:
        assert worker_cli.main(["--cleanup"], settings, app_engine) == 0
        handler = next(h for h in root.handlers if getattr(h, "_platform_kit", False))
        assert root.level == logging.WARNING and handler.formatter.service == "support-worker"
    finally:
        root.setLevel(before)


def test_a_set_up_problem_is_retried_with_a_warning_not_parked(sessions, caplog):
    """A wrong key or a link that is off answers 401, 403 or 404: fixing the settings must be enough."""
    clock, alerts = Clock(), []
    mid = _queue(sessions)
    key, _ = _keys()
    sender = HttpSender({"hrflow": "http://hrflow.test"}, ServiceSigner("support", "support-1", key),
                        client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))))
    with caplog.at_level("WARNING", logger="platform_kit.delivery"):
        report = _worker(sessions, sender, clock, alerts).run_once()
    row = _row(sessions, mid)
    assert report.failed == 1 and row.state == "pending" and alerts == []
    assert row.last_error == "HTTP 404 (set-up)"
    assert any(r.__dict__.get("event") == "delivery_setup_problem" for r in caplog.records)
