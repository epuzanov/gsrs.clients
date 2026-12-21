"""CML converter and the MOL<->CML transcription helpers it is built from.

Chemical Markup Language is the exchange format `OPSIN
<https://www.ebi.ac.uk/opsin/>`_ answers in: it carries the molecule name
together with full 2D coordinates, element types and bond orders, which is
everything a V2000 connection table needs. :class:`CmlConverter` therefore reads
a ``cml`` document into GSRS substance JSON and renders substance JSON back into
``cml``.

The two transcriptions are exposed on their own as :func:`cml_to_molfile` and
:func:`molfile_to_cml` because they are useful without a substance around them.
"""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote
from uuid import uuid4
from xml.sax.saxutils import escape, quoteattr

from .base import ConversionError, Converter, as_mapping

__all__ = [
    "DEFAULT_CITATION",
    "PUBLIC_DOMAIN_TAG",
    "SYSTEMATIC_NAME_TYPE",
    "CmlConverter",
    "cml_to_molfile",
    "molfile_to_cml",
]

#: Tag carried by the reference that releases the generated name and structure.
PUBLIC_DOMAIN_TAG = "PUBLIC_DOMAIN_RELEASE"

#: Name type used for a systematic IUPAC name (see ``Name._NAME_TYPE_LABELS``).
SYSTEMATIC_NAME_TYPE = "sys"

#: Citation recorded on the reference when the caller does not name one.
DEFAULT_CITATION = "CML"

#: Suffix of the resolver endpoint a payload was fetched from.
RESOLVER_SUFFIX = ".cml"

#: MOL bond orders, indexed by CML ``order``.
_BOND_ORDERS = {"S": 1, "D": 2, "T": 3, "A": 4}

#: MOL bond types, indexed back to CML ``order``.
_CML_BOND_ORDERS = {order: name for name, order in _BOND_ORDERS.items()}

#: CML bond orders that have no MOL equivalent and are always written as single.
_UNMAPPED_BOND_ORDER = 1

#: Hydrogen isotope symbols, mapped to the MOL mass difference field and back.
_HYDROGEN_ISOTOPES = {"H": 0, "D": 1, "T": 2}
_ISOTOPE_HYDROGENS = {
    difference: symbol
    for symbol, difference in _HYDROGEN_ISOTOPES.items()
    if difference
}


def _local_name(tag: str) -> str:
    """Strip the CML namespace from ``tag``."""
    return tag.rpartition("}")[2]


def _molecule_of(root: ElementTree.Element) -> ElementTree.Element | None:
    for element in root.iter():
        if _local_name(element.tag) == "molecule":
            return element
    return None


def _cml_name_of(cml: str) -> str | None:
    """Return the ``<name>`` text of a CML document, or ``None``."""
    try:
        molecule = _molecule_of(ElementTree.fromstring(cml))
    except ElementTree.ParseError:
        return None
    if molecule is None:
        return None
    for element in molecule.iter():
        if _local_name(element.tag) != "name":
            continue
        text = (element.text or "").strip()
        if text:
            return text
    return None


def _cml_atoms(molecule: ElementTree.Element) -> list[dict[str, Any]]:
    """Read the CML ``atomArray`` of ``molecule`` in document order."""
    atoms: list[dict[str, Any]] = []
    for element in molecule.iter():
        if _local_name(element.tag) != "atom":
            continue
        atom_id = element.get("id")
        if not atom_id:
            continue
        symbol = element.get("elementType") or "C"
        mass_difference = 0
        if symbol in _HYDROGEN_ISOTOPES:
            mass_difference = _HYDROGEN_ISOTOPES[symbol]
            symbol = "H"
        atoms.append(
            {
                "id": atom_id,
                "symbol": symbol,
                "x": float(element.get("x2") or 0.0),
                "y": float(element.get("y2") or 0.0),
                "z": float(element.get("z2") or 0.0),
                "charge": int(element.get("formalCharge") or 0),
                "mass_difference": mass_difference,
            }
        )
    return atoms


def _cml_bonds(
    molecule: ElementTree.Element,
    index_by_id: dict[str, int],
) -> list[tuple[int, int, int]]:
    """Read the CML ``bondArray`` of ``molecule`` as 1-based MOL bonds."""
    bonds: list[tuple[int, int, int]] = []
    for element in molecule.iter():
        if _local_name(element.tag) != "bond":
            continue
        references = (element.get("atomRefs2") or "").split()
        if len(references) != 2:
            continue
        source, target = (index_by_id.get(reference) for reference in references)
        if source is None or target is None:
            continue
        order = _BOND_ORDERS.get(element.get("order") or "S", _UNMAPPED_BOND_ORDER)
        bonds.append((source, target, order))
    return bonds


def cml_to_molfile(cml: str) -> str:
    """Convert a CML document to a V2000 MOL block.

    Coordinates come from ``x2``/``y2``, bonds from ``atomRefs2`` plus ``order``
    and charges from ``formalCharge``. The atoms the document lists are
    transcribed as they are: a writer that already lists hydrogens explicitly
    must not have them expanded a second time.

    Raises :class:`~gsrs.converters.ConversionError` when the document is empty,
    is not XML at all, or carries no molecule or no atoms.
    """
    if not cml or not cml.strip():
        raise ConversionError("Cannot convert an empty CML document.")
    try:
        root = ElementTree.fromstring(cml)
    except ElementTree.ParseError as exc:
        raise ConversionError("Cannot convert a malformed CML document.") from exc

    molecule = _molecule_of(root)
    if molecule is None:
        raise ConversionError("CML document contains no molecule.")

    atoms = _cml_atoms(molecule)
    if not atoms:
        raise ConversionError("CML document contains no atoms.")

    # CML orders atoms by document position, and bonds reference them by ``id``.
    index_by_id = {atom["id"]: index for index, atom in enumerate(atoms, start=1)}
    bonds = _cml_bonds(molecule, index_by_id)

    # V2000 atom line: x/y/z, symbol, mass difference, charge, then the stereo,
    # valence, mapping and flag fields this conversion does not use.
    rows = [
        "{:>10.4f}{:>10.4f}{:>10.4f} {:<3}{:>2}{:>3}{:>3}{:>3}{:>3}{:>3}{:>3}{:>3}"
        "{:>3}{:>3}{:>3}{:>3}".format(
            atom["x"],
            atom["y"],
            atom["z"],
            atom["symbol"],
            atom["mass_difference"],
            atom["charge"],
            *[0] * 11,
        )
        for atom in atoms
    ]

    # V2000 bond line: first atom, second atom, bond type, bond stereo.
    bond_rows = [
        "{:>3}{:>3}{:>3}{:>3}".format(source, target, order, 0)
        for source, target, order in bonds
    ]

    table = [
        "",
        "  CML",
        "",
        "{:>3}{:>3}  0  0  0  0  0  0  0  0999 V2000".format(len(atoms), len(bonds)),
        *rows,
        *bond_rows,
        "M  END",
    ]
    return "\n".join(table) + "\n"


def _molfile_coordinate(field: str) -> float:
    try:
        return float(field.strip() or 0.0)
    except ValueError:
        return 0.0


def _molfile_charges(lines: list[str], atom_count: int) -> dict[int, int]:
    """Read ``M  CHG`` records into a 1-based atom index -> charge map."""
    charges: dict[int, int] = {}
    for line in lines:
        if not line.startswith("M  CHG"):
            continue
        fields = line[6:].split()
        if not fields:
            continue
        try:
            count = int(fields[0])
            for number, charge in list(zip(fields[1::2], fields[2::2]))[:count]:
                index = int(number)
                if 1 <= index <= atom_count:
                    charges[index] = int(charge)
        except ValueError:
            continue
    return charges


def _molfile_atom(line: str, number: int, charges: dict[int, int]) -> dict[str, Any]:
    """Read one V2000 atom line, honouring any ``M  CHG`` override."""
    symbol = line[31:34].strip() or "C"
    mass_difference = line[34:36].strip()
    try:
        difference = int(mass_difference) if mass_difference else 0
    except ValueError:
        difference = 0
    if symbol == "H" and difference in _ISOTOPE_HYDROGENS:
        symbol = _ISOTOPE_HYDROGENS[difference]
        difference = 0
    charge = charges.get(number)
    if charge is None:
        field = line[36:39].strip()
        try:
            charge = int(field) if field else 0
        except ValueError:
            charge = 0
    return {
        "id": f"a{number}",
        "symbol": symbol,
        "x": _molfile_coordinate(line[0:10]),
        "y": _molfile_coordinate(line[10:20]),
        "z": _molfile_coordinate(line[20:30]),
        "charge": charge,
        "mass_difference": difference,
    }


def molfile_to_cml(
    molfile: str,
    *,
    name: str | None = None,
    molecule_id: str = "m1",
) -> str:
    """Convert a V2000 MOL block to a CML document.

    ``name``, when given, is written as the molecule's ``<name>``. Raises
    :class:`~gsrs.converters.ConversionError` when ``molfile`` is empty,
    truncated or has no atoms.
    """
    if not molfile or not molfile.strip():
        raise ConversionError("Cannot convert an empty MOL file to CML.")
    lines = molfile.splitlines()
    if len(lines) < 4:
        raise ConversionError("MOL file has no counts line.")
    try:
        atom_count = int(lines[3][0:3])
        bond_count = int(lines[3][3:6])
    except ValueError as exc:
        raise ConversionError("MOL counts line is malformed.") from exc
    if atom_count <= 0:
        raise ConversionError("MOL file contains no atoms.")

    atom_lines = lines[4 : 4 + atom_count]
    if len(atom_lines) != atom_count:
        raise ConversionError("MOL file is truncated.")
    bond_lines = lines[4 + atom_count : 4 + atom_count + bond_count]
    if len(bond_lines) != bond_count:
        raise ConversionError("MOL file is truncated.")

    charges = _molfile_charges(lines[4 + atom_count + bond_count :], atom_count)
    atoms = [
        _molfile_atom(line, number, charges)
        for number, line in enumerate(atom_lines, start=1)
    ]

    atom_rows = []
    for atom in atoms:
        fields = [
            f"id={quoteattr(atom['id'])}",
            f"elementType={quoteattr(atom['symbol'])}",
            f'x2="{atom["x"]:.4f}"',
            f'y2="{atom["y"]:.4f}"',
        ]
        if atom["z"]:
            fields.append(f'z2="{atom["z"]:.4f}"')
        if atom["charge"]:
            fields.append(f'formalCharge="{atom["charge"]}"')
        atom_rows.append("      <atom " + " ".join(fields) + "/>")

    bond_rows = []
    for offset, line in enumerate(bond_lines):
        try:
            source = int(line[0:3])
            target = int(line[3:6])
            order = int(line[6:9])
        except ValueError as exc:
            raise ConversionError("MOL bond line is malformed.") from exc
        if not 1 <= source <= atom_count or not 1 <= target <= atom_count:
            raise ConversionError("MOL bond refers to a missing atom.")
        bond_rows.append(
            "      <bond id={} atomRefs2={} order={}/>".format(
                quoteattr(f"a{source}_a{target}_{offset + 1}"),
                quoteattr(f"a{source} a{target}"),
                quoteattr(_CML_BOND_ORDERS.get(order, "S")),
            )
        )

    body = [f"  <molecule id={quoteattr(molecule_id)}>"]
    if name:
        body.append(f"    <name>{escape(name)}</name>")
    body.append("    <atomArray>")
    body.extend(atom_rows)
    body.append("    </atomArray>")
    if bond_rows:
        body.append("    <bondArray>")
        body.extend(bond_rows)
        body.append("    </bondArray>")
    body.append("  </molecule>")

    document = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<cml xmlns="http://www.xml-cml.org/schema" convention="conventions:molecular">',
        *body,
        "</cml>",
    ]
    return "\n".join(document) + "\n"


class CmlConverter(Converter):
    """Convert GSRS substance JSON to and from CML.

    :meth:`from_target` takes a CML document and wraps it in the public
    substance shape GSRS expects: one systematic name, one structure with the
    transcribed ``molfile``, one moiety carrying the same structure, and a
    ``PUBLIC_DOMAIN_RELEASE`` reference that all three cite. The document is the
    whole payload: its own ``<name>`` element names the substance, and nothing
    about the payload is read from anywhere else.

    :meth:`to_target` renders substance JSON back into CML by transcribing the
    structure's ``molfile``, naming the molecule after the substance.

    The constructor only records where the document came from: ``citation`` is
    written on the reference, and ``base_url`` is the resolver endpoint the
    document was fetched from, so the reference can point back at it.
    """

    def __init__(
        self,
        *,
        citation: str = DEFAULT_CITATION,
        base_url: str = "",
    ) -> None:
        self.citation = citation
        self.base_url = base_url.rstrip("/")

    def _url_of(self, name: str | None) -> str | None:
        """Return the resolver URL a payload named ``name`` was fetched from."""
        if not self.base_url or not name:
            return None
        return f"{self.base_url}/{quote(name.strip(), safe='')}{RESOLVER_SUFFIX}"

    def from_target(self, payload: Any) -> dict[str, Any]:
        """Convert a CML document into GSRS substance JSON.

        ``payload`` is the document itself, as a ``str``. Its ``molfile`` is
        transcribed from the atoms and bonds it lists, the substance is named
        after its ``<name>`` element, and the reference points back at
        ``base_url`` for that name when the converter knows one.
        """
        if not isinstance(payload, str):
            raise ConversionError(
                f"Cannot read a CML document from {type(payload).__name__}."
            )

        molfile = cml_to_molfile(payload)
        resolved_name = _cml_name_of(payload)
        resolved_url = self._url_of(resolved_name)

        reference_id = str(uuid4())
        reference: dict[str, Any] = {
            "id": reference_id,
            "citation": self.citation,
            "publicDomain": True,
            "tags": [PUBLIC_DOMAIN_TAG],
            "access": [],
        }
        if resolved_url:
            reference["url"] = resolved_url

        structure: dict[str, Any] = {
            "molfile": molfile,
            "access": [],
            "references": [reference_id],
        }

        # The document describes a single connected structure, so the substance
        # is one moiety carrying the same public structure.
        moiety: dict[str, Any] = {
            "molfile": molfile,
            "access": [],
            "references": [reference_id],
        }

        substance: dict[str, Any] = {
            "substanceClass": "chemical",
            "access": [],
            "references": [reference],
            "structure": structure,
            "moieties": [moiety],
        }
        if resolved_name:
            substance["names"] = [
                {
                    "name": resolved_name,
                    "type": SYSTEMATIC_NAME_TYPE,
                    "access": [],
                    "references": [reference_id],
                }
            ]
        return substance

    def to_target(self, payload: Any) -> str:
        """Render a substance payload as a CML document.

        The structure's ``molfile`` is the source of truth; a substance without
        one cannot be expressed as CML and raises
        :class:`~gsrs.converters.ConversionError`. The document is named after
        the substance's first name.
        """
        mapping = as_mapping(payload)
        return molfile_to_cml(
            _molfile_of(mapping),
            name=_name_of(mapping),
        )


def _molfile_of(substance: Mapping[str, Any]) -> str:
    """Return the ``molfile`` of ``substance``, preferring its structure."""
    candidates = [substance.get("structure")]
    moieties = substance.get("moieties")
    if isinstance(moieties, list):
        candidates.extend(moieties)
    for candidate in candidates:
        if isinstance(candidate, Mapping) and candidate.get("molfile"):
            return str(candidate["molfile"])
    raise ConversionError("Substance has no molfile to convert into CML.")


def _name_of(substance: Mapping[str, Any]) -> str | None:
    """Return the first name carried by ``substance``, if any."""
    names = substance.get("names")
    if not isinstance(names, list):
        return None
    for name in names:
        if isinstance(name, Mapping) and name.get("name"):
            return str(name["name"])
    return None
