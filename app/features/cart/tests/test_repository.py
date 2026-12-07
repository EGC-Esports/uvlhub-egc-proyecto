import pytest

from app.features.auth.repositories import UserRepository
from app.features.cart.models import CarroCompra
from app.features.cart.repositories import ShoppingCartRepository
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import DataSetRepository, DSMetaDataRepository

pytestmark = pytest.mark.repository


def _create_user_and_dataset():
    user = UserRepository().create(email="cart-repository@example.com", password="secret")
    metadata = DSMetaDataRepository().create(
        title="Repository dataset",
        description="Dataset for cart repository tests",
        publication_type=PublicationType.NONE,
    )
    dataset = DataSetRepository().create(user_id=user.id, ds_meta_data_id=metadata.id)
    return user, dataset


def test_add_dataset_creates_one_cart_entry_and_is_idempotent(test_app, clean_database):
    with test_app.app_context():
        user, dataset = _create_user_and_dataset()
        repository = ShoppingCartRepository()

        first_entry = repository.add_dataset(user.id, dataset.id)
        duplicate_entry = repository.add_dataset(user.id, dataset.id)

        assert first_entry.id == duplicate_entry.id
        assert CarroCompra.query.filter_by(user_id=user.id, dataset_id=dataset.id).count() == 1


def test_remove_dataset_deletes_only_the_requested_users_entry(test_app, clean_database):
    with test_app.app_context():
        user, dataset = _create_user_and_dataset()
        other_user = UserRepository().create(email="other-cart@example.com", password="secret")
        repository = ShoppingCartRepository()
        repository.add_dataset(user.id, dataset.id)
        repository.add_dataset(other_user.id, dataset.id)

        deleted_count = repository.remove_dataset(user.id, dataset.id)

        assert deleted_count == 1
        assert CarroCompra.query.filter_by(user_id=user.id, dataset_id=dataset.id).count() == 0
        assert CarroCompra.query.filter_by(user_id=other_user.id, dataset_id=dataset.id).count() == 1


def test_add_datasets_skips_existing_entries(test_app, clean_database):
    with test_app.app_context():
        user, dataset = _create_user_and_dataset()
        repository = ShoppingCartRepository()
        repository.add_dataset(user.id, dataset.id)

        added = repository.add_datasets(user.id, {dataset.id})

        assert added == []
        assert CarroCompra.query.filter_by(user_id=user.id, dataset_id=dataset.id).count() == 1


def test_get_dataset_ids_returns_only_the_users_entries_in_insertion_order(test_app, clean_database):
    with test_app.app_context():
        user, first_dataset = _create_user_and_dataset()
        second_dataset = DataSetRepository().create(
            user_id=user.id,
            ds_meta_data_id=DSMetaDataRepository()
            .create(title="Second dataset", description="Another one", publication_type=PublicationType.NONE)
            .id,
        )
        other_user = UserRepository().create(email="other-reader@example.com", password="secret")
        repository = ShoppingCartRepository()
        repository.add_dataset(user.id, second_dataset.id)
        repository.add_dataset(user.id, first_dataset.id)
        repository.add_dataset(other_user.id, first_dataset.id)

        assert repository.get_dataset_ids(user.id) == [second_dataset.id, first_dataset.id]
        assert repository.get_dataset_ids(other_user.id) == [first_dataset.id]
