import gzip
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from splent_framework.seeders.BaseSeeder import BaseSeeder

from app.features.auth.models import User
from app.features.dataset.models import Author, DSMetaData, PublicationType
from app.features.dataset.services import calculate_checksum_and_size
from app.features.esports.models import EsportsDataset
from app.features.esports.validators import validate_esports_csv
from app.features.hubfile.models import Hubfile

ESPORTS_CSV_GZ_PATH = Path(__file__).resolve().parent / "csv" / "valorant_esports_dataset.csv.gz"
ESPORTS_CSV_FILENAME = "valorant_esports_dataset.csv"
ESPORTS_SAMPLE_TITLE = "Valorant Esports Dataset"
ESPORTS_SAMPLE_DOI = "10.1234/esports-valorant"
ESPORTS_SAMPLE_DEPOSITION_ID = 5


def _write_decompressed_csv(src_gz: Path, dest_path: Path) -> None:
    """Descomprime ``src_gz`` de forma atómica en ``dest_path``."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest_path.parent, delete=False) as tmp_file:
            tmp_path = Path(tmp_file.name)
        with gzip.open(src_gz, "rb") as src, open(tmp_path, "wb") as dst:
            shutil.copyfileobj(src, dst)
        os.replace(tmp_path, dest_path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


class EsportsSeeder(BaseSeeder):
    priority = 3

    def run(self):
        validate_esports_csv(ESPORTS_CSV_GZ_PATH)

        user = User.query.filter_by(email="user1@example.com").first()
        if user is None:
            raise RuntimeError("No se encontró user1@example.com. Ejecuta primero el seeder auth.")

        load_dotenv()
        working_dir = Path(os.getenv("WORKING_DIR", ""))

        existing = EsportsDataset.query.join(DSMetaData).filter(DSMetaData.dataset_doi == ESPORTS_SAMPLE_DOI).first()
        if existing is not None:
            self._ensure_existing_file(existing, working_dir)
            return

        self._create_initial_dataset(user, working_dir)

    def _ensure_existing_file(self, dataset: EsportsDataset, working_dir: Path) -> None:
        dest_path = working_dir / "uploads" / f"user_{dataset.user_id}" / f"dataset_{dataset.id}" / ESPORTS_CSV_FILENAME
        created_file = False
        try:
            if not dest_path.is_file():
                _write_decompressed_csv(ESPORTS_CSV_GZ_PATH, dest_path)
                created_file = True

            checksum, size = calculate_checksum_and_size(dest_path)
            hubfile = Hubfile.query.filter_by(dataset_id=dataset.id, name=ESPORTS_CSV_FILENAME).first()
            changed = False
            if hubfile is None:
                self.db.session.add(
                    Hubfile(
                        name=ESPORTS_CSV_FILENAME,
                        checksum=checksum,
                        size=size,
                        dataset_id=dataset.id,
                        feature_model_id=None,
                    )
                )
                changed = True
            elif hubfile.checksum != checksum or hubfile.size != size:
                hubfile.checksum = checksum
                hubfile.size = size
                changed = True

            if changed:
                self.db.session.commit()
        except Exception:
            self.db.session.rollback()
            if created_file:
                dest_path.unlink(missing_ok=True)
            raise

    def _create_initial_dataset(self, user: User, working_dir: Path) -> None:
        dest_folder: Path | None = None
        dest_path: Path | None = None
        created_file = False
        try:
            metadata = DSMetaData(
                deposition_id=ESPORTS_SAMPLE_DEPOSITION_ID,
                title=ESPORTS_SAMPLE_TITLE,
                description=(
                    "Partidas profesionales de Valorant procedentes de Kaggle "
                    "(157.939 registros por jugador y mapa)."
                ),
                publication_type=PublicationType.OTHER,
                publication_doi=ESPORTS_SAMPLE_DOI,
                dataset_doi=ESPORTS_SAMPLE_DOI,
                tags="valorant, esports, kaggle",
            )
            self.db.session.add(metadata)
            self.db.session.flush()

            self.db.session.add(
                Author(
                    name="Kaggle Valorant Pro Matches",
                    affiliation="Valorant Esports",
                    orcid="",
                    ds_meta_data_id=metadata.id,
                )
            )

            dataset = EsportsDataset(
                user_id=user.id,
                ds_meta_data_id=metadata.id,
                created_at=datetime.now(timezone.utc),
            )
            self.db.session.add(dataset)
            self.db.session.flush()

            dest_folder = working_dir / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}"
            dest_path = dest_folder / ESPORTS_CSV_FILENAME
            _write_decompressed_csv(ESPORTS_CSV_GZ_PATH, dest_path)
            created_file = True

            checksum, size = calculate_checksum_and_size(dest_path)
            self.db.session.add(
                Hubfile(
                    name=ESPORTS_CSV_FILENAME,
                    checksum=checksum,
                    size=size,
                    dataset_id=dataset.id,
                    feature_model_id=None,
                )
            )
            self.db.session.commit()
        except Exception:
            self.db.session.rollback()
            if created_file and dest_path is not None:
                dest_path.unlink(missing_ok=True)
            if dest_folder is not None and dest_folder.is_dir():
                try:
                    dest_folder.rmdir()
                except OSError:
                    pass
            raise
