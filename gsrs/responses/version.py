"""Pydantic models for the edits that produced a record's versions.

A client answers :meth:`~gsrs.clients.Base.edits` with the edits one record has
been through. The two facts every backend agrees on are the version an edit
produced and when it was made, so :class:`EditInfo` always carries those and
keeps whatever else the service sends alongside them.

Every entry also names the record it edited and what that record is, so a
caller can read the history without knowing which record it asked about. GSRS
goes further because it does not answer with snapshots of the record: it answers
with the edit events that produced them, so an entry also carries the editor and
their comment. Those fields are spelled out rather than left to ``extra`` so a
caller does not have to know which of them the service happened to send.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

__all__ = ["EditInfo"]


class EditInfo(BaseModel):
    """One edit in the history of a record.

    ``version`` is text because that is what :meth:`~gsrs.clients.Base.get`
    takes back as its ``version`` argument, and a service may well number its
    versions with a number. ``created`` is the moment the edit was made; a
    service that reports no timestamp leaves it ``None`` rather than making the
    whole history unreadable.

    ``refid`` and ``kind`` name what was edited, and ``editor`` and
    ``comments`` describe the change. Every one of those fields is optional
    because a backend need not keep an edit record at all: FHIR names the
    record and its type, but knows neither editor nor comment.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    version: str = Field(
        validation_alias=AliasChoices(
            "version",
            "versionNumber",
            "versionId",
            "versionKey",
            "id",
        ),
    )
    created: datetime | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "created",
            "createdDate",
            "createdOn",
            "createdAt",
            "lastUpdated",
            "date",
            "modified",
        ),
    )

    #: Identifier of the record the entry is an edit of.
    refid: str | None = None
    #: What the edited record is: the class GSRS recorded for it, such as
    #: ``ix.ginas.models.v1.ChemicalSubstance``, or the resource type a FHIR
    #: server keeps it as, such as ``SubstanceDefinition``.
    kind: str | None = None
    #: Who made the change.
    editor: str | None = None
    #: What the editor said about the change.
    comments: str | None = None

    @field_validator("version", mode="before")
    @classmethod
    def _version_as_text(cls, value: Any) -> Any:
        """Render the version number as text.

        A service may send ``2`` rather than ``"2"``; the contract promises a
        string either way, so the conversion happens here rather than at every
        call site. Anything that is not a number is left for pydantic to judge.
        """
        if isinstance(value, str) or value is None:
            return value
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        return value

    @field_validator("created", mode="before")
    @classmethod
    def _created_from_epoch_millis(cls, value: Any) -> Any:
        """Read GSRS's millisecond timestamp as a moment in time.

        GSRS dates every edit record with epoch milliseconds —
        ``1693829446344`` — while FHIR sends an ISO 8601 string. Pydantic reads
        a number as seconds unless it is large enough to be milliseconds, so
        the unit is decided here instead of being left to that heuristic. A
        string is handed on untouched, since it already carries its own format.
        """
        if isinstance(value, str) or value is None:
            return value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return value
        milliseconds, seconds = 1_000, 1
        divisor = milliseconds if abs(value) >= 100_000_000_000 else seconds
        return datetime.fromtimestamp(value / divisor, tz=timezone.utc)
