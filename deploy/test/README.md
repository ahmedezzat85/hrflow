# Test stack (made-up data only)

Runs a test HRFlow, the Support service and one PostgreSQL server beside production on the same PC.

| | Test stack | Production |
|---|---|---|
| Compose project | `hrflow-m1test` | `hrflow-prod` |
| Images | `hrflow-m1test-app:local`, `hrflow-m1test-web:local`, `hrflow-m1test-support:local`, `postgres:16-alpine` | `hrflow-app`, `hrflow-web`, `hrflow-postgres` |
| Ports | `127.0.0.1:58080` (HRFlow API), `127.0.0.1:58081` (Support), `127.0.0.1:58082` (fake Google), `127.0.0.1:58443` (HTTPS front door) | `80` |
| Database | Own volume, no host port | Own volume |
| Limits | CPU and memory on every container | Memory |

## Use

Run from Git Bash, WSL or Linux, from the repository root:

1. `deploy/test/up.sh` builds, starts and checks everything. The first run writes random test passwords to `deploy/test/.env` (git-ignored).
2. `deploy/test/check.sh` checks again at any time.
3. `deploy/test/down.sh` stops it; `deploy/test/down.sh --wipe` also deletes the test database.

## Try any branch on demand (Windows)

`deploy/local/test-env.ps1` starts a clean copy of this stack for a branch you choose, to check a feature or a
milestone. It needs only Git and Docker Desktop, and can be copied and run from any folder.

    .\deploy\local\test-env.ps1                                      # asks for the branch; Enter = main
    .\deploy\local\test-env.ps1 start -Branch feat/x                 # a pushed branch
    .\deploy\local\test-env.ps1 start -Branch feat/x -Source Local   # commits of this checkout, not pushed yet
    .\deploy\local\test-env.ps1 stop | status | remove

- HRFlow opens at `https://hrflow.demo.localhost:28443`, Support at `https://support.demo.localhost:28443`. Sign in as
  `test.admin@example.test` or `test.agent@example.test`.
- It is a separate stack: project and images `hrflow-verify`, ports `127.0.0.1:28080-28082` and `28443`, everything in
  `D:/services/hrflow-verify` (`-Root` changes it). It can run beside the stack above when memory allows. Browser
  cookies do not know ports, so use a private window if you sign in to both.
- Each start uses an empty database; `-KeepData` keeps the last one. `-Fresh` downloads the code again.
- Test passwords are made once in `test.env` in that folder. It never reads a `.env` of production or development. A
  new `TEST_*` setting in a branch is filled in by itself; a new host port must be added to `$Ports` in the script.
- Your own test settings go in `settings.env` in that folder, one `NAME=value` per line (for example `LOG_LEVEL=DEBUG`).
  `SUPPORT_*` names go to Support, all others to HRFlow. Settings that the stack sets itself win, and database
  addresses and keys are refused, so the test copy cannot reach another database.
- Python and Node packages are not copied from your PC, because Windows packages do not run in Linux containers.
  Docker keeps them and installs them again only when a package list changes. Downloads are kept too, for all
  branches: the script adds a cache to the Dockerfiles of its own copy. The production Dockerfiles are unchanged.

## How migrations run

`support-migrate` runs `python -m app.migrate` with the owner login and exits. The `support` container starts only after it succeeds, and uses a login that can read and write rows but cannot change the schema. If the code is newer than the database, `/api/health/ready` answers 503 "migrations pending".

The test HRFlow still migrates at start, as production does today; moving that to a release step is a later HRFlow change.

## Service link (M1 demo)

The `keys` container makes test-only signing keys once, in the `keys` volume. Each private key is readable only by its own service, and the keys are never printed or written to the repository. The test HRFlow runs with `PLATFORM_LINK_ENABLED=true`, which production leaves off. `hrflow-worker` and `support-worker` deliver each side's messages.

`check.sh` runs the demo in both directions. Each service calls the other's `/internal/v1/ping` with its signed identity, then sends a `platform.ping` message and waits until the other side's inbox has it:

    docker compose -f deploy/test/compose.yml --env-file deploy/test/.env exec hrflow python -m platform_link.ping --wait 30
    docker compose -f deploy/test/compose.yml --env-file deploy/test/.env exec support python -m app.ping --wait 30

It then lets Support read all products, staff and holidays from HRFlow (MSG-3d). The steps after a restore are in [the runbook](../prod/RUNBOOK.md#restore-with-the-support-service-its-copies):

    docker compose -f deploy/test/compose.yml --env-file deploy/test/.env exec support python -m app.snapshot

`down.sh --wipe` also deletes the keys.

## Sign-in with made-up people (SIGN-2a)

HRFlow's Google addresses are fixed in its code, and production has no setting to change them. On the test stack
three test-only parts, all mounted from this folder and never built into an image, make a full sign-in possible:

| Part | Folder | Does |
|---|---|---|
| Fake Google | `fake-google/` | Sign-in page (a button for each made-up person, or type an email, then Continue or Cancel), token endpoint with PKCE, keys (`/oauth2/v1/certs`, `/oauth2/v3/certs`). `POST http://127.0.0.1:58082/_test/mode` with `mode=refused` or `mode=unavailable` makes the token endpoint answer 400 or 503; `mode=normal` resets it |
| Start script | `hrflow-start/start.py` | Starts the test HRFlow like the production entrypoint (migrate, one uvicorn worker) after pointing its Google calls at the fake Google, in that process only |
| Front door | `frontdoor/` | nginx from HRFlow's web image, with this folder's settings mounted over its own. HTTPS with a certificate made again at every start (`certs` container, never committed). HRFlow: its pages and `/api/`. Support: `/`, `/contracts`, `/desk`, `/assets/` and `/api/`. Anything else, `/internal` included, answers 404 |

Open [https://hrflow.demo.localhost:58443](https://hrflow.demo.localhost:58443) (Support: `https://support.demo.localhost:58443`).
Both names reach `127.0.0.1` only. The browser warns about the throwaway certificate; that is expected.

`up.sh` adds the made-up people with `people.sh`: `test.admin@example.test` (Super-Admin), `test.agent@example.test`
and `test.leaver@example.test` (app permissions only, `app_person.py`). The sign-in page has a button for each.
`deploy/test/browser.sh` runs the browser tests in `browser/`: HRFlow sign-in, unknown person,
cancel, Google refusing, Google unavailable, and (SIGN-2d) a signed-out person opening Support, signing in once at
Google through HRFlow and landing in Support, cancel and unknown person on that path. It then checks that no log
line of HRFlow, Support, the fake Google or the front door holds a sign-in code or state.
`cross-site.spec.js` (SIGN-5b) signs in to both services, then runs a script on a made-up page under each hostname
that tries to read, change and frame the other service; each attempt must fail, while each service's own pages and a
person opening an HRFlow link still work. The two attack tests have CSP disabled for their test contexts (`bypassCSP`,
in their own `describe` block) so that only the other service can stop the script; they do not show the browser's CSP
enforcement. Every other browser test, including the link test, runs with the normal browser and CSP on. `check.sh` also checks `/internal`
on both names and that the images built from the production Dockerfiles hold none of these test-only files.

To add a name to the front door, copy one `server` block in `frontdoor/nginx.conf` and add the name to
`frontdoor/make_cert.py`.
