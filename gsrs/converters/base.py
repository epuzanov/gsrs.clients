"""The converter contract shared by every supported exchange format."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

from gsrs.exceptions import ApiResponseError

__all__ = ["ConversionError", "Converter", "as_mapping"]


class ConversionError(ApiResponseError):
    """Raised when a payload cannot be converted to or from a target format."""


class Converter(ABC):
    """Two-way converter between GSRS substance JSON and a target format.

    A converter translates outward with :meth:`from_target` — a payload in the
    target format becomes the GSRS substance JSON a client returns — and inward
    with :meth:`to_target`, which renders GSRS substance JSON back into that
    format. The pair is named ``from_target``/``to_target`` rather than
    ``from``/``to`` because ``from`` is a Python keyword.

    Both methods take exactly one argument, the payload to convert. Anything
    else a conversion needs — a citation, a document name, an override for a
    value the payload does not carry — is configuration, so it reaches the
    converter through its constructor and lives on the instance. That keeps the
    contract uniform no matter which format a converter speaks.
    """

    @abstractmethod
    def from_target(self, payload: Any) -> dict[str, Any]:
        """Convert a payload in the target format into GSRS substance JSON."""

    @abstractmethod
    def to_target(self, payload: Any) -> Any:
        """Convert GSRS substance JSON into the target format."""


def as_mapping(value: Any) -> dict[str, Any]:
    """Return ``value`` as a plain ``dict`` of GSRS JSON field names.

    A pydantic model is dumped by alias, which is what the JSON shape uses, and
    ``None`` fields are dropped so absent data does not become an explicit null.
    Every converter accepts a raw mapping or a model, so the unwrapping lives
    here rather than in each format module.
    """
    if isinstance(value, Mapping):
        return dict(value)
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return dump(by_alias=True, exclude_none=True)
    raise ConversionError(f"Cannot read a substance payload from {type(value).__name__}.")
