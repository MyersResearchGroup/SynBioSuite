"""Shared fakes for the sbs_v1 tests. SynBioHub is never contacted: sbs_v1.http.get is patched."""
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import Flask

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `import sbs_v1` works

from sbs_v1 import handlers, http  # noqa: E402
from sbs_v1.request_context import StudyContext  # noqa: E402

STUDY_URI = "https://sbh.example.org/user/alice/study1/study1_collection/1"


class FakeResponse:
    """The parts of requests.Response that sbs_v1.synbiohub reads."""

    def __init__(self, status_code=200, json_body=None, text=""):
        self.status_code = status_code
        self.ok = status_code < 400
        self._json_body = json_body
        self.text = text

    def json(self):
        if self._json_body is None:
            raise ValueError("not JSON")
        return self._json_body


def sparql_answer(*bindings):
    """A SPARQL JSON result with the given rows; each row is {variable: value}."""
    rows = [{name: {"value": value} for name, value in row.items()} for row in bindings]
    return FakeResponse(200, {"results": {"bindings": rows}})


@pytest.fixture
def ctx():
    return StudyContext(token="test-token", study_uri=STUDY_URI,
                        sbh_url="https://api.sbh.example.org")


@pytest.fixture
def call_strains(monkeypatch):
    """Call handle(method, "/strains") as the generated controller would.

    Extra keyword arguments are added as request headers. SBS_SBH_URL starts
    unset; a test may set it afterwards.
    """
    monkeypatch.delenv(http.SBH_URL_ENV, raising=False)
    app = Flask(__name__)

    def call(method, **extra_headers):
        headers = {"Authorization": "Bearer test-token", "X-Study-Collection": STUDY_URI,
                   "Accept": "application/json", **extra_headers}
        with app.test_request_context("/api/v1/strains", method=method, headers=headers):
            return handlers.handle(method, "/strains")

    return call


@pytest.fixture
def get_strains(call_strains):
    return lambda **extra_headers: call_strains("GET", **extra_headers)


@pytest.fixture
def delete_strains(call_strains):
    return lambda **extra_headers: call_strains("DELETE", **extra_headers)


@pytest.fixture
def fake_sbh(monkeypatch):
    """Patch http.get to answer from a table of url-substring -> response or exception.

    Returns the list of URLs requested, so tests can check what was asked.
    """
    requested = []

    def install(answers):
        def fake_get(url, **kwargs):
            requested.append(url)
            for fragment, answer in answers.items():
                if fragment in url:
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
            raise AssertionError(f"unexpected SynBioHub request: {url}")

        monkeypatch.setattr(http, "get", fake_get)
        return requested

    return install


USERGRAPH = "https://sbh.example.org/user/alice"
PUBLIC_GRAPH = "https://sbh.example.org/public"


@pytest.fixture
def sbh_graphs(monkeypatch):
    """Answer SPARQL from a tiny triple store, honouring the query's FROM graphs.

    install(links, display_ids): `links` are the sub-collection's sbol:member
    URIs, which live in the user graph; `display_ids` maps a graph to
    {member: displayId}. A query that requires ?s sbol:displayId gets only the
    members whose displayId is in a graph it names. That is what tells a
    user-graph-only query from one that also reads the public graph. /metadata
    answers that the study exists. Returns the list of URLs requested.
    """
    requested = []

    def install(links, display_ids):
        def fake_get(url, **kwargs):
            requested.append(url)
            if "/metadata" in url:
                return FakeResponse(200, json_body=[{"uri": STUDY_URI}])
            if "/sparql?" in url:
                return _answer(parse_qs(urlsplit(url).query)["query"][0], links, display_ids)
            raise AssertionError(f"unexpected SynBioHub request: {url}")

        monkeypatch.setattr(http, "get", fake_get)
        return requested

    return install


def _answer(query, links, display_ids):
    graphs = set(re.findall(r"FROM <([^>]+)>", query))
    ids = {member: display_id for graph in graphs
           for member, display_id in display_ids.get(graph, {}).items()}
    needs_id = "?s sbol:displayId ?id ." in query and "OPTIONAL { ?s sbol:displayId" not in query
    rows = []
    for member in (links if USERGRAPH in graphs else []):
        if member in ids:
            rows.append({"s": member, "id": ids[member]})
        elif not needs_id:
            rows.append({"s": member})
    return sparql_answer(*rows)


@pytest.fixture
def fake_post(monkeypatch):
    """Patch http.post to give every POST the same answer (a response or an exception).

    Returns the list of (url, keyword arguments) posted, so tests can check them.
    """
    posted = []

    def install(answer=None):
        def post(url, **kwargs):
            posted.append((url, kwargs))
            if isinstance(answer, Exception):
                raise answer
            return answer or FakeResponse(200)

        monkeypatch.setattr(http, "post", post)
        return posted

    return install
