"""Service-level tests for fakenodo."""

import hashlib

import pytest

from app.features.fakenodo.services import (
    DepositionNotFoundError,
    FakenodoService,
    InvalidDepositionDataError,
    InvalidFileUploadError,
)

pytestmark = pytest.mark.service


def test_depositions_are_returned_as_a_list():
    service = FakenodoService()
    assert service.get_all_depositions() == []


def test_create_deposition_assigns_incremental_ids_and_zenodo_shape():
    service = FakenodoService()
    payload = {
        "metadata": {
            "title": "Valorant Masters Dataset",
            "upload_type": "dataset",
            "description": "Match stats in CSV",
            "creators": [{"name": "Jane Doe"}],
        }
    }

    first = service.create_deposition(payload, base_url="http://localhost:5000/fakenodo/api/deposit/depositions")
    second = service.create_deposition({"metadata": {"title": "Second"}})

    assert first["id"] == 1
    assert first["conceptrecid"] == "1"
    assert first["title"] == "Valorant Masters Dataset"
    assert first["metadata"] == payload["metadata"]
    assert first["state"] == "unsubmitted"
    assert first["submitted"] is False
    assert first["files"] == []
    assert first["doi"] is None
    assert first["created"]
    assert first["modified"]
    assert first["links"]["self"] == "http://localhost:5000/fakenodo/api/deposit/depositions/1"
    assert first["links"]["files"] == "http://localhost:5000/fakenodo/api/deposit/depositions/1/files"
    assert first["links"]["publish"] == "http://localhost:5000/fakenodo/api/deposit/depositions/1/actions/publish"

    assert second["id"] == 2
    assert second["conceptrecid"] == "2"


def test_create_deposition_accepts_empty_payload():
    service = FakenodoService()

    deposition = service.create_deposition()

    assert deposition["id"] == 1
    assert deposition["conceptrecid"] == "1"
    assert deposition["metadata"] == {}
    assert deposition["title"] == ""


@pytest.mark.parametrize("bad_payload", [["not", "a", "dict"], "invalid", {"metadata": "not-a-dict"}])
def test_create_deposition_rejects_invalid_payload(bad_payload):
    service = FakenodoService()

    with pytest.raises(InvalidDepositionDataError):
        service.create_deposition(bad_payload)


def test_get_deposition_returns_defensive_copy_and_raises_when_missing():
    service = FakenodoService()
    created = service.create_deposition({"metadata": {"title": "Original"}})

    fetched = service.get_deposition(created["id"])
    assert fetched == created

    fetched["metadata"]["title"] = "Mutated"
    assert service.get_deposition(created["id"])["metadata"]["title"] == "Original"

    with pytest.raises(DepositionNotFoundError):
        service.get_deposition(999)


def test_get_all_depositions_returns_all_created_in_order():
    service = FakenodoService()
    first = service.create_deposition({"metadata": {"title": "First"}})
    second = service.create_deposition({"metadata": {"title": "Second"}})

    assert service.get_all_depositions() == [first, second]


def test_delete_deposition_removes_entry_and_raises_when_missing():
    service = FakenodoService()
    created = service.create_deposition({"metadata": {"title": "Disposable"}})

    service.delete_deposition(created["id"])

    assert service.get_all_depositions() == []
    with pytest.raises(DepositionNotFoundError):
        service.get_deposition(created["id"])
    with pytest.raises(DepositionNotFoundError):
        service.delete_deposition(created["id"])


def test_upload_uvl_and_csv_files_stores_metadata_and_checksum():
    service = FakenodoService()
    deposition = service.create_deposition({"metadata": {"title": "With files"}})

    uvl_bytes = b"features\n    Root\n"
    csv_bytes = b"row_id;map;winner\n1;Ascent;Fnatic\n"

    uvl_entry = service.upload_file(deposition["id"], "model.uvl", uvl_bytes)
    csv_entry = service.upload_file(deposition["id"], "../../nested/MATCHES.CSV", csv_bytes)

    assert uvl_entry["id"]
    assert uvl_entry["filename"] == "model.uvl"
    assert uvl_entry["filesize"] == len(uvl_bytes)
    assert uvl_entry["checksum"] == hashlib.md5(uvl_bytes, usedforsecurity=False).hexdigest()

    assert csv_entry["filename"] == "MATCHES.CSV"
    assert csv_entry["filesize"] == len(csv_bytes)
    assert csv_entry["checksum"] == hashlib.md5(csv_bytes, usedforsecurity=False).hexdigest()

    stored = service.get_deposition(deposition["id"])
    assert [entry["filename"] for entry in stored["files"]] == ["model.uvl", "MATCHES.CSV"]


@pytest.mark.parametrize("filename", ["test_file.txt", "data.json", "archive.zip", "README", ".hidden"])
def test_upload_file_rejects_unsupported_extensions(filename):
    service = FakenodoService()
    deposition = service.create_deposition({"metadata": {"title": "Strict extensions"}})

    with pytest.raises(InvalidFileUploadError):
        service.upload_file(deposition["id"], filename, b"content")

    assert service.get_deposition(deposition["id"])["files"] == []


def test_upload_file_rejects_missing_content_empty_filename_and_duplicates():
    service = FakenodoService()
    deposition = service.create_deposition({"metadata": {"title": "Validation"}})

    with pytest.raises(InvalidFileUploadError):
        service.upload_file(deposition["id"], "model.uvl", None)

    with pytest.raises(InvalidFileUploadError):
        service.upload_file(deposition["id"], "   ", b"data")

    service.upload_file(deposition["id"], "matches.csv", b"a;b\n1;2\n")
    with pytest.raises(InvalidFileUploadError):
        service.upload_file(deposition["id"], "matches.csv", b"a;b\n3;4\n")


def test_upload_file_raises_when_deposition_does_not_exist():
    service = FakenodoService()

    with pytest.raises(DepositionNotFoundError):
        service.upload_file(404, "model.uvl", b"features\n")


def test_reset_clears_depositions_and_restarts_ids():
    service = FakenodoService()
    service.create_deposition({"metadata": {"title": "One"}})
    service.create_deposition({"metadata": {"title": "Two"}})

    service.reset()

    assert service.get_all_depositions() == []
    fresh = service.create_deposition({"metadata": {"title": "Fresh"}})
    assert fresh["id"] == 1
