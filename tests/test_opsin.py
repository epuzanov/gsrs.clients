import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients.opsin import Opsin, OpsinParseError
from gsrs.converters import CmlConverter, Converter

BENZENE_CML = """<?xml version="1.0" encoding="UTF-8"?>
<cml xmlns="http://www.xml-cml.org/schema" convention="conventions:molecular">
  <molecule id="m1">
    <name dictRef="nameDict:unknown">benzene</name>
    <atomArray>
      <atom id="a1" elementType="C" hydrogenCount="0" x2="0.0000" y2="0.0000"/>
      <atom id="a2" elementType="C" x2="-1.0000" y2="0.0000"/>
      <atom id="a3" elementType="H" x2="0.5000" y2="0.8660"/>
      <atom id="a4" elementType="O" formalCharge="-1" x2="-1.5000" y2="0.8660"/>
    </atomArray>
    <bondArray>
      <bond id="a1_a2" atomRefs2="a1 a2" order="D"/>
      <bond id="a1_a3" atomRefs2="a1 a3" order="S"/>
      <bond id="a2_a4" atomRefs2="a2 a4" order="T"/>
    </bondArray>
  </molecule>
</cml>
"""

OPSIN_FAILURE = (
    "OPSIN has failed to process the following request:\naspirin\n"
    "The reason given for this failure is as follows:\n"
    "aspirin was uninterpretable due to the following section of the name: asp"
)


class FakeResponse:
    def __init__(self, payload, status_code=200, url="https://www.ebi.ac.uk/opsin/ws/benzene.cml"):
        self._payload = payload
        self.status_code = status_code
        self.url = url
        self.headers = {"Content-Type": "application/cml"}
        self.text = payload


class FakeSession:
    """Routes OPSIN requests to a handler and records every call."""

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


def opsin_session(result=BENZENE_CML, status_code=200):
    """Session returning ``result`` for every OPSIN name lookup."""
    return FakeSession(
        lambda method, url, **kwargs: FakeResponse(result, status_code=status_code, url=url)
    )


def names_session(resolvable, unresolvable=()):
    """Session that resolves only the names in ``resolvable``.

    The name is the last path segment of the URL, without the suffix.
    """

    def handler(method, url, **kwargs):
        name = urlparse(url).path.rsplit("/", 1)[-1].removesuffix(".cml")
        if name in resolvable:
            return FakeResponse(BENZENE_CML, url=url)
        if name in unresolvable:
            return FakeResponse(OPSIN_FAILURE, status_code=404, url=url)
        raise AssertionError(f"unexpected lookup: {name}")

    return FakeSession(handler)


class NopConverter(Converter):
    """Passes payloads through untouched, to observe the raw service answer."""

    def from_target(self, payload):
        return payload

    def to_target(self, payload):
        return payload


class FakeSubstance:
    """Minimal stand-in for ``gsrs.model.ChemicalSubstance``."""

    def __init__(self, payload):
        self.payload = payload
        self.access = payload.get("access")
        self.names = payload.get("names")
        self.references = payload.get("references")
        self.structure = payload.get("structure")
        self.moieties = payload.get("moieties")

    @classmethod
    def model_validate(cls, payload):
        return cls(payload)


class OpsinClientTests(unittest.TestCase):
    def test_uses_the_webservice_path(self):
        session = opsin_session()
        client = Opsin(session=session)

        client.get("benzene")

        self.assertEqual(
            session.calls[0]["url"], "https://www.ebi.ac.uk/opsin/ws/benzene.cml"
        )

    def test_encodes_names_as_a_single_path_segment(self):
        session = opsin_session()
        client = Opsin(session=session)

        client.get("2-acetoxybenzoic acid")

        url = urlparse(session.calls[0]["url"])
        self.assertEqual(url.path, "/opsin/ws/2-acetoxybenzoic%20acid.cml")

    def test_escapes_plus_and_slash_in_names(self):
        session = opsin_session()
        client = Opsin(session=session)

        client.get("a+b/c")

        # ``+`` must not survive as a space and ``/`` must not add a segment.
        self.assertEqual(session.calls[0]["url"], "https://www.ebi.ac.uk/opsin/ws/a%2Bbc.cml")

    def test_get_returns_the_resolved_substance(self):
        client = Opsin(session=opsin_session(), resource_type=FakeSubstance)

        substance = client.get("benzene")

        self.assertIsInstance(substance, FakeSubstance)
        self.assertEqual(substance.names[0]["name"], "benzene")
        self.assertEqual(substance.names[0]["type"], "sys")
        self.assertIn(" V2000", substance.structure["molfile"])

    def test_get_returns_a_public_substance(self):
        client = Opsin(session=opsin_session(), resource_type=FakeSubstance)

        substance = client.get("benzene")

        self.assertEqual(substance.access, [])
        self.assertEqual(substance.structure["access"], [])
        self.assertEqual(substance.moieties[0]["access"], [])

    def test_get_returns_a_public_domain_release_reference(self):
        client = Opsin(session=opsin_session(), resource_type=FakeSubstance)

        notes = client.get("benzene").payload.get("notes")

        self.assertIsNone(notes)

    def test_get_attaches_a_public_domain_release_reference(self):
        client = Opsin(session=opsin_session(), resource_type=FakeSubstance)

        substance = client.get("benzene")
        reference = substance.references[0]

        self.assertTrue(reference["publicDomain"])
        self.assertEqual(reference["tags"], ["PUBLIC_DOMAIN_RELEASE"])
        self.assertEqual(reference["access"], [])
        # The name and the structure both cite the released record.
        self.assertEqual(substance.names[0]["references"], [reference["id"]])
        self.assertEqual(substance.structure["references"], [reference["id"]])

    def test_get_returns_none_for_an_uninterpretable_name(self):
        client = Opsin(session=opsin_session(OPSIN_FAILURE, status_code=404))

        self.assertIsNone(client.get("aspirin"))

    def test_get_returns_a_dict_without_a_resource_type(self):
        client = Opsin(session=opsin_session())

        payload = client.get("benzene")

        self.assertIsInstance(payload, dict)
        self.assertEqual(payload["substanceClass"], "chemical")

    def test_get_casts_when_a_resource_type_is_supplied(self):
        client = Opsin(session=opsin_session(), resource_type=FakeSubstance)

        self.assertIsInstance(client.get("benzene"), FakeSubstance)

    def test_registers_a_cml_converter_by_default(self):
        client = Opsin(session=opsin_session())

        self.assertIsInstance(client.converter, CmlConverter)
        self.assertEqual(client.converter.citation, "OPSIN")

    def test_keeps_a_caller_supplied_converter(self):
        converter = CmlConverter(citation="Mine")

        self.assertIs(Opsin(session=opsin_session(), converter=converter).converter, converter)

    def test_records_the_webservice_url_on_the_reference(self):
        client = Opsin(session=opsin_session(), resource_type=FakeSubstance)

        reference = client.get("benzene").references[0]

        self.assertEqual(reference["citation"], "OPSIN")
        self.assertEqual(
            reference["url"], "https://www.ebi.ac.uk/opsin/ws/benzene.cml"
        )

    def test_passes_the_cml_document_to_the_converter(self):
        client = Opsin(session=opsin_session(), converter=NopConverter())

        payload = client.get("benzene")

        # The converter is bypassed, so the payload is the document verbatim.
        self.assertEqual(payload, BENZENE_CML)

    def test_converts_the_document_into_a_substance(self):
        client = Opsin(session=opsin_session())

        payload = client.get("benzene")

        self.assertEqual(payload["substanceClass"], "chemical")
        self.assertIn(" V2000", payload["structure"]["molfile"])
        self.assertNotIn("notes", payload)

    def test_ignores_the_version_argument(self):
        session = opsin_session()
        client = Opsin(session=session)

        client.get("benzene", version="2")

        self.assertEqual(len(session.calls), 1)

    def test_search_returns_the_name_when_it_resolves(self):
        client = Opsin(session=opsin_session())

        self.assertEqual(client.search("benzene"), ["benzene"])

    def test_search_returns_nothing_when_the_name_does_not_resolve(self):
        client = Opsin(session=opsin_session(OPSIN_FAILURE, status_code=404))

        self.assertEqual(client.search("aspirin"), [])

    def test_search_without_a_query_skips_the_network(self):
        session = opsin_session()
        client = Opsin(session=session)

        self.assertEqual(client.search(), [])
        self.assertEqual(client.search(""), [])
        self.assertEqual(client.search("   "), [])
        self.assertEqual(session.calls, [])

    def test_iterate_yields_a_substance_for_a_single_name(self):
        client = Opsin(session=names_session({"benzene"}), resource_type=FakeSubstance)

        substances = list(client.iterate("benzene"))

        self.assertEqual(len(substances), 1)
        self.assertEqual(substances[0].names[0]["name"], "benzene")

    def test_iterate_yields_get_for_the_same_name(self):
        session = names_session({"benzene"})
        client = Opsin(session=session, resource_type=FakeSubstance)

        expected = client.get("benzene")
        actual = list(client.iterate("benzene"))[0]

        self.assertIsInstance(actual, FakeSubstance)
        # Reference ids are freshly minted per call, so compare the stable parts.
        self.assertEqual(
            (actual.names[0]["name"], actual.names[0]["type"], actual.access),
            (expected.names[0]["name"], expected.names[0]["type"], expected.access),
        )

    def test_iterate_yields_none_when_the_name_does_not_convert(self):
        client = Opsin(session=names_session(set(), unresolvable={"aspirin"}))

        self.assertEqual(list(client.iterate("aspirin")), [None])

    def test_iterate_is_lazy(self):
        session = names_session({"benzene"})
        client = Opsin(session=session)

        results = client.iterate("benzene")

        # Nothing is fetched until the iterator is consumed.
        self.assertEqual(session.calls, [])
        self.assertEqual(len(list(results)), 1)

    def test_iterate_yields_dicts_without_a_resource_type(self):
        client = Opsin(session=names_session({"benzene"}))

        substances = list(client.iterate("benzene"))

        self.assertIsInstance(substances[0], dict)
        self.assertEqual(substances[0]["substanceClass"], "chemical")

    def test_iterate_without_a_query_yields_nothing(self):
        session = opsin_session()
        client = Opsin(session=session)

        self.assertEqual(list(client.iterate()), [])
        self.assertEqual(list(client.iterate("   ")), [])
        self.assertEqual(session.calls, [])

    def test_iterate_raises_once_closed(self):
        client = Opsin(session=opsin_session())
        client.close()

        with self.assertRaises(Exception):
            list(client.iterate("benzene"))

    def test_raises_for_an_unexpected_status(self):
        client = Opsin(session=opsin_session("boom", status_code=500))

        with self.assertRaises(OpsinParseError):
            client.get("benzene")

    def test_raises_for_an_unreadable_document(self):
        client = Opsin(session=opsin_session("<html>nope</html>", status_code=200))

        with self.assertRaises(Exception):
            client.get("benzene")

    def test_rejects_an_empty_name(self):
        client = Opsin(session=opsin_session())

        with self.assertRaises(ValueError):
            client.get("   ")

    def test_raises_once_closed(self):
        client = Opsin(session=opsin_session())
        client.close()

        with self.assertRaises(Exception):
            client.get("benzene")

    def test_close_is_idempotent(self):
        session = opsin_session()
        client = Opsin(session=session)

        client.close()
        client.close()

        # A caller supplied session owns its own resources.
        self.assertEqual(session.close_calls, 0)

    def test_read_only_operations_are_unimplemented(self):
        client = Opsin(session=opsin_session())

        for call in (
            lambda: client.edits("benzene"),
            lambda: client.save({}),
            lambda: client.validate({}),
            lambda: client.approve("benzene"),
        ):
            with self.subTest(call=call):
                with self.assertRaises(NotImplementedError):
                    call()

    def test_satisfies_the_base_contract(self):
        from gsrs.clients import Base

        self.assertTrue(issubclass(Opsin, Base))
        self.assertFalse(Opsin.__abstractmethods__)


if __name__ == "__main__":
    unittest.main()
