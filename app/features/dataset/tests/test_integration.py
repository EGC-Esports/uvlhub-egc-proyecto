"""HTTP integration tests for dataset via the Flask test client.

Covers the HTML routes (list / DOI landing page / unsynchronized view / temp
file endpoints) as well as the ``/api/v1/datasets`` REST resource.
"""

import io
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset import routes as dataset_routes
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import (
    AuthorRepository,
    DataSetRepository,
    DOIMappingRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
)
from app.features.featuremodel.repositories import FeatureModelRepository, FMMetaDataRepository
from app.features.hubfile.repositories import HubfileRepository

pytestmark = pytest.mark.integration


def _signup(test_client, email="owner@example.com", password="ownerpass"):
    """Register a user through the auth blueprint; the response leaves them logged in."""
    response = test_client.post(
        "/signup/",
        data={"email": email, "password": password, "name": "Olivia", "surname": "Owner"},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    with test_client.application.app_context():
        return UserRepository().get_by_email(email).id


def _make_dataset(user_id, title="Sample dataset", doi=None, tags="tag1,tag2", deposition_id=7):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
        deposition_id=deposition_id,
        tags=tags,
    )
    return DataSetRepository().create(
        user_id=user_id,
        ds_meta_data_id=meta.id,
        created_at=datetime.now(timezone.utc),
    )


def _attach_file(dataset, name="file1.uvl", size=2048):
    fm_meta = FMMetaDataRepository().create(
        uvl_filename=name,
        title="Feature model",
        description="A feature model",
        publication_type=PublicationType.SOFTWARE_DOCUMENTATION,
    )
    feature_model = FeatureModelRepository().create(data_set_id=dataset.id, fm_meta_data_id=fm_meta.id)
    return HubfileRepository().create(name=name, checksum="deadbeef", size=size, feature_model_id=feature_model.id)


def test_upload_page_redirects_anonymous_visitors_to_login(test_client):
    response = test_client.get("/dataset/upload", follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_list_dataset_shows_only_the_logged_in_users_datasets(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        stranger = UserRepository().create(email="stranger@example.com", password="pass")
        _make_dataset(user_id, title="My published dataset", doi="10.1234/mine")
        _make_dataset(user_id, title="My local dataset")
        _make_dataset(stranger.id, title="Somebody elses dataset", doi="10.1234/theirs")

    response = test_client.get("/dataset/list")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "My published dataset" in body
    assert "My local dataset" in body
    assert "Somebody elses dataset" not in body


def test_unsynchronized_dataset_page_renders_for_its_owner(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Work in progress").id

    response = test_client.get(f"/dataset/unsynchronized/{dataset_id}/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Work in progress" in body
    assert "Data Management Plan" in body


def test_unsynchronized_dataset_page_404s_once_the_dataset_has_a_doi(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Published", doi="10.1234/published").id

    assert test_client.get(f"/dataset/unsynchronized/{dataset_id}/").status_code == 404


def test_doi_landing_page_renders_the_dataset_and_sets_a_view_cookie(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Findable dataset", doi="10.1234/findable")

    response = test_client.get("/doi/10.1234/findable/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Findable dataset" in body
    assert "view_cookie" in response.headers.get("Set-Cookie", "")


def test_doi_landing_page_renders_a_dataset_without_tags(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Untagged dataset", doi="10.1234/untagged", tags=None)

    response = test_client.get("/doi/10.1234/untagged/")
    body = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Untagged dataset" in body
    assert 'id="uvl-models"' in body
    assert "Esports models" not in body


def test_csv_preview_rejects_uvl_files(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset = _make_dataset(user_id, title="UVL dataset")
        file_id = _attach_file(dataset, name="model.uvl").id

    response = test_client.get(f"/file/preview/{file_id}")

    assert response.status_code == 400
    assert response.get_json()["success"] is False
    assert "Esports CSV files" in response.get_json()["error"]


def test_doi_landing_page_redirects_a_superseded_doi(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Findable dataset", doi="10.5678/new")
        DOIMappingRepository().create(dataset_doi_old="10.1234/old", dataset_doi_new="10.5678/new")

    response = test_client.get("/doi/10.1234/old/", follow_redirects=False)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/doi/10.5678/new/")


def test_doi_landing_page_404s_for_an_unknown_doi(test_client):
    assert test_client.get("/doi/10.1234/does-not-exist/").status_code == 404


def test_upload_dataset_rejects_a_form_that_fails_validation(test_client):
    _signup(test_client)

    response = test_client.post("/dataset/upload", data={"title": "", "desc": ""})

    assert response.status_code == 400
    errors = response.get_json()["message"]
    assert "title" in errors
    assert "desc" in errors


def test_temp_file_upload_rejects_anything_that_is_not_uvl(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    response = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(b"not a model"), "notes.txt")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    assert response.get_json()["message"] == "No valid file"


def test_temp_uvl_file_can_be_uploaded_and_then_deleted(test_client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    _signup(test_client)

    upload = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 200
    filename = upload.get_json()["filename"]
    assert filename == "model.uvl"

    deleted = test_client.post("/dataset/file/delete", json={"file": filename})
    assert deleted.status_code == 200
    assert deleted.get_json()["message"] == "File deleted successfully"

    # The file is gone, so a second delete reports it as missing.
    missing = test_client.post("/dataset/file/delete", json={"file": filename})
    assert missing.status_code == 404
    assert missing.get_json()["error"] == "Error: File not found"


def test_temp_file_delete_redirects_anonymous_visitors_to_login(test_client):
    response = test_client.post("/dataset/file/delete", json={"file": "model.uvl"}, follow_redirects=False)

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_api_lists_every_dataset_with_its_files(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        first = _make_dataset(user_id, title="First dataset", doi="10.1234/first")
        file_id = _attach_file(first, name="file1.uvl", size=2048).id
        _make_dataset(user_id, title="Second dataset")

    response = test_client.get("/api/v1/datasets/")
    payload = response.get_json()

    assert response.status_code == 200
    assert {item["name"] for item in payload["items"]} == {"First dataset", "Second dataset"}

    published = next(item for item in payload["items"] if item["name"] == "First dataset")
    assert published["doi"].endswith("/doi/10.1234/first")
    assert published["files"] == [{"file_id": file_id, "file_name": "file1.uvl", "size": "2.0 KB"}]
    assert "created" in published


def test_api_returns_a_single_dataset_or_404(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        dataset_id = _make_dataset(user_id, title="Only dataset", doi="10.1234/only").id

    found = test_client.get(f"/api/v1/datasets/{dataset_id}")
    assert found.status_code == 200
    assert found.get_json()["dataset_id"] == dataset_id
    assert found.get_json()["name"] == "Only dataset"
    assert found.get_json()["files"] == []

    missing = test_client.get(f"/api/v1/datasets/{dataset_id + 999}")
    assert missing.status_code == 404
    assert missing.get_json()["message"] == "DataSet not found"


def _extract_related_card(html: str) -> str:
    start = html.index('id="related-datasets-card"')
    end = html.index("<h3> Related publication </h3>", start)
    return html[start:end]


def _make_dataset_with_details(
    user_id,
    title,
    doi=None,
    tags="tag1,tag2",
    authors=None,
    created_at=None,
    downloads=0,
    publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=publication_type,
        dataset_doi=doi,
        deposition_id=7,
        tags=tags,
    )
    for author_name in authors or []:
        AuthorRepository().create(name=author_name, ds_meta_data_id=meta.id)
    dataset = DataSetRepository().create(
        user_id=user_id,
        ds_meta_data_id=meta.id,
        created_at=created_at or datetime.now(timezone.utc),
    )
    if downloads > 0:
        dl_repo = DSDownloadRecordRepository()
        for idx in range(downloads):
            dl_repo.create(
                user_id=None,
                dataset_id=dataset.id,
                download_date=datetime.now(timezone.utc),
                download_cookie=f"rel-dl-{dataset.id}-{idx}",
            )
    return dataset


def test_doi_page_renders_related_datasets_below_description_in_score_order_and_links_work(test_client):
    user_id = _signup(test_client)
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    with test_client.application.app_context():
        _make_dataset_with_details(
            user_id,
            title="Feature Models for Software Product Lines",
            doi="10.1234/target",
            tags="spl, uvl, variability",
            authors=["Lovelace, Ada", "Turing, Alan"],
            created_at=now,
        )
        _make_dataset_with_details(
            user_id,
            title="Variability Models for Mobile Apps",
            doi="10.1234/rel-1",
            tags="spl, variability, mobile, uvl, benchmarks, extra",
            authors=["Lovelace, Ada", "Author Two", "Author Three", "Author Four"],
            created_at=now,
            downloads=5,
        )
        _make_dataset_with_details(
            user_id,
            title="SPL Datasets from Industry",
            doi="10.1234/rel-2",
            tags="spl, industry",
            authors=["Turing, Alan"],
            created_at=now - timedelta(days=30),
            downloads=10,
            publication_type=PublicationType.JOURNAL_ARTICLE,
        )
        _make_dataset_with_details(
            user_id,
            title="Popular UVL Benchmark",
            doi="10.1234/rel-3",
            tags="uvl",
            authors=["Hopper, Grace"],
            created_at=now - timedelta(days=30),
            downloads=20,
        )
        _make_dataset_with_details(
            user_id,
            title="Recent UVL Case Study",
            doi="10.1234/rel-4",
            tags="uvl",
            authors=["Dijkstra, Edsger"],
            created_at=now - timedelta(days=10),
        )
        _make_dataset_with_details(
            user_id,
            title="Historical UVL Archive",
            doi="10.1234/rel-5",
            tags="uvl",
            authors=["Dijkstra, Edsger"],
            created_at=now - timedelta(days=90),
        )
        _make_dataset_with_details(
            user_id,
            title="Unrelated Chess Archive",
            doi="10.1234/rel-6",
            tags="chess",
            authors=["Kasparov, Garry"],
            created_at=now - timedelta(days=120),
        )
        _make_dataset_with_details(
            user_id,
            title="Unpublished Twin Draft",
            doi=None,
            tags="spl, uvl, variability",
            authors=["Lovelace, Ada", "Turing, Alan"],
            created_at=now,
            downloads=50,
        )

    response = test_client.get("/doi/10.1234/target/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    assert html.index("Description") < html.index('id="related-datasets-card"')
    assert html.index('id="related-datasets-card"') < html.index("<h3> Related publication </h3>")

    card_html = _extract_related_card(html)
    assert "Related datasets" in card_html
    assert card_html.count("related-dataset-item") == 5

    expected_titles = [
        "Variability Models for Mobile Apps",
        "SPL Datasets from Industry",
        "Popular UVL Benchmark",
        "Recent UVL Case Study",
        "Historical UVL Archive",
    ]
    positions = [card_html.index(title) for title in expected_titles]
    assert positions == sorted(positions)

    # Target dataset, 6th candidate beyond limit=5, and unpublished draft are excluded.
    assert "Feature Models for Software Product Lines" not in card_html
    assert "Unrelated Chess Archive" not in card_html
    assert "Unpublished Twin Draft" not in card_html

    # Metadata formatting: publication type, up to 3 authors + et al., up to 4 tags, no score.
    assert "Journal Article" in card_html
    assert "Lovelace, Ada, Author Two, Author Three et al." in card_html
    assert "Author Four" not in card_html
    assert "benchmarks" not in card_html
    assert "extra" not in card_html
    assert "score" not in card_html.lower()
    assert "/doi/10.1234/rel-1/" in card_html

    follow_resp = test_client.get("/doi/10.1234/rel-1/")
    assert follow_resp.status_code == 200
    assert "Variability Models for Mobile Apps" in follow_resp.get_data(as_text=True)


def test_doi_page_hides_related_datasets_when_no_other_published_datasets_exist(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset_with_details(user_id, title="Only Published", doi="10.1234/only-pub")
        _make_dataset_with_details(user_id, title="Local Draft", doi=None)

    response = test_client.get("/doi/10.1234/only-pub/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="related-datasets-card"' not in html
    assert "Related datasets" not in html


def test_doi_page_renders_related_datasets_with_missing_optional_metadata(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset_with_details(user_id, title="Target DS", doi="10.1234/target-min", tags="uvl")
        _make_dataset_with_details(user_id, title="Minimal Related DS", doi="10.1234/rel-min", tags=None, authors=[])

    response = test_client.get("/doi/10.1234/target-min/")
    assert response.status_code == 200
    card_html = _extract_related_card(response.get_data(as_text=True))
    assert "Minimal Related DS" in card_html
    assert "Data Management Plan" in card_html
    assert ">None<" not in card_html


def test_doi_page_related_datasets_work_for_anonymous_and_authenticated_visitors(test_app, test_client):
    user_id = _signup(test_client)
    with test_app.app_context():
        _make_dataset_with_details(user_id, title="Target Public", doi="10.1234/pub-target", tags="vct")
        _make_dataset_with_details(user_id, title="Companion Public", doi="10.1234/pub-companion", tags="vct")

    auth_resp = test_client.get("/doi/10.1234/pub-target/")
    assert auth_resp.status_code == 200
    assert "Companion Public" in _extract_related_card(auth_resp.get_data(as_text=True))

    anon_client = test_app.test_client()
    anon_resp = anon_client.get("/doi/10.1234/pub-target/")
    assert anon_resp.status_code == 200
    assert "Companion Public" in _extract_related_card(anon_resp.get_data(as_text=True))


def test_unsynchronized_dataset_page_hides_related_datasets_and_skips_recommender(test_client, monkeypatch):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        draft_id = _make_dataset_with_details(user_id, title="Draft DS", doi=None, tags="vct").id
        _make_dataset_with_details(user_id, title="Published DS", doi="10.1234/pub-ds", tags="vct")

    called = False

    def spy_get_recommendations(*args, **kwargs):
        nonlocal called
        called = True
        return []

    monkeypatch.setattr(dataset_routes.dataset_service, "get_recommendations", spy_get_recommendations)

    response = test_client.get(f"/dataset/unsynchronized/{draft_id}/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert called is False
    assert 'id="related-datasets-card"' not in html
    assert "Related datasets" not in html


def test_doi_page_delegates_to_dataset_service_get_recommendations(test_client, monkeypatch):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        target = _make_dataset_with_details(user_id, title="Delegation Target", doi="10.1234/del-target")
        _make_dataset_with_details(user_id, title="Delegation Match", doi="10.1234/del-match")
        target_id = target.id

    calls = []
    original = dataset_routes.dataset_service.get_recommendations

    def spy_get_recommendations(dataset, *args, **kwargs):
        calls.append(dataset.id)
        return original(dataset, *args, **kwargs)

    monkeypatch.setattr(dataset_routes.dataset_service, "get_recommendations", spy_get_recommendations)

    response = test_client.get("/doi/10.1234/del-target/")
    assert response.status_code == 200
    assert calls == [target_id]
    assert "Delegation Match" in _extract_related_card(response.get_data(as_text=True))


def test_doi_page_related_datasets_preserves_selenium_selectors(test_client):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset_with_details(user_id, title="Selenium Target", doi="10.1234/sel-target", tags="uvl")
        _make_dataset_with_details(
            user_id,
            title="Selenium Related",
            doi="10.1234/sel-rel",
            tags="uvl",
            authors=["Author A"],
        )

    response = test_client.get("/doi/10.1234/sel-target/")
    assert response.status_code == 200
    card_html = _extract_related_card(response.get_data(as_text=True))

    assert re.search(r"<h1\b", card_html) is None
    assert "list-group-item" not in card_html
    assert "col-8" not in card_html
    assert "/dataset/download/" not in card_html


def _assert_zenodo_record_link(html: str, expected_url: str) -> None:
    assert "Zenodo record" in html
    pattern = rf'<a\s+href="{re.escape(expected_url)}"\s+target="_blank">\s*{re.escape(expected_url)}\s*</a>'
    assert re.search(pattern, html) is not None


def test_doi_page_renders_fakenodo_record_link_when_fakenodo_is_configured(test_client, monkeypatch):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Fakenodo DS", doi="10.1234/fakenodo-ds", deposition_id=42)

    monkeypatch.setenv("FLASK_ENV", "development")
    monkeypatch.setenv("ZENODO_API_URL", "http://localhost:5000/fakenodo/api/deposit/depositions")

    response = test_client.get("/doi/10.1234/fakenodo-ds/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)

    _assert_zenodo_record_link(html, "http://localhost:5000/fakenodo/api/deposit/depositions/42")
    assert "https://zenodo.org/records/" not in html
    assert "https://sandbox.zenodo.org/records/" not in html


@pytest.mark.parametrize("flask_env", ["development", "testing"])
def test_doi_page_renders_sandbox_record_link_without_zenodo_api_url(test_client, monkeypatch, flask_env):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Sandbox DS", doi="10.1234/sandbox-ds", deposition_id=15)

    monkeypatch.delenv("ZENODO_API_URL", raising=False)
    monkeypatch.setenv("FLASK_ENV", flask_env)

    response = test_client.get("/doi/10.1234/sandbox-ds/")
    assert response.status_code == 200
    _assert_zenodo_record_link(response.get_data(as_text=True), "https://sandbox.zenodo.org/records/15")


def test_doi_page_renders_live_zenodo_record_link_in_production(test_client, monkeypatch):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="Prod DS", doi="10.1234/prod-ds", deposition_id=99)

    monkeypatch.delenv("ZENODO_API_URL", raising=False)
    monkeypatch.setenv("FLASK_ENV", "production")

    response = test_client.get("/doi/10.1234/prod-ds/")
    assert response.status_code == 200
    _assert_zenodo_record_link(response.get_data(as_text=True), "https://zenodo.org/records/99")


def test_unsynchronized_dataset_page_hides_zenodo_record_row_and_skips_zenodo_service(test_client, monkeypatch):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        draft_id = _make_dataset(user_id, title="Local Draft No Record", doi=None, deposition_id=77).id

    called = False

    def spy_get_record_url(*args, **kwargs):
        nonlocal called
        called = True
        return "https://unexpected.example/77"

    monkeypatch.setattr(dataset_routes.zenodo_service, "get_record_url", spy_get_record_url)

    response = test_client.get(f"/dataset/unsynchronized/{draft_id}/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert called is False
    assert "Zenodo record" not in html


def test_doi_page_without_deposition_id_hides_zenodo_record_row(test_client, monkeypatch):
    user_id = _signup(test_client)
    with test_client.application.app_context():
        _make_dataset(user_id, title="No Deposition DS", doi="10.1234/no-dep", deposition_id=None)

    monkeypatch.setenv("ZENODO_API_URL", "http://localhost:5000/fakenodo/api/deposit/depositions")

    response = test_client.get("/doi/10.1234/no-dep/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Zenodo record" not in html
    assert "/fakenodo/api/deposit/depositions/" not in html


def test_view_dataset_template_has_no_hardcoded_zenodo_urls():
    template_path = Path(__file__).resolve().parents[1] / "templates" / "dataset" / "view_dataset.html"
    template_source = template_path.read_text(encoding="utf-8")

    assert "zenodo.org" not in template_source
    assert "sandbox.zenodo.org" not in template_source


def test_temp_file_upload_uvl_mode_accepts_uvl_and_rejects_csv_or_unknown_type(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    _signup(test_client, email="uvl-regression@example.com")

    uvl_resp = test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": "uvl", "file": (io.BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert uvl_resp.status_code == 200
    assert uvl_resp.get_json()["filename"] == "model.uvl"

    csv_in_uvl = test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": "uvl", "file": (io.BytesIO(b"a;b\n1;2\n"), "matches.csv")},
        content_type="multipart/form-data",
    )
    assert csv_in_uvl.status_code == 400
    assert csv_in_uvl.get_json()["message"] == "No valid file"

    bad_type = test_client.post(
        "/dataset/file/upload",
        data={"dataset_type": "unknown", "file": (io.BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert bad_type.status_code == 400


def test_uvl_dataset_upload_end_to_end_regression(test_client, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    user_id = _signup(test_client, email="uvl-e2e@example.com")

    temp_resp = test_client.post(
        "/dataset/file/upload",
        data={"file": (io.BytesIO(b"features\n\tRoot\n"), "model.uvl")},
        content_type="multipart/form-data",
    )
    assert temp_resp.status_code == 200
    uvl_filename = temp_resp.get_json()["filename"]

    monkeypatch.setattr("app.features.zenodo.services.ZenodoService.create_new_deposition", lambda self, ds: {})

    upload_resp = test_client.post(
        "/dataset/upload",
        data={
            "dataset_type": "uvl",
            "title": "UVL Regression Dataset",
            "desc": "Checks UVL upload still works",
            "publication_type": "other",
            "feature_models-0-uvl_filename": uvl_filename,
            "feature_models-0-title": "Model 1",
            "feature_models-0-desc": "Model description",
            "feature_models-0-publication_type": "none",
        },
    )
    assert upload_resp.status_code == 200
    assert upload_resp.get_json()["message"] == "Everything works!"

    with test_client.application.app_context():
        datasets = DataSetRepository().get_unsynchronized(user_id)
        assert len(datasets) == 1
        assert datasets[0].dataset_type == "uvl"
        assert len(datasets[0].feature_models) == 1
        assert (tmp_path / "uploads" / f"user_{user_id}" / f"dataset_{datasets[0].id}" / "model.uvl").is_file()
