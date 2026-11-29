"""
be/tests/test_audit_low_findings.py
Low findings of the 2026-11 audit: Workspace domain enforced on sign-in (L-1), cross-site writes refused (L-2),
no wildcard CORS by default (L-3). Session tokens without a session row (L-4) are covered in test_oauth_sessions.py.
"""
import pytest
from fastapi import HTTPException

import auth
from config import Config


# ---- L-1 -------------------------------------------------------------------------------------------------------

@pytest.fixture
def workspace(monkeypatch):
    monkeypatch.setattr(Config, "ALLOWED_WORKSPACE_DOMAIN", "hrflow.example.com")


def test_a_workspace_account_signs_in(workspace):
    auth.check_workspace_domain({"email": "a@hrflow.example.com", "hd": "hrflow.example.com"})
    auth.check_workspace_domain({"email": "A@HRFLOW.example.com"})  # no hd claim: the email domain decides


@pytest.mark.parametrize("payload", [
    {"email": "a@gmail.com"},                                       # personal account
    {"email": "a@hrflow.example.com", "hd": "other.example.com"},   # another Workspace
    {"email": "a@evil.example.com", "hd": ""},
])
def test_an_account_outside_the_workspace_is_refused(workspace, payload):
    with pytest.raises(HTTPException) as exc:
        auth.check_workspace_domain(payload)
    assert exc.value.status_code == 403


def test_no_domain_configured_allows_any_verified_account(monkeypatch):
    monkeypatch.setattr(Config, "ALLOWED_WORKSPACE_DOMAIN", "")
    auth.check_workspace_domain({"email": "a@gmail.com"})


# ---- L-2 -------------------------------------------------------------------------------------------------------

@pytest.fixture
def strict_origins(monkeypatch):
    monkeypatch.setattr(Config, "ALLOWED_ORIGINS", "https://app.hrflow.example.com")


def _post_category(client, cookies, **headers):
    return client.post("/api/finance/categories", json={"name": f"Origin test {len(headers)}{list(headers.values())}"[:60],
                                                        "kind": "cost"},
                       cookies=cookies, headers=headers)


def test_a_cross_site_write_with_the_session_cookie_is_refused(app_client, admin_cookies, strict_origins):
    res = _post_category(app_client, admin_cookies, Origin="https://evil.example.com")
    assert res.status_code == 403 and res.json()["detail"] == "Cross-site request refused."


def test_same_site_allowed_origin_and_no_origin_writes_pass(app_client, admin_cookies, strict_origins):
    assert _post_category(app_client, admin_cookies, Origin="https://app.hrflow.example.com").status_code != 403
    assert _post_category(app_client, admin_cookies, Origin="http://testserver").status_code != 403  # this site
    assert _post_category(app_client, admin_cookies).status_code != 403                               # no Origin


def test_reads_are_never_blocked_by_the_origin_check(app_client, admin_cookies, strict_origins):
    res = app_client.get("/api/finance/categories", cookies=admin_cookies, headers={"Origin": "https://evil.example.com"})
    assert res.status_code == 200


# ---- L-3 -------------------------------------------------------------------------------------------------------

def test_the_cors_default_is_local_development_only():
    """Checked in a fresh interpreter: reloading config here would leave other tests holding a stale Config."""
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if k != "ALLOWED_ORIGINS"}
    env["ENVIRONMENT"] = "production"  # production skips the developer .env file, so only the code default applies
    out = subprocess.run([sys.executable, "-c", "from config import Config; print(Config.ALLOWED_ORIGINS)"],
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), env=env,
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "http://localhost:5173,http://localhost:8080"
