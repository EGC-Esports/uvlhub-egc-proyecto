"""Unit tests for cart service operations without a database."""

from http.cookies import SimpleCookie
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from flask import Flask, session
from sqlalchemy.exc import OperationalError

import app.features.cart as cart_feature
import app.features.cart.routes as cart_routes
import app.features.cart.services as cart_services
from app.features.cart.services import ANONYMOUS_CART_SESSION_KEY, ShoppingCartService

pytestmark = pytest.mark.unit


def _service(monkeypatch, dataset):
    session_db = SimpleNamespace(get=Mock(return_value=dataset))
    monkeypatch.setattr(cart_services.db, "session", session_db)
    service = ShoppingCartService()
    service.repository = Mock()
    return service


def test_add_and_remove_dataset_for_anonymous_user_updates_session(monkeypatch):
    dataset_id = 17
    service = _service(monkeypatch, SimpleNamespace(id=dataset_id))
    app = Flask(__name__)
    app.secret_key = "test-session-key"

    with app.test_request_context("/"):
        assert service.add_dataset(dataset_id) is True
        assert service.add_dataset(dataset_id) is True
        assert session[ANONYMOUS_CART_SESSION_KEY] == [dataset_id]

        service.remove_dataset(dataset_id)

        assert session[ANONYMOUS_CART_SESSION_KEY] == []
        service.repository.add_dataset.assert_not_called()
        service.repository.remove_dataset.assert_not_called()


def test_add_and_remove_dataset_for_authenticated_user_use_repository(monkeypatch):
    dataset_id = 23
    user = SimpleNamespace(id=5)
    service = _service(monkeypatch, SimpleNamespace(id=dataset_id))

    assert service.add_dataset(dataset_id, user) is True
    service.repository.add_dataset.assert_called_once_with(user.id, dataset_id)

    service.remove_dataset(dataset_id, user)
    service.repository.remove_dataset.assert_called_once_with(user.id, dataset_id)


def test_add_unknown_dataset_returns_false_without_repository_write(monkeypatch):
    service = _service(monkeypatch, None)

    assert service.add_dataset(999) is False
    service.repository.add_dataset.assert_not_called()


def test_get_dataset_ids_for_authenticated_user_reads_the_repository(monkeypatch):
    user = SimpleNamespace(id=5)
    service = _service(monkeypatch, None)
    service.repository.get_dataset_ids.return_value = [3, 1]

    assert service.get_dataset_ids(user) == [3, 1]
    assert service.count(user) == 2
    service.repository.get_dataset_ids.assert_called_with(user.id)


def test_get_dataset_ids_for_an_empty_anonymous_cart_does_not_query(monkeypatch):
    service = _service(monkeypatch, None)
    app = Flask(__name__)
    app.secret_key = "test-session-key"

    with app.test_request_context("/"):
        assert service.get_dataset_ids() == []
        assert service.count() == 0
    service.repository.get_dataset_ids.assert_not_called()


def test_template_context_is_left_undefined_when_the_cart_cannot_be_read(monkeypatch):
    def broken_read(self, user=None):
        raise OperationalError("SELECT", {}, Exception("database down"))

    monkeypatch.setattr(ShoppingCartService, "get_dataset_ids", broken_read)
    monkeypatch.setattr(cart_feature, "current_user", SimpleNamespace(is_authenticated=False))

    assert cart_feature.cart_template_context() == {}


def test_template_context_gives_the_counter_and_the_ids(monkeypatch):
    monkeypatch.setattr(ShoppingCartService, "get_dataset_ids", lambda self, user=None: [4, 2])
    monkeypatch.setattr(cart_feature, "current_user", SimpleNamespace(is_authenticated=False))

    assert cart_feature.cart_template_context() == {"cart_count": 2, "cart_dataset_ids": [4, 2]}


def test_download_cart_combines_dataset_archives_and_records_files(monkeypatch, tmp_path):
    dataset_id = 12
    hubfile = SimpleNamespace(id=34)
    dataset = SimpleNamespace(id=dataset_id, files=lambda: [hubfile])
    archive_dir = tmp_path / "source"
    archive_dir.mkdir()
    dataset_archive_path = archive_dir / f"dataset_{dataset_id}.zip"
    with ZipFile(dataset_archive_path, "w") as archive:
        archive.writestr(f"dataset_{dataset_id}/model.uvl", "features\n\tRoot\n")

    anonymous_user = SimpleNamespace(is_authenticated=False)
    cart_mock = Mock()
    cart_mock.get_datasets.return_value = [dataset]
    record_mock = Mock()
    dataset_record_mock = Mock()
    monkeypatch.setattr(cart_routes, "cart_service", cart_mock)
    monkeypatch.setattr(
        cart_routes,
        "dataset_service",
        SimpleNamespace(build_download_archive=Mock(return_value=(str(archive_dir), dataset_archive_path.name))),
    )
    monkeypatch.setattr(cart_routes, "dataset_download_record_service", dataset_record_mock)
    monkeypatch.setattr(cart_routes, "hubfile_download_record_service", record_mock)
    monkeypatch.setattr(cart_routes, "current_user", anonymous_user)

    app = Flask(__name__)
    with app.test_request_context("/cart/download"):
        response = cart_routes.download_cart()

    assert response.status_code == 200
    assert response.headers["Content-Disposition"].endswith("filename=datasets.zip")
    assert "file_download_cookie=" in response.headers["Set-Cookie"]
    response.direct_passthrough = False
    with ZipFile(BytesIO(response.get_data())) as archive:
        assert archive.namelist() == [f"dataset_{dataset_id}/model.uvl"]
        assert archive.read(f"dataset_{dataset_id}/model.uvl") == b"features\n\tRoot\n"
    assert not archive_dir.exists()
    cart_mock.get_datasets.assert_called_once_with(None)
    cookie = SimpleCookie(response.headers["Set-Cookie"])["file_download_cookie"].value
    dataset_record_mock.record_download.assert_called_once_with(anonymous_user, dataset_id, cookie)
    record_mock.record_download.assert_called_once_with(anonymous_user, hubfile.id, cookie)
