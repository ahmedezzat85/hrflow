"""
test_config_validation.py
Direct unit tests for Config.validate() - the fail-fast startup check
added in Phase 1. See docs/analysis/security-analysis-plan.md, findings
#1 and #4/#6.
"""
import importlib
import os
import pytest


@pytest.fixture(autouse=True)
def _restore_config_after_each_test():
    """Every test here reloads config.py with made-up settings. Afterwards the environment is put back
    and config.py reloaded again, so later tests in the same worker (which reload main.py and run
    Config.validate()) never see a Config left behind by this file."""
    saved = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(saved)
    import config as config_module
    importlib.reload(config_module)


def _fresh_config(monkeypatch, **env_overrides):
    """
    Resets all Config-relevant env vars to a known-empty state before
    applying overrides, then reloads config.py so Config's class
    attributes reflect exactly this call's env vars - not whatever any
    previously-run test left in os.environ or in an already-imported
    module. Explicit empty-string overwrites (not just delenv) are used
    for SECRET_KEY/ALLOWED_WORKSPACE_DOMAIN so a stale non-empty value
    from another test's monkeypatch.setenv can never leak through,
    regardless of test execution order.
    """
    monkeypatch.setenv("SECRET_KEY", "")
    monkeypatch.setenv("ALLOWED_WORKSPACE_DOMAIN", "")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    for key, value in env_overrides.items():
        monkeypatch.setenv(key, value)
    import config as config_module
    importlib.reload(config_module)
    return config_module.Config


def test_validate_raises_when_secret_key_is_missing(monkeypatch):
    Config = _fresh_config(monkeypatch)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Config.validate()


def test_validate_raises_when_secret_key_is_the_known_placeholder(monkeypatch):
    Config = _fresh_config(monkeypatch, SECRET_KEY="change-this-secret-in-production")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Config.validate()


def test_validate_passes_with_a_real_secret_in_development(monkeypatch):
    Config = _fresh_config(monkeypatch, SECRET_KEY="a-real-random-secret-value")
    Config.validate()


def test_validate_raises_in_production_with_wildcard_cors(monkeypatch):
    Config = _fresh_config(
        monkeypatch, SECRET_KEY="a-real-random-secret-value", ENVIRONMENT="production",
        ALLOWED_ORIGINS="*", ALLOWED_WORKSPACE_DOMAIN="hrflow.example.com",
    )
    with pytest.raises(RuntimeError, match="ALLOWED_ORIGINS"):
        Config.validate()


_FERNET_KEY = "".join("A" for _ in range(43)) + "="


def test_validate_passes_in_production_without_workspace_domain(monkeypatch):
    """Per D-013, production start no longer requires ALLOWED_WORKSPACE_DOMAIN."""
    Config = _fresh_config(
        monkeypatch, SECRET_KEY="a-real-random-secret-value", ENVIRONMENT="production",
        ALLOWED_ORIGINS="https://app.hrflow.example.com",
        GOOGLE_OAUTH_CLIENT_SECRET="a-client-secret", TOKEN_ENCRYPTION_KEY=_FERNET_KEY,
    )
    Config.validate()


def test_validate_passes_in_production_with_all_settings_correct(monkeypatch):
    Config = _fresh_config(
        monkeypatch, SECRET_KEY="a-real-random-secret-value", ENVIRONMENT="production",
        ALLOWED_ORIGINS="https://app.hrflow.example.com", ALLOWED_WORKSPACE_DOMAIN="hrflow.example.com",
        GOOGLE_OAUTH_CLIENT_SECRET="a-client-secret", TOKEN_ENCRYPTION_KEY=_FERNET_KEY,
    )
    Config.validate()


def test_cookie_secure_flag_follows_environment(monkeypatch):
    dev_config = _fresh_config(monkeypatch, SECRET_KEY="x", ENVIRONMENT="development")
    assert dev_config.COOKIE_SECURE is False
    prod_config = _fresh_config(monkeypatch, SECRET_KEY="x", ENVIRONMENT="production")
    assert prod_config.COOKIE_SECURE is True


def test_validate_raises_with_invalid_storage_backend(monkeypatch):
    Config = _fresh_config(monkeypatch, SECRET_KEY="x", FILE_STORAGE_BACKEND="invalid_backend")
    with pytest.raises(RuntimeError, match="FILE_STORAGE_BACKEND must be 'drive' or 'local'"):
        Config.validate()


def test_validate_passes_with_local_storage_backend(monkeypatch, tmp_path):
    local_path = str(tmp_path / "custom_storage")
    Config = _fresh_config(monkeypatch, SECRET_KEY="x", FILE_STORAGE_BACKEND="local", HRFLOW_FILES_ROOT=local_path)
    Config.validate()
    assert os.path.isdir(local_path)



# SIGN-1a: optional browser address of the Support service.
@pytest.mark.parametrize("value", ["", "https://support.example.test", "https://support.example.test/",
                                   "https://support.example.test:8443"])
def test_support_public_url_accepts_empty_or_a_bare_https_origin(monkeypatch, value):
    Config = _fresh_config(monkeypatch, SECRET_KEY="a-real-random-secret-value", PLATFORM_SUPPORT_PUBLIC_URL=value)
    Config.validate()


@pytest.mark.parametrize("value", [
    "http://support.example.test", "support.example.test", "https://", "https://support.example.test/desk",
    "https://support.example.test/?a=1", "https://support.example.test/#x", "https://user:pw@support.example.test",
    "https://user@support.example.test", "javascript:alert(1)", "https://support.example.test:notaport",
])
def test_support_public_url_refuses_to_start_when_malformed(monkeypatch, value):
    Config = _fresh_config(monkeypatch, SECRET_KEY="a-real-random-secret-value", PLATFORM_SUPPORT_PUBLIC_URL=value)
    with pytest.raises(RuntimeError, match="PLATFORM_SUPPORT_PUBLIC_URL"):
        Config.validate()
