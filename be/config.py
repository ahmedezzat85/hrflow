"""
Configuration for HRFlow backend.

All settings come from environment variables. For local development only, the
repo-root `.env` is loaded as a convenience; in production the platform (Docker
Compose, an orchestrator, a CI/CD secret store) injects real environment
variables and no `.env` file is read. The full list of variables is documented
in the repo-root `.env.example` (development) and `.env.prod.example` (production).
"""
import os
from dotenv import load_dotenv

_BE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_BE_DIR)

# Real environment variables always win (override=False). Skipped in production
# so a stray file can never change a deployed configuration.
if os.getenv("ENVIRONMENT", "development").lower() != "production":
    load_dotenv(os.path.join(_REPO_ROOT, ".env"), override=False)

class Config:
    # "development" (default, local work) or "production". Controls whether
    # the strict security checks in Config.validate() below are enforced.
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
    IS_PRODUCTION = ENVIRONMENT.lower() == "production"

    # Path to the Google Service Account JSON key file (Sheets export + Drive access).
    # It is a secret: keep it outside git and outside the image (repo-root `secrets/`
    # in development, a read-only mount such as /run/secrets in containers).
    GOOGLE_CREDENTIALS_FILE = os.getenv(
        "GOOGLE_CREDENTIALS_FILE", os.path.join(_REPO_ROOT, "secrets", "google-credentials.json")
    )

    # The ID of your Google Sheet (found in its URL between /d/ and /edit)
    SPREADSHEET_ID = os.getenv("SPREADSHEET_ID", "")

    # The ID of the Google Drive folder (in your own Drive) that the service
    # account has been shared on as Editor. All employee document sub-folders
    # are created inside this root folder. Found in the folder's URL after /folders/.
    DRIVE_ROOT_FOLDER_ID = os.getenv("DRIVE_ROOT_FOLDER_ID", "")

    # Secret key used to sign our own session tokens (issued after Google verifies
    # the user). MUST be set explicitly via env var - there is intentionally no
    # default value here. A missing/placeholder secret would let anyone forge
    # admin session cookies, so Config.validate() refuses to let the app start
    # without a real one.
    SECRET_KEY = os.getenv("SECRET_KEY", "")

    # ---- Session lifetime ----
    # The session JWT is short-lived: when it is about to expire (or has expired) the server renews it by
    # exchanging the user's stored Google refresh token. Google refusing the token ends the session.
    SESSION_ACCESS_MINUTES = int(os.getenv("SESSION_ACCESS_MINUTES", "60"))
    # Absolute limit since the Google sign-in; after this the user signs in with Google again.
    SESSION_MAX_AGE_DAYS = int(os.getenv("SESSION_MAX_AGE_DAYS", "30"))

    # ---- Accountant sheet translation (D-068) ----
    # Optional. Puts the English wording of bills into Arabic on the accountant sheet; each translation is stored once.
    # Only the description text is sent, never names, amounts or account details. Empty: built-in glossary only.
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

    # ---- Session cookie settings ----
    # The session token lives in an HttpOnly cookie (never in localStorage and
    # never in a URL query string), so it cannot be read or exfiltrated by
    # JavaScript running on the page - even if an XSS bug exists elsewhere.
    SESSION_COOKIE_NAME = os.getenv("SESSION_COOKIE_NAME", "hrflow_session")

    # "Secure" (HTTPS-only) is forced on in production and left off in local
    # dev, since plain http://localhost cannot carry a Secure cookie.
    COOKIE_SECURE = IS_PRODUCTION

    # "Lax" is used intentionally instead of "Strict"/"None":
    # - A frontend on http://localhost:5173 and a backend on http://localhost:8000
    #   are different *origins* but the same *site* (both "localhost"), and
    #   SameSite is evaluated at the site level - so a "Lax" cookie is still
    #   sent on these cross-port fetch() calls, with no HTTPS needed in dev.
    # - In production, keep the frontend and API on the same registrable
    #   domain (e.g. app.example.com / api.example.com) so "Lax" keeps working
    #   with COOKIE_SECURE=True. If they ever end up on unrelated domains,
    #   this must become "None" (which then strictly requires Secure=True).
    COOKIE_SAMESITE = "lax"

    # CORS allowed origins (comma separated). Use "*" for local prototyping
    # only - Config.validate() refuses "*" when ENVIRONMENT=production.
    # Default: the local Vite and preview ports only (audit 2026-11, L-3); "*" with credentials let any site
    # read a developer's local API while they browsed.
    ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://localhost:8080")

    # ---- Google Sign-In (Sign In With Google) settings ----
    # OAuth 2.0 Web Client ID from Google Cloud Console (Credentials page)
    GOOGLE_OAUTH_CLIENT_ID = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "")

    # The client's secret, used only by the backend to exchange the sign-in code and to renew sessions.
    # Never sent to the browser. Required when ENVIRONMENT=production.
    GOOGLE_OAUTH_CLIENT_SECRET = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "")

    # Encrypts the stored Google refresh tokens. One or more comma-separated Fernet keys; the first encrypts,
    # all decrypt (put a new key first to rotate). Generate one:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # Required when ENVIRONMENT=production; in development a key is derived from SECRET_KEY.
    TOKEN_ENCRYPTION_KEY = os.getenv("TOKEN_ENCRYPTION_KEY", "")

    # Your Google Workspace domain, e.g. "hrflow.com". Only accounts with this
    # domain (checked via the token's "hd" claim) will be allowed to log in.
    # Leave blank to allow any Google account (NOT recommended for production;
    # Config.validate() requires this to be set when ENVIRONMENT=production).
    ALLOWED_WORKSPACE_DOMAIN = os.getenv("ALLOWED_WORKSPACE_DOMAIN", "")

    # ---- Logging settings ----
    # Minimum severity written to both console and file:
    # DEBUG | INFO | WARNING | ERROR | CRITICAL
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    # Path to the log file. Directory is created automatically if missing.
    # Point this at a persistent/mounted path in production so logs survive restarts.
    LOG_FILE_PATH = os.getenv("LOG_FILE_PATH", "logs/hrflow.log")

    # Rotating file handler settings
    LOG_MAX_BYTES = int(os.getenv("LOG_MAX_BYTES", str(5 * 1024 * 1024)))  # 5MB default
    LOG_BACKUP_COUNT = int(os.getenv("LOG_BACKUP_COUNT", "5"))

    # ---- Invoice template settings ----
    INVOICE_TEMPLATE_PATH = os.getenv("INVOICE_TEMPLATE_PATH", "")
    INVOICE_TEMPLATE_VERSION = os.getenv("INVOICE_TEMPLATE_VERSION", "v1")

    # ---- Google Sheets caching & quota settings ----
    # In-memory TTL in seconds for get_all_records() reads per sheet tab.
    # Set to 0 to disable caching (not recommended; causes quota exhaustion).
    SHEETS_CACHE_TTL_SECONDS = int(os.getenv("SHEETS_CACHE_TTL_SECONDS", "30"))

    # ---- Database & Storage Engine settings ----
    # Storage engine mode: "sql" (default, SQL as primary system of record), "dual", or "sheets" (legacy)
    STORAGE_ENGINE = os.getenv("STORAGE_ENGINE", "sql").lower()

    # Relational Database engine type: "sqlite" (default) or "postgres" / "postgresql"
    DB_TYPE = os.getenv("DB_TYPE", "sqlite").lower()

    # Discrete PostgreSQL connection parameters (used if DATABASE_URL is not explicitly set)
    POSTGRES_USER = os.getenv("POSTGRES_USER", "postgres")
    POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "")
    POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
    POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5432")
    POSTGRES_DB = os.getenv("POSTGRES_DB", "hrflow")

    # SQLite file path when DB_TYPE="sqlite"
    _raw_sqlite_path = os.getenv("SQLITE_PATH", "./hrflow.db")
    if not os.path.isabs(_raw_sqlite_path):
        _base_dir = os.path.dirname(os.path.abspath(__file__))
        _clean_rel = _raw_sqlite_path[2:] if _raw_sqlite_path.startswith("./") else _raw_sqlite_path
        SQLITE_PATH = os.path.normpath(os.path.join(_base_dir, _clean_rel))
    else:
        SQLITE_PATH = _raw_sqlite_path

    # Database connection pool tuning (PostgreSQL)
    DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "10"))
    DB_MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "20"))
    DB_POOL_RECYCLE = int(os.getenv("DB_POOL_RECYCLE", "1800"))

    # Relational database connection URL.
    # If explicitly set in the environment, takes precedence. Otherwise resolved from DB_TYPE.
    _raw_db_url = os.getenv("DATABASE_URL")
    if _raw_db_url and _raw_db_url.strip():
        DATABASE_URL = _raw_db_url.strip()
    elif DB_TYPE in ("postgres", "postgresql"):
        if POSTGRES_PASSWORD:
            DATABASE_URL = f"postgresql://{POSTGRES_USER}:{POSTGRES_PASSWORD}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
        else:
            DATABASE_URL = f"postgresql://{POSTGRES_USER}@{POSTGRES_HOST}:{POSTGRES_PORT}/{POSTGRES_DB}"
    else:
        DATABASE_URL = f"sqlite:///{SQLITE_PATH}"

    # ---- File & Document Storage Destination settings ----
    # Storage backend: "drive" (default, Google Drive) or "local" (local filesystem)
    FILE_STORAGE_BACKEND = os.getenv("FILE_STORAGE_BACKEND", "drive").lower()

    # Unified file storage root (governed by docs/file-storage/26-file-storage-layout-plan.md)
    # Replaces LOCAL_STORAGE_PATH, BILL_UPLOADS_DIR, FINANCE_UPLOADS_DIR.
    HRFLOW_FILES_ROOT = os.getenv(
        "HRFLOW_FILES_ROOT",
        os.getenv("LOCAL_STORAGE_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "storage"))
    )

    # Deprecated fallback for backwards compatibility
    LOCAL_STORAGE_PATH = HRFLOW_FILES_ROOT

    # ---- Link to the company's Support service (platform plan, MSG-1d) ----
    # Off by default: HRFlow then works exactly as before and /internal/v1 does not exist.
    # When on, other services call /internal/v1 with their own signed identity, never a user session.
    PLATFORM_LINK_ENABLED = os.getenv("PLATFORM_LINK_ENABLED", "false").strip().lower() in ("1", "true", "yes")
    # JSON list of the public keys HRFlow trusts on /internal/v1 (public keys only; not secret).
    PLATFORM_TRUSTED_KEYS_FILE = os.getenv("PLATFORM_TRUSTED_KEYS_FILE", "")
    # HRFlow's own private signing key (a secret file, mounted read-only) and its key id.
    PLATFORM_SIGNING_KEY_FILE = os.getenv("PLATFORM_SIGNING_KEY_FILE", "")
    PLATFORM_SIGNING_KEY_ID = os.getenv("PLATFORM_SIGNING_KEY_ID", "")
    # Where the delivery worker reaches the Support service, e.g. http://support:8000
    PLATFORM_SUPPORT_URL = os.getenv("PLATFORM_SUPPORT_URL", "")
    # HRFlow's private key for person tokens (SIGN-2b): a secret file separate from the service key, and its key id.
    PLATFORM_PERSON_SIGNING_KEY_FILE = os.getenv("PLATFORM_PERSON_SIGNING_KEY_FILE", "")
    PLATFORM_PERSON_SIGNING_KEY_ID = os.getenv("PLATFORM_PERSON_SIGNING_KEY_ID", "")
    # Optional, during a key change only: JSON list of older public person keys still published (not secret).
    PLATFORM_PERSON_PREVIOUS_KEYS_FILE = os.getenv("PLATFORM_PERSON_PREVIOUS_KEYS_FILE", "")
    # Sign-in codes (SIGN-2c): the exact addresses HRFlow may send the browser back to with a code, comma-separated.
    # Empty: no company service can sign in through HRFlow.
    PLATFORM_SUPPORT_RETURN_URLS = os.getenv("PLATFORM_SUPPORT_RETURN_URLS", "")
    # Browser address of the Support service, e.g. https://support.example.com (SIGN-1a).
    # Optional: when set, the plain page for app-only people links to <url>/contracts and <url>/desk.
    # Must be an absolute https URL with no path, query or credentials; checked at start.
    PLATFORM_SUPPORT_PUBLIC_URL = os.getenv("PLATFORM_SUPPORT_PUBLIC_URL", "").strip()


    @classmethod
    def validate(cls):
        """
        Fails fast at startup if security-critical settings are missing or
        unsafe, instead of silently running insecurely. Called once from
        main.py before the app starts serving requests. Some checks only
        apply when ENVIRONMENT=production so local development stays
        low-friction (see docs/analysis/security-analysis-plan.md, Phase 1).
        """
        errors = []

        if not cls.SECRET_KEY or cls.SECRET_KEY == "change-this-secret-in-production":
            errors.append(
                "SECRET_KEY is not set. Generate one, e.g.:\n"
                "    python -c \"import secrets; print(secrets.token_hex(32))\"\n"
                "  and set it as the SECRET_KEY environment variable before starting the app."
            )

        if cls.FILE_STORAGE_BACKEND not in ("drive", "local"):
            errors.append(
                f"FILE_STORAGE_BACKEND must be 'drive' or 'local', got '{cls.FILE_STORAGE_BACKEND}'"
            )

        if cls.FILE_STORAGE_BACKEND == "local":
            try:
                os.makedirs(cls.LOCAL_STORAGE_PATH, exist_ok=True)
            except Exception as e:
                errors.append(
                    f"LOCAL_STORAGE_PATH '{cls.LOCAL_STORAGE_PATH}' cannot be created or accessed: {e}"
                )

        if cls.STORAGE_ENGINE != "sql":
            errors.append(
                f"STORAGE_ENGINE '{cls.STORAGE_ENGINE}' is not supported. HRFlow operates exclusively on SQL ('sql') as its database engine. Google Sheets is only supported as an export destination."
            )

        if cls.DB_TYPE not in ("sqlite", "postgres", "postgresql"):
            errors.append(
                f"DB_TYPE must be 'sqlite', 'postgres', or 'postgresql', got '{cls.DB_TYPE}'"
            )

        if cls.DB_TYPE in ("postgres", "postgresql") and not cls.DATABASE_URL.startswith(("postgresql://", "postgres://")):
            errors.append(
                f"DB_TYPE is '{cls.DB_TYPE}' but DATABASE_URL '{cls.DATABASE_URL}' does not start with postgresql://"
            )
        elif cls.DB_TYPE == "sqlite" and not cls.DATABASE_URL.startswith("sqlite"):
            errors.append(
                f"DB_TYPE is 'sqlite' but DATABASE_URL '{cls.DATABASE_URL}' does not start with sqlite"
            )

        public_url_error = support_public_url_error(cls.PLATFORM_SUPPORT_PUBLIC_URL)
        if public_url_error:
            errors.append(f"PLATFORM_SUPPORT_PUBLIC_URL is invalid: {public_url_error}")

        if cls.PLATFORM_LINK_ENABLED and not cls.PLATFORM_TRUSTED_KEYS_FILE:
            errors.append("PLATFORM_LINK_ENABLED is on but PLATFORM_TRUSTED_KEYS_FILE is not set.")
        if cls.PLATFORM_LINK_ENABLED:
            if not cls.PLATFORM_PERSON_SIGNING_KEY_FILE or not cls.PLATFORM_PERSON_SIGNING_KEY_ID:
                errors.append("PLATFORM_LINK_ENABLED is on but PLATFORM_PERSON_SIGNING_KEY_FILE or "
                              "PLATFORM_PERSON_SIGNING_KEY_ID is not set.")
            elif not os.path.isfile(cls.PLATFORM_PERSON_SIGNING_KEY_FILE):
                errors.append("PLATFORM_PERSON_SIGNING_KEY_FILE does not point to a readable file.")

        if cls.PLATFORM_LINK_ENABLED and cls.IS_PRODUCTION:
            from browser_reads import listed_service_origins
            support = ",".join(u for u in (cls.PLATFORM_SUPPORT_RETURN_URLS, cls.PLATFORM_SUPPORT_PUBLIC_URL) if u)
            if listed_service_origins(cls.ALLOWED_ORIGINS, support):
                errors.append(
                    "ALLOWED_ORIGINS lists the Support address (PLATFORM_SUPPORT_RETURN_URLS or "
                    "PLATFORM_SUPPORT_PUBLIC_URL) while ENVIRONMENT=production. Its pages must never read or change "
                    "HRFlow's data; remove it."
                )

        if cls.IS_PRODUCTION:
            if not cls.GOOGLE_OAUTH_CLIENT_SECRET:
                errors.append("GOOGLE_OAUTH_CLIENT_SECRET is not set while ENVIRONMENT=production.")
            if not cls.TOKEN_ENCRYPTION_KEY:
                errors.append("TOKEN_ENCRYPTION_KEY is not set while ENVIRONMENT=production.")
            else:
                from token_crypto import validate_keys
                key_error = validate_keys(cls.TOKEN_ENCRYPTION_KEY)
                if key_error:
                    errors.append(f"TOKEN_ENCRYPTION_KEY is invalid: {key_error}")
            if cls.ALLOWED_ORIGINS == "*":
                errors.append(
                    "ALLOWED_ORIGINS is '*' while ENVIRONMENT=production. Set an "
                    "explicit comma-separated list of allowed frontend origins."
                )
        if errors:
            raise RuntimeError(
                "HRFlow refused to start due to unsafe configuration:\n- "
                + "\n- ".join(errors)
            )


def support_public_url_error(value):
    """Why PLATFORM_SUPPORT_PUBLIC_URL is not usable, or None when it is empty or valid.

    Valid: an absolute https URL with a host and nothing else (a trailing "/" is allowed).
    """
    if not value:
        return None
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(value)
        port = parts.port  # raises ValueError for a bad port
    except ValueError:
        return "not a valid URL."
    if parts.scheme != "https":
        return "must start with https://."
    if not parts.hostname:
        return "must name a host."
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return "must not contain credentials."
    if parts.path not in ("", "/"):
        return "must not contain a path."
    if parts.query or parts.fragment or "?" in value or "#" in value:
        return "must not contain a query or fragment."
    del port
    return None


def support_public_url(value):
    """The validated Support browser address without a trailing slash, or "" when not set."""
    if not value or support_public_url_error(value):
        return ""
    return value.rstrip("/")
