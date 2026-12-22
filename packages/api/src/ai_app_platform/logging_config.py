"""JSON logging (specs/20-api-scaffold.md#logging). Platform module: imports nothing from the domain.

Every log line is one JSON object on standard output, with the timestamp (UTC, ISO 8601), level,
logger, message, correlation ID and request ID, plus every field passed through `extra` except those
that name a credential or personal information, at any depth. A field passed through `extra` never
replaces one of the standard values. Exceptions are logged by type and stack frames, without their
messages.
"""

import json
import logging
import re
import sys
import traceback
from collections.abc import Mapping
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, cast

# Set by the correlation middleware for the request being handled; None outside a request.
correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Fields that are never logged, at any depth of `extra`. Names are compared as lower-case words joined
# by underscores, so `Set-Cookie`, `setCookie` and `set_cookie` are one name.
DENIED_FIELDS = frozenset(
    (
        *("authorization", "cookie", "token", "password", "email", "name", "oid", "subject"),
        *("secret", "api_key", "private_key", "client_assertion", "code_verifier"),
        *("connection_string", "database_url", "dsn"),
        *("display_name", "actor_name", "given_name", "family_name", "preferred_username", "upn"),
    )
)

# Nor is a name that ends in one of these words, such as `access_token` or `client_secret`. A name that
# only starts with one, such as `secret_arn`, is an identifier, and a count such as `prompt_tokens` is not
# a token.
DENIED_ENDINGS = (
    *("_authorization", "_cookie", "_token", "_password", "_secret", "_api_key", "_private_key"),
    *("_email", "_oid", "_subject"),
)

# How deep a value in `extra` is written. Deeper values, and so any that contain themselves, are left out.
MAX_DEPTH = 6

# Attributes every LogRecord has; anything else on a record came from `extra`. uvicorn's
# `color_message` repeats the message with terminal colour codes.
_RECORD_ATTRIBUTES = frozenset(vars(logging.LogRecord("", 0, "", 0, "", None, None))) | {
    "message",
    "asctime",
    "color_message",
}


class JsonFormatter(logging.Formatter):
    """Formats each record as one JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id_var.get(),
            "request_id": request_id_var.get(),
        }
        for key, value in vars(record).items():
            # A standard value is never replaced. An ID that is None, outside a request, may be given.
            if key not in _RECORD_ATTRIBUTES and not is_denied(key) and entry.get(key) is None:
                entry[key] = without_denied_fields(value)
        if record.exc_info and record.exc_info[1] is not None:
            entry["exception"] = describe_exception(record.exc_info[1])
        return json.dumps(entry, default=str)


def is_denied(name: str) -> bool:
    """Whether a field of this name is never logged."""
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|[^A-Za-z0-9]+", "_", name).strip("_").lower()
    return words in DENIED_FIELDS or words.endswith(DENIED_ENDINGS)


def without_denied_fields(value: Any, depth: int = 1) -> Any:
    """The value with every denied field inside it left out, however deep.

    Mappings, lists and tuples are looked into, so headers are covered both as a mapping and as ASGI's
    list of name and value pairs. Any other object is written as its text, unexamined.
    """
    if not isinstance(value, Mapping | list | tuple):
        return value
    if depth > MAX_DEPTH:
        return "(too deep to log)"
    if isinstance(value, Mapping):
        fields = {_text(key): item for key, item in cast(Mapping[Any, Any], value).items()}
        return {key: without_denied_fields(item, depth + 1) for key, item in fields.items() if not is_denied(key)}
    items = cast(list[Any] | tuple[Any, ...], value)
    return [without_denied_fields(item, depth + 1) for item in items if not _is_denied_pair(item)]


def _is_denied_pair(item: Any) -> bool:
    """Whether an item of a list is a (name, value) pair with a denied name, as in ASGI's headers."""
    if not isinstance(item, tuple) or not item:
        return False
    name, *rest = cast(tuple[Any, ...], item)
    return len(rest) == 1 and isinstance(name, str | bytes) and is_denied(_text(name))


def _text(name: Any) -> str:
    return name.decode("latin-1") if isinstance(name, bytes) else str(name)


def describe_exception(exc: BaseException) -> list[dict[str, str]]:
    """Each exception in the chain by type and stack frames, without its message.

    Messages are left out because they can hold personal information: a database error, for example,
    repeats the values of the row it refused. The frames show the code, never the values.
    """
    chain: list[dict[str, str]] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(
            {
                "type": f"{type(current).__module__}.{type(current).__qualname__}",
                "traceback": "".join(traceback.format_tb(current.__traceback__)),
            }
        )
        current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
    return chain


def configure_logging(level: str) -> None:
    """Send every logger, uvicorn's included, through the JSON formatter on standard output.

    uvicorn's access log is turned off: it logs full paths, which can hold identifiers. The request
    logging middleware logs each request with its path template instead. HTTP client libraries log
    only warnings and errors.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    # HTTP clients log every URL they call, which can hold identifiers or codes.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
