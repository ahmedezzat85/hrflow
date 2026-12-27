#!/usr/bin/env bash
# Browser tests on the running test stack (start it with deploy/test/up.sh). Made-up people only; no Google.
# Adds the made-up person the tests sign in as, then runs deploy/test/browser/*.spec.js in Chromium.
set -euo pipefail
cd "$(dirname "$0")"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE
docker compose -f compose.yml --env-file .env exec -T hrflow \
  python scripts/bootstrap_admin.py --email test.admin@example.test --name "Test Admin"
# SIGN-2d: a made-up person with two app permissions only, for the Support sign-in through HRFlow; SIGN-4a: a second
# one whom the access-removal test archives.
docker compose -f compose.yml --env-file .env exec -T hrflow python - < app_person.py
cd browser
[ -d node_modules ] || npm ci --no-audit --no-fund
npx playwright install ${PLAYWRIGHT_INSTALL_ARGS:-chromium}
npx playwright test "$@"
cd ..

# The sign-ins above passed codes and state in addresses. No log line of the test stack may hold them; only the
# number of such lines is printed, never the lines.
logs=$(docker compose -f compose.yml --env-file .env logs --no-color hrflow support fake-google frontdoor) \
  || { echo "FAIL: could not read the test stack logs" >&2; exit 1; }
grep -q "points at the fake Google" <<<"$logs" || { echo "FAIL: the HRFlow log is missing" >&2; exit 1; }
grep -q '"sign_in"' <<<"$logs" || { echo "FAIL: the Support log is missing" >&2; exit 1; }
leaks=$(grep -cE '[?&](code|state|code_challenge)=' <<<"$logs" || true)
[ "$leaks" = 0 ] || { echo "FAIL: $leaks log lines hold sign-in codes or state" >&2; exit 1; }
echo "OK: no log line holds a sign-in code or state"
