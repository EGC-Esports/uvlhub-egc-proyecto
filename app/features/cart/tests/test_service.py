from io import BytesIO
from zipfile import ZipFile

import pytest
from flask import session

from app import db
from app.features.auth.repositories import UserRepository
from app.features.cart.models import CarroCompra
from app.features.cart.services import ANONYMOUS_CART_SESSION_KEY, ShoppingCartService
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import DataSetRepository, DSMetaDataRepository
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import Hubfile, HubfileDownloadRecord

pytestmark = pytest.mark.service


def _create_user_and_dataset(email="cart-service@example.com"):
    user = UserRepository().create(email=email, password="secret")
    metadata = DSMetaDataRepository().create(
        title="Service dataset",
        description="Dataset for cart service tests",
        publication_type=PublicationType.NONE,
    )
    dataset = DataSetRepository().create(user_id=user.id, ds_meta_data_id=metadata.id)
    return user, dataset


def test_authenticated_service_adds_and_removes_cart_entry(test_app, clean_database):
    with test_app.app_context():
        user, dataset = _create_user_and_dataset()
        service = ShoppingCartService()

        assert service.add_dataset(dataset.id, user) is True
        assert service.add_dataset(dataset.id, user) is True
        assert CarroCompra.query.filter_by(user_id=user.id, dataset_id=dataset.id).count() == 1

        service.remove_dataset(dataset.id, user)

        assert CarroCompra.query.filter_by(user_id=user.id, dataset_id=dataset.id).count() == 0


def test_anonymous_service_adds_and_removes_ids_from_session(test_app, clean_database):
    with test_app.app_context():
        _, dataset = _create_user_and_dataset()
        service = ShoppingCartService()

        with test_app.test_request_context("/"):
            assert service.add_dataset(dataset.id) is True
            assert service.add_dataset(dataset.id) is True
            assert session[ANONYMOUS_CART_SESSION_KEY] == [dataset.id]

            service.remove_dataset(dataset.id)

            assert session[ANONYMOUS_CART_SESSION_KEY] == []
            assert CarroCompra.query.count() == 0


def test_merge_persists_only_new_valid_entries_and_clears_session(test_app, clean_database):
    with test_app.app_context():
        user, existing_dataset = _create_user_and_dataset()
        new_dataset = DataSetRepository().create(
            user_id=user.id,
            ds_meta_data_id=DSMetaDataRepository()
            .create(
                title="Another service dataset",
                description="Another dataset",
                publication_type=PublicationType.NONE,
            )
            .id,
        )
        service = ShoppingCartService()
        service.repository.add_dataset(user.id, existing_dataset.id)

        with test_app.test_request_context("/"):
            session[ANONYMOUS_CART_SESSION_KEY] = [
                existing_dataset.id,
                new_dataset.id,
                999999,
            ]

            service.merge_anonymous_cart(user)

            assert ANONYMOUS_CART_SESSION_KEY not in session
            assert {entry.dataset_id for entry in CarroCompra.query.filter_by(user_id=user.id).all()} == {
                existing_dataset.id,
                new_dataset.id,
            }


def test_get_dataset_ids_and_count_read_the_users_persistent_cart(test_app, clean_database):
    with test_app.app_context():
        user, dataset = _create_user_and_dataset()
        service = ShoppingCartService()

        assert service.get_dataset_ids(user) == []
        assert service.count(user) == 0

        service.add_dataset(dataset.id, user)

        assert service.get_dataset_ids(user) == [dataset.id]
        assert service.count(user) == 1


def test_anonymous_cart_reading_skips_datasets_that_no_longer_exist(test_app, clean_database):
    with test_app.app_context():
        _, dataset = _create_user_and_dataset()
        service = ShoppingCartService()

        with test_app.test_request_context("/"):
            session[ANONYMOUS_CART_SESSION_KEY] = [999999, dataset.id]

            assert service.get_dataset_ids() == [dataset.id]
            assert service.count() == 1


def test_cart_download_builds_archive_and_records_each_hubfile(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        user, dataset = _create_user_and_dataset(email="cart-download-service@example.com")
        metadata = FMMetaData(
            uvl_filename="model.uvl",
            title="Cart model",
            description="A model in the cart dataset",
            publication_type=PublicationType.NONE,
        )
        feature_model = FeatureModel(data_set_id=dataset.id, fm_meta_data=metadata)
        hubfile = Hubfile(name="model.uvl", checksum="checksum", size=18, feature_model=feature_model)
        db.session.add(hubfile)
        db.session.commit()

        upload_dir = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}"
        upload_dir.mkdir(parents=True)
        (upload_dir / "model.uvl").write_text("features\n\tRoot\n", encoding="utf-8")

        with test_app.test_request_context("/cart/download"):
            session[ANONYMOUS_CART_SESSION_KEY] = [dataset.id]
            response = test_app.view_functions["cart.download_cart"]()

        assert response.status_code == 200
        response.direct_passthrough = False
        with ZipFile(BytesIO(response.get_data())) as archive:
            assert archive.namelist() == [f"dataset_{dataset.id}/model.uvl"]
            assert archive.read(f"dataset_{dataset.id}/model.uvl") == b"features\n\tRoot\n"

        records = HubfileDownloadRecord.query.filter_by(file_id=hubfile.id).all()
        assert len(records) == 1
        assert records[0].user_id is None
        assert records[0].download_cookie
