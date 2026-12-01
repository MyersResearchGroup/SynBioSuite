"""Changing a study's collections: unlinking members and submitting SBOL."""
import os
import tempfile

import requests
import sbol2

from .. import http, sbol_globals
from ..errors import ApiError
from .client import _headers, _post, _refused, _send
from .reads import members

# SynBioHub /submit overwrite_merge 3: merge, and overwrite objects whose URIs
# already exist. 0 and 1 belong to the create-a-new-collection flow and are
# rejected when rootCollections is set.
MERGE_AND_OVERWRITE = 3

# /submit answers only once SynBioHub has parsed and stored the whole document.
SUBMIT_TIMEOUT = (5, 120)

# A read timeout: SynBioHub may still be storing the upload.
SUBMIT_OUTCOME_UNKNOWN = (
    "SynBioHub did not answer in time, so whether the upload was applied is "
    "unknown; SynBioHub may still finish it. Sending the same request again is "
    "safe: it writes the same objects and member list. GET the collection to check."
)
# A connect timeout: no request left the server.
SUBMIT_NOT_SENT = (
    "SynBioHub did not accept a connection in time. Nothing was submitted; "
    "retrying is safe."
)


def remove_member(ctx, collection_uri, member_uri):
    """Unlink one member from a collection, leaving the object itself in place.

    removeMembership only drops the sbol:member link, so a cleared collection
    can be refilled by submitting again and nobody's SBOL objects are lost.
    """
    # NEVER call <uri>/remove here: that deletes the object itself and every
    # reference to it, in this study and any other that uses it.
    endpoint = http.rebase_uri(ctx.sbh_url, collection_uri) + "/removeMembership"
    response = _post(ctx, endpoint, accept="text/plain", data={"member": member_uri})
    if response.status_code == 403:
        # The spec's Forbidden: the token is fine but may not change this collection.
        raise ApiError(403, f"SynBioHub did not allow removing members from {collection_uri}")
    if not response.ok:
        raise _refused(f"Removing {member_uri} failed", response)


def submit(ctx, collection, doc):
    """Add the document's objects to the study's sub-collection for `collection`.

    Ported from pranav_dev's upload_to_sbh. Adds the sub-collection object to
    `doc`, so count doc's objects before calling this. The caller holds
    sbol_globals.LOCK from reading the document: the sub-collection is built
    under the homespace that read set.
    """
    subcollection_uri = ctx.subcollection_uri(collection["import_type"])
    # overwrite_merge=3 replaces the sub-collection, member list included, so
    # the members it has now are listed again; leaving any out would unlink
    # it. Hence members(), not list_items(): it misses none. Then the
    # document's new objects: an identity already under sbh_prefix names an
    # object SynBioHub holds, and is not listed.
    try:
        current = members(ctx, subcollection_uri)
    except ApiError as error:
        if error.status == 504:  # a timeout, and /submit has not been sent yet
            raise ApiError(504, SUBMIT_NOT_SENT) from error
        raise
    new =[tl.identity for tl in doc if not tl.identity.startswith(ctx.sbh_prefix)]

    with sbol_globals.LOCK, tempfile.TemporaryDirectory() as directory:
        subcollection = sbol2.Collection(collection["import_type"])
        subcollection.members = current + new
        doc.addCollection(subcollection)

        path = os.path.join(directory, "submit.xml")
        with sbol_globals.validation_disabled():
            doc.write(path)
        with open(path, "rb") as fobj:
            response = _send(ctx, _post_submission, f"{ctx.sbh_url}/submit",
                             headers=_headers(ctx, "text/plain"),
                             files={"files": fobj},
                             data={"rootCollections": ctx.study_uri,
                                   "overwrite_merge": MERGE_AND_OVERWRITE},
                             timeout=SUBMIT_TIMEOUT)
    if not response.ok:
        raise _refused("SynBioHub submit failed", response)


def _post_submission(url, **kwargs):
    """http.post, telling apart a submit that never left from one with no answer."""
    try:
        return http.post(url, **kwargs)
    except requests.ConnectTimeout as error:  # also a Timeout, so first
        raise ApiError(504, SUBMIT_NOT_SENT) from error
    except requests.Timeout as error:
        raise ApiError(504, SUBMIT_OUTCOME_UNKNOWN) from error
