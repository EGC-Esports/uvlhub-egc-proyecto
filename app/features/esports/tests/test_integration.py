"""HTTP integration tests for the esports feature and polymorphic dataset endpoints."""

import io
import zipfile
from pathlib import Path

import pytest

from app import db
from app.features.auth.repositories import UserRepository
from app.features.dataset.models import DSDownloadRecord, DSMetaData, DSViewRecord, PublicationType
from app.features.dataset.repositories import DataSetRepository, DSMetaDataRepository
from app.features.dataset.services import calculate_checksum_and_size
from app.features.esports.models import CSV_COLUMNS, CSV_DELIMITER, EsportsDataset
from app.features.esports.repositories import EsportsRepository
from app.features.hubfile.models import Hubfile, HubfileDownloadRecord, HubfileViewRecord

pytestmark = pytest.mark.integration

EXAMPLE_CSV_PATH = Path(__file__).resolve().parents[1] / "csv" / "valorant-data-example.csv"


def _signup_and_login(test_client, email="esports-uploader@example.com", password="secret"):
    response = test_client.post(
        "/signup/",
        data={"email": email, "password": password, "name": "Rocío", "surname": "Morato"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return UserRepository().get_by_email(email)


def _valid_csv_bytes(**overrides: str) -> bytes:
    row = dict.fromkeys(CSV_COLUMNS, "")
    row.update(
        {
            "match_date": "08/01/2022 15:30:00",
            "event_name": "VCT EMEA",
            "event_stage": "Playoffs",
            "team1": "Fnatic",
            "team2": "Team Liquid",
            "team1_map_score": "2",
            "team2_map_score": "0",
            "map": "Ascent",
            "winner": "Fnatic",
            "team1_total_rounds": "13",
            "team2_total_rounds": "8",
            "player_name": "Derke",
            "player_team": "FNC",
            "agent": "jett",
            "acs": "275",
            "kills": "21",
            "deaths": "11",
            "assists": "4",
            "adr": "178",
            "hs_percent": "0.28",
            "first_kills": "5",
            "first_deaths": "2",
            "plants": "1",
            "defuses": "0",
        }
    )
    row.update(overrides)
    header_line = CSV_DELIMITER.join(CSV_COLUMNS)
    row_line = CSV_DELIMITER.join(row[col] for col in CSV_COLUMNS)
    return f"{header_line}\n{row_line}\n".encode("utf-8-sig")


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
        csv_rows = "".join(f"{index};Peña {index}\n" for index in range(101))
        csv_path.write_text(f"round;player_name\n{csv_rows}", encoding="utf-8-sig")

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

    preview_resp = test_client.get(f"/file/preview/{hubfile_id}")
    assert preview_resp.status_code == 200
    preview_payload = preview_resp.get_json()
    assert preview_payload["headers"] == ["round", "player_name"]
    assert len(preview_payload["rows"]) == 100
    assert preview_payload["rows"][0] == ["0", "Peña 0"]
    assert preview_payload["has_more"] is True

    # 3. Página pública del dataset por DOI y portada pública
    doi_resp = test_client.get("/doi/10.1234/esports-api/")
    assert doi_resp.status_code == 200
    doi_html = doi_resp.get_data(as_text=True)
    assert "Esports API Dataset" in doi_html
    assert 'id="esports-models"' in doi_html
    assert "Esports models" in doi_html
    assert "Export CSV" in doi_html
    assert f"viewCsvFile('{hubfile_id}')" in doi_html
    assert 'id="uvl-models"' not in doi_html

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


def test_upload_page_exposes_dataset_type_selector_and_esports_preselection(test_client):
    _signup_and_login(test_client, email="selector@example.com")

    default_resp = test_client.get("/dataset/upload")
    assert default_resp.status_code == 200
    default_html = default_resp.get_data(as_text=True)
    assert 'name="dataset_type"' in default_html
    assert 'value="esports"' in default_html
    assert 'value="uvl"' in default_html

    esports_resp = test_client.get("/dataset/upload?type=esports")
    assert esports_resp.status_code == 200
    esports_html = esports_resp.get_data(as_text=True)
    assert '<option selected value="esports">' in esports_html


def test_temp_csv_upload_accepts_valid_csv_and_delete_works(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    user = _signup_and_login(test_client, email="temp-csv-ok@example.com")

    upload_resp = test_client.post(
        "/dataset/file/upload",
        data={
            "dataset_type": "esports",
            "file": (io.BytesIO(EXAMPLE_CSV_PATH.read_bytes()), "valorant-data-example.csv"),
        },
        content_type="multipart/form-data",
    )
    assert upload_resp.status_code == 200
    payload = upload_resp.get_json()
    assert payload["filename"] == "valorant-data-example.csv"
    assert payload["rows"] == 100
    assert (tmp_path / "uploads" / "temp" / str(user.id) / "valorant-data-example.csv").is_file()

    bad_delete = test_client.post("/dataset/file/delete", json={"file": "../valorant-data-example.csv"})
    assert bad_delete.status_code == 400

    delete_resp = test_client.post("/dataset/file/delete", json={"file": payload["filename"]})
    assert delete_resp.status_code == 200
    assert not (tmp_path / "uploads" / "temp" / str(user.id) / "valorant-data-example.csv").exists()


def test_temp_csv_upload_rejects_invalid_csv_and_non_csv_without_persisting(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    user = _signup_and_login(test_client, email="temp-csv-bad@example.com")

    bad_cases = [
        ("bad_header.csv", b"wrong;header\n1;2\n", "columnas incorrectas"),
        (
            "missing_col.csv",
            CSV_DELIMITER.join(CSV_COLUMNS[:-1]).encode("utf-8") + b"\n",
            "Faltan columnas obligatorias",
        ),
        ("incomplete_row.csv", CSV_DELIMITER.join(CSV_COLUMNS).encode("utf-8") + b"\n08/01/2022 15:30;VCT\n", "Falta"),
        ("negative_kills.csv", _valid_csv_bytes(kills="-3"), "negativo"),
        ("latin1.csv", _valid_csv_bytes(player_name="Peña").decode("utf-8-sig").encode("latin-1"), "codificación"),
        ("model.uvl", b"features\n\tRoot\n", ".csv"),
        ("notes.txt", b"just text", ".csv"),
    ]

    for filename, content, expected_text in bad_cases:
        resp = test_client.post(
            "/dataset/file/upload",
            data={"dataset_type": "esports", "file": (io.BytesIO(content), filename)},
            content_type="multipart/form-data",
        )
        assert resp.status_code == 400
        assert expected_text in resp.get_json()["message"]

    temp_dir = tmp_path / "uploads" / "temp" / str(user.id)
    assert not temp_dir.exists() or list(temp_dir.iterdir()) == []


def test_esports_dataset_upload_end_to_end_creates_dataset_hubfile_and_zip_download(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    user = _signup_and_login(test_client, email="e2e-esports@example.com")

    temp_resp = test_client.post(
        "/dataset/file/upload",
        data={
            "dataset_type": "esports",
            "file": (io.BytesIO(EXAMPLE_CSV_PATH.read_bytes()), "valorant-data-example.csv"),
        },
        content_type="multipart/form-data",
    )
    assert temp_resp.status_code == 200
    csv_filename = temp_resp.get_json()["filename"]

    # The upload now also tries to publish in Zenodo (#13): keep this test local.
    monkeypatch.setattr("app.features.zenodo.services.ZenodoService.create_new_deposition", lambda self, ds: {})

    create_resp = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "esports",
            "title": "Torneo Valorant CSV",
            "desc": "Partidas validadas desde Dropzone",
            "publication_type": "other",
            "tags": "valorant, esports",
            "authors-0-name": "Colaborador, Uno",
            "csv_files-0-csv_filename": csv_filename,
        },
    )
    assert create_resp.status_code == 200
    dataset_id = create_resp.get_json()["dataset_id"]

    with test_client.application.app_context():
        dataset = EsportsDataset.query.get(dataset_id)
        assert dataset is not None
        assert dataset.dataset_type == "esports"
        assert dataset.ds_meta_data.title == "Torneo Valorant CSV"
        hubfile = Hubfile.query.filter_by(dataset_id=dataset_id).one()
        assert hubfile.name == "valorant-data-example.csv"
        assert hubfile.feature_model_id is None
        stored_csv = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset_id}" / "valorant-data-example.csv"
        assert stored_csv.is_file()
        assert not (tmp_path / "uploads" / "temp" / str(user.id)).exists()

    list_resp = test_client.get("/dataset/list")
    assert list_resp.status_code == 200
    assert "Torneo Valorant CSV" in list_resp.get_data(as_text=True)

    zip_resp = test_client.get(f"/dataset/download/{dataset_id}")
    assert zip_resp.status_code == 200
    zip_path = tmp_path / "out.zip"
    zip_path.write_bytes(zip_resp.data)
    with zipfile.ZipFile(zip_path) as zf:
        assert f"dataset_{dataset_id}/valorant-data-example.csv" in zf.namelist()
    zip_resp.close()

    api_resp = test_client.get(f"/api/v1/datasets/{dataset_id}")
    assert api_resp.status_code == 200
    assert api_resp.get_json()["files"][0]["file_name"] == "valorant-data-example.csv"


def test_esports_dataset_upload_rejects_missing_or_tampered_csv_without_persisting(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    anon_resp = test_client.post("/dataset/upload", data={"dataset_type": "esports"}, follow_redirects=False)
    assert anon_resp.status_code == 302
    assert "/login" in anon_resp.headers["Location"]

    user = _signup_and_login(test_client, email="reject-esports@example.com")

    # Missing csv_files
    no_files_resp = test_client.post(
        "/dataset/upload",
        data={"dataset_type": "esports", "title": "Sin CSV", "desc": "Falta fichero", "publication_type": "other"},
    )
    assert no_files_resp.status_code == 400
    assert "csv_files" in no_files_resp.get_json()["message"]

    # Tampered temp CSV
    temp_resp = test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": "esports", "file": (io.BytesIO(_valid_csv_bytes()), "valid.csv")},
        content_type="multipart/form-data",
    )
    assert temp_resp.status_code == 200
    temp_path = tmp_path / "uploads" / "temp" / str(user.id) / temp_resp.get_json()["filename"]
    temp_path.write_text("bad;cols\n1;2\n", encoding="utf-8")

    tampered_resp = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "esports",
            "title": "CSV alterado",
            "desc": "Debe fallar",
            "publication_type": "other",
            "csv_files-0-csv_filename": "valid.csv",
        },
    )
    assert tampered_resp.status_code == 400
    assert "columnas" in tampered_resp.get_json()["message"]

    with test_client.application.app_context():
        assert EsportsDataset.query.count() == 0
        assert DSMetaData.query.count() == 0
