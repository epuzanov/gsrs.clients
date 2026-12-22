from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import suppress
from typing import Any

from pydantic import BaseModel

from gsrs.converters import Converter
from gsrs.responses import EditInfo

__all__ = ["Base"]


class Base(ABC):
    """Common client contract.

    ``resourceType`` is the model class that API payloads are cast to. When it
    is ``None`` the client is untyped: every payload is returned as raw JSON.
    When a class is given, payloads are cast to that class.


    ``converter`` is the format converter the client applies to its payloads.
    :meth:`_convert_from` runs its ``from_target`` so a service that answers in
    another format still yields GSRS JSON, and :meth:`_convert_to` renders
    outbound payloads back into that format. When the converter is ``None`` both
    helpers are the identity, so payloads reach the service and
    ``model_validate`` exactly as they are. A client takes one converter; that
    is enough because a client speaks one format.

    :meth:`_cast_payload` does one thing: cast a payload to ``resource_type``.
    Request helpers run :meth:`_convert_from` first and hand the result over, so
    conversion happens once, at the call site, and never implicitly.
    """

    def __init__(
            self,
            resource_type: type | None = None,
            id_field: str | None = None,
            logger: Any | None = None,
            converter: Converter | None = None,
            **kwargs: Any,
    ) -> None:
        # ``resourceType`` is the historical camelCase alias for
        # ``resource_type`` and is what the documentation uses.
        if resource_type is None and "resourceType" in kwargs:
            resource_type = kwargs.pop("resourceType")
        if converter is not None and not isinstance(converter, Converter):
            raise TypeError(
                f"converter must be a Converter instance, not {type(converter).__name__}."
            )
        self.logger = logger
        self.resource_type = resource_type
        if id_field is None:
            id_field = "uuid" if resource_type is not None and issubclass(resource_type, BaseModel) and resource_type.model_fields.get("uuid") is not None else "id"
        self.id_field = id_field
        self.converter = converter

    def __del__(self) -> None:
        # Interpreter shutdown may already have cleared what ``close`` needs.
        with suppress(Exception):
            self.close()

    def _convert_from(self, payload: Any) -> Any:
        """Run the converter's ``from_target`` if a converter is set."""
        if self.converter is not None:
            return self.converter.from_target(payload)
        return payload

    def _convert_to(self, payload: Any) -> Any:
        """Run the converter's ``to_target`` if a converter is set."""
        if self.converter is not None:
            return self.converter.to_target(payload)
        return payload

    def _cast_payload(self, payload: Any) -> Any:
        """Cast ``payload`` to ``resource_type``.

        ``None`` is returned untouched, and so is a payload when no
        ``resource_type`` is set or the type cannot validate one, which is what
        raw mode relies on. Conversion out of the target format is not done
        here: callers run :meth:`_convert_from` first.
        """
        if payload is None or self.resource_type is None:
            return payload
        validate = getattr(self.resource_type, "model_validate", None)
        if not callable(validate):
            return payload
        try:
            return validate(payload)
        except Exception as e:
            raise ValueError(
                f"Cannot cast payload to {self.resource_type.__name__}{', the converter is not set.' if self.converter is None else ': ' + str(e)}"
            ) from e

    @abstractmethod
    def close(self) -> None:
        """Release any client resources."""

    @abstractmethod
    def get(
        self,
        id: str,
        version: str | None = None,
    ) -> Any:
        """Fetch one record, cast to ``resource_type`` unless it is ``None``."""

    @abstractmethod
    def edits(
        self,
        id: str,
    ) -> list[EditInfo]:
        """Return the edits ``id`` has been through, as :class:`EditInfo` entries.

        :meth:`get` takes a version back as its ``version`` argument, so the
        history is what tells a caller which versions exist to ask for. Each
        entry carries the version the edit produced as text and the moment it
        was made, and the entries are ordered as the service lists them.
        """

    @abstractmethod
    def search(
        self,
        query: str | None = None,
    ) -> list[str]:
        """Return matching record identifiers."""

    @abstractmethod
    def iterate(
        self,
        query: str | None = None,
    ) -> Iterator[Any]:
        """Yield matching records, cast to ``resource_type`` unless it is ``None``."""

    @abstractmethod
    def save(
        self,
        obj: BaseModel | dict[str, Any],
    ) -> Any:
        """Create or update a record, cast to ``resource_type`` unless it is ``None``."""

    @abstractmethod
    def validate(
        self,
        obj: BaseModel | dict[str, Any],
    ) -> Any:
        """Validate a record payload without saving it."""

    @abstractmethod
    def approve(
        self,
        id: str,
    ) -> Any:
        """Approve the record, cast to ``resource_type`` unless it is ``None``."""

