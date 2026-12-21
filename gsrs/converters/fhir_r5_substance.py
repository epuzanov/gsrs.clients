"""Converter between GSRS substance JSON and FHIR R5 ``SubstanceDefinition``.

:class:`~gsrs.converters.XsltConverter` names no format of its own: a caller
names the stylesheet pair that speaks one. This module names the pair that
speaks plain FHIR R5, so a caller who wants it has a converter to instantiate
instead of two paths to repeat.
"""

from __future__ import annotations

from .xslt import XsltConverter

__all__ = ["FhirR5SubstanceConverter"]

#: Bundled stylesheet that renders substance JSON as a ``SubstanceDefinition``.
_EXPORT_STYLESHEET = "export-substance-gsrs-fhir-json.xsl"

#: Bundled stylesheet that reads a ``SubstanceDefinition`` into substance JSON.
_IMPORT_STYLESHEET = "import-substance-gsrs-fhir-json.xsl"


class FhirR5SubstanceConverter(XsltConverter):
    """Convert between GSRS substance JSON and FHIR R5 ``SubstanceDefinition``.

    The mapping lives in the bundled ``export-substance-gsrs-fhir-json.xsl``
    and ``import-substance-gsrs-fhir-json.xsl`` pair, which is compiled when
    the converter is built.
    """

    def __init__(self) -> None:
        super().__init__(
            export_stylesheet=_EXPORT_STYLESHEET,
            import_stylesheet=_IMPORT_STYLESHEET,
        )
