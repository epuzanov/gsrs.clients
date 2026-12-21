import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.converters import (
    PUBLIC_DOMAIN_TAG,
    SYSTEMATIC_NAME_TYPE,
    CmlConverter,
    ConversionError,
    Converter,
    cml_to_molfile,
    molfile_to_cml,
)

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


class CmlToMolfileTests(unittest.TestCase):
    def test_writes_a_v2000_header_and_counts_line(self):
        molfile = cml_to_molfile(BENZENE_CML)
        lines = molfile.splitlines()

        self.assertEqual(lines[1], "  CML")
        self.assertEqual(lines[3], "  4  3  0  0  0  0  0  0  0  0999 V2000")
        self.assertTrue(molfile.endswith("M  END\n"))

    def test_maps_bond_orders(self):
        molfile = cml_to_molfile(BENZENE_CML)
        bond_rows = [line for line in molfile.splitlines() if len(line) == 12 and "  " in line]

        self.assertIn("  1  2  2  0", molfile)
        self.assertIn("  1  3  1  0", molfile)
        self.assertIn("  2  4  3  0", molfile)
        self.assertTrue(bond_rows)

    def test_keeps_coordinates_charge_and_elements(self):
        molfile = cml_to_molfile(BENZENE_CML)
        atom_rows = molfile.splitlines()[4:8]

        self.assertEqual(len(atom_rows), 4)
        self.assertIn(" C ", atom_rows[0])
        self.assertIn(" H ", atom_rows[2])
        self.assertIn(" O ", atom_rows[3])
        # V2000 field offsets: symbol 31:34, mass difference 34:36, charge 36:39.
        self.assertEqual(atom_rows[3][36:39].strip(), "-1")
        # x2 coordinates are preserved to four decimals.
        self.assertEqual(atom_rows[1][:10].strip(), "-1.0000")

    def test_maps_deuterium_to_a_hydrogen_mass_difference(self):
        cml = BENZENE_CML.replace('elementType="H"', 'elementType="D"')

        molfile = cml_to_molfile(cml)
        row = molfile.splitlines()[6]

        self.assertEqual(row[31:34].strip(), "H")
        self.assertEqual(row[34:36].strip(), "1")

    def test_rejects_an_empty_document(self):
        with self.assertRaises(ConversionError):
            cml_to_molfile("")

    def test_rejects_malformed_xml(self):
        with self.assertRaises(ConversionError):
            cml_to_molfile("<cml><molecule>")

    def test_rejects_a_document_without_atoms(self):
        with self.assertRaises(ConversionError):
            cml_to_molfile("<cml><molecule id='m1'><atomArray/></molecule></cml>")


class MolfileToCmlTests(unittest.TestCase):
    def test_round_trips_through_both_directions(self):
        molfile = cml_to_molfile(BENZENE_CML)

        self.assertEqual(cml_to_molfile(molfile_to_cml(molfile)), molfile)

    def test_writes_the_requested_name(self):
        molfile = cml_to_molfile(BENZENE_CML)

        cml = molfile_to_cml(molfile, name="benzene")

        self.assertIn("<name>benzene</name>", cml)

    def test_escapes_the_name(self):
        molfile = cml_to_molfile(BENZENE_CML)

        cml = molfile_to_cml(molfile, name="a & <b>")

        self.assertIn("<name>a &amp; &lt;b&gt;</name>", cml)

    def test_writes_a_charge_element(self):
        cml = molfile_to_cml(cml_to_molfile(BENZENE_CML))

        self.assertIn('formalCharge="-1"', cml)

    def test_writes_bond_orders(self):
        cml = molfile_to_cml(cml_to_molfile(BENZENE_CML))

        self.assertIn('order="D"', cml)
        self.assertIn('order="T"', cml)

    def test_rejects_an_empty_molfile(self):
        with self.assertRaises(ConversionError):
            molfile_to_cml("")

    def test_rejects_a_truncated_molfile(self):
        with self.assertRaises(ConversionError):
            molfile_to_cml("\n  CML\n\n  4  3  0  0  0  0  0  0  0  0999 V2000\n")

    def test_rejects_a_molfile_without_atoms(self):
        with self.assertRaises(ConversionError):
            molfile_to_cml("\n  CML\n\n  0  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n")


class ConverterContractTests(unittest.TestCase):
    def test_converter_is_abstract(self):
        with self.assertRaises(TypeError):
            Converter()

    def test_conversion_methods_take_only_the_payload(self):
        for name in ("from_target", "to_target"):
            parameters = inspect.signature(
                getattr(CmlConverter, name)
            ).parameters

            with self.subTest(method=name):
                self.assertEqual(list(parameters), ["self", "payload"])

    def test_conversion_methods_take_no_keyword_options(self):
        for name in ("from_target", "to_target"):
            parameters = inspect.signature(
                getattr(CmlConverter, name)
            ).parameters

            with self.subTest(method=name):
                for parameter in parameters.values():
                    self.assertIsNot(parameter.kind, parameter.VAR_KEYWORD)

    def test_from_target_rejects_extra_arguments(self):
        with self.assertRaises(TypeError):
            CmlConverter().from_target(BENZENE_CML, name="benzol")

    def test_to_target_rejects_extra_arguments(self):
        converter = CmlConverter()
        payload = converter.from_target(BENZENE_CML)

        with self.assertRaises(TypeError):
            converter.to_target(payload, name="benzol")

    def test_constructor_only_takes_the_citation_and_the_base_url(self):
        parameters = inspect.signature(CmlConverter.__init__).parameters

        self.assertEqual(list(parameters), ["self", "citation", "base_url"])

    def test_constructor_rejects_any_other_option(self):
        with self.assertRaises(TypeError):
            CmlConverter(name="benzene")

    def test_converter_exposes_no_format_name(self):
        self.assertFalse(hasattr(Converter, "TARGET"))
        self.assertFalse(hasattr(Converter, "target"))

    def test_conversion_error_is_a_client_error(self):
        from gsrs.exceptions import ApiResponseError, ClientError

        self.assertTrue(issubclass(ConversionError, ApiResponseError))
        self.assertTrue(issubclass(ConversionError, ClientError))


class CmlConverterFromTargetTests(unittest.TestCase):
    def setUp(self):
        self.converter = CmlConverter()

    def test_returns_gsrs_substance_json(self):
        payload = self.converter.from_target(BENZENE_CML)

        self.assertEqual(payload["substanceClass"], "chemical")
        self.assertIn(" V2000", payload["structure"]["molfile"])

    def test_reads_the_name_from_the_document(self):
        payload = self.converter.from_target(BENZENE_CML)

        self.assertEqual(payload["names"][0]["name"], "benzene")
        self.assertEqual(payload["names"][0]["type"], SYSTEMATIC_NAME_TYPE)

    def test_omits_names_when_the_document_has_none(self):
        cml = BENZENE_CML.replace('<name dictRef="nameDict:unknown">benzene</name>', "")

        self.assertNotIn("names", self.converter.from_target(cml))

    def test_mints_a_public_domain_reference(self):
        reference = self.converter.from_target(BENZENE_CML)["references"][0]

        self.assertTrue(reference["publicDomain"])
        self.assertEqual(reference["tags"], [PUBLIC_DOMAIN_TAG])
        self.assertEqual(reference["citation"], "CML")
        self.assertEqual(reference["access"], [])

    def test_mints_a_fresh_reference_id_per_conversion(self):
        converter = CmlConverter()

        self.assertNotEqual(
            converter.from_target(BENZENE_CML)["references"][0]["id"],
            converter.from_target(BENZENE_CML)["references"][0]["id"],
        )

    def test_records_the_resolver_url_of_the_document_name(self):
        converter = CmlConverter(base_url="https://example.test/ws")

        reference = converter.from_target(BENZENE_CML)["references"][0]

        self.assertEqual(reference["url"], "https://example.test/ws/benzene.cml")

    def test_encodes_the_resolved_name_in_the_resolver_url(self):
        converter = CmlConverter(base_url="https://example.test/ws")
        document = BENZENE_CML.replace(">benzene<", ">2-acetoxybenzoic acid<")

        reference = converter.from_target(document)["references"][0]

        self.assertEqual(
            reference["url"],
            "https://example.test/ws/2-acetoxybenzoic%20acid.cml",
        )

    def test_omits_the_url_without_a_base_url(self):
        reference = self.converter.from_target(BENZENE_CML)["references"][0]

        self.assertNotIn("url", reference)

    def test_omits_the_url_when_nothing_names_the_substance(self):
        converter = CmlConverter(base_url="https://example.test/ws")
        document = BENZENE_CML.replace(
            '<name dictRef="nameDict:unknown">benzene</name>', ""
        )

        self.assertNotIn("url", converter.from_target(document)["references"][0])

    def test_uses_the_converter_default_citation(self):
        reference = CmlConverter(citation="OPSIN").from_target(BENZENE_CML)[
            "references"
        ][0]

        self.assertEqual(reference["citation"], "OPSIN")

    def test_defaults_the_citation_to_the_format_name(self):
        reference = self.converter.from_target(BENZENE_CML)["references"][0]

        self.assertEqual(reference["citation"], "CML")

    def test_reads_the_structure_from_the_document_only(self):
        structure = self.converter.from_target(BENZENE_CML)["structure"]

        self.assertIn(" V2000", structure["molfile"])
        self.assertNotIn("smiles", structure)
        self.assertNotIn("_inchi", structure)
        self.assertNotIn("_inchiKey", structure)

    def test_ignores_anything_but_the_document(self):
        with self.assertRaises(ConversionError):
            self.converter.from_target(
                {"cml": BENZENE_CML, "smiles": "c1ccccc1"}
            )

    def test_carries_the_same_structure_on_the_moiety(self):
        payload = self.converter.from_target(BENZENE_CML)
        moiety = payload["moieties"][0]

        self.assertEqual(moiety["molfile"], payload["structure"]["molfile"])
        self.assertEqual(moiety["access"], [])
        self.assertEqual(moiety["references"], payload["structure"]["references"])

    def test_keeps_everything_public(self):
        payload = self.converter.from_target(BENZENE_CML)

        self.assertEqual(payload["access"], [])
        self.assertEqual(payload["structure"]["access"], [])

    def test_refuses_a_payload_it_cannot_read(self):
        with self.assertRaises(ConversionError):
            self.converter.from_target(42)

    def test_refuses_an_empty_document(self):
        with self.assertRaises(ConversionError):
            self.converter.from_target("")


class CmlConverterToTargetTests(unittest.TestCase):
    def setUp(self):
        self.converter = CmlConverter()
        self.payload = self.converter.from_target(BENZENE_CML)

    def test_renders_the_structure_back_to_cml(self):
        cml = self.converter.to_target(self.payload)

        self.assertIn("<molecule", cml)
        self.assertIn('elementType="C"', cml)

    def test_writes_the_substance_name(self):
        self.assertIn("<name>benzene</name>", self.converter.to_target(self.payload))

    def test_writes_a_default_molecule_id(self):
        self.assertIn('molecule id="m1"', self.converter.to_target(self.payload))

    def test_round_trips_a_substance_through_both_directions(self):
        molfile = cml_to_molfile(self.converter.to_target(self.payload))

        self.assertEqual(molfile, self.payload["structure"]["molfile"])

    def test_falls_back_to_the_first_moiety(self):
        payload = dict(self.payload)
        payload.pop("structure")

        self.assertIn('elementType="C"', self.converter.to_target(payload))

    def test_accepts_a_pydantic_model(self):
        class Model:
            def model_dump(self, *, by_alias=False, exclude_none=False):
                self.arguments = (by_alias, exclude_none)
                return self.payload

        model = Model()
        model.payload = self.payload

        self.assertIn("<cml", self.converter.to_target(model))
        # Field names must be the JSON aliases, and absent data must not appear.
        self.assertEqual(model.arguments, (True, True))

    def test_rejects_a_substance_without_a_molfile(self):
        with self.assertRaises(ConversionError):
            self.converter.to_target({"substanceClass": "chemical"})

    def test_rejects_a_payload_it_cannot_read(self):
        with self.assertRaises(ConversionError):
            self.converter.to_target(42)


if __name__ == "__main__":
    unittest.main()
