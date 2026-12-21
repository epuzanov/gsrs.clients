"""Converters between GSRS substance JSON and the supported exchange formats.

A converter translates outward with ``from_target`` — a payload in another
format becomes the GSRS substance JSON a client returns — and inward with
``to_target``, which renders substance JSON back into that format.
"""

from .base import ConversionError, Converter, as_mapping
from .cml import (
    DEFAULT_CITATION,
    PUBLIC_DOMAIN_TAG,
    SYSTEMATIC_NAME_TYPE,
    CmlConverter,
    cml_to_molfile,
    molfile_to_cml,
)
from .fhir_r5_substance import FhirR5SubstanceConverter
from .fhir_sms_substance import FhirSMSSubstanceConverter
from .gsrsp_substance import GSRSPSubstanceConverter
from .xslt import XsltConverter

__all__ = [
    "DEFAULT_CITATION",
    "PUBLIC_DOMAIN_TAG",
    "SYSTEMATIC_NAME_TYPE",
    "CmlConverter",
    "ConversionError",
    "Converter",
    "FhirR5SubstanceConverter",
    "FhirSMSSubstanceConverter",
    "GSRSPSubstanceConverter",
    "XsltConverter",
    "as_mapping",
    "cml_to_molfile",
    "molfile_to_cml",
]
