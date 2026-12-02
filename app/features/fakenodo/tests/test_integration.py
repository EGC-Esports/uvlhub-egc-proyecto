"""HTTP integration tests for fakenodo via the Flask test client.

The last tests drive the real ``ZenodoService`` against fakenodo: its ``requests``
calls are forwarded to the test client, so no network is used and what is checked
is that setting ``ZENODO_API_URL`` is enough.
"""

import io
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from app.features.dataset.models import PublicationType
from app.features.fakenodo import routes as fakenodo_routes
from app.features.zenodo import services as zenodo_services
from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.integration

DEPOSITIONS_URL = "/fakenodo/api/deposit/depositions"
FAKENODO_API_URL = f"http://localhost:5000{DEPOSITIONS_URL}"


class ForwardedResponse:
    """The part of ``requests.Response`` that ``ZenodoService`` reads."""

    def __init__(self, response):
        self.status_code = response.status_code
        self.content = response.data
        self._response = response

    def json(self):
        return self._response.get_json()


@pytest.fixture(autouse=True)
def reset_fakenodo_state():
    """Keep the in-memory store isolated between integration tests."""
    fakenodo_routes.fakenodo_service.reset()
    yield
    fakenodo_routes.fakenodo_service.reset()


@pytest.fixture
def zenodo_service(test_client, monkeypatch):
    """A ZenodoService configured with nothing but ``ZENODO_API_URL``."""
    requested = []

    def _clean_query(params):
        # requests leaves None parameters out of the query string.
        return {key: value for key, value in (params or {}).items() if value is not None}

    def forward_get(url, params=None, headers=None):
        requested.append(("GET", url))
        return ForwardedResponse(
            test_client.get(urlsplit(url).path, query_string=_clean_query(params), headers=headers)
        )

    def forward_post(url, params=None, headers=None, json=None, data=None, files=None):
        requested.append(("POST", url))
        path = urlsplit(url).path
        query = _clean_query(params)
        if files is not None:
            multipart = dict(data or {})
            for field, file_obj in files.items():
                filename = getattr(file_obj, "name", "upload")
                multipart[field] = (io.BytesIO(file_obj.read()), filename)
            return ForwardedResponse(
                test_client.post(path, query_string=query, data=multipart, content_type="multipart/form-data")
            )
        return ForwardedResponse(test_client.post(path, query_string=query, json=json, headers=headers))

    def forward_delete(url, params=None, headers=None):
        requested.append(("DELETE", url))
        return ForwardedResponse(
            test_client.delete(urlsplit(url).path, query_string=_clean_query(params), headers=headers)
        )

    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("ZENODO_API_URL", FAKENODO_API_URL)
    monkeypatch.setattr(zenodo_services.requests, "get", forward_get)
    monkeypatch.setattr(zenodo_services.requests, "post", forward_post)
    monkeypatch.setattr(zenodo_services.requests, "delete", forward_delete)

    service = ZenodoService()
    service.requested = requested
    return service


# --------------------------------------------------------------------------
# Direct HTTP tests for the five fakenodo endpoints
# --------------------------------------------------------------------------


def test_list_depositions_needs_no_token(test_client):
    response = test_client.get(DEPOSITIONS_URL)

    assert response.status_code == 200
    assert response.is_json
    assert response.get_json() == []


def test_list_depositions_ignores_the_access_token(test_client):
    response = test_client.get(DEPOSITIONS_URL, query_string={"access_token": "anything"})

    assert response.status_code == 200


def test_create_get_list_and_delete_deposition_without_token(test_client):
    payload = {
        "metadata": {
            "title": "Valorant Dataset",
            "upload_type": "dataset",
            "description": "Esports match telemetry",
            "creators": [{"name": "Ada Lovelace"}],
        }
    }

    create_resp = test_client.post(DEPOSITIONS_URL, json=payload)
    assert create_resp.status_code == 201
    created = create_resp.get_json()
    assert created["id"] == 1
    assert created["conceptrecid"] == "1"
    assert created["metadata"] == payload["metadata"]
    assert created["files"] == []
    assert created["state"] == "unsubmitted"
    assert created["submitted"] is False

    get_resp = test_client.get(f"{DEPOSITIONS_URL}/{created['id']}")
    assert get_resp.status_code == 200
    assert get_resp.get_json() == created

    list_resp = test_client.get(DEPOSITIONS_URL)
    assert list_resp.status_code == 200
    assert list_resp.get_json() == [created]

    delete_resp = test_client.delete(f"{DEPOSITIONS_URL}/{created['id']}")
    assert delete_resp.status_code == 204
    assert delete_resp.data == b""

    missing_resp = test_client.get(f"{DEPOSITIONS_URL}/{created['id']}")
    assert missing_resp.status_code == 404
    assert missing_resp.is_json


def test_create_deposition_accepts_empty_body_and_rejects_malformed_json(test_client):
    empty_resp = test_client.post(DEPOSITIONS_URL)
    assert empty_resp.status_code == 201
    assert empty_resp.get_json()["metadata"] == {}

    malformed_resp = test_client.post(DEPOSITIONS_URL, data="{bad json", content_type="application/json")
    assert malformed_resp.status_code == 400
    assert malformed_resp.is_json

    invalid_meta_resp = test_client.post(DEPOSITIONS_URL, json={"metadata": "not-an-object"})
    assert invalid_meta_resp.status_code == 400
    assert invalid_meta_resp.is_json


def test_get_and_delete_return_404_for_unknown_deposition(test_client):
    get_resp = test_client.get(f"{DEPOSITIONS_URL}/999")
    delete_resp = test_client.delete(f"{DEPOSITIONS_URL}/999")

    assert get_resp.status_code == 404
    assert get_resp.is_json
    assert delete_resp.status_code == 404
    assert delete_resp.is_json


def test_upload_csv_and_uvl_files_to_deposition_without_token(test_client):
    deposition_id = test_client.post(DEPOSITIONS_URL, json={"metadata": {"title": "Files test"}}).get_json()["id"]

    uvl_resp = test_client.post(
        f"{DEPOSITIONS_URL}/{deposition_id}/files",
        data={"name": "model.uvl", "file": (io.BytesIO(b"features\n    Root\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert uvl_resp.status_code == 201
    uvl_body = uvl_resp.get_json()
    assert uvl_body["filename"] == "model.uvl"
    assert uvl_body["filesize"] == len(b"features\n    Root\n")
    assert uvl_body["checksum"]

    # When the form field "name" is omitted, the uploaded file's filename is used.
    csv_resp = test_client.post(
        f"{DEPOSITIONS_URL}/{deposition_id}/files",
        data={"file": (io.BytesIO(b"row_id;map\n1;Bind\n"), "matches.csv")},
        content_type="multipart/form-data",
    )
    assert csv_resp.status_code == 201
    csv_body = csv_resp.get_json()
    assert csv_body["filename"] == "matches.csv"

    deposition = test_client.get(f"{DEPOSITIONS_URL}/{deposition_id}").get_json()
    assert [entry["filename"] for entry in deposition["files"]] == ["model.uvl", "matches.csv"]


@pytest.mark.parametrize("filename", ["test_file.txt", "notes.md", "payload.json", "noext"])
def test_upload_rejects_extensions_other_than_csv_and_uvl(test_client, filename):
    deposition_id = test_client.post(DEPOSITIONS_URL, json={"metadata": {"title": "Strict"}}).get_json()["id"]

    response = test_client.post(
        f"{DEPOSITIONS_URL}/{deposition_id}/files",
        data={"name": filename, "file": (io.BytesIO(b"content"), filename)},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.is_json


def test_upload_handles_missing_file_duplicate_file_and_unknown_deposition(test_client):
    not_found = test_client.post(
        f"{DEPOSITIONS_URL}/999/files",
        data={"name": "model.uvl", "file": (io.BytesIO(b"features\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert not_found.status_code == 404
    assert not_found.is_json

    deposition_id = test_client.post(DEPOSITIONS_URL, json={"metadata": {"title": "Errors"}}).get_json()["id"]

    missing_file = test_client.post(
        f"{DEPOSITIONS_URL}/{deposition_id}/files",
        data={"name": "model.uvl"},
        content_type="multipart/form-data",
    )
    assert missing_file.status_code == 400
    assert missing_file.is_json

    first = test_client.post(
        f"{DEPOSITIONS_URL}/{deposition_id}/files",
        data={"name": "matches.csv", "file": (io.BytesIO(b"a;b\n"), "matches.csv")},
        content_type="multipart/form-data",
    )
    assert first.status_code == 201

    duplicate = test_client.post(
        f"{DEPOSITIONS_URL}/{deposition_id}/files",
        data={"name": "matches.csv", "file": (io.BytesIO(b"a;b\n"), "matches.csv")},
        content_type="multipart/form-data",
    )
    assert duplicate.status_code == 400
    assert duplicate.is_json


# --------------------------------------------------------------------------
# End-to-end compatibility with ZenodoService (no ZENODO_ACCESS_TOKEN)
# --------------------------------------------------------------------------


def test_zenodo_api_url_is_enough_to_connect_to_fakenodo(zenodo_service):
    assert zenodo_service.test_connection() is True
    assert zenodo_service.requested == [("GET", FAKENODO_API_URL)]


def test_zenodo_service_reads_the_depositions_of_fakenodo(zenodo_service, monkeypatch):
    # Fixed answer, so the test does not depend on how or where they are stored.
    depositions = [{"id": 1}, {"id": 2}]
    monkeypatch.setattr(fakenodo_routes.fakenodo_service, "get_all_depositions", lambda: depositions)

    assert zenodo_service.get_all_depositions() == depositions


def test_zenodo_service_creates_reads_and_uploads_uvl_and_csv_in_fakenodo(zenodo_service, tmp_path, monkeypatch):
    dataset = SimpleNamespace(
        id=7,
        ds_meta_data=SimpleNamespace(
            title="Valorant Champions 2026",
            description="Official match CSV and UVL model",
            publication_type=PublicationType.NONE,
            tags="valorant, esports",
            authors=[SimpleNamespace(name="Jane Doe", affiliation="US", orcid="0000-0001")],
        ),
    )
    user = SimpleNamespace(id=3)

    created = zenodo_service.create_new_deposition(dataset)
    assert created["id"] == 1
    assert created["conceptrecid"]
    assert created["metadata"]["title"] == "Valorant Champions 2026"
    assert created["metadata"]["keywords"] == ["valorant", "esports", "uvlhub"]

    fetched = zenodo_service.get_deposition(created["id"])
    assert fetched["id"] == created["id"]
    assert zenodo_service.get_doi(created["id"]) is None
    assert len(zenodo_service.get_all_depositions()) == 1

    upload_dir = tmp_path / f"user_{user.id}" / f"dataset_{dataset.id}"
    upload_dir.mkdir(parents=True)
    (upload_dir / "model.uvl").write_text("features\n    Root\n")
    (upload_dir / "matches.csv").write_text("row_id;map;winner\n1;Lotus;LOUD\n")
    monkeypatch.setattr(zenodo_services, "uploads_folder_name", lambda: str(tmp_path))

    uvl_fm = SimpleNamespace(fm_meta_data=SimpleNamespace(uvl_filename="model.uvl"))
    csv_fm = SimpleNamespace(fm_meta_data=SimpleNamespace(uvl_filename="matches.csv"))

    uvl_result = zenodo_service.upload_file(dataset, created["id"], uvl_fm, user=user)
    csv_result = zenodo_service.upload_file(dataset, created["id"], csv_fm, user=user)

    assert uvl_result["filename"] == "model.uvl"
    assert csv_result["filename"] == "matches.csv"

    deposition_after_uploads = zenodo_service.get_deposition(created["id"])
    assert [entry["filename"] for entry in deposition_after_uploads["files"]] == ["model.uvl", "matches.csv"]


def test_zenodo_service_upload_rejects_unsupported_file_in_fakenodo(zenodo_service, tmp_path, monkeypatch):
    dataset = SimpleNamespace(
        id=8,
        ds_meta_data=SimpleNamespace(
            title="Unsupported file test",
            description="Should reject .txt",
            publication_type=PublicationType.NONE,
            tags=None,
            authors=[SimpleNamespace(name="John Roe", affiliation=None, orcid=None)],
        ),
    )
    user = SimpleNamespace(id=4)
    created = zenodo_service.create_new_deposition(dataset)

    upload_dir = tmp_path / f"user_{user.id}" / f"dataset_{dataset.id}"
    upload_dir.mkdir(parents=True)
    (upload_dir / "notes.txt").write_text("not allowed")
    monkeypatch.setattr(zenodo_services, "uploads_folder_name", lambda: str(tmp_path))

    txt_fm = SimpleNamespace(fm_meta_data=SimpleNamespace(uvl_filename="notes.txt"))
    with pytest.raises(Exception, match="Failed to upload files"):
        zenodo_service.upload_file(dataset, created["id"], txt_fm, user=user)


def test_zenodo_service_get_deposition_raises_on_missing_id(zenodo_service):
    with pytest.raises(Exception, match="Failed to get deposition"):
        zenodo_service.get_deposition(999)


def test_zenodo_service_full_connection_cleans_up_deposition_after_rejecting_txt(
    test_app, zenodo_service, tmp_path, monkeypatch
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        response = zenodo_service.test_full_connection()

    body = response.get_json()
    assert body["success"] is False
    assert any("400" in message for message in body["messages"])
    # The DELETE endpoint must still clean up the created deposition with 204.
    assert zenodo_service.get_all_depositions() == []
    assert any(method == "DELETE" for method, _url in zenodo_service.requested)
