#!/usr/bin/env bash
# Starts the test stack (project hrflow-m1test) beside production. Made-up data only.
# First run: creates deploy/test/.env with random test passwords (never commit it; it is git-ignored).
set -euo pipefail
cd "$(dirname "$0")"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE  # never let a shell setting point this at another project

if [ ! -f .env ]; then
  rand() { python3 -c 'import secrets; print(secrets.token_urlsafe(24))'; }
  key() { python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())'; }
  umask 077
  {
    echo "# Test stack only. Random values made by up.sh; not used anywhere else."
    echo "TEST_PG_SUPERUSER_PASSWORD=$(rand)"
    echo "TEST_HRFLOW_DB_PASSWORD=$(rand)"
    echo "TEST_SUPPORT_OWNER_PASSWORD=$(rand)"
    echo "TEST_SUPPORT_APP_PASSWORD=$(rand)"
    echo "TEST_HRFLOW_SECRET_KEY=$(rand)$(rand)"
    echo "TEST_HRFLOW_TOKEN_KEY=$(key)"
  } > .env
  echo "Created deploy/test/.env with new test passwords"
fi

docker compose -f compose.yml --env-file .env up -d --build --wait "$@"
./people.sh
./check.sh
