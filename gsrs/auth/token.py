"""GSRS token authentication derived from a user API key.

GSRS does not store tokens. The server derives one from the username, the API
key and a clock value truncated to ``gsrs.tokens.timeResolutionMS``, so the same
value has to be recomputed for every request. The derivation itself is
:func:`compute_gsrs_token`, which is public because a caller sometimes needs the
token value outside a request, and
:class:`ComputedTokenAuthHandler` is the handler that applies it to the
``auth-token`` header.

The static-header case lives next door in :mod:`gsrs.auth.header`, which owns
the header handling itself; this module only adds the derivation.
"""

from __future__ import annotations

import hashlib
import time
from urllib.request import HTTPPasswordMgr

from .header import HeaderAuthHandler

__all__ = [
    "DEFAULT_TOKEN_TIME_RESOLUTION_MS",
    "ComputedTokenAuthHandler",
    "compute_gsrs_token",
]

#: Default canonical timestamp resolution used by GSRS computed tokens (one day).
DEFAULT_TOKEN_TIME_RESOLUTION_MS = 86400000


def _current_time_millis() -> int:
    return int(time.time() * 1000)


def compute_gsrs_token(
    username: str,
    key: str,
    *,
    time_resolution_ms: int = DEFAULT_TOKEN_TIME_RESOLUTION_MS,
    timestamp_ms: int | None = None,
) -> str:
    """Compute a GSRS token from a username and API key.

    GSRS does not store tokens: the server derives them with
    ``sha1(canonicalTimestamp + username + key)`` where ``canonicalTimestamp``
    is the clock truncated to ``gsrs.tokens.timeResolutionMS``. The same value
    is exposed as ``computedToken`` (and the API key as ``key``) by
    ``api/v1/whoami``.
    """
    if not username:
        raise ValueError("username must not be empty.")
    if not key:
        raise ValueError("key must not be empty.")
    if time_resolution_ms <= 0:
        raise ValueError("time_resolution_ms must be a positive integer.")
    current = _current_time_millis() if timestamp_ms is None else timestamp_ms
    canonical_timestamp = int(current // time_resolution_ms)
    payload = f"{canonical_timestamp}{username}{key}".encode("utf-8")
    return hashlib.sha1(payload).hexdigest()


class ComputedTokenAuthHandler(HeaderAuthHandler):
    """GSRS token authentication that derives the token from a user API key.

    The token changes as often as the server's canonical timestamp does, so it
    is recomputed per request rather than cached. Every argument the derivation
    needs is configuration and arrives through the constructor, which keeps
    :meth:`_build_headers` identical to :class:`~gsrs.auth.header.HeaderAuthHandler`.
    """

    def __init__(
        self,
        username: str,
        key: str,
        *,
        time_resolution_ms: int = DEFAULT_TOKEN_TIME_RESOLUTION_MS,
        header: str | None = None,
        password_mgr: HTTPPasswordMgr | None = None,
    ) -> None:
        if not username:
            raise ValueError("username must not be empty.")
        if not key:
            raise ValueError("key must not be empty.")
        if time_resolution_ms <= 0:
            raise ValueError("time_resolution_ms must be a positive integer.")
        self.username = username
        self.key = key
        self.time_resolution_ms = time_resolution_ms
        super().__init__(
            self._compute_token,
            header=header,
            password_mgr=password_mgr,
        )

    def _compute_token(self) -> str:
        return compute_gsrs_token(
            self.username,
            self.key,
            time_resolution_ms=self.time_resolution_ms,
        )
