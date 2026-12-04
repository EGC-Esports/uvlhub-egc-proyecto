import copy
import hashlib
import os
import threading
import uuid
from datetime import datetime, timezone

ALLOWED_FILE_EXTENSIONS = frozenset({".csv", ".uvl"})
DEFAULT_BASE_URL = "/fakenodo/api/deposit/depositions"

# 10.5072 is DataCite's test prefix: no real DOI starts with it, so a fakenodo
# DOI can never be mistaken for a Zenodo one (10.5281). See DEC-014.
DOI_PREFIX = "10.5072"

# Deposition states, as Zenodo names them.
STATE_DRAFT = "unsubmitted"  # draft: files can be added and removed
STATE_EDITING = "inprogress"  # published and reopened with "edit": metadata only
STATE_PUBLISHED = "done"


def build_doi(record_id: int) -> str:
    """DOI of one specific version."""
    return f"{DOI_PREFIX}/fakenodo.{record_id}"


def build_concept_doi(conceptrecid: str) -> str:
    """DOI shared by every version of the same record.

    It carries ``concept`` in the suffix because fakenodo numbers the concept
    with the ID of its first version (``conceptrecid``, from WI-2.2): without it
    the concept DOI and the DOI of version 1 would be the same string.
    """
    return f"{DOI_PREFIX}/fakenodo.concept.{conceptrecid}"


class DepositionNotFoundError(LookupError):
    """Raised when a deposition ID does not exist in fakenodo."""


class InvalidDepositionDataError(ValueError):
    """Raised when the payload to create a deposition is malformed."""


class InvalidFileUploadError(ValueError):
    """Raised when an uploaded file is missing, invalid, or has an unsupported extension."""


class InvalidDepositionStateError(ValueError):
    """Raised when an action is not allowed in the current state of the deposition (WI-2.3)."""


class DepositionFileNotFoundError(LookupError):
    """Raised when a file ID does not exist in a deposition."""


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

            if deposition["submitted"]:
                raise InvalidDepositionStateError(
                    f"Deposition {deposition_id} is published and its files are locked. "
                    "Create a new version to change them."
                )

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

    # ------------------------------------------------------------------
    # Publication, DOI and versioning (WI-2.3, #16)
    #
    # Same rules as Zenodo, so uvlhub learns the real workflow in development:
    #   * publish gives a draft its own DOI and a concept DOI;
    #   * "edit" reopens a published deposition for metadata only (its files
    #     stay locked) and publishing it again keeps the DOI;
    #   * "newversion" creates a new draft of the same concept with a copy of
    #     the files; once its files change, publishing it gives a new DOI under
    #     the same concept DOI.
    # Everything is derived from the stored depositions, so delete_deposition
    # and reset need no extra bookkeeping.
    # ------------------------------------------------------------------

    def _get_or_raise(self, deposition_id: int) -> dict:
        deposition = self._depositions.get(deposition_id)
        if deposition is None:
            raise DepositionNotFoundError(f"Deposition {deposition_id} not found.")
        return deposition

    def _concept_versions(self, conceptrecid: str) -> list[dict]:
        return [
            self._depositions[dep_id]
            for dep_id in sorted(self._depositions)
            if self._depositions[dep_id]["conceptrecid"] == conceptrecid
        ]

    def _latest_published_version(self, conceptrecid: str, excluding: int | None = None) -> dict | None:
        published = [
            version
            for version in self._concept_versions(conceptrecid)
            if version["submitted"] and version["id"] != excluding
        ]
        return published[-1] if published else None

    @staticmethod
    def _files_signature(deposition: dict) -> frozenset[tuple[str, str]]:
        return frozenset((entry["filename"], entry["checksum"]) for entry in deposition["files"])

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def publish_deposition(self, deposition_id: int) -> dict:
        """Publish a draft (new DOI) or re-publish an edited deposition (same DOI)."""
        with self._lock:
            deposition = self._get_or_raise(deposition_id)

            if deposition["state"] == STATE_PUBLISHED:
                raise InvalidDepositionStateError(
                    f"Deposition {deposition_id} is already published. "
                    "Use the edit action to change its metadata or newversion to change its files."
                )

            if deposition["state"] == STATE_DRAFT:
                if not deposition["files"]:
                    raise InvalidDepositionStateError("Minimum one file must be provided before publishing.")

                previous = self._latest_published_version(deposition["conceptrecid"], excluding=deposition_id)
                if previous is not None and self._files_signature(previous) == self._files_signature(deposition):
                    raise InvalidDepositionStateError(
                        "The files of a new version must differ from the previous version "
                        f"(deposition {previous['id']}). Edit that version to change only its metadata."
                    )

                doi = build_doi(deposition_id)
                deposition["doi"] = doi
                deposition["doi_url"] = f"https://doi.org/{doi}"
                deposition["record_id"] = deposition_id
                deposition["conceptdoi"] = build_concept_doi(deposition["conceptrecid"])
                deposition["submitted"] = True
                deposition["links"].pop("latest_draft", None)
                deposition["links"]["edit"] = f"{deposition['links']['self']}/actions/edit"
                deposition["links"]["newversion"] = f"{deposition['links']['self']}/actions/newversion"
                deposition["links"]["doi"] = deposition["doi_url"]

            # From STATE_EDITING only the metadata may have changed: the DOI stays.
            deposition["state"] = STATE_PUBLISHED
            deposition["modified"] = self._now()
            return copy.deepcopy(deposition)

    def edit_deposition(self, deposition_id: int) -> dict:
        """Reopen a published deposition so that its metadata can be updated."""
        with self._lock:
            deposition = self._get_or_raise(deposition_id)
            if deposition["state"] != STATE_PUBLISHED:
                raise InvalidDepositionStateError(
                    f"Only published depositions can be edited; deposition {deposition_id} "
                    f"is '{deposition['state']}'."
                )
            deposition["state"] = STATE_EDITING
            deposition["modified"] = self._now()
            return copy.deepcopy(deposition)

    def update_metadata(self, deposition_id: int, payload: dict | None) -> dict:
        """Replace the metadata of a draft or of a deposition opened with edit."""
        if not isinstance(payload, dict) or not isinstance(payload.get("metadata"), dict):
            raise InvalidDepositionDataError("Payload must be a JSON object with a 'metadata' object.")

        with self._lock:
            deposition = self._get_or_raise(deposition_id)
            if deposition["state"] == STATE_PUBLISHED:
                raise InvalidDepositionStateError(
                    f"Deposition {deposition_id} is published. Call the edit action before updating its metadata."
                )
            deposition["metadata"] = copy.deepcopy(payload["metadata"])
            deposition["title"] = payload["metadata"].get("title", "")
            deposition["modified"] = self._now()
            return copy.deepcopy(deposition)

    def new_version(self, deposition_id: int) -> dict:
        """Create a draft for the next version of a published deposition.

        Like Zenodo, it answers with the published deposition, whose
        ``links.latest_draft`` points to the new draft. The draft starts with a
        copy of the files so that only the ones that change have to be touched.
        """
        with self._lock:
            deposition = self._get_or_raise(deposition_id)
            if not deposition["submitted"]:
                raise InvalidDepositionStateError(
                    f"Deposition {deposition_id} has not been published yet: publish it before creating a new version."
                )

            conceptrecid = deposition["conceptrecid"]
            pending = [v for v in self._concept_versions(conceptrecid) if v["state"] == STATE_DRAFT]
            if pending:
                raise InvalidDepositionStateError(
                    f"There is already an unpublished new version (deposition {pending[0]['id']}). "
                    "Publish or delete it first."
                )

            draft_id = self._next_id
            self._next_id += 1
            root = deposition["links"]["self"].rsplit("/", 1)[0]
            now = self._now()
            draft = {
                "id": draft_id,
                "conceptrecid": conceptrecid,
                "created": now,
                "modified": now,
                "metadata": copy.deepcopy(deposition["metadata"]),
                "title": deposition["title"],
                "state": STATE_DRAFT,
                "submitted": False,
                "files": [],
                "doi": None,
                "links": self._build_links(draft_id, root),
            }
            for entry in deposition["files"]:
                file_id = str(uuid.uuid4())
                draft["files"].append(
                    {**copy.deepcopy(entry), "id": file_id, "links": {"self": f"{draft['links']['files']}/{file_id}"}}
                )
            self._depositions[draft_id] = draft

            response = copy.deepcopy(deposition)
            response["links"]["latest_draft"] = draft["links"]["self"]
            return response

    def delete_file(self, deposition_id: int, file_id: str) -> None:
        """Remove a file from a draft (for instance, a new version before publishing it)."""
        with self._lock:
            deposition = self._get_or_raise(deposition_id)
            if deposition["submitted"]:
                raise InvalidDepositionStateError(
                    f"Deposition {deposition_id} is published and its files are locked. "
                    "Create a new version to change them."
                )
            remaining = [entry for entry in deposition["files"] if entry["id"] != file_id]
            if len(remaining) == len(deposition["files"]):
                raise DepositionFileNotFoundError(f"File {file_id} not found in deposition {deposition_id}.")
            deposition["files"] = remaining
            deposition["modified"] = self._now()
