import csv
import os
from itertools import islice

from splent_framework.services.BaseService import BaseService

from app.features.auth.models import User
from app.features.dataset.models import BaseDataset
from app.features.esports.validators import CSV_DELIMITER
from app.features.hubfile.models import Hubfile
from app.features.hubfile.repositories import (
    HubfileDownloadRecordRepository,
    HubfileRepository,
    HubfileViewRecordRepository,
)

CSV_PREVIEW_MAX_ROWS = 100


class HubfileService(BaseService):
    def __init__(self):
        super().__init__(HubfileRepository())
        self.hubfile_view_record_repository = HubfileViewRecordRepository()
        self.hubfile_download_record_repository = HubfileDownloadRecordRepository()

    def get_owner_user_by_hubfile(self, hubfile: Hubfile) -> User | None:
        return self.repository.get_owner_user_by_hubfile(hubfile)

    def get_dataset_by_hubfile(self, hubfile: Hubfile) -> BaseDataset | None:
        return self.repository.get_dataset_by_hubfile(hubfile)

    def get_path_by_hubfile(self, hubfile: Hubfile) -> str:

        hubfile_user = self.get_owner_user_by_hubfile(hubfile)
        hubfile_dataset = self.get_dataset_by_hubfile(hubfile)
        if hubfile_user is None or hubfile_dataset is None:
            raise ValueError(f"Hubfile<{hubfile.id}> has no owning dataset or user.")
        working_dir = os.getenv("WORKING_DIR", "")

        path = os.path.join(
            working_dir, "uploads", f"user_{hubfile_user.id}", f"dataset_{hubfile_dataset.id}", hubfile.name
        )

        return path

    def total_hubfile_views(self) -> int:
        return self.hubfile_view_record_repository.total_hubfile_views()

    def total_hubfile_downloads(self) -> int:
        hubfile_download_record_repository = HubfileDownloadRecordRepository()
        return hubfile_download_record_repository.total_hubfile_downloads()

    def directory_for(self, hubfile: Hubfile) -> str:
        """Absolute filesystem directory holding the hubfile, for send_from_directory.

        Made absolute explicitly: with WORKING_DIR unset (a local run outside
        Docker, or CI) the path is relative, and send_from_directory resolves a
        relative directory against the app package (app/), not the current
        directory that read_text uses, so every download was a 404.
        """
        return os.path.abspath(os.path.dirname(self.get_path_by_hubfile(hubfile)))

    def read_text(self, hubfile: Hubfile) -> str | None:
        """Read the hubfile's text content. Returns ``None`` if the file is missing."""
        path = self.get_path_by_hubfile(hubfile)
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    def read_csv_preview(self, hubfile: Hubfile) -> dict:
        """Read a bounded table preview for a CSV belonging to an Esports dataset."""
        dataset = self.get_dataset_by_hubfile(hubfile)
        if dataset is None or dataset.dataset_type != "esports" or not hubfile.name.lower().endswith(".csv"):
            raise ValueError("CSV preview is only available for Esports CSV files.")

        with open(self.get_path_by_hubfile(hubfile), "r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.reader(csv_file, delimiter=CSV_DELIMITER, strict=True)
            headers = next(reader, None)
            if headers is None:
                raise ValueError("The CSV file is empty.")

            preview_rows = list(islice(reader, CSV_PREVIEW_MAX_ROWS + 1))

        return {
            "headers": headers,
            "rows": preview_rows[:CSV_PREVIEW_MAX_ROWS],
            "has_more": len(preview_rows) > CSV_PREVIEW_MAX_ROWS,
        }


class HubfileDownloadRecordService(BaseService):
    def __init__(self):
        super().__init__(HubfileDownloadRecordRepository())

    def record_download(self, user, file_id: int, cookie: str) -> None:
        """Record a download once per (user/anonymous, file, cookie) tuple."""
        from datetime import datetime, timezone

        user_id = user.id if user.is_authenticated else None
        if self.repository.find_by_user_file_cookie(user_id, file_id, cookie):
            return
        self.create(
            user_id=user_id,
            file_id=file_id,
            download_date=datetime.now(timezone.utc),
            download_cookie=cookie,
        )


class HubfileViewRecordService(BaseService):
    def __init__(self):
        super().__init__(HubfileViewRecordRepository())

    def record_view(self, user, file_id: int, cookie: str) -> None:
        """Record a view once per (user/anonymous, file, cookie) tuple."""
        from datetime import datetime, timezone

        user_id = user.id if user.is_authenticated else None
        if self.repository.find_by_user_file_cookie(user_id, file_id, cookie):
            return
        self.create(
            user_id=user_id,
            file_id=file_id,
            view_date=datetime.now(timezone.utc),
            view_cookie=cookie,
        )
