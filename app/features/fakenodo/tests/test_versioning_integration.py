"""HTTP integration tests for publication, DOI and versioning in fakenodo (WI-2.3, #16).

The last tests drive the real ``ZenodoService`` against fakenodo with the
``zenodo_service`` fixture of ``test_integration.py`` (WI-2.2): the same calls
that ``DataSetService.upload_dataset`` makes when a dataset is uploaded in
development, without a Zenodo token.
"""

import io
from types import SimpleNamespace

import pytest

from app.features.dataset.models import PublicationType
from app.features.fakenodo.services import build_concept_doi, build_doi
from app.features.fakenodo.tests.test_integration import (  # noqa: F401  (pytest fixtures)
    reset_fakenodo_state,
    zenodo_service,
)
from app.features.zenodo import services as zenodo_services

pytestmark = pytest.mark.integration

DEPOSITIONS_URL = "/fakenodo/api/deposit/depositions"


def _create(test_client, title="Valorant Champions"):
    response = test_client.post(DEPOSITIONS_URL, json={"metadata": {"title": title}})
    assert response.status_code == 201
    return response.get_json()


def _upload(test_client, deposition_id, filename="matches.csv", content=b"row_id;map\n1;Lotus\n"):
    return test_client.post(
        f"{DEPOSITIONS_URL}/{deposition_id}/files",
        data={"file": (io.BytesIO(content), filename)},
        content_type="multipart/form-data",
    )


def _publish(test_client, deposition_id):
    return test_client.post(f"{DEPOSITIONS_URL}/{deposition_id}/actions/publish")


def _published(test_client):
    deposition = _create(test_client)
    assert _upload(test_client, deposition["id"]).status_code == 201
    response = _publish(test_client, deposition["id"])
    assert response.status_code == 202
    return response.get_json()


def _new_version_draft_id(test_client, deposition_id):
    response = test_client.post(f"{DEPOSITIONS_URL}/{deposition_id}/actions/newversion")
    assert response.status_code == 201
    return int(response.get_json()["links"]["latest_draft"].rsplit("/", 1)[1])


# --------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------


def test_publish_answers_202_with_the_doi_without_token(test_client):
    published = _published(test_client)

    assert published["doi"] == build_doi(published["id"])
    assert published["conceptdoi"] == build_concept_doi(published["conceptrecid"])
    assert published["state"] == "done"
    assert test_client.get(f"{DEPOSITIONS_URL}/{published['id']}").get_json()["doi"] == published["doi"]


def test_publish_without_files_answers_400(test_client):
    deposition = _create(test_client)

    response = _publish(test_client, deposition["id"])

    assert response.status_code == 400
    assert "Minimum one file" in response.get_json()["message"]


def test_actions_answer_404_for_unknown_deposition(test_client):
    for action in ("publish", "edit", "newversion"):
        assert test_client.post(f"{DEPOSITIONS_URL}/999/actions/{action}").status_code == 404
    assert test_client.put(f"{DEPOSITIONS_URL}/999", json={"metadata": {}}).status_code == 404
    assert test_client.delete(f"{DEPOSITIONS_URL}/999/files/abc").status_code == 404


def test_upload_to_a_published_deposition_answers_400(test_client):
    published = _published(test_client)

    response = _upload(test_client, published["id"], filename="extra.csv")

    assert response.status_code == 400
    assert "locked" in response.get_json()["message"]


def test_put_rejects_invalid_json_and_published_depositions(test_client):
    draft = _create(test_client)
    published = _published(test_client)

    invalid = test_client.put(f"{DEPOSITIONS_URL}/{draft['id']}", data="not json", content_type="application/json")
    published_put = test_client.put(f"{DEPOSITIONS_URL}/{published['id']}", json={"metadata": {"title": "x"}})

    assert invalid.status_code == 400
    assert published_put.status_code == 400
    assert "edit action" in published_put.get_json()["message"]


def test_delete_file_of_a_draft_answers_204_and_404_when_missing(test_client):
    draft = _create(test_client)
    file_id = _upload(test_client, draft["id"]).get_json()["id"]

    assert test_client.delete(f"{DEPOSITIONS_URL}/{draft['id']}/files/{file_id}").status_code == 204
    assert test_client.get(f"{DEPOSITIONS_URL}/{draft['id']}").get_json()["files"] == []
    assert test_client.delete(f"{DEPOSITIONS_URL}/{draft['id']}/files/{file_id}").status_code == 404


# --------------------------------------------------------------------------
# The rule: metadata -> same DOI / files -> new DOI, same concept DOI
# --------------------------------------------------------------------------


def test_metadata_only_change_keeps_the_doi_over_http(test_client):
    published = _published(test_client)

    edit = test_client.post(f"{DEPOSITIONS_URL}/{published['id']}/actions/edit")
    put = test_client.put(f"{DEPOSITIONS_URL}/{published['id']}", json={"metadata": {"title": "Renamed"}})
    republished = _publish(test_client, published["id"])

    assert edit.status_code == 201
    assert put.status_code == 200
    assert republished.status_code == 202
    assert republished.get_json()["doi"] == published["doi"]
    assert republished.get_json()["title"] == "Renamed"
    assert len(test_client.get(DEPOSITIONS_URL).get_json()) == 1


def test_file_change_gives_a_new_version_with_new_doi_and_same_concept_doi_over_http(test_client):
    v1 = _published(test_client)
    draft_id = _new_version_draft_id(test_client, v1["id"])

    same_files = _publish(test_client, draft_id)
    assert same_files.status_code == 400
    assert "must differ" in same_files.get_json()["message"]

    assert _upload(test_client, draft_id, filename="playoffs.csv", content=b"row_id;map\n2;Ascent\n").status_code == 201
    v2 = _publish(test_client, draft_id)

    assert v2.status_code == 202
    assert v2.get_json()["doi"] == build_doi(draft_id)
    assert v2.get_json()["doi"] != v1["doi"]
    assert v2.get_json()["conceptdoi"] == v1["conceptdoi"]
    assert test_client.get(f"{DEPOSITIONS_URL}/{v1['id']}").get_json()["doi"] == v1["doi"]


def test_second_new_version_is_rejected_while_one_is_pending(test_client):
    v1 = _published(test_client)
    _new_version_draft_id(test_client, v1["id"])

    response = test_client.post(f"{DEPOSITIONS_URL}/{v1['id']}/actions/newversion")

    assert response.status_code == 400


# --------------------------------------------------------------------------
# ZenodoService against fakenodo: uploading a dataset gets a DOI without token
# --------------------------------------------------------------------------


def test_zenodo_service_publishes_in_fakenodo_and_reads_the_doi(zenodo_service, tmp_path, monkeypatch):  # noqa: F811
    """Same sequence as ``DataSetService.upload_dataset``: create, upload, publish, get_doi."""
    dataset = SimpleNamespace(
        id=11,
        ds_meta_data=SimpleNamespace(
            title="Valorant Masters 2026",
            description="Match stats in CSV",
            publication_type=PublicationType.NONE,
            tags="valorant",
            authors=[SimpleNamespace(name="Jane Doe", affiliation=None, orcid=None)],
        ),
    )
    user = SimpleNamespace(id=5)
    upload_dir = tmp_path / f"user_{user.id}" / f"dataset_{dataset.id}"
    upload_dir.mkdir(parents=True)
    (upload_dir / "matches.csv").write_text("row_id;map;winner\n1;Lotus;LOUD\n")
    monkeypatch.setattr(zenodo_services, "uploads_folder_name", lambda: str(tmp_path))
    csv_fm = SimpleNamespace(fm_meta_data=SimpleNamespace(uvl_filename="matches.csv"))

    created = zenodo_service.create_new_deposition(dataset)
    zenodo_service.upload_file(dataset, created["id"], csv_fm, user=user)
    published = zenodo_service.publish_deposition(created["id"])
    doi = zenodo_service.get_doi(created["id"])

    assert doi == build_doi(created["id"])
    assert published["doi"] == doi
    assert zenodo_service.get_record_url(created["id"]).endswith(f"{DEPOSITIONS_URL}/{created['id']}")
    assert ("POST", f"http://localhost:5000{DEPOSITIONS_URL}/{created['id']}/actions/publish") in (
        zenodo_service.requested
    )


def test_zenodo_service_publish_fails_like_zenodo_when_there_are_no_files(zenodo_service):  # noqa: F811
    dataset = SimpleNamespace(
        id=12,
        ds_meta_data=SimpleNamespace(
            title="No files",
            description="",
            publication_type=PublicationType.NONE,
            tags=None,
            authors=[],
        ),
    )
    created = zenodo_service.create_new_deposition(dataset)

    with pytest.raises(Exception, match="Failed to publish deposition"):
        zenodo_service.publish_deposition(created["id"])
    assert zenodo_service.get_doi(created["id"]) is None
