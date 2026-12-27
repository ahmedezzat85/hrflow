"""Makes a throwaway HTTPS certificate for the test front door at every start (HRFLOW-TEST-STACK-ONLY).

/certs/cert.pem  certificate for hrflow.demo.localhost and support.demo.localhost (public, readable)
/certs/key.pem   its private key, readable only by the front door (uid 101, mode 600); never printed
The certificate is self-signed, lives 7 days and is never committed.
"""
import datetime
import os
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/certs"
NAMES = ["hrflow.demo.localhost", "support.demo.localhost"]
FRONT_DOOR_UID = 101  # the nginx user of the front door image

key = ec.generate_private_key(ec.SECP256R1())
subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "HRFlow test stack (throwaway)")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (
    x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
    .serial_number(x509.random_serial_number())
    .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=7))
    .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in NAMES]), critical=False)
    .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    .sign(key, hashes.SHA256())
)

os.makedirs(ROOT, exist_ok=True)
key_path = os.path.join(ROOT, "key.pem")
if os.path.exists(key_path):
    os.remove(key_path)
fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "wb") as fh:
    fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                               serialization.NoEncryption()))
os.chown(key_path, FRONT_DOOR_UID, FRONT_DOOR_UID)
with open(os.path.join(ROOT, "cert.pem"), "wb") as fh:
    fh.write(cert.public_bytes(serialization.Encoding.PEM))
os.chmod(os.path.join(ROOT, "cert.pem"), 0o644)
print("made a throwaway certificate for " + ", ".join(NAMES))
