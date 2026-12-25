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
