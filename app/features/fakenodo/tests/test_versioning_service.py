"""Service-level tests for publication, DOI and versioning in fakenodo (WI-2.3, #16).

The rule under test, as in Zenodo: changing only the metadata keeps the DOI;
changing or adding files and publishing gives a new version with a new DOI,
and every version shares the same concept DOI.
"""

import pytest

from app.features.fakenodo.services import (
    DOI_PREFIX,
    STATE_DRAFT,
    STATE_EDITING,
    STATE_PUBLISHED,
    DepositionFileNotFoundError,
    DepositionNotFoundError,
    FakenodoService,
    InvalidDepositionDataError,
    InvalidDepositionStateError,
    build_concept_doi,
    build_doi,
)

pytestmark = pytest.mark.service

BASE_URL = "http://localhost:5000/fakenodo/api/deposit/depositions"


def _published(service, title="Valorant Champions", files=(("matches.csv", b"row_id;map\n1;Lotus\n"),)):
    deposition = service.create_deposition({"metadata": {"title": title}}, base_url=BASE_URL)
    for filename, content in files:
        service.upload_file(deposition["id"], filename=filename, content=content)
    return service.publish_deposition(deposition["id"])


def _draft_id(new_version_response):
    return int(new_version_response["links"]["latest_draft"].rsplit("/", 1)[1])


def _draft_of_new_version(service, published):
    return service.get_deposition(_draft_id(service.new_version(published["id"])))


# --------------------------------------------------------------------------
# DOI format
# --------------------------------------------------------------------------


@pytest.mark.unit
def test_doi_uses_the_datacite_test_prefix():
    assert DOI_PREFIX == "10.5072"
    assert build_doi(7) == "10.5072/fakenodo.7"


@pytest.mark.unit
def test_concept_doi_never_equals_the_doi_of_the_first_version():
    assert build_concept_doi("1") == "10.5072/fakenodo.concept.1"
    assert build_concept_doi("1") != build_doi(1)


# --------------------------------------------------------------------------
# Publish
# --------------------------------------------------------------------------


def test_publish_returns_a_doi_and_a_concept_doi():
    service = FakenodoService()

    published = _published(service)

    assert published["doi"] == build_doi(published["id"])
    assert published["doi_url"] == f"https://doi.org/{published['doi']}"
    assert published["conceptdoi"] == build_concept_doi(published["conceptrecid"])
    assert published["record_id"] == published["id"]
    assert published["state"] == STATE_PUBLISHED
    assert published["submitted"] is True
    assert published["links"]["newversion"] == f"{BASE_URL}/{published['id']}/actions/newversion"
    assert published["links"]["edit"] == f"{BASE_URL}/{published['id']}/actions/edit"
    # The stored deposition is the published one, so get_doi in uvlhub finds it.
    assert service.get_deposition(published["id"])["doi"] == published["doi"]


def test_publish_requires_at_least_one_file():
    service = FakenodoService()
    deposition = service.create_deposition({"metadata": {"title": "Empty"}})

    with pytest.raises(InvalidDepositionStateError, match="Minimum one file"):
        service.publish_deposition(deposition["id"])
    assert service.get_deposition(deposition["id"])["doi"] is None


def test_publishing_twice_without_edit_is_rejected():
    service = FakenodoService()
    published = _published(service)

    with pytest.raises(InvalidDepositionStateError, match="already published"):
        service.publish_deposition(published["id"])


def test_publish_raises_for_unknown_deposition():
    with pytest.raises(DepositionNotFoundError):
        FakenodoService().publish_deposition(99)


def test_files_of_a_published_deposition_are_locked():
    service = FakenodoService()
    published = _published(service)
    file_id = published["files"][0]["id"]

    with pytest.raises(InvalidDepositionStateError, match="locked"):
        service.upload_file(published["id"], filename="extra.csv", content=b"a;b\n")
    with pytest.raises(InvalidDepositionStateError, match="locked"):
        service.delete_file(published["id"], file_id)

    service.edit_deposition(published["id"])
    with pytest.raises(InvalidDepositionStateError, match="locked"):
        service.upload_file(published["id"], filename="extra.csv", content=b"a;b\n")


# --------------------------------------------------------------------------
# Metadata only -> same DOI
# --------------------------------------------------------------------------


def test_editing_only_metadata_keeps_the_doi():
    service = FakenodoService()
    published = _published(service, title="Original title")

    edited = service.edit_deposition(published["id"])
    assert edited["state"] == STATE_EDITING
    service.update_metadata(published["id"], {"metadata": {"title": "New title", "description": "Fixed typo"}})
    republished = service.publish_deposition(published["id"])

    assert republished["doi"] == published["doi"]
    assert republished["conceptdoi"] == published["conceptdoi"]
    assert republished["id"] == published["id"]
    assert republished["title"] == "New title"
    assert republished["metadata"]["description"] == "Fixed typo"
    assert republished["state"] == STATE_PUBLISHED
    assert len(service.get_all_depositions()) == 1


def test_metadata_of_a_published_deposition_needs_the_edit_action():
    service = FakenodoService()
    published = _published(service)

    with pytest.raises(InvalidDepositionStateError, match="edit action"):
        service.update_metadata(published["id"], {"metadata": {"title": "Sneaky"}})
    assert service.get_deposition(published["id"])["title"] == "Valorant Champions"


def test_only_published_depositions_can_be_edited():
    service = FakenodoService()
    draft = service.create_deposition({"metadata": {"title": "Draft"}})

    with pytest.raises(InvalidDepositionStateError, match="Only published"):
        service.edit_deposition(draft["id"])


def test_metadata_of_a_draft_can_be_updated_before_publishing():
    service = FakenodoService()
    draft = service.create_deposition({"metadata": {"title": "Draft"}})

    updated = service.update_metadata(draft["id"], {"metadata": {"title": "Better draft"}})

    assert updated["title"] == "Better draft"
    assert updated["state"] == STATE_DRAFT
    assert updated["doi"] is None


@pytest.mark.parametrize("bad_payload", [None, [], "x", {}, {"metadata": "not-a-dict"}])
def test_update_metadata_rejects_invalid_payload(bad_payload):
    service = FakenodoService()
    draft = service.create_deposition({"metadata": {"title": "Draft"}})

    with pytest.raises(InvalidDepositionDataError):
        service.update_metadata(draft["id"], bad_payload)


# --------------------------------------------------------------------------
# Files -> new version, new DOI, same concept DOI
# --------------------------------------------------------------------------


def test_new_version_creates_a_draft_with_a_copy_of_the_files():
    service = FakenodoService()
    published = _published(service, files=(("matches.csv", b"a"), ("model.uvl", b"b")))

    response = service.new_version(published["id"])
    draft = service.get_deposition(_draft_id(response))

    assert response["id"] == published["id"]
    assert response["links"]["latest_draft"] == f"{BASE_URL}/{draft['id']}"
    assert draft["id"] != published["id"]
    assert draft["conceptrecid"] == published["conceptrecid"]
    assert draft["state"] == STATE_DRAFT
    assert draft["doi"] is None
    assert draft["metadata"] == published["metadata"]
    assert [f["filename"] for f in draft["files"]] == ["matches.csv", "model.uvl"]
    assert [f["checksum"] for f in draft["files"]] == [f["checksum"] for f in published["files"]]
    assert {f["id"] for f in draft["files"]}.isdisjoint({f["id"] for f in published["files"]})
    # The published version is not touched.
    assert service.get_deposition(published["id"])["doi"] == published["doi"]


def test_adding_a_file_and_publishing_gives_a_new_doi_under_the_same_concept_doi():
    service = FakenodoService()
    v1 = _published(service)
    draft = _draft_of_new_version(service, v1)

    service.upload_file(draft["id"], filename="more-matches.csv", content=b"row_id;map\n2;Haven\n")
    v2 = service.publish_deposition(draft["id"])

    assert v2["doi"] != v1["doi"]
    assert v2["doi"] == build_doi(v2["id"])
    assert v2["conceptdoi"] == v1["conceptdoi"]
    assert v2["conceptrecid"] == v1["conceptrecid"]
    assert "latest_draft" not in v2["links"]


def test_changing_a_file_and_publishing_gives_a_new_doi_under_the_same_concept_doi():
    service = FakenodoService()
    v1 = _published(service)
    draft = _draft_of_new_version(service, v1)

    service.delete_file(draft["id"], draft["files"][0]["id"])
    service.upload_file(draft["id"], filename="matches.csv", content=b"row_id;map\n1;Bind\n")
    v2 = service.publish_deposition(draft["id"])

    assert v2["doi"] != v1["doi"]
    assert v2["conceptdoi"] == v1["conceptdoi"]


def test_a_new_version_with_the_same_files_cannot_be_published():
    service = FakenodoService()
    v1 = _published(service)
    draft = _draft_of_new_version(service, v1)

    with pytest.raises(InvalidDepositionStateError, match="must differ"):
        service.publish_deposition(draft["id"])
    assert service.get_deposition(draft["id"])["doi"] is None


def test_three_versions_share_the_concept_doi_and_have_different_dois():
    service = FakenodoService()
    v1 = _published(service)
    draft2 = _draft_of_new_version(service, v1)
    service.upload_file(draft2["id"], filename="v2.csv", content=b"2")
    v2 = service.publish_deposition(draft2["id"])
    draft3 = _draft_of_new_version(service, v2)
    service.upload_file(draft3["id"], filename="v3.csv", content=b"3")
    v3 = service.publish_deposition(draft3["id"])

    assert len({v1["doi"], v2["doi"], v3["doi"]}) == 3
    assert v1["conceptdoi"] == v2["conceptdoi"] == v3["conceptdoi"]


def test_new_version_requires_a_published_deposition():
    service = FakenodoService()
    draft = service.create_deposition({"metadata": {"title": "Draft"}})

    with pytest.raises(InvalidDepositionStateError, match="not been published"):
        service.new_version(draft["id"])


def test_only_one_pending_new_version_per_concept():
    service = FakenodoService()
    v1 = _published(service)
    draft = _draft_of_new_version(service, v1)

    with pytest.raises(InvalidDepositionStateError, match="already an unpublished new version"):
        service.new_version(v1["id"])

    # Deleting the pending draft (existing DELETE endpoint) allows a new one.
    service.delete_deposition(draft["id"])
    assert service.new_version(v1["id"])["links"]["latest_draft"]


def test_delete_file_raises_for_unknown_file():
    service = FakenodoService()
    draft = service.create_deposition({"metadata": {"title": "Draft"}})

    with pytest.raises(DepositionFileNotFoundError):
        service.delete_file(draft["id"], "no-such-file")


def test_reset_also_forgets_published_versions():
    service = FakenodoService()
    _published(service)

    service.reset()

    assert service.get_all_depositions() == []
    assert _published(service)["doi"] == build_doi(1)
