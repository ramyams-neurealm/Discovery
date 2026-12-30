"""Loop engineering for the discovery graph: retry a stage after a temporary error.

A stage is run again only when the failure is clearly temporary (network
drop, timeout, rate limit, AI service outage, database connection lost).
Anything else (bad data, a bug, a wrong password, no AI credit left) fails
at once, exactly as before.

The loop is bounded: ``1 + discovery_stage_max_retries`` attempts in total
(default 3), waiting ``discovery_stage_retry_delay_seconds`` x attempt
between them (default 5s, then 10s). Running a stage again is safe because
every save in the repositories is an upsert.
"""

from __future__ import annotations

from typing import Any

DEFAULT_MAX_RETRIES = 2
DEFAULT_DELAY_SECONDS = 5

# Library errors that mean "try again later", matched by class name so no
# optional library has to be imported here.
_TEMPORARY_ERROR_NAMES = {
    # OpenAI SDK
    "APIConnectionError",
    "APITimeoutError",
    "RateLimitError",
    "InternalServerError",
    # SQLAlchemy / database drivers
    "OperationalError",
    "DisconnectionError",
    "InterfaceError",
    "TimeoutError",  # also sqlalchemy.exc.TimeoutError (connection pool busy)
    # httpx / httpcore (used under the OpenAI SDK)
    "ConnectError",
    "ConnectTimeout",
    "ReadTimeout",
    "WriteTimeout",
    "PoolTimeout",
    "RemoteProtocolError",
}
_TEMPORARY_ERROR_MODULES = ("openai", "sqlalchemy", "httpx", "httpcore", "psycopg", "psycopg2")

# Text that marks a failure as permanent even when the class looks temporary:
# retrying would not help (and repeated logins could lock an account).
_PERMANENT_MARKERS = (
    "insufficient_quota",
    "password",
    "authentication",
    "permission denied",
    "access denied",
)


def retry_settings(settings: Any) -> tuple[int, float]:
    """(max retries, base delay in seconds) from settings, never negative."""
    try:
        retries = int(getattr(settings, "discovery_stage_max_retries", DEFAULT_MAX_RETRIES))
    except (TypeError, ValueError):
        retries = DEFAULT_MAX_RETRIES
    try:
        delay = float(getattr(settings, "discovery_stage_retry_delay_seconds", DEFAULT_DELAY_SECONDS))
    except (TypeError, ValueError):
        delay = float(DEFAULT_DELAY_SECONDS)
    return max(0, retries), max(0.0, delay)


def _error_chain(error: BaseException):
    """The error plus everything it was raised from (``raise ... from``) or during."""
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen and len(seen) < 20:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _looks_temporary(error: BaseException) -> bool:
    if isinstance(error, (ConnectionError, TimeoutError)):
        return True
    if getattr(error, "connection_invalidated", False):  # SQLAlchemy: connection was dropped
        return True
    for cls in type(error).__mro__:
        module = (cls.__module__ or "").split(".")[0]
        if cls.__name__ in _TEMPORARY_ERROR_NAMES and module in _TEMPORARY_ERROR_MODULES:
            return True
    return False


def is_temporary_error(error: BaseException) -> bool:
    """True only when some error in the chain is temporary and none is clearly permanent."""
    chain = list(_error_chain(error))
    # The OpenAI SDK puts reasons like "insufficient_quota" in .code, not in the message.
    text = " ".join(f"{item} {getattr(item, 'code', '') or ''}" for item in chain).lower()
    if any(marker in text for marker in _PERMANENT_MARKERS):
        return False
    return any(_looks_temporary(item) for item in chain)


def describe_error(error: BaseException) -> str:
    """Short, safe label for the stage message: the temporary error's class name only."""
    for item in _error_chain(error):
        if _looks_temporary(item):
            return type(item).__name__
    return type(error).__name__
