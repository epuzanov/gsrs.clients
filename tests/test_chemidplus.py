import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients.chemidplus import ChemIDPlus
from gsrs.exceptions import ClientError, HttpRequestError

MOLFILE = (
    "\n  -OPSIN-  01232610452D\n\n"
    "  4  3  0  0  0  0  0  0  0  0999 V2000\n"
    "    0.0000    0.0000    0.0000 C   0  0\n"
    "M  END\n"
)

SUMMARY = {
    "results": [
        {
            "summary": {
                "rn": "50-78-2",
                "na": "Aspirin",
            }
        }
    ]
}

MOL = {
    "results": [
        {
            "summary": {"rn": "50-78-2", "na": "Aspirin"},
            "structureDetails": {"m": MOLFILE},
        }
    ]
}

UNII_RESULTS = {"results": [{"summary": {"rn": "50-78-2", "na": "Aspirin"}}]}


class FakeResponse:
    def __init__(self, payload, status_code=200, url="https://chem.nlm.nih.gov/api"):
        self._payload = payload
        self.status_code = status_code
        self.url = url
        self.headers = {"Content-Type": "application/json"}
        self.text = payload if isinstance(payload, str) else json.dumps(payload)
        self.cookies = {}

    def json(self):
        return self._payload


class FakeSession:
    """Routes ChemIDPlus requests to a handler and records every call."""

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


def chemidplus_session(summary=SUMMARY, mol=MOL, status_code=200):
    """Session answering the summary and MOL requests from the given payloads."""

    def handler(method, url, **kwargs):
        if "data=mol" in url:
            return FakeResponse(mol, status_code=status_code, url=url)
        return FakeResponse(summary, status_code=status_code, url=url)

    return FakeSession(handler)


def missing_session():
    """Session that answers every ChemIDPlus lookup with ``404``."""

    return FakeSession(
        lambda method, url, **kwargs: FakeResponse({"error": "not found"}, status_code=404, url=url)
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


class ChemIDPlusClientTests(unittest.TestCase):
    def test_addresses_the_registry_number_endpoint(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        client.get("50-78-2")

        self.assertEqual(
            session.calls[0]["url"],
            "https://chem.nlm.nih.gov/api/data/rn/equals/50-78-2",
        )

    def test_requests_the_mol_file_for_the_structure(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        client.get("50-78-2")

        self.assertEqual(
            session.calls[1]["url"],
            "https://chem.nlm.nih.gov/api/data/rn/equals/50-78-2?data=mol",
        )

    def test_get_returns_a_chemical_substance(self):
        client = ChemIDPlus(session=chemidplus_session(), resource_type=FakeSubstance)

        substance = client.get("50-78-2")

        self.assertIsInstance(substance, FakeSubstance)
        self.assertEqual(substance.substance_class, "chemical")
        self.assertEqual(substance.names[0]["name"], "Aspirin")
        self.assertEqual(substance.names[0]["type"], "of")
        self.assertEqual(substance.structure["molfile"], MOLFILE)

    def test_get_records_the_registry_number_as_a_code(self):
        client = ChemIDPlus(session=chemidplus_session(), resource_type=FakeSubstance)

        code = client.get("50-78-2").codes[0]

        self.assertEqual(code["codeSystem"], "CAS")
        self.assertEqual(code["code"], "50-78-2")
        self.assertEqual(code["type"], "PRIMARY")

    def test_get_returns_a_public_substance(self):
        client = ChemIDPlus(session=chemidplus_session(), resource_type=FakeSubstance)

        substance = client.get("50-78-2")

        self.assertEqual(substance.access, [])
        self.assertEqual(substance.names[0]["access"], [])
        self.assertEqual(substance.codes[0]["access"], [])
        self.assertEqual(substance.structure["access"], [])

    def test_get_attaches_a_public_domain_release_reference(self):
        client = ChemIDPlus(session=chemidplus_session(), resource_type=FakeSubstance)

        substance = client.get("50-78-2")
        reference = substance.references[0]

        self.assertTrue(reference["publicDomain"])
        self.assertEqual(reference["tags"], ["PUBLIC_DOMAIN_RELEASE"])
        self.assertEqual(reference["access"], [])
        # The name, the code and the structure all cite the released record.
        self.assertEqual(substance.names[0]["references"], [reference["id"]])
        self.assertEqual(substance.codes[0]["references"], [reference["id"]])
        self.assertEqual(substance.structure["references"], [reference["id"]])

    def test_get_is_a_concept_without_a_molfile(self):
        client = ChemIDPlus(session=chemidplus_session(mol={"results": []}))

        payload = client.get("50-78-2")

        self.assertEqual(payload["substanceClass"], "concept")
        self.assertNotIn("structure", payload)

    def test_get_returns_none_when_the_service_has_no_record(self):
        client = ChemIDPlus(session=missing_session())

        self.assertIsNone(client.get("50-78-2"))

    def test_get_returns_none_when_the_result_list_is_empty(self):
        client = ChemIDPlus(session=chemidplus_session(summary={"results": []}, mol={"results": []}))

        self.assertIsNone(client.get("50-78-2"))

    def test_get_returns_a_dict_without_a_resource_type(self):
        client = ChemIDPlus(session=chemidplus_session())

        payload = client.get("50-78-2")

        self.assertIsInstance(payload, dict)
        self.assertEqual(payload["approvalID"], "50-78-2")

    def test_get_casts_when_a_resource_type_is_supplied(self):
        client = ChemIDPlus(session=chemidplus_session(), resource_type=FakeSubstance)

        self.assertIsInstance(client.get("50-78-2"), FakeSubstance)

    def test_rejects_an_empty_registry_number(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        with self.assertRaises(ValueError):
            client.get("   ")
        self.assertEqual(session.calls, [])

    def test_ignores_the_version_argument(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        client.get("50-78-2", version="2")

        self.assertEqual(len(session.calls), 2)

    def test_raises_for_an_unexpected_status(self):
        client = ChemIDPlus(session=chemidplus_session(summary="boom", status_code=500))

        with self.assertRaises(HttpRequestError):
            client.get("50-78-2")

    def test_search_confirms_a_registry_number(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        self.assertEqual(client.search("50-78-2"), ["50-78-2"])
        self.assertEqual(
            session.calls[0]["url"],
            "https://chem.nlm.nih.gov/api/data/rn/equals/50-78-2?data=id",
        )

    def test_search_returns_nothing_for_an_unknown_registry_number(self):
        client = ChemIDPlus(session=missing_session())

        self.assertEqual(client.search("50-78-2"), [])

    def test_search_resolves_a_unii_to_its_registry_number(self):
        session = chemidplus_session(summary=UNII_RESULTS)
        client = ChemIDPlus(session=session)

        self.assertEqual(client.search("R16CO5Y76E"), ["50-78-2"])
        self.assertIn("/data/unii/equals/R16CO5Y76E", session.calls[0]["url"])

    def test_search_resolves_an_inchi_key_to_its_registry_number(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        self.assertEqual(client.search("BSYNRYMUTXBXSQ-UHFFFAOYSA-N"), ["50-78-2"])
        self.assertIn(
            "/data/ik/equals/BSYNRYMUTXBXSQ-UHFFFAOYSA-N", session.calls[0]["url"]
        )

    def test_search_returns_nothing_for_an_unknown_unii(self):
        client = ChemIDPlus(session=missing_session())

        self.assertEqual(client.search("R16CO5Y76E"), [])

    def test_search_returns_nothing_for_a_name(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        # ChemIDPlus is addressed by identifier, so a name is not looked up.
        self.assertEqual(client.search("aspirin"), [])
        self.assertEqual(session.calls, [])

    def test_search_without_a_query_skips_the_network(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        self.assertEqual(client.search(), [])
        self.assertEqual(client.search(""), [])
        self.assertEqual(client.search("   "), [])
        self.assertEqual(session.calls, [])

    def test_search_returns_each_registry_number_once(self):
        results = {"results": [{"summary": {"rn": "50-78-2"}}, {"summary": {"rn": "50-78-2"}}]}
        client = ChemIDPlus(session=chemidplus_session(summary=results))

        self.assertEqual(client.search("R16CO5Y76E"), ["50-78-2"])

    def test_iterate_yields_the_resolved_substance(self):
        client = ChemIDPlus(session=chemidplus_session(), resource_type=FakeSubstance)

        substances = list(client.iterate("50-78-2"))

        self.assertEqual(len(substances), 1)
        self.assertEqual(substances[0].names[0]["name"], "Aspirin")

    def test_iterate_is_lazy(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        results = client.iterate("50-78-2")

        # Nothing is fetched until the iterator is consumed.
        self.assertEqual(session.calls, [])
        self.assertEqual(len(list(results)), 1)

    def test_iterate_yields_dicts_without_a_resource_type(self):
        client = ChemIDPlus(session=chemidplus_session())

        substances = list(client.iterate("50-78-2"))

        self.assertIsInstance(substances[0], dict)
        self.assertEqual(substances[0]["substanceClass"], "chemical")

    def test_iterate_without_a_query_yields_nothing(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        self.assertEqual(list(client.iterate()), [])
        self.assertEqual(session.calls, [])

    def test_iterate_skips_a_number_whose_record_is_missing(self):
        client = ChemIDPlus(session=missing_session())

        self.assertEqual(list(client.iterate("50-78-2")), [])

    def test_raises_once_closed(self):
        client = ChemIDPlus(session=chemidplus_session())
        client.close()

        with self.assertRaises(ClientError):
            client.get("50-78-2")

    def test_close_is_idempotent(self):
        session = chemidplus_session()
        client = ChemIDPlus(session=session)

        client.close()
        client.close()

        # A caller supplied session owns its own resources.
        self.assertEqual(session.close_calls, 0)

    def test_read_only_operations_are_unimplemented(self):
        client = ChemIDPlus(session=chemidplus_session())

        for call in (
            lambda: client.edits("50-78-2"),
            lambda: client.save({}),
            lambda: client.validate({}),
            lambda: client.approve("50-78-2"),
        ):
            with self.subTest(call=call), self.assertRaises(NotImplementedError):
                call()

    def test_satisfies_the_base_contract(self):
        from gsrs.clients import Base

        self.assertTrue(issubclass(ChemIDPlus, Base))
        self.assertFalse(ChemIDPlus.__abstractmethods__)


if __name__ == "__main__":
    unittest.main()
