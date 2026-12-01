import copy
import hashlib
import os
import threading
import uuid
from datetime import datetime, timezone

ALLOWED_FILE_EXTENSIONS = frozenset({".csv", ".uvl"})
DEFAULT_BASE_URL = "/fakenodo/api/deposit/depositions"


class DepositionNotFoundError(LookupError):
    """Raised when a deposition ID does not exist in fakenodo."""


class InvalidDepositionDataError(ValueError):
    """Raised when the payload to create a deposition is malformed."""


class InvalidFileUploadError(ValueError):
    """Raised when an uploaded file is missing, invalid, or has an unsupported extension."""


class FakenodoService:
    """In-memory behaviour of the fictitious Zenodo.

    It does not extend ``BaseService`` because fakenodo has no model of its own:
    a table would need a migration that production would also run (DEC-006).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._depositions: dict[int, dict] = {}
        self._next_id = 1

    def reset(self) -> None:
        """Clear all stored depositions and reset the ID sequence."""
        with self._lock:
            self._depositions.clear()
            self._next_id = 1

    @staticmethod
    def _build_links(deposition_id: int, base_url: str | None) -> dict[str, str]:
        root = (base_url or DEFAULT_BASE_URL).rstrip("/")
        return {
            "self": f"{root}/{deposition_id}",
            "files": f"{root}/{deposition_id}/files",
            "publish": f"{root}/{deposition_id}/actions/publish",
        }

    def get_all_depositions(self) -> list[dict]:
        """Return all stored depositions, like Zenodo's deposition list."""
        with self._lock:
            return [copy.deepcopy(self._depositions[dep_id]) for dep_id in sorted(self._depositions)]

    def create_deposition(self, payload: dict | None = None, base_url: str | None = None) -> dict:
        """Create and store a new draft deposition in Zenodo's response shape."""
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise InvalidDepositionDataError("Deposition payload must be a JSON object.")

        metadata = payload.get("metadata", {})
        if not isinstance(metadata, dict):
            raise InvalidDepositionDataError("Deposition metadata must be a JSON object.")

        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            deposition_id = self._next_id
            self._next_id += 1
            deposition = {
                "id": deposition_id,
                "conceptrecid": str(deposition_id),
                "created": now,
                "modified": now,
                "metadata": copy.deepcopy(metadata),
                "title": metadata.get("title", ""),
                "state": "unsubmitted",
                "submitted": False,
                "files": [],
                "doi": None,
                "links": self._build_links(deposition_id, base_url),
            }
            self._depositions[deposition_id] = deposition
            return copy.deepcopy(deposition)

    def get_deposition(self, deposition_id: int) -> dict:
        """Return a single deposition by ID."""
        with self._lock:
            deposition = self._depositions.get(deposition_id)
            if deposition is None:
                raise DepositionNotFoundError(f"Deposition {deposition_id} not found.")
            return copy.deepcopy(deposition)

    def delete_deposition(self, deposition_id: int) -> None:
        """Remove a stored deposition by ID."""
        with self._lock:
            if deposition_id not in self._depositions:
                raise DepositionNotFoundError(f"Deposition {deposition_id} not found.")
            del self._depositions[deposition_id]

    def upload_file(self, deposition_id: int, filename: str | None, content: bytes | None) -> dict:
        """Attach a CSV or UVL file's metadata to an existing deposition."""
        with self._lock:
            deposition = self._depositions.get(deposition_id)
            if deposition is None:
                raise DepositionNotFoundError(f"Deposition {deposition_id} not found.")

            if content is None:
                raise InvalidFileUploadError("A file must be provided.")

            clean_name = os.path.basename((filename or "").strip())
            if not clean_name:
                raise InvalidFileUploadError("Filename must not be empty.")

            extension = os.path.splitext(clean_name)[1].lower()
            if extension not in ALLOWED_FILE_EXTENSIONS:
                allowed = ", ".join(sorted(ALLOWED_FILE_EXTENSIONS))
                raise InvalidFileUploadError(f"Unsupported file extension '{extension}'. Allowed: {allowed}.")

            if any(existing["filename"] == clean_name for existing in deposition["files"]):
                raise InvalidFileUploadError(f"File '{clean_name}' already exists in deposition {deposition_id}.")

            file_id = str(uuid.uuid4())
            file_entry = {
                "id": file_id,
                "filename": clean_name,
                "filesize": len(content),
                "checksum": hashlib.md5(content, usedforsecurity=False).hexdigest(),
                "links": {
                    "self": f"{deposition['links']['files']}/{file_id}",
                },
            }
            deposition["files"].append(file_entry)
            deposition["modified"] = datetime.now(timezone.utc).isoformat()
            return copy.deepcopy(file_entry)
