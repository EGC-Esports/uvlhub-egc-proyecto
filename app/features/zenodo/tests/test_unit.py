"""Unit tests for the zenodo feature — pure logic, no Flask app, no DB.

Covers how ``ZenodoService`` resolves its API URL from the environment and how
it wires the access token into the request parameters. No HTTP is performed:
these tests only exercise configuration logic.
"""

import pytest

from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.unit

SANDBOX_URL = "https://sandbox.zenodo.org/api/deposit/depositions"
PRODUCTION_URL = "https://zenodo.org/api/deposit/depositions"


def _service(monkeypatch, **env):
    """Build a ZenodoService with a controlled environment."""
    for key in ("FLASK_ENV", "ZENODO_API_URL", "ZENODO_ACCESS_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return ZenodoService()


def test_development_environment_uses_sandbox_url(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="development")
    assert service.ZENODO_API_URL == SANDBOX_URL


def test_production_environment_uses_live_url(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="production")
    assert service.ZENODO_API_URL == PRODUCTION_URL


def test_unknown_environment_falls_back_to_sandbox_url(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="staging")
    assert service.ZENODO_API_URL == SANDBOX_URL


def test_missing_flask_env_defaults_to_sandbox_url(monkeypatch):
    service = _service(monkeypatch)
    assert service.ZENODO_API_URL == SANDBOX_URL


def test_explicit_api_url_overrides_the_environment_default(monkeypatch):
    service = _service(
        monkeypatch,
        FLASK_ENV="production",
        ZENODO_API_URL="https://example.test/api/deposit/depositions",
    )
    assert service.ZENODO_API_URL == "https://example.test/api/deposit/depositions"


def test_access_token_is_read_from_the_environment(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="development", ZENODO_ACCESS_TOKEN="s3cr3t")
    assert service.ZENODO_ACCESS_TOKEN == "s3cr3t"
    assert service.params == {"access_token": "s3cr3t"}
    assert service.headers == {"Content-Type": "application/json"}


def test_missing_access_token_leaves_the_param_empty(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="development")
    assert service.ZENODO_ACCESS_TOKEN is None
    assert service.params == {"access_token": None}


@pytest.mark.parametrize("raw_value", ["", "   "])
def test_empty_api_url_falls_back_to_environment_default(monkeypatch, raw_value):
    dev_service = _service(monkeypatch, FLASK_ENV="development", ZENODO_API_URL=raw_value)
    prod_service = _service(monkeypatch, FLASK_ENV="production", ZENODO_API_URL=raw_value)

    assert dev_service.ZENODO_API_URL == SANDBOX_URL
    assert prod_service.ZENODO_API_URL == PRODUCTION_URL


def test_record_url_uses_live_zenodo_records_in_production(monkeypatch):
    service = _service(monkeypatch, FLASK_ENV="production")
    assert service.get_record_url(42) == "https://zenodo.org/records/42"


@pytest.mark.parametrize("flask_env", ["development", "testing"])
def test_record_url_uses_sandbox_records_in_development_and_testing(monkeypatch, flask_env):
    service = _service(monkeypatch, FLASK_ENV=flask_env)
    assert service.get_record_url(42) == "https://sandbox.zenodo.org/records/42"


def test_record_url_points_to_fakenodo_deposition_endpoint(monkeypatch):
    service = _service(
        monkeypatch,
        FLASK_ENV="development",
        ZENODO_API_URL="http://localhost:5000/fakenodo/api/deposit/depositions",
    )
    assert service.get_record_url(42) == "http://localhost:5000/fakenodo/api/deposit/depositions/42"


def test_record_url_strips_trailing_slash_without_double_slash(monkeypatch):
    service = _service(
        monkeypatch,
        FLASK_ENV="development",
        ZENODO_API_URL="http://localhost:5000/fakenodo/api/deposit/depositions/",
    )
    assert service.get_record_url(42) == "http://localhost:5000/fakenodo/api/deposit/depositions/42"


def test_record_url_supports_custom_non_zenodo_service(monkeypatch):
    service = _service(
        monkeypatch,
        FLASK_ENV="production",
        ZENODO_API_URL="https://example.test/custom/depositions/",
    )
    assert service.get_record_url(42) == "https://example.test/custom/depositions/42"


@pytest.mark.parametrize(
    ("flask_env", "expected"),
    [
        ("production", "https://zenodo.org/records/42"),
        ("development", "https://sandbox.zenodo.org/records/42"),
        ("testing", "https://sandbox.zenodo.org/records/42"),
    ],
)
def test_record_url_falls_back_to_default_when_api_url_is_empty(monkeypatch, flask_env, expected):
    service = _service(monkeypatch, FLASK_ENV=flask_env, ZENODO_API_URL="")
    assert service.get_record_url(42) == expected


def test_record_url_returns_none_when_deposition_id_is_none(monkeypatch):
    service = _service(
        monkeypatch,
        FLASK_ENV="development",
        ZENODO_API_URL="http://localhost:5000/fakenodo/api/deposit/depositions",
    )
    assert service.get_record_url(None) is None
