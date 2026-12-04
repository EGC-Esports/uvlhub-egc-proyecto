"""HTTP integration tests for the esports feature and polymorphic dataset endpoints."""

import zipfile

import pytest

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import DSDownloadRecord, DSViewRecord, PublicationType
from app.features.dataset.repositories import DataSetRepository, DSMetaDataRepository
from app.features.dataset.services import calculate_checksum_and_size
from app.features.esports.repositories import EsportsRepository
from app.features.hubfile.models import Hubfile, HubfileDownloadRecord, HubfileViewRecord

pytestmark = pytest.mark.integration


def test_esports_index_responds(test_client):
    response = test_client.get("/esports")
    assert response.status_code == 200, "/esports did not return 200"


def test_esports_dataset_and_csv_hubfile_download_work_and_appear_in_api(test_app, test_client, tmp_path, monkeypatch):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user = UserRepository().create(email="dl-esports@example.com", password="secret")
        uvl_meta = DSMetaDataRepository().create(
            title="UVL API Dataset",
            description="desc",
            publication_type=PublicationType.OTHER,
            dataset_doi="10.1234/uvl-api",
        )
        esp_meta = DSMetaDataRepository().create(
            title="Esports API Dataset",
            description="desc",
            publication_type=PublicationType.OTHER,
            dataset_doi="10.1234/esports-api",
        )
        uvl_ds = DataSetRepository().create(user_id=user.id, ds_meta_data_id=uvl_meta.id)
        esp_ds = EsportsRepository().create(user_id=user.id, ds_meta_data_id=esp_meta.id)

        dest_dir = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{esp_ds.id}"
        dest_dir.mkdir(parents=True, exist_ok=True)
        csv_path = dest_dir / "valorant_esports_dataset.csv"
        csv_path.write_text("match_date;player_name\n08/01/2022 15:30;Peña\n", encoding="utf-8-sig")

        checksum, size = calculate_checksum_and_size(str(csv_path))
        hubfile = Hubfile(
            name="valorant_esports_dataset.csv",
            checksum=checksum,
            size=size,
            dataset_id=esp_ds.id,
            feature_model_id=None,
        )
        db.session.add(hubfile)
        db.session.commit()
        esp_id = esp_ds.id
        uvl_id = uvl_ds.id
        hubfile_id = hubfile.id

    # 1. Descarga ZIP del dataset Esports
    zip_resp = test_client.get(f"/dataset/download/{esp_id}")
    assert zip_resp.status_code == 200
    zip_file_tmp = tmp_path / "downloaded.zip"
    zip_file_tmp.write_bytes(zip_resp.data)
    with zipfile.ZipFile(zip_file_tmp) as zf:
        assert f"dataset_{esp_id}/valorant_esports_dataset.csv" in zf.namelist()
    zip_resp.close()

    # 2. Descarga directa y visualización UTF-8 del Hubfile CSV
    file_resp = test_client.get(f"/file/download/{hubfile_id}")
    assert file_resp.status_code == 200
    assert "Peña".encode("utf-8") in file_resp.data
    file_resp.close()

    view_resp = test_client.get(f"/file/view/{hubfile_id}")
    assert view_resp.status_code == 200
    view_payload = view_resp.get_json()
    assert view_payload["success"] is True
    assert "Peña" in view_payload["content"]

    # 3. Página pública del dataset por DOI y portada pública
    doi_resp = test_client.get("/doi/10.1234/esports-api/")
    assert doi_resp.status_code == 200
    assert b"Esports API Dataset" in doi_resp.data

    home_resp = test_client.get("/")
    assert home_resp.status_code == 200
    assert b"Esports API Dataset" in home_resp.data

    with test_app.app_context():
        assert DSDownloadRecord.query.filter_by(dataset_id=esp_id).count() == 1
        assert DSViewRecord.query.filter_by(dataset_id=esp_id).count() == 1
        assert HubfileDownloadRecord.query.filter_by(file_id=hubfile_id).count() == 1
        assert HubfileViewRecord.query.filter_by(file_id=hubfile_id).count() == 1

    # 4. API pública incluye tanto UVL como Esports
    api_list = test_client.get("/api/v1/datasets/")
    assert api_list.status_code == 200
    returned_ids = {item["dataset_id"] for item in api_list.get_json()["items"]}
    assert {uvl_id, esp_id}.issubset(returned_ids)

    api_one = test_client.get(f"/api/v1/datasets/{esp_id}")
    assert api_one.status_code == 200
    payload = api_one.get_json()
    assert payload["name"] == "Esports API Dataset"
    assert len(payload["files"]) == 1
    assert payload["files"][0]["file_name"] == "valorant_esports_dataset.csv"
