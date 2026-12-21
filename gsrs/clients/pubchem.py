"""PubChem client.

`PubChem <https://pubchem.ncbi.nlm.nih.gov/>`_ is the NIH record store of
chemical structures, and every record is addressed by its CID, an integer that
PubChem assigns. It is not a GSRS record store: a CID either exists or it does
not, and there is nothing to write back. :class:`PubChem` therefore implements
``get``, ``search`` and ``iterate`` and uses the CID as the identifier.

The client speaks the `PUG REST <https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest>`_
interface: the base URL is
``https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound`` and every lookup is a
``GET`` under it. A record is named three ways — by CID (``/cid/{cid}/...``),
by InChIKey (``/inchikey/{key}/...``) and by name (``/name/{name}/...``), where
the name may be a trivial name, a systematic name or a CAS registry number. The
``/cids`` operation answers the CIDs a lookup matches as an ``IdentifierList``,
which is what :meth:`search` reads; ``/description`` answers the record's
title, and ``/property/InChI,InChIKey`` answers its identifiers.

A lookup that matches nothing answers ``404`` with a ``Fault`` payload, which is
a normal outcome rather than an error, and :meth:`get` returns ``None`` for it.
A CID that is not a positive integer answers ``400``; the client rejects such
an identifier before sending it.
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

__all__ = ["PubChem"]

#: Citation written on the reference of every substance the service describes.
CITATION = "Import Script"

#: Code system the CID is recorded under.
CODE_SYSTEM = "PUBCHEM"

#: Tag that marks the reference as released with the public domain.
PUBLIC_DOMAIN_TAG = "PUBLIC_DOMAIN_RELEASE"

#: The record properties the structure is read from.
STRUCTURE_PROPERTIES = "InChI,InChIKey"

#: An InChIKey: fourteen letters, ten letters and a final letter or digit.
PAT_INCHIKEY = re.compile(r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$")


class PubChem(Http):
    """Client for the PubChem compound record store.

    A CID is the identifier: :meth:`get` returns the public substance the CID
    describes, :meth:`search` returns the CIDs a name, an InChIKey or a CAS
    registry number resolves to, and :meth:`iterate` yields :meth:`get` for
    each of them. Payloads are cast to ``resource_type`` exactly as in
    :class:`~gsrs.clients.Base`, so they are plain ``dict`` objects unless a
    model class was supplied. PubChem is read-only, so ``save``, ``validate``
    and ``approve`` raise :class:`NotImplementedError`.

    The substance is built as GSRS substance JSON here rather than by a
    converter: PubChem answers JSON that already names and numbers the record,
    so there is no exchange format to convert out of.

    The structure carries the record's InChI and InChIKey. PubChem serves a MOL
    file as well, at ``/cid/{cid}/SDF``, but reading it would mean a second
    request for a record whose identifiers are already the structure GSRS keys
    on, and the InChI pair is what GSRS matches duplicate substances by.

    The returned substance is public at every level: an empty ``access`` list on
    the substance, on its names, on its codes and on its structure, and a
    ``PUBLIC_DOMAIN_RELEASE`` reference that all of them cite.
    """

    BASE_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound"
    NOT_IMPLEMENTED_MESSAGE = "PubChem is a read-only record store."

    def __init__(
        self,
        base_url: str = BASE_URL,
        *,
        resource_type: type | None = None,
        **kwargs: Any,
    ) -> None:
        # A CID and a lookup key are path segments of their own, never a record
        # under a collection, so the client builds every URL itself. ``Http``
        # takes the last ``base_url`` segment as the collection, which would
        # steal the ``compound`` segment, so the URL as supplied is restored.
        super().__init__(base_url, resource_type=resource_type, **kwargs)
        self.base_url = base_url.rstrip("/")
        self._resource_path = ""

    def _lookup_url(self, kind: str, value: str, operation: str) -> str:
        """Return the ``{kind}/{value}/{operation}`` URL for a lookup.

        ``kind`` is PubChem's own name for the key being looked up: ``cid``,
        ``inchikey`` or ``name``.
        """
        encoded = quote(value.strip(), safe="")
        return f"{self.base_url}/{kind}/{encoded}/{operation}"

    def _payload(self, url: str) -> Mapping[str, Any] | None:
        """Return the JSON object the endpoint at ``url`` answers with.

        A lookup that matches nothing is not an error: PubChem answers ``404``
        with a ``Fault`` payload and that is reported as ``None``. Any other
        failing status is raised.
        """
        try:
            payload = self._request_json("GET", url)
        except HttpRequestError as exc:
            if exc.status_code == 404:
                return None
            raise
        if not isinstance(payload, Mapping):
            return None
        return payload

    def _first(self, payload: Mapping[str, Any] | None, table: str, key: str) -> Mapping[str, Any]:
        """Return the first entry of ``payload[table][key]``, or an empty mapping."""
        if not isinstance(payload, Mapping):
            return {}
        container = payload.get(table)
        if not isinstance(container, Mapping):
            return {}
        entries = container.get(key)
        if not isinstance(entries, list) or not entries:
            return {}
        entry = entries[0]
        return entry if isinstance(entry, Mapping) else {}

    def _cids(self, payload: Mapping[str, Any] | None) -> list[str]:
        """Return the CIDs an ``IdentifierList`` answer names, as text."""
        if not isinstance(payload, Mapping):
            return []
        container = payload.get("IdentifierList")
        if not isinstance(container, Mapping):
            return []
        cids = container.get("CID")
        if not isinstance(cids, list):
            return []
        return [str(cid) for cid in cids if cid is not None]

    def _description(self, identifier: str) -> dict[str, Any]:
        """Return the record entry for ``identifier``, or an empty mapping."""
        return dict(
            self._first(
                self._payload(self._lookup_url("cid", identifier, "description/json")),
                "InformationList",
                "Information",
            )
        )

    def _structure(self, identifier: str) -> dict[str, Any]:
        """Return the structure identifiers the record for ``identifier`` states."""
        properties = self._first(
            self._payload(
                self._lookup_url("cid", identifier, f"property/{STRUCTURE_PROPERTIES}/json")
            ),
            "PropertyTable",
            "Properties",
        )
        structure: dict[str, Any] = {}
        inchi = properties.get("InChI")
        if inchi:
            structure["_inchi"] = str(inchi)
        inchi_key = properties.get("InChIKey")
        if inchi_key:
            structure["_inchiKey"] = str(inchi_key)
        return structure

    def _substance(self, identifier: str, record: Mapping[str, Any]) -> dict[str, Any]:
        """Build the substance JSON for ``identifier`` from its record."""
        reference_id = str(uuid4())
        reference: dict[str, Any] = {
            "id": reference_id,
            "docType": CODE_SYSTEM,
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
                    "codeSystem": CODE_SYSTEM,
                    "code": identifier,
                    "type": "PRIMARY",
                    "references": [reference_id],
                    "access": [],
                }
            ],
            "approvalID": identifier,
        }
        name = record.get("Title")
        if name:
            substance["names"] = [
                {
                    "name": str(name),
                    "type": "of",
                    "languages": ["en"],
                    "references": [reference_id],
                    "access": [],
                    "displayName": True,
                }
            ]
        structure = self._structure(identifier)
        if structure:
            structure["references"] = [reference_id]
            structure["access"] = []
            substance["structure"] = structure
            substance["substanceClass"] = "chemical"
        else:
            # A record with no structure carries only a name and a CID, which is
            # the class GSRS reserves for a substance that describes no molecule.
            substance["substanceClass"] = "concept"
        return substance

    def get(self, id: str, version: str | None = None) -> Any:
        """Return the substance the CID ``id`` describes.

        The payload is a ``dict`` unless a ``resource_type`` was supplied, in
        which case it is cast to that model. Returns ``None`` when PubChem has
        no record for the CID. ``version`` is accepted for compatibility with
        :class:`~gsrs.clients.Base` and ignored because PubChem keeps no record
        history.
        """
        identifier = (id or "").strip()
        if not identifier.isdigit() or int(identifier) < 1:
            raise ValueError("PubChem requires a positive numeric CID.")
        record = self._description(identifier)
        if not record:
            return None
        return self._cast_payload(self._substance(identifier, record))

    def search(self, query: str | None = None) -> list[str]:
        """Return the CIDs the name or key in ``query`` resolves to.

        ``query`` is whatever PubChem looks a compound up by: a trivial or
        systematic name, a CAS registry number, or an InChIKey. An InChIKey is
        addressed by its own endpoint, everything else by the name endpoint,
        which resolves a registry number as well. A blank query returns ``[]``
        without a request.
        """
        identifier = (query or "").strip()
        if not identifier:
            return []
        kind = "inchikey" if _is_inchikey(identifier) else "name"
        return self._cids(self._payload(self._lookup_url(kind, identifier, "cids/json")))

    def iterate(self, query: str | None = None) -> Iterator[Any]:
        """Yield the substance of every CID :meth:`search` resolves to.

        One query can match more than one record — a name shared by several
        compounds, or a partially specified InChIKey — so every CID is fetched
        and yielded in the order PubChem listed them.
        """
        for identifier in self.search(query):
            yield self.get(identifier)

    def save(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def edits(self, id: str) -> list[EditInfo]:
        """Raise: PubChem keeps no record history.

        A CID either exists or it does not, and there is no stored record to
        have been edited, so ``get``'s ``version`` argument is accepted and
        ignored and the history is unimplemented rather than empty.
        """
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def validate(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def approve(self, id: str) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)


def _is_inchikey(value: str) -> bool:
    """Return whether ``value`` has the shape of an InChIKey.

    An InChIKey is fourteen letters, a hyphen, ten letters, a hyphen and one
    more letter or digit. PubChem's ``inchikey`` endpoint takes a full key only,
    so a partial one is looked up by name and answers ``404`` either way.
    """
    return bool(PAT_INCHIKEY.match(value))
