"""Synchronisation of uploaded datasets with Zenodo/fakenodo (WI-1.6, #13).

Every dataset type goes through the same ``DataSetService.sync_with_zenodo``:
create the deposition, upload ``dataset.files()``, publish and store the DOI.
The HTTP tests drive the real upload route against fakenodo: the ``fakenodo``
fixture forwards the ``requests`` calls of ``ZenodoService`` to the app, so
there is no network and no Zenodo token.
"""

import hashlib
import io
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import BaseDataset, DSDownloadRecord
from app.features.dataset.services import DataSetService
from app.features.esports.models import EsportsDataset
from app.features.fakenodo import routes as fakenodo_routes
from app.features.fakenodo.services import build_doi
from app.features.fakenodo.tests.test_integration import (  # noqa: F401  (autouse fixture)
    FAKENODO_API_URL,
    ForwardedResponse,
    reset_fakenodo_state,
)
from app.features.zenodo import services as zenodo_services
from app.features.zenodo.services import ZenodoService

EXAMPLE_CSV_PATH = Path(__file__).resolve().parents[2] / "esports" / "csv" / "valorant-data-example.csv"


def _signup(test_client, email):
    response = test_client.post(
        "/signup/",
        data={"email": email, "password": "secret", "name": "Pedro", "surname": "Payán"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return UserRepository().get_by_email(email).id


def _upload_temp_csv(test_client, content, filename):
    response = test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": "esports", "file": (io.BytesIO(content), filename)},
        content_type="multipart/form-data",
    )
    assert response.status_code == 200, response.get_json()
    return response.get_json()["filename"]


def _upload_esports_dataset(test_client, csv_filenames, title="Valorant Champions 2026"):
    data = {
        "dataset_type": "esports",
        "title": title,
        "desc": "Partidas de Valorant en CSV",
        "publication_type": "none",
        "tags": "valorant, esports",
    }
    for index, filename in enumerate(csv_filenames):
        data[f"csv_files-{index}-csv_filename"] = filename
    return test_client.post("/dataset/upload", data=data)


def _second_csv():
    """The example CSV with one row less: valid and with a different checksum."""
    lines = EXAMPLE_CSV_PATH.read_bytes().splitlines(keepends=True)
    return b"".join(lines[:-1])


@pytest.fixture
def working_dir(monkeypatch, tmp_path):
    # ``EsportsService`` stores under WORKING_DIR/uploads and ``ZenodoService``
    # reads from the relative "uploads" folder: both point to tmp_path.
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def fakenodo(test_app, monkeypatch):
    """Point ``ZenodoService`` to fakenodo and serve its calls from the app.

    Unlike the ``zenodo_service`` fixture of the fakenodo tests, here the calls
    happen while ``/dataset/upload`` is still being handled. Each one runs in a
    worker thread with its own client, so its request context does not get
    mixed up with the one of the upload.
    """
    requested = []
    executor = ThreadPoolExecutor(max_workers=1)

    def forward(method, url, params=None, json=None, data=None, files=None, headers=None):
        requested.append((method.upper(), url))
        query = {key: value for key, value in (params or {}).items() if value is not None}
        kwargs = {"query_string": query}
        if files is not None:
            multipart = dict(data or {})
            for field, file_obj in files.items():
                multipart[field] = (io.BytesIO(file_obj.read()), getattr(file_obj, "name", "upload"))
            kwargs.update(data=multipart, content_type="multipart/form-data")
        elif json is not None:
            kwargs["json"] = json

        def call():
            with test_app.test_client() as client:
                return getattr(client, method)(urlsplit(url).path, **kwargs)

        return ForwardedResponse(executor.submit(call).result())

    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("ZENODO_API_URL", FAKENODO_API_URL)
    monkeypatch.setattr(zenodo_services.requests, "get", lambda url, **kw: forward("get", url, **kw))
    monkeypatch.setattr(zenodo_services.requests, "post", lambda url, **kw: forward("post", url, **kw))
    monkeypatch.setattr(zenodo_services.requests, "delete", lambda url, **kw: forward("delete", url, **kw))
    yield SimpleNamespace(requested=requested, api_url=FAKENODO_API_URL)
    executor.shutdown(wait=True)


# --------------------------------------------------------------------------
# Esports CSV dataset against fakenodo
# --------------------------------------------------------------------------


@pytest.mark.integration
def test_esports_upload_is_published_in_fakenodo_and_gets_its_doi(test_client, fakenodo, working_dir):
    user_id = _signup(test_client, "sync-esports@example.com")
    csv_name = _upload_temp_csv(test_client, EXAMPLE_CSV_PATH.read_bytes(), "valorant-data-example.csv")

    response = _upload_esports_dataset(test_client, [csv_name])

    assert response.status_code == 200
    assert response.get_json()["message"] == "Dataset Esports subido correctamente."
    dataset_id = response.get_json()["dataset_id"]

    with test_client.application.app_context():
        dataset = EsportsDataset.query.get(dataset_id)
        deposition_id = dataset.ds_meta_data.deposition_id
        assert deposition_id is not None
        assert dataset.ds_meta_data.dataset_doi == build_doi(deposition_id)
        local_checksum = dataset.files()[0].checksum

    deposition = fakenodo_routes.fakenodo_service.get_deposition(deposition_id)
    assert deposition["state"] == "done"
    assert deposition["title"] == "Valorant Champions 2026"
    assert [f["filename"] for f in deposition["files"]] == ["valorant-data-example.csv"]
    assert deposition["files"][0]["checksum"] == local_checksum
    assert ("POST", f"{fakenodo.api_url}/{deposition_id}/actions/publish") in fakenodo.requested

    # The temp folder is cleaned once the dataset is stored.
    assert not (working_dir / "uploads" / "temp" / str(user_id)).exists()


@pytest.mark.integration
def test_synchronised_esports_dataset_is_listed_viewed_by_doi_and_downloaded_as_zip(test_client, fakenodo, working_dir):
    _signup(test_client, "sync-esports-zip@example.com")
    first = _upload_temp_csv(test_client, EXAMPLE_CSV_PATH.read_bytes(), "champions.csv")
    second = _upload_temp_csv(test_client, _second_csv(), "masters.csv")

    response = _upload_esports_dataset(test_client, [first, second], title="Two CSV files")
    dataset_id = response.get_json()["dataset_id"]
    with test_client.application.app_context():
        doi = BaseDataset.query.get(dataset_id).ds_meta_data.dataset_doi
        deposition_id = BaseDataset.query.get(dataset_id).ds_meta_data.deposition_id

    # Both CSV files are in the published deposition.
    published_files = fakenodo_routes.fakenodo_service.get_deposition(deposition_id)["files"]
    assert sorted(f["filename"] for f in published_files) == ["champions.csv", "masters.csv"]

    # It moves from "local" to "synchronised" in the user's list...
    with test_client.application.app_context():
        from app.features.dataset.repositories import DataSetRepository

        user_id = BaseDataset.query.get(dataset_id).user_id
        assert [d.id for d in DataSetRepository().get_synchronized(user_id)] == [dataset_id]
        assert DataSetRepository().get_unsynchronized(user_id) == []

    # ...its public page answers under the fakenodo DOI...
    page = test_client.get(f"/doi/{doi}/")
    assert page.status_code == 200
    assert b"Two CSV files" in page.data

    # ...and it downloads as a ZIP with the same CSV files.
    download = test_client.get(f"/dataset/download/{dataset_id}")
    assert download.status_code == 200
    assert download.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(download.data)) as archive:
        folder = f"dataset_{dataset_id}"
        assert sorted(archive.namelist()) == [f"{folder}/champions.csv", f"{folder}/masters.csv"]
        assert archive.read(f"dataset_{dataset_id}/champions.csv") == EXAMPLE_CSV_PATH.read_bytes()
        published_md5 = {f["filename"]: f["checksum"] for f in published_files}
        for name in ("champions.csv", "masters.csv"):
            content = archive.read(f"dataset_{dataset_id}/{name}")
            assert hashlib.md5(content).hexdigest() == published_md5[name]
    download.close()

    with test_client.application.app_context():
        assert DSDownloadRecord.query.filter_by(dataset_id=dataset_id).count() == 1


@pytest.mark.integration
def test_esports_dataset_stays_local_when_publishing_fails(test_client, fakenodo, working_dir, monkeypatch):
    user_id = _signup(test_client, "sync-esports-partial@example.com")
    csv_name = _upload_temp_csv(test_client, EXAMPLE_CSV_PATH.read_bytes(), "valorant-data-example.csv")

    def reject_publish(self, deposition_id):
        raise Exception("Failed to publish deposition")

    monkeypatch.setattr(ZenodoService, "publish_deposition", reject_publish)

    response = _upload_esports_dataset(test_client, [csv_name])

    # Same contract as UVL: the dataset exists locally, so it is a 200 with a warning.
    assert response.status_code == 200
    payload = response.get_json()
    assert "no se pudo sincronizar con Zenodo" in payload["message"]
    assert "Failed to publish deposition" in payload["message"]
    with test_client.application.app_context():
        dataset = BaseDataset.query.get(payload["dataset_id"])
        assert dataset.ds_meta_data.dataset_doi is None
        assert dataset.ds_meta_data.deposition_id is not None
        from app.features.dataset.repositories import DataSetRepository

        assert [d.id for d in DataSetRepository().get_unsynchronized(user_id)] == [dataset.id]
    assert not (working_dir / "uploads" / "temp" / str(user_id)).exists()

    # A local dataset still downloads as a ZIP.
    download = test_client.get(f"/dataset/download/{payload['dataset_id']}")
    assert download.status_code == 200
    download.close()


@pytest.mark.integration
def test_esports_dataset_is_stored_locally_when_zenodo_is_unreachable(test_client, working_dir, monkeypatch):
    _signup(test_client, "sync-esports-offline@example.com")
    csv_name = _upload_temp_csv(test_client, EXAMPLE_CSV_PATH.read_bytes(), "valorant-data-example.csv")

    def unreachable(self, dataset):
        raise ConnectionError("Zenodo is down")

    monkeypatch.setattr(ZenodoService, "create_new_deposition", unreachable)

    response = _upload_esports_dataset(test_client, [csv_name])

    # As with UVL, without a deposition the dataset is simply kept locally.
    assert response.status_code == 200
    with test_client.application.app_context():
        meta = BaseDataset.query.get(response.get_json()["dataset_id"]).ds_meta_data
        assert meta.deposition_id is None
        assert meta.dataset_doi is None


# --------------------------------------------------------------------------
# UVL goes through the same synchronisation (no regression)
# --------------------------------------------------------------------------


@pytest.mark.integration
def test_uvl_upload_is_published_in_fakenodo_through_the_same_sync(test_client, fakenodo, working_dir):
    _signup(test_client, "sync-uvl@example.com")
    temp = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    uvl_filename = temp.get_json()["filename"]

    response = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "uvl",
            "title": "UVL synced",
            "desc": "UVL dataset published in fakenodo",
            "publication_type": "none",
            "feature_models-0-uvl_filename": uvl_filename,
            "feature_models-0-title": "Model 1",
            "feature_models-0-desc": "Model description",
            "feature_models-0-publication_type": "none",
        },
    )

    assert response.status_code == 200
    assert response.get_json()["message"] == "Everything works!"
    with test_client.application.app_context():
        meta = BaseDataset.query.filter_by(dataset_type="uvl").one().ds_meta_data
        assert meta.dataset_doi == build_doi(meta.deposition_id)
    published = fakenodo_routes.fakenodo_service.get_deposition(meta.deposition_id)
    assert [f["filename"] for f in published["files"]] == ["model.uvl"]


# --------------------------------------------------------------------------
# Service level
# --------------------------------------------------------------------------


def _dataset_with_files(*names):
    return SimpleNamespace(
        id=3,
        ds_meta_data_id=30,
        files=lambda: [SimpleNamespace(name=name) for name in names],
    )


@pytest.mark.service
def test_sync_with_zenodo_uploads_every_file_publishes_and_stores_doi(test_app):
    with test_app.app_context():
        service = DataSetService()
    user = SimpleNamespace(id=9)
    zenodo = MagicMock()
    zenodo.create_new_deposition.return_value = {"id": 77, "conceptrecid": "77"}
    zenodo.get_doi.return_value = "10.5072/fakenodo.77"

    with (
        patch("app.features.zenodo.services.ZenodoService", return_value=zenodo),
        patch.object(service, "update_dsmetadata") as update,
    ):
        error = service.sync_with_zenodo(_dataset_with_files("a.csv", "b.csv"), user)

    assert error is None
    uploaded = [c.args[2] for c in zenodo.upload_dataset_file.call_args_list]
    assert uploaded == ["a.csv", "b.csv"]
    assert all(c.kwargs["user"] is user for c in zenodo.upload_dataset_file.call_args_list)
    zenodo.publish_deposition.assert_called_once_with(77)
    assert [c.kwargs for c in update.call_args_list] == [
        {"deposition_id": 77},
        {"dataset_doi": "10.5072/fakenodo.77"},
    ]


@pytest.mark.service
@pytest.mark.parametrize("created", [{}, None, {"id": 5}])
def test_sync_with_zenodo_keeps_the_dataset_local_without_a_deposition(test_app, created):
    with test_app.app_context():
        service = DataSetService()
    zenodo = MagicMock()
    zenodo.create_new_deposition.return_value = created

    with (
        patch("app.features.zenodo.services.ZenodoService", return_value=zenodo),
        patch.object(service, "update_dsmetadata") as update,
    ):
        assert service.sync_with_zenodo(_dataset_with_files("a.csv"), SimpleNamespace(id=1)) is None

    zenodo.upload_dataset_file.assert_not_called()
    update.assert_not_called()


@pytest.mark.service
def test_sync_with_zenodo_returns_the_error_when_an_upload_fails(test_app):
    with test_app.app_context():
        service = DataSetService()
    zenodo = MagicMock()
    zenodo.create_new_deposition.return_value = {"id": 4, "conceptrecid": "4"}
    zenodo.upload_dataset_file.side_effect = Exception("Failed to upload files")

    with (
        patch("app.features.zenodo.services.ZenodoService", return_value=zenodo),
        patch.object(service, "update_dsmetadata") as update,
    ):
        error = service.sync_with_zenodo(_dataset_with_files("a.csv"), SimpleNamespace(id=1))

    assert error == "Failed to upload files"
    zenodo.publish_deposition.assert_not_called()
    assert [c.kwargs for c in update.call_args_list] == [{"deposition_id": 4}]


@pytest.mark.service
def test_upload_dataset_file_posts_any_stored_file_by_name(test_app, tmp_path, monkeypatch):
    folder = tmp_path / "user_9" / "dataset_3"
    folder.mkdir(parents=True)
    (folder / "matches.csv").write_bytes(b"row_id;map\n1;Lotus\n")
    monkeypatch.setattr("app.features.zenodo.services.uploads_folder_name", lambda: str(tmp_path))
    sent = {}

    def capture_post(url, params=None, data=None, files=None):
        sent.update(url=url, data=data, content=files["file"].read())
        response = MagicMock(status_code=201)
        response.json.return_value = {"filename": "matches.csv"}
        return response

    with test_app.app_context():
        service = ZenodoService()
        with patch("app.features.zenodo.services.requests") as requests_mock:
            requests_mock.post.side_effect = capture_post
            result = service.upload_dataset_file(SimpleNamespace(id=3), 42, "matches.csv", user=SimpleNamespace(id=9))

    assert result == {"filename": "matches.csv"}
    assert sent == {
        "url": f"{service.ZENODO_API_URL}/42/files",
        "data": {"name": "matches.csv"},
        "content": b"row_id;map\n1;Lotus\n",
    }


@pytest.mark.unit
def test_upload_file_of_a_feature_model_delegates_on_its_uvl_filename():
    service = ZenodoService.__new__(ZenodoService)
    feature_model = SimpleNamespace(fm_meta_data=SimpleNamespace(uvl_filename="model.uvl"))
    dataset, user = SimpleNamespace(id=1), SimpleNamespace(id=2)

    with patch.object(ZenodoService, "upload_dataset_file", return_value={"ok": True}) as upload:
        assert service.upload_file(dataset, 42, feature_model, user=user) == {"ok": True}

    upload.assert_called_once_with(dataset, 42, "model.uvl", user=user)
