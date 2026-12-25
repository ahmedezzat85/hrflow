"""Who is acting and which request this is, for logs and audit rows. Set per request or job, read anywhere."""
import contextlib
import contextvars
import re
import uuid
from dataclasses import dataclass

_CORRELATION_ID = contextvars.ContextVar("correlation_id", default="")
_ACTOR = contextvars.ContextVar("actor", default=None)

_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


@dataclass(frozen=True)
class Actor:
    """`person_id` is the HRFlow user id when a person caused the action. `service` is set when another service
    called (MSG-2), so a call made for a person records both. `kind` is "person", "service" or "system"."""

    kind: str
    person_id: str | None = None
    service: str | None = None

    def __post_init__(self):
        if self.kind not in {"person", "service", "system"}:
            raise ValueError(f"unknown actor kind {self.kind!r}")
        if self.kind == "person" and not self.person_id:
            raise ValueError("a person actor needs person_id")
        if self.kind == "service" and not self.service:
            raise ValueError("a service actor needs service")


def new_correlation_id() -> str:
    return uuid.uuid4().hex


def accept_correlation_id(value: str | None) -> str:
    """Keeps a caller's id only if it is a plain token, so a header cannot inject text into logs."""
    return value if value and _VALID_ID.match(value) else new_correlation_id()


def set_correlation_id(value: str) -> contextvars.Token:
    return _CORRELATION_ID.set(value)


def reset_correlation_id(token: contextvars.Token) -> None:
    _CORRELATION_ID.reset(token)


def correlation_id() -> str:
    return _CORRELATION_ID.get()


@contextlib.contextmanager
def continuing(value: str | None):
    """Uses a received message's correlation id inside the block, so the receiver's logs and audit rows can be
    matched with the sender's. A malformed id is replaced, as for request headers."""
    token = _CORRELATION_ID.set(accept_correlation_id(value))
    try:
        yield
    finally:
        _CORRELATION_ID.reset(token)


def set_actor(actor: Actor | None) -> contextvars.Token:
    return _ACTOR.set(actor)


def reset_actor(token: contextvars.Token) -> None:
    _ACTOR.reset(token)


def current_actor() -> Actor | None:
    return _ACTOR.get()
