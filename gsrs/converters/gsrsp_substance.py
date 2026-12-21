"""Converter between GSRS substance JSON and the GSRS Portable format.

:class:`~gsrs.converters.XsltConverter` names no format of its own: a caller
names the stylesheet pair that speaks one. This module names the pair that
speaks GSRS Portable, so a caller who wants it has a converter to instantiate
instead of two paths to repeat.
"""

from __future__ import annotations

from .xslt import XsltConverter

__all__ = ["GSRSPSubstanceConverter"]

#: Bundled stylesheet that renders substance JSON as a GSRS Portable document.
_EXPORT_STYLESHEET = "export-substance-gsrsp.xsl"

#: Bundled stylesheet that reads a GSRS Portable document into substance JSON.
_IMPORT_STYLESHEET = "import-substance-gsrsp.xsl"


class GSRSPSubstanceConverter(XsltConverter):
    """Convert between GSRS substance JSON and the GSRS Portable format.

    The mapping lives in the bundled ``export-substance-gsrsp.xsl`` and
    ``import-substance-gsrsp.xsl`` pair, which is compiled when the converter
    is built.
    """

    def __init__(self) -> None:
        super().__init__(
            export_stylesheet=_EXPORT_STYLESHEET,
            import_stylesheet=_IMPORT_STYLESHEET,
        )
