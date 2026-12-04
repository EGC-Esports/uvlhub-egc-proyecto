"""Service-level tests for the esports feature."""

import os
from io import BytesIO
from pathlib import Path

import pytest
from werkzeug.datastructures import FileStorage, MultiDict

from app.features.auth.repositories import UserRepository
from app.features.dataset.forms import DATASET_TYPE_ESPORTS, DataSetForm
from app.features.dataset.models import Author, DSMetaData, PublicationType
from app.features.dataset.repositories import DSMetaDataRepository
from app.features.esports.models import CSV_COLUMNS, CSV_DELIMITER, EsportsDataset
from app.features.esports.services import EsportsService
from app.features.hubfile.models import Hubfile

pytestmark = pytest.mark.service

EXAMPLE_CSV_PATH = Path(__file__).resolve().parents[1] / "csv" / "valorant-data-example.csv"


def _csv_bytes(rows: list[dict[str, str]] | None = None, *, header: tuple[str, ...] = CSV_COLUMNS) -> bytes:
    if rows is None:
        base = dict.fromkeys(CSV_COLUMNS, "")
        base.update(
            {
                "match_date": "08/01/2022 15:30:00",
                "event_name": "Nerd Street Gamers",
                "event_stage": "Group Stage",
                "team1": "Booster Seat Gaming",
                "team2": "Pho Real",
                "team1_map_score": "2",
                "team2_map_score": "1",
                "map": "Breeze",
                "winner": "Booster Seat Gaming",
                "team1_total_rounds": "13",
                "team2_total_rounds": "7",
                "player_name": "Boltzy",
                "player_team": "Boos",
                "agent": "viper",
                "acs": "218",
                "kills": "17",
                "deaths": "12",
                "assists": "2",
                "adr": "141",
                "hs_percent": "0.19",
                "first_kills": "3",
                "first_deaths": "0",
                "plants": "0",
                "defuses": "0",
            }
        )
        rows = [base]

    lines = [CSV_DELIMITER.join(header)]
    for row in rows:
        lines.append(CSV_DELIMITER.join(row.get(col, "") for col in header))
    return ("\n".join(lines) + "\n").encode("utf-8-sig")


def _csv_upload(filename: str, content: bytes) -> FileStorage:
    return FileStorage(stream=BytesIO(content), filename=filename, content_type="text/csv")


def test_esports_service_creates_and_counts_esports_datasets(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(email="service@example.com", password="secret")
        meta = DSMetaDataRepository().create(
            title="Valorant CSV Service Dataset",
            description="Dataset creado desde EsportsService",
            publication_type=PublicationType.OTHER,
        )
        service = EsportsService()
        dataset = service.create(user_id=user.id, ds_meta_data_id=meta.id)

        assert dataset.id is not None
        assert isinstance(dataset, EsportsDataset)
        assert dataset.dataset_type == "esports"
        assert service.count() == 1
        assert service.get_or_404(dataset.id).name() == "Valorant CSV Service Dataset"


def test_save_temp_csv_validates_stores_and_disambiguates_filenames(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        user = UserRepository().create(email="csv-ok@example.com", password="secret")
        service = EsportsService()

        first = service.save_temp_csv(_csv_upload("matches.csv", EXAMPLE_CSV_PATH.read_bytes()), user)
        second = service.save_temp_csv(_csv_upload("matches.csv", _csv_bytes()), user)

        assert first["status"] == "ok"
        assert first["code"] == 200
        assert first["filename"] == "matches.csv"
        assert first["rows"] == 100

        assert second["status"] == "ok"
        assert second["code"] == 200
        assert second["filename"] == "matches (1).csv"
        assert second["rows"] == 1
        assert sorted(os.listdir(user.temp_folder())) == ["matches (1).csv", "matches.csv"]


def test_save_temp_csv_rejects_invalid_files_without_persisting_temp_files(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        user = UserRepository().create(email="csv-bad@example.com", password="secret")
        service = EsportsService()

        missing = service.save_temp_csv(None, user)
        wrong_ext = service.save_temp_csv(_csv_upload("model.uvl", _csv_bytes()), user)
        traversal = service.save_temp_csv(_csv_upload("../evil.csv", _csv_bytes()), user)
        bad_headers = service.save_temp_csv(_csv_upload("bad.csv", b"col1;col2\n1;2\n"), user)
        empty_csv = service.save_temp_csv(_csv_upload("empty.csv", b""), user)

        for result in (missing, wrong_ext, traversal, bad_headers, empty_csv):
            assert result["status"] == "error"
            assert result["code"] == 400
            assert "filename" not in result

        assert not os.path.isdir(user.temp_folder())


def test_create_from_form_persists_esports_dataset_multiple_csvs_and_moves_files(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        user = UserRepository().create(email="creator@example.com", password="secret")
        service = EsportsService()

        first = service.save_temp_csv(_csv_upload("part1.csv", _csv_bytes()), user)
        second = service.save_temp_csv(_csv_upload("part2.csv", EXAMPLE_CSV_PATH.read_bytes()), user)

        with test_app.test_request_context():
            form = DataSetForm(
                formdata=MultiDict(
                    [
                        ("dataset_type", DATASET_TYPE_ESPORTS),
                        ("title", "Valorant Masters CSV"),
                        ("desc", "Partidas oficiales de Valorant"),
                        ("publication_type", "other"),
                        ("tags", "valorant,esports"),
                        ("authors-0-name", "Morato, Rocío"),
                        ("csv_files-0-csv_filename", first["filename"]),
                        ("csv_files-1-csv_filename", second["filename"]),
                    ]
                ),
                meta={"csrf": False},
            )
            assert form.validate()

        dataset = service.create_from_form(form, user)
        assert dataset.id is not None
        assert dataset.dataset_type == "esports"
        assert dataset.ds_meta_data.title == "Valorant Masters CSV"
        assert [a.name for a in Author.query.filter_by(ds_meta_data_id=dataset.ds_meta_data_id).all()] == [
            "creator@example.com",
            "Morato, Rocío",
        ]

        hubfiles = Hubfile.query.filter_by(dataset_id=dataset.id).order_by(Hubfile.name).all()
        assert [hf.name for hf in hubfiles] == ["part1.csv", "part2.csv"]
        assert all(hf.feature_model_id is None for hf in hubfiles)

        dest_dir = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}"
        assert (dest_dir / "part1.csv").is_file()
        assert (dest_dir / "part2.csv").is_file()
        assert os.listdir(user.temp_folder()) == []


def test_create_from_form_rejects_tampered_or_missing_csv_and_rolls_back_on_error(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        user = UserRepository().create(email="rollback@example.com", password="secret")
        service = EsportsService()

        saved = service.save_temp_csv(_csv_upload("matches.csv", _csv_bytes()), user)
        temp_file = Path(user.temp_folder()) / saved["filename"]
        temp_file.write_text("corrupt;header\n1;2\n", encoding="utf-8")

        with test_app.test_request_context():
            bad_form = DataSetForm(
                formdata=MultiDict(
                    [
                        ("dataset_type", DATASET_TYPE_ESPORTS),
                        ("title", "Should Fail"),
                        ("desc", "Invalid temp CSV"),
                        ("publication_type", "other"),
                        ("csv_files-0-csv_filename", saved["filename"]),
                    ]
                ),
                meta={"csrf": False},
            )
            assert bad_form.validate()

        with pytest.raises(ValueError, match="columnas"):
            service.create_from_form(bad_form, user)
        assert EsportsDataset.query.count() == 0
        assert DSMetaData.query.count() == 0
        assert Hubfile.query.count() == 0

        # Rewrite valid CSV and simulate I/O failure during checksum calculation
        temp_file.write_bytes(_csv_bytes())
        monkeypatch.setattr(
            "app.features.dataset.services.calculate_checksum_and_size",
            lambda _path: (_ for _ in ()).throw(OSError("disk full")),
        )
        with pytest.raises(OSError, match="disk full"):
            service.create_from_form(bad_form, user)

        assert EsportsDataset.query.count() == 0
        assert DSMetaData.query.count() == 0
        assert Hubfile.query.count() == 0
        uploads_dir = tmp_path / "uploads" / f"user_{user.id}"
        assert not any(uploads_dir.rglob("*.csv")) if uploads_dir.exists() else True
