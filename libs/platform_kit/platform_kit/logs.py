"""Structured logs with a correlation id, and a filter that removes tokens and personal details.

The filter is the last line of defence, not permission to log such data: code must not pass ticket text, connection
details, file contents or tokens to a logger in the first place (AGENTS.md).
"""
import json
import logging
import re
import time
import traceback

from platform_kit import context

REDACTED = "[redacted]"

# (pattern, replacement). Order matters: database URLs and key=value pairs before the generic patterns.
_RULES = [
    # Database and other URLs with a password: keep the scheme and user, hide the password
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://[^:/\s@]+:)[^@\s]+@"), r"\1" + REDACTED + "@"),
    # Authorization headers and bearer tokens
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 " + REDACTED),
    # The whole query string of a web address: sign-in codes and tokens travel there
    (re.compile(r"\?[^\s?#=&]+=[^\s#]*"), "?" + REDACTED),
    # key=value or "key": "value" for secret-looking names, also inside longer names such as access_token.
    # Plain "code" and "...key" names stay readable (status_code, error code, entity_key); sign-in codes and secret
    # keys do not.
    (
        re.compile(
            r"(?i)([\"']?\b(?:"
            r"(?:[a-z0-9]+[_-])*(?:password|passwd|pwd|secret|token|authorization|cookie|session|otp|signature)"
            r"(?:[_-][a-z0-9]+)*"
            r"|(?:[a-z0-9]+[_-])?(?:api|secret|private|signing|access|session|encryption)[_-]?key"
            r"|(?:[a-z0-9]+[_-])*code[_-]?(?:verifier|challenge)(?:[_-][a-z0-9]+)*"
            r"|(?:auth|authorization|sign[_-]?in|login|verification|one[_-]time|otp|magic|reset)[_-]code"
            r"|(?<![A-Za-z] )code"
            r")\b[\"']?\s*[:=]\s*)"
            r"(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"
        ),
        r"\1" + REDACTED,
    ),
    # JSON Web Tokens and similar three-part signed tokens
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"), REDACTED),
    # Email addresses
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), REDACTED),
    # Phone numbers: start with +, 00 or 0 and have 9 to 15 digits (dates and plain ids do not match)
    (re.compile(r"(?<![\w.:/-])(?:\+|00|0)\d(?:[\s.-]?\d){7,13}(?![\w])"), REDACTED),
]


HIDDEN_MESSAGE = "[message hidden]"


def describe_exception(exc: BaseException, _depth: int = 0) -> str:
    """The traceback of an error with each error's type and place, but not its message: messages often hold
    names, ticket text or values, which no filter can recognise reliably."""
    parts = []
    if _depth < 5:
        if exc.__cause__ is not None:
            parts += [describe_exception(exc.__cause__, _depth + 1),
                      "\nThe above exception was the direct cause of the following exception:\n\n"]
        elif exc.__context__ is not None and not exc.__suppress_context__:
            parts += [describe_exception(exc.__context__, _depth + 1),
                      "\nDuring handling of the above exception, another exception occurred:\n\n"]
    kind = type(exc)
    name = kind.__qualname__ if kind.__module__ in ("builtins", "__main__") else f"{kind.__module__}.{kind.__qualname__}"
    frames = [f'  File "{f.filename}", line {f.lineno}, in {f.name}\n' for f in traceback.extract_tb(exc.__traceback__)]
    parts += ["Traceback (most recent call last):\n", *frames,
              f"{name}: {HIDDEN_MESSAGE}\n"]
    return "".join(parts)


def redact(text: str) -> str:
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text


class RedactingFilter(logging.Filter):
    """Formats the message once, removes secrets and personal details, and stores the result."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # a broken format string must not hide the event
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        if record.exc_info and record.exc_info[1] is not None:
            record.exc_text = describe_exception(record.exc_info[1]).rstrip("\n")
            record.exc_info = None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str):
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        actor = context.current_actor()
        entry = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": context.correlation_id() or None,
        }
        if actor is not None:
            entry["actor"] = {"kind": actor.kind, "person_id": actor.person_id, "service": actor.service}
        for key in ("event", "method", "path", "status", "duration_ms"):
            if hasattr(record, key):
                value = getattr(record, key)
                entry[key] = redact(value) if isinstance(value, str) else value
        if record.exc_text:
            entry["error"] = record.exc_text
        return json.dumps(entry, ensure_ascii=False)


def make_handler(service: str, stream=None) -> logging.Handler:
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter())
    handler.setFormatter(JsonFormatter(service))
    return handler


# Servers that set up their own loggers, which would otherwise write past the redacting handler.
SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.asgi")
# Their access logs print the full address, query string included. CorrelationMiddleware logs requests instead.
SERVER_ACCESS_LOGGERS = ("uvicorn.access",)

# Set on an error that CorrelationMiddleware has already logged with its tracking id, so the server's own report of
# the same error, written after the id is cleared, is dropped.
_LOGGED = "_platform_kit_logged"


def mark_logged(exc: BaseException) -> None:
    try:
        setattr(exc, _LOGGED, True)
    except AttributeError:  # some built-in errors take no attributes; the server then logs it a second time
        pass


class _SkipLoggedErrors(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if record.exc_info else None
        return not (exc is not None and getattr(exc, _LOGGED, False))


def configure_logging(service: str, level: str = "INFO", stream=None) -> logging.Handler:
    """Sends every log record through one redacting JSON handler on the root logger, including the server's own
    loggers, and turns the server's access log off."""
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, "_platform_kit", False):
            root.removeHandler(existing)
    handler = make_handler(service, stream)
    handler._platform_kit = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)
    for name in SERVER_LOGGERS:
        server_log = logging.getLogger(name)
        for existing in list(server_log.handlers):
            server_log.removeHandler(existing)
        server_log.propagate = True
        for existing in list(server_log.filters):
            if isinstance(existing, _SkipLoggedErrors):
                server_log.removeFilter(existing)
        server_log.addFilter(_SkipLoggedErrors())
    for name in SERVER_ACCESS_LOGGERS:
        access = logging.getLogger(name)
        for existing in list(access.handlers):
            access.removeHandler(existing)
        access.propagate = False
        access.disabled = True
    return handler
