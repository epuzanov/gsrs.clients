"""FHIR client.

A FHIR server speaks FHIR resources — `SubstanceDefinition
<https://hl7.org/fhir/substancedefinition.html>`_ among them — rather than GSRS
substance JSON, and the two formats differ in almost every field. Rather than
have the client carry a mapping of its own, :class:`Fhir` hands every payload to
a :class:`~gsrs.converters.Converter`, so a record read from the server arrives
as the GSRS substance a client returns everywhere else, and a substance handed
to :meth:`Fhir.save` leaves as the FHIR resource the converter renders.

Nothing here is bound to one resource type. ``base_url`` addresses a resource
collection, so a server exposing another type is addressed by naming it in the
URL, as in ``https://host/fhir/Medication``. The converter is a constructor
argument for the same reason: any :class:`~gsrs.converters.Converter` serves a
resource whose profile differs, and a caller who supplies one keeps it. When
the caller names none, the client uses the bundled converter, which maps
substance JSON to a ``SubstanceDefinition`` and back and is shared by every such
client.

The REST surface follows the `FHIR specification
<https://hl7.org/fhir/http.html>`_: a resource is fetched from
``{base_url}/{id}``, a version from ``{base_url}/{id}/_history/{vid}``, and a
search is a ``GET`` on the collection with the caller's query appended as search
parameters. Search
answers are Bundles, so the client pages through ``link[relation=next]`` and
reads the resources out of ``entry[].resource``; nothing about the GSRS paging
conventions (``top``/``skip`` and a ``content`` array) applies here.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import cache
from typing import Any

from gsrs.converters import (
    ConversionError,
    Converter,
    FhirR5SubstanceConverter,
)
from gsrs.exceptions import ApiResponseError, ClientError
from gsrs.responses import EditInfo, ValidationMessage, ValidationResponse

from .http import Http

__all__ = ["FHIR_RESOURCE_TYPE", "Fhir"]

#: The resource type the bundled converter speaks. The client is not bound to
#: it: a server exposing another resource type is addressed by naming it in the
#: URL, and another profile by passing a matching
#: :class:`~gsrs.converters.Converter`.
FHIR_RESOURCE_TYPE = "SubstanceDefinition"

#: Media type a FHIR server reads and writes a resource as.
FHIR_JSON = "application/fhir+json"

#: Search results are Bundles, so a page has to be read out of ``entry``.
_BUNDLE_ENTRIES = "entry"

#: The link a Bundle carries to its own next page.
_NEXT_RELATION = "next"

#: The segment a history URL puts between the resource and its version, as in
#: ``SubstanceDefinition/substance1/_history/1``.
_HISTORY_SEGMENT = "_history"

#: The resource type a server puts authoring facts on when the resource itself
#: cannot carry them. A GSRS export writes one into ``contained`` so the editor
#: and their reason survive a round trip, and a server that keeps provenance
#: separately sends it the same way.
_PROVENANCE_TYPE = "Provenance"

#: Where a resource keeps the resources that are not part of its own content.
_CONTAINED = "contained"

#: The resource type a server answers ``$validate`` with, and the name a
#: ``ValidationMessage`` is discriminated by once its issue has been read.
_OPERATION_OUTCOME = "OperationOutcome"


@cache
def _default_converter() -> FhirR5SubstanceConverter:
    """Return the converter the client uses when the caller names none.

    The instance is cached, so every client that names no converter shares one
    instead of building its own.
    """
    return FhirR5SubstanceConverter()

#: GSRS spells a message type in upper case, so a FHIR ``severity`` is mapped
#: onto the nearest one. ``information`` is the severity of a note that reports
#: no problem, which GSRS calls ``INFO``; ``fatal`` is the severity of a message
#: that stops the evaluation, which is a GSRS ``ERROR`` like any other.
_SEVERITY_MESSAGE_TYPES = {
    "fatal": "ERROR",
    "error": "ERROR",
    "warning": "WARNING",
    "information": "INFO",
}

#: The severities that make an ``OperationOutcome`` a failed validation. A
#: warning reports a recommendation, so a resource that produced only warnings
#: was accepted.
_FAILING_SEVERITIES = {"fatal", "error"}

#: Extension carrying the identifier of the validator message that raised an
#: issue, which is what GSRS reports as ``messageId``.
_MESSAGE_ID_EXTENSION = (
    "http://hl7.org/fhir/StructureDefinition/operationoutcome-message-id"
)


def _request_segments(request: Any) -> list[str]:
    """Return the path segments of an entry's ``request.url``.

    FHIR spells that URL ``{type}/{id}/_history/{vid}``, either absolutely or
    relative to the server, and may append a query to it. An entry with no
    readable request has no segments, which every caller treats as "unknown".
    """
    if not isinstance(request, Mapping):
        return []
    url = request.get("url")
    if not isinstance(url, str):
        return []
    return url.split("?", 1)[0].rstrip("/").split("/")


def _version_from_request(request: Any) -> str | None:
    """Return the version an entry's ``request.url`` names.

    The version is the segment after ``_history``. Anything else — a URL
    without that segment, one spelled another way, or no ``request`` at all —
    leaves the version missing, which the caller reports.
    """
    segments = _request_segments(request)
    if len(segments) < 2 or segments[-2] != _HISTORY_SEGMENT:
        return None
    return segments[-1] or None


def _record_id_from_request(request: Any) -> str | None:
    """Return the identifier named by an entry's ``request.url``.

    A deletion names the deleted record only through the URL it was requested
    at, ``{type}/{id}/_history/{vid}``, so the identifier is the segment in
    front of ``_history``.
    """
    segments = _request_segments(request)
    if len(segments) < 4 or segments[-2] != _HISTORY_SEGMENT:
        return None
    return segments[-3] or None


def _resource_type_from_request(request: Any) -> str | None:
    """Return the resource type named by an entry's ``request.url``.

    The type is the segment in front of the identifier, which is
    ``{type}/{id}/_history/{vid}`` read right to left. A deletion carries no
    ``resource`` to read a ``resourceType`` off, so this is what names the
    record a deleted version belonged to.
    """
    segments = _request_segments(request)
    if len(segments) < 4 or segments[-2] != _HISTORY_SEGMENT:
        return None
    return segments[-4] or None


def _last_modified(response: Any) -> Any:
    """Return ``response.lastModified``, which dates a version with no resource."""
    if not isinstance(response, Mapping):
        return None
    return response.get("lastModified")


def _contained_provenance(resource: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Return the ``Provenance`` a resource contains, if it contains one.

    ``contained`` holds every resource that is not part of the record itself —
    the documents a GSRS export attaches, for instance — so the entry is found
    by its ``resourceType`` rather than by position.
    """
    contained = resource.get(_CONTAINED)
    if not isinstance(contained, list):
        return None
    for entry in contained:
        if isinstance(entry, Mapping) and entry.get("resourceType") == _PROVENANCE_TYPE:
            return entry
    return None


def _provenance_reason(provenance: Mapping[str, Any]) -> str | None:
    """Return the text of the first ``reason`` the Provenance records."""
    reasons = provenance.get("reason")
    if not isinstance(reasons, list):
        return None
    for reason in reasons:
        if isinstance(reason, Mapping) and reason.get("text"):
            return str(reason["text"])
    return None


def _provenance_who(provenance: Mapping[str, Any]) -> str | None:
    """Return the first agent ``who`` a Provenance names, as text.

    ``who`` is a Reference, so the readable form is its ``display``. A server
    that identifies the author only by an ``identifier`` — the EMA export does
    — names them by that value instead, which is all there is to report.
    """
    agents = provenance.get("agent")
    if not isinstance(agents, list):
        return None
    for agent in agents:
        if not isinstance(agent, Mapping):
            continue
        who = agent.get("who")
        when = who if isinstance(who, Mapping) else {}
        display = when.get("display")
        if display:
            return str(display)
        reference = when.get("reference")
        if reference:
            return str(reference)
        identifier = when.get("identifier")
        if isinstance(identifier, Mapping) and identifier.get("value"):
            return str(identifier["value"])
    return None


def _as_text(value: Any) -> str | None:
    """Return ``value`` as text, or ``None`` when it is not a usable string."""
    return value if isinstance(value, str) and value else None


def _message_id(issue: Mapping[str, Any], details: Mapping[str, Any]) -> str | None:
    """Return the validator message an issue reports, as GSRS names it.

    FHIR states it twice: once on an extension, and once as a ``coding`` whose
    ``code`` is the constraint that failed. The extension is read first because
    it is the one the specification designates for the purpose.
    """
    extensions = issue.get("extension")
    if isinstance(extensions, list):
        for extension in extensions:
            if (
                isinstance(extension, Mapping)
                and extension.get("url") == _MESSAGE_ID_EXTENSION
            ):
                message_id = _as_text(extension.get("valueString"))
                if message_id:
                    return message_id
    codings = details.get("coding")
    if isinstance(codings, list):
        for coding in codings:
            if isinstance(coding, Mapping):
                code = _as_text(coding.get("code"))
                if code:
                    return code
    return None


def _message_of_issue(issue: Mapping[str, Any]) -> ValidationMessage:
    """Read one ``OperationOutcome.issue`` as a :class:`ValidationMessage`.

    ``diagnostics`` is the human-readable report and ``severity`` the level it
    is reported at, so the first becomes the message and the second the message
    type GSRS spells in upper case.
    """
    severity = _as_text(issue.get("severity"))
    details = issue.get("details")
    details = details if isinstance(details, Mapping) else {}
    return ValidationMessage(
        discriminator=_OPERATION_OUTCOME,
        message=_as_text(issue.get("diagnostics")) or _as_text(details.get("text")),
        messageType=_SEVERITY_MESSAGE_TYPES.get((severity or "").lower(), severity),
        messageId=_message_id(issue, details),
    )


def _version_of_entry(
    entry: Mapping[str, Any],
    resource_path: str,
) -> EditInfo:
    """Read one ``_history`` Bundle entry as an :class:`EditInfo`.

    FHIR splits the facts across the entry: ``resource.meta.versionId`` numbers
    the version and ``resource.meta.lastUpdated`` dates it, while the
    ``request`` and ``response`` members say how the version came about. Those
    members are read as well because FHIR reports a deletion that way: the
    entry then carries a ``DELETE`` request, a ``204`` response, and often no
    ``resource`` at all. Reading only the resource would fail on the first
    deleted version, so a version deleted later could hide the history a caller
    is asking for.

    The record is named the way :class:`EditInfo` names it for every
    backend: ``refid`` is the resource's ``id`` and ``kind`` is the resource's
    ``resourceType``. A deleted version has no resource to read either from, so
    both fall back to the URL its request names — ``{type}/{id}/_history/{vid}``
    — and ``kind`` falls back once more to the collection this client addresses.
    Each is ``None`` when nothing names it.

    ``editor`` and ``comments`` come from a ``Provenance`` the resource
    contains, when it contains one: its ``reason`` text is the comment and the
    ``who`` of its agent is the editor. A FHIR server keeps no edit record of
    its own, so without a contained Provenance both stay ``None`` — which is
    what a history read from such a server has always reported.

    The resource itself is converted for none of this, so the version is
    reported as the server spells it — the same text :meth:`Fhir.get` takes
    back.
    """
    resource = entry.get("resource")
    resource = resource if isinstance(resource, Mapping) else {}
    meta = resource.get("meta")
    meta = meta if isinstance(meta, Mapping) else {}
    request = entry.get("request")
    version = (
        entry.get("versionId")
        or meta.get("versionId")
        or _version_from_request(request)
    )
    if version is None:
        raise ApiResponseError(
            "A FHIR history entry did not include 'versionId'."
        )
    refid = resource.get("id") or _record_id_from_request(request)
    kind = (
        resource.get("resourceType")
        or _resource_type_from_request(request)
        or resource_path
    )
    provenance = _contained_provenance(resource)
    return EditInfo(
        version=str(version),
        created=meta.get("lastUpdated") or _last_modified(entry.get("response")),
        refid=str(refid) if refid else None,
        kind=kind or None,
        editor=_provenance_who(provenance) if provenance else None,
        comments=_provenance_reason(provenance) if provenance else None,
    )


class Fhir(Http):
    """Client for a FHIR server exposing any resource type.

    Payloads go through the converter the client was constructed with, so
    :meth:`get`, :meth:`iterate` and :meth:`save` all speak GSRS substance JSON
    to the caller and the FHIR resource that converter renders to the server.
    They are cast to ``resource_type`` exactly as in :class:`~gsrs.clients.Base`,
    so they are plain ``dict`` objects unless a model class was supplied.
    """

    #: Message raised by the operations FHIR has no equivalent of.
    NOT_IMPLEMENTED_MESSAGE = "FHIR has no approval operation."

    def __init__(
        self,
        base_url: str,
        *,
        resource_type: type | None = None,
        converter: Converter | None = _default_converter(),
        **kwargs: Any,
    ) -> None:
        # The converter turns a FHIR resource into substance JSON and
        # back, and the caller may pass any ``Converter`` that speaks the
        # server's profile. The resource collection is read from ``base_url``
        # like any other client, so a server mounting it elsewhere is named in
        # the URL. Naming no converter selects the bundled one; naming ``None``
        # is a caller asking for no conversion, which the base class honours.
        super().__init__(
            base_url,
            resource_type=resource_type,
            converter=converter,
            **kwargs,
        )

    def get(
        self,
        id: str,
        version: str | None = None,
    ) -> Any:
        """Fetch one FHIR resource as a GSRS document payload.

        ``version`` selects a historical version through the ``_history``
        endpoint. A resource the server does not have is raised as
        :class:`~gsrs.exceptions.HttpRequestError` rather than returned as
        ``None``: unlike a name resolver, a record store is expected to answer.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        if version is None:
            url = self._resource_url(str(id))
        else:
            url = self._resource_url(str(id), _HISTORY_SEGMENT, str(version))
        return self._cast_payload(self._convert_from(self._resource_at(url)))

    def edits(
        self,
        id: str,
    ) -> list[EditInfo]:
        """Return the edits to resource ``id``, oldest first.

        FHIR keeps a resource's history at ``{type}/{id}/_history`` and answers
        with a Bundle whose entries describe the resource at one version. The
        version number is the entry's ``versionId`` and the edit's moment is
        the resource's ``meta.lastUpdated``, so both facts come from the entry
        itself rather than a separate summary; an entry that carries no
        resource, as a deleted version does, is read from its ``request`` and
        ``response`` instead. The record an entry belongs to is reported too:
        ``refid`` is the resource's ``id`` and ``kind`` its ``resourceType``.
        A resource that contains a ``Provenance`` also supplies the ``editor``
        and ``comments`` every backend reports. Every page of the Bundle is
        read, which is why the history is complete.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        url = self._resource_url(str(id), _HISTORY_SEGMENT)
        edits: list[EditInfo] = []
        visited: set[str] = set()
        while url and url not in visited:
            visited.add(url)
            bundle = self._request_json("GET", url, headers=self._fhir_headers())
            if not isinstance(bundle, Mapping):
                raise ApiResponseError(f"Expected a Bundle from {url}.")
            for entry in bundle.get(_BUNDLE_ENTRIES) or []:
                if not isinstance(entry, Mapping):
                    continue
                edits.append(_version_of_entry(entry, self._resource_path))
            url = self._next_page_url(bundle)
        return edits

    def search(
        self,
        query: str | None = None,
    ) -> list[str]:
        """Return the identifiers the search parameters in ``query`` match.

        ``query`` is a FHIR search string without its leading ``?``, such as
        ``name=aspirin&_count=10``; a blank query lists the collection. Every
        page of the Bundle is read, so the identifiers are complete.
        """
        identifiers: list[str] = []
        for resource in self._bundle_resources(query):
            identifier = resource.get("id")
            if identifier is None:
                raise ApiResponseError(
                    "A FHIR resource in the Bundle did not include 'id'."
                )
            identifiers.append(str(identifier))
        return identifiers

    def iterate(
        self,
        query: str | None = None,
    ) -> Iterator[Any]:
        """Yield each resource the search parameters in ``query`` match."""
        for resource in self._bundle_resources(query):
            yield self._cast_payload(self._convert_from(resource))

    def save(
        self,
        obj: Any,
    ) -> Any:
        """Create or update the FHIR resource rendered from ``obj``.

        A substance that already carries a uuid renders a resource with that
        ``id``, so it is updated with ``PUT``; one without is created with
        ``POST`` on the collection. The answer is converted back, which is what
        a caller expects when the server assigns fields of its own.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        document = self._convert_to(obj)
        if not isinstance(document, Mapping):
            raise ConversionError(
                "Expected the converter to render a "
                f"FHIR resource, not {type(document).__name__}."
            )
        identifier = document.get("id")
        url = (
            self._resource_url(str(identifier))
            if identifier
            else self._resource_url()
        )
        saved = self._request_json(
            "PUT" if identifier else "POST",
            url,
            data=dict(document),
            headers=self._fhir_headers(**{"Content-Type": FHIR_JSON}),
        )
        if saved is None:
            return None
        return self._cast_payload(self._convert_from(saved))

    def validate(
        self,
        obj: Any,
    ) -> ValidationResponse:
        """Run the FHIR ``$validate`` operation on the resource in ``obj``.

        FHIR answers with an ``OperationOutcome`` rather than the GSRS
        validation model, so the issues it lists are read as messages and the
        verdict is derived from their severity. Every client therefore answers
        a validation with the same :class:`ValidationResponse`.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        document = self._convert_to(obj)
        if not isinstance(document, Mapping):
            raise ConversionError(
                "Expected the converter to render a "
                f"FHIR resource, not {type(document).__name__}."
            )
        # ``$`` marks a FHIR operation and must stay literal, so the segment is
        # appended rather than quoted like the resource identifiers are.
        return self.from_operation_outcome(
            self._request_json(
                "POST",
                f"{self._resource_url()}/$validate",
                data=dict(document),
                headers=self._fhir_headers(**{"Content-Type": FHIR_JSON}),
            )
        )

    @staticmethod
    def from_operation_outcome(payload: Any) -> ValidationResponse:
        """Read a FHIR ``OperationOutcome`` as a :class:`ValidationResponse`.

        A FHIR server reports the result of ``$validate`` as a list of issues
        rather than as GSRS's single ``valid`` flag plus messages, so the two
        are derived here: every issue becomes a message, and the resource is
        reported invalid only when an issue is severe enough to reject it.
        """
        if not (
            isinstance(payload, Mapping)
            and payload.get("resourceType") == _OPERATION_OUTCOME
        ):
            raise ApiResponseError(
                "Expected an OperationOutcome from the validation, "
                f"not {type(payload).__name__}."
            )
        issues = payload.get("issue")
        issues = (
            [issue for issue in issues if isinstance(issue, Mapping)]
            if isinstance(issues, list)
            else []
        )
        return ValidationResponse(
            valid=not any(
                (_as_text(issue.get("severity")) or "").lower()
                in _FAILING_SEVERITIES
                for issue in issues
            ),
            messages=[_message_of_issue(issue) for issue in issues],
        )

    def approve(
        self,
        id: str,
    ) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def _fhir_headers(self, **extra: str) -> dict[str, str]:
        """Return the FHIR media types for one request.

        They are sent per request rather than configured on the client because
        ``Http`` only forwards its ``headers`` to a session it builds itself; a
        caller-supplied session would otherwise send none of them. ``extra``
        overrides a type and is applied last.
        """
        headers = {"Accept": FHIR_JSON}
        headers.update(extra)
        return headers

    def _resource_at(self, url: str) -> Any:
        """Return the JSON resource at ``url``, refusing an empty answer."""
        payload = self._request_json("GET", url, headers=self._fhir_headers())
        if not isinstance(payload, Mapping):
            raise ApiResponseError(
                f"Expected a FHIR resource from {url}, "
                f"not {type(payload).__name__}."
            )
        return dict(payload)

    def _search_url(self, query: str | None) -> str:
        """Return the collection URL ``query`` selects a page of.

        ``query`` is a FHIR search string without its leading ``?``. It is
        appended verbatim rather than parsed and re-encoded: FHIR search syntax
        gives ``:``, ``,`` and ``|`` meaning, and round-tripping them through
        ``urlencode`` would percent-encode characters the server reads.
        """
        url = self._resource_url()
        search = (query or "").strip().lstrip("?")
        return f"{url}?{search}" if search else url

    def _bundle_resources(self, query: str | None) -> Iterator[dict[str, Any]]:
        """Yield every resource in the Bundle ``query`` selects.

        FHIR pages a search with ``link[relation=next]``, which the caller never
        sees: each page is fetched and its ``entry[].resource`` handed on. A page
        whose next link repeats the current URL ends the walk rather than
        looping.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        url = self._search_url(query)
        visited: set[str] = set()
        while url and url not in visited:
            visited.add(url)
            bundle = self._request_json("GET", url, headers=self._fhir_headers())
            if not isinstance(bundle, Mapping):
                raise ApiResponseError(f"Expected a Bundle from {url}.")
            for entry in bundle.get(_BUNDLE_ENTRIES) or []:
                resource = entry.get("resource") if isinstance(entry, Mapping) else None
                if isinstance(resource, Mapping):
                    yield dict(resource)
            url = self._next_page_url(bundle)

    def _next_page_url(self, bundle: Mapping[str, Any]) -> str | None:
        """Return the Bundle's ``next`` link, or ``None`` on the last page."""
        for link in bundle.get("link") or []:
            if not isinstance(link, Mapping):
                continue
            if link.get("relation") == _NEXT_RELATION:
                url = link.get("url")
                if isinstance(url, str) and url:
                    if not url.startswith(self.base_url) and "?" in url:
                        url =  f"{self._resource_url()}?{url.split('?', 1)[-1]}"
                    return url
        return None
