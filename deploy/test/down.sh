#!/usr/bin/env bash
# Stops the test stack. Add --wipe to delete its test database volume as well. Production is never touched:
# this file only ever names the hrflow-m1test project.
set -euo pipefail
cd "$(dirname "$0")"
unset COMPOSE_PROJECT_NAME COMPOSE_FILE
if [ "${1:-}" = "--wipe" ]; then
  docker compose -f compose.yml --env-file .env down -v
else
  docker compose -f compose.yml --env-file .env down
fi
