"""Tests for the converters over the bundled stylesheet pairs."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.converters import (
    FhirR5SubstanceConverter,
    FhirSMSSubstanceConverter,
    GSRSPSubstanceConverter,
    XsltConverter,
)

#: A substance every bundled pair can render: a name with a code, a structure
#: and the dates the export needs to write a last-change date.
ASPIRIN = {
    "substanceClass": "chemical",
    "uuid": "01000000-0000-0000-0000-000000000001",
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
    },
    "references": [
        {
            "uuid": "r1",
            "citation": "Aspirin",
            "publicDomain": True,
            "tags": ["PUBLIC_DOMAIN_RELEASE"],
            "access": [],
        }
    ],
}

#: Every converter the package names, with the export format it renders and the
#: class the import writes. The SMS pair imports a concept rather than a
#: chemical, because an EMA document carries no structure.
CONVERTERS = (
    (FhirR5SubstanceConverter, "resourceType", "chemical"),
    (FhirSMSSubstanceConverter, "resourceType", "concept"),
    (GSRSPSubstanceConverter, "substanceClass", "chemical"),
)


class SubstanceConverterContractTests(unittest.TestCase):
    def test_each_is_an_xslt_converter(self):
        for converter, _, _ in CONVERTERS:
            with self.subTest(converter=converter.__name__):
                self.assertTrue(issubclass(converter, XsltConverter))

    def test_constructor_takes_nothing(self):
        import inspect

        for converter, _, _ in CONVERTERS:
            with self.subTest(converter=converter.__name__):
                parameters = inspect.signature(converter.__init__).parameters
                self.assertEqual(list(parameters), ["self"])

    def test_constructor_rejects_any_option(self):
        for converter, _, _ in CONVERTERS:
            with self.subTest(converter=converter.__name__), self.assertRaises(
                TypeError
            ):
                converter(export_stylesheet="other.xsl")

    def test_instantiates_without_arguments(self):
        for converter, _, _ in CONVERTERS:
            with self.subTest(converter=converter.__name__):
                self.assertIsNotNone(converter())


class SubstanceConverterConversionTests(unittest.TestCase):
    def test_export_renders_the_pair_s_format(self):
        for converter, format_key, _ in CONVERTERS:
            with self.subTest(converter=converter.__name__):
                document = converter().to_target(ASPIRIN)

                self.assertIsInstance(document, dict)
                self.assertIn(format_key, document)

    def test_import_reads_a_substance_back(self):
        for converter, _, substance_class in CONVERTERS:
            with self.subTest(converter=converter.__name__):
                subject = converter()
                substance = subject.from_target(subject.to_target(ASPIRIN))

                self.assertEqual(substance["substanceClass"], substance_class)
                names = [name["name"] for name in substance.get("names", [])]
                self.assertIn("aspirin", names)

    def test_import_keeps_the_cas_code(self):
        for converter, _, _ in CONVERTERS:
            with self.subTest(converter=converter.__name__):
                subject = converter()
                substance = subject.from_target(subject.to_target(ASPIRIN))

                codes = [
                    (code.get("codeSystem"), code.get("code"))
                    for code in substance.get("codes", [])
                ]
                self.assertIn(("CAS", "50-78-2"), codes)


class SubstanceConverterPairTests(unittest.TestCase):
    """Each converter compiles the stylesheet pair that speaks its format."""

    def test_fhir_r5_pair(self):
        converter = FhirR5SubstanceConverter()

        document = converter.to_target(ASPIRIN)

        self.assertEqual(document["resourceType"], "SubstanceDefinition")
        self.assertNotIn("category", document)

    def test_fhir_sms_pair(self):
        converter = FhirSMSSubstanceConverter()

        document = converter.to_target(ASPIRIN)

        self.assertEqual(document["resourceType"], "SubstanceDefinition")
        self.assertIn("category", document)

    def test_gsrsp_pair(self):
        converter = GSRSPSubstanceConverter()

        document = converter.to_target(ASPIRIN)

        self.assertEqual(document["substanceClass"], "chemical")
        self.assertIn("names", document)


if __name__ == "__main__":
    unittest.main()
