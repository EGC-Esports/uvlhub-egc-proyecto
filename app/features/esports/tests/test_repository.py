"""Repository-level tests for the esports feature."""

import csv
import gzip
from datetime import datetime

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import DSMetaDataRepository
from app.features.esports.models import CSV_COLUMNS, CSV_DELIMITER, EsportsDataset
from app.features.esports.repositories import EsportsRepository
from app.features.esports.seeders import EsportsSeeder

pytestmark = pytest.mark.repository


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
        created = repo.create(
            user_id=user.id,
            ds_meta_data_id=meta.id,
            match_date="08/01/2022 15:30",
            team1="Booster Seat Gaming",
            team2="Pho Real",
            winner="Booster Seat Gaming",
            team1_total_rounds=13,
            team2_total_rounds=7,
            map="Breeze",
        )

        fetched = repo.get_or_404(created.id)
        assert fetched.id == created.id
        assert fetched.name() == "Valorant Pro Matches"
        assert fetched.team1 == "Booster Seat Gaming"
        assert fetched.winner == "Booster Seat Gaming"


def test_esports_seeder_imports_csv_rows_in_batches(test_app, clean_database, tmp_path, monkeypatch):
    with test_app.app_context():
        user = UserRepository().create(email="user1@example.com", password="secret")
        csv_path = tmp_path / "valorant_esports_dataset.csv.gz"
        rows = [dict.fromkeys(CSV_COLUMNS, "") for _ in range(2)]
        rows[0].update(
            match_date="08/01/2022 15:30",
            team1="Booster Seat Gaming",
            team2="Pho Real",
            map="Breeze",
            winner="Booster Seat Gaming",
            kills="17",
            hs_percent="0.19",
        )
        rows[1].update(match_date="09/01/2022 16:00", player_name="Coach", player_team="")
        with gzip.open(csv_path, "wt", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS, delimiter=CSV_DELIMITER)
            writer.writeheader()
            writer.writerows(rows)

        monkeypatch.setattr("app.features.esports.seeders.ESPORTS_CSV_PATH", csv_path)
        monkeypatch.setattr("app.features.esports.seeders.SEED_BATCH_SIZE", 1)

        EsportsSeeder().run()

        seeded_rows = EsportsDataset.query.order_by(EsportsDataset.id).all()
        assert len(seeded_rows) == 2
        assert all(row.user_id == user.id for row in seeded_rows)
        assert all(row.ds_meta_data.title == "Valorant Esports Dataset" for row in seeded_rows)
        assert {row.id for row in seeded_rows[0].ds_meta_data.esports_datasets} == {row.id for row in seeded_rows}
        assert seeded_rows[0].match_date == datetime(2022, 1, 8, 15, 30)
        assert seeded_rows[0].kills == 17
        assert seeded_rows[0].hs_percent == pytest.approx(0.19)
        assert seeded_rows[1].player_name == "Coach"
        assert seeded_rows[1].player_team is None
