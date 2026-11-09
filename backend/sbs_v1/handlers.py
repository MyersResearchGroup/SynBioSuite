"""Hand-written logic for the generated /api/v1 controllers.

Every generated controller function calls handle(method, path, **params).
Header values (token, study) are read from the request here, not passed in.
"""
from flask import request

from . import request_context, sbol_globals, synbiohub, uploads
from .config import COLLECTIONS, collection_name
from .errors import ApiError

VERSION = "0.0.0-dev"  # placeholder until this is wired into the backend's version

JSON = {"Content-Type": "application/json"}


def handle(method, path, **params):
    """Answer one /api/v1 operation, identified by its method and spec path."""
    try:
        return _handle(method, path, **params)
    except ApiError as error:
        return {"error": error.message}, error.status, JSON


def _handle(method, path, **params):
    if (method, path) == ("GET", "/status"):
        return {"status": "working", "version": VERSION}, 200, JSON

    name = collection_name(path)
    collection = COLLECTIONS[name]
    if not collection["implemented"]:
        raise ApiError(501, f"/{name} is not specified yet")

    ctx = request_context.from_request()

    if (method, path) == ("GET", f"/{name}"):
        return _list_collection(ctx, collection), 200, JSON

    if (method, path) == ("DELETE", f"/{name}"):
        _clear_collection(ctx, collection)
        return "", 204

    if (method, path) == ("POST", f"/{name}"):
        # params (the optional JSON processing blob) is ignored for now.
        return _upload_to_collection(ctx, collection, params.get("file")), 201, JSON

    # Temporary: show what was worked out from the headers. Never include ctx.token.
    return {"error": f"{method} {path} is not implemented yet",
            "study_uri": ctx.study_uri,
            "sbh_url": ctx.sbh_url,
            "usergraph": ctx.usergraph,
            "subcollection": ctx.subcollection_uri(collection["import_type"])}, 501, JSON


def _list_collection(ctx, collection):
    """GET /<collection>: the study's sub-collection, as a list of Items.

    An empty list is only a 404 when the study itself is missing. That is
    checked only when the list is empty, so a populated collection costs one
    SynBioHub query.
    """
    if _wants_rdf():
        raise ApiError(501, "Accept: application/rdf+xml is not implemented yet")

    items = synbiohub.list_items(ctx, ctx.subcollection_uri(collection["import_type"]))
    if not items and not synbiohub.study_exists(ctx):
        raise ApiError(404, f"No study collection at {ctx.study_uri}")
    return items


def _clear_collection(ctx, collection):
    """DELETE /<collection>: unlink every member, keeping the sub-collection and the objects.

    The study is checked first, so a wrong X-Study-Collection is a 404 before
    anything is touched. An already-empty collection is still a success.
    """
    _require_study(ctx)

    collection_uri = ctx.subcollection_uri(collection["import_type"])
    for item in synbiohub.list_items(ctx, collection_uri):
        synbiohub.remove_member(ctx, collection_uri, item["uri"])


def _upload_to_collection(ctx, collection, file):
    """POST /<collection>: add the uploaded file's objects, keeping the current members.

    The study is checked before the upload is read, so a mistyped study fails
    fast instead of as a 502 from /submit after the file has been parsed.
    """
    _require_study(ctx)

    # Held from reading to submitting: the sub-collection is built under the
    # homespace the read set (see sbol_globals).
    with sbol_globals.LOCK:
        doc = uploads.load_document(collection, file)
        uploaded = len(doc)  # before submit, which adds the sub-collection to doc
        synbiohub.submit(ctx, collection, doc)

    return {"status": "success",
            "message": f"Uploaded {uploaded} object(s) to /{collection['name']}"}


def _require_study(ctx):
    """404 unless the study collection itself exists."""
    if not synbiohub.study_exists(ctx):
        raise ApiError(404, f"No study collection at {ctx.study_uri}")


def _wants_rdf():
    """True only when the client explicitly asked for RDF; */* still gets JSON."""
    return request.accept_mimetypes.best_match(
        ["application/json", "application/rdf+xml"], default="application/json"
    ) == "application/rdf+xml"