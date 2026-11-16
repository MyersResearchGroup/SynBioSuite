"""GET /<collection>/template: the legacy workbook, SBH_* tables filled through the guarded client."""
from io import BytesIO
from urllib.parse import quote_plus

import pytest
import requests
from flask import Flask
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

from conftest import PUBLIC_GRAPH, STUDY_URI, USERGRAPH, FakeResponse, sparql_answer
from sbs_v1 import handlers, http, synbiohub, templates
from sbs_v1.errors import ApiError

CHASSIS_ROLE = "http://identifiers.org/ncit/NCIT:C14419"
PLASMID_ROLE = "http://identifiers.org/so/SO:0000637"
STUDY_FOUND = FakeResponse(200, json_body=[{"uri": STUDY_URI}])
STRAINS_TABLES = ("SBH_chassis_collections", "SBH_plasmids_collections")
CHASSIS = "https://sbh.example.org/user/alice/study1/ecoli/1"
PLASMID = "https://sbh.example.org/user/alice/study1/pUC19/1"
XLSM = "application/vnd.ms-excel.sheet.macroEnabled.12"


def blank_workbook(table_names):
    """A workbook with one sheet per name, each holding a same-named two-column table."""
    wb = Workbook()
    wb.remove(wb.active)
    for name in table_names:
        ws = wb.create_sheet(name)
        ws.append(["displayId", "uri"])
        ws.add_table(Table(displayName=name, ref="A1:B2"))
    output = BytesIO()
    wb.save(output)
    return output.getvalue()


def table_rows(body, name):
    ws = load_workbook(BytesIO(body))[name]
    return [list(row) for row in ws.iter_rows(min_row=2, values_only=True) if any(row)]


@pytest.fixture
def fetched(monkeypatch):
    """Patch the legacy GitHub download; returns the template ids asked for."""
    asked = []

    def install(answer):
        def fetch(template_id):
            asked.append(template_id)
            if isinstance(answer, Exception):
                raise answer
            return answer

        monkeypatch.setattr(templates, "fetch_template_bytes", fetch)
        return asked

    return install


@pytest.fixture
def get_template(monkeypatch):
    """Call handle("GET", "/<name>/template") as the generated controller would."""
    monkeypatch.delenv(http.SBH_URL_ENV, raising=False)
    app = Flask(__name__)

    def call(name="strains"):
        headers = {"Authorization": "Bearer test-token", "X-Study-Collection": STUDY_URI}
        with app.test_request_context(f"/api/v1/{name}/template", headers=headers):
            return handlers.handle("GET", f"/{name}/template")

    return call


def strains_answers(chassis_rows, plasmid_rows):
    return {"/metadata": STUDY_FOUND,
            quote_plus(CHASSIS_ROLE): sparql_answer(*chassis_rows),
            quote_plus(PLASMID_ROLE): sparql_answer(*plasmid_rows)}


def test_strains_template_gets_chassis_and_plasmid_rows(get_template, fetched, fake_sbh):
    asked = fetched((blank_workbook(STRAINS_TABLES), "Strains.xlsm"))
    requested = fake_sbh(strains_answers([{"s": CHASSIS, "id": "ecoli"}],
                                         [{"s": PLASMID, "id": "pUC19"}]))

    body, status, _ = get_template()

    assert status == 200
    assert asked == ["synbio.object-type.strains"]
    assert table_rows(body, "SBH_chassis_collections") == [["ecoli", CHASSIS]]
    assert table_rows(body, "SBH_plasmids_collections") == [["pUC19", PLASMID]]
    queries = [url for url in requested if "/sparql?" in url]
    assert len(queries) == 2
    assert all(url.startswith("https://api.sbh.example.org/sparql?") for url in queries)


def test_headers_are_xlsm_attachment_with_the_legacy_file_name(get_template, fetched, fake_sbh):
    fetched((blank_workbook(STRAINS_TABLES), "Strains.xlsm"))
    fake_sbh(strains_answers([], []))

    _, status, headers = get_template()

    assert status == 200
    assert headers == {"Content-Type": XLSM,
                       "Content-Disposition": 'attachment; filename="Strains.xlsm"'}


def test_query_is_recursive_and_reads_the_public_graph(get_template, fetched, sbh_graphs):
    public = "https://sbh.example.org/public/igem/MG1655/1"
    fetched((blank_workbook(STRAINS_TABLES), "Strains.xlsm"))
    requested = sbh_graphs(links=[CHASSIS, public],
                           display_ids={USERGRAPH: {CHASSIS: "ecoli"},
                                        PUBLIC_GRAPH: {public: "MG1655"}})

    body, status, _ = get_template()

    assert status == 200
    assert sorted(table_rows(body, "SBH_chassis_collections")) == [["MG1655", public],
                                                                   ["ecoli", CHASSIS]]
    query = next(url for url in requested if "/sparql?" in url)
    assert quote_plus("sbol:member*") in query


def test_resources_template_is_returned_untouched_without_queries(get_template, fetched, fake_sbh):
    blank = b"not even parsed"
    fetched((blank, "Resources.xlsm"))
    requested = fake_sbh({"/metadata": STUDY_FOUND})

    body, status, headers = get_template("resources")

    assert (body, status) == (blank, 200)
    assert headers["Content-Disposition"] == 'attachment; filename="Resources.xlsm"'
    assert [url for url in requested if "/sparql?" in url] == []


def test_collection_without_template_is_404(get_template, fetched, fake_sbh):
    asked = fetched(AssertionError("must not fetch"))
    requested = fake_sbh({})

    body, status, _ = get_template("devices")

    assert status == 404
    assert "devices" in body["error"]
    assert asked == [] and requested == []


def test_missing_study_is_404_before_github_is_asked(get_template, fetched, fake_sbh):
    asked = fetched(AssertionError("must not fetch"))
    fake_sbh({"/metadata": FakeResponse(404)})

    _, status, _ = get_template()

    assert status == 404
    assert asked == []


def test_github_failure_is_502_without_url(get_template, fetched, fake_sbh):
    url = "https://raw.githubusercontent.com/SynBioDex/Excel-to-SBOL/master/x.xlsm"
    fetched(requests.ConnectionError(f"Max retries exceeded with url: {url}"))
    fake_sbh({"/metadata": STUDY_FOUND})

    body, status, _ = get_template()

    assert status == 502
    assert body["error"] == "could not fetch the strains template"


def test_unknown_template_id_is_500_without_detail(get_template, fetched, fake_sbh):
    fetched(ValueError("Unknown object type: synbio.object-type.strains"))
    fake_sbh({"/metadata": STUDY_FOUND})

    body, status, _ = get_template()

    assert status == 500
    assert "object-type" not in body["error"]


def test_sparql_401_says_the_token_may_have_expired(get_template, fetched, fake_sbh):
    fetched((blank_workbook(STRAINS_TABLES), "Strains.xlsm"))
    fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": FakeResponse(401, text="no")})

    body, status, _ = get_template()

    assert status == 502
    assert "may have expired" in body["error"]
    assert "test-token" not in body["error"]


def test_sparql_timeout_is_504(get_template, fetched, fake_sbh):
    fetched((blank_workbook(STRAINS_TABLES), "Strains.xlsm"))
    fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": requests.ReadTimeout()})

    _, status, _ = get_template()

    assert status == 504


def test_role_with_unsafe_characters_is_rejected_before_any_query(ctx, fake_sbh):
    requested = fake_sbh({})

    with pytest.raises(ApiError) as error:
        synbiohub.lookup(ctx, role="http://x/a> } DROP ALL {")

    assert error.value.status == 400
    assert requested == []


def test_every_lookups_key_is_a_spec_template():
    from sbs_v1.config import COLLECTIONS

    spec_templates = {c["template"] for c in COLLECTIONS.values() if c["template"]}
    assert set(templates.LOOKUPS) <= spec_templates
