"""EDQM client.

The `EDQM <https://www.edqm.eu/en/ph-eur-reference-standards-0>`_ knowledge base
is the European Directorate for the Quality of Medicines catalogue of
monographs. It is not a record store: a monograph is published under a number
and either exists or does not, and there is nothing to write back.
:class:`EDQM` therefore implements ``get``, ``search`` and ``iterate`` and uses
the monograph number as the identifier.

The client speaks the public search form: the base URL is
``https://extranet.edqm.eu/4DLink1/4DCGI``, a name is looked up with
``{base}/Query_SW?vSelectName=2&vContains=2&vtsubName={name}&SWTP=1&OK=Search``
and every match is linked as ``{base}/Web_View/mono/{ident}``. The search
answers an HTML page in ``ISO-8859-1`` and the monograph page answers its own
in ``UTF-8``, so both are read from the response text as reported by its
``Content-Type``.

A monograph page is a table of labelled rows. :class:`TableParser` collects the
two cells of every row into a mapping, which is how the client reads the
``Status``, the three names and the publication notes. Only a monograph whose
status is ``In use`` describes a substance; a monograph under revision or
withdrawn answers ``None``.

A `Pharmeuropa
<https://www.edqm.eu/en/pharmeuropa-international-journal>`_ note and a
supplement publication note become references of their own, and the name they
belong to cites them alongside the monograph reference, so the citation names
the volume the name was published in rather than the database it was read from.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from gsrs.exceptions import ClientError
from gsrs.responses import EditInfo

from .http import Http

__all__ = ["EDQM", "TableParser"]

#: Citation written on the reference of every substance the service describes.
CITATION = "Import Script"

#: Code system the monograph number is recorded under.
CODE_SYSTEM = "EDQM (KNOWLEDGE BASE)"

#: Document type the monograph reference is recorded under.
DOC_TYPE = "EDQM (KNOWLEDGE BASE)"

#: Tag that marks the reference as released with the public domain.
PUBLIC_DOMAIN_TAG = "PUBLIC_DOMAIN_RELEASE"

#: The status a monograph has while it describes a substance in use.
IN_USE_STATUS = "In use"

#: A monograph identifier, as the search page links it.
PAT_EDQM = re.compile(r"/4DLink1/4DCGI/Web_View/mono/([0-9]*)")


class TableParser(HTMLParser):
    """Collect the two cells of each table row into a mapping.

    A monograph page is a table whose rows pair a label with its value, so the
    page reads as ``{label: value}``. A cell's text is read as written minus
    surrounding whitespace, with the text of a nested element joined to what
    surrounds it; a cell without text counts as no value rather than an empty
    string, and a row is recorded only when it has a label and a second cell,
    which skips the layout rows the page is built from.
    """

    def __init__(self) -> None:
        super().__init__()
        self.reset()

    def reset(self) -> None:
        super().reset()
        self._dict: dict[str, Any] = {}
        self._fields: list[str | None] = []
        self._chunks: list[str] = []

    @property
    def table(self) -> dict[str, Any]:
        """The rows collected so far, as a ``label -> value`` mapping."""
        return self._dict

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "td":
            self._chunks = []
        elif tag == "tr":
            self._fields.clear()

    def handle_data(self, data: str) -> None:
        stripped = data.strip()
        if stripped:
            self._chunks.append(stripped)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td":
            self._fields.append(" ".join(self._chunks) or None)
            self._chunks = []
        elif tag == "tr" and len(self._fields) > 1 and self._fields[0]:
            label, value = self._fields[0], self._fields[1]
            # The page repeats a label for a section that is blank when the
            # monograph has nothing to show there, so a blank cell never
            # replaces a value already read for the same label.
            if value is not None or label not in self._dict:
                self._dict[label] = value


class EDQM(Http):
    """Client for the EDQM monograph catalogue.

    A monograph number is the identifier: :meth:`get` returns the public
    substance the monograph describes, :meth:`search` returns the monograph
    number a name resolves to, and :meth:`iterate` yields :meth:`get` for each
    of them. Payloads are cast to ``resource_type`` exactly as in
    :class:`~gsrs.clients.Base`, so they are plain ``dict`` objects unless a
    model class was supplied. EDQM is read-only, so ``save``, ``validate`` and
    ``approve`` raise :class:`NotImplementedError`.

    The substance is built as GSRS substance JSON here rather than by a
    converter: the service answers HTML pages that name and number the record,
    so there is no exchange format to convert out of.

    A monograph carries no structure, so the substance is a concept rather than
    a chemical. In the default simple mode it carries the monograph number and
    one name, ``Substance EDQM {ident}``, which is the name the reference
    standards catalogue uses for a monograph whose published names are not read
    yet. With ``simple_substance=False`` the monograph page itself is read and
    the English, French and Latin names it lists are recorded, each in its own
    language and citing the publication notes that name it.

    The returned substance is public at every level: an empty ``access`` list on
    the substance, on its names and on its codes, and a
    ``PUBLIC_DOMAIN_RELEASE`` reference that all of them cite.
    """

    BASE_URL = "https://extranet.edqm.eu/4DLink1/4DCGI"
    NOT_IMPLEMENTED_MESSAGE = "EDQM is a read-only monograph catalogue."
    SIMPLE_SUBSTANCE = True

    def __init__(
        self,
        base_url: str = BASE_URL,
        *,
        resource_type: type | None = None,
        simple_substance: bool = SIMPLE_SUBSTANCE,
        **kwargs: Any,
    ) -> None:
        # A monograph is addressed by its own ``Web_View`` path rather than as a
        # record under a collection, so the client builds every URL itself.
        # ``Http`` takes the last ``base_url`` segment as the collection, which
        # would steal the ``4DCGI`` segment, so the URL as supplied is restored
        # here and no collection is addressed at all.
        super().__init__(base_url, resource_type=resource_type, **kwargs)
        self.base_url = base_url.rstrip("/")
        self._resource_path = ""
        self.simple_substance = simple_substance
        self._table_parser = TableParser()

    def _monograph_url(self, identifier: str) -> str:
        """Return the URL of the monograph page for ``identifier``."""
        return f"{self.base_url}/Web_View/mono/{quote(identifier.strip(), safe='')}"

    def _search_url(self, name: str) -> str:
        """Return the URL of the search page for ``name``.

        The search form names its parameters, so the name is quoted into the
        ``vtsubName`` parameter and ``SWTP=1`` asks for a plain name search
        rather than a full-text one.
        """
        return (
            f"{self.base_url}/Query_SW?vSelectName=2&vContains=2"
            f"&vtsubName={quote(name.strip(), safe='')}&SWTP=1&OK=Search"
        )

    def _page(self, url: str) -> str:
        """Return the HTML page at ``url``, or an empty string for a miss.

        A page the service does not have answers ``404``, which is a normal
        outcome rather than an error and is reported as no content. Any other
        failing status is raised.
        """
        if self._closed:
            raise ClientError("Client is closed.")
        response = self._request("GET", url)
        if response.status_code == 404:
            return ""
        if not 200 <= response.status_code < 300:
            self._raise_for_response(response)
        return response.text or ""

    def _identifiers(self, html: str) -> list[str]:
        """Return the monograph numbers ``html`` links to, in page order."""
        identifiers: list[str] = []
        for identifier in PAT_EDQM.findall(html):
            if identifier and identifier not in identifiers:
                identifiers.append(identifier)
        return identifiers

    def _rows(self, html: str) -> dict[str, Any]:
        """Return the monograph page ``html`` as a ``label -> value`` mapping."""
        self._table_parser.reset()
        self._table_parser.feed(html)
        self._table_parser.close()
        return dict(self._table_parser.table)

    @staticmethod
    def _reference(doc_type: str, citation: str, *, public_domain: bool = False) -> dict[str, Any]:
        """Return a reference under ``doc_type`` citing ``citation``.

        ``public_domain`` marks the reference as released with the public
        domain, which is what the monograph reference states: the substance is
        public because the catalogue published the monograph.
        """
        reference: dict[str, Any] = {
            "id": str(uuid4()),
            "docType": doc_type,
            "citation": citation,
            "access": [],
        }
        if public_domain:
            reference["publicDomain"] = True
            reference["tags"] = [PUBLIC_DOMAIN_TAG]
        return reference

    def _name(
        self,
        name: str,
        language: str,
        reference_ids: list[str],
        *,
        display_name: bool = False,
    ) -> dict[str, Any]:
        """Return a name entry in ``language`` citing ``reference_ids``."""
        entry: dict[str, Any] = {
            "name": name,
            "type": "cn",
            "languages": [language],
            "references": list(reference_ids),
            "access": [],
        }
        if display_name:
            entry["displayName"] = True
        return entry

    def _published_references(
        self,
        rows: Mapping[str, Any],
        doc_types: Mapping[str, str],
        reference_ids: list[str],
        substance: dict[str, Any],
    ) -> list[str]:
        """Add a reference for each publication note in ``rows`` and cite it.

        ``doc_types`` maps a row label to the document type the note is recorded
        under, so the volume a name was published in is named by the reference
        that carries it and the citation is the note as the page states it. Each
        note becomes a reference of its own, appended to the substance, and the
        ids of the references the name cites are returned.
        """
        ids = list(reference_ids)
        for label, doc_type in doc_types.items():
            note = rows.get(label)
            if not note:
                continue
            reference = self._reference(doc_type, str(note))
            substance["references"].append(reference)
            if reference["id"] not in ids:
                ids.append(reference["id"])
        return ids

    def _substance(self, identifier: str, rows: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Build the substance JSON for ``identifier``.

        ``rows`` is the parsed monograph page, which is what the names and their
        publication notes are read from. In simple mode it is ``None`` and the
        substance carries the generated EDQM name only.
        """
        reference = self._reference(DOC_TYPE, CITATION, public_domain=True)
        reference_id = reference["id"]
        substance: dict[str, Any] = {
            "substanceClass": "concept",
            "access": [],
            "references": [reference],
            "codes": [
                {
                    "codeSystem": CODE_SYSTEM,
                    "code": identifier,
                    "type": "PRIMARY",
                    "url": self._monograph_url(identifier),
                    "references": [reference_id],
                    "access": [],
                }
            ],
            "approvalID": identifier,
        }
        if rows is None:
            substance["names"] = [
                self._name(
                    f"Substance EDQM {identifier}",
                    "en",
                    [reference_id],
                    display_name=True,
                )
            ]
            return substance

        english = rows.get("English Name")
        if english:
            ids = self._published_references(
                rows,
                {
                    "Pharmeuropa": "PHARMEUROPA",
                    "Published in English Supplement": "EP",
                    "Last published in English": "EP",
                },
                [reference_id],
                substance,
            )
            substance["names"] = [
                self._name(english, "en", ids, display_name=True),
            ]
        french = rows.get("French Name")
        if french:
            ids = self._published_references(
                rows,
                {
                    "Published in French Supplement": "EP",
                    "Last published in French": "EP",
                },
                [reference_id],
                substance,
            )
            substance.setdefault("names", []).append(self._name(french, "fr", ids))
        latin = rows.get("Latin Name")
        if latin:
            substance.setdefault("names", []).append(
                self._name(latin, "la", [reference_id])
            )
        return substance

    def get(self, id: str, version: str | None = None) -> Any:
        """Return the substance the monograph ``id`` describes.

        The payload is a ``dict`` unless a ``resource_type`` was supplied, in
        which case it is cast to that model. Returns ``None`` when the catalogue
        has no monograph for the number, or when the monograph is not
        ``In use`` and so describes no substance yet. ``version`` is accepted
        for compatibility with :class:`~gsrs.clients.Base` and ignored because
        the catalogue keeps no record history.
        """
        identifier = (id or "").strip()
        if not identifier:
            raise ValueError("EDQM requires a non-empty monograph number.")
        html = self._page(self._monograph_url(identifier))
        if not html:
            return None
        if self.simple_substance:
            # The generated name needs nothing from the page, but the page is
            # still what tells an existing monograph from a missing number.
            return self._cast_payload(self._substance(identifier))
        rows = self._rows(html)
        if rows.get("Status") != IN_USE_STATUS:
            return None
        return self._cast_payload(self._substance(identifier, rows))

    def search(self, query: str | None = None) -> list[str]:
        """Return the monograph number the name ``query`` resolves to.

        The search form is a name search, so ``query`` is a monograph name
        rather than an identifier. A name that matches more than one monograph
        is not resolved: the client cannot tell which of them a caller meant, so
        it reports no match rather than a guess. A blank query returns ``[]``
        without a request.
        """
        name = (query or "").strip()
        if not name:
            return []
        identifiers = self._identifiers(self._page(self._search_url(name)))
        return identifiers if len(identifiers) == 1 else []

    def iterate(self, query: str | None = None) -> Iterator[Any]:
        """Yield the substance the monograph number :meth:`search` resolves to.

        A name resolves to at most one monograph, so the iterator yields exactly
        what :meth:`get` returns for the number ``query`` resolves to, and
        nothing when it resolves to none.
        """
        for identifier in self.search(query):
            yield self.get(identifier)

    def save(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def edits(self, id: str) -> list[EditInfo]:
        """Raise: the EDQM catalogue keeps no record history.

        A monograph either exists or it does not, and there is no stored record
        to have been edited, so ``get``'s ``version`` argument is accepted and
        ignored and the history is unimplemented rather than empty.
        """
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def validate(self, obj: Any) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)

    def approve(self, id: str) -> Any:
        raise NotImplementedError(self.NOT_IMPLEMENTED_MESSAGE)
