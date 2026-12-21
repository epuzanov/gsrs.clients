"""Converter between GSRS substance JSON and the FHIR SMS profile.

:class:`~gsrs.converters.XsltConverter` names no format of its own: a caller
names the stylesheet pair that speaks one. This module names the pair that
speaks the EMA SPOR SMS profile, so a caller who wants it has a converter to
instantiate instead of two paths to repeat.
"""

from __future__ import annotations

from .xslt import XsltConverter

__all__ = ["FhirSMSSubstanceConverter"]

#: Bundled stylesheet that renders substance JSON as an SMS
#: ``SubstanceDefinition``.
_EXPORT_STYLESHEET = "export-substance-ema-fhir-json.xsl"

#: Bundled stylesheet that reads an SMS ``SubstanceDefinition`` into substance
#: JSON.
_IMPORT_STYLESHEET = "import-substance-ema-fhir-json.xsl"


class FhirSMSSubstanceConverter(XsltConverter):
    """Convert between GSRS substance JSON and the FHIR SMS profile.

    The mapping lives in the bundled ``export-substance-ema-fhir-json.xsl``
    and ``import-substance-ema-fhir-json.xsl`` pair, which fills in the SPOR
    referential list terms the EMA SMS server expects, and is compiled when
    the converter is built.
    """

    def __init__(self) -> None:
        super().__init__(
            export_stylesheet=_EXPORT_STYLESHEET,
            import_stylesheet=_IMPORT_STYLESHEET,
        )
