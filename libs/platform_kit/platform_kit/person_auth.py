"""Person tokens (SIGN-2b). HRFlow signs a short token for a signed-in person; the Support service checks it.

Token: a JWT signed with HRFlow's person key (Ed25519, EdDSA), with
  typ (header) person+jwt     kid (header)  which person key signed it
  iss  hrflow                 aud  the one service it is for, e.g. support
  sub  the person's public id (never HRFlow's numeric id)      name  display name
  permissions  only keys starting with "contracts." or "desk."  grant_id  the sign-in grant
  access_version  the person's access version                  iat, exp  1 hour      jti  random id
  hrflow_areas  the HRFlow areas the person may open, names only from HRFLOW_AREAS (SIGN-6b prep)
It holds no email, role name or HR permission.

Person keys are separate from service keys (service_auth): a service token is never accepted here, and a person
token is never accepted as a service identity. HRFlow publishes its public person keys as a JSON Web Key Set; two
can be valid at once, so keys are replaced without signing people out. The verifier caches them for 5 minutes and
asks again sooner when it meets an unknown key id, never more than once a minute. With no usable key, no token is
accepted.
"""
import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable, Iterable

import jwt
from jwt.algorithms import OKPAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

TOKEN_TYPE = "person+jwt"
ISSUER = "hrflow"
LIFETIME = 3600
LEEWAY = 30
APP_PREFIXES = ("contracts.", "desk.")
REFETCH_INTERVAL = 60
KEYS_MAX_AGE = 300  # matches the Cache-Control HRFlow sends with its key set
# The HRFlow areas the app shell may link to. Names only: never HRFlow permission keys.
HRFLOW_AREAS = frozenset({"finance", "payroll", "hr", "system"})
MAX_AREAS = 16
REQUIRED = ["iss", "aud", "sub", "iat", "exp", "jti", "name", "permissions", "grant_id", "access_version"]


class PersonAuthError(Exception):
    """The token is refused. `reason` is safe to log: it never contains the token."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Person:
    public_id: str
    name: str
    permissions: frozenset[str]
    grant_id: str
    access_version: int
    expires_at: int
    token_id: str
    hrflow_areas: frozenset[str] = frozenset()


def app_permissions(keys: Iterable[str]) -> list[str]:
    """Only the permissions of the Contracts and Support Desk apps, sorted."""
    return sorted({k for k in keys if isinstance(k, str) and k.startswith(APP_PREFIXES)})


def known_areas(names: Iterable[str]) -> list[str]:
    """Only the known HRFlow area names, sorted."""
    return sorted({n for n in names if isinstance(n, str) and n in HRFLOW_AREAS})


_log = logging.getLogger("platform_kit.person_auth")
_unknown_areas_logged: set[str] = set()
_unknown_lock = threading.Lock()


def _read_areas(value) -> frozenset[str]:
    """The `hrflow_areas` claim: a list of names. Unknown names are dropped and logged once each (a newer HRFlow
    may know more areas); anything that is not a short list of strings, null included, refuses the token. Only a
    token without the claim (made before it existed) means no areas."""
    if not isinstance(value, list) or len(value) > MAX_AREAS or not all(isinstance(n, str) for n in value):
        raise PersonAuthError("invalid person token")
    unknown = {n for n in value if n not in HRFLOW_AREAS}
    if unknown:
        with _unknown_lock:
            new = unknown - _unknown_areas_logged
            _unknown_areas_logged.update(new)
        for name in sorted(new):
            safe = name[:40] if name.isascii() and name.isprintable() else "(not plain text)"
            _log.warning("person token names an unknown HRFlow area %r; it is ignored", safe,
                         extra={"event": "unknown_hrflow_area"})
    return frozenset(known_areas(value))


def _load_private(pem: bytes) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("person keys must be Ed25519")
    return key


def _load_public(pem: bytes) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("person keys must be Ed25519")
    return key


def public_jwk(kid: str, public_key: Ed25519PublicKey | bytes) -> dict:
    """One public key as a JSON Web Key."""
    if isinstance(public_key, (bytes, str)):
        public_key = _load_public(public_key.encode() if isinstance(public_key, str) else public_key)
    jwk = json.loads(OKPAlgorithm.to_jwk(public_key))
    return {"kty": "OKP", "crv": "Ed25519", "x": jwk["x"], "kid": kid, "alg": "EdDSA", "use": "sig"}


class PersonSigner:
    def __init__(self, kid: str, private_key_pem: bytes, issuer: str = ISSUER):
        if not kid:
            raise ValueError("a person signing key needs a key id")
        self.kid, self.issuer = kid, issuer
        self._key = _load_private(private_key_pem)

    def public_jwk(self) -> dict:
        return public_jwk(self.kid, self._key.public_key())

    def token(self, *, audience: str, public_id: str, name: str, permissions: Iterable[str], grant_id: str,
              access_version: int, hrflow_areas: Iterable[str] = (), lifetime: int = LIFETIME) -> str:
        if not 0 < lifetime <= LIFETIME:
            raise ValueError(f"lifetime must be 1 to {LIFETIME} seconds")
        if not audience or not public_id or not grant_id:
            raise ValueError("audience, public_id and grant_id are required")
        areas = list(hrflow_areas)
        if known_areas(areas) != sorted(set(areas)):
            raise ValueError("hrflow_areas holds a name that is not an HRFlow area")
        now = int(time.time())
        claims = {"iss": self.issuer, "aud": audience, "sub": str(public_id), "iat": now, "exp": now + lifetime,
                  "jti": secrets.token_hex(12), "name": name or "", "permissions": app_permissions(permissions),
                  "grant_id": str(grant_id), "access_version": int(access_version),
                  "hrflow_areas": known_areas(areas)}
        return jwt.encode(claims, self._key, algorithm="EdDSA", headers={"kid": self.kid, "typ": TOKEN_TYPE})


def key_set(signer: PersonSigner, also_published: Iterable[dict] = ()) -> dict:
    """The JSON Web Key Set HRFlow publishes: the current key first, then keys still valid during a change.
    `also_published` holds {"kid", "public_key_pem"} entries."""
    keys = [signer.public_jwk()]
    for entry in also_published:
        if entry["kid"] != signer.kid:
            keys.append(public_jwk(entry["kid"], entry["public_key_pem"].encode()))
    return {"keys": keys}


def load_public_keys(path: str) -> list[dict]:
    """Reads a JSON list of {"kid", "public_key_pem"} entries (public keys only) and checks each one."""
    with open(path, encoding="utf-8") as fh:
        entries = json.load(fh)
    for e in entries:
        _load_public(e["public_key_pem"].encode())
    return [{"kid": e["kid"], "public_key_pem": e["public_key_pem"]} for e in entries]


def _keys_from_set(key_set_doc: dict) -> dict[str, Ed25519PublicKey]:
    out = {}
    for jwk in (key_set_doc or {}).get("keys", []):
        if not isinstance(jwk, dict) or jwk.get("kty") != "OKP" or jwk.get("crv") != "Ed25519":
            continue
        if jwk.get("alg", "EdDSA") != "EdDSA" or jwk.get("use", "sig") != "sig" or not jwk.get("kid"):
            continue
        try:
            key = OKPAlgorithm.from_jwk(json.dumps({"kty": "OKP", "crv": "Ed25519", "x": jwk["x"]}))
        except Exception:
            continue
        if isinstance(key, Ed25519PublicKey):
            out[jwk["kid"]] = key
    return out


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class PersonVerifier:
    """Checks person tokens meant for `audience`. `fetch_keys()` returns HRFlow's key set (a dict) and may raise.
    It is called at the first token, when the keys are older than `max_age` seconds, and for an unknown key id,
    but never more than once every `refetch_interval` seconds. A key HRFlow no longer publishes is dropped at the
    next successful fetch; a failed fetch keeps the keys already known."""

    def __init__(self, audience: str, fetch_keys: Callable[[], dict], issuer: str = ISSUER,
                 refetch_interval: float = REFETCH_INTERVAL, max_age: float = KEYS_MAX_AGE,
                 clock: Callable[[], float] = time.monotonic):
        self.audience, self.issuer = audience, issuer
        self._fetch, self._interval, self._max_age, self._clock = fetch_keys, refetch_interval, max_age, clock
        self._keys: dict[str, Ed25519PublicKey] = {}
        self._tried_at: float | None = None
        self._loaded_at: float | None = None
        self._lock = threading.Lock()

    def _key(self, kid: str) -> Ed25519PublicKey | None:
        with self._lock:
            now = self._clock()
            key = self._keys.get(kid)
            fresh = self._loaded_at is not None and now - self._loaded_at < self._max_age
            if key is not None and fresh:
                return key
            if self._tried_at is not None and now - self._tried_at < self._interval:
                return key
            self._tried_at = now
            try:
                self._keys = _keys_from_set(self._fetch())
                self._loaded_at = now
            except Exception:
                pass  # keep the keys already known; the next try waits for the interval
            return self._keys.get(kid)

    def verify(self, token: str | None) -> Person:
        if not token:
            raise PersonAuthError("no person token")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise PersonAuthError("malformed person token")
        if header.get("typ") != TOKEN_TYPE or header.get("alg") != "EdDSA":
            raise PersonAuthError("not a person token")
        kid = header.get("kid")
        key = self._key(kid) if isinstance(kid, str) and kid else None
        if key is None:
            raise PersonAuthError("unknown signing key")
        try:
            claims = jwt.decode(token, key, algorithms=["EdDSA"], audience=self.audience, issuer=self.issuer,
                                leeway=LEEWAY, options={"require": REQUIRED, "strict_aud": True})
        except jwt.ExpiredSignatureError:
            raise PersonAuthError("person token expired")
        except jwt.InvalidAudienceError:
            raise PersonAuthError("person token is for another service")
        except jwt.InvalidIssuerError:
            raise PersonAuthError("person token from another issuer")
        except jwt.PyJWTError:
            raise PersonAuthError("invalid person token")
        if not all(_is_int(claims[c]) for c in ("iat", "exp", "access_version")):
            raise PersonAuthError("invalid person token")
        if not all(isinstance(claims[c], str) and claims[c] for c in ("sub", "grant_id", "jti")) \
                or not isinstance(claims["name"], str):
            raise PersonAuthError("invalid person token")
        if claims["exp"] - claims["iat"] > LIFETIME:
            raise PersonAuthError("person token lives too long")
        perms = claims["permissions"]
        if not isinstance(perms, list) or not all(isinstance(p, str) for p in perms):
            raise PersonAuthError("invalid person token")
        if app_permissions(perms) != sorted(set(perms)):
            raise PersonAuthError("person token carries permissions of another app")
        areas = _read_areas(claims.get("hrflow_areas", []))
        version = claims["access_version"]
        return Person(public_id=str(claims["sub"]), name=str(claims["name"]), permissions=frozenset(perms),
                      grant_id=str(claims["grant_id"]), access_version=version, expires_at=int(claims["exp"]),
                      token_id=str(claims["jti"]), hrflow_areas=areas)


def http_key_source(url: str, headers: Callable[[], dict] = dict, timeout: float = 5.0) -> Callable[[], dict]:
    """A `fetch_keys` that reads HRFlow's key set from `url` (its /internal/v1/sign-in/keys), sending the headers
    `headers()` returns, e.g. the caller's service identity."""
    import httpx

    def fetch() -> dict:
        r = httpx.get(url, headers=headers(), timeout=timeout)
        r.raise_for_status()
        return r.json()

    return fetch


def generate(out_dir: str, name: str = "hrflow-person") -> str:
    """Writes <name>.key (private, mode 600), <name>.kid and <name>.pub.json ({"kid", "public_key_pem"} list)."""
    import os

    os.makedirs(out_dir, exist_ok=True)
    kid = f"{name}-{time.strftime('%Y%m%d')}-{secrets.token_hex(3)}"
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    fd = os.open(os.path.join(out_dir, f"{name}.key"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(private)
    with open(os.path.join(out_dir, f"{name}.kid"), "w", encoding="utf-8") as fh:
        fh.write(kid)
    with open(os.path.join(out_dir, f"{name}.pub.json"), "w", encoding="utf-8") as fh:
        json.dump([{"kid": kid, "public_key_pem": public.decode()}], fh, indent=2)
    return kid


def main() -> None:  # pragma: no cover
    import argparse

    parser = argparse.ArgumentParser(description="Make HRFlow's person signing key")
    parser.add_argument("out_dir")
    args = parser.parse_args()
    print(f"key id {generate(args.out_dir)}")


if __name__ == "__main__":  # pragma: no cover
    main()
