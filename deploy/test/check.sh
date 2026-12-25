#!/usr/bin/env bash
# Checks the running test stack: both services healthy, and the Support login cannot open the HRFlow database.
set -euo pipefail
cd "$(dirname "$0")"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE
dc() { docker compose -f compose.yml --env-file .env "$@"; }
fail() { echo "FAIL: $*" >&2; exit 1; }

curl -fsS http://127.0.0.1:58080/api/health >/dev/null || fail "test HRFlow is not healthy"
curl -fsS http://127.0.0.1:58081/api/health/ready >/dev/null || fail "Support service is not ready"
echo "OK: test HRFlow and Support service are up"

code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:58081/internal/v1/ping)
[ "$code" = 401 ] || fail "an internal call without a service identity got $code, not 401"
echo "OK: internal calls without a service identity are refused"

# Passwords are passed through the container environment, never printed.
if dc exec -T db sh -c 'PGPASSWORD="$SUPPORT_APP_PASSWORD" psql -h 127.0.0.1 -U "$SUPPORT_APP_USER" -d "$HRFLOW_DB_NAME" -c "select 1"' >/dev/null 2>&1; then
  fail "the Support login could open the HRFlow database"
fi
dc exec -T db sh -c 'PGPASSWORD="$SUPPORT_APP_PASSWORD" psql -h 127.0.0.1 -U "$SUPPORT_APP_USER" -d "$SUPPORT_DB_NAME" -c "select 1"' >/dev/null \
  || fail "the Support login cannot open its own database"
echo "OK: the Support login reaches only its own database"

limits=$(docker inspect --format '{{.Name}} {{.HostConfig.Memory}}' $(dc ps -q))
echo "$limits" | awk '$2 == 0 { bad = 1; print "FAIL: no memory limit on " $1 } END { exit bad }' >&2 \
  || fail "every test container needs a memory limit"
echo "OK: every container has a memory limit"
