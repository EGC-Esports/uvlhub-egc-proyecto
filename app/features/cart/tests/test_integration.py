import pytest

from app import db
from app.features.auth.models import User
from app.features.cart.models import CarroCompra
from app.features.cart.services import ANONYMOUS_CART_SESSION_KEY
from app.features.dataset.models import DSMetaData, PublicationType, UVLDataset

pytestmark = pytest.mark.integration


def _create_user_and_dataset(email="cart-owner@example.com"):
    user = User(email=email, password="ownerpass")
    metadata = DSMetaData(
        title="Cart dataset",
        description="A dataset for cart tests",
        publication_type=PublicationType.NONE,
    )
    dataset = UVLDataset(user=user, ds_meta_data=metadata)
    db.session.add(dataset)
    db.session.commit()
    return user, dataset


def test_anonymous_cart_add_and_remove_are_session_scoped(test_client):
    with test_client.application.app_context():
        _, dataset = _create_user_and_dataset()
        dataset_id = dataset.id

    assert test_client.post(f"/cart/{dataset_id}").status_code == 200
    assert test_client.post(f"/cart/{dataset_id}").status_code == 200
    with test_client.session_transaction() as browser_session:
        assert browser_session[ANONYMOUS_CART_SESSION_KEY] == [dataset_id]

    assert test_client.delete(f"/cart/{dataset_id}").status_code == 200
    with test_client.session_transaction() as browser_session:
        assert browser_session[ANONYMOUS_CART_SESSION_KEY] == []
    with test_client.application.app_context():
        assert CarroCompra.query.count() == 0


def test_login_merges_anonymous_cart_and_avoids_duplicate_rows(test_client):
    with test_client.application.app_context():
        user, first_dataset = _create_user_and_dataset()
        second_dataset = UVLDataset(
            user=user,
            ds_meta_data=DSMetaData(
                title="Second cart dataset",
                description="Another dataset",
                publication_type=PublicationType.NONE,
            ),
        )
        already_saved_dataset = UVLDataset(
            user=user,
            ds_meta_data=DSMetaData(
                title="Already saved dataset",
                description="Already in the authenticated cart",
                publication_type=PublicationType.NONE,
            ),
        )
        db.session.add_all([second_dataset, already_saved_dataset])
        db.session.add(CarroCompra(user_id=user.id, dataset_id=first_dataset.id))
        db.session.add(CarroCompra(user_id=user.id, dataset_id=already_saved_dataset.id))
        db.session.commit()
        user_id, first_id, second_id, saved_id = (
            user.id,
            first_dataset.id,
            second_dataset.id,
            already_saved_dataset.id,
        )

    assert test_client.post(f"/cart/{first_id}").status_code == 200
    assert test_client.post(f"/cart/{second_id}").status_code == 200
    login = test_client.post(
        "/login",
        data={"email": "cart-owner@example.com", "password": "ownerpass"},
        follow_redirects=False,
    )

    assert login.status_code in (302, 303)
    with test_client.application.app_context():
        rows = CarroCompra.query.filter_by(user_id=user_id).all()
        assert {row.dataset_id for row in rows} == {first_id, second_id, saved_id}
        assert len(rows) == 3
        user = db.session.get(User, user_id)
        assert user is not None
        assert {dataset.id for dataset in user.cart_datasets} == {first_id, second_id, saved_id}
    with test_client.session_transaction() as browser_session:
        assert ANONYMOUS_CART_SESSION_KEY not in browser_session


def test_authenticated_cart_is_persistent_and_can_be_removed(test_client):
    with test_client.application.app_context():
        user, dataset = _create_user_and_dataset()
        user_id, dataset_id = user.id, dataset.id

    login = test_client.post(
        "/login",
        data={"email": "cart-owner@example.com", "password": "ownerpass"},
        follow_redirects=False,
    )
    assert login.status_code in (302, 303)
    assert test_client.post(f"/cart/{dataset_id}").status_code == 200

    with test_client.application.app_context():
        assert CarroCompra.query.filter_by(user_id=user_id, dataset_id=dataset_id).count() == 1

    test_client.get("/logout")
    login = test_client.post(
        "/login",
        data={"email": "cart-owner@example.com", "password": "ownerpass"},
        follow_redirects=False,
    )
    assert login.status_code in (302, 303)
    assert test_client.delete(f"/cart/{dataset_id}").status_code == 200
    with test_client.application.app_context():
        assert CarroCompra.query.filter_by(user_id=user_id, dataset_id=dataset_id).count() == 0


def test_adding_unknown_dataset_returns_not_found(test_client):
    assert test_client.post("/cart/999999").status_code == 404
