import csv
import gzip
from pathlib import Path

from splent_framework.seeders.BaseSeeder import BaseSeeder

from app.features.auth.models import User
from app.features.dataset.models import DSMetaData, PublicationType
from app.features.esports.models import CSV_COLUMNS, CSV_DELIMITER, EsportsDataset

ESPORTS_CSV_PATH = Path(__file__).resolve().parent / "csv" / "valorant_esports_dataset.csv.gz"
SEED_BATCH_SIZE = 1000


class EsportsSeeder(BaseSeeder):
    priority = 3

    def run(self):
        if not ESPORTS_CSV_PATH.is_file():
            raise FileNotFoundError(f"No se encuentra el CSV de Esports: {ESPORTS_CSV_PATH}")

        user = User.query.filter_by(email="user1@example.com").first()
        if user is None:
            raise RuntimeError("No se encontró user1@example.com. Ejecuta primero el seeder auth.")

        with gzip.open(ESPORTS_CSV_PATH, "rt", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file, delimiter=CSV_DELIMITER)
            if tuple(reader.fieldnames or ()) != CSV_COLUMNS:
                raise ValueError(f"El CSV debe tener estas columnas, en este orden: {', '.join(CSV_COLUMNS)}")

            metadata = self.seed(
                [
                    DSMetaData(
                        title="Valorant Esports Dataset",
                        description="Partidas profesionales de Valorant con estadísticas por jugador y mapa.",
                        publication_type=PublicationType.OTHER,
                        tags="valorant,esports",
                    )
                ]
            )[0]

            batch = []
            for line_number, row in enumerate(reader, start=2):
                if None in row:
                    raise ValueError(f"El CSV contiene columnas adicionales en la línea {line_number}.")
                try:
                    batch.append(EsportsDataset.from_csv_row(row, user_id=user.id, ds_meta_data_id=metadata.id))
                except (TypeError, ValueError) as error:
                    raise ValueError(f"Fila inválida en la línea {line_number}: {error}") from error

                if len(batch) == SEED_BATCH_SIZE:
                    self.seed(batch)
                    batch = []

            if batch:
                self.seed(batch)
