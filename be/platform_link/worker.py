"""Delivers HRFlow's outbox messages to the Support service (MSG-1d).

    python -m platform_link.worker --once | --resend ID | --cleanup | --check-billing    (no option: keep running)

Kept running, it also runs the daily check of billing differences (BIL-6) when one is due.

Run from be/ with the same environment as the app. Refuses to start while PLATFORM_LINK_ENABLED is off.
"""
import argparse
import logging
import time

from config import Config

log = logging.getLogger("hrflow.platform_link.worker")


def main(argv=None, sender=None, session_factory=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m platform_link.worker")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--resend", metavar="MESSAGE_ID")
    mode.add_argument("--cleanup", action="store_true")
    mode.add_argument("--check-billing", action="store_true")
    parser.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args(argv)
    if not Config.PLATFORM_LINK_ENABLED:
        raise SystemExit("PLATFORM_LINK_ENABLED is off: nothing to deliver")

    from platform_kit import context
    from platform_kit.delivery import HttpSender, Worker, cleanup, resend
    from platform_link.link import PRODUCER, make_signer
    from platform_link.models import PlatformOutbox

    if session_factory is None:
        from db import get_session_factory

        session_factory = get_session_factory()
    context.set_actor(context.Actor(kind="system", service=PRODUCER))

    if args.resend:
        with session_factory() as s:
            ok = resend(s, PlatformOutbox, args.resend)
            s.commit()
        log.info("resend %s", "queued" if ok else "refused: not parked")
        return 0 if ok else 1
    if args.cleanup:
        with session_factory() as s:
            n = cleanup(s, PlatformOutbox)
            s.commit()
        log.info("deleted %d delivered messages", n)
        return 0

    from platform_link import billing_check

    if args.check_billing:
        return 0 if billing_check.run_check(session_factory) else 1

    if sender is None:
        if not (Config.PLATFORM_SUPPORT_URL and Config.PLATFORM_SIGNING_KEY_FILE and Config.PLATFORM_SIGNING_KEY_ID):
            raise SystemExit("PLATFORM_SUPPORT_URL, PLATFORM_SIGNING_KEY_FILE and PLATFORM_SIGNING_KEY_ID must be set")
        sender = HttpSender({"support": Config.PLATFORM_SUPPORT_URL}, make_signer())
    worker = Worker(session_factory, PlatformOutbox, PRODUCER, sender)
    while True:
        report = worker.run_once()
        if report.delivered or report.failed or report.parked:
            log.info("delivered %d, will retry %d, parked %d", report.delivered, report.failed, report.parked)
        if args.once:
            return 0
        billing_check.run_if_due(session_factory)
        time.sleep(args.interval)


if __name__ == "__main__":  # pragma: no cover
    from logging_config import setup_logging

    setup_logging()
    raise SystemExit(main())
