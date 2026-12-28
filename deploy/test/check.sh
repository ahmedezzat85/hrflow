#!/usr/bin/env bash
# Checks the running test stack: both services healthy, and the Support login cannot open the HRFlow database.
set -euo pipefail
cd "$(dirname "$0")"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE
# Git Bash on Windows would turn a path inside a container (/certs) into a Windows path. No effect on Linux.
docker() { MSYS_NO_PATHCONV=1 command docker "$@"; }
dc() { docker compose -f compose.yml --env-file .env "$@"; }
fail() { echo "FAIL: $*" >&2; exit 1; }

curl -fsS http://127.0.0.1:58080/api/health >/dev/null || fail "test HRFlow is not healthy"
curl -fsS http://127.0.0.1:58081/api/health/ready >/dev/null || fail "Support service is not ready"
echo "OK: test HRFlow and Support service are up"

code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:58081/internal/v1/ping)
[ "$code" = 401 ] || fail "an internal call without a service identity got $code, not 401"
echo "OK: internal calls without a service identity are refused"

code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:58080/internal/v1/sign-in/keys)
[ "$code" = 401 ] || fail "HRFlow's person keys without a service identity got $code, not 401"
echo "OK: HRFlow publishes its person keys to services only"

# Passwords are passed through the container environment, never printed.
if dc exec -T db sh -c 'PGPASSWORD="$SUPPORT_APP_PASSWORD" psql -h 127.0.0.1 -U "$SUPPORT_APP_USER" -d "$HRFLOW_DB_NAME" -c "select 1"' >/dev/null 2>&1; then
  fail "the Support login could open the HRFlow database"
fi
dc exec -T db sh -c 'PGPASSWORD="$SUPPORT_APP_PASSWORD" psql -h 127.0.0.1 -U "$SUPPORT_APP_USER" -d "$SUPPORT_DB_NAME" -c "select 1"' >/dev/null \
  || fail "the Support login cannot open its own database"
echo "OK: the Support login reaches only its own database"

# M1 demo: each service calls the other with its signed identity and sends it a message the worker delivers.
dc exec -T hrflow python -m platform_link.ping --wait 30 || fail "HRFlow could not reach or message the Support service"
echo "OK: HRFlow called the Support service and its message was delivered"
dc exec -T support python -m app.ping --wait 30 || fail "the Support service could not reach or message HRFlow"
echo "OK: the Support service called HRFlow and its message was delivered"
dc exec -T support python -m app.snapshot || fail "the Support service could not read HRFlow's products, staff and holidays"
echo "OK: the Support service holds HRFlow's products, staff and holidays"

# SIGN-2a: the HTTPS front door. curl trusts only the throwaway certificate and resolves both names to 127.0.0.1.
cert=$(mktemp); trap 'rm -f "$cert"' EXIT
dc exec -T frontdoor cat /certs/cert.pem > "$cert"
door() { curl -sS --cacert "$cert" --resolve "$1:58443:127.0.0.1" -o /dev/null -w '%{http_code}' "https://$1:58443$2"; }
for name in hrflow.demo.localhost support.demo.localhost; do
  for path in /internal /internal/v1/ping /internal/v1/sign-in/keys; do
    code=$(door "$name" "$path"); [ "$code" = 404 ] || fail "$name$path answered $code through the front door, not 404"
  done
done
echo "OK: /internal answers 404 through the front door on both names"
# Support's name routes only its pages (/, /contracts, /desk), /assets/ and /api/; anything else stops at the door.
# SIGN-3c: the test-only page of support/fe/tests/ui/page/ is never served either.
for path in /docs /openapi.json /health /contractsx /desk-old /other/page /ui-test/form /tests/ui/page/ui-test.html; do
  code=$(door support.demo.localhost "$path"); [ "$code" = 404 ] || fail "support.demo.localhost$path answered $code, not 404"
done
echo "OK: the front door routes only Support's pages, files and API"
[ "$(door hrflow.demo.localhost /api/health)" = 200 ] || fail "HRFlow's API is not reachable through the front door"
[ "$(door hrflow.demo.localhost /)" = 200 ] || fail "HRFlow's pages are not served through the front door"
[ "$(door support.demo.localhost /api/health/ready)" = 200 ] || fail "Support is not reachable through the front door"
echo "OK: the front door serves HRFlow's pages and API, and Support, over HTTPS"
curl -fsS http://127.0.0.1:58082/_test/health >/dev/null || fail "the fake Google is not up"
echo "OK: the fake Google is up"

# The images built from the production Dockerfiles hold none of the test-only files. The scan must run to its end
# (SCAN-DONE) and must find the folder it expects; only "no match" counts as clean.
scan='set -u
  expected=$1; shift
  [ -e "$expected" ] || { echo "SCAN-ERROR: $expected missing"; exit 2; }
  paths=""; for p in "$@"; do [ -e "$p" ] && paths="$paths $p"; done
  find / -xdev \( -path /proc -o -path /sys \) -prune -o \( -name fake-google -o -name hrflow-start \
    -o -name make_cert.py -o -name test-proxy.conf -o -name app_person.py -o -name "test-boot*" \) -print || { echo "SCAN-ERROR: find"; exit 3; }
  grep -rIl HRFLOW-TEST-STACK-ONLY $paths; rc=$?
  [ "$rc" -le 1 ] || { echo "SCAN-ERROR: grep $rc"; exit 4; }
  echo SCAN-DONE'
for spec in "hrflow-m1test-app:local /app" "hrflow-m1test-web:local /etc/nginx"; do
  set -- $spec
  out=$(docker run --rm --user 0 --network none --entrypoint sh "$1" -c "$scan" scan "$2" \
        /app /etc/nginx /usr/share/nginx /docker-entrypoint.d /entrypoint.sh /usr/local/lib) \
    || fail "could not inspect $1: $out"
  [ "$(printf '%s\n' "$out" | tail -n 1)" = SCAN-DONE ] || fail "the inspection of $1 did not finish: $out"
  found=$(printf '%s\n' "$out" | sed '$d')
  [ -z "$found" ] || fail "$1 holds test-only files: $found"
done
echo "OK: the production images hold no fake Google, start script or front door settings"

limits=$(docker inspect --format '{{.Name}} {{.HostConfig.Memory}}' $(dc ps -q))
echo "$limits" | awk '$2 == 0 { bad = 1; print "FAIL: no memory limit on " $1 } END { exit bad }' >&2 \
  || fail "every test container needs a memory limit"
echo "OK: every container has a memory limit"
