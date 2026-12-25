"""Demo and check: the Support service calls HRFlow and sends it a message (M1 demo, MSG-1d).

    python -m app.ping [--wait SECONDS]

Prints ids and states only, never keys. Exit code 0 means both worked.
"""
import argparse
import json
import time
import uuid

import httpx

from platform_kit import context
from platform_kit.db import make_engine
from platform_kit.service_auth import ServiceSigner

from app.config import load_settings
from app.service import messages
from app.service.models import Outbox
from app.service.session import make_session_factory


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.ping")
    parser.add_argument("--wait", type=float, default=0)
    args = parser.parse_args(argv)
    settings = load_settings()
    with open(settings.signing_key_file, "rb") as f:
        signer = ServiceSigner(messages.PRODUCER, settings.signing_key_id, f.read())

    r = httpx.get(f"{settings.hrflow_internal_url.rstrip('/')}/internal/v1/ping",
                  headers=signer.headers("hrflow"), timeout=10)
    print(f"call: HTTP {r.status_code} {r.text[:200]}")
    if r.status_code != 200 or r.json().get("caller") != "support":
        return 1

    context.set_actor(context.Actor(kind="system", service=messages.PRODUCER))
    sessions = make_session_factory(make_engine(settings.database_url, application_name="support-ping"))
    with sessions() as s:
        mid = messages.send(s, type="platform.ping", schema_version=1, record_id=f"demo-{uuid.uuid4().hex[:8]}",
                            record_version=1, payload={"note": "made-up demo ping from Support"}).id
        s.commit()
    print(f"message: queued {mid}")
    deadline, state = time.monotonic() + args.wait, "pending"
    while args.wait and time.monotonic() < deadline:
        with sessions() as s:
            state = s.get(Outbox, mid).state
        if state != "pending":
            break
        time.sleep(1)
    print(json.dumps({"message": mid, "state": state}))
    return 0 if (state == "delivered" or not args.wait) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
