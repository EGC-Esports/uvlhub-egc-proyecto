"""Repository-level tests for esports: single dataset, Hubfile CSV, STI queries, and seeders."""

import csv
import gzip
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import db
from app.features.auth.repositories import UserRepository
from app.features.auth.seeders import AuthSeeder
from app.features.dataset.models import (
    BaseDataset,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
    PublicationType,
    UVLDataset,
)
from app.features.dataset.repositories import (
    DataSetRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.dataset.seeders import DataSetSeeder
from app.features.esports.models import CSV_COLUMNS, CSV_DELIMITER, EsportsDataset
from app.features.esports.repositories import EsportsRepository
from app.features.esports.seeders import (
    ESPORTS_CSV_FILENAME,
    ESPORTS_CSV_GZ_PATH,
    ESPORTS_SAMPLE_DOI,
    EsportsSeeder,
    _write_decompressed_csv,
)
from app.features.hubfile.models import Hubfile
from app.features.hubfile.repositories import HubfileRepository
from app.features.hubfile.services import HubfileService

pytestmark = pytest.mark.repository


def _sample_gz(tmp_path: Path, row_count: int = 2) -> Path:
    gz_path = tmp_path / "sample.csv.gz"
    rows = [dict.fromkeys(CSV_COLUMNS, "") for _ in range(row_count)]
    rows[0].update(
        match_date="08/01/2022 15:30",
        team1="Booster Seat Gaming",
        team2="Pho Real",
        map="Breeze",
        winner="Booster Seat Gaming",
        kills="17",
        hs_percent="0.19",
    )
    if row_count > 1:
        rows[1].update(match_date="09/01/2022 16:00", player_name="Coach", player_team="")

    with gzip.open(gz_path, "wt", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS, delimiter=CSV_DELIMITER)
        writer.writeheader()
        writer.writerows(rows)
    return gz_path


def test_esports_repository_creates_and_retrieves_esports_dataset(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(email="valorant@example.com", password="secret")
        meta = DSMetaDataRepository().create(
            title="Valorant Pro Matches",
            description="Partidas profesionales de Valorant en CSV",
            publication_type=PublicationType.OTHER,
            tags="valorant,esports",
        )
        repo = EsportsRepository()
        created = repo.create(user_id=user.id, ds_meta_data_id=meta.id)

        fetched = repo.get_or_404(created.id)
        assert fetched.id == created.id
        assert fetched.dataset_type == "esports"
        assert fetched.name() == "Valorant Pro Matches"
        assert fetched.files() == []


def test_esports_seeder_imports_real_kaggle_csv_as_single_dataset_and_single_hubfile(
    test_app, clean_database, tmp_path, monkeypatch
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user = UserRepository().create(email="user1@example.com", password="secret")

        EsportsSeeder().run()
        EsportsSeeder().run()  # Idempotente: no crea duplicados

        assert EsportsDataset.query.count() == 1
        assert DSMetaData.query.filter_by(dataset_doi=ESPORTS_SAMPLE_DOI).count() == 1
        assert Hubfile.query.filter_by(name=ESPORTS_CSV_FILENAME).count() == 1

        dataset = EsportsDataset.query.one()
        hubfile = Hubfile.query.filter_by(dataset_id=dataset.id).one()
        stored_csv = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}" / ESPORTS_CSV_FILENAME

        assert dataset.user_id == user.id
        assert dataset.files() == [hubfile]
        assert dataset.get_files_count() == 1
        assert dataset.get_file_total_size() == stored_csv.stat().st_size
        assert hubfile.feature_model_id is None
        assert hubfile.size != ESPORTS_CSV_GZ_PATH.stat().st_size  # tamaño del CSV descomprimido, no del .gz
        assert stored_csv.is_file()

        with stored_csv.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, delimiter=CSV_DELIMITER)
            header = tuple(next(reader))
            data_rows = sum(1 for _ in reader)
        assert header == CSV_COLUMNS
        assert data_rows == 157939

        assert HubfileRepository().get_dataset_by_hubfile(hubfile).id == dataset.id
        assert HubfileRepository().get_owner_user_by_hubfile(hubfile).id == user.id
        assert Path(HubfileService().get_path_by_hubfile(hubfile)) == stored_csv


def test_esports_seeder_repairs_missing_file_or_hubfile_without_duplicating(
    test_app, clean_database, tmp_path, monkeypatch
):
    gz_path = _sample_gz(tmp_path)
    monkeypatch.setattr("app.features.esports.seeders.ESPORTS_CSV_GZ_PATH", gz_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))

    with test_app.app_context():
        user = UserRepository().create(email="user1@example.com", password="secret")
        EsportsSeeder().run()

        dataset = EsportsDataset.query.one()
        stored_csv = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}" / ESPORTS_CSV_FILENAME
        stored_csv.unlink()
        Hubfile.query.filter_by(dataset_id=dataset.id).delete()
        db.session.commit()

        EsportsSeeder().run()

        assert EsportsDataset.query.count() == 1
        assert Hubfile.query.filter_by(dataset_id=dataset.id).count() == 1
        assert stored_csv.is_file()


def test_esports_seeder_rolls_back_and_cleans_up_on_error(test_app, clean_database, tmp_path, monkeypatch):
    gz_path = _sample_gz(tmp_path)
    monkeypatch.setattr("app.features.esports.seeders.ESPORTS_CSV_GZ_PATH", gz_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))

    with test_app.app_context():
        # Sin usuario propietario -> falla limpiamente sin crear registros
        with pytest.raises(RuntimeError, match="user1@example.com"):
            EsportsSeeder().run()
        assert EsportsDataset.query.count() == 0

        UserRepository().create(email="user1@example.com", password="secret")
        with monkeypatch.context() as mp:
            mp.setattr(
                "app.features.esports.seeders.calculate_checksum_and_size",
                lambda _path: (_ for _ in ()).throw(OSError("disk error")),
            )
            with pytest.raises(OSError, match="disk error"):
                EsportsSeeder().run()

        assert EsportsDataset.query.count() == 0
        assert DSMetaData.query.count() == 0
        assert Hubfile.query.count() == 0
        uploads_dir = tmp_path / "uploads"
        assert not any(uploads_dir.rglob("*.csv")) if uploads_dir.exists() else True

        # Si falla al autorreparar un fichero faltante, limpia el fichero recién creado.
        EsportsSeeder().run()

        dataset = EsportsDataset.query.one()
        stored_csv = tmp_path / "uploads" / f"user_{dataset.user_id}" / f"dataset_{dataset.id}" / ESPORTS_CSV_FILENAME
        stored_csv.unlink()
        with monkeypatch.context() as mp:
            mp.setattr(
                "app.features.esports.seeders.calculate_checksum_and_size",
                lambda _path: (_ for _ in ()).throw(OSError("repair error")),
            )
            with pytest.raises(OSError, match="repair error"):
                EsportsSeeder().run()
        assert not stored_csv.exists()


def test_polymorphic_queries_and_records_work_for_both_uvl_and_esports(test_app, clean_database):
    with test_app.app_context():
        user = UserRepository().create(email="poly@example.com", password="secret")
        uvl_meta = DSMetaDataRepository().create(
            title="UVL Dataset",
            description="desc",
            publication_type=PublicationType.OTHER,
            dataset_doi="10.1234/u1",
        )
        esp_meta = DSMetaDataRepository().create(
            title="Esports Dataset",
            description="desc",
            publication_type=PublicationType.OTHER,
            dataset_doi="10.1234/e1",
        )
        local_esp_meta = DSMetaDataRepository().create(
            title="Local Esports",
            description="desc",
            publication_type=PublicationType.OTHER,
            dataset_doi=None,
        )

        uvl_ds = DataSetRepository().create(user_id=user.id, ds_meta_data_id=uvl_meta.id)
        esp_ds = EsportsRepository().create(user_id=user.id, ds_meta_data_id=esp_meta.id)
        local_esp_ds = EsportsRepository().create(user_id=user.id, ds_meta_data_id=local_esp_meta.id)

        assert isinstance(uvl_ds, UVLDataset)
        assert isinstance(esp_ds, EsportsDataset)

        all_ds = BaseDataset.query.order_by(BaseDataset.id).all()
        assert [type(d) for d in all_ds] == [UVLDataset, EsportsDataset, EsportsDataset]
        assert {d.id for d in user.data_sets} == {uvl_ds.id, esp_ds.id, local_esp_ds.id}

        repo = DataSetRepository()
        assert {d.id for d in repo.get_synchronized(user.id)} == {uvl_ds.id, esp_ds.id}
        assert [d.id for d in repo.get_unsynchronized(user.id)] == [local_esp_ds.id]
        assert repo.count_synchronized_datasets() == 2
        assert repo.count_unsynchronized_datasets() == 1
        assert repo.count_for_user(user.id) == 3
        assert {d.id for d in repo.latest_synchronized()} == {uvl_ds.id, esp_ds.id}
        assert [d.id for d in repo.get_synchronized_excluding(uvl_ds.id)] == [esp_ds.id]

        now = datetime.now(timezone.utc)
        db.session.add_all(
            [
                DSDownloadRecord(dataset_id=uvl_ds.id, download_cookie="c1", download_date=now),
                DSDownloadRecord(dataset_id=esp_ds.id, download_cookie="c2", download_date=now),
                DSDownloadRecord(dataset_id=esp_ds.id, download_cookie="c3", download_date=now),
                DSViewRecord(dataset_id=uvl_ds.id, view_cookie="v1", view_date=now),
                DSViewRecord(dataset_id=esp_ds.id, view_cookie="v2", view_date=now),
            ]
        )
        db.session.commit()

        top_dl = DSDownloadRecordRepository().get_top_datasets_in_range(
            now - timedelta(days=1), now + timedelta(days=1), limit=5
        )
        assert {item["dataset_id"]: item["total"] for item in top_dl} == {esp_ds.id: 2, uvl_ds.id: 1}
        top_views = DSViewRecordRepository().get_top_datasets_in_range(
            now - timedelta(days=1), now + timedelta(days=1), limit=5
        )
        assert {item["dataset_id"]: item["total"] for item in top_views} == {uvl_ds.id: 1, esp_ds.id: 1}


def test_uvl_and_esports_seeders_run_together_without_regression(test_app, clean_database, tmp_path, monkeypatch):
    import shutil

    repo_root = Path(__file__).resolve().parents[4]
    shutil.copytree(
        repo_root / "app" / "features" / "dataset" / "uvl_examples",
        tmp_path / "app" / "features" / "dataset" / "uvl_examples",
    )
    gz_path = _sample_gz(tmp_path)
    monkeypatch.setattr("app.features.esports.seeders.ESPORTS_CSV_GZ_PATH", gz_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))

    with test_app.app_context():
        AuthSeeder().run()
        DataSetSeeder().run()
        EsportsSeeder().run()

        assert UVLDataset.query.count() == 4
        assert EsportsDataset.query.count() == 1
        assert BaseDataset.query.count() == 5
        assert Hubfile.query.count() == 13


def test_esports_seeder_updates_stale_hubfile_checksum_and_size(test_app, clean_database, tmp_path, monkeypatch):
    gz_path = _sample_gz(tmp_path)
    monkeypatch.setattr("app.features.esports.seeders.ESPORTS_CSV_GZ_PATH", gz_path)
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))

    with test_app.app_context():
        user = UserRepository().create(email="user1@example.com", password="secret")
        EsportsSeeder().run()

        dataset = EsportsDataset.query.one()
        hubfile = Hubfile.query.filter_by(dataset_id=dataset.id).one()
        real_checksum = hubfile.checksum
        real_size = hubfile.size

        hubfile.checksum = "stale-checksum"
        hubfile.size = 1
        db.session.commit()

        EsportsSeeder().run()

        refreshed = Hubfile.query.filter_by(dataset_id=dataset.id).one()
        assert EsportsDataset.query.count() == 1
        assert Hubfile.query.filter_by(dataset_id=dataset.id).count() == 1
        assert refreshed.checksum == real_checksum
        assert refreshed.size == real_size
        assert (tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}" / ESPORTS_CSV_FILENAME).is_file()


def test_write_decompressed_csv_cleans_up_temp_file_on_corrupt_gzip(tmp_path):
    bad_gz = tmp_path / "corrupt.csv.gz"
    bad_gz.write_bytes(b"not-a-valid-gzip-payload")
    dest_dir = tmp_path / "out"
    dest_path = dest_dir / "dataset.csv"

    with pytest.raises(OSError):
        _write_decompressed_csv(bad_gz, dest_path)

    assert not dest_path.exists()
    assert list(dest_dir.iterdir()) == []
