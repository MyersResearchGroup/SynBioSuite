"""Reading, filling and emptying a study's collections on SynBioHub.

Every call goes through http.get/post, so the public-address guard applies, and
every failure leaves here as an ApiError with the status the caller should see.
"""
import os
import re
import tempfile
from urllib.parse import urlencode

import requests
import sbol2

from . import http, sbol_globals
from .errors import ApiError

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

# sbol:type and sbol:role are multi-valued, so one member can produce several
# rows; list_items() collapses them back into one entry per object. The public
# graph is read too: a linked public object's membership triple is in the user
# graph, but its displayId and other properties are in the public one.
_ITEM_QUERY = """PREFIX sbol: <http://sbols.org/v2#>
PREFIX dcterms: <http://purl.org/dc/terms/>
SELECT ?s ?id ?name ?description ?type ?role FROM <%s> FROM <%s> WHERE {
  <%s> sbol:member ?s .
  ?s sbol:displayId ?id .
  OPTIONAL { ?s dcterms:title ?name }
  OPTIONAL { ?s dcterms:description ?description }
  OPTIONAL { ?s sbol:type ?type }
  OPTIONAL { ?s sbol:role ?role }
}"""

# How much of a failed SynBioHub answer goes into an error message; an error
# page can be a whole HTML document.
ANSWER_CHARS_IN_ERRORS = 200

# Characters that can end an IRI inside <...> and let the rest be read as SPARQL.
_UNSAFE_IRI_CHARS = re.compile(r'[<>"{}|\\^`\s]')


# Only the membership links, from the user graph where they live. Nothing else
# is required of a member, so none is missed: not one without a displayId, and
# not a public object whose properties are all in the public graph.
_MEMBER_QUERY = """PREFIX sbol: <http://sbols.org/v2#>
SELECT DISTINCT ?s FROM <%s> WHERE { <%s> sbol:member ?s . }"""


def list_items(ctx, collection_uri):
    """Every member of a collection, shaped as the spec's Item schema."""
    query = _ITEM_QUERY % (_iri(ctx.usergraph), _iri(f"{ctx.sbh_prefix}/public"),
                           _iri(collection_uri))
    items = {}
    for binding in _sparql_rows(ctx, query):
        uri = binding["s"]["value"]
        item = items.setdefault(uri, {
            "uri": uri,
            "displayId": binding.get("id", {}).get("value"),
            "name": binding.get("name", {}).get("value"),
            "description": binding.get("description", {}).get("value"),
            "type": [],
            "role": [],
        })
        for field in ("type", "role"):
            value = binding.get(field, {}).get("value")
            if value and value not in item[field]:
                item[field].append(value)

    return list(items.values())


def members(ctx, collection_uri):
    """The URI of every member of a collection, whatever else is known about it."""
    query = _MEMBER_QUERY % (_iri(ctx.usergraph), _iri(collection_uri))
    return [binding["s"]["value"] for binding in _sparql_rows(ctx, query)]


# Ported from the legacy utils.sbh_get_subCollection_uris: every object reachable
# from the study through sbol:member*, from both graphs, with the given role/type.
_LOOKUP_QUERY = """PREFIX sbol: <http://sbols.org/v2#>
SELECT DISTINCT ?s ?id FROM <%s> FROM <%s> WHERE {
  <%s> sbol:member* ?s .
  FILTER(?s != <%s>)
  ?s sbol:displayId ?id .
  %s
}"""


def lookup(ctx, role=None, rdf_type=None):
    """[displayId, uri] rows for the study's objects with this sbol:role and/or sbol:type."""
    conditions = []
    if role is not None:
        conditions.append(f"?s sbol:role <{_iri(role)}> .")
    if rdf_type is not None:
        conditions.append(f"?s sbol:type <{_iri(rdf_type)}> .")
    study = _iri(ctx.study_uri)
    query = _LOOKUP_QUERY % (_iri(ctx.usergraph), _iri(f"{ctx.sbh_prefix}/public"),
                             study, study, " ".join(conditions))
    return [[row["id"]["value"], row["s"]["value"]] for row in _sparql_rows(ctx, query)]


def _sparql_rows(ctx, query):
    """The result rows of one SPARQL query, with failures mapped as in _send."""
    response = _get(ctx, f"{ctx.sbh_url}/sparql?{urlencode({'query': query})}",
                    accept="application/json")
    if not response.ok:
        raise _refused("SynBioHub sparql query failed", response)
    try:
        result = response.json()
    except ValueError:
        raise ApiError(502, "SynBioHub answered the sparql query with something other than JSON")
    return result.get("results", {}).get("bindings", [])


def study_exists(ctx):
    """Whether the study collection itself is there.

    Only asked when a collection comes back empty, to tell "this collection has
    no members" (200 []) from "this study does not exist" (404).
    """
    response = _get(ctx, f"{http.rebase_uri(ctx.sbh_url, ctx.study_uri)}/metadata",
                    accept="text/plain")
    if response.status_code == 404:
        return False
    if not response.ok:
        raise _refused("SynBioHub could not look up the study", response)

    # SynBioHub answers 200 with an empty JSON array for a collection that does
    # not exist; only the plain URI and /sbol return a real 404, and both of
    # those download the whole document. So the body is the signal here.
    try:
        return bool(response.json())
    except ValueError:
        return True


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


def _get(ctx, url, accept):
    """http.get with the caller's token, turning transport failures into ApiErrors."""
    return _send(ctx, http.get, url, headers=_headers(ctx, accept))


def _post(ctx, url, accept, data):
    """http.post of form data with the caller's token; failures mapped as in _get."""
    return _send(ctx, http.post, url, headers=_headers(ctx, accept), data=data)


def _headers(ctx, accept):
    return {"Accept": accept, "X-authorization": ctx.token}


def _send(ctx, send, url, **kwargs):
    """One request, with every transport failure turned into the status the caller should see."""
    try:
        return send(url, **kwargs)
    except http.BlockedDestinationError as error:
        raise ApiError(400, str(error))  # the caller's URL is at fault, not SynBioHub
    except requests.Timeout:
        raise ApiError(504, "SynBioHub did not answer in time")
    except requests.RequestException as error:
        # requests' own message repeats the whole URL, query included; the type says enough.
        raise ApiError(502, f"Could not reach SynBioHub at {ctx.sbh_url} ({type(error).__name__})")


def _refused(what, response):
    """A short 502 for a non-OK answer: the status and the start of SynBioHub's text."""
    if response.status_code in (401, 403):
        return ApiError(502, f"SynBioHub refused the token ({response.status_code}); "
                             f"it may have expired")
    return ApiError(502, f"{what} ({response.status_code}): "
                         f"{response.text[:ANSWER_CHARS_IN_ERRORS]}")


def _iri(uri):
    """The URI, if it is safe to put inside <...> in a SPARQL query."""
    if _UNSAFE_IRI_CHARS.search(uri):
        raise ApiError(400, f"Not a usable URI (it has a character not allowed in one): {uri}")
    return uri
