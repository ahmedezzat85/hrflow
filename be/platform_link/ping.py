"""Demo and check: HRFlow calls the Support service and sends it a message (M1 demo, MSG-1d).

    python -m platform_link.ping [--wait SECONDS]

1. Calls Support's GET /internal/v1/ping with HRFlow's signed identity and prints the answer.
2. Queues a platform.ping message; with --wait, waits until the worker has delivered it.
Prints ids and states only, never keys. Exit code 0 means both worked.
"""
import argparse
import json
import sys
import time
import uuid

from config import Config


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m platform_link.ping")
    parser.add_argument("--wait", type=float, default=0)
    args = parser.parse_args(argv)
    if not Config.PLATFORM_LINK_ENABLED:
        print("PLATFORM_LINK_ENABLED is off", file=sys.stderr)
        return 2

    import httpx

    from db import get_session_factory
    from platform_link.link import make_signer, send
    from platform_link.models import PlatformOutbox

    r = httpx.get(f"{Config.PLATFORM_SUPPORT_URL.rstrip('/')}/internal/v1/ping",
                  headers=make_signer().headers("support"), timeout=10)
    print(f"call: HTTP {r.status_code} {r.text[:200]}")
    if r.status_code != 200 or r.json().get("caller") != "hrflow":
        return 1

    sessions = get_session_factory()
    with sessions() as s:
        mid = send(s, type="platform.ping", schema_version=1, record_id=f"demo-{uuid.uuid4().hex[:8]}",
                   record_version=1, payload={"note": "made-up demo ping from HRFlow"}).id
        s.commit()
    print(f"message: queued {mid}")
    deadline = time.monotonic() + args.wait
    state = "pending"
    while args.wait and time.monotonic() < deadline:
        with sessions() as s:
            state = s.get(PlatformOutbox, mid).state
        if state != "pending":
            break
        time.sleep(1)
    print(json.dumps({"message": mid, "state": state}))
    return 0 if (state == "delivered" or not args.wait) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
