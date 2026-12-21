import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients.edqm import CODE_SYSTEM, DOC_TYPE, EDQM, TableParser
from gsrs.exceptions import ClientError, HttpRequestError

SEARCH_ONE = """<html><body>
<table><tr><td>
  <a href="/4DLink1/4DCGI/Web_View/mono/49">Paracetamol</a>
</td></tr></table>
</body></html>
"""

SEARCH_TWO = """<html><body>
<table>
  <tr><td><a href="/4DLink1/4DCGI/Web_View/mono/49">Paracetamol</a></td></tr>
  <tr><td><a href="/4DLink1/4DCGI/Web_View/mono/177">Glucose, liquid</a></td></tr>
</table>
</body></html>
"""

SEARCH_NONE = """<html><body>
<table><tr><td><span class="txtdate">No record matching your search query was found!</span></td></tr></table>
</body></html>
"""

MONOGRAPH = """<html><body>
<table>
  <tr><td>Status</td><td>In use</td></tr>
  <tr><td>Monograph Number</td><td>00049</td></tr>
  <tr><td>English Name</td><td>Paracetamol</td></tr>
  <tr><td>French Name</td><td>Parac&eacute;tamol</td></tr>
  <tr><td>Latin Name</td><td>Paracetamolum</td></tr>
  <tr><td>Pinyin Name</td><td></td></tr>
  <tr><td>Pharmeuropa</td><td>32.4</td></tr>
  <tr><td>Published in English Supplement</td><td>10.7</td></tr>
  <tr><td>Published in French Supplement</td><td>10.7</td></tr>
  <tr><td>Layout</td></tr>
  <tr><td></td><td>Stray</td></tr>
</table>
</body></html>
"""

MONOGRAPH_NOT_IN_USE = """<html><body>
<table>
  <tr><td>Status</td><td>Revision</td></tr>
  <tr><td>English Name</td><td>Paracetamol</td></tr>
</table>
</body></html>
"""

MONOGRAPH_NO_NAMES = """<html><body>
<table>
  <tr><td>Status</td><td>In use</td></tr>
  <tr><td>Monograph Number</td><td>00049</td></tr>
</table>
</body></html>
"""

MONOGRAPH_LAST_PUBLISHED = """<html><body>
<table>
  <tr><td>Status</td><td>In use</td></tr>
  <tr><td>English Name</td><td>Paracetamol</td></tr>
  <tr><td>French Name</td><td>Parac&eacute;tamol</td></tr>
  <tr><td>Pharmeuropa</td><td>32.1</td></tr>
  <tr><td>Last published in English</td><td>10.7</td></tr>
  <tr><td>Last published in French</td><td>10.7</td></tr>
  <tr><td>Pharmeuropa</td><td></td></tr>
</table>
</body></html>
"""


class FakeResponse:
    def __init__(self, payload, status_code=200, url="https://extranet.edqm.eu/"):
        self._payload = payload
        self.status_code = status_code
        self.url = url
        self.headers = {"Content-Type": "text/html; charset=ISO-8859-1"}
        self.text = payload
        self.cookies = {}


class FakeSession:
    """Routes EDQM requests to a handler and records every call."""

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


def edqm_session(monograph=MONOGRAPH, search=SEARCH_ONE, status_code=200):
    """Session answering search and monograph requests from the given pages."""

    def handler(method, url, **kwargs):
        if "/Query_SW" in url:
            return FakeResponse(search, status_code=status_code, url=url)
        return FakeResponse(monograph, status_code=status_code, url=url)

    return FakeSession(handler)


def missing_session():
    """Session that answers every EDQM page with ``404``."""

    return FakeSession(
        lambda method, url, **kwargs: FakeResponse("not found", status_code=404, url=url)
    )


class FakeSubstance:
    """Minimal stand-in for ``gsrs.model.Substance``."""

    def __init__(self, payload):
        self.payload = payload
        self.access = payload.get("access")
        self.names = payload.get("names")
        self.references = payload.get("references")
        self.codes = payload.get("codes")
        self.substance_class = payload.get("substanceClass")

    @classmethod
    def model_validate(cls, payload):
        return cls(payload)


class TableParserTests(unittest.TestCase):
    def parse(self, html):
        parser = TableParser()
        parser.feed(html)
        parser.close()
        return parser.table

    def test_collects_label_value_rows(self):
        table = self.parse("<table><tr><td>Status</td><td>In use</td></tr></table>")

        self.assertEqual(table, {"Status": "In use"})

    def test_keeps_the_text_of_nested_elements(self):
        table = self.parse("<table><tr><td>Status</td><td><b>In <i>use</i></b></td></tr></table>")

        self.assertEqual(table, {"Status": "In use"})

    def test_records_an_empty_cell_as_no_value(self):
        table = self.parse("<table><tr><td>Pinyin Name</td><td></td></tr></table>")

        self.assertEqual(table, {"Pinyin Name": None})

    def test_skips_a_row_with_a_single_cell(self):
        table = self.parse("<table><tr><td>Layout</td></tr></table>")

        self.assertEqual(table, {})

    def test_skips_a_row_without_a_label(self):
        table = self.parse("<table><tr><td></td><td>Stray</td></tr></table>")

        self.assertEqual(table, {})

    def test_reads_every_row_of_a_page(self):
        table = self.parse(MONOGRAPH)

        self.assertEqual(table["Status"], "In use")
        self.assertEqual(table["English Name"], "Paracetamol")
        self.assertNotIn("Layout", table)

    def test_a_blank_cell_does_not_overwrite_a_value(self):
        table = self.parse(
            "<table><tr><td>Pharmeuropa</td><td>32.1</td></tr>"
            "<tr><td>Pharmeuropa</td><td></td></tr></table>"
        )

        self.assertEqual(table, {"Pharmeuropa": "32.1"})

    def test_a_later_value_does_replace_an_earlier_one(self):
        table = self.parse(
            "<table><tr><td>Pharmeuropa</td><td>32.1</td></tr>"
            "<tr><td>Pharmeuropa</td><td>32.2</td></tr></table>"
        )

        self.assertEqual(table, {"Pharmeuropa": "32.2"})


class EDQMClientTests(unittest.TestCase):
    def test_addresses_the_monograph_page(self):
        session = edqm_session()
        client = EDQM(session=session)

        client.get("49")

        self.assertEqual(
            session.calls[0]["url"],
            "https://extranet.edqm.eu/4DLink1/4DCGI/Web_View/mono/49",
        )

    def test_get_returns_a_public_concept_substance(self):
        client = EDQM(session=edqm_session(), resource_type=FakeSubstance)

        substance = client.get("49")

        self.assertIsInstance(substance, FakeSubstance)
        self.assertEqual(substance.substance_class, "concept")
        self.assertEqual(substance.access, [])
        self.assertEqual(substance.names[0]["name"], "Substance EDQM 49")

    def test_get_records_the_monograph_number_as_a_code(self):
        client = EDQM(session=edqm_session(), resource_type=FakeSubstance)

        code = client.get("49").codes[0]

        self.assertEqual(code["codeSystem"], CODE_SYSTEM)
        self.assertEqual(code["code"], "49")
        self.assertEqual(code["type"], "PRIMARY")
        self.assertEqual(
            code["url"], "https://extranet.edqm.eu/4DLink1/4DCGI/Web_View/mono/49"
        )
        self.assertEqual(code["access"], [])

    def test_get_attaches_a_public_domain_release_reference(self):
        client = EDQM(session=edqm_session(), resource_type=FakeSubstance)

        substance = client.get("49")
        reference = substance.references[0]

        self.assertEqual(reference["docType"], DOC_TYPE)
        self.assertEqual(reference["citation"], "Import Script")
        self.assertTrue(reference["publicDomain"])
        self.assertEqual(reference["tags"], ["PUBLIC_DOMAIN_RELEASE"])
        self.assertEqual(reference["access"], [])
        # The name and the code both cite the released record.
        self.assertEqual(substance.names[0]["references"], [reference["id"]])
        self.assertEqual(substance.codes[0]["references"], [reference["id"]])

    def test_get_names_a_simple_substance_after_the_monograph(self):
        client = EDQM(session=edqm_session(), resource_type=FakeSubstance)

        name = client.get("49").names[0]

        self.assertEqual(name["name"], "Substance EDQM 49")
        self.assertEqual(name["type"], "cn")
        self.assertEqual(name["languages"], ["en"])
        self.assertTrue(name["displayName"])
        self.assertEqual(name["access"], [])

    def test_get_returns_none_when_the_monograph_is_missing(self):
        client = EDQM(session=missing_session())

        self.assertIsNone(client.get("49"))

    def test_get_returns_a_dict_without_a_resource_type(self):
        client = EDQM(session=edqm_session())

        payload = client.get("49")

        self.assertIsInstance(payload, dict)
        self.assertEqual(payload["approvalID"], "49")

    def test_get_casts_when_a_resource_type_is_supplied(self):
        client = EDQM(session=edqm_session(), resource_type=FakeSubstance)

        self.assertIsInstance(client.get("49"), FakeSubstance)

    def test_rejects_an_empty_monograph_number(self):
        session = edqm_session()
        client = EDQM(session=session)

        with self.assertRaises(ValueError):
            client.get("   ")
        self.assertEqual(session.calls, [])

    def test_ignores_the_version_argument(self):
        session = edqm_session()
        client = EDQM(session=session)

        client.get("49", version="2")

        self.assertEqual(len(session.calls), 1)

    def test_raises_for_an_unexpected_status(self):
        client = EDQM(session=edqm_session(monograph="boom", status_code=500))

        with self.assertRaises(HttpRequestError):
            client.get("49")


class EDQMFullSubstanceTests(unittest.TestCase):
    def full_client(self, monograph=MONOGRAPH, **kwargs):
        return EDQM(
            session=edqm_session(monograph=monograph),
            simple_substance=False,
            resource_type=FakeSubstance,
            **kwargs,
        )

    def test_reads_the_english_name(self):
        substance = self.full_client().get("49")

        name = substance.names[0]

        self.assertEqual(name["name"], "Paracetamol")
        self.assertEqual(name["languages"], ["en"])
        self.assertTrue(name["displayName"])

    def test_reads_the_french_and_latin_names(self):
        substance = self.full_client().get("49")

        self.assertEqual(
            [(name["name"], name["languages"][0]) for name in substance.names],
            [
                ("Paracetamol", "en"),
                ("Paracétamol", "fr"),
                ("Paracetamolum", "la"),
            ],
        )

    def test_records_the_pharmeuropa_note_as_a_reference(self):
        substance = self.full_client().get("49")

        notes = [
            reference
            for reference in substance.references
            if reference["docType"] == "PHARMEUROPA"
        ]

        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["citation"], "32.4")

    def test_records_the_supplement_notes_as_ep_references(self):
        substance = self.full_client().get("49")

        notes = [
            reference for reference in substance.references if reference["docType"] == "EP"
        ]

        self.assertEqual([note["citation"] for note in notes], ["10.7", "10.7"])

    def test_cites_the_publication_notes_on_the_name_they_belong_to(self):
        substance = self.full_client().get("49")
        reference_id = substance.references[0]["id"]

        english = substance.names[0]
        french = substance.names[1]
        latin = substance.names[2]

        # English cites the monograph, its Pharmeuropa note and the English
        # supplement note; French cites the monograph and the French note;
        # Latin cites the monograph only.
        self.assertEqual(len(english["references"]), 3)
        self.assertEqual(english["references"][0], reference_id)
        self.assertEqual(len(french["references"]), 2)
        self.assertEqual(french["references"][0], reference_id)
        self.assertEqual(latin["references"], [reference_id])

    def test_each_cited_note_names_a_reference_of_the_substance(self):
        substance = self.full_client().get("49")

        known = {reference["id"] for reference in substance.references}
        for name in substance.names:
            for cited in name["references"]:
                self.assertIn(cited, known)

    def test_returns_none_when_the_monograph_is_not_in_use(self):
        client = self.full_client(monograph=MONOGRAPH_NOT_IN_USE)

        self.assertIsNone(client.get("49"))

    def test_records_no_name_when_the_page_lists_none(self):
        client = self.full_client(monograph=MONOGRAPH_NO_NAMES)

        substance = client.get("49")

        self.assertEqual(substance.substance_class, "concept")
        self.assertIsNone(substance.names)

    def test_is_a_concept_substance_in_both_modes(self):
        self.assertEqual(
            self.full_client().get("49").substance_class,
            EDQM(session=edqm_session(), resource_type=FakeSubstance).get("49").substance_class,
        )

    def test_reads_the_notes_the_monograph_page_labels_last_published(self):
        client = self.full_client(monograph=MONOGRAPH_LAST_PUBLISHED)

        substance = client.get("49")

        notes = [
            (reference["docType"], reference["citation"])
            for reference in substance.references[1:]
        ]
        self.assertEqual(
            notes,
            [("PHARMEUROPA", "32.1"), ("EP", "10.7"), ("EP", "10.7")],
        )

    def test_a_repeated_blank_row_does_not_erase_a_note(self):
        client = self.full_client(monograph=MONOGRAPH_LAST_PUBLISHED)

        # The page repeats ``Pharmeuropa`` for a blank section after stating
        # the issue, and the issue is what the note cites.
        citations = [
            reference["citation"]
            for reference in client.get("49").references
            if reference["docType"] == "PHARMEUROPA"
        ]

        self.assertEqual(citations, ["32.1"])


class EDQMSearchTests(unittest.TestCase):
    def test_builds_the_search_query(self):
        session = edqm_session()
        client = EDQM(session=session)

        client.search("paracetamol")

        url = urlparse(session.calls[0]["url"])
        self.assertEqual(url.path, "/4DLink1/4DCGI/Query_SW")
        self.assertEqual(
            parse_qs(url.query),
            {
                "vSelectName": ["2"],
                "vContains": ["2"],
                "vtsubName": ["paracetamol"],
                "SWTP": ["1"],
                "OK": ["Search"],
            },
        )

    def test_encodes_the_name_into_the_query(self):
        session = edqm_session()
        client = EDQM(session=session)

        client.search("sodium chloride")

        self.assertIn("vtsubName=sodium%20chloride", session.calls[0]["url"])

    def test_returns_the_monograph_number_a_name_resolves_to(self):
        client = EDQM(session=edqm_session())

        self.assertEqual(client.search("paracetamol"), ["49"])

    def test_returns_nothing_when_the_name_matches_nothing(self):
        client = EDQM(session=edqm_session(search=SEARCH_NONE))

        self.assertEqual(client.search("acid"), [])

    def test_returns_nothing_when_the_name_matches_several_monographs(self):
        client = EDQM(session=edqm_session(search=SEARCH_TWO))

        # The client cannot tell which monograph was meant, so it declines.
        self.assertEqual(client.search("paracetamol"), [])

    def test_returns_nothing_for_a_missing_search_page(self):
        client = EDQM(session=missing_session())

        self.assertEqual(client.search("paracetamol"), [])

    def test_search_without_a_query_skips_the_network(self):
        session = edqm_session()
        client = EDQM(session=session)

        self.assertEqual(client.search(), [])
        self.assertEqual(client.search(""), [])
        self.assertEqual(client.search("   "), [])
        self.assertEqual(session.calls, [])

    def test_search_ignores_a_repeated_link(self):
        repeated = SEARCH_ONE + SEARCH_ONE
        client = EDQM(session=edqm_session(search=repeated))

        self.assertEqual(client.search("paracetamol"), ["49"])

    def test_iterate_yields_the_resolved_substance(self):
        client = EDQM(session=edqm_session(), resource_type=FakeSubstance)

        substances = list(client.iterate("paracetamol"))

        self.assertEqual(len(substances), 1)
        self.assertEqual(substances[0].names[0]["name"], "Substance EDQM 49")

    def test_iterate_is_lazy(self):
        session = edqm_session()
        client = EDQM(session=session)

        results = client.iterate("paracetamol")

        # Nothing is fetched until the iterator is consumed.
        self.assertEqual(session.calls, [])
        self.assertEqual(len(list(results)), 1)

    def test_iterate_yields_dicts_without_a_resource_type(self):
        client = EDQM(session=edqm_session())

        substances = list(client.iterate("paracetamol"))

        self.assertIsInstance(substances[0], dict)
        self.assertEqual(substances[0]["approvalID"], "49")

    def test_iterate_without_a_query_yields_nothing(self):
        session = edqm_session()
        client = EDQM(session=session)

        self.assertEqual(list(client.iterate()), [])
        self.assertEqual(session.calls, [])

    def test_raises_once_closed(self):
        client = EDQM(session=edqm_session())
        client.close()

        with self.assertRaises(ClientError):
            client.get("49")
        with self.assertRaises(ClientError):
            client.search("paracetamol")
        with self.assertRaises(ClientError):
            list(client.iterate("paracetamol"))

    def test_close_is_idempotent(self):
        session = edqm_session()
        client = EDQM(session=session)

        client.close()
        client.close()

        # A caller supplied session owns its own resources.
        self.assertEqual(session.close_calls, 0)

    def test_read_only_operations_are_unimplemented(self):
        client = EDQM(session=edqm_session())

        for call in (
            lambda: client.edits("49"),
            lambda: client.save({}),
            lambda: client.validate({}),
            lambda: client.approve("49"),
        ):
            with self.subTest(call=call), self.assertRaises(NotImplementedError):
                call()

    def test_satisfies_the_base_contract(self):
        from gsrs.clients import Base

        self.assertTrue(issubclass(EDQM, Base))
        self.assertFalse(EDQM.__abstractmethods__)


if __name__ == "__main__":
    unittest.main()
