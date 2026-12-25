"""Message delivery worker for the Support service (MSG-1c).

    python -m app.worker --once        send what is due, then stop
    python -m app.worker               keep sending, checking every few seconds
    python -m app.worker --resend ID   put a parked message back in the queue
    python -m app.worker --cleanup     delete delivered messages older than 90 days

It runs as its own process (or container) next to the web service, with the same runtime database login.
"""
import argparse
import logging
import time

from platform_kit import context
from platform_kit.db import make_engine
from platform_kit.delivery import HttpSender, Worker, cleanup, resend
from platform_kit.logs import configure_logging
from platform_kit.service_auth import ServiceSigner

from app.config import Settings, load_settings
from app.service.messages import PRODUCER
from app.service.models import Outbox
from app.service.session import make_session_factory

log = logging.getLogger("support.worker")


def build_worker(settings: Settings, engine, sender=None) -> Worker:
    if sender is None:
        if not (settings.hrflow_internal_url and settings.signing_key_file and settings.signing_key_id):
            raise SystemExit("SUPPORT_HRFLOW_INTERNAL_URL, SUPPORT_SIGNING_KEY_FILE and SUPPORT_SIGNING_KEY_ID "
                             "must be set to deliver messages")
        with open(settings.signing_key_file, "rb") as f:
            signer = ServiceSigner(PRODUCER, settings.signing_key_id, f.read())
        sender = HttpSender({"hrflow": settings.hrflow_internal_url}, signer)
    return Worker(make_session_factory(engine), Outbox, PRODUCER, sender)


def main(argv=None, settings: Settings | None = None, engine=None, sender=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.worker")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--resend", metavar="MESSAGE_ID")
    mode.add_argument("--cleanup", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args(argv)

    settings = settings or load_settings()
    configure_logging("support-worker", settings.log_level)
    engine = engine or make_engine(settings.database_url, application_name="support-worker")
    context.set_actor(context.Actor(kind="system", service=PRODUCER))
    sessions = make_session_factory(engine)

    if args.resend:
        with sessions() as s:
            ok = resend(s, Outbox, args.resend)
            s.commit()
        log.info("resend %s", "queued" if ok else "refused: not parked", extra={"event": "message_resend"})
        return 0 if ok else 1
    if args.cleanup:
        with sessions() as s:
            n = cleanup(s, Outbox)
            s.commit()
        log.info("deleted %d delivered messages", n, extra={"event": "outbox_cleanup"})
        return 0

    worker = build_worker(settings, engine, sender)
    while True:
        report = worker.run_once()
        if report.delivered or report.failed or report.parked:
            log.info("delivered %d, will retry %d, parked %d", report.delivered, report.failed, report.parked,
                     extra={"event": "delivery_run"})
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
