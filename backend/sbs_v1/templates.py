"""GET /<collection>/template: the Excel-to-SBOL workbook, its SBH_* sheets filled from the study.

The workbook download and the table filling are the legacy helpers, imported
rather than copied; only the SynBioHub queries are new, so they go through
synbiohub.lookup() and its guarded client. LOOKUPS is the legacy handler's
per-template table, ported as data.
"""
from io import BytesIO
from typing import NamedTuple, Optional

import requests
from openpyxl import load_workbook

from sbs_server.app.downloadTemplates import expand_table_in_xlsm, fetch_template_bytes

from . import synbiohub
from .errors import ApiError


class Lookup(NamedTuple):
    sheet: str
    table: str
    role: Optional[str] = None
    rdf_type: Optional[str] = None


# Keyed by the x-sbs-collections `template` value. Each entry fills one
# [displayId, uri] table. A template with no entry (resources) is returned
# exactly as downloaded, as the legacy handler does.
LOOKUPS = {
    "synbio.object-type.strains": (
        # NCIT:C14419 = chassis (the host organism)
        Lookup("SBH_chassis_collections", "SBH_chassis_collections",
               role="http://identifiers.org/ncit/NCIT:C14419"),
        # SO:0000637 = engineered plasmid
        Lookup("SBH_plasmids_collections", "SBH_plasmids_collections",
               role="http://identifiers.org/so/SO:0000637"),
    ),
    "synbio.object-type.sample-designs": (
        # NCIT:C48164 = media (growth medium)
        Lookup("SBH_media_collection", "SBH_media_collection",
               role="http://identifiers.org/ncit/NCIT:C48164"),
        # BioPAX SmallMolecule = chemical; an sbol:type, not a role
        Lookup("SBH_chemicals_collection", "SBH_chemicals_collection",
               rdf_type="http://www.biopax.org/release/biopax-level3.owl#SmallMolecule"),
        # NCIT C97158 = strain. The obo purl form (not identifiers.org) is
        # intentional, inherited from legacy: it is how the data is stored.
        Lookup("SBH_strains_collection", "SBH_strains_collection",
               role="http://purl.obolibrary.org/obo/NCIT_C97158"),
    ),
    "synbio.object-type.study-data": (
        # SynBioSuite's own term for a sample design
        Lookup("SBH_sampledesigns_collection", "SBH_sampledesigns_collection",
               role="https://wiki.synbiohub.org/wiki/Terms/SynBioSuite#SampleDesign"),
    ),
}


def build_template(ctx, template_id: str, name: str) -> tuple[bytes, str]:
    """The filled workbook's bytes and its file name (the upstream template's own).

    `name` is the collection's name, used only in error messages.
    """
    blank, filename = _fetch(template_id, name)
    lookups = LOOKUPS.get(template_id, ())
    if not lookups:
        return blank, filename

    # Rows are queried before the workbook is touched, so a SynBioHub failure
    # costs no parsing.
    filled = [(lookup, synbiohub.lookup(ctx, role=lookup.role, rdf_type=lookup.rdf_type))
              for lookup in lookups]
    wb = load_workbook(BytesIO(blank), keep_vba=True)  # as legacy: keeps the macros
    for lookup, rows in filled:
        expand_table_in_xlsm(wb, sheet_name=lookup.sheet, table_name=lookup.table, new_rows=rows)
    output = BytesIO()
    wb.save(output)
    return output.getvalue(), filename


def _fetch(template_id, name):
    """The blank workbook from GitHub. Messages carry no URL, path or exception text."""
    try:
        return fetch_template_bytes(template_id)
    except ValueError as error:  # the spec names a template the legacy table lacks
        raise ApiError(500, f"/{name} has no known template") from error
    except requests.RequestException as error:
        raise ApiError(502, f"could not fetch the {name} template") from error
