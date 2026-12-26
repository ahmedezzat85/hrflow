# Support service image (API now; the Contracts and Support Desk pages are added later). Build context: repository root.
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

RUN useradd --system --uid 10002 --home-dir /app support && mkdir -p /data/files \
    && chown -R support:support /app /data
USER support
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status==200 else 1)"

# Starts the API only. Migrations are a separate step: python -m app.migrate (see deploy/test/compose.yml).
CMD ["uvicorn", "app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-access-log"]
