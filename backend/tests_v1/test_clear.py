"""DELETE /<collection>: members are unlinked with removeMembership, never destroyed."""
import pytest
import requests

from conftest import PUBLIC_GRAPH, STUDY_URI, USERGRAPH, FakeResponse, sparql_answer
from sbs_v1.http import BlockedDestinationError

A = "https://sbh.example.org/user/alice/study1/a/1"
B = "https://sbh.example.org/user/alice/study1/b/1"
ENDPOINT = "https://api.sbh.example.org/user/alice/study1/Strains/1/removeMembership"
STUDY_FOUND = FakeResponse(200, json_body=[{"uri": STUDY_URI}])
TWO_MEMBERS = sparql_answer({"s": A, "id": "a"}, {"s": B, "id": "b"})


def test_missing_study_is_404_and_nothing_is_listed_or_posted(delete_strains, fake_sbh, fake_post):
    requested = fake_sbh({"/metadata": FakeResponse(404)})
    posted = fake_post()

    body, status, _ = delete_strains()

    assert status == 404
    assert STUDY_URI in body["error"]
    assert [url for url in requested if "/sparql?" in url] == []
    assert posted == []


def test_empty_collection_is_204_and_nothing_is_posted(delete_strains, fake_sbh, fake_post):
    fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": sparql_answer()})
    posted = fake_post()

    assert delete_strains() == ("", 204)
    assert posted == []


def test_each_member_is_unlinked_with_removeMembership(delete_strains, fake_sbh, fake_post):
    fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": TWO_MEMBERS})
    posted = fake_post()

    assert delete_strains() == ("", 204)
    assert [(url, kwargs["data"]) for url, kwargs in posted] == [
        (ENDPOINT, {"member": A}),
        (ENDPOINT, {"member": B}),
    ]
    assert all(kwargs["headers"]["X-authorization"] == "test-token" for _, kwargs in posted)


def test_public_and_displayid_less_members_are_unlinked_too(delete_strains, sbh_graphs, fake_post):
    public = "https://sbh.example.org/public/igem/BBa_B0034/1"
    no_id = "https://sbh.example.org/user/alice/study1/no_id/1"
    sbh_graphs(links=[A, public, no_id],
               display_ids={USERGRAPH: {A: "a"}, PUBLIC_GRAPH: {public: "BBa_B0034"}})
    posted = fake_post()

    assert delete_strains() == ("", 204)
    assert sorted(kwargs["data"]["member"] for _, kwargs in posted) == sorted([A, public, no_id])
    assert {url for url, _ in posted} == {ENDPOINT}


def test_no_request_ever_goes_to_remove(delete_strains, fake_sbh, fake_post):
    requested = fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": TWO_MEMBERS})
    posted = fake_post()

    delete_strains()

    urls = requested + [url for url, _ in posted]
    assert urls and not any(url.rstrip("/").endswith("/remove") for url in urls)


@pytest.mark.parametrize("answer, status", [
    (FakeResponse(403, text="Forbidden"), 403),
    (FakeResponse(401, text="Login required"), 502),
    (FakeResponse(500, text="boom"), 502),
    (requests.ConnectionError("refused"), 502),
    (requests.ReadTimeout("slow"), 504),
    (BlockedDestinationError("Refusing to connect to 127.0.0.1"), 400),
])
def test_failed_removal_maps_to_a_status_and_stops(delete_strains, fake_sbh, fake_post, answer, status):
    fake_sbh({"/metadata": STUDY_FOUND, "/sparql?": TWO_MEMBERS})
    posted = fake_post(answer)

    body, got, _ = delete_strains()

    assert got == status
    assert set(body) == {"error"}
    assert "test-token" not in body["error"]
    assert len(posted) == 1  # the first failure ends the clear
