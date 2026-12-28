"""Send everything and repair (MSG-3d): reads all of HRFlow's products, staff and holidays into Support's copies.

    python -m app.snapshot                             all three kinds
    python -m app.snapshot products                    only the kinds named
    python -m app.snapshot --after-restore             after HRFlow was restored from a backup (deploy/prod/RUNBOOK.md)

A record is applied when its version is equal to or newer than the one held, so a damaged copy is repaired. A normal
message must be newer (platform_kit.messages.receive); that rule stays. Both take the same lock on the record's version,
so a change that arrives during the run is never replaced by the older content of a page.

Every record is saved on its own: a run that stopped can be started again from the beginning. --after-restore first
forgets the versions held for the kind, and with staff also those of access messages (sign_in.renew_every_session).

Records that only Support holds are listed for a person to check, never deleted. The output holds ids and counts only.
Exit code 0: everything HRFlow sent is stored. 1: a record was not stored or sent, or the run stopped.
"""
import argparse
from dataclasses import dataclass, field

import httpx
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from platform_kit import context
from platform_kit.db import make_engine
from platform_kit.messages import ContractError, Envelope, lock_record_version, record_kind
from platform_kit.service_auth import ServiceSigner

from app.clients.models import ProductRef
from app.config import Settings, load_settings
from app.registry import load_message_handlers
from app.service.inbox import HANDLERS, CannotStore
from app.service.messages import PRODUCER
from app.service.models import RecordVersion, StaffRef
from app.service.session import make_session_factory
from app.service.sign_in import renew_every_session

HRFLOW = "hrflow"
# Kind -> (its message type, the table of its copies; the holidays are one list, so there is nothing to compare)
KINDS = {"products": ("product.changed", ProductRef), "staff": ("staff.changed", StaffRef),
         "holidays": ("holidays.changed", None)}


class Stopped(Exception):
    """The run cannot go on. The text is printed: ids and reasons only."""


@dataclass
class Result:
    stored: int = 0
    older: int = 0
    not_stored: list[str] = field(default_factory=list)
    only_here: list[str] = field(default_factory=list)


def forget_versions(sessions, kind: str) -> int:
    """Sets the versions held for the kind to 0, so the lower ones of a restored HRFlow count again. The rows stay: a
    message arriving now waits for them. Returns how many sign-ins must be renewed."""
    kinds = [record_kind(KINDS[kind][0])] + (["access"] if kind == "staff" else [])
    with sessions() as s:
        s.execute(update(RecordVersion).where(RecordVersion.producer == HRFLOW, RecordVersion.kind.in_(kinds))
                  .values(version=0))
        renewed = renew_every_session(s) if kind == "staff" else 0
        s.commit()
        return renewed


def copy_everything(sessions, http: httpx.Client, signer: ServiceSigner, kind: str) -> Result:
    message_type, model = KINDS[kind]
    result = Result()
    with sessions() as s:  # before the first page: a record that arrives later is not one that only Support holds
        held = set(s.scalars(select(model.id))) if model else set()
    seen, after, places = set(), None, set()
    while True:
        page = _page(http, signer, kind, after)
        for data in page["records"]:
            record_id = data.get("record_id")
            try:
                envelope = Envelope.from_dict(data)
                if (envelope.producer, envelope.type) != (HRFLOW, message_type):
                    raise Stopped(f"{kind}: HRFlow sent a record of another kind")
                stored = _store(sessions, envelope)
            except (ContractError, CannotStore):
                result.not_stored.append(str(record_id))
            except SQLAlchemyError as failed:  # its text can hold values
                raise Stopped(f"{kind}: {record_id} could not be saved ({type(failed).__name__})") from None
            else:
                result.stored += stored
                result.older += not stored
            seen.add(record_id)
        result.not_stored += page["not_sent"]
        seen.update(page["not_sent"])
        after = page["next"]
        if after is None:
            result.only_here = sorted(held - seen)
            return result
        if after in places:
            raise Stopped(f"{kind}: HRFlow sent the same page again")
        places.add(after)


def _page(http: httpx.Client, signer: ServiceSigner, kind: str, after: str | None) -> dict:
    try:
        answer = http.get(f"/internal/v1/snapshot/{kind}", params={"after": after} if after else None,
                          headers=signer.headers(HRFLOW))
    except httpx.HTTPError as failed:
        raise Stopped(f"{kind}: HRFlow could not be reached ({type(failed).__name__})") from None
    if answer.status_code != 200:
        raise Stopped(f"{kind}: HRFlow answered {answer.status_code}")
    try:
        page = answer.json()
        return {"records": list(page["records"]), "not_sent": list(page["not_sent"]), "next": page["next"]}
    except (ValueError, KeyError, TypeError):
        raise Stopped(f"{kind}: HRFlow's answer is not a page of records") from None


def _store(sessions, envelope: Envelope) -> bool:
    """False when Support already holds something newer."""
    with sessions() as s:
        held = lock_record_version(s, RecordVersion, envelope.producer, record_kind(envelope.type), envelope.record_id)
        if envelope.record_version < held.version:
            s.rollback()
            return False
        HANDLERS[(envelope.type, envelope.schema_version)](s, envelope)
        held.version = envelope.record_version
        s.commit()
        return True


def _report(kind: str, result: Result) -> None:
    print(f"{kind}: {result.stored} stored, {result.older} kept because Support holds a newer version")
    for title, ids in (("not stored, ask a developer", result.not_stored),
                       ("only in Support, please check (nothing is deleted)", result.only_here)):
        if ids:
            print(f"{kind}: {len(ids)} {title}:")
            print("\n".join(f"  {record_id}" for record_id in ids))


def main(argv=None, settings: Settings | None = None, engine=None, http: httpx.Client | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.snapshot")
    parser.add_argument("kinds", nargs="*", metavar="KIND", help=f"{', '.join(KINDS)}; all when none is named")
    parser.add_argument("--after-restore", action="store_true",
                        help="only after HRFlow was restored from a backup: forget the versions held first")
    args = parser.parse_args(argv)
    if unknown := set(args.kinds) - set(KINDS):
        parser.error(f"unknown kind: {', '.join(sorted(unknown))}")

    settings = settings or load_settings()
    if not (settings.hrflow_internal_url and settings.signing_key_file and settings.signing_key_id):
        raise SystemExit("SUPPORT_HRFLOW_INTERNAL_URL, SUPPORT_SIGNING_KEY_FILE and SUPPORT_SIGNING_KEY_ID must be set")
    with open(settings.signing_key_file, "rb") as f:
        signer = ServiceSigner(PRODUCER, settings.signing_key_id, f.read())
    load_message_handlers()
    sessions = make_session_factory(engine or make_engine(settings.database_url, application_name="support-snapshot"))
    actor = context.set_actor(context.Actor(kind="system", service=PRODUCER))
    complete = True
    try:
        with http or httpx.Client(base_url=settings.hrflow_internal_url, timeout=30) as client:
            for kind in [k for k in KINDS if k in (args.kinds or KINDS)]:
                if args.after_restore:
                    renewed = forget_versions(sessions, kind)
                    print(f"{kind}: the versions held are forgotten"
                          + (f"; {renewed} sign-in(s) are checked again with HRFlow" if kind == "staff" else ""))
                result = copy_everything(sessions, client, signer, kind)
                _report(kind, result)
                complete = complete and not result.not_stored
    except Stopped as stopped:
        print(f"Stopped. {stopped}. What was stored stays; start the command again.")
        return 1
    except SQLAlchemyError as failed:  # its text can hold values
        print(f"Stopped. Support's database refused ({type(failed).__name__}). Start the command again.")
        return 1
    finally:
        context.reset_actor(actor)
    return 0 if complete else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
