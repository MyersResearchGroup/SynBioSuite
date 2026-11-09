"""Turning an uploaded file into an sbol2.Document.

Ported from pranav_dev's api/ingest.py. A collection accepts Excel, SBOL, or
both (its "accepts" in x-sbs-collections). Excel conversion is not ported yet,
so an accepted workbook is a 501 for now.
"""
import os
import tempfile
from xml.sax import SAXParseException

import sbol2

from . import sbol_globals
from .errors import ApiError

EXCEL = "excel"
SBOL = "sbol"
EXCEL_EXTENSIONS = (".xlsx", ".xlsm")
SBOL_EXTENSIONS = (".xml", ".rdf", ".sbol")

_KIND_LABEL = {EXCEL: "an Excel workbook (.xlsx/.xlsm)", SBOL: "SBOL XML (.xml)"}


def load_document(collection, file):
    """Check the upload against the collection and return it as SBOL.

    The caller holds sbol_globals.LOCK until the document is submitted: it is
    read under the collection's homespace, and the sub-collection that submit
    creates is built under that same setting.
    """
    filename = (getattr(file, "filename", "") or "").strip()
    if not filename:
        raise ApiError(400, "No file was uploaded")

    kind, extension = _classify(filename)
    _require_accepted(collection, kind, extension)
    if kind == EXCEL:
        raise ApiError(501, "Excel uploads are not implemented yet")

    # A fixed name inside a fresh directory: the caller's filename never
    # reaches the disk, and the directory goes away whatever happens.
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "upload" + extension)
        file.save(path)
        doc = _read_sbol(collection, path)

    if not len(doc):
        raise ApiError(400, f"{filename} produced no SBOL objects.")
    return doc


def _classify(filename):
    extension = os.path.splitext(filename)[1].lower()
    if extension in EXCEL_EXTENSIONS:
        return EXCEL, extension
    if extension in SBOL_EXTENSIONS:
        return SBOL, extension
    raise ApiError(400, f'Unsupported file type "{extension or filename}". Expected one of: '
                        f'{", ".join(EXCEL_EXTENSIONS + SBOL_EXTENSIONS)}')


def _require_accepted(collection, kind, extension):
    if kind not in collection["accepts"]:
        accepted = " or ".join(_KIND_LABEL[k] for k in sorted(collection["accepts"]))
        raise ApiError(415, f'/{collection["name"]} does not accept {extension} files; '
                            f"it takes {accepted}")


def _read_sbol(collection, path):
    with sbol_globals.LOCK:
        sbol_globals.use_homespace(collection["homespace"])
        doc = sbol2.Document()
        try:
            doc.read(path)
        except SAXParseException as error:
            # str(error) starts with the temp file's path; this leaves it out.
            raise ApiError(400, f"Could not parse the SBOL file: {error.getMessage()} "
                                f"(line {error.getLineNumber()}, column {error.getColumnNumber()})")
        except Exception as error:
            message = str(error).replace(os.path.dirname(path) + os.sep, "")
            raise ApiError(400, f"Could not parse the SBOL file: {message}")
        return doc
