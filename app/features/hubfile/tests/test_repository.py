"""Repository-level tests for hubfile — hubfile repositories against the DB."""

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import DataSet, DSMetaData, PublicationType
from app.features.esports.models import EsportsDataset
from app.features.featuremodel.models import FeatureModel
from app.features.hubfile.models import Hubfile
from app.features.hubfile.repositories import (
    HubfileDownloadRecordRepository,
    HubfileRepository,
    HubfileViewRecordRepository,
)
from app.features.hubfile.services import HubfileService

pytestmark = pytest.mark.repository


def _make_hubfile(email="owner@example.com", name="model.uvl", size=1024):
    """Build the User -> DataSet -> FeatureModel -> Hubfile chain the repositories join over."""
    user = User(email=email, password="ownerpass")
    db.session.add(user)
    db.session.flush()

    meta = DSMetaData(
        title="Sample dataset",
        description="A dataset used by the hubfile tests",
        publication_type=PublicationType.OTHER,
    )
    db.session.add(meta)
    db.session.flush()

    dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
    db.session.add(dataset)
    db.session.flush()

    feature_model = FeatureModel(data_set_id=dataset.id)
    db.session.add(feature_model)
    db.session.flush()

    hubfile = Hubfile(name=name, checksum="checksum-1", size=size, feature_model_id=feature_model.id)
    db.session.add(hubfile)
    db.session.commit()

    return user, dataset, hubfile


def test_get_owner_user_by_hubfile_walks_the_join_chain(test_app, clean_database):
    with test_app.app_context():
        user, _, hubfile = _make_hubfile(email="alice@example.com")

        owner = HubfileRepository().get_owner_user_by_hubfile(hubfile)

        assert owner is not None
        assert owner.id == user.id
        assert owner.email == "alice@example.com"


def test_get_dataset_by_hubfile_returns_the_owning_dataset(test_app, clean_database):
    with test_app.app_context():
        _, dataset, hubfile = _make_hubfile(email="bob@example.com")

        found = HubfileRepository().get_dataset_by_hubfile(hubfile)

        assert found is not None
        assert found.id == dataset.id


def test_get_owner_user_picks_the_right_owner_among_several(test_app, clean_database):
    with test_app.app_context():
        _, _, first = _make_hubfile(email="first@example.com", name="first.uvl")
        second_user, _, second = _make_hubfile(email="second@example.com", name="second.uvl")

        owner = HubfileRepository().get_owner_user_by_hubfile(second)

        assert owner.id == second_user.id
        assert owner.id != HubfileRepository().get_owner_user_by_hubfile(first).id


def test_total_hubfile_views_is_zero_on_an_empty_database(test_app, clean_database):
    with test_app.app_context():
        assert HubfileViewRecordRepository().total_hubfile_views() == 0


def test_total_hubfile_views_counts_stored_records(test_app, clean_database):
    with test_app.app_context():
        user, _, hubfile = _make_hubfile()
        repo = HubfileViewRecordRepository()
        records = [
            repo.create(user_id=user.id, file_id=hubfile.id, view_cookie=cookie) for cookie in ("c1", "c2", "c3")
        ]

        assert repo.total_hubfile_views() == 3

        # Deleting a record with a non-maximal id lowers the total: it is a real row count, not MAX(id).
        assert repo.delete(records[0].id) is True
        assert repo.total_hubfile_views() == 2


def test_view_record_lookup_matches_on_user_file_and_cookie(test_app, clean_database):
    with test_app.app_context():
        user, _, hubfile = _make_hubfile()
        repo = HubfileViewRecordRepository()
        created = repo.create(user_id=user.id, file_id=hubfile.id, view_cookie="cookie-a")

        assert repo.find_by_user_file_cookie(user.id, hubfile.id, "cookie-a").id == created.id
        assert repo.find_by_user_file_cookie(user.id, hubfile.id, "other-cookie") is None
        assert repo.find_by_user_file_cookie(None, hubfile.id, "cookie-a") is None


def test_download_record_lookup_distinguishes_anonymous_records(test_app, clean_database):
    with test_app.app_context():
        user, _, hubfile = _make_hubfile()
        repo = HubfileDownloadRecordRepository()
        owned = repo.create(user_id=user.id, file_id=hubfile.id, download_cookie="shared-cookie")
        anonymous = repo.create(user_id=None, file_id=hubfile.id, download_cookie="shared-cookie")

        found = repo.find_by_user_file_cookie(None, hubfile.id, "shared-cookie")

        assert found is not None
        assert found.id == anonymous.id
        assert found.user_id is None
        assert repo.total_hubfile_downloads() == 2

        # Deleting a record with a non-maximal id lowers the total: it is a real row count, not MAX(id).
        assert repo.delete(owned.id) is True
        assert repo.total_hubfile_downloads() == 1


def test_hubfile_linked_directly_to_esports_dataset_resolves_owner_dataset_and_path(
    test_app, clean_database, tmp_path, monkeypatch
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user = User(email="csv-owner@example.com", password="ownerpass")
        db.session.add(user)
        db.session.flush()

        meta = DSMetaData(
            title="Valorant CSV",
            description="CSV dataset",
            publication_type=PublicationType.OTHER,
        )
        db.session.add(meta)
        db.session.flush()

        dataset = EsportsDataset(user_id=user.id, ds_meta_data_id=meta.id)
        db.session.add(dataset)
        db.session.flush()

        hubfile = Hubfile(
            name="valorant.csv",
            checksum="checksum-csv",
            size=256,
            dataset_id=dataset.id,
            feature_model_id=None,
        )
        db.session.add(hubfile)
        db.session.commit()

        assert HubfileRepository().get_dataset_by_hubfile(hubfile).id == dataset.id
        assert HubfileRepository().get_owner_user_by_hubfile(hubfile).id == user.id
        expected_path = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}" / "valorant.csv"
        assert HubfileService().get_path_by_hubfile(hubfile) == str(expected_path)


def test_hubfile_requires_single_owner(test_app, clean_database):
    with test_app.app_context():
        orphan = Hubfile(name="orphan.csv", checksum="abc", size=10)
        db.session.add(orphan)
        with pytest.raises(ValueError, match="either a feature_model or a dataset"):
            db.session.commit()
        db.session.rollback()

        ambiguous = Hubfile(name="both.csv", checksum="abc", size=10, feature_model_id=1, dataset_id=1)
        db.session.add(ambiguous)
        with pytest.raises(ValueError, match="either a feature_model or a dataset"):
            db.session.commit()
        db.session.rollback()
