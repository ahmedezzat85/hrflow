"""Settings, read only from the environment. Nothing here has a production default for a secret."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    environment: str
    # Runtime login: reads and writes rows, cannot change the schema.
    database_url: str
    # Owner login: used only by the separate migration step (python -m app.migrate).
    migration_database_url: str
    # Name of the runtime login, so migrations can grant it access to new tables.
    app_role: str
    log_level: str = "INFO"
    # JSON list of the public keys of services that may call /internal/v1 (MSG-2)
    trusted_keys_file: str = ""
    # Delivering messages to HRFlow (MSG-1c): its address and this service's private signing key
    hrflow_internal_url: str = ""
    signing_key_file: str = ""
    signing_key_id: str = ""
    # Folder for uploaded files (BASE-5), on its own volume
    files_root: str = ""
    # Sign-in through HRFlow (SIGN-3a): HRFlow's address as the browser sees it, this service's callback address
    # (exactly as listed in HRFlow's PLATFORM_SUPPORT_RETURN_URLS), and a secret key file used to encrypt the
    # renewal credential and the short sign-in cookie
    hrflow_public_url: str = ""
    sign_in_return_url: str = ""
    session_key_file: str = ""
    # The address browsers use for this service, e.g. https://support.example.com (SIGN-5a). Required: changes under
    # /api are accepted only with exactly this Origin.
    public_origin: str = ""


def load_settings() -> Settings:
    return Settings(
        environment=os.getenv("SUPPORT_ENV", "development"),
        database_url=os.getenv("SUPPORT_DATABASE_URL", ""),
        migration_database_url=os.getenv("SUPPORT_MIGRATION_DATABASE_URL", ""),
        app_role=os.getenv("SUPPORT_APP_ROLE", "support_app"),
        log_level=os.getenv("SUPPORT_LOG_LEVEL", "INFO"),
        trusted_keys_file=os.getenv("SUPPORT_TRUSTED_KEYS_FILE", ""),
        hrflow_internal_url=os.getenv("SUPPORT_HRFLOW_INTERNAL_URL", ""),
        signing_key_file=os.getenv("SUPPORT_SIGNING_KEY_FILE", ""),
        signing_key_id=os.getenv("SUPPORT_SIGNING_KEY_ID", ""),
        files_root=os.getenv("SUPPORT_FILES_ROOT", ""),
        hrflow_public_url=os.getenv("SUPPORT_HRFLOW_PUBLIC_URL", ""),
        sign_in_return_url=os.getenv("SUPPORT_SIGN_IN_RETURN_URL", ""),
        session_key_file=os.getenv("SUPPORT_SESSION_KEY_FILE", ""),
        public_origin=os.getenv("SUPPORT_PUBLIC_ORIGIN", ""),
    )
