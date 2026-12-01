"""How we talk to SynBioHub.

Every request to SynBioHub goes through here, which is where the public-address
guard, the timeouts and the mapping of failures onto ApiErrors apply.
"""
import re
from urllib.parse import urlencode

import requests

from .. import http
from ..errors import ApiError

# How much of a failed SynBioHub answer goes into an error message; an error
# page can be a whole HTML document.
ANSWER_CHARS_IN_ERRORS = 200

# Characters that can end an IRI inside <...> and let the rest be read as SPARQL.
_UNSAFE_IRI_CHARS = re.compile(r'[<>"{}|\\^`\s]')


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
