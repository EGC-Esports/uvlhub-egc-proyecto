"""HTTP integration tests for fakenodo via the Flask test client.

The last tests drive the real ``ZenodoService`` against fakenodo: its ``requests``
calls are forwarded to the test client, so no network is used and what is checked
is that setting ``ZENODO_API_URL`` is enough.
"""

from urllib.parse import urlsplit

import pytest

from app.features.fakenodo import routes as fakenodo_routes
from app.features.zenodo import services as zenodo_services
from app.features.zenodo.services import ZenodoService

pytestmark = pytest.mark.integration

DEPOSITIONS_URL = "/fakenodo/api/deposit/depositions"
FAKENODO_API_URL = f"http://localhost:5000{DEPOSITIONS_URL}"


class ForwardedResponse:
    """The part of ``requests.Response`` that ``ZenodoService`` reads."""

    def __init__(self, response):
        self.status_code = response.status_code
        self._response = response

    def json(self):
        return self._response.get_json()


@pytest.fixture
def zenodo_service(test_client, monkeypatch):
    """A ZenodoService configured with nothing but ``ZENODO_API_URL``."""
    requested = []

    def forward_get(url, params=None, headers=None):
        requested.append(url)
        # requests leaves None parameters out of the query string.
        query = {key: value for key, value in (params or {}).items() if value is not None}
        return ForwardedResponse(test_client.get(urlsplit(url).path, query_string=query, headers=headers))

    monkeypatch.delenv("ZENODO_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("ZENODO_API_URL", FAKENODO_API_URL)
    monkeypatch.setattr(zenodo_services.requests, "get", forward_get)

    service = ZenodoService()
    service.requested = requested
    return service


def test_list_depositions_needs_no_token(test_client):
    response = test_client.get(DEPOSITIONS_URL)

    assert response.status_code == 200
    assert response.is_json
    assert isinstance(response.get_json(), list)


def test_list_depositions_ignores_the_access_token(test_client):
    response = test_client.get(DEPOSITIONS_URL, query_string={"access_token": "anything"})

    assert response.status_code == 200


def test_zenodo_api_url_is_enough_to_connect_to_fakenodo(zenodo_service):
    assert zenodo_service.test_connection() is True
    assert zenodo_service.requested == [FAKENODO_API_URL]


def test_zenodo_service_reads_the_depositions_of_fakenodo(zenodo_service, monkeypatch):
    # Fixed answer, so the test does not depend on how or where they are stored.
    depositions = [{"id": 1}, {"id": 2}]
    monkeypatch.setattr(fakenodo_routes.fakenodo_service, "get_all_depositions", lambda: depositions)

    assert zenodo_service.get_all_depositions() == depositions
