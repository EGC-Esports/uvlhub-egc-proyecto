"""Unit tests for cart service operations without a database."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask, session
from sqlalchemy.exc import OperationalError

import app.features.cart as cart_feature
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
