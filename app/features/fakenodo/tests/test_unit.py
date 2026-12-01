"""Unit tests for fakenodo: where the feature is enabled."""

import pytest

from app.feature_loader import declared_features

pytestmark = pytest.mark.unit


def test_fakenodo_is_loaded_in_development_and_testing():
    assert "fakenodo" in declared_features("dev")


def test_fakenodo_is_not_loaded_in_production():
    assert "fakenodo" not in declared_features("prod")
