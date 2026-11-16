"""Hand-written logic for the generated /api/v1 controllers.

Every generated controller function calls handle(method, path, **params).
Header values (token, study) are read from the request here, not passed in.
Each implemented operation is one entry in OPERATIONS, keyed by its method and
its spec path with the leading "/<collection>" removed; anything without an
entry is a 501.
"""
from flask import request

from . import request_context, sbol_globals, synbiohub, templates, uploads
from .config import COLLECTIONS, collection_name
from .errors import ApiError

VERSION = "0.0.0-dev"  # placeholder until this is wired into the backend's version

JSON = {"Content-Type": "application/json"}


def handle(method, path, **params):
    """Answer one /api/v1 operation, identified by its method and spec path.

    The one place an ApiError becomes the spec's {"error": ...} body, so no
    operation has to format its own failures.
    """
    try:
        return _handle(method, path, **params)
    except ApiError as error:
        return {"error": error.message}, error.status, JSON


def _handle(method, path, **params):
    """Route to the OPERATIONS entry for this collection path.

    /status needs no collection or headers, so it is answered before either is
    read. The study context is built before the lookup, so missing or bad
    headers fail the same way on every collection path.
    """
    if (method, path) == ("GET", "/status"):
        return {"status": "working", "version": VERSION}, 200, JSON

    name = collection_name(path)
    collection = COLLECTIONS[name]
    if not collection["implemented"]:
        raise ApiError(501, f"/{name} is not specified yet")

    ctx = request_context.from_request()
    operation = OPERATIONS.get((method, path[len(f"/{name}"):]))
    if operation is None:
        raise ApiError(501, f"{method} {path} is not implemented yet")
    return operation(ctx, collection, **params)


def _list_collection(ctx, collection, **params):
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
    return items, 200, JSON


def _clear_collection(ctx, collection, **params):
    """DELETE /<collection>: unlink every member, keeping the sub-collection and the objects.

    The study is checked first, so a wrong X-Study-Collection is a 404 before
    anything is touched. An already-empty collection is still a success.
    Members come from members(), not list_items(): list_items() skips any
    member without a displayId, and those would be left linked.
    """
    _require_study(ctx)

    collection_uri = ctx.subcollection_uri(collection["import_type"])
    for member_uri in synbiohub.members(ctx, collection_uri):
        synbiohub.remove_member(ctx, collection_uri, member_uri)
    return "", 204


def _upload_to_collection(ctx, collection, **params):
    """POST /<collection>: add the uploaded file's objects, keeping the current members.

    The study is checked before the upload is read, so a mistyped study fails
    fast instead of as a 502 from /submit after the file has been parsed.
    params["params"] (the optional JSON processing blob) is ignored for now.
    """
    _require_study(ctx)

    # Held from reading to submitting: the sub-collection is built under the
    # homespace the read set (see sbol_globals).
    with sbol_globals.LOCK:
        doc = uploads.load_document(collection, params.get("file"))
        uploaded = len(doc)  # before submit, which adds the sub-collection to doc
        synbiohub.submit(ctx, collection, doc)

    return {"status": "success",
            "message": f"Uploaded {uploaded} object(s) to /{collection['name']}"}, 201, JSON


XLSM = "application/vnd.ms-excel.sheet.macroEnabled.12"


def _download_template(ctx, collection, **params):
    """GET /<collection>/template: the Excel template, its SBH_* sheets filled from the study.

    Only templated collections have this path in the spec, so a collection
    without one is a 404 (declared), not a 501: there is nothing to implement.
    """
    if not collection["template"]:
        raise ApiError(404, f"/{collection['name']} has no Excel template")
    _require_study(ctx)

    body, filename = templates.build_template(ctx, collection["template"], collection["name"])
    return body, 200, {"Content-Type": XLSM,
                       "Content-Disposition": f'attachment; filename="{filename}"'}


# (method, spec path without "/<collection>") -> operation(ctx, collection, **params),
# which returns the whole (body, status[, headers]) answer.
# Still to come: ("PUT", ""), ("PATCH", "/{display_id}/attachments").
OPERATIONS = {
    ("GET", ""): _list_collection,
    ("POST", ""): _upload_to_collection,
    ("DELETE", ""): _clear_collection,
    ("GET", "/template"): _download_template,
}


def _require_study(ctx):
    """404 unless the study collection itself exists."""
    if not synbiohub.study_exists(ctx):
        raise ApiError(404, f"No study collection at {ctx.study_uri}")


def _wants_rdf():
    """True only when the client explicitly asked for RDF; */* still gets JSON."""
    return request.accept_mimetypes.best_match(
        ["application/json", "application/rdf+xml"], default="application/json"
    ) == "application/rdf+xml"
