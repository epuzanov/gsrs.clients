"""Tests for the FHIR ``SubstanceDefinition`` client."""

import json
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients.fhir import FHIR_JSON, FHIR_RESOURCE_TYPE, Fhir
from gsrs.clients.http import Http
from gsrs.converters import (
    ConversionError,
    Converter,
    XsltConverter,
)
from gsrs.exceptions import ApiResponseError, ClientError
from gsrs.responses import ValidationMessage, ValidationResponse

BASE_URL = "https://example.test/fhir/SubstanceDefinition"

#: Directory the stylesheets that ship with the package are installed in.
STYLESHEET_DIRECTORY = ROOT / "gsrs" / "converters" / "templates"


def fhir_converter():
    """A converter over the bundled FHIR stylesheets.

    :class:`~gsrs.converters.XsltConverter` carries no format of its own, so a
    test that renders a real ``SubstanceDefinition`` names the pair here.
    """
    return XsltConverter(
        export_stylesheet=STYLESHEET_DIRECTORY / "export-substance-gsrs-fhir-json.xsl",
        import_stylesheet=STYLESHEET_DIRECTORY / "import-substance-gsrs-fhir-json.xsl",
    )


#: A ``SubstanceDefinition`` as a server would answer with. The client only
#: moves it in and out of the converter, so a few identifying fields are enough
#: for the request-shape tests.
RESOURCE = {
    "resourceType": FHIR_RESOURCE_TYPE,
    "id": "01000000-0000-0000-0000-000000000001",
    "status": "active",
}

MOLFILE = "\n  CML\n\n  2  1  0  0  0  0  0  0  0  0999 V2000\n  1  2  1  0\nM  END\n"

#: A ``_history`` answer as a FHIR server really sends one, with the ``request``
#: and ``response`` members that describe how each version came about.
HISTORY_BUNDLE = {
    "resourceType": "Bundle",
    "id": "d7d41f26-7ec2-4456-b52d-4fa04acebba0",
    "meta": {"lastUpdated": "2026-11-12T08:31:19.213-05:00"},
    "type": "history",
    "total": 1,
    "link": [
        {
            "relation": "self",
            "url": "https://hapi.fhir.org/baseR5/SubstanceDefinition/"
            "substance1/_history",
        }
    ],
    "entry": [
        {
            "fullUrl": "https://hapi.fhir.org/baseR5/SubstanceDefinition/"
            "substance1",
            "resource": {
                "resourceType": FHIR_RESOURCE_TYPE,
                "id": "substance1",
                "meta": {
                    "versionId": "1",
                    "lastUpdated": "2026-09-25T15:00:40.833-04:00",
                    "source": "#pFSyH4Q3T6B0qJ2j",
                },
                "manufacturer": [
                    {"reference": "Organization/substance-manufacturer"}
                ],
                "name": [{"name": "Stelbatolol"}],
            },
            "request": {
                "method": "POST",
                "url": "SubstanceDefinition/substance1/_history/1",
            },
            "response": {"status": "201 Created", "etag": 'W/"1"'},
        }
    ],
}

#: The resource type a server contains the authoring facts under.
PROVENANCE_TYPE = "Provenance"

#: A ``Provenance`` as a server really sends one into ``contained``: the
#: ``reason`` is the edit's comment and the agent's ``who`` its editor. That
#: ``who`` is an ``identifier`` rather than a ``display``, which is how the EMA
#: profile names the author.
PROVENANCE = {
    "resourceType": PROVENANCE_TYPE,
    "target": [{"reference": "#"}],
    "occurredDateTime": "2024-10-08T15:36:57+02:00",
    "recorded": "2024-10-08T15:37:23.377+02:00",
    "reason": [{"text": "Data modification(s)"}],
    "agent": [
        {
            "role": [
                {
                    "coding": [
                        {
                            "system": "http://terminology.hl7.org/"
                            "CodeSystem/provenance-participant-type",
                            "code": "author",
                        }
                    ]
                }
            ],
            "who": {
                "identifier": {
                    "system": "http://ema.europa.eu/OMS",
                    "value": "ORG-100013412",
                }
            },
        }
    ],
}

#: An ``OperationOutcome`` as a server really answers ``$validate`` with: the
#: issue reports a failed constraint as a warning, naming the message on both an
#: extension and a ``coding``, and stating where it applies.
OPERATION_OUTCOME = {
    "resourceType": "OperationOutcome",
    "text": {
        "status": "generated",
        "div": '<div xmlns="http://www.w3.org/1999/xhtml"><p>Narrative</p></div>',
    },
    "issue": [
        {
            "extension": [
                {
                    "url": "http://hl7.org/fhir/StructureDefinition/"
                    "operationoutcome-issue-line",
                    "valueInteger": 1,
                },
                {
                    "url": "http://hl7.org/fhir/StructureDefinition/"
                    "operationoutcome-issue-col",
                    "valueInteger": 140,
                },
                {
                    "url": "http://hl7.org/fhir/StructureDefinition/"
                    "operationoutcome-message-id",
                    "valueString": "http://hl7.org/fhir/StructureDefinition/"
                    "DomainResource#dom-6",
                },
            ],
            "severity": "warning",
            "code": "processing",
            "details": {
                "coding": [
                    {
                        "system": "http://hl7.org/fhir/java-core-messageId",
                        "code": "http://hl7.org/fhir/StructureDefinition/"
                        "DomainResource#dom-6",
                    }
                ]
            },
            "diagnostics": "Constraint failed: dom-6: 'A resource should have "
            'narrative for robust management\' (defined in '
            "http://hl7.org/fhir/StructureDefinition/DomainResource) "
            "(Best Practice Recommendation)",
            "location": ["SubstanceDefinition", "Line[1] Col[140]"],
            "expression": ["SubstanceDefinition"],
        }
    ],
}

#: A chemical substance that survives a round trip through both stylesheets.
ASPIRIN = {
    "substanceClass": "chemical",
    "uuid": "01000000-0000-0000-0000-000000000001",
    "version": "1",
    "approvalID": "ABC123",
    "created": 1600000000000,
    "lastEdited": 1600000001000,
    "names": [
        {
            "uuid": "n1",
            "name": "aspirin",
            "type": "sys",
            "displayName": True,
            "languages": ["en"],
        }
    ],
    "codes": [{"uuid": "c1", "codeSystem": "CAS", "code": "50-78-2"}],
    "structure": {
        "formula": "C9H8O4",
        "mwt": 180.16,
        "smiles": "CC(=O)Oc1ccccc1C(=O)O",
        "molfile": MOLFILE,
    },
    "moieties": [
        {
            "uuid": "m1",
            "role": "PARENT",
            "formula": "C9H8O4",
            "countAmount": {"average": 1},
        }
    ],
    "references": [
        {
            "uuid": "r1",
            "citation": "Aspirin",
            "publicDomain": True,
            "tags": ["PUBLIC_DOMAIN_RELEASE"],
            "access": [],
        }
    ],
    "properties": [{"name": "Boiling Point", "value": {"average": 140, "units": "C"}}],
    "notes": [{"note": "a note"}],
}


#: The bundled stylesheets need a real XSLT 3.0 processor, and ``saxonche`` is
#: a hard dependency of the package, so every test here runs against it.


class PassthroughConverter(Converter):
    """Converter that records what it is handed and changes nothing.

    The request-shape tests do not care what a ``SubstanceDefinition`` looks
    like, only that the client routed the payload through the converter, so
    replacing the XSLT processor with this keeps them independent of
    ``saxonche``.
    """

    def __init__(self):
        self.from_target_calls = []
        self.to_target_calls = []

    def from_target(self, payload):
        self.from_target_calls.append(payload)
        return payload

    def to_target(self, payload):
        self.to_target_calls.append(payload)
        return payload


class ListConverter(PassthroughConverter):
    """Converter that renders something that is not a resource."""

    def to_target(self, payload):
        self.to_target_calls.append(payload)
        return [payload]


class FakeResponse:
    def __init__(self, payload, status_code=200, url=BASE_URL):
        self._payload = payload
        self.status_code = status_code
        self.url = url
        self.headers = {"Content-Type": FHIR_JSON}
        self.text = payload if isinstance(payload, str) else json.dumps(payload)


class FakeSession:
    """Routes requests to a handler and records every call."""

    def __init__(self, handler):
        self._handler = handler
        self.calls = []
        self.close_calls = 0

    def request(self, method, url, *, headers=None, data=None, timeout=None):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers or {},
                "data": data,
                "timeout": timeout,
            }
        )
        return self._handler(method, url, headers=headers or {})

    def close(self):
        self.close_calls += 1


def resource_session(payload=RESOURCE):
    """Session answering every request with ``payload``."""
    return FakeSession(
        lambda method, url, **kwargs: FakeResponse(payload, url=url)
    )


def bundle_session(*pages):
    """Session answering a Bundle per URL, in the order the client asks.

    Each page is a Bundle; the next link is the following URL in ``links``.
    """
    remaining = list(pages)

    def handle(method, url, **kwargs):
        return FakeResponse(remaining.pop(0), url=url)

    return FakeSession(handle)


def bundle(*resources, links=()):
    """Return a Bundle holding ``resources`` and the given ``links``."""
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "entry": [{"resource": resource} for resource in resources],
        "link": list(links),
    }


def next_link(url):
    return {"relation": "next", "url": url}


def body_of(call):
    """Return the JSON body a recorded call sent."""
    return json.loads(call["data"].decode("utf-8"))


class FhirContractTests(unittest.TestCase):
    def test_is_an_http_client(self):
        self.assertTrue(issubclass(Fhir, Http))

    def test_reads_the_collection_from_base_url(self):
        client = Fhir(BASE_URL, session=FakeSession(lambda *a, **k: None))
        self.assertEqual(client._resource_path, "SubstanceDefinition")
        self.assertEqual(client._resource_url(), BASE_URL)

    def test_defaults_to_a_converter_over_the_bundled_stylesheets(self):
        from gsrs.clients.fhir import _default_converter

        client = Fhir(BASE_URL, session=FakeSession(lambda *a, **k: None))

        self.assertIsInstance(client.converter, XsltConverter)
        self.assertIs(client.converter, _default_converter())

    def test_keeps_a_caller_supplied_converter(self):
        converter = PassthroughConverter()
        client = Fhir(BASE_URL, converter=converter, session=FakeSession(lambda *a, **k: None))
        self.assertIs(client.converter, converter)

    def test_another_resource_type_is_named_in_the_url(self):
        client = Fhir(
            "https://example.test/fhir/Medication",
            session=FakeSession(lambda *a, **k: None),
        )
        self.assertEqual(client._resource_path, "Medication")
        self.assertEqual(
            client._resource_url("abc"),
            "https://example.test/fhir/Medication/abc",
        )

    def test_asks_for_fhir_json(self):
        session = resource_session()
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.get("abc")
        self.assertEqual(session.calls[0]["headers"]["Accept"], FHIR_JSON)

    def test_id_field_is_not_guessed(self):
        # ``SubstanceDefinition.id`` is the resource identifier, but nothing here
        # resolves it, so the client leaves ``id_field`` unset rather than
        # claiming a GSRS field name.
        client = Fhir(BASE_URL, session=FakeSession(lambda *a, **k: None))
        self.assertIsNone(client.id_field)


class FhirResourceTypeCastTests(unittest.TestCase):
    class Stub:
        def __init__(self, data=None):
            self.data = data

        @classmethod
        def model_validate(cls, payload):
            return cls(data=payload)

    def test_casts_the_converted_payload(self):
        session = resource_session()
        client = Fhir(
            BASE_URL,
            resource_type=self.Stub,
            converter=PassthroughConverter(),
            session=session,
        )
        result = client.get("abc")
        self.assertIsInstance(result, self.Stub)
        self.assertEqual(result.data["id"], RESOURCE["id"])


class FhirGetTests(unittest.TestCase):
    def get_client(self, payload=RESOURCE):
        converter = PassthroughConverter()
        session = resource_session(payload)
        return Fhir(BASE_URL, converter=converter, session=session), session, converter

    def test_reads_the_resource_url(self):
        client, session, _ = self.get_client()
        client.get("abc")
        self.assertEqual(session.calls[0]["method"], "GET")
        self.assertEqual(
            urlparse(session.calls[0]["url"]).path,
            "/fhir/SubstanceDefinition/abc",
        )

    def test_reads_a_version_from_the_history_endpoint(self):
        client, session, _ = self.get_client()
        client.get("abc", version="2")
        self.assertEqual(
            urlparse(session.calls[0]["url"]).path,
            "/fhir/SubstanceDefinition/abc/_history/2",
        )

    def test_quotes_an_identifier(self):
        client, session, _ = self.get_client()
        client.get("a/b")
        path = urlparse(session.calls[0]["url"]).path
        self.assertEqual(path, "/fhir/SubstanceDefinition/a%2Fb")

    def test_converts_the_answer(self):
        client, _, converter = self.get_client()
        result = client.get("abc")
        self.assertEqual(converter.from_target_calls, [RESOURCE])
        self.assertEqual(result, RESOURCE)

    def test_rejects_an_answer_that_is_not_a_resource(self):
        client, _, _ = self.get_client(payload=[RESOURCE])
        with self.assertRaises(ApiResponseError):
            client.get("abc")

    def test_raises_when_the_server_reports_a_failure(self):
        session = FakeSession(
            lambda method, url, **kwargs: FakeResponse(
                {"resourceType": "OperationOutcome"}, status_code=404, url=url
            )
        )
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        from gsrs.exceptions import HttpRequestError

        with self.assertRaises(HttpRequestError):
            client.get("abc")

    def test_refuses_a_closed_client(self):
        client, _, _ = self.get_client()
        client.close()
        with self.assertRaises(ClientError):
            client.get("abc")


class FhirEditsTests(unittest.TestCase):
    def get_client(self, *pages):
        session = bundle_session(*pages)
        return Fhir(BASE_URL, converter=PassthroughConverter(), session=session), session

    @staticmethod
    def history_entry(version, updated):
        return {
            "resource": {
                "resourceType": FHIR_RESOURCE_TYPE,
                "id": "abc",
                "meta": {"versionId": version, "lastUpdated": updated},
            }
        }

    @staticmethod
    def history(*entries, links=()):
        return {
            "resourceType": "Bundle",
            "type": "history",
            "entry": list(entries),
            "link": list(links),
        }

    def test_reads_the_history_endpoint(self):
        client, session = self.get_client(self.history())
        client.edits("abc")
        self.assertEqual(session.calls[0]["method"], "GET")
        self.assertEqual(
            urlparse(session.calls[0]["url"]).path,
            "/fhir/SubstanceDefinition/abc/_history",
        )

    def test_reads_each_entry_as_an_edit(self):
        client, _ = self.get_client(
            self.history(
                self.history_entry("1", "2024-01-01T00:00:00Z"),
                self.history_entry("2", "2024-02-01T00:00:00Z"),
            )
        )

        edits = client.edits("abc")

        self.assertEqual([entry.version for entry in edits], ["1", "2"])
        self.assertEqual(edits[0].created.year, 2024)
        self.assertEqual(edits[1].created.month, 2)

    def test_reads_every_page_of_the_history(self):
        client, session = self.get_client(
            self.history(
                self.history_entry("1", "2024-01-01T00:00:00Z"),
                links=(next_link("https://example.test/fhir/SubstanceDefinition/abc/_history?page=2"),),
            ),
            self.history(self.history_entry("2", "2024-02-01T00:00:00Z")),
        )

        edits = client.edits("abc")

        self.assertEqual([entry.version for entry in edits], ["1", "2"])
        self.assertEqual(len(session.calls), 2)

    def test_reports_a_version_that_was_never_timestamped(self):
        # A history entry is still a version even when the server dates it
        # nowhere, so the missing moment leaves ``created`` unset.
        entry = self.history_entry("1", None)
        del entry["resource"]["meta"]["lastUpdated"]
        client, _ = self.get_client(self.history(entry))

        edits = client.edits("abc")

        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0].version, "1")
        self.assertIsNone(edits[0].created)

    def test_rejects_an_entry_without_a_version(self):
        entry = self.history_entry("1", "2024-01-01T00:00:00Z")
        del entry["resource"]["meta"]["versionId"]
        client, _ = self.get_client(self.history(entry))

        with self.assertRaisesRegex(ApiResponseError, "versionId"):
            client.edits("abc")

    def test_reads_the_whole_entry_a_server_sends(self):
        # A real answer carries more than the resource: the request that made
        # the version and the response it got. Reading those must not change
        # what the version and its moment come out as.
        session = bundle_session(HISTORY_BUNDLE)
        client = Fhir(
            "https://hapi.fhir.org/baseR5/SubstanceDefinition",
            converter=PassthroughConverter(),
            session=session,
        )

        edits = client.edits("substance1")

        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0].version, "1")
        self.assertEqual(
            edits[0].created.isoformat(),
            "2026-09-25T15:00:40.833000-04:00",
        )
        self.assertEqual(
            urlparse(session.calls[0]["url"]).path,
            "/baseR5/SubstanceDefinition/substance1/_history",
        )

    def test_names_the_record_each_entry_is_an_edit_of(self):
        # ``refid`` is the resource's own ``id`` and ``kind`` its own
        # ``resourceType``, which is what a caller reads off a GSRS entry too.
        client, _ = self.get_client(HISTORY_BUNDLE)

        entry = client.edits("substance1")[0]

        self.assertEqual(entry.refid, "substance1")
        self.assertEqual(entry.kind, FHIR_RESOURCE_TYPE)

    def test_reads_the_kind_from_the_resource_not_the_url(self):
        # The type a FHIR entry states is authoritative, so it is reported even
        # when ``base_url`` names no resource collection at all — a bare host
        # leaves the client with the host as its path, which is not a type.
        session = bundle_session(HISTORY_BUNDLE)
        client = Fhir(
            "https://hapi.fhir.org",
            converter=PassthroughConverter(),
            session=session,
        )

        entry = client.edits("substance1")[0]

        self.assertEqual(client._resource_path, "hapi.fhir.org")
        self.assertEqual(entry.kind, FHIR_RESOURCE_TYPE)

    def test_leaves_the_editor_unset_when_no_provenance_is_contained(self):
        # FHIR keeps no edit record of its own, so a history read from a plain
        # server reports neither an editor nor a comment.
        client, _ = self.get_client(HISTORY_BUNDLE)

        entry = client.edits("substance1")[0]

        self.assertIsNone(entry.editor)
        self.assertIsNone(entry.comments)

    def test_reads_the_editor_and_comment_from_a_contained_provenance(self):
        entry = self.history_entry("1", "2024-01-01T00:00:00Z")
        entry["resource"]["contained"] = [PROVENANCE]
        client, _ = self.get_client(self.history(entry))

        edit = client.edits("abc")[0]

        self.assertEqual(edit.editor, "ORG-100013412")
        self.assertEqual(edit.comments, "Data modification(s)")

    def test_ignores_other_contained_resources(self):
        # ``contained`` holds the attached documents too, so the Provenance is
        # found by its type rather than by being the only entry.
        entry = self.history_entry("1", "2024-01-01T00:00:00Z")
        entry["resource"]["contained"] = [
            {"resourceType": "DocumentReference", "id": "doc1"},
            PROVENANCE,
        ]
        client, _ = self.get_client(self.history(entry))

        edit = client.edits("abc")[0]

        self.assertEqual(edit.editor, "ORG-100013412")
        self.assertEqual(edit.comments, "Data modification(s)")

    def test_prefers_a_display_over_an_identifier(self):
        # ``who`` is a Reference, so a ``display`` is what it reads as; the
        # ``identifier`` is the fallback for a server that gives no display.
        entry = self.history_entry("1", "2024-01-01T00:00:00Z")
        entry["resource"]["contained"] = [
            {
                "resourceType": PROVENANCE_TYPE,
                "agent": [
                    {
                        "who": {
                            "display": "USER.NAME@ORGANIZATION.COM",
                            "identifier": {
                                "system": "http://ema.europa.eu/OMS",
                                "value": "ORG-100013412",
                            },
                        }
                    }
                ],
            }
        ]
        client, _ = self.get_client(self.history(entry))

        edit = client.edits("abc")[0]

        self.assertEqual(edit.editor, "USER.NAME@ORGANIZATION.COM")

    def test_names_the_editor_by_identifier_when_no_display_is_given(self):
        # A server may identify the author only by an ``identifier``, which is
        # all there is to report in place of a ``display``.
        entry = self.history_entry("1", "2024-01-01T00:00:00Z")
        entry["resource"]["contained"] = [
            {
                "resourceType": PROVENANCE_TYPE,
                "agent": [
                    {
                        "who": {
                            "identifier": {
                                "system": "http://ema.europa.eu/OMS",
                                "value": "ORG-100013412",
                            }
                        }
                    }
                ],
            }
        ]
        client, _ = self.get_client(self.history(entry))

        edit = client.edits("abc")[0]

        self.assertEqual(edit.editor, "ORG-100013412")
        self.assertIsNone(edit.comments)

    def test_reports_no_comment_when_the_provenance_gives_none(self):
        entry = self.history_entry("1", "2024-01-01T00:00:00Z")
        entry["resource"]["contained"] = [
            {"resourceType": PROVENANCE_TYPE, "agent": [{"who": {"display": "someone"}}]}
        ]
        client, _ = self.get_client(self.history(entry))

        edit = client.edits("abc")[0]

        self.assertEqual(edit.editor, "someone")
        self.assertIsNone(edit.comments)

    def test_reads_a_version_deleted_later_from_its_request(self):
        # FHIR reports a deletion as an entry with a ``DELETE`` request and no
        # resource, so the version has to be read from the URL it names.
        entry = {
            "request": {
                "method": "DELETE",
                "url": "SubstanceDefinition/abc/_history/3",
            },
            "response": {
                "status": "204 No Content",
                "etag": 'W/"3"',
                "lastModified": "2024-03-01T00:00:00Z",
            },
        }
        client, _ = self.get_client(self.history(entry))

        edits = client.edits("abc")

        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0].version, "3")
        self.assertEqual(edits[0].created.year, 2024)
        self.assertEqual(edits[0].created.month, 3)

    def test_names_a_deleted_edits_record_from_its_request(self):
        # The entry carries no resource, so both the record and its type are
        # only in the URL: ``{type}/{id}/_history/{vid}``.
        entry = {
            "request": {
                "method": "DELETE",
                "url": "SubstanceDefinition/abc/_history/3",
            },
            "response": {"status": "204 No Content"},
        }
        client, _ = self.get_client(self.history(entry))

        edits = client.edits("abc")

        self.assertEqual(edits[0].refid, "abc")
        self.assertEqual(edits[0].kind, FHIR_RESOURCE_TYPE)

    def test_reads_a_deleted_edits_moment_from_its_response(self):
        entry = {
            "request": {
                "method": "DELETE",
                "url": "SubstanceDefinition/abc/_history/3",
            },
            "response": {"status": "204 No Content"},
        }
        client, _ = self.get_client(self.history(entry))

        edits = client.edits("abc")

        self.assertEqual(edits[0].version, "3")
        self.assertIsNone(edits[0].created)

    def test_rejects_a_deleted_entry_with_no_version_to_read(self):
        entry = {"response": {"status": "204 No Content"}}
        client, _ = self.get_client(self.history(entry))

        with self.assertRaisesRegex(ApiResponseError, "versionId"):
            client.edits("abc")

    def test_rejects_an_answer_that_is_not_a_bundle(self):
        client, _ = self.get_client([{"resource": {}}])

        with self.assertRaises(ApiResponseError):
            client.edits("abc")

    def test_returns_no_edits_for_an_empty_history(self):
        client, _ = self.get_client(self.history())

        self.assertEqual(client.edits("abc"), [])

    def test_refuses_a_closed_client(self):
        client, _ = self.get_client(self.history())
        client.close()

        with self.assertRaises(ClientError):
            client.edits("abc")


class FhirSearchTests(unittest.TestCase):
    def test_lists_the_collection_without_a_query(self):
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.search()
        self.assertEqual(session.calls[0]["url"], BASE_URL)

    def test_appends_the_query_verbatim(self):
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.search("name=aspirin&_count=10")
        self.assertEqual(
            session.calls[0]["url"],
            f"{BASE_URL}?name=aspirin&_count=10",
        )

    def test_keeps_fhir_search_punctuation(self):
        # ``:`` and ``,`` carry meaning in FHIR search, so the query cannot be
        # parsed and re-encoded without changing it.
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.search("code=http://loinc.org|1234-5&_include=SubstanceDefinition:code")
        self.assertEqual(
            session.calls[0]["url"],
            f"{BASE_URL}?code=http://loinc.org|1234-5"
            "&_include=SubstanceDefinition:code",
        )

    def test_drops_a_leading_question_mark(self):
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.search("?name=aspirin")
        self.assertEqual(
            session.calls[0]["url"],
            f"{BASE_URL}?name=aspirin",
        )

    def test_returns_the_identifiers(self):
        second = dict(RESOURCE, id="second")
        session = bundle_session(bundle(RESOURCE, second))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertEqual(client.search(), [RESOURCE["id"], "second"])

    def test_returns_no_identifiers_for_an_empty_bundle(self):
        session = bundle_session(bundle())
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertEqual(client.search(), [])

    def test_reads_every_page(self):
        next_url = f"{BASE_URL}?_page=2"
        second = dict(RESOURCE, id="second")
        session = bundle_session(
            bundle(RESOURCE, links=[next_link(next_url)]),
            bundle(second),
        )
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertEqual(client.search(), [RESOURCE["id"], "second"])
        self.assertEqual(session.calls[1]["url"], next_url)

    def test_stops_when_the_next_link_repeats(self):
        url = BASE_URL
        session = bundle_session(
            bundle(RESOURCE, links=[next_link(url)]),
            bundle(RESOURCE, links=[next_link(url)]),
        )
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertEqual(client.search(), [RESOURCE["id"]])
        self.assertEqual(len(session.calls), 1)

    def test_ignores_a_bundle_link_with_no_url(self):
        session = bundle_session(
            bundle(RESOURCE, links=[{"relation": "next"}, {"relation": "self"}])
        )
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertEqual(client.search(), [RESOURCE["id"]])
        self.assertEqual(len(session.calls), 1)

    def test_rejects_a_resource_without_an_identifier(self):
        session = bundle_session(bundle({"resourceType": FHIR_RESOURCE_TYPE}))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        with self.assertRaises(ApiResponseError):
            client.search()

    def test_rejects_an_answer_that_is_not_a_bundle(self):
        session = resource_session(payload=[RESOURCE])
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        with self.assertRaises(ApiResponseError):
            client.search()

    def test_skips_an_entry_without_a_resource(self):
        page = {
            "resourceType": "Bundle",
            "entry": [{"fullUrl": "urn:uuid:1"}, {"resource": RESOURCE}],
        }
        session = bundle_session(page)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertEqual(client.search(), [RESOURCE["id"]])

    def test_refuses_a_closed_client(self):
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.close()
        with self.assertRaises(ClientError):
            client.search()


class FhirIterateTests(unittest.TestCase):
    def test_yields_every_resource(self):
        second = dict(RESOURCE, id="second")
        session = bundle_session(bundle(RESOURCE, second))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertEqual(list(client.iterate()), [RESOURCE, second])

    def test_yields_converted_resources(self):
        converter = PassthroughConverter()
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=converter, session=session)
        self.assertEqual(list(client.iterate("name=aspirin")), [RESOURCE])
        self.assertEqual(converter.from_target_calls, [RESOURCE])

    def test_is_lazy(self):
        converter = PassthroughConverter()
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=converter, session=session)
        resources = client.iterate()
        self.assertEqual(session.calls, [])
        next(resources)
        self.assertEqual(len(session.calls), 1)

    def test_refuses_a_closed_client(self):
        session = bundle_session(bundle(RESOURCE))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.close()
        with self.assertRaises(ClientError):
            next(client.iterate())


class FhirSaveTests(unittest.TestCase):
    def test_posts_a_resource_without_an_identifier(self):
        payload = {"resourceType": FHIR_RESOURCE_TYPE, "status": "active"}
        session = resource_session(payload)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.save(payload)
        call = session.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], f"{BASE_URL}")
        self.assertEqual(body_of(call), payload)

    def test_puts_a_resource_with_an_identifier(self):
        session = resource_session(RESOURCE)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.save(RESOURCE)
        call = session.calls[0]
        self.assertEqual(call["method"], "PUT")
        self.assertEqual(call["url"], f"{BASE_URL}/{RESOURCE['id']}")

    def test_sends_the_resource_media_type(self):
        session = resource_session(RESOURCE)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.save(RESOURCE)
        self.assertEqual(session.calls[0]["headers"]["Content-Type"], FHIR_JSON)

    def test_converts_the_substance_on_the_way_out(self):
        converter = PassthroughConverter()
        session = resource_session(RESOURCE)
        client = Fhir(BASE_URL, converter=converter, session=session)
        client.save(RESOURCE)
        self.assertEqual(converter.to_target_calls, [RESOURCE])

    def test_converts_the_answer_back(self):
        converter = PassthroughConverter()
        saved = dict(RESOURCE, status="active")
        session = resource_session(saved)
        client = Fhir(BASE_URL, converter=converter, session=session)
        self.assertEqual(client.save(RESOURCE), saved)
        self.assertEqual(converter.from_target_calls, [saved])

    def test_returns_none_when_the_server_answers_with_nothing(self):
        session = FakeSession(lambda method, url, **kwargs: FakeResponse("", url=url))
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertIsNone(client.save(RESOURCE))

    def test_rejects_a_converter_that_renders_something_else(self):
        session = resource_session(RESOURCE)
        client = Fhir(BASE_URL, converter=ListConverter(), session=session)
        with self.assertRaises(ConversionError):
            client.save(RESOURCE)

    def test_refuses_a_closed_client(self):
        session = resource_session(RESOURCE)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.close()
        with self.assertRaises(ClientError):
            client.save(RESOURCE)


class FhirValidateTests(unittest.TestCase):
    def test_posts_to_the_validate_operation(self):
        outcome = {"resourceType": "OperationOutcome", "issue": []}
        session = resource_session(outcome)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.validate(RESOURCE)
        call = session.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], f"{BASE_URL}/$validate")
        self.assertEqual(body_of(call), RESOURCE)
        self.assertEqual(call["headers"]["Content-Type"], FHIR_JSON)

    def test_reads_the_issues_as_messages(self):
        session = resource_session(OPERATION_OUTCOME)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        result = client.validate(RESOURCE)
        self.assertIsInstance(result, ValidationResponse)
        self.assertEqual(len(result.messages), 1)
        message = result.messages[0]
        self.assertIsInstance(message, ValidationMessage)
        self.assertEqual(message.discriminator, "OperationOutcome")
        self.assertEqual(message.message, OPERATION_OUTCOME["issue"][0]["diagnostics"])
        self.assertEqual(message.messageType, "WARNING")
        self.assertEqual(
            message.messageId,
            "http://hl7.org/fhir/StructureDefinition/DomainResource#dom-6",
        )

    def test_a_warning_alone_is_not_a_failure(self):
        # A warning is a recommendation, which FHIR servers raise for a resource
        # they accepted, so the resource is reported as valid.
        session = resource_session(OPERATION_OUTCOME)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        self.assertTrue(client.validate(RESOURCE).valid)

    def test_an_error_makes_the_resource_invalid(self):
        outcome = {
            "resourceType": "OperationOutcome",
            "issue": [{"severity": "error", "code": "invalid", "diagnostics": "No."}],
        }
        session = resource_session(outcome)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        result = client.validate(RESOURCE)
        self.assertFalse(result.valid)
        self.assertEqual(result.messages[0].messageType, "ERROR")
        self.assertEqual(result.messages[0].message, "No.")

    def test_an_outcome_without_issues_is_valid(self):
        outcome = {"resourceType": "OperationOutcome", "issue": []}
        session = resource_session(outcome)
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        result = client.validate(RESOURCE)
        self.assertTrue(result.valid)
        self.assertEqual(result.messages, [])

    def test_reads_an_outcome_that_omits_its_issues(self):
        session = resource_session({"resourceType": "OperationOutcome"})
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        result = client.validate(RESOURCE)
        self.assertTrue(result.valid)
        self.assertEqual(result.messages, [])

    def test_reads_an_outcome_without_a_session(self):
        # The mapping is a static method, so an outcome already in hand — a
        # stored response, say — is read without a client or a request.
        result = Fhir.from_operation_outcome(OPERATION_OUTCOME)
        self.assertIsInstance(result, ValidationResponse)
        self.assertEqual(len(result.messages), 1)

    def test_refuses_a_payload_that_is_not_an_outcome(self):
        with self.assertRaises(ApiResponseError):
            Fhir.from_operation_outcome({"issue": []})

    def test_rejects_a_converter_that_renders_something_else(self):
        session = resource_session({"resourceType": "OperationOutcome"})
        client = Fhir(BASE_URL, converter=ListConverter(), session=session)
        with self.assertRaises(ConversionError):
            client.validate(RESOURCE)

    def test_refuses_a_closed_client(self):
        session = resource_session({"resourceType": "OperationOutcome"})
        client = Fhir(BASE_URL, converter=PassthroughConverter(), session=session)
        client.close()
        with self.assertRaises(ClientError):
            client.validate(RESOURCE)


class FhirApproveTests(unittest.TestCase):
    def test_has_no_approval_operation(self):
        client = Fhir(BASE_URL, session=FakeSession(lambda *a, **k: None))
        with self.assertRaises(NotImplementedError):
            client.approve("abc")

    def test_explains_why(self):
        client = Fhir(BASE_URL, session=FakeSession(lambda *a, **k: None))
        self.assertEqual(client.NOT_IMPLEMENTED_MESSAGE, "FHIR has no approval operation.")


class FhirEndToEndTests(unittest.TestCase):
    """The client against a real server answer."""

    def server_document(self):
        return fhir_converter().to_target(ASPIRIN)

    def test_get_returns_a_substance(self):
        document = self.server_document()
        session = resource_session(document)
        client = Fhir(BASE_URL, session=session)
        substance = client.get(document["id"])
        self.assertEqual(substance["substanceClass"], "chemical")
        self.assertEqual(substance["uuid"], ASPIRIN["uuid"])

    def test_get_reads_the_names_through_the_converter(self):
        document = self.server_document()
        client = Fhir(BASE_URL, session=resource_session(document))
        substance = client.get(document["id"])
        self.assertEqual([name["name"] for name in substance["names"]], ["aspirin"])

    def test_iterate_converts_every_resource(self):
        document = self.server_document()
        client = Fhir(BASE_URL, session=bundle_session(bundle(document)))
        substances = list(client.iterate())
        self.assertEqual(len(substances), 1)
        self.assertEqual(substances[0]["substanceClass"], "chemical")

    def test_save_renders_a_substance_definition(self):
        document = self.server_document()
        session = resource_session(document)
        client = Fhir(BASE_URL, session=session)
        client.save(ASPIRIN)
        sent = body_of(session.calls[0])
        self.assertEqual(sent["resourceType"], FHIR_RESOURCE_TYPE)
        self.assertEqual(sent["id"], ASPIRIN["uuid"])

    def test_save_posts_a_substance_without_a_uuid(self):
        document = self.server_document()
        new = {key: value for key, value in ASPIRIN.items() if key != "uuid"}
        session = resource_session(document)
        client = Fhir(BASE_URL, session=session)
        client.save(new)
        self.assertEqual(session.calls[0]["method"], "POST")

    def test_the_whole_round_trip_holds(self):
        document = self.server_document()
        client = Fhir(BASE_URL, session=resource_session(document))
        substance = client.get(document["id"])
        again = client.converter.to_target(substance)
        self.assertEqual(again, document)

    def test_a_minimal_substance_survives_the_round_trip(self):
        # A substance that carries only the fields a caller filled in must not
        # be turned away by a stylesheet that expects every section.
        minimal = {
            "substanceClass": "chemical",
            "uuid": "01000000-0000-0000-0000-000000000003",
            "names": [{"uuid": "n1", "name": "aspirin", "type": "sys"}],
            "structure": {"formula": "C9H8O4", "mwt": 180.16, "molfile": MOLFILE},
        }
        client = Fhir(BASE_URL)
        document = client.converter.to_target(minimal)
        client.close()

        client = Fhir(BASE_URL, session=resource_session(document))
        substance = client.get(minimal["uuid"])

        self.assertEqual(substance["substanceClass"], "chemical")
        self.assertEqual(substance["uuid"], minimal["uuid"])
        self.assertEqual([name["name"] for name in substance["names"]], ["aspirin"])
        self.assertEqual(substance["structure"]["mwt"], 180.16)


if __name__ == "__main__":
    unittest.main()
