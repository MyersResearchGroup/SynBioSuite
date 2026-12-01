"""Reading a study's collections: their members, and lookups across the study."""
from .. import http
from .client import _get, _iri, _refused, _sparql_rows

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
