#!/usr/bin/env bash
# Browser tests on the running test stack (start it with deploy/test/up.sh). Made-up people only; no Google.
# Adds the made-up person the tests sign in as, then runs deploy/test/browser/*.spec.js in Chromium.
set -euo pipefail
cd "$(dirname "$0")"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE
docker compose -f compose.yml --env-file .env exec -T hrflow \
  python scripts/bootstrap_admin.py --email test.admin@example.test --name "Test Admin"
cd browser
[ -d node_modules ] || npm ci --no-audit --no-fund
npx playwright install ${PLAYWRIGHT_INSTALL_ARGS:-chromium}
npx playwright test "$@"
