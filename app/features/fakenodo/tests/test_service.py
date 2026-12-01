"""Service-level tests for fakenodo."""

import pytest

from app.features.fakenodo.services import FakenodoService

pytestmark = pytest.mark.service


def test_depositions_are_returned_as_a_list():
    # Nothing is said about its contents: that depends on what is stored.
    assert isinstance(FakenodoService().get_all_depositions(), list)
