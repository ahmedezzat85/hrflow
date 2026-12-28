"""Test-only start for HRFlow on the test stack (HRFLOW-TEST-STACK-ONLY). Never part of a production image.

Migrates and starts one uvicorn worker (production does these as two steps), but first points HRFlow's Google
calls at the fake Google of deploy/test/fake-google. Production code has no setting for this: the addresses are
replaced here, in this process only, by changing the module values HRFlow reads at call time.

  FAKE_GOOGLE_BROWSER_URL   address the browser opens for the sign-in page (for example http://127.0.0.1:58082)
  FAKE_GOOGLE_INTERNAL_URL  address HRFlow calls for the token and key endpoints (for example http://fake-google:8000)
"""
import os
import subprocess
import sys

APP_DIR = "/app"


def point_at_fake_google() -> None:
    browser = os.environ["FAKE_GOOGLE_BROWSER_URL"].rstrip("/")
    internal = os.environ["FAKE_GOOGLE_INTERNAL_URL"].rstrip("/")

    import google_oauth
    from google.auth import exceptions
    from google.oauth2 import id_token

    google_oauth.AUTH_ENDPOINT = f"{browser}/o/oauth2/v2/auth"
    google_oauth.TOKEN_ENDPOINT = f"{internal}/token"

    certs_url = f"{internal}/oauth2/v1/certs"
    issuers = id_token._GOOGLE_ISSUERS
    verify_token = id_token.verify_token

    def verify_oauth2_token(token, request, audience=None, clock_skew_in_seconds=0):
        # Same checks as google-auth's own function; only the key address differs.
        info = verify_token(token, request, audience=audience, certs_url=certs_url,
                            clock_skew_in_seconds=clock_skew_in_seconds)
        if info["iss"] not in issuers:
            raise exceptions.GoogleAuthError("Wrong issuer")
        return info

    id_token.verify_oauth2_token = verify_oauth2_token
    print("[test-start] Google sign-in points at the fake Google (test stack only)", flush=True)


def main() -> None:
    os.chdir(APP_DIR)
    sys.path.insert(0, APP_DIR)
    print("[test-start] Applying database migrations...", flush=True)
    subprocess.run(["alembic", "upgrade", "head"], check=True)
    point_at_fake_google()
    import uvicorn
    print("[test-start] Starting HRFlow API...", flush=True)
    # No access log: its request lines would carry the sign-in codes and state of the Google callback.
    uvicorn.run("main:app", host="0.0.0.0", port=8000, proxy_headers=True, forwarded_allow_ips="*",
                server_header=False, workers=1, access_log=False)


if __name__ == "__main__":
    main()
