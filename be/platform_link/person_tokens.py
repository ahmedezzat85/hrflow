"""Person tokens for the Support service (SIGN-2b). Imported only when the link is on.

HRFlow signs a 1-hour token for a person with its person key, which is separate from its service key. The token
names the person by `users.public_id` and carries only their Contracts and Support Desk permissions, plus the names
of the HRFlow areas they may open (core.permissions.hrflow_areas), never HRFlow permission keys. The public
keys are published at GET /internal/v1/sign-in/keys (see link.build_router).
"""
from platform_kit.person_auth import PersonSigner, app_permissions, key_set, load_public_keys

from config import Config
from core.permissions import get_user_permissions, hrflow_areas
from models_db import UserDB

AUDIENCES = {"support"}


def make_person_signer() -> PersonSigner:
    """Fails (and HRFlow does not start) without a usable Ed25519 key and key id."""
    if not Config.PLATFORM_PERSON_SIGNING_KEY_FILE or not Config.PLATFORM_PERSON_SIGNING_KEY_ID:
        raise RuntimeError("PLATFORM_PERSON_SIGNING_KEY_FILE and PLATFORM_PERSON_SIGNING_KEY_ID are required")
    with open(Config.PLATFORM_PERSON_SIGNING_KEY_FILE, "rb") as f:
        return PersonSigner(Config.PLATFORM_PERSON_SIGNING_KEY_ID, f.read())


def published_keys(signer: PersonSigner) -> dict:
    """The current public key, plus older ones listed in PLATFORM_PERSON_PREVIOUS_KEYS_FILE during a key change."""
    previous = load_public_keys(Config.PLATFORM_PERSON_PREVIOUS_KEYS_FILE) if Config.PLATFORM_PERSON_PREVIOUS_KEYS_FILE else []
    return key_set(signer, previous)


def person_token(db, signer: PersonSigner, user: UserDB, *, grant_id: str, audience: str = "support") -> str:
    """A token for `user`, read from the database now. Refused for an archived user or an unknown service."""
    if audience not in AUDIENCES:
        raise ValueError(f"unknown audience {audience!r}")
    if user.archived_at is not None:
        raise PermissionError("archived users get no person token")
    held = get_user_permissions(user.id, db)
    return signer.token(audience=audience, public_id=user.public_id, name=user.name or "",
                        permissions=app_permissions(held), hrflow_areas=hrflow_areas(held),
                        grant_id=grant_id, access_version=user.access_version or 0)
