import logging
import os
import shutil
import tempfile
from pathlib import Path

from splent_framework.services.BaseService import BaseService

from app.features.dataset.repositories import AuthorRepository, DSMetaDataRepository
from app.features.esports.models import EsportsDataset
from app.features.esports.repositories import EsportsRepository
from app.features.esports.validators import validate_csv_filename, validate_esports_csv
from app.features.hubfile.repositories import HubfileRepository

logger = logging.getLogger(__name__)


class EsportsService(BaseService):
    def __init__(self):
        super().__init__(EsportsRepository())
        self.author_repository = AuthorRepository()
        self.dsmetadata_repository = DSMetaDataRepository()
        self.hubfile_repository = HubfileRepository()

    def save_temp_csv(self, file, current_user) -> dict:
        """Valida sintáctica y estructuralmente un CSV de Esports y lo guarda en la carpeta temporal del usuario."""
        if not file:
            return {"status": "error", "code": 400, "message": "No se ha enviado ningún archivo CSV."}

        try:
            safe_filename = validate_csv_filename(getattr(file, "filename", None))
        except ValueError as exc:
            return {"status": "error", "code": 400, "message": str(exc)}

        staging_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp_file:
                staging_path = Path(tmp_file.name)
            file.save(str(staging_path))
            row_count = validate_esports_csv(staging_path)
        except ValueError as exc:
            if staging_path is not None:
                staging_path.unlink(missing_ok=True)
            return {"status": "error", "code": 400, "message": str(exc)}
        except Exception as exc:
            if staging_path is not None:
                staging_path.unlink(missing_ok=True)
            logger.exception("Error inesperado al validar el CSV temporal: %s", exc)
            return {"status": "error", "code": 500, "message": "No se pudo procesar el archivo CSV."}

        temp_folder = Path(current_user.temp_folder())
        temp_folder.mkdir(parents=True, exist_ok=True)

        filename = safe_filename
        target = temp_folder / filename
        if target.exists():
            base, ext = os.path.splitext(safe_filename)
            i = 1
            while (temp_folder / f"{base} ({i}){ext}").exists():
                i += 1
            filename = f"{base} ({i}){ext}"
            target = temp_folder / filename

        try:
            shutil.move(str(staging_path), str(target))
        except Exception as exc:
            if staging_path is not None:
                staging_path.unlink(missing_ok=True)
            logger.exception("Error moviendo el CSV validado a la carpeta temporal: %s", exc)
            return {"status": "error", "code": 500, "message": "No se pudo guardar el archivo CSV temporal."}

        return {
            "status": "ok",
            "code": 200,
            "message": "CSV subido y validado correctamente",
            "filename": filename,
            "rows": row_count,
        }

    def create_from_form(self, form, current_user) -> EsportsDataset:
        """Crea un ``EsportsDataset`` con sus metadatos, autores y ``Hubfile`` CSV de forma atómica."""
        from app.features.dataset.services import calculate_checksum_and_size

        raw_filenames = form.get_csv_filenames() if hasattr(form, "get_csv_filenames") else []
        if not raw_filenames:
            raise ValueError("Debes subir al menos un archivo CSV válido.")

        temp_folder = Path(current_user.temp_folder()).resolve()
        validated_files: list[tuple[str, Path]] = []
        seen_filenames: set[str] = set()

        for raw_name in raw_filenames:
            safe_name = validate_csv_filename(raw_name)
            if safe_name in seen_filenames:
                raise ValueError(f"El archivo CSV '{safe_name}' está duplicado en la petición.")
            seen_filenames.add(safe_name)

            src_path = (temp_folder / safe_name).resolve()
            if not src_path.is_relative_to(temp_folder):
                raise ValueError("Ruta de archivo CSV no válida.")
            if not src_path.is_file():
                raise ValueError(f"No se encontró el archivo CSV temporal '{safe_name}'. Vuelve a subirlo.")

            validate_esports_csv(src_path)
            validated_files.append((safe_name, src_path))

        profile = getattr(current_user, "profile", None)
        if profile is not None:
            main_author = {
                "name": f"{profile.surname}, {profile.name}",
                "affiliation": profile.affiliation,
                "orcid": profile.orcid,
            }
        else:
            main_author = {
                "name": current_user.email,
                "affiliation": None,
                "orcid": None,
            }

        working_dir = Path(os.getenv("WORKING_DIR", ""))
        dest_folder: Path | None = None
        created_paths: list[Path] = []

        try:
            dsmetadata = self.dsmetadata_repository.create(commit=False, **form.get_dsmetadata())
            for author_data in [main_author] + form.get_authors():
                author = self.author_repository.create(commit=False, ds_meta_data_id=dsmetadata.id, **author_data)
                dsmetadata.authors.append(author)

            dataset = self.create(commit=False, user_id=current_user.id, ds_meta_data_id=dsmetadata.id)

            dest_folder = working_dir / "uploads" / f"user_{current_user.id}" / f"dataset_{dataset.id}"
            dest_folder.mkdir(parents=True, exist_ok=True)

            for filename, src_path in validated_files:
                dest_path = dest_folder / filename
                shutil.copy2(str(src_path), str(dest_path))
                created_paths.append(dest_path)

                checksum, size = calculate_checksum_and_size(str(dest_path))
                hubfile = self.hubfile_repository.create(
                    commit=False,
                    name=filename,
                    checksum=checksum,
                    size=size,
                    dataset_id=dataset.id,
                    feature_model_id=None,
                )
                dataset.csv_files.append(hubfile)

            self.repository.session.commit()
        except Exception:
            self.repository.session.rollback()
            for dest_path in created_paths:
                dest_path.unlink(missing_ok=True)
            if dest_folder is not None and dest_folder.is_dir():
                try:
                    dest_folder.rmdir()
                except OSError:
                    pass
            raise

        for _filename, src_path in validated_files:
            src_path.unlink(missing_ok=True)

        return dataset
