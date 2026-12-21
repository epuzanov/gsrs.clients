"""Tests for the XSLT 3.0 driven FHIR ``SubstanceDefinition`` converter."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients.fhir import FHIR_RESOURCE_TYPE
from gsrs.converters import (
    ConversionError,
    Converter,
    XsltConverter,
)

#: Directory the stylesheets that ship with the package are installed in.
STYLESHEET_DIRECTORY = ROOT / "gsrs" / "converters" / "templates"

#: Stylesheet that renders substance JSON as a ``SubstanceDefinition``.
FHIR_EXPORT_STYLESHEET = STYLESHEET_DIRECTORY / "export-substance-gsrs-fhir-json.xsl"

#: Stylesheet that reads a ``SubstanceDefinition`` into substance JSON.
FHIR_IMPORT_STYLESHEET = STYLESHEET_DIRECTORY / "import-substance-gsrs-fhir-json.xsl"


def fhir_converter(**stylesheets):
    """A converter over the bundled FHIR stylesheets.

    The converter carries no format of its own, so every test that speaks
    ``SubstanceDefinition`` names the pair explicitly; ``stylesheets`` lets a
    test override one direction with the EMA or a synthetic stylesheet.
    """
    default = {
        "export_stylesheet": FHIR_EXPORT_STYLESHEET,
        "import_stylesheet": FHIR_IMPORT_STYLESHEET,
    }
    return XsltConverter(**{**default, **stylesheets})


MOLFILE = "\n  CML\n\n  2  1  0  0  0  0  0  0  0  0999 V2000\n  1  2  1  0\nM  END\n"

#: A chemical substance that exercises names, codes, structure, moieties,
#: references, properties and notes.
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
    "properties": [
        {"name": "Boiling Point", "value": {"average": 140, "units": "C"}},
        {"name": "Color", "value": {"nonNumericValue": "white"}},
    ],
    "notes": [{"note": "a note"}],
}


#: The bundled stylesheets need a real XSLT 3.0 processor, and ``saxonche`` is
#: a hard dependency of the package, so every test here runs against it.

#: The EMA list a FHIR ``name.source`` points at when it cites a referential
#: list term. GSRS stores that citation as a plain reference, so the term id is
#: the only thing tying the two sides together.
EMA_LIST_SYSTEM = "https://spor.ema.europa.eu/v1/lists/100000000009"

#: List 200000005003, the publication status a FHIR ``status`` codes against.
#: ``Non-Current`` is the term that means deprecated.
EMA_STATUS_SYSTEM = "https://spor.ema.europa.eu/v1/lists/200000005003"

#: The extension EMA puts on an element to say who may read it, and list
#: 200000004983, the values it can take. ``Public`` is the only one that leaves
#: GSRS ``access`` empty.
EMA_DATA_CLASSIFICATION_URL = "https://ema.europa.eu/fhir/dataClassification"
EMA_DATA_CLASSIFICATION_SYSTEM = (
    "https://spor.ema.europa.eu/v1/lists/200000004983"
)

#: List 100000075826, the category a FHIR ``category`` codes against. The
#: import ignores it: every EMA substance is stored as a concept.
EMA_CATEGORY_SYSTEM = "https://spor.ema.europa.eu/v1/lists/100000075826"

#: The citation of the reference the import writes for its own sake. GSRS
#: requires every name to cite a reference, so a name that cites no list term
#: falls back on this one.
EMA_IMPORT_CITATION = "EMA import"

#: The tag that marks a reference as reusable content, which the default
#: reference carries because an EMA list is published material.
PUBLIC_DOMAIN_RELEASE = "PUBLIC_DOMAIN_RELEASE"

#: A FHIR category claiming the substance is a chemical. The import must not
#: let it choose the GSRS class.
EMA_CHEMICAL_CATEGORY = {"coding": [{"system": EMA_CATEGORY_SYSTEM, "code": "100000075670"}]}

#: A FHIR category claiming the substance is a protein, which the GSRS
#: vocabulary once mapped to the ``protein`` class.
EMA_PROTEIN_CATEGORY = {"coding": [{"system": EMA_CATEGORY_SYSTEM, "code": "200000005020"}]}

#: A structure block complete enough for a stylesheet to have written a GSRS
#: ``structure`` from it.
EMA_STRUCTURE = {
    "molecularFormula": "C13H18O2",
    "molecularWeight": {"amount": {"value": 206.28}},
    "representation": [
        {"format": "SMILES", "representation": "CC(C)CC1=CC=C(C=C1)C(C)C(=O)O"},
        {"format": "InChI-Key", "representation": "HEFNNWSXXWATRW-UHFFFAOYSA-N"},
    ],
}

#: A relationship pointing at another substance.
EMA_RELATIONSHIP = {
    "type": {"coding": [{"display": "has part"}]},
    "substanceDefinitionReference": {
        "reference": "SubstanceDefinition/1f0f8c1e-0000-4000-8000-000000000000"
    },
}


class FhirConverterContractTests(unittest.TestCase):
    def test_is_a_converter(self):
        self.assertTrue(issubclass(XsltConverter, Converter))

    def test_conversion_methods_take_only_the_payload(self):
        import inspect

        for name in ("from_target", "to_target"):
            parameters = inspect.signature(
                getattr(XsltConverter, name)
            ).parameters

            with self.subTest(method=name):
                self.assertEqual(list(parameters), ["self", "payload"])

    def test_constructor_only_takes_the_two_stylesheets(self):
        import inspect

        parameters = inspect.signature(XsltConverter.__init__).parameters

        self.assertEqual(
            list(parameters),
            ["self", "export_stylesheet", "import_stylesheet"],
        )

    def test_constructor_rejects_any_other_option(self):
        with self.assertRaises(TypeError):
            XsltConverter(citation="FHIR")

    def test_carries_no_stylesheet_of_its_own(self):
        converter = XsltConverter()

        self.assertIsNone(converter._export)
        self.assertIsNone(converter._import)

    def test_returns_the_payload_when_no_stylesheet_is_named(self):
        """A direction without a stylesheet has no conversion to perform.

        The converter owns no format, so it cannot pick a pair on the caller's
        behalf; handing a copy of the payload back is the only answer that does
        not invent a mapping the caller never asked for.
        """
        converter = XsltConverter()
        substance = {"substanceClass": "chemical", "names": ["aspirin"]}

        self.assertEqual(converter.to_target(substance), substance)
        self.assertEqual(converter.from_target(substance), substance)

    def test_bundled_stylesheets_are_shipped_with_the_package(self):
        self.assertTrue(FHIR_EXPORT_STYLESHEET.is_file())
        self.assertTrue(FHIR_IMPORT_STYLESHEET.is_file())
        self.assertEqual(FHIR_EXPORT_STYLESHEET.parent, FHIR_IMPORT_STYLESHEET.parent)

    def test_bundled_stylesheets_declare_xslt_three(self):
        for stylesheet in (FHIR_EXPORT_STYLESHEET, FHIR_IMPORT_STYLESHEET):
            with self.subTest(stylesheet=stylesheet.name):
                header = stylesheet.read_text(encoding="utf-8")[:2000]
                self.assertIn('version="3.0"', header)

    def test_ema_stylesheets_share_one_included_list_file(self):
        directory = FHIR_EXPORT_STYLESHEET.parent
        shared = directory / "ema-rms-lists.xsl"
        self.assertTrue(shared.is_file())

        ema_stylesheets = sorted(directory.glob("*ema*fhir*.xsl"))
        self.assertEqual(len(ema_stylesheets), 2)
        for stylesheet in ema_stylesheets:
            with self.subTest(stylesheet=stylesheet.name):
                text = stylesheet.read_text(encoding="utf-8")
                self.assertIn('href="ema-rms-lists.xsl"', text)

    def test_ema_stylesheets_read_no_files_at_run_time(self):
        directory = FHIR_EXPORT_STYLESHEET.parent
        ema_stylesheets = sorted(directory.glob("*ema*.xsl"))
        self.assertEqual(len(ema_stylesheets), 3)
        for stylesheet in ema_stylesheets:
            with self.subTest(stylesheet=stylesheet.name):
                text = stylesheet.read_text(encoding="utf-8")
                for forbidden in ("doc(", "unparsed-text(", "fn:json-doc("):
                    self.assertNotIn(forbidden, text)

    def test_rejects_a_missing_stylesheet(self):
        with self.assertRaises(ConversionError) as raised:
            XsltConverter(export_stylesheet="nonexistent-export.xsl")

        self.assertIn("nonexistent-export.xsl", str(raised.exception))

    def test_rejects_a_missing_import_stylesheet(self):
        with self.assertRaises(ConversionError) as raised:
            XsltConverter(import_stylesheet="nonexistent-import.xsl")

        self.assertIn("nonexistent-import.xsl", str(raised.exception))


class XsltConverterFormatTests(unittest.TestCase):
    """The converter must serve any format a pair of stylesheets speaks.

    Nothing here mentions FHIR: the pair below renders and reads a flat list of
    names, which is enough to show that the converter only carries a document
    across and that the formats are entirely the stylesheets' business.
    """

    #: Renders ``{"names": [...]}`` as ``{"name": [...]}``.
    EXPORT_STYLESHEET = """<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="3.0"
                xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
                xmlns:xs="http://www.w3.org/2001/XMLSchema"
                xmlns:fn="http://www.w3.org/2005/xpath-functions"
                xmlns:map="http://www.w3.org/2005/xpath-functions/map"
                xmlns:array="http://www.w3.org/2005/xpath-functions/array"
                exclude-result-prefixes="fn map array xs">
    <xsl:output method="json" encoding="UTF-8"/>
    <xsl:param name="input" as="xs:string" required="yes"/>
    <xsl:template match="/">
        <xsl:variable name="root" select="fn:json-to-xml($input)/fn:map"/>
        <xsl:variable name="names" as="xs:string*"
                      select="$root/fn:array[@key='names']/fn:string/string()"/>
        <xsl:value-of select="map { 'name': array { $names } }
            => fn:serialize(map {'method':'json',
                                 'use-character-maps': map{'/':'/'}})"/>
    </xsl:template>
</xsl:stylesheet>
"""

    #: Reads the rendered list back into ``{"names": [...]}``.
    IMPORT_STYLESHEET = """<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="3.0"
                xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
                xmlns:xs="http://www.w3.org/2001/XMLSchema"
                xmlns:fn="http://www.w3.org/2005/xpath-functions"
                xmlns:map="http://www.w3.org/2005/xpath-functions/map"
                xmlns:array="http://www.w3.org/2005/xpath-functions/array"
                exclude-result-prefixes="fn map array xs">
    <xsl:output method="json" encoding="UTF-8"/>
    <xsl:param name="input" as="xs:string" required="yes"/>
    <xsl:template match="/">
        <xsl:variable name="root" select="fn:json-to-xml($input)/fn:map"/>
        <xsl:variable name="names" as="xs:string*"
                      select="$root/fn:array[@key='name']/fn:string/string()"/>
        <xsl:value-of select="map { 'names': array { $names } }
            => fn:serialize(map {'method':'json',
                                 'use-character-maps': map{'/':'/'}})"/>
    </xsl:template>
</xsl:stylesheet>
"""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        export = Path(self.directory.name) / "export.xsl"
        import_ = Path(self.directory.name) / "import.xsl"
        export.write_text(self.EXPORT_STYLESHEET, encoding="utf-8")
        import_.write_text(self.IMPORT_STYLESHEET, encoding="utf-8")
        self.converter = XsltConverter(
            export_stylesheet=export,
            import_stylesheet=import_,
        )

    def test_renders_a_document_in_another_format(self):
        document = self.converter.to_target({"names": ["benzene", "benzol"]})

        self.assertEqual(
            document,
            {"name": ["benzene", "benzol"]},
        )

    def test_reads_a_document_in_another_format(self):
        substance = self.converter.from_target({"name": ["benzene"]})

        self.assertEqual(substance, {"names": ["benzene"]})

    def test_round_trips_another_format(self):
        substance = {"names": ["benzene", "benzol"]}

        self.assertEqual(
            self.converter.from_target(self.converter.to_target(substance)),
            substance,
        )


class FhirConverterCompilationTests(unittest.TestCase):
    """Both stylesheets must be compiled before any conversion runs."""

    def test_compiles_the_stylesheets_in_the_constructor(self):
        """A malformed stylesheet must be reported before any conversion runs."""
        with tempfile.TemporaryDirectory() as directory:
            broken = Path(directory) / "broken.xsl"
            broken.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<xsl:stylesheet version="3.0"'
                ' xmlns:xsl="http://www.w3.org/1999/XSL/Transform">'
                '<xsl:template match="/">'
                '<xsl:value-of select="1 +"/>'
                "</xsl:template>"
                "</xsl:stylesheet>",
                encoding="utf-8",
            )

            with self.assertRaises(ConversionError) as raised:
                XsltConverter(export_stylesheet=broken)

        self.assertIn("broken.xsl", str(raised.exception))

    def test_imports_the_processor_at_module_import(self):
        """``saxonche`` is a hard dependency, so the import is not deferred."""
        source = (ROOT / "gsrs" / "converters" / "xslt.py").read_text(
            encoding="utf-8"
        )
        module_level = [
            line
            for line in source.splitlines()
            if line.startswith(("import ", "from "))
        ]

        self.assertTrue(
            any("saxonche" in line for line in module_level),
            "saxonche must be imported with the module",
        )


class XsltConverterCompilationTests(unittest.TestCase):
    """The stylesheets must be compiled once, when the converter is built."""

    def test_compiles_each_stylesheet_once_in_the_constructor(self):
        from gsrs.converters import xslt

        with mock.patch.object(
            xslt.XsltConverter,
            "_compile_stylesheet",
            autospec=True,
            wraps=xslt.XsltConverter._compile_stylesheet,
        ) as compiled:
            converter = fhir_converter()
            document = converter.to_target(ASPIRIN)
            converter.from_target(document)

        self.assertEqual(compiled.call_count, 2)

    def test_the_compiled_stylesheet_is_reused_by_later_conversions(self):
        from gsrs.converters import xslt

        with mock.patch.object(
            xslt.XsltConverter,
            "_compile_stylesheet",
            autospec=True,
            wraps=xslt.XsltConverter._compile_stylesheet,
        ) as compiled:
            converter = fhir_converter()
            for _ in range(3):
                converter.to_target(ASPIRIN)

        self.assertEqual(compiled.call_count, 2)


class FhirConverterExportTests(unittest.TestCase):
    """GSRS substance JSON -> FHIR ``SubstanceDefinition``."""

    def setUp(self):
        self.converter = fhir_converter()
        self.document = self.converter.to_target(ASPIRIN)

    def test_returns_a_substance_definition_mapping(self):
        self.assertIsInstance(self.document, dict)
        self.assertEqual(self.document["resourceType"], FHIR_RESOURCE_TYPE)

    def test_returns_json_serializable_output(self):
        self.assertEqual(json.loads(json.dumps(self.document)), self.document)

    def test_carries_the_substance_identity(self):
        self.assertEqual(self.document["id"], ASPIRIN["uuid"])
        self.assertEqual(self.document["version"], "1")
        self.assertEqual(self.document["meta"]["versionId"], "1")

    def test_writes_the_approval_id_as_an_identifier(self):
        identifiers = self.document["identifier"]

        self.assertEqual(identifiers[0]["value"], "ABC123")

    def test_describes_the_substance_class(self):
        codings = self.document["classification"][0]["coding"]

        self.assertEqual(codings[0]["code"], "chemical")

    def test_writes_the_names(self):
        name = self.document["name"][0]

        self.assertEqual(name["name"], "aspirin")
        self.assertEqual(name["type"]["coding"][0]["code"], "sys")
        self.assertTrue(name["preferred"])

    def test_a_name_without_display_name_is_not_preferred(self):
        # ``xml-to-json`` only accepts ``true`` and ``false`` in a boolean
        # element, so an absent ``displayName`` has to render ``false`` instead
        # of an empty element, which the serializer rejects outright.
        substance = {
            "substanceClass": "concept",
            "uuid": "01000000-0000-0000-0000-000000000002",
            "names": [{"uuid": "n1", "name": "aspirin", "type": "sys"}],
        }

        name = self.converter.to_target(substance)["name"][0]

        self.assertIs(name["preferred"], False)

    def test_writes_the_codes(self):
        coding = self.document["code"][0]["code"]["coding"][0]

        self.assertEqual(coding["code"], "50-78-2")
        self.assertIn("CAS", coding["system"])

    def test_writes_every_structure_representation(self):
        formats = {
            representation["format"]["coding"][0]["code"]
            for representation in self.document["structure"]["representation"]
        }

        self.assertEqual(formats, {"MOLFILE", "SMILES"})

    def test_writes_the_molecular_formula(self):
        self.assertEqual(self.document["structure"]["molecularFormula"], "C9H8O4")

    def test_writes_the_moieties(self):
        moiety = self.document["moiety"][0]

        self.assertEqual(moiety["name"], "C9H8O4")
        self.assertEqual(moiety["amountQuantity"]["value"], 1)

    def test_writes_the_references_as_contained_document_references(self):
        references = [
            resource
            for resource in self.document["contained"]
            if resource.get("resourceType") == "DocumentReference"
        ]

        self.assertEqual(references[0]["id"], "r1")
        self.assertEqual(references[0]["description"], "Aspirin")

    def test_marks_a_public_domain_reference_unrestricted(self):
        reference = next(
            resource
            for resource in self.document["contained"]
            if resource.get("resourceType") == "DocumentReference"
        )

        coding = reference["securityLabel"][0]["coding"][0]
        self.assertEqual(coding["code"], "U")

    def test_marks_a_non_public_reference_restricted(self):
        substance = dict(ASPIRIN)
        substance["references"] = [{"uuid": "r1", "citation": "Ref"}]

        document = self.converter.to_target(substance)
        reference = next(
            resource
            for resource in document["contained"]
            if resource.get("resourceType") == "DocumentReference"
        )

        self.assertEqual(reference["securityLabel"][0]["coding"][0]["code"], "R")

    def test_writes_numeric_and_text_properties(self):
        values = {
            entry["type"]["coding"][0]["code"]: entry
            for entry in self.document["property"]
        }

        self.assertEqual(values["Boiling Point"]["valueQuantity"]["value"], 140)
        self.assertEqual(
            values["Color"]["valueCodeableConcept"]["text"], "white"
        )

    def test_writes_the_notes(self):
        self.assertEqual(self.document["note"][0]["text"], "a note")

    def test_embeds_a_protein_definition(self):
        substance = dict(ASPIRIN)
        substance["substanceClass"] = "protein"
        substance["protein"] = {
            "uuid": "pr1",
            "sequenceType": "PROTEIN",
            "subunits": [{"subunitIndex": 1, "sequence": "GIVEQCCTSI", "length": 10}],
            "disulfideLinks": [{"sitesShorthand": "1-6"}],
        }

        document = self.converter.to_target(substance)
        protein = next(
            resource
            for resource in document["contained"]
            if resource.get("resourceType") == "SubstanceProtein"
        )

        self.assertEqual(protein["id"], "pr1")
        self.assertEqual(protein["subunit"][0]["sequence"], "GIVEQCCTSI")
        self.assertEqual(protein["disulfideLinkage"], ["1-6"])
        self.assertEqual(document["protein"]["reference"], "#pr1")

    def test_accepts_a_pydantic_model(self):
        class Model:
            def model_dump(self, *, by_alias=False, exclude_none=False):
                self.arguments = (by_alias, exclude_none)
                return ASPIRIN

        model = Model()

        document = self.converter.to_target(model)

        self.assertEqual(document["resourceType"], FHIR_RESOURCE_TYPE)
        self.assertEqual(model.arguments, (True, True))

    def test_rejects_a_payload_it_cannot_read(self):
        with self.assertRaises(ConversionError):
            self.converter.to_target(42)

    def test_rejects_a_malformed_json_payload(self):
        with self.assertRaises(ConversionError):
            self.converter.to_target("{not json")

    def test_exports_a_substance_without_timestamps(self):
        substance = {
            key: value
            for key, value in ASPIRIN.items()
            if key not in {"created", "lastEdited"}
        }

        document = self.converter.to_target(substance)

        self.assertEqual(document["resourceType"], FHIR_RESOURCE_TYPE)
        self.assertNotIn("lastUpdated", document.get("meta", {}))
        provenance = next(
            entry
            for entry in document["contained"]
            if entry["resourceType"] == "Provenance"
        )
        self.assertNotIn("occurredDateTime", provenance)
        self.assertNotIn("recorded", provenance)


class FhirConverterImportTests(unittest.TestCase):
    """FHIR ``SubstanceDefinition`` -> GSRS substance JSON."""

    def setUp(self):
        self.converter = fhir_converter()
        self.document = self.converter.to_target(ASPIRIN)

    def test_returns_gsrs_substance_json(self):
        substance = self.converter.from_target(self.document)

        self.assertIsInstance(substance, dict)
        self.assertEqual(substance["substanceClass"], "chemical")

    def test_accepts_json_text(self):
        substance = self.converter.from_target(json.dumps(self.document))

        self.assertEqual(substance["substanceClass"], "chemical")

    def test_accepts_utf8_bytes(self):
        substance = self.converter.from_target(json.dumps(self.document).encode("utf-8"))

        self.assertEqual(substance["substanceClass"], "chemical")

    def test_reads_the_identity(self):
        substance = self.converter.from_target(self.document)

        self.assertEqual(substance["uuid"], ASPIRIN["uuid"])
        self.assertEqual(substance["version"], "1")
        self.assertEqual(substance["approvalID"], "ABC123")

    def test_reads_the_names(self):
        substance = self.converter.from_target(self.document)

        self.assertEqual(substance["names"][0]["name"], "aspirin")
        self.assertEqual(substance["names"][0]["type"], "sys")
        self.assertTrue(substance["names"][0]["displayName"])

    def test_reads_the_codes(self):
        substance = self.converter.from_target(self.document)

        self.assertEqual(substance["codes"][0]["codeSystem"], "CAS")
        self.assertEqual(substance["codes"][0]["code"], "50-78-2")

    def test_reads_the_structure(self):
        structure = self.converter.from_target(self.document)["structure"]

        self.assertEqual(structure["formula"], "C9H8O4")
        self.assertEqual(structure["mwt"], 180.16)
        self.assertEqual(structure["molfile"], MOLFILE)
        self.assertEqual(structure["smiles"], "CC(=O)Oc1ccccc1C(=O)O")

    def test_reads_the_moieties(self):
        moiety = self.converter.from_target(self.document)["moieties"][0]

        self.assertEqual(moiety["uuid"], "m1")
        self.assertEqual(moiety["role"], "PARENT")
        self.assertEqual(moiety["countAmount"]["average"], 1)

    def test_a_moiety_only_document_is_still_a_chemical_substance(self):
        document = {
            "resourceType": FHIR_RESOURCE_TYPE,
            "id": "u-1",
            "moiety": [
                {
                    "identifier": [
                        {"system": "urn:ietf:rfc:3986", "value": "urn:uuid:m1"}
                    ],
                    "role": {"coding": [{"code": "PARENT"}]},
                    "molecularFormula": "C9H8O4",
                    "amountQuantity": {"value": 1},
                }
            ],
        }

        substance = self.converter.from_target(document)

        self.assertEqual(substance["substanceClass"], "chemical")
        self.assertEqual(substance["moieties"][0]["uuid"], "m1")
        self.assertEqual(substance["moieties"][0]["formula"], "C9H8O4")

    def test_reads_the_references(self):
        reference = self.converter.from_target(self.document)["references"][0]

        self.assertEqual(reference["uuid"], "r1")
        self.assertEqual(reference["citation"], "Aspirin")
        self.assertTrue(reference["publicDomain"])
        self.assertEqual(reference["tags"], ["PUBLIC_DOMAIN_RELEASE"])

    def test_reads_the_properties(self):
        values = {
            entry["name"]: entry["value"]
            for entry in self.converter.from_target(self.document)["properties"]
        }

        self.assertEqual(values["Boiling Point"], {"average": 140, "units": "C"})
        self.assertEqual(values["Color"], {"nonNumericValue": "white"})

    def test_reads_the_notes(self):
        substance = self.converter.from_target(self.document)

        self.assertEqual(substance["notes"][0]["note"], "a note")

    def test_reads_the_status_and_timestamps(self):
        substance = self.converter.from_target(self.document)

        self.assertEqual(substance["status"], "approved")
        self.assertEqual(substance["lastEdited"], ASPIRIN["lastEdited"])
        self.assertEqual(substance["created"], ASPIRIN["created"])

    def test_reads_a_protein_definition(self):
        document = {
            "resourceType": FHIR_RESOURCE_TYPE,
            "id": "u-1",
            "classification": [
                {"coding": [{"system": "https://gsrs.ncats.nih.gov/api/v1/vocabularies/SUBSTANCE_CLASS", "code": "protein"}]}
            ],
            "protein": {"reference": "#pr1"},
            "contained": [
                {
                    "resourceType": "SubstanceProtein",
                    "id": "pr1",
                    "sequenceType": {"coding": [{"system": "x", "code": "PROTEIN"}]},
                    "subunit": [{"subunit": 1, "sequence": "GIVEQCCTSI", "length": 10}],
                    "disulfideLinkage": ["1-6"],
                }
            ],
        }

        substance = self.converter.from_target(document)

        self.assertEqual(substance["substanceClass"], "protein")
        self.assertEqual(substance["protein"]["uuid"], "pr1")
        self.assertEqual(substance["protein"]["sequenceType"], "PROTEIN")
        self.assertEqual(
            substance["protein"]["subunits"][0]["sequence"], "GIVEQCCTSI"
        )
        self.assertEqual(
            substance["protein"]["disulfideLinks"][0]["sitesShorthand"], "1-6"
        )

    def test_demotes_a_structureless_chemical_to_a_concept(self):
        document = {
            "resourceType": FHIR_RESOURCE_TYPE,
            "id": "u-2",
            "classification": [
                {"coding": [{"system": "https://gsrs.ncats.nih.gov/api/v1/vocabularies/SUBSTANCE_CLASS", "code": "chemical"}]}
            ],
        }

        substance = self.converter.from_target(document)

        self.assertEqual(substance["substanceClass"], "concept")

    def test_rejects_an_empty_document(self):
        for payload in ("", "   ", b""):
            with (
                self.subTest(payload=payload),
                self.assertRaises(ConversionError),
            ):
                self.converter.from_target(payload)

    def test_rejects_malformed_json(self):
        with self.assertRaises(ConversionError):
            self.converter.from_target("{not json")

    def test_rejects_a_document_that_is_not_an_object(self):
        with self.assertRaises(ConversionError):
            self.converter.from_target(["not", "an", "object"])

    def test_rejects_a_payload_it_cannot_read(self):
        with self.assertRaises(ConversionError):
            self.converter.from_target(42)

    def test_converts_a_document_of_any_shape(self):
        """The converter is not bound to one resource type.

        ``resourceType`` is a FHIR member, and the stylesheet is what decides
        whether it means anything: a document naming another type, or naming
        none at all, must reach the stylesheet rather than be refused here, or
        the converter could only ever serve the one format its default
        stylesheets happen to speak.
        """
        for document in (
            {"resourceType": "Patient"},
            {"id": "u-3"},
        ):
            with self.subTest(document=document):
                substance = self.converter.from_target(document)

                self.assertIsInstance(substance, dict)


class EmaFhirConverterImportTests(unittest.TestCase):
    """The EMA import stylesheet must always answer with a name type."""

    def setUp(self):
        directory = FHIR_IMPORT_STYLESHEET.parent
        self.converter = XsltConverter(
            import_stylesheet=directory / "import-substance-ema-fhir-json.xsl"
        )

    def _names(self, *names):
        substance = self.converter.from_target(
            {"resourceType": FHIR_RESOURCE_TYPE, "name": list(names)}
        )
        return substance["names"]

    def test_reads_the_name_type(self):
        names = self._names({"name": "aspirin", "type": "sys"})

        self.assertEqual(names[0]["type"], "sys")

    def test_defaults_a_missing_name_type_to_chemical_name(self):
        names = self._names({"name": "aspirin"})

        self.assertEqual(names[0]["type"], "cn")

    def test_defaults_an_empty_name_type_to_chemical_name(self):
        names = self._names({"name": "aspirin", "type": ""})

        self.assertEqual(names[0]["type"], "cn")

    def _source(self, term_id):
        """A FHIR ``name.source`` naming the EMA list term ``term_id``."""
        return {
            "id": "source-" + term_id,
            "identifier": {"system": EMA_LIST_SYSTEM, "value": term_id},
        }

    def _cited(self, *term_ids, name="aspirin"):
        """Import one name citing ``term_ids`` and return the whole substance."""
        return self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [
                    {
                        "name": name,
                        "source": [self._source(term_id) for term_id in term_ids],
                    }
                ],
            }
        )

    def _default(self, substance):
        """The default reference, which is always written."""
        return substance["references"][0]

    def _term_references(self, substance):
        """The references written for cited list terms, without the default."""
        return substance["references"][1:]

    def test_reads_a_cited_list_term_as_a_reference(self):
        substance = self._cited("100000075715")

        self.assertEqual(len(substance["references"]), 2)
        self.assertEqual(substance["references"][1]["docType"], "EMA LIST")

    def test_writes_a_default_reference_for_every_import(self):
        substance = self._cited("100000075715")

        default = self._default(substance)
        self.assertEqual(default["docType"], "EMA LIST")
        self.assertEqual(default["citation"], EMA_IMPORT_CITATION)
        self.assertTrue(default["publicDomain"])
        self.assertEqual(default["tags"], [PUBLIC_DOMAIN_RELEASE])

    def test_writes_a_default_reference_even_when_every_name_is_cited(self):
        substance = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [
                    {"name": "aspirin", "source": [self._source("100000075715")]},
                    {"name": "ASA", "source": [self._source("100000124119")]},
                ],
            }
        )

        self.assertEqual(self._default(substance)["citation"], EMA_IMPORT_CITATION)

    def test_quotes_the_list_label_as_the_citation(self):
        substance = self._cited("100000075715")

        self.assertEqual(self._term_references(substance)[0]["citation"], "INN")

    def test_cites_the_default_reference_and_the_term_it_names(self):
        substance = self._cited("100000075715")

        self.assertEqual(
            substance["names"][0]["references"],
            [
                self._default(substance)["uuid"],
                self._term_references(substance)[0]["uuid"],
            ],
        )

    def test_mints_a_version_four_uuid_per_reference(self):
        substance = self._cited("100000075715", "100000124119")

        for reference in substance["references"]:
            self.assertRegex(
                reference["uuid"],
                r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}"
                r"-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
            )

    def test_gives_each_term_a_distinct_uuid(self):
        substance = self._cited("100000075715", "100000124119")

        uuids = [reference["uuid"] for reference in self._term_references(substance)]
        self.assertEqual(len(set(uuids)), 2)

    def test_stores_a_term_cited_by_two_names_once(self):
        substance = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [
                    {"name": "aspirin", "source": [self._source("100000075715")]},
                    {"name": "acetylsalicylic acid", "source": [self._source("100000075715")]},
                ],
            }
        )

        self.assertEqual(len(self._term_references(substance)), 1)
        self.assertEqual(
            substance["names"][0]["references"],
            substance["names"][1]["references"],
        )

    def test_points_a_name_citing_no_term_at_the_default_reference(self):
        substance = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [{"name": "aspirin"}],
            }
        )

        self.assertEqual(
            substance["names"][0]["references"],
            [self._default(substance)["uuid"]],
        )

    def test_points_a_name_with_no_source_at_the_default_reference(self):
        substance = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [{"name": "aspirin", "source": [{"id": "source-0"}]}],
            }
        )

        self.assertEqual(
            substance["names"][0]["references"],
            [self._default(substance)["uuid"]],
        )

    def test_points_every_name_at_a_reference_the_substance_carries(self):
        substance = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [
                    {"name": "aspirin", "source": [self._source("100000075715")]},
                    {"name": "acetylsalicylic acid"},
                    {"name": "ASA", "source": [self._source("100000124119")]},
                ],
            }
        )

        uuids = {reference["uuid"] for reference in substance["references"]}
        for name in substance["names"]:
            self.assertTrue(name["references"])
            for reference in name["references"]:
                self.assertIn(reference, uuids)

    def test_keeps_the_term_id_when_the_list_has_no_label(self):
        substance = self._cited("999999999999")

        self.assertEqual(
            self._term_references(substance)[0]["citation"], "999999999999"
        )


class EmaFhirConverterShapeTests(unittest.TestCase):
    """EMA substances are imported as bare concepts.

    The EMA documents a substance's identity — names, codes, properties — but
    the structure and the relationships it also carries are not part of what
    this import reproduces, so every substance arrives as a concept and the
    two keys are left out rather than emptied.
    """

    def setUp(self):
        directory = FHIR_IMPORT_STYLESHEET.parent
        self.converter = XsltConverter(
            import_stylesheet=directory / "import-substance-ema-fhir-json.xsl"
        )

    def _substance(self, **overrides):
        """Import a substance with ``overrides`` merged over a minimal one."""
        document = {"resourceType": FHIR_RESOURCE_TYPE, "name": [{"name": "ibuprofen"}]}
        document.update(overrides)
        return self.converter.from_target(document)

    def test_imports_a_chemical_as_a_concept(self):
        substance = self._substance(category=EMA_CHEMICAL_CATEGORY)

        self.assertEqual(substance["substanceClass"], "concept")

    def test_imports_a_protein_as_a_concept(self):
        substance = self._substance(category=EMA_PROTEIN_CATEGORY)

        self.assertEqual(substance["substanceClass"], "concept")

    def test_imports_an_uncategorised_substance_as_a_concept(self):
        substance = self._substance()

        self.assertEqual(substance["substanceClass"], "concept")

    def test_leaves_the_structure_out(self):
        substance = self._substance(structure=EMA_STRUCTURE)

        self.assertNotIn("structure", substance)

    def test_leaves_the_structure_out_of_a_categorised_substance(self):
        substance = self._substance(
            category=EMA_CHEMICAL_CATEGORY, structure=EMA_STRUCTURE
        )

        self.assertNotIn("structure", substance)

    def test_leaves_the_relationships_out(self):
        substance = self._substance(relationship=[EMA_RELATIONSHIP])

        self.assertNotIn("relationships", substance)

    def test_leaves_the_relationships_out_of_a_categorised_substance(self):
        substance = self._substance(
            category=EMA_PROTEIN_CATEGORY, relationship=[EMA_RELATIONSHIP]
        )

        self.assertNotIn("relationships", substance)

    def test_leaves_the_properties_out(self):
        substance = self._substance(
            property=[{"code": {"coding": [{"code": "PH"}]}}]
        )

        self.assertNotIn("properties", substance)

    def test_leaves_the_properties_out_of_a_categorised_substance(self):
        substance = self._substance(
            category=EMA_CHEMICAL_CATEGORY,
            property=[
                {"code": {"coding": [{"code": "PH"}]}, "valueString": "7.4"},
            ],
        )

        self.assertNotIn("properties", substance)

    def test_still_imports_the_identity_of_the_substance(self):
        substance = self._substance(
            category=EMA_CHEMICAL_CATEGORY,
            structure=EMA_STRUCTURE,
            relationship=[EMA_RELATIONSHIP],
            property=[{"code": {"coding": [{"code": "PH"}]}}],
            code=[{"code": {"coding": [{"code": "EMA-1"}]}}],
        )

        self.assertEqual(substance["names"][0]["name"], "ibuprofen")
        self.assertEqual(substance["codes"][0]["code"], "EMA-1")


class EmaFhirConverterDeprecationTests(unittest.TestCase):
    """A ``Non-Current`` status is the EMA way of saying an element is deprecated."""

    def setUp(self):
        directory = FHIR_IMPORT_STYLESHEET.parent
        self.converter = XsltConverter(
            import_stylesheet=directory / "import-substance-ema-fhir-json.xsl"
        )

    def _status(self, code, display):
        return {
            "coding": [
                {
                    "system": EMA_STATUS_SYSTEM,
                    "code": code,
                    "display": display,
                }
            ]
        }

    def _substance(self, status=None):
        document = {"resourceType": FHIR_RESOURCE_TYPE}
        if status is not None:
            document["status"] = status
        return self.converter.from_target(document)

    def test_reads_a_non_current_status_as_deprecated(self):
        substance = self._substance(self._status("200000005006", "Non-Current"))

        self.assertTrue(substance["deprecated"])

    def test_reads_a_current_status_as_not_deprecated(self):
        substance = self._substance(self._status("200000005004", "Current"))

        self.assertNotIn("deprecated", substance)

    def test_reads_a_missing_status_as_not_deprecated(self):
        substance = self._substance()

        self.assertNotIn("deprecated", substance)

    def test_omits_the_status_of_a_deprecated_substance(self):
        substance = self._substance(self._status("200000005006", "Non-Current"))

        self.assertNotIn("status", substance)

    def test_imports_a_current_substance_as_pending(self):
        substance = self._substance(self._status("200000005004", "Current"))

        self.assertEqual(substance["status"], "pending")

    def test_imports_a_substance_with_no_status_as_pending(self):
        substance = self._substance()

        self.assertEqual(substance["status"], "pending")

    def test_reads_a_non_current_name_as_deprecated(self):
        names = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [
                    {
                        "name": "aspirin",
                        "status": self._status("200000005006", "Non-Current"),
                    }
                ],
            }
        )["names"]

        self.assertTrue(names[0]["deprecated"])

    def test_reads_a_current_name_as_not_deprecated(self):
        names = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [
                    {
                        "name": "aspirin",
                        "status": self._status("200000005004", "Current"),
                    }
                ],
            }
        )["names"]

        self.assertNotIn("deprecated", names[0])

    def test_reads_a_status_by_its_display_when_the_code_is_absent(self):
        names = self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [{"name": "aspirin", "status": self._status(None, "Non-Current")}],
            }
        )["names"]

        self.assertTrue(names[0]["deprecated"])


class EmaFhirConverterDataClassificationTests(unittest.TestCase):
    """The ``dataClassification`` extension decides whether ``access`` is empty."""

    def setUp(self):
        directory = FHIR_IMPORT_STYLESHEET.parent
        self.converter = XsltConverter(
            import_stylesheet=directory / "import-substance-ema-fhir-json.xsl"
        )

    def _classification(self, code, display):
        return {
            "url": EMA_DATA_CLASSIFICATION_URL,
            "valueCoding": {
                "system": EMA_DATA_CLASSIFICATION_SYSTEM,
                "code": code,
                "display": display,
            },
        }

    def _public(self):
        return self._classification("200000004985", "Public")

    def _confidential(self):
        return self._classification("200000004984", "Confidential")

    def _substance(self, *extensions):
        return self.converter.from_target(
            {"resourceType": FHIR_RESOURCE_TYPE, "extension": list(extensions)}
        )

    def _name(self, *extensions):
        return self.converter.from_target(
            {
                "resourceType": FHIR_RESOURCE_TYPE,
                "name": [{"name": "aspirin", "extension": list(extensions)}],
            }
        )["names"][0]

    def test_publishes_a_substance_classified_public(self):
        substance = self._substance(self._public())

        self.assertEqual(substance["access"], [])

    def test_protects_a_substance_classified_confidential(self):
        substance = self._substance(self._confidential())

        self.assertEqual(substance["access"], ["protected"])

    def test_protects_a_substance_with_no_classification(self):
        substance = self._substance()

        self.assertEqual(substance["access"], ["protected"])

    def test_publishes_a_name_classified_public(self):
        name = self._name(self._public())

        self.assertEqual(name["access"], [])

    def test_protects_a_name_classified_confidential(self):
        name = self._name(self._confidential())

        self.assertEqual(name["access"], ["protected"])

    def test_protects_a_name_with_no_classification(self):
        name = self._name()

        self.assertEqual(name["access"], ["protected"])

    def test_reads_a_classification_by_its_display_when_the_code_is_absent(self):
        name = self._name(self._classification(None, "Public"))

        self.assertEqual(name["access"], [])


class EmaFhirConverterExportTests(unittest.TestCase):
    """The EMA export must turn a cited reference back into a name source."""

    def setUp(self):
        directory = FHIR_EXPORT_STYLESHEET.parent
        self.converter = XsltConverter(
            export_stylesheet=directory / "export-substance-ema-fhir-json.xsl"
        )

    def _exported(self, citation="INN", doc_type="EMA LIST"):
        return self.converter.to_target(
            {
                "uuid": "c1",
                "substanceClass": "chemical",
                "created": 1700000000000,
                "lastEdited": 1700000000000,
                "names": [
                    {
                        "uuid": "n1",
                        "name": "aspirin",
                        "type": "cn",
                        "languages": ["en"],
                        "references": ["r1"],
                    }
                ],
                "references": [
                    {"uuid": "r1", "docType": doc_type, "citation": citation}
                ],
            }
        )

    def _primary_code_substance(self, **overrides):
        """A substance whose only identifier is a primary SMS code."""
        substance = {
            "uuid": "c1",
            "substanceClass": "chemical",
            "created": 1700000000000,
            "lastEdited": 1700000000000,
            "codes": [
                {
                    "type": overrides.pop("code_type", "PRIMARY"),
                    "codeSystem": overrides.pop("code_system", "SMS_ID"),
                    "code": "100000090365",
                }
            ],
        }
        substance.update(overrides)
        return self.converter.to_target(substance)

    def test_writes_the_cited_term_as_a_name_source(self):
        exported = self._exported()

        self.assertEqual(
            exported["name"][0]["source"][0]["identifier"]["value"],
            "100000075715",
        )

    def test_names_the_ema_list_as_the_source_system(self):
        exported = self._exported()

        self.assertEqual(
            exported["name"][0]["source"][0]["identifier"]["system"],
            EMA_LIST_SYSTEM,
        )

    def test_writes_no_reference_uuid_as_a_source_id(self):
        exported = self._exported()

        self.assertNotIn("id", exported["name"][0]["source"][0])

    def test_writes_no_uuid_as_the_resource_id(self):
        exported = self._exported()

        self.assertNotIn("id", exported)

    def test_writes_no_uuid_as_a_name_id(self):
        exported = self._exported()

        self.assertNotIn("id", exported["name"][0])

    def test_takes_the_resource_id_from_the_primary_sms_code(self):
        exported = self._primary_code_substance()

        self.assertEqual(exported["id"], "100000090365")

    def test_takes_the_identifier_from_the_primary_sms_code(self):
        exported = self._primary_code_substance()

        self.assertEqual(exported["identifier"]["value"], "100000090365")

    def test_accepts_the_other_spelling_of_the_sms_code_system(self):
        exported = self._primary_code_substance(code_system="SMSID")

        self.assertEqual(exported["id"], "100000090365")

    def test_ignores_an_sms_code_that_is_not_primary(self):
        exported = self._primary_code_substance(code_type="SECONDARY")

        self.assertNotIn("id", exported)
        self.assertNotIn("identifier", exported)

    def test_writes_no_relationships(self):
        exported = self._primary_code_substance(
            relationships=[
                {
                    "uuid": "rel-1",
                    "type": "ACTIVE MOIETY",
                    "relatedSubstance": {"refuuid": "r-9"},
                }
            ]
        )

        self.assertNotIn("relationship", exported)

    def test_writes_no_properties(self):
        exported = self._primary_code_substance(
            properties=[{"name": "PH", "value": {"average": 7.4}}]
        )

        self.assertNotIn("property", exported)

    def test_writes_no_contained_document_reference(self):
        exported = self._exported()

        self.assertEqual(
            [item["resourceType"] for item in exported.get("contained", [])],
            ["Provenance"],
        )

    def test_skips_a_reference_the_list_does_not_name(self):
        exported = self._exported(citation="NOT A LIST TERM")

        self.assertNotIn("source", exported["name"][0])

    def test_skips_a_reference_of_another_document_type(self):
        """Only ``EMA LIST`` references belong to the list being exported.

        A reference of any other kind can quote a phrase that happens to equal
        a term label. Reading it as a term id would attribute a source to the
        name that the document never carried.
        """
        exported = self._exported(doc_type="SYSTEM")

        self.assertNotIn("source", exported["name"][0])

    def test_resolves_the_echa_citation_to_the_listed_term(self):
        """ECHA is the one GSRS name with two EMA terms behind it.

        Only ``100000170925`` carries the label ``rms_lists.csv`` lists, so a
        citation quoting it must read back as that term. The other,
        ``200000032418``, exists only to give the code export the id the EMA
        documents use and must never answer a citation, or a document that
        named ``100000170925`` would come back naming a term the list does not
        contain.
        """
        exported = self._exported(citation="EUROPEAN CHEMICALS AGENCY (ECHA)")

        self.assertEqual(
            exported["name"][0]["source"][0]["identifier"]["value"],
            "100000170925",
        )

    def test_writes_the_ema_preferred_term_for_an_echa_code(self):
        """The code export keeps the term id the EMA documents carry.

        ``200000032418`` is not in ``rms_lists.csv``; it is here so a GSRS
        ``ECHA (EC/EINECS)`` code exports as the term the EMA publishes rather
        than the one ``100000170925`` a citation quotes. It carries no label
        for that reason, which is what keeps it from answering a citation.
        """
        exported = self.converter.to_target(
            {
                "uuid": "c1",
                "substanceClass": "chemical",
                "created": 1700000000000,
                "lastEdited": 1700000000000,
                "codes": [
                    {
                        "type": "PRIMARY",
                        "codeSystem": "ECHA (EC/EINECS)",
                        "code": "203-450-8",
                    }
                ],
            }
        )

        self.assertEqual(
            exported["code"][0]["code"]["coding"][0]["system"],
            EMA_LIST_SYSTEM + "/terms/200000032418",
        )

    def test_writes_no_source_when_no_name_cites_a_term(self):
        exported = self.converter.to_target(
            {
                "uuid": "c1",
                "substanceClass": "chemical",
                "created": 1700000000000,
                "lastEdited": 1700000000000,
                "names": [{"uuid": "n1", "name": "aspirin", "languages": ["en"]}],
            }
        )

        self.assertNotIn("source", exported["name"][0])


class FhirConverterRoundTripTests(unittest.TestCase):
    def setUp(self):
        self.converter = fhir_converter()

    def test_round_trips_a_chemical_substance(self):
        substance = self.converter.from_target(
            self.converter.to_target(ASPIRIN)
        )

        self.assertEqual(substance["substanceClass"], "chemical")
        self.assertEqual(substance["uuid"], ASPIRIN["uuid"])
        self.assertEqual(substance["names"][0]["name"], "aspirin")
        self.assertEqual(substance["codes"][0]["code"], "50-78-2")
        self.assertEqual(substance["structure"]["formula"], "C9H8O4")
        self.assertEqual(substance["structure"]["molfile"], MOLFILE)
        self.assertEqual(substance["structure"]["smiles"], ASPIRIN["structure"]["smiles"])
        self.assertEqual(substance["references"][0]["citation"], "Aspirin")
        self.assertEqual(substance["notes"][0]["note"], "a note")

    def test_a_second_pass_is_stable(self):
        first = self.converter.to_target(ASPIRIN)
        second = self.converter.to_target(self.converter.from_target(first))

        self.assertEqual(first, second)

    def test_reuses_the_converter_across_calls(self):
        for _ in range(3):
            with self.subTest(run=_):
                substance = self.converter.from_target(self.converter.to_target(ASPIRIN))
                self.assertEqual(substance["names"][0]["name"], "aspirin")

    def test_two_converters_do_not_interfere(self):
        first = fhir_converter()
        second = fhir_converter()

        self.assertIsNot(first._export, second._export)
        self.assertEqual(
            first.to_target(ASPIRIN)["id"], second.to_target(ASPIRIN)["id"]
        )


if __name__ == "__main__":
    unittest.main()
