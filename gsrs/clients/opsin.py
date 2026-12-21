"""OPSIN client.

`OPSIN <https://www.ebi.ac.uk/opsin/>`_ resolves a systematic IUPAC name to a
chemical structure. It is not a record store: a name either parses or it does
not, and there is no identifier to fetch, no pagination and nothing to write
back. :class:`Opsin` therefore implements ``get`` and ``search`` and models the
name itself as the identifier.

The client speaks the documented `web service
<https://www.ebi.ac.uk/opsin/#webservice>`_: the base URL is
``https://www.ebi.ac.uk/opsin/ws`` and a lookup is a ``GET`` to
``{base}/{CHEMICAL_NAME}.{EXTENSION}``. The name must be URL-encoded and is read
as a single path segment, so slashes are removed and ``+`` is escaped rather
than sent as a space. The documented extensions are ``.smi`` (a SMILES string),
``.cml`` and ``.no2d.cml`` (CML with and without 2D coordinates), ``.stdinchi``,
``.stdinchikey`` and ``.inchi`` (a standard InChI or InChIKey, or a non-standard
tautomer-specific InChI), ``.png`` and ``.svg`` (depictions), and ``.json``.

``.cml`` returns the molecule as Chemical Markup Language, which carries the
resolved name, every atom with 2D coordinates, and every bond with its order.
OPSIN has no MOL output, so that document is exactly what
:class:`~gsrs.converters.CmlConverter` is given: the payload is the CML file
itself, and the converter transcribes it into GSRS substance JSON. A name that
cannot be parsed answers ``404`` with a plain-text explanation instead of a
structure.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from gsrs.converters import CmlConverter
from gsrs.exceptions import ClientError
from gsrs.responses import EditInfo

from .http import Http

__all__ = ["Opsin", "OpsinParseError"]

#: Citation recorded on the reference of every substance OPSIN resolves.
CITATION = "OPSIN"


class OpsinParseError(ClientError):
    """Raised when OPSIN cannot interpret the supplied name."""


class Opsin(Http):
    """Client for the OPSIN IUPAC name resolver.

    A name is the identifier: :meth:`get` returns the public substance a name
    resolves to, :meth:`search` returns the name when it converts, and
    :meth:`iterate` yields :meth:`get` for a name. Payloads are cast to
    ``resource_type`` exactly as in :class:`~gsrs.clients.Base`, so they are
    plain ``dict`` objects unless a model class was supplied. OPSIN is
    read-only, so ``save``, ``validate`` and ``approve`` raise
    :class:`NotImplementedError`.

    The returned substance is public at every level: an empty ``access`` list on
    the substance and on the structure, a ``PUBLIC_DOMAIN_RELEASE`` reference
    that both carry, and a name taken from the ``<name>`` element of the CML
    document OPSIN answered with.
    """

    BASE_URL = "https://www.ebi.ac.uk/opsin"
    NOT_IMPLEMENTED_MESSAGE = "OPSIN is a read-only name resolver."
    WEBSERVICE_PATH = "ws"

    def __init__(
        self,
        base_url: str = BASE_URL,
        *,
        resource_type: type | None = None,
        **kwargs: Any,
    ) -> None:
        # OPSIN answers in CML, so a CML converter is registered when the caller
        # does not pick one: the payload is the ``.cml`` document itself, which
        # has to become substance JSON either way. The resolver endpoint is
        # handed over so the reference points back at the document it came from.
        if "converter" not in kwargs:
            kwargs["converter"] = CmlConverter(
                citation=CITATION,
                base_url=f"{base_url.rstrip('/')}/{self.WEBSERVICE_PATH}",
            )
        # A name is a whole path segment rather than an identifier appended to a
        # collection, so this client builds every URL itself. ``Http`` takes the
        # last ``base_url`` segment as the collection, which would steal the
        # ``opsin`` segment, so the URL as supplied is restored here and no
        # collection is addressed at all.
        super().__init__(base_url, resource_type=resource_type, **kwargs)
        self.base_url = base_url.rstrip("/")
        self._resource_path = ""

    def _webservice_url(self, name: str, *, suffix: str = "") -> str:
        """Build the ``ws`` URL for ``name``.

        OPSIN reads the name as one path segment, so slashes are dropped and
        ``quote`` escapes ``+`` and ``?``; without that a name containing them
        would silently change the request.
        """
        encoded = quote(name.strip().replace("/", ""), safe="")
        if not encoded:
            raise ValueError("OPSIN requires a non-empty name.")
        return f"{self.base_url}/{self.WEBSERVICE_PATH}/{encoded}{suffix}"

    @staticmethod
    def _message_of(response: Any) -> str:
        """Return OPSIN's plain-text explanation of a failed lookup."""
        return (getattr(response, "text", "") or "").strip()

    def _resolve(self, name: str) -> str | None:
        """Return the CML document OPSIN resolved ``name`` to, or ``None``.

        A name OPSIN cannot interpret answers ``404`` with a plain-text
        explanation and no document, which is a normal outcome rather than an
        error. Any other failing status is raised.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        url = self._webservice_url(name, suffix=".cml")
        response = self._request("GET", url)
        if response.status_code == 404:
            return None
        if not 200 <= response.status_code < 300:
            raise OpsinParseError(
                self._message_of(response) or f"OPSIN returned {response.status_code}."
            )
        return response.text or ""

    def get(self, id: str, version: str | None = None) -> Any:
        """Resolve the IUPAC name ``id`` to a public substance payload.

        The payload is a ``dict`` unless a ``resource_type`` was supplied, in
        which case it is cast to that model. Returns ``None`` when OPSIN cannot
        interpret the name. ``version`` is accepted for compatibility with
        :class:`~gsrs.clients.Base` and ignored because OPSIN keeps no record
        history.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        result = self._resolve(id)
        if result is None:
            return None
        return self._cast_payload(self._convert_from(result))

    def search(self, query: str | None = None) -> list[str]:
        """Return ``query`` when OPSIN converts it into a structure.

        OPSIN only reads systematic names, so a trivial name such as ``aspirin``
        yields no match. A blank query resolves to nothing without a request.
        """
        if not query or not query.strip():
            return []
        return [query] if self._resolve(query) is not None else []

    def iterate(self, query: str | None = None) -> Any:
        """Yield the result of :meth:`get` for the single name ``query``.

        A query is one IUPAC name, so at most one substance is yielded and it is
        exactly what :meth:`get` returns for that name. ``None`` or a blank
        query yields nothing because there is no record store to page through.
        """
        if query and query.strip():
            yield self.get(query)

    def save(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def edits(self, id: str) -> list[EditInfo]:
        """Raise: OPSIN keeps no record history.

        A name either resolves or it does not, and there is no stored record to
        have been edited, so ``get``'s ``version`` argument is accepted and
        ignored and the history is unimplemented rather than empty.
        """
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def validate(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def approve(self, id: str) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)
