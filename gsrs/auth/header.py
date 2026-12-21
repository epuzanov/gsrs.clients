"""GSRS ``auth-token`` header authentication."""

from __future__ import annotations

from collections.abc import Callable
from urllib.request import HTTPPasswordMgr, Request

from .base import AuthHandler

__all__ = ["HeaderAuthHandler"]


class HeaderAuthHandler(AuthHandler):
    """GSRS token authentication via the ``auth-token`` header.

    ``token`` is either a static token or a zero argument callable returning
    the token to send, which allows short lived tokens to be refreshed for
    every request. The value actually sent is exposed as :attr:`value` so that
    a callable is resolved each time it is read.
    """

    header = "auth-token"

    def __init__(
        self,
        token: str | Callable[[], str],
        *,
        header: str | None = None,
        password_mgr: HTTPPasswordMgr | None = None,
    ) -> None:
        super().__init__(password_mgr=password_mgr)
        if not callable(token) and not isinstance(token, str):
            raise TypeError("token must be a string or a zero argument callable.")
        if header is not None:
            if not header:
                raise ValueError("header must not be empty.")
            self.header = header
        self._value = token

    @property
    def value(self) -> str:
        value = self._value() if callable(self._value) else self._value
        if not value:
            raise ValueError("A GSRS token value is required.")
        return value

    def _build_headers(self, request: Request) -> dict[str, str]:
        return {self.header: self.value}
