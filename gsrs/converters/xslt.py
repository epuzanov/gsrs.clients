"""Converter whose two transcriptions are written as XSLT 3.0 stylesheets.

The translation between GSRS document JSON and the other format is not written
in Python: a stylesheet holds it, and :class:`XsltConverter` only hands the
document over and decodes the answer. A stylesheet takes the whole document as
a single string parameter, so it can parse JSON through the XPath 3.1
``json-to-xml`` / ``xml-to-json`` pair or read the text directly, and nothing
here assumes which format it speaks.

XSLT 3.0 needs a real processor and the standard library has none. The
converter targets `SaxonC <https://pypi.org/project/saxonche/>`_ (Saxon-HE for
Python), which this module imports when it is imported: a missing processor is
an ``ImportError`` at import time rather than a conversion error. The converter
carries no format of its own: a direction whose stylesheet the caller did not
name hands its payload back unchanged, so a caller who wants a conversion says
which stylesheet performs it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from json import JSONDecodeError
from pathlib import Path
from threading import Lock
from typing import Any

from saxonche import PySaxonProcessor, PyXdmAtomicValue, PyXsltExecutable

from .base import ConversionError, Converter, as_mapping

__all__ = ["XsltConverter"]

#: Name of the string parameter every stylesheet reads its document from.
#: Both directions take the whole document as one string, so they share the
#: name and a stylesheet can be swapped for one in the other direction without
#: the caller knowing which way it runs.
_INPUT_PARAMETER = "input"

#: Directory the stylesheets that ship with the package are kept in, beside
#: this module. A stylesheet name a caller gives instead of a path is looked up
#: here, so a bundled stylesheet is named without the package directory.
_TEMPLATES_DIRECTORY = "templates"


class XsltConverter(Converter):
    """Convert GSRS document JSON to and from another format through XSLT.

    :meth:`from_target` takes a document in the other format — as JSON text, as
    ``bytes`` or as an already-parsed mapping — and returns the document JSON
    the import stylesheet derives from it.

    :meth:`to_target` takes GSRS document JSON, as a mapping or a pydantic
    model, and returns the document the export stylesheet derives from it. The
    document is returned as a ``dict`` rather than as text because it is JSON:
    :func:`json.dumps` writes it, and a caller can inspect it as it is.

    The stylesheets are the source of truth for every field mapping, so the
    converter keeps no mapping of its own and knows nothing about either format.
    ``export_stylesheet`` and ``import_stylesheet`` name the pair that speaks
    the format, and each is optional: a direction whose stylesheet is ``None``
    hands its payload back unchanged, so a caller who only needs one direction
    names only that one and a caller who wants no conversion at all passes
    neither.

    Both stylesheets are compiled in the constructor. Compiling is the slower
    half of a conversion and a converter outlives the documents it converts, so
    doing it once turns each later call into a run over an already prepared
    stylesheet. It also means a stylesheet that is missing, malformed or not
    XSLT 3.0 is reported when the converter is built instead of partway through
    a run. A stylesheet is a path, or the bare name of one that ships in this
    package, which is looked up in its ``templates`` directory. A converter
    with no stylesheet at all compiles nothing, though it still holds the
    processor the two directions would have run on.
    """

    def __init__(
        self,
        *,
        export_stylesheet: str | Path | None = None,
        import_stylesheet: str | Path | None = None,
    ) -> None:
        self._processor = PySaxonProcessor(license=False)
        self._context = self._processor.parse_xml(xml_text="<conversion/>")
        self._export = self._compile_stylesheet(export_stylesheet)
        self._import = self._compile_stylesheet(import_stylesheet)
        # One executable carries the parameters of the run it is on, so two
        # threads converting at once through one converter would overwrite each
        # other's document. A client may share one converter between threads,
        # so the runs are serialized here rather than left to the caller.
        self._lock = Lock()

    def from_target(self, payload: Any) -> dict[str, Any]:
        """Convert a payload in the other format into GSRS document JSON.

        ``payload`` is that document: JSON text, ``bytes``, a mapping or a
        pydantic model. The result is the GSRS document the import stylesheet
        reads from it, as a plain ``dict``. Without an import stylesheet the
        payload is handed back unchanged as a plain ``dict``, since there is no
        conversion to perform; anything that is not already a mapping is
        refused, as there is no stylesheet to read it.
        """
        document = None
        if self._import is None:
            if not isinstance(payload, Mapping):
                raise ConversionError(
                    "Expected a mapping for the GSRS document, not "
                    f"{type(payload).__name__}."
                )
            return dict(payload)
        with self._lock:
            try:
                self._import.set_parameter(
                    _INPUT_PARAMETER,
                    self._prepare_document(payload),
                )
                document = json.loads(self._import.apply_templates_returning_string(
                    xdm_node=self._context
                ))
                if isinstance(document, str):
                    document = json.loads(document)
            except JSONDecodeError as exc:
                raise ConversionError("Cannot read the JSON document.") from exc
            except Exception as exc:
                raise ConversionError(f"Conversion failed: {exc}") from exc
        if not isinstance(document, Mapping):
            raise ConversionError(
                "Expected the stylesheet to read a document object from the "
                f"target document, not {type(document).__name__}."
            )
        return dict(document)

    def to_target(self, payload: Any) -> dict[str, Any]:
        """Convert GSRS document JSON into a document in the other format.

        ``payload`` is GSRS document JSON, as a mapping or a pydantic model. The
        result is the document the export stylesheet renders from it, as a plain
        ``dict`` ready to be serialized. Without an export stylesheet the payload
        is handed back unchanged as a plain ``dict``, since there is no
        conversion to perform; anything that is not already a mapping is
        refused, as there is no stylesheet to read it.
        """
        document = None
        if self._export is None:
            if not isinstance(payload, Mapping):
                raise ConversionError(
                    "Expected a mapping for the target document, not "
                    f"{type(payload).__name__}."
                )
            return dict(payload)
        with self._lock:
            try:
                self._export.set_parameter(
                    _INPUT_PARAMETER,
                    self._prepare_document(payload),
                )
                document = json.loads(self._export.apply_templates_returning_string(
                    xdm_node=self._context
                ))
                if isinstance(document, str):
                    document = json.loads(document)
            except JSONDecodeError as exc:
                raise ConversionError("Cannot read the JSON document.") from exc
            except Exception as exc:
                raise ConversionError(f"Conversion failed: {exc}") from exc
        if not isinstance(document, Mapping):
            raise ConversionError(
                "Expected the stylesheet to render a target object, not "
                f"{type(document).__name__}."
            )
        return dict(document)

    def _compile_stylesheet(self, stylesheet: str | Path | None) -> PyXsltExecutable | None:
        """Return ``stylesheet`` compiled, or ``None`` when none was named.

        A stylesheet is a path, or the bare name of one that ships in this
        package: when the caller's path does not exist the name is looked up in
        the ``templates`` directory beside this file, so a bundled stylesheet
        can be named without the caller resolving the package directory.

        A caller-supplied stylesheet is compiled eagerly so a typo is reported
        as a missing file rather than as a processor error halfway through the
        run, and a malformed or non-XSLT-3.0 stylesheet is reported the same
        way.
        """
        if stylesheet is None:
            return None
        path = Path(stylesheet).expanduser()
        if not path.is_file():
            path = Path(__file__).parent / _TEMPLATES_DIRECTORY / str(stylesheet)
        if path.is_file():
            try:
                return self._processor.new_xslt30_processor().compile_stylesheet(stylesheet_file=str(path))
            except Exception as exc:
                raise ConversionError(f"{path.name} failed: {exc}") from exc
        raise ConversionError(f"XSLT stylesheet not found: {path}")

    def _prepare_document(self, payload: Any) -> PyXdmAtomicValue:
        """Return ``payload`` as a ``PyXdmAtomicValue`` a stylesheet can read.

        A document arrives over the wire as JSON text, so ``str`` and ``bytes``
        are decoded and parsed; a mapping or a pydantic model is taken as it
        stands. Anything else, a blank document and malformed JSON are
        rejected: the stylesheet would otherwise run over nothing and answer
        with a document that hides the mistake. The parsed document is handed
        over as JSON text, which is what every stylesheet declares its
        ``input`` parameter as.
        """
        if isinstance(payload, bytes):
            try:
                payload = payload.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ConversionError(
                    "Cannot decode a document as UTF-8."
                ) from exc

        if isinstance(payload, str):
            if not payload.strip():
                raise ConversionError("Cannot convert an empty document.")
            try:
                document = json.loads(payload)
            except JSONDecodeError as exc:
                raise ConversionError(
                    "Cannot convert a malformed document."
                ) from exc
        else:
            document = as_mapping(payload)

        if not isinstance(document, Mapping):
            raise ConversionError(
                f"Cannot read a document from {type(document).__name__}."
            )
        return self._processor.make_string_value(json.dumps(document))
