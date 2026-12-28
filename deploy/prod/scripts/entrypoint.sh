#!/bin/sh
# Starts the API. It never changes the database: migrations are a separate step (the "migrate" service in
# docker-compose.yml), so the previous version can still start after a release changed the database.
# docker-compose.yml sets the same command itself, because images up to v1.4.17 migrate in their own entrypoint.
set -e
cd /app
echo "[entrypoint] Starting HRFlow API..."
# One worker on purpose. Payroll previews and the Idempotency-Key registry are held in process memory, so with two workers a
# request can reach a worker that never saw the preview or the first request (lost bonuses, a retried transfer processed
# twice; docs/REVIEW.md ARC-07). Requests are still handled concurrently inside the single worker. Raise this only after
# those two are stored in the database.
exec uvicorn main:app --host 0.0.0.0 --port 8000 \
    --proxy-headers --forwarded-allow-ips="*" --no-server-header --workers 1
