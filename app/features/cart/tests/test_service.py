import pytest
from flask import session

from app.features.auth.repositories import UserRepository
from app.features.cart.models import CarroCompra
from app.features.cart.services import ANONYMOUS_CART_SESSION_KEY, ShoppingCartService
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import DataSetRepository, DSMetaDataRepository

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
