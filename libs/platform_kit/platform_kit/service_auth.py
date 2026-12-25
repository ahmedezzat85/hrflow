"""Service identities (MSG-2). Each service signs a short-lived token for each call; the receiver checks the
signature, that the token is meant for it, and that the calling service may use that endpoint.

Token: a JWT signed with the caller's Ed25519 key (EdDSA), with
  iss  calling service        aud  receiving service       kid (header)  which key signed it
  iat, exp  at most 5 minutes  jti  random id               act.sub  the person who caused the call, if any
Two keys per service can be trusted at once, so keys are replaced without downtime. Tokens for people
(sign-in) are separate and never accepted here.
"""
import argparse
import json
import os
import secrets
import time
from dataclasses import dataclass

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

MAX_LIFETIME = 300
LEEWAY = 30
TOKEN_TYPE = "service+jwt"


class ServiceAuthError(Exception):
    """The call is refused. `status` is 401 for a missing or invalid identity, 403 for an unlisted endpoint."""

    def __init__(self, reason: str, status: int = 401):
        super().__init__(reason)
        self.reason, self.status = reason, status


@dataclass(frozen=True)
class CallerIdentity:
    service: str
    person_id: str | None
    token_id: str


def _load_private(pem: bytes) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("service keys must be Ed25519")
    return key


def _load_public(pem: bytes) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("service keys must be Ed25519")
    return key


class ServiceSigner:
    def __init__(self, service: str, kid: str, private_key_pem: bytes):
        self.service, self.kid = service, kid
        self._key = _load_private(private_key_pem)

    def token(self, audience: str, person_id: str | None = None, lifetime: int = 120) -> str:
        if not 0 < lifetime <= MAX_LIFETIME:
            raise ValueError(f"lifetime must be 1 to {MAX_LIFETIME} seconds")
        now = int(time.time())
        claims = {"iss": self.service, "aud": audience, "iat": now, "exp": now + lifetime,
                  "jti": secrets.token_hex(12)}
        if person_id:
            claims["act"] = {"sub": str(person_id)}
        return jwt.encode(claims, self._key, algorithm="EdDSA", headers={"kid": self.kid, "typ": TOKEN_TYPE})

    def headers(self, audience: str, person_id: str | None = None) -> dict:
        return {"Authorization": f"Bearer {self.token(audience, person_id)}"}


class ServiceVerifier:
    """`trusted` maps key id to (service, public key PEM). `allowed` maps service to the (METHOD, route) pairs it may
    call, with routes written as declared, e.g. ("POST", "/internal/v1/messages")."""

    def __init__(self, audience: str, trusted: dict[str, tuple[str, bytes]], allowed: dict[str, set[tuple[str, str]]]):
        self.audience = audience
        self._keys = {kid: (service, _load_public(pem)) for kid, (service, pem) in trusted.items()}
        self.allowed = {service: {(m.upper(), p) for m, p in routes} for service, routes in allowed.items()}

    def verify(self, authorization: str | None, method: str, route: str) -> CallerIdentity:
        if not authorization or not authorization.startswith("Bearer "):
            raise ServiceAuthError("no service identity")
        token = authorization[len("Bearer "):].strip()
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise ServiceAuthError("malformed service identity")
        if header.get("typ") != TOKEN_TYPE or header.get("alg") != "EdDSA":
            raise ServiceAuthError("not a service identity")
        entry = self._keys.get(header.get("kid"))
        if entry is None:
            raise ServiceAuthError("unknown signing key")
        service, key = entry
        try:
            claims = jwt.decode(
                token, key, algorithms=["EdDSA"], audience=self.audience, issuer=service, leeway=LEEWAY,
                options={"require": ["iss", "aud", "iat", "exp", "jti"]},
            )
        except jwt.ExpiredSignatureError:
            raise ServiceAuthError("service identity expired")
        except jwt.InvalidAudienceError:
            raise ServiceAuthError("service identity is for another service")
        except jwt.InvalidIssuerError:
            raise ServiceAuthError("signing key belongs to another service")
        except jwt.PyJWTError:
            raise ServiceAuthError("invalid service identity")
        if claims["exp"] - claims["iat"] > MAX_LIFETIME:
            raise ServiceAuthError("service identity lives too long")
        if (method.upper(), route) not in self.allowed.get(service, set()):
            raise ServiceAuthError(f"{service} may not call {method.upper()} {route}", status=403)
        act = claims.get("act") or {}
        person = act.get("sub") if isinstance(act, dict) else None
        return CallerIdentity(service=service, person_id=str(person) if person else None, token_id=claims["jti"])


def load_trusted_keys(path: str) -> dict[str, tuple[str, bytes]]:
    """Reads a JSON list of {"kid", "service", "public_key_pem"} entries."""
    with open(path, encoding="utf-8") as fh:
        entries = json.load(fh)
    return {e["kid"]: (e["service"], e["public_key_pem"].encode()) for e in entries}


def generate(service: str, out_dir: str) -> str:
    """Writes <service>.key (private, mode 600) and <service>.pub.json (public entry for the other service)."""
    os.makedirs(out_dir, exist_ok=True)
    kid = f"{service}-{time.strftime('%Y%m%d')}-{secrets.token_hex(3)}"
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_path = os.path.join(out_dir, f"{service}.key")
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(private)
    with open(os.path.join(out_dir, f"{service}.kid"), "w", encoding="utf-8") as fh:
        fh.write(kid)
    with open(os.path.join(out_dir, f"{service}.pub.json"), "w", encoding="utf-8") as fh:
        json.dump([{"kid": kid, "service": service, "public_key_pem": public.decode()}], fh, indent=2)
    return kid


def main() -> None:  # pragma: no cover
    parser = argparse.ArgumentParser(description="Make a service signing key")
    parser.add_argument("service")
    parser.add_argument("out_dir")
    args = parser.parse_args()
    print(f"key id {generate(args.service, args.out_dir)}")


if __name__ == "__main__":  # pragma: no cover
    main()
