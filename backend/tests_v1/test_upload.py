"""POST /<collection>: an SBOL upload is read, then submitted with the current members kept.

SynBioHub is never contacted: http.get answers from a table (fake_sbh) and
http.post records what /submit was sent (fake_submit below).
"""
import io
import os
import tempfile
import threading
from pathlib import Path

import pytest
import requests
import sbol2
from flask import Flask
from werkzeug.datastructures import FileStorage

from conftest import PUBLIC_GRAPH, STUDY_URI, USERGRAPH, FakeResponse, sparql_answer
from sbs_v1 import handlers, http, sbol_globals, synbiohub, uploads

FIXTURE = Path(__file__).parent / "fixtures" / "two_parts.xml"
NEW_OBJECTS = {"https://example.org/pTest_promoter/1", "https://example.org/pTest_cds/1"}
EXISTING = "https://sbh.example.org/user/alice/study1/old_strain/1"
STUDY_FOUND = FakeResponse(200, json_body=[{"uri": STUDY_URI}])
EMPTY_DOCUMENT = b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/>\n'


@pytest.fixture
def upload(monkeypatch):
    """POST a file to /<name> as the generated controller would: handle(..., file=...)."""
    monkeypatch.delenv(http.SBH_URL_ENV, raising=False)
    app = Flask(__name__)

    def call(name, filename="two_parts.xml", content=None):
        content = FIXTURE.read_bytes() if content is None else content
        file = FileStorage(stream=io.BytesIO(content), filename=filename)
        headers = {"Authorization": "Bearer test-token", "X-Study-Collection": STUDY_URI}
        with app.test_request_context(f"/api/v1/{name}", method="POST", headers=headers):
            return handlers.handle("POST", f"/{name}", file=file, params=None)

    return call


@pytest.fixture
def study(fake_sbh):
    """An existing study whose sub-collection already lists EXISTING."""
    return fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": sparql_answer({"s": EXISTING, "id": "old"})})


@pytest.fixture
def fake_submit(monkeypatch, tmp_path):
    """Patch http.post; record each POST, with the submitted file read back as an sbol2.Document."""
    posted = []

    def install(answer=None):
        def post(url, **kwargs):
            submitted = tmp_path / f"submitted{len(posted)}.xml"
            submitted.write_bytes(kwargs["files"]["files"].read())
            doc = sbol2.Document()
            doc.read(str(submitted))
            posted.append({"url": url, "data": kwargs["data"], "doc": doc,
                           "timeout": kwargs["timeout"]})
            if isinstance(answer, Exception):
                raise answer
            return answer or FakeResponse(200)

        monkeypatch.setattr(http, "post", post)
        return posted

    return install


def members_of(doc, uri):
    return {str(member) for member in doc.find(uri).members}


def test_success_submits_once_and_keeps_the_current_members(upload, study, fake_submit):
    posted = fake_submit()

    body, status, _ = upload("strains")

    assert (status, body) == (201, {"status": "success",
                                    "message": "Uploaded 2 object(s) to /strains"})
    (submission,) = posted
    assert submission["url"] == "https://api.sbh.example.org/submit"
    assert submission["data"] == {"rootCollections": STUDY_URI, "overwrite_merge": 3}
    assert submission["timeout"] == (5, 120)
    subcollection = "https://synbiosuite.org/Strains/1"
    assert members_of(submission["doc"], subcollection) == {EXISTING} | NEW_OBJECTS


def test_members_with_no_displayid_or_one_only_in_the_public_graph_are_kept(
        upload, sbh_graphs, fake_submit):
    no_id = "https://sbh.example.org/user/alice/study1/no_id/1"
    public = "https://sbh.example.org/public/igem/BBa_B0034/1"  # a linked public object
    sbh_graphs(links=[EXISTING, no_id, public],
               display_ids={USERGRAPH: {EXISTING: "old_strain"}, PUBLIC_GRAPH: {public: "BBa_B0034"}})
    posted = fake_submit()

    assert upload("strains")[1] == 201
    members = members_of(posted[0]["doc"], "https://synbiosuite.org/Strains/1")
    assert members == {EXISTING, no_id, public} | NEW_OBJECTS


@pytest.mark.parametrize("error", [requests.ReadTimeout("slow"), requests.ConnectTimeout("slow")])
def test_member_query_timeout_is_not_sent(upload, fake_sbh, fake_submit, error):
    fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": error})
    posted = fake_submit()

    assert upload("strains")[:2] == ({"error": synbiohub.SUBMIT_NOT_SENT}, 504)
    assert posted == []


def test_objects_already_on_synbiohub_are_not_listed_again(upload, study, fake_submit):
    posted = fake_submit()
    content = FIXTURE.read_bytes().replace(b"https://example.org/pTest_cds",
                                           b"https://sbh.example.org/user/alice/study1/pTest_cds")

    upload("strains", content=content)

    members = members_of(posted[0]["doc"], "https://synbiosuite.org/Strains/1")
    assert members == {EXISTING, "https://example.org/pTest_promoter/1"}


@pytest.mark.parametrize("name, subcollection", [
    ("devices", "https://example.com/Devices/1"),
    ("designs", "https://sbolcanvas.org/Designs/1"),
])
def test_subcollection_is_built_under_the_collections_homespace(upload, study, fake_submit,
                                                                name, subcollection):
    posted = fake_submit()

    assert upload(name)[1] == 201
    assert posted[0]["doc"].find(subcollection) is not None


@pytest.mark.parametrize("filename, name, status, message", [
    ("notes.txt", "strains", 400,
     'Unsupported file type ".txt". Expected one of: .xlsx, .xlsm, .xml, .rdf, .sbol'),
    ("parts.xlsx", "devices", 415,
     "/devices does not accept .xlsx files; it takes SBOL XML (.xml)"),
    ("parts.xlsx", "strains", 501, "Excel uploads are not implemented yet"),
    ("", "strains", 400, "No file was uploaded"),
])
def test_file_kind_is_checked_before_anything_is_submitted(upload, study, fake_submit,
                                                           filename, name, status, message):
    posted = fake_submit()

    body, got, _ = upload(name, filename=filename)

    assert (got, body) == (status, {"error": message})
    assert posted == []


def test_bad_xml_is_400_without_the_temp_path(upload, study, fake_submit):
    posted = fake_submit()

    body, status, _ = upload("strains", content=b"<rdf:RDF <oops\n")

    assert status == 400
    assert body["error"] == ("Could not parse the SBOL file: not well-formed (invalid token) "
                             "(line 1, column 9)")
    assert tempfile.gettempdir() not in body["error"]
    assert posted == []


def test_empty_document_is_400(upload, study, fake_submit):
    posted = fake_submit()

    body, status, _ = upload("strains", content=EMPTY_DOCUMENT)

    assert (status, body) == (400, {"error": "two_parts.xml produced no SBOL objects."})
    assert posted == []


def test_missing_study_is_404_before_the_upload_is_read(upload, fake_sbh, fake_submit):
    fake_sbh({"/metadata": FakeResponse(404)})
    posted = fake_submit()

    # A file that would be a 400 if it were read.
    body, status, _ = upload("strains", filename="notes.txt")

    assert status == 404
    assert STUDY_URI in body["error"]
    assert posted == []


@pytest.mark.parametrize("error, message", [
    (requests.ConnectTimeout("slow"), synbiohub.SUBMIT_NOT_SENT),
    (requests.ReadTimeout("slow"), synbiohub.SUBMIT_OUTCOME_UNKNOWN),
])
def test_submit_timeouts_say_whether_anything_was_sent(upload, study, fake_submit, error, message):
    fake_submit(error)

    assert upload("strains")[:2] == ({"error": message}, 504)


@pytest.mark.parametrize("answer, status", [
    (FakeResponse(401, text="Login required"), 502),
    (FakeResponse(500, text="boom"), 502),
    (requests.ConnectionError("refused"), 502),
    (http.BlockedDestinationError("Refusing to connect to 127.0.0.1"), 400),
])
def test_other_submit_failures_map_to_statuses(upload, study, fake_submit, answer, status):
    fake_submit(answer)

    body, got, _ = upload("strains")

    assert got == status
    assert set(body) == {"error"}
    assert "test-token" not in body["error"]


def test_401_names_the_refused_token(upload, study, fake_submit):
    fake_submit(FakeResponse(401, text="Login required"))

    assert upload("strains")[0] == {"error": "SynBioHub refused the token (401); it may have expired"}


def test_validation_is_off_during_the_write_and_restored_after(upload, study, fake_submit,
                                                              monkeypatch):
    fake_submit()
    seen = []
    original_write = sbol2.Document.write

    def write(self, path):
        seen.append(sbol2.Config.getOption(sbol2.ConfigOptions.VALIDATE))
        return original_write(self, path)

    monkeypatch.setattr(sbol2.Document, "write", write)
    sbol2.Config.setOption(sbol2.ConfigOptions.VALIDATE, True)
    try:
        assert upload("strains")[1] == 201
        assert seen == [False]
        assert sbol2.Config.getOption(sbol2.ConfigOptions.VALIDATE) is True
    finally:
        sbol2.Config.setOption(sbol2.ConfigOptions.VALIDATE, True)


@pytest.mark.parametrize("content", [None, b"<rdf:RDF <oops\n"])
def test_no_temp_files_are_left(upload, study, fake_submit, monkeypatch, tmp_path, content):
    fake_submit()
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))

    upload("strains", content=content)

    assert os.listdir(scratch) == []


def test_lock_is_held_while_loading_and_submitting(upload, study, fake_submit, monkeypatch):
    fake_submit()
    held = []

    def watching(function):
        def wrapper(*args, **kwargs):
            held.append((function.__name__, _held_by_another_thread()))
            return function(*args, **kwargs)
        return wrapper

    monkeypatch.setattr(uploads, "load_document", watching(uploads.load_document))
    monkeypatch.setattr(synbiohub, "submit", watching(synbiohub.submit))

    assert upload("strains")[1] == 201
    assert held == [("load_document", True), ("submit", True)]
    assert not _held_by_another_thread()


def _held_by_another_thread():
    """True when a different thread cannot take sbol_globals.LOCK right now."""
    taken = []

    def try_lock():
        got = sbol_globals.LOCK.acquire(blocking=False)
        if got:
            sbol_globals.LOCK.release()
        taken.append(got)

    thread = threading.Thread(target=try_lock)
    thread.start()
    thread.join()
    return not taken[0]
