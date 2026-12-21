import json
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients.pubchem import PubChem
from gsrs.exceptions import ClientError, HttpRequestError

DESCRIPTION = {
    "InformationList": {
        "Information": [
            {"CID": 2244, "Title": "Aspirin"},
            {
                "CID": 2244,
                "Description": "Aspirin can cause developmental toxicity.",
                "DescriptionSourceName": "OEHHA",
            },
        ]
    }
}

PROPERTIES = {
    "PropertyTable": {
        "Properties": [
            {
                "CID": 2244,
                "InChI": "InChI=1S/C9H8O4/c1-6(10)13-8-5-3-2-4-7(8)9(11)12/h2-5H,1H3,(H,11,12)",
                "InChIKey": "BSYNRYMUTXBXSQ-UHFFFAOYSA-N",
            }
        ]
    }
}

CIDS = {"IdentifierList": {"CID": [2244]}}
NO_CIDS = {"IdentifierList": {"CID": []}}

FAULT = {
    "Fault": {
        "Code": "PUGREST.NotFound",
        "Message": "No description found for the given CID(s)",
    }
}


class FakeResponse:
    def __init__(self, payload, status_code=200, url="https://pubchem.ncbi.nlm.nih.gov/"):
        self._payload = payload
        self.status_code = status_code
        self.url = url
        self.headers = {"Content-Type": "application/json"}
        self.text = payload if isinstance(payload, str) else json.dumps(payload)
        self.cookies = {}

    def json(self):
        return self._payload


class FakeSession:
    """Routes PubChem requests to a handler and records every call."""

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


def pubchem_session(record=DESCRIPTION, properties=PROPERTIES, cids=CIDS, status_code=200):
    """Session answering every PubChem operation from the given payloads."""

    def handler(method, url, **kwargs):
        if "/property/" in url:
            return FakeResponse(properties, status_code=status_code, url=url)
        if url.endswith("/cids/json"):
            return FakeResponse(cids, status_code=status_code, url=url)
        return FakeResponse(record, status_code=status_code, url=url)

    return FakeSession(handler)


def missing_session():
    """Session that answers every PubChem lookup with ``404`` and a fault."""

    return FakeSession(
        lambda method, url, **kwargs: FakeResponse(FAULT, status_code=404, url=url)
    )


class FakeSubstance:
    """Minimal stand-in for ``gsrs.model.ChemicalSubstance``."""

    def __init__(self, payload):
        self.payload = payload
        self.access = payload.get("access")
        self.names = payload.get("names")
        self.references = payload.get("references")
        self.codes = payload.get("codes")
        self.structure = payload.get("structure")
        self.substance_class = payload.get("substanceClass")

    @classmethod
    def model_validate(cls, payload):
        return cls(payload)


class PubChemClientTests(unittest.TestCase):
    def test_addresses_the_compound_endpoint(self):
        session = pubchem_session()
        client = PubChem(session=session)

        client.get("2244")

        self.assertEqual(
            session.calls[0]["url"],
            "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/2244/description/json",
        )

    def test_reads_the_inchi_and_inchi_key(self):
        session = pubchem_session()
        client = PubChem(session=session)

        client.get("2244")

        self.assertEqual(
            session.calls[1]["url"],
            "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/2244"
            "/property/InChI,InChIKey/json",
        )

    def test_get_returns_a_chemical_substance(self):
        client = PubChem(session=pubchem_session(), resource_type=FakeSubstance)

        substance = client.get("2244")

        self.assertIsInstance(substance, FakeSubstance)
        self.assertEqual(substance.substance_class, "chemical")
        self.assertEqual(substance.names[0]["name"], "Aspirin")
        self.assertEqual(substance.names[0]["type"], "of")
        self.assertEqual(
            substance.structure["_inchiKey"], "BSYNRYMUTXBXSQ-UHFFFAOYSA-N"
        )

    def test_get_records_the_cid_as_a_code(self):
        client = PubChem(session=pubchem_session(), resource_type=FakeSubstance)

        code = client.get("2244").codes[0]

        self.assertEqual(code["codeSystem"], "PUBCHEM")
        self.assertEqual(code["code"], "2244")
        self.assertEqual(code["type"], "PRIMARY")

    def test_get_returns_a_public_substance(self):
        client = PubChem(session=pubchem_session(), resource_type=FakeSubstance)

        substance = client.get("2244")

        self.assertEqual(substance.access, [])
        self.assertEqual(substance.names[0]["access"], [])
        self.assertEqual(substance.codes[0]["access"], [])
        self.assertEqual(substance.structure["access"], [])

    def test_get_attaches_a_public_domain_release_reference(self):
        client = PubChem(session=pubchem_session(), resource_type=FakeSubstance)

        substance = client.get("2244")
        reference = substance.references[0]

        self.assertTrue(reference["publicDomain"])
        self.assertEqual(reference["tags"], ["PUBLIC_DOMAIN_RELEASE"])
        self.assertEqual(reference["access"], [])
        # The name, the code and the structure all cite the released record.
        self.assertEqual(substance.names[0]["references"], [reference["id"]])
        self.assertEqual(substance.codes[0]["references"], [reference["id"]])
        self.assertEqual(substance.structure["references"], [reference["id"]])

    def test_get_is_a_concept_without_a_structure(self):
        client = PubChem(session=pubchem_session(properties={"PropertyTable": {"Properties": []}}))

        payload = client.get("2244")

        self.assertEqual(payload["substanceClass"], "concept")
        self.assertNotIn("structure", payload)

    def test_get_returns_none_when_pubchem_has_no_record(self):
        client = PubChem(session=missing_session())

        self.assertIsNone(client.get("999999999"))

    def test_get_returns_a_dict_without_a_resource_type(self):
        client = PubChem(session=pubchem_session())

        payload = client.get("2244")

        self.assertIsInstance(payload, dict)
        self.assertEqual(payload["approvalID"], "2244")

    def test_get_casts_when_a_resource_type_is_supplied(self):
        client = PubChem(session=pubchem_session(), resource_type=FakeSubstance)

        self.assertIsInstance(client.get("2244"), FakeSubstance)

    def test_rejects_a_non_numeric_cid(self):
        session = pubchem_session()
        client = PubChem(session=session)

        for identifier in ("", "   ", "aspirin", "0", "-5"):
            with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                client.get(identifier)
        self.assertEqual(session.calls, [])

    def test_ignores_the_version_argument(self):
        session = pubchem_session()
        client = PubChem(session=session)

        client.get("2244", version="2")

        self.assertEqual(len(session.calls), 2)

    def test_raises_for_an_unexpected_status(self):
        client = PubChem(session=pubchem_session(record="boom", status_code=500))

        with self.assertRaises(HttpRequestError):
            client.get("2244")

    def test_search_resolves_a_name(self):
        session = pubchem_session()
        client = PubChem(session=session)

        self.assertEqual(client.search("aspirin"), ["2244"])
        self.assertEqual(
            session.calls[0]["url"],
            "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/aspirin/cids/json",
        )

    def test_search_resolves_a_cas_registry_number_as_a_name(self):
        session = pubchem_session()
        client = PubChem(session=session)

        client.search("50-78-2")

        self.assertIn("/name/50-78-2/cids/json", session.calls[0]["url"])

    def test_search_addresses_an_inchi_key_by_its_own_endpoint(self):
        session = pubchem_session()
        client = PubChem(session=session)

        client.search("BSYNRYMUTXBXSQ-UHFFFAOYSA-N")

        self.assertIn(
            "/inchikey/BSYNRYMUTXBXSQ-UHFFFAOYSA-N/cids/json", session.calls[0]["url"]
        )

    def test_search_encodes_the_query_as_a_single_path_segment(self):
        session = pubchem_session()
        client = PubChem(session=session)

        client.search("2 acetoxy/benzoic acid")

        url = urlparse(session.calls[0]["url"])
        self.assertEqual(
            url.path,
            "/rest/pug/compound/name/2%20acetoxy%2Fbenzoic%20acid/cids/json",
        )

    def test_search_returns_nothing_when_the_lookup_misses(self):
        client = PubChem(session=missing_session())

        self.assertEqual(client.search("zzznotachemicalzzz"), [])

    def test_search_without_a_query_skips_the_network(self):
        session = pubchem_session()
        client = PubChem(session=session)

        self.assertEqual(client.search(), [])
        self.assertEqual(client.search(""), [])
        self.assertEqual(client.search("   "), [])
        self.assertEqual(session.calls, [])

    def test_search_returns_every_cid_a_lookup_matches(self):
        client = PubChem(session=pubchem_session(cids={"IdentifierList": {"CID": [11, 22]}}))

        self.assertEqual(client.search("aspirin"), ["11", "22"])

    def test_iterate_fetches_every_match(self):
        session = pubchem_session(cids={"IdentifierList": {"CID": [2244]}})
        client = PubChem(session=session, resource_type=FakeSubstance)

        substances = list(client.iterate("aspirin"))

        self.assertEqual(len(substances), 1)
        self.assertEqual(substances[0].names[0]["name"], "Aspirin")
        self.assertEqual(len(session.calls), 3)

    def test_iterate_is_lazy(self):
        session = pubchem_session()
        client = PubChem(session=session)

        results = client.iterate("aspirin")

        # Nothing is fetched until the iterator is consumed.
        self.assertEqual(session.calls, [])
        self.assertEqual(len(list(results)), 1)

    def test_iterate_yields_dicts_without_a_resource_type(self):
        client = PubChem(session=pubchem_session())

        substances = list(client.iterate("aspirin"))

        self.assertIsInstance(substances[0], dict)
        self.assertEqual(substances[0]["substanceClass"], "chemical")

    def test_iterate_without_a_query_yields_nothing(self):
        session = pubchem_session()
        client = PubChem(session=session)

        self.assertEqual(list(client.iterate()), [])
        self.assertEqual(session.calls, [])

    def test_raises_once_closed(self):
        client = PubChem(session=pubchem_session())
        client.close()

        with self.assertRaises(ClientError):
            client.get("2244")

    def test_close_is_idempotent(self):
        session = pubchem_session()
        client = PubChem(session=session)

        client.close()
        client.close()

        # A caller supplied session owns its own resources.
        self.assertEqual(session.close_calls, 0)

    def test_read_only_operations_are_unimplemented(self):
        client = PubChem(session=pubchem_session())

        for call in (
            lambda: client.edits("2244"),
            lambda: client.save({}),
            lambda: client.validate({}),
            lambda: client.approve("2244"),
        ):
            with self.subTest(call=call), self.assertRaises(NotImplementedError):
                call()

    def test_satisfies_the_base_contract(self):
        from gsrs.clients import Base

        self.assertTrue(issubclass(PubChem, Base))
        self.assertFalse(PubChem.__abstractmethods__)


if __name__ == "__main__":
    unittest.main()
