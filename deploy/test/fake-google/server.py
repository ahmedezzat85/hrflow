"""A small fake Google for the test stack (HRFLOW-TEST-STACK-ONLY). Never part of a production image.

It plays the three Google parts HRFlow's sign-in uses, for made-up people only:
  GET  /o/oauth2/v2/auth     sign-in page: pick a made-up test person, or type an email, then Continue or Cancel
  POST /token                code exchange (with PKCE) and refresh-token check
  GET  /oauth2/v1/certs      public keys as certificates (the format google-auth reads)
  GET  /oauth2/v3/certs      the same keys as JWKS
  POST /_test/mode           switch: mode=normal | refused | unavailable (token endpoint answers 400 or 503)
  GET  /_test/health         health check

Keys are made in memory at start. Codes live 60 seconds and work once. Nothing secret is logged.
"""
import base64
import datetime
import hashlib
import html
import json
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ISSUER = "https://accounts.google.com"
CLIENT_ID = os.environ["FAKE_GOOGLE_CLIENT_ID"]
CLIENT_SECRET = os.environ["FAKE_GOOGLE_CLIENT_SECRET"]
PORT = int(os.environ.get("FAKE_GOOGLE_PORT", "8000"))
CODE_SECONDS = 60
MODES = ("normal", "refused", "unavailable")

_lock = threading.Lock()
_state = {"mode": "normal"}
_codes: dict = {}          # sha256(code) -> sign-in details
_refresh_tokens: dict = {}  # sha256(refresh token) -> email


def _make_key():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fake-google-test-only")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=2)).sign(key, hashes.SHA256()))
    kid = secrets.token_hex(8)
    numbers = key.public_key().public_numbers()

    def b64(n: int) -> str:
        return base64.urlsafe_b64encode(n.to_bytes((n.bit_length() + 7) // 8, "big")).rstrip(b"=").decode()

    jwk = {"kty": "RSA", "alg": "RS256", "use": "sig", "kid": kid, "n": b64(numbers.n), "e": b64(numbers.e)}
    return key, kid, cert.public_bytes(serialization.Encoding.PEM).decode(), jwk


KEY, KID, CERT_PEM, JWK = _make_key()


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _id_token(email: str, name: str) -> str:
    now = int(time.time())
    claims = {
        "iss": ISSUER, "aud": CLIENT_ID, "azp": CLIENT_ID, "sub": _hash(email)[:21], "email": email,
        "email_verified": True, "name": name, "hd": email.rsplit("@", 1)[-1], "iat": now, "exp": now + 3600,
    }
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": KID})


# One button each on the sign-in page. people.sh adds the same people to HRFlow.
PEOPLE = (
    ("test.admin@example.test", "Test Admin", "Super-Admin: everything"),
    ("test.agent@example.test", "Test Agent", "Reads clients and Support tickets, nothing of HRFlow's own"),
    ("test.leaver@example.test", "Test Leaver", "Support tickets only; the access-removal test archives this person"),
)


def _person_button(email: str, name: str, about: str) -> str:
    return (f'<button type="submit" name="person" value="{html.escape(email)}">{html.escape(name)}</button>'
            f"<span>{html.escape(about)}</span>")


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Fake Google (test only)</title>
<style>
:root {{ color-scheme: light dark; font-family: system-ui, sans-serif; }}
body {{ max-width: 26rem; margin: 2rem auto; padding: 0 1rem; }}
button, input {{ font: inherit; padding: .5rem .75rem; }}
.people button {{ display: block; width: 100%; margin-top: .75rem; font-weight: 600; cursor: pointer; }}
.people span {{ display: block; font-size: .85rem; opacity: .75; margin-top: .25rem; }}
label {{ display: block; margin-bottom: .75rem; }}
label input {{ display: block; width: 100%; box-sizing: border-box; }}
</style></head>
<body><h1>Fake Google sign-in (test stack only)</h1>
<form class="people" method="post" action="/o/oauth2/v2/auth/decide">
{hidden}
<input type="hidden" name="decision" value="allow">
{people}
</form>
<h2>Someone else</h2>
<form method="post" action="/o/oauth2/v2/auth/decide">
{hidden}
<label>Email <input name="email" type="email" required autofocus></label>
<label>Name <input name="name" type="text"></label>
<button type="submit" name="decision" value="allow">Continue</button>
<button type="submit" name="decision" value="cancel" formnovalidate>Cancel</button>
</form></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "fake-google"
    sys_version = ""

    def log_message(self, fmt, *args):  # the path only: query strings carry codes and state
        print(f"{self.command} {urlparse(self.path).path} -> {args[1] if len(args) > 1 else ''}", flush=True)

    # --- helpers ---
    def _send(self, status: int, body, content_type="application/json", headers=None):
        data = body if isinstance(body, bytes) else (json.dumps(body) if content_type == "application/json"
                                                       else body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _form(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode() if length else ""
        return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}

    def _redirect(self, redirect_uri: str, params: dict):
        sep = "&" if urlparse(redirect_uri).query else "?"
        self._send(302, b"", "text/plain", {"Location": redirect_uri + sep + urlencode(params)})

    # --- routes ---
    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/_test/health":
            return self._send(200, {"ok": True, "mode": _state["mode"]})
        if url.path == "/oauth2/v1/certs":
            return self._send(200, {KID: CERT_PEM})
        if url.path == "/oauth2/v3/certs":
            return self._send(200, {"keys": [JWK]})
        if url.path == "/o/oauth2/v2/auth":
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if q.get("client_id") != CLIENT_ID or q.get("response_type") != "code" or not q.get("redirect_uri"):
                return self._send(400, "invalid_request", "text/plain")
            if q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
                return self._send(400, "PKCE S256 required", "text/plain")
            keep = ("redirect_uri", "state", "code_challenge")
            hidden = "\n".join(f'<input type="hidden" name="{k}" value="{html.escape(q.get(k, ""))}">' for k in keep)
            return self._send(200, PAGE.format(hidden=hidden, people="\n".join(_person_button(*p) for p in PEOPLE)), "text/html; charset=utf-8")
        return self._send(404, {"error": "not_found"})

    def do_POST(self):
        url = urlparse(self.path)
        form = self._form()
        if url.path == "/_test/mode":
            mode = form.get("mode", "")
            if mode not in MODES:
                return self._send(400, {"error": "mode must be one of " + ", ".join(MODES)})
            _state["mode"] = mode
            return self._send(200, {"mode": mode})
        if url.path == "/o/oauth2/v2/auth/decide":
            redirect_uri, state = form.get("redirect_uri", ""), form.get("state", "")
            if not redirect_uri:
                return self._send(400, "invalid_request", "text/plain")
            if form.get("decision") != "allow":
                return self._redirect(redirect_uri, {"error": "access_denied", "state": state})
            name = form.get("name", "").strip()
            email = form.get("email", "").strip().lower()
            if form.get("person"):
                chosen = next((p for p in PEOPLE if p[0] == form["person"]), None)
                if not chosen:
                    return self._send(400, "unknown test person", "text/plain")
                email, name = chosen[0], chosen[1]
            if "@" not in email:
                return self._send(400, "email required", "text/plain")
            code = secrets.token_urlsafe(24)
            with _lock:
                _codes[_hash(code)] = {"email": email, "name": name or email,
                                       "redirect_uri": redirect_uri, "challenge": form.get("code_challenge", ""),
                                       "expires": time.time() + CODE_SECONDS}
            return self._redirect(redirect_uri, {"code": code, "state": state})
        if url.path == "/token":
            return self._token(form)
        return self._send(404, {"error": "not_found"})

    def _token(self, form: dict):
        mode = _state["mode"]
        if mode == "unavailable":
            return self._send(503, {"error": "backend_error"})
        if form.get("client_id") != CLIENT_ID or form.get("client_secret") != CLIENT_SECRET:
            return self._send(401, {"error": "invalid_client"})
        if mode == "refused":
            return self._send(400, {"error": "invalid_grant"})
        grant = form.get("grant_type")
        if grant == "authorization_code":
            with _lock:
                saved = _codes.pop(_hash(form.get("code", "")), None)
            if (not saved or saved["expires"] < time.time() or saved["redirect_uri"] != form.get("redirect_uri")
                    or not secrets.compare_digest(saved["challenge"], _challenge(form.get("code_verifier", "")))):
                return self._send(400, {"error": "invalid_grant"})
            refresh = secrets.token_urlsafe(32)
            with _lock:
                _refresh_tokens[_hash(refresh)] = saved["email"]
            return self._send(200, {
                "access_token": secrets.token_urlsafe(24), "expires_in": 3599, "token_type": "Bearer",
                "scope": "openid email profile", "refresh_token": refresh,
                "id_token": _id_token(saved["email"], saved["name"]),
            })
        if grant == "refresh_token":
            if _hash(form.get("refresh_token", "")) not in _refresh_tokens:
                return self._send(400, {"error": "invalid_grant"})
            return self._send(200, {"access_token": secrets.token_urlsafe(24), "expires_in": 3599,
                                    "token_type": "Bearer", "scope": "openid email profile"})
        return self._send(400, {"error": "unsupported_grant_type"})


if __name__ == "__main__":
    print(f"fake Google (test only) listening on {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
