"""Unit tests for public homepage trending helpers."""

import pytest

from app.features.public.routes import _resolve_trending_params

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("raw_metric", "raw_period", "expected"),
    [
        (None, None, ("downloads", "week")),
        ("downloads", "week", ("downloads", "week")),
        ("downloads", "month", ("downloads", "month")),
        ("views", "week", ("views", "week")),
        ("views", "month", ("views", "month")),
        ("  VIEWS ", " Month ", ("views", "month")),
        ("stars", "month", ("downloads", "month")),
        ("views", "year", ("views", "week")),
        ("invalid", "999", ("downloads", "week")),
        ("", "", ("downloads", "week")),
    ],
)
def test_resolve_trending_params(raw_metric, raw_period, expected):
    assert _resolve_trending_params(raw_metric, raw_period) == expected
