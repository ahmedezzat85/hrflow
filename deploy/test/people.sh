#!/usr/bin/env bash
# Adds the made-up people to the running test stack; safe to run again. The fake Google's sign-in page has a button
# for each of them. Test stack only.
set -euo pipefail
cd "$(dirname "$0")"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE
docker compose -f compose.yml --env-file .env exec -T hrflow \
  python scripts/bootstrap_admin.py --email test.admin@example.test --name "Test Admin"
# SIGN-2d: a made-up person with two app permissions only, for the Support sign-in through HRFlow; SIGN-4a: a second
# one whom the access-removal test archives.
docker compose -f compose.yml --env-file .env exec -T hrflow python - < app_person.py
