import re
from io import BytesIO
from zipfile import ZipFile

import pytest

from app import db
from app.features.auth.models import User
from app.features.cart.models import CarroCompra
from app.features.cart.services import ANONYMOUS_CART_SESSION_KEY
from app.features.dataset.models import DSDownloadRecord, DSMetaData, PublicationType, UVLDataset
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.hubfile.models import Hubfile, HubfileDownloadRecord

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


# --------------------------------------------------------------------------
# Interface (WI-6.2, #27): cart page, counter and buttons
# --------------------------------------------------------------------------


def _create_published_dataset(user, title, doi):
    dataset = UVLDataset(
        user=user,
        ds_meta_data=DSMetaData(
            title=title,
            description=f"Description of {title}",
            publication_type=PublicationType.NONE,
            dataset_doi=doi,
        ),
    )
    db.session.add(dataset)
    db.session.commit()
    return dataset


def _cart_counter(body):
    match = re.search(r'id="cart-count"[^>]*>(\d+)</span>', body)
    assert match, "the navigation bar should show the cart counter"
    return int(match.group(1))


def test_add_and_remove_answer_with_the_new_state_and_the_counter(test_client):
    with test_client.application.app_context():
        _, dataset = _create_user_and_dataset()
        dataset_id = dataset.id

    added = test_client.post(f"/cart/{dataset_id}")
    assert added.status_code == 200
    assert added.get_json() == {
        "message": "Dataset added to cart.",
        "dataset_id": dataset_id,
        "in_cart": True,
        "count": 1,
    }

    removed = test_client.delete(f"/cart/{dataset_id}")
    assert removed.status_code == 200
    assert removed.get_json()["in_cart"] is False
    assert removed.get_json()["count"] == 0


def test_cart_items_lists_the_ids_in_the_order_they_were_added(test_client):
    with test_client.application.app_context():
        user, first = _create_user_and_dataset()
        second = _create_published_dataset(user, "Second dataset", "10.1234/cart-second")
        first_id, second_id = first.id, second.id

    assert test_client.get("/cart/items").get_json() == {"dataset_ids": [], "count": 0}

    test_client.post(f"/cart/{second_id}")
    test_client.post(f"/cart/{first_id}")

    assert test_client.get("/cart/items").get_json() == {"dataset_ids": [second_id, first_id], "count": 2}


def test_empty_cart_page_invites_to_explore(test_client):
    response = test_client.get("/cart")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "0 datasets in your cart" in body
    assert "Your cart is empty." in body
    assert 'id="cart-download-button"' not in body
    assert _cart_counter(body) == 0


def test_cart_page_lists_the_datasets_with_a_remove_button(test_client):
    with test_client.application.app_context():
        user, _ = _create_user_and_dataset()
        dataset = _create_published_dataset(user, "Published cart dataset", "10.1234/cart-page")
        feature_model = FeatureModel(
            data_set_id=dataset.id,
            fm_meta_data=FMMetaData(
                uvl_filename="cart-model.uvl",
                title="Cart model",
                description="A model in the cart dataset",
                publication_type=PublicationType.NONE,
            ),
        )
        db.session.add(Hubfile(name="cart-model.uvl", checksum="checksum", size=2048, feature_model=feature_model))
        db.session.commit()
        dataset_id = dataset.id

    test_client.post(f"/cart/{dataset_id}")
    body = test_client.get("/cart").get_data(as_text=True)

    assert "1 dataset in your cart" in body
    assert "Published cart dataset" in body
    assert 'href="/doi/10.1234/cart-page/"' in body
    assert f'data-cart-item="{dataset_id}"' in body
    assert "Remove from cart" in body
    assert 'href="/cart/download"' in body
    assert 'id="cart-download-button"' in body
    assert "Download models (2.0 KB)" in body
    assert _cart_counter(body) == 1


def test_counter_shows_the_persistent_cart_after_logging_in_again(test_client):
    with test_client.application.app_context():
        user, dataset = _create_user_and_dataset()
        db.session.add(CarroCompra(user_id=user.id, dataset_id=dataset.id))
        db.session.commit()

    assert _cart_counter(test_client.get("/cart").get_data(as_text=True)) == 0

    login = test_client.post(
        "/login",
        data={"email": "cart-owner@example.com", "password": "ownerpass"},
        follow_redirects=False,
    )
    assert login.status_code in (302, 303)

    assert _cart_counter(test_client.get("/cart").get_data(as_text=True)) == 1


def test_dataset_page_button_reflects_whether_the_dataset_is_in_the_cart(test_client):
    with test_client.application.app_context():
        user, _ = _create_user_and_dataset()
        dataset_id = _create_published_dataset(user, "Viewed dataset", "10.1234/cart-view").id

    before = test_client.get("/doi/10.1234/cart-view/").get_data(as_text=True)
    assert 'id="dataset-cart-button"' in before
    assert 'data-in-cart="false"' in before
    assert "Add to cart" in before

    test_client.post(f"/cart/{dataset_id}")

    after = test_client.get("/doi/10.1234/cart-view/").get_data(as_text=True)
    assert 'data-in-cart="true"' in after
    assert "Remove from cart" in after
    assert _cart_counter(after) == 1


def test_cart_link_is_in_the_navigation(test_client):
    body = test_client.get("/cart").get_data(as_text=True)

    assert 'id="cart-link"' in body
    assert 'href="/cart"' in body


def test_cart_download_returns_all_dataset_folders_and_records_file_downloads(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_client.application.app_context():
        user, first_dataset = _create_user_and_dataset()
        second_dataset = _create_published_dataset(user, "Second download dataset", "10.1234/cart-download-2")
        datasets = [first_dataset, second_dataset]
        hubfiles = []
        for index, dataset in enumerate(datasets):
            feature_model = FeatureModel(
                data_set_id=dataset.id,
                fm_meta_data=FMMetaData(
                    uvl_filename=f"model-{index}.uvl",
                    title=f"Model {index}",
                    description="A model in the cart",
                    publication_type=PublicationType.NONE,
                ),
            )
            hubfile = Hubfile(
                name=f"model-{index}.uvl",
                checksum=f"checksum-{index}",
                size=18,
                feature_model=feature_model,
            )
            db.session.add(hubfile)
            hubfiles.append(hubfile)
        db.session.commit()
        dataset_ids = [dataset.id for dataset in datasets]
        hubfile_ids = [hubfile.id for hubfile in hubfiles]

        for dataset, hubfile in zip(datasets, hubfiles):
            upload_dir = tmp_path / "uploads" / f"user_{user.id}" / f"dataset_{dataset.id}"
            upload_dir.mkdir(parents=True)
            (upload_dir / hubfile.name).write_text(hubfile.name, encoding="utf-8")

    for dataset_id in dataset_ids:
        assert test_client.post(f"/cart/{dataset_id}").status_code == 200

    response = test_client.get("/cart/download")
    assert response.status_code == 200
    assert "filename=datasets.zip" in response.headers["Content-Disposition"]
    assert "file_download_cookie=" in response.headers.get("Set-Cookie", "")
    with ZipFile(BytesIO(response.data)) as archive:
        expected_paths = {f"dataset_{dataset_id}/model-{index}.uvl" for index, dataset_id in enumerate(dataset_ids)}
        assert set(archive.namelist()) == expected_paths
        for index, dataset_id in enumerate(dataset_ids):
            assert archive.read(f"dataset_{dataset_id}/model-{index}.uvl") == f"model-{index}.uvl".encode()

    test_client.get("/cart/download")
    with test_client.application.app_context():
        dataset_records = DSDownloadRecord.query.filter(DSDownloadRecord.dataset_id.in_(dataset_ids)).all()
        assert len(dataset_records) == len(dataset_ids)
        assert {record.dataset_id for record in dataset_records} == set(dataset_ids)
        assert len({record.download_cookie for record in dataset_records}) == 1

        records = HubfileDownloadRecord.query.filter(HubfileDownloadRecord.file_id.in_(hubfile_ids)).all()
        assert len(records) == len(hubfile_ids)
        assert {record.file_id for record in records} == set(hubfile_ids)
        assert len({record.download_cookie for record in records}) == 1
