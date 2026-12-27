"""Makes the test stack's service keys in the `keys` volume, once. Test only: never used for production.

/keys/hrflow/hrflow.key      HRFlow's private key   (owner uid 10001, mode 600)
/keys/support/support.key    Support's private key  (owner uid 10002, mode 600)
/keys/trusted-by-hrflow.json   public key HRFlow trusts (Support's)
/keys/trusted-by-support.json  public key Support trusts (HRFlow's)
/keys/hrflow/hrflow-person.key HRFlow's person-token key (SIGN-2b), separate from its service key; Support reads
                               the public half from HRFlow's /internal/v1/sign-in/keys
/keys/support/support-session.key  Support's session key (SIGN-3a): random bytes that encrypt renewal credentials
Each key is made only if missing. Key contents are never printed.
"""
import base64
import json
import os
import secrets
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/keys"
SERVICES = {"hrflow": (10001, "support"), "support": (10002, "hrflow")}  # service: (uid, who trusts it)



def private_key(service: str, uid: int, name: str) -> Ed25519PrivateKey:
    key = Ed25519PrivateKey.generate()
    folder = os.path.join(ROOT, service)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, f"{name}.key")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    os.chown(folder, uid, uid)
    os.chown(path, uid, uid)
    return key


if os.path.exists(os.path.join(ROOT, "trusted-by-support.json")):
    print("test service keys already exist")
else:
    for service, (uid, truster) in SERVICES.items():
        key = private_key(service, uid, service)
        public = key.public_key().public_bytes(serialization.Encoding.PEM,
                                               serialization.PublicFormat.SubjectPublicKeyInfo)
        with open(os.path.join(ROOT, f"trusted-by-{truster}.json"), "w", encoding="utf-8") as fh:
            json.dump([{"kid": f"{service}-test-1", "service": service, "public_key_pem": public.decode()}], fh)
    print("made test service keys for hrflow and support")
if os.path.exists(os.path.join(ROOT, "hrflow", "hrflow-person.key")):
    print("test person key already exists")
else:
    private_key("hrflow", SERVICES["hrflow"][0], "hrflow-person")
    print("made the test person key for hrflow")
if os.path.exists(os.path.join(ROOT, "support", "support-session.key")):
    print("test session key already exists")
else:
    path = os.path.join(ROOT, "support", "support-session.key")
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(base64.urlsafe_b64encode(secrets.token_bytes(32)))
    os.chown(path, SERVICES["support"][0], SERVICES["support"][0])
    print("made the test session key for support")
