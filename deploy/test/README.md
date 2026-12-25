# Test stack (made-up data only)

Runs a test HRFlow, the Support service and one PostgreSQL server beside production on the same PC.

| | Test stack | Production |
|---|---|---|
| Compose project | `hrflow-m1test` | `hrflow-prod` |
| Images | `hrflow-m1test-app:local`, `hrflow-m1test-support:local`, `postgres:16-alpine` | `hrflow-app`, `hrflow-web`, `hrflow-postgres` |
| Ports | `127.0.0.1:58080` (HRFlow API), `127.0.0.1:58081` (Support) | `80` |
| Database | Own volume, no host port | Own volume |
| Limits | CPU and memory on every container | Memory |

## Use

Run from Git Bash, WSL or Linux, from the repository root:

1. `deploy/test/up.sh` builds, starts and checks everything. The first run writes random test passwords to `deploy/test/.env` (git-ignored).
2. `deploy/test/check.sh` checks again at any time.
3. `deploy/test/down.sh` stops it; `deploy/test/down.sh --wipe` also deletes the test database.

## How migrations run

`support-migrate` runs `python -m app.migrate` with the owner login and exits. The `support` container starts only after it succeeds, and uses a login that can read and write rows but cannot change the schema. If the code is newer than the database, `/api/health/ready` answers 503 "migrations pending".

The test HRFlow still migrates at start, as production does today; moving that to a release step is a later HRFlow change.

## Service link (M1 demo)

The `keys` container makes test-only signing keys once, in the `keys` volume. Each private key is readable only by its own service, and the keys are never printed or written to the repository. The test HRFlow runs with `PLATFORM_LINK_ENABLED=true`, which production leaves off. `hrflow-worker` and `support-worker` deliver each side's messages.

`check.sh` runs the demo in both directions. Each service calls the other's `/internal/v1/ping` with its signed identity, then sends a `platform.ping` message and waits until the other side's inbox has it:

    docker compose -f deploy/test/compose.yml --env-file deploy/test/.env exec hrflow python -m platform_link.ping --wait 30
    docker compose -f deploy/test/compose.yml --env-file deploy/test/.env exec support python -m app.ping --wait 30

`down.sh --wipe` also deletes the keys.
