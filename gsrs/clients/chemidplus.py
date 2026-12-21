"""ChemIDPlus client.

`ChemIDPlus <https://chem.nlm.nih.gov/>`_ is the NLM dictionary of chemicals,
which publishes, for every record, one CAS registry number together with its
name and a MOL file. It is not a record store: a registry number either exists
or it does not, and there is nothing to write back. :class:`ChemIDPlus`
therefore implements ``get``, ``search`` and ``iterate`` and uses the CAS
registry number as the identifier.

The client speaks the `ChemIDPlus API <https://chem.nlm.nih.gov/api/>`_: the
base URL is ``https://chem.nlm.nih.gov/api`` and every lookup is a ``GET``
under ``/data``. Records are addressed by a registry number
(``/data/rn/equals/{rn}``), a UNII (``/data/unii/equals/{unii}``) or an
InChIKey (``/data/ik/equals/{inchikey}``), and each answers a ``results`` list
of matches. The same registry-number URL takes ``?data=mol`` for the MOL file
and ``?data=id`` for the lightest form of the record, which is all a caller
needs to know a registry number exists.

A lookup that matches nothing answers ``404``, or ``200`` with an empty
``results`` list; both are normal outcomes rather than errors, and :meth:`get`
returns ``None`` for them.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from gsrs.exceptions import HttpRequestError
from gsrs.responses import EditInfo

from .http import Http

__all__ = ["ChemIDPlus"]

#: Citation written on the reference of every substance the service describes.
CITATION = "Import Script"

#: Tag that marks the reference as released with the public domain.
PUBLIC_DOMAIN_TAG = "PUBLIC_DOMAIN_RELEASE"

PAT_CAS = re.compile(r"^\d{1,7}-\d\d-\d$")
PAT_UNII = re.compile(r"^[0-9A-Z]{10}$")
PAT_INCHIKEY = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[0-9A-Z]$")


class ChemIDPlus(Http):
    """Client for the ChemIDPlus chemical dictionary.

    A CAS registry number is the identifier: :meth:`get` returns the public
    substance the number describes, :meth:`search` returns the registry number
    an identifier resolves to, and :meth:`iterate` yields :meth:`get` for each
    of them. Payloads are cast to ``resource_type`` exactly as in
    :class:`~gsrs.clients.Base`, so they are plain ``dict`` objects unless a
    model class was supplied. ChemIDPlus is read-only, so ``save``, ``validate``
    and ``approve`` raise :class:`NotImplementedError`.

    The substance is built as GSRS substance JSON here rather than by a
    converter: the service answers JSON that names and numbers the record, and
    a MOL file that is already the structure GSRS stores, so there is no
    exchange format to convert out of.

    The returned substance is public at every level: an empty ``access`` list on
    the substance, on its names, on its codes and on its structure, and a
    ``PUBLIC_DOMAIN_RELEASE`` reference that all of them cite.
    """

    BASE_URL = "https://chem.nlm.nih.gov/api"
    NOT_IMPLEMENTED_MESSAGE = "ChemIDPlus is a read-only chemical dictionary."
    DOC_TYPE = "CAS"

    def __init__(
        self,
        base_url: str = BASE_URL,
        *,
        resource_type: type | None = None,
        **kwargs: Any,
    ) -> None:
        # A registry number addresses a record under ``/data``, never a
        # collection, so the client builds every URL itself. ``Http`` takes the
        # last ``base_url`` segment as the collection, which would steal the
        # ``api`` segment, so the URL as supplied is restored here.
        super().__init__(base_url, resource_type=resource_type, **kwargs)
        self.base_url = base_url.rstrip("/")
        self._resource_path = ""

    def _data_url(self, kind: str, value: str) -> str:
        """Return the ``/data`` URL that addresses ``value`` as ``kind``.

        ``kind`` is the endpoint's own name for the identifier: ``rn`` for a
        registry number, ``unii`` for a UNII and ``ik`` for an InChIKey.
        """
        return f"{self.base_url}/data/{kind}/equals/{quote(value.strip(), safe='')}"

    def _results(self, url: str, *, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Return the ``results`` the endpoint at ``url`` answers with.

        A lookup that matches nothing is not an error: the service answers
        ``404``, or ``200`` with no ``results`` at all, and both are reported as
        an empty list. Any other failing status is raised.
        """
        try:
            payload = self._request_json("GET", url, params=params)
        except HttpRequestError as exc:
            if exc.status_code == 404:
                return []
            raise
        if not isinstance(payload, Mapping):
            return []
        results = payload.get("results")
        if not isinstance(results, list):
            return []
        return [result for result in results if isinstance(result, Mapping)]

    def _summary_field(self, result: Mapping[str, Any], key: str) -> str:
        """Return ``result['summary'][key]`` as text, or an empty string."""
        summary = result.get("summary")
        if not isinstance(summary, Mapping):
            return ""
        value = summary.get(key)
        return str(value) if value else ""

    def _molfile(self, identifier: str) -> str:
        """Return the MOL file the record for ``identifier`` carries."""
        results = self._results(
            self._data_url("rn", identifier),
            params={"data": "mol"},
        )
        if not results:
            return ""
        details = results[0].get("structureDetails")
        if not isinstance(details, Mapping):
            return ""
        molfile = details.get("m")
        return str(molfile) if molfile else ""

    def _substance(self, identifier: str, result: Mapping[str, Any]) -> dict[str, Any]:
        """Build the substance JSON for ``identifier`` from its record."""
        reference_id = str(uuid4())
        reference: dict[str, Any] = {
            "id": reference_id,
            "docType": self.DOC_TYPE,
            "citation": CITATION,
            "publicDomain": True,
            "tags": [PUBLIC_DOMAIN_TAG],
            "access": [],
        }
        substance: dict[str, Any] = {
            "access": [],
            "references": [reference],
            "codes": [
                {
                    "codeSystem": self.DOC_TYPE,
                    "code": identifier,
                    "type": "PRIMARY",
                    "references": [reference_id],
                    "access": [],
                }
            ],
            "approvalID": identifier,
        }
        name = self._summary_field(result, "na")
        if name:
            substance["names"] = [
                {
                    "name": name,
                    "type": "of",
                    "languages": ["en"],
                    "references": [reference_id],
                    "access": [],
                    "displayName": True,
                }
            ]
        molfile = self._molfile(identifier)
        if molfile:
            substance["structure"] = {
                "molfile": molfile,
                "references": [reference_id],
                "access": [],
            }
            substance["substanceClass"] = "chemical"
        else:
            # Without a structure the record names a concept rather than
            # describing a molecule, which is the class GSRS reserves for a
            # substance that carries names and codes but no structure.
            substance["substanceClass"] = "concept"
        return substance

    def get(self, id: str, version: str | None = None) -> Any:
        """Return the substance the CAS registry number ``id`` describes.

        The payload is a ``dict`` unless a ``resource_type`` was supplied, in
        which case it is cast to that model. Returns ``None`` when the service
        has no record for the number. ``version`` is accepted for compatibility
        with :class:`~gsrs.clients.Base` and ignored because ChemIDPlus keeps
        no record history.
        """
        identifier = (id or "").strip()
        if not identifier:
            raise ValueError("ChemIDPlus requires a non-empty CAS registry number.")
        results = self._results(self._data_url("rn", identifier))
        if not results:
            return None
        return self._cast_payload(self._substance(identifier, results[0]))

    def search(self, query: str | None = None) -> list[str]:
        """Return the CAS registry number ``query`` resolves to.

        ``query`` is read as the identifier it looks like: a registry number is
        confirmed against the service, while a UNII or an InChIKey is resolved
        through its own endpoint, which names the registry number the record
        carries. Anything else is not an identifier ChemIDPlus is addressed by,
        so it yields nothing without a request.
        """
        identifier = (query or "").strip()
        if not identifier:
            return []
        if PAT_CAS.match(identifier):
            results = self._results(
                self._data_url("rn", identifier),
                params={"data": "id"},
            )
            return [identifier] if results else []
        if PAT_UNII.match(identifier):
            return self._registry_numbers("unii", identifier)
        if PAT_INCHIKEY.match(identifier):
            return self._registry_numbers("ik", identifier)
        return []

    def _registry_numbers(self, kind: str, value: str) -> list[str]:
        """Return the registry numbers the ``kind`` lookup for ``value`` names."""
        numbers = []
        for result in self._results(self._data_url(kind, value)):
            number = self._summary_field(result, "rn")
            if number and number not in numbers:
                numbers.append(number)
        return numbers

    def iterate(self, query: str | None = None) -> Iterator[Any]:
        """Yield the substance each identifier :meth:`search` resolves to.

        An identifier resolves to at most one record, so the iterator yields
        exactly what :meth:`get` returns for the registry number ``query``
        resolves to, and nothing when it resolves to none.
        """
        for identifier in self.search(query):
            yield self.get(identifier)

    def save(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def edits(self, id: str) -> list[EditInfo]:
        """Raise: ChemIDPlus keeps no record history.

        A registry number either exists or it does not, and there is no stored
        record to have been edited, so ``get``'s ``version`` argument is
        accepted and ignored and the history is unimplemented rather than
        empty.
        """
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def validate(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def approve(self, id: str) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)
