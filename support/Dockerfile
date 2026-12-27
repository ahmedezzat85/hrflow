# Support service image: the API and the built Contracts and Support Desk pages, so the two always match.
# Build context: repository root.

# Pages (support/fe). Only the build output reaches the final image; Node and the packages stay behind.
FROM node:22-slim AS pages
WORKDIR /src/support/fe
# Colours come from HRFlow's tokens file, read at build time.
COPY fe/src/styles/tokens.css /src/fe/src/styles/tokens.css
COPY support/fe/package.json support/fe/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY support/fe/ ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY libs/platform_kit /opt/platform_kit
COPY support/be/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt /opt/platform_kit

COPY support/be/app ./app
COPY support/be/migrations ./migrations
COPY support/be/alembic.ini ./alembic.ini
COPY --from=pages /src/support/fe/dist ./pages

RUN useradd --system --uid 10002 --home-dir /app support && mkdir -p /data/files \
    && chown -R support:support /app /data
USER support
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status==200 else 1)"

# Starts the API only. Migrations are a separate step: python -m app.migrate (see deploy/test/compose.yml).
CMD ["uvicorn", "app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-access-log"]
