"""HTTP integration tests for public via the Flask test client."""

import html as html_lib
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from app import db
from app.features.auth.models import User
from app.features.dataset.models import Author, DataSet, DSDownloadRecord, DSMetaData, DSViewRecord, PublicationType
from app.features.featuremodel.models import FeatureModel
from app.features.hubfile.models import Hubfile, HubfileDownloadRecord, HubfileViewRecord
from app.features.public import routes as public_routes

pytestmark = pytest.mark.integration


def _seed_landing_page_data():
    """Populate the DB with deliberately distinct counts per statistic.

    2 synchronized datasets, 1 draft, 3 feature models, 4 dataset views,
    5 feature model views, 6 dataset downloads, 7 feature model downloads.
    """
    user = User(email="owner@example.com", password="ownerpass")
    db.session.add(user)
    db.session.commit()

    datasets = []
    for title, doi in [
        ("Alpha models", "10.1234/alpha"),
        ("Beta models", "10.1234/beta"),
        ("Draft models", None),
    ]:
        meta = DSMetaData(
            title=title,
            description=f"Description of {title}",
            publication_type=PublicationType.JOURNAL_ARTICLE,
            dataset_doi=doi,
            tags="uvl,test",
        )
        db.session.add(meta)
        db.session.commit()
        dataset = DataSet(user_id=user.id, ds_meta_data_id=meta.id)
        db.session.add(dataset)
        db.session.commit()
        datasets.append(dataset)

    alpha = datasets[0]
    for _ in range(3):
        db.session.add(FeatureModel(data_set_id=alpha.id))
    db.session.commit()

    hubfile = Hubfile(
        name="model.uvl",
        checksum="abc123",
        size=1024,
        feature_model_id=FeatureModel.query.first().id,
    )
    db.session.add(hubfile)
    db.session.commit()

    db.session.add_all([DSViewRecord(dataset_id=alpha.id, view_cookie=f"dsv-{i}") for i in range(4)])
    db.session.add_all([HubfileViewRecord(file_id=hubfile.id, view_cookie=f"fmv-{i}") for i in range(5)])
    db.session.add_all([DSDownloadRecord(dataset_id=alpha.id, download_cookie=f"dsd-{i}") for i in range(6)])
    db.session.add_all([HubfileDownloadRecord(file_id=hubfile.id, download_cookie=f"fmd-{i}") for i in range(7)])
    db.session.commit()


def test_index_renders_on_an_empty_database(test_app, test_client):
    """A fresh install must not blow up on the landing page."""
    response = test_client.get("/")
    assert response.status_code == 200

    html = response.get_data(as_text=True)
    assert "Hub statistics" in html
    assert "0 datasets" in html
    assert "0 feature models" in html
    assert "0 datasets viewed" in html
    assert "0 feature models viewed" in html
    assert "0 datasets downloaded" in html
    assert "0 feature models downloaded" in html


def test_index_shows_the_hub_statistics(test_app, test_client):
    with test_app.app_context():
        _seed_landing_page_data()

    html = test_client.get("/").get_data(as_text=True)

    assert "2 datasets" in html
    assert "3 feature models" in html
    assert "4 datasets viewed" in html
    assert "5 feature models viewed" in html
    assert "6 datasets downloaded" in html
    assert "7 feature models downloaded" in html


def test_index_lists_only_synchronized_datasets(test_app, test_client):
    with test_app.app_context():
        _seed_landing_page_data()

    html = test_client.get("/").get_data(as_text=True)

    assert "Alpha models" in html
    assert "Beta models" in html
    # A dataset without a DOI is not published to the landing page.
    assert "Draft models" not in html
    # Newest synchronized dataset first.
    assert html.index("Beta models") < html.index("Alpha models")


def test_index_renders_a_synchronized_dataset_without_tags(test_app, test_client):
    """A synchronized dataset whose metadata has NULL tags must not break the landing page."""
    with test_app.app_context():
        user = User(email="tagless@example.com", password="ownerpass")
        db.session.add(user)
        db.session.commit()

        meta = DSMetaData(
            title="Tagless models",
            description="A synchronized dataset without tags",
            publication_type=PublicationType.NONE,
            dataset_doi="10.1234/tagless",
            tags=None,
        )
        db.session.add(meta)
        db.session.commit()

        db.session.add(DataSet(user_id=user.id, ds_meta_data_id=meta.id))
        db.session.commit()

    response = test_client.get("/")
    assert response.status_code == 200
    assert "Tagless models" in response.get_data(as_text=True)


def test_index_is_available_to_anonymous_visitors(test_client):
    response = test_client.get("/", follow_redirects=False)
    assert response.status_code == 200
    assert "Sign up" in response.get_data(as_text=True)


def _extract_trending_card(html: str) -> str:
    start = html.index('id="trending-datasets-card"')
    end = html.index("<h2> <b>Hub statistics</b> </h2>", start)
    return html[start:end]


def _extract_selector_tag(card_html: str, label: str) -> str:
    match = re.search(rf"<a\b[^>]*>\s*{re.escape(label)}\s*</a>", card_html)
    assert match is not None, f"Selector {label!r} not found"
    return match.group(0)


def _selector_params(card_html: str, label: str) -> dict[str, list[str]]:
    tag = _extract_selector_tag(card_html, label)
    href_match = re.search(r'href="([^"]+)"', tag)
    assert href_match is not None
    href = html_lib.unescape(href_match.group(1))
    parsed = urlparse(href)
    assert parsed.path == "/"
    return parse_qs(parsed.query)


def _assert_active_selectors(card_html: str, expected_metric: str, expected_period: str) -> None:
    metric_labels = {"downloads": "Downloads", "views": "Views"}
    period_labels = {"week": "Last 7 days", "month": "Last 30 days"}

    for key, label in metric_labels.items():
        tag = _extract_selector_tag(card_html, label)
        if key == expected_metric:
            assert "btn-primary" in tag
            assert 'aria-current="true"' in tag
        else:
            assert "btn-outline-primary" in tag
            assert 'aria-current="true"' not in tag

    for key, label in period_labels.items():
        tag = _extract_selector_tag(card_html, label)
        if key == expected_period:
            assert "btn-primary" in tag
            assert 'aria-current="true"' in tag
        else:
            assert "btn-outline-primary" in tag
            assert 'aria-current="true"' not in tag


def _seed_trending_dataset(user_id: int, title: str, doi: str | None, author_names: list[str]) -> DataSet:
    meta = DSMetaData(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.JOURNAL_ARTICLE,
        dataset_doi=doi,
        tags="uvl,trending",
    )
    db.session.add(meta)
    db.session.flush()
    for name in author_names:
        db.session.add(Author(name=name, ds_meta_data_id=meta.id))
    dataset = DataSet(user_id=user_id, ds_meta_data_id=meta.id)
    db.session.add(dataset)
    db.session.flush()
    return dataset


def _seed_trending_scenario() -> None:
    user = User(email="trending-owner@example.com", password="ownerpass")
    db.session.add(user)
    db.session.flush()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    recent = now - timedelta(days=2)
    month_only = now - timedelta(days=15)
    old = now - timedelta(days=45)

    ds_a = _seed_trending_dataset(user.id, "Weekly Download Champ", "10.1234/ds-a", ["Alice First", "Alice Second"])
    ds_b = _seed_trending_dataset(user.id, "Monthly Download Champ", "10.1234/ds-b", ["Bob Monthly"])
    ds_c = _seed_trending_dataset(user.id, "Weekly View Champ", "10.1234/ds-c", ["Carol Viewer"])
    ds_d = _seed_trending_dataset(user.id, "Monthly View Champ", "10.1234/ds-d", [])
    draft = _seed_trending_dataset(user.id, "Draft Hot Dataset", None, ["Draft Author"])

    # Downloads:
    # - week: DS-A(4) > DS-D(3) > DS-C(2) > DS-B(1)
    # - month: DS-B(7) > DS-A(4) > DS-D(3) > DS-C(2)
    downloads = [
        (ds_a.id, recent, 4, "wda"),
        (ds_b.id, recent, 1, "wdb"),
        (ds_b.id, month_only, 6, "mdb"),
        (ds_b.id, old, 10, "odb"),
        (ds_c.id, recent, 2, "wdc"),
        (ds_d.id, recent, 3, "wdd"),
        (draft.id, recent, 20, "wdr"),
    ]
    for dataset_id, when, count, prefix in downloads:
        for i in range(count):
            db.session.add(DSDownloadRecord(dataset_id=dataset_id, download_date=when, download_cookie=f"{prefix}-{i}"))

    # Views:
    # - week: DS-C(5) > DS-B(2) > DS-D(1) > DS-A(0)
    # - month: DS-D(9) > DS-C(5) > DS-B(2) > DS-A(0)
    views = [
        (ds_b.id, recent, 2, "wvb"),
        (ds_c.id, recent, 5, "wvc"),
        (ds_d.id, recent, 1, "wvd"),
        (ds_d.id, month_only, 8, "mvd"),
        (ds_d.id, old, 12, "ovd"),
        (draft.id, recent, 20, "wvr"),
    ]
    for dataset_id, when, count, prefix in views:
        for i in range(count):
            db.session.add(DSViewRecord(dataset_id=dataset_id, view_date=when, view_cookie=f"{prefix}-{i}"))

    db.session.commit()


def test_index_shows_trending_section_and_empty_state_on_empty_db(test_client):
    response = test_client.get("/")
    assert response.status_code == 200

    card_html = _extract_trending_card(response.get_data(as_text=True))
    assert "Trending datasets" in card_html
    assert "No trending datasets in this period yet." in card_html
    _assert_active_selectors(card_html, "downloads", "week")


def test_index_trending_empty_period_shows_empty_message(test_app, test_client):
    with test_app.app_context():
        user = User(email="old-events@example.com", password="ownerpass")
        db.session.add(user)
        db.session.flush()
        ds = _seed_trending_dataset(user.id, "Ancient Dataset", "10.1234/ancient", ["Ancient Author"])
        old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=45)
        db.session.add(DSDownloadRecord(dataset_id=ds.id, download_date=old, download_cookie="old-d"))
        db.session.add(DSViewRecord(dataset_id=ds.id, view_date=old, view_cookie="old-v"))
        db.session.commit()

    for query in ("/", "/?trending_metric=views&trending_period=month"):
        response = test_client.get(query)
        assert response.status_code == 200
        card_html = _extract_trending_card(response.get_data(as_text=True))
        assert "No trending datasets in this period yet." in card_html


def test_index_trending_default_is_downloads_week_and_respects_limit_3(test_app, test_client):
    with test_app.app_context():
        _seed_trending_scenario()

    response = test_client.get("/")
    assert response.status_code == 200

    card_html = _extract_trending_card(response.get_data(as_text=True))
    _assert_active_selectors(card_html, "downloads", "week")

    assert card_html.count("<li ") == 3
    assert card_html.index("Weekly Download Champ") < card_html.index("Monthly View Champ")
    assert card_html.index("Monthly View Champ") < card_html.index("Weekly View Champ")

    assert "Alice First" in card_html
    assert "Alice Second" not in card_html
    assert "Carol Viewer" in card_html
    assert "/doi/10.1234/ds-a/" in card_html
    assert "4 downloads" in card_html
    assert "3 downloads" in card_html
    assert "2 downloads" in card_html
    assert ">None<" not in card_html

    # 4th ranked dataset and unpublished draft must be excluded.
    assert "Monthly Download Champ" not in card_html
    assert "Draft Hot Dataset" not in card_html


def test_index_trending_downloads_month_selector(test_app, test_client):
    with test_app.app_context():
        _seed_trending_scenario()

    response = test_client.get("/?trending_metric=downloads&trending_period=month")
    assert response.status_code == 200

    card_html = _extract_trending_card(response.get_data(as_text=True))
    _assert_active_selectors(card_html, "downloads", "month")

    assert card_html.count("<li ") == 3
    assert card_html.index("Monthly Download Champ") < card_html.index("Weekly Download Champ")
    assert card_html.index("Weekly Download Champ") < card_html.index("Monthly View Champ")
    assert "Bob Monthly" in card_html
    assert "7 downloads" in card_html
    assert "4 downloads" in card_html
    assert "3 downloads" in card_html
    assert "Weekly View Champ" not in card_html


def test_index_trending_views_week_selector_and_singular_label(test_app, test_client):
    with test_app.app_context():
        _seed_trending_scenario()

    response = test_client.get("/?trending_metric=views&trending_period=week")
    assert response.status_code == 200

    card_html = _extract_trending_card(response.get_data(as_text=True))
    _assert_active_selectors(card_html, "views", "week")

    assert card_html.count("<li ") == 3
    assert card_html.index("Weekly View Champ") < card_html.index("Monthly Download Champ")
    assert card_html.index("Monthly Download Champ") < card_html.index("Monthly View Champ")
    assert "5 views" in card_html
    assert "2 views" in card_html
    assert "1 view" in card_html
    assert "1 views" not in card_html
    assert ">None<" not in card_html
    assert "Weekly Download Champ" not in card_html


def test_index_trending_views_month_selector(test_app, test_client):
    with test_app.app_context():
        _seed_trending_scenario()

    response = test_client.get("/?trending_metric=views&trending_period=month")
    assert response.status_code == 200

    card_html = _extract_trending_card(response.get_data(as_text=True))
    _assert_active_selectors(card_html, "views", "month")

    assert card_html.count("<li ") == 3
    assert card_html.index("Monthly View Champ") < card_html.index("Weekly View Champ")
    assert card_html.index("Weekly View Champ") < card_html.index("Monthly Download Champ")
    assert "9 views" in card_html
    assert "5 views" in card_html
    assert "2 views" in card_html
    assert "Weekly Download Champ" not in card_html


def test_index_trending_single_download_uses_singular_label(test_app, test_client):
    with test_app.app_context():
        user = User(email="single-dl@example.com", password="ownerpass")
        db.session.add(user)
        db.session.flush()
        ds = _seed_trending_dataset(user.id, "Solo Download", "10.1234/solo", [])
        yesterday = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
        db.session.add(DSDownloadRecord(dataset_id=ds.id, download_date=yesterday, download_cookie="solo-dl"))
        db.session.commit()

    response = test_client.get("/")
    assert response.status_code == 200
    card_html = _extract_trending_card(response.get_data(as_text=True))
    assert "1 download" in card_html
    assert "1 downloads" not in card_html


def test_index_trending_selector_links_preserve_orthogonal_parameter(test_client):
    url = "/?trending_metric=views&trending_period=month"
    response = test_client.get(url)
    assert response.status_code == 200

    card_html = _extract_trending_card(response.get_data(as_text=True))
    assert _selector_params(card_html, "Downloads") == {
        "trending_metric": ["downloads"],
        "trending_period": ["month"],
    }
    assert _selector_params(card_html, "Views") == {
        "trending_metric": ["views"],
        "trending_period": ["month"],
    }
    assert _selector_params(card_html, "Last 7 days") == {
        "trending_metric": ["views"],
        "trending_period": ["week"],
    }
    assert _selector_params(card_html, "Last 30 days") == {
        "trending_metric": ["views"],
        "trending_period": ["month"],
    }

    reloaded = test_client.get(url)
    assert reloaded.status_code == 200
    _assert_active_selectors(_extract_trending_card(reloaded.get_data(as_text=True)), "views", "month")


@pytest.mark.parametrize(
    ("query", "expected_metric", "expected_period"),
    [
        ("/?trending_metric=invalid&trending_period=year", "downloads", "week"),
        ("/?trending_metric=views&trending_period=invalid", "views", "week"),
        ("/?trending_metric=invalid&trending_period=month", "downloads", "month"),
    ],
)
def test_index_trending_invalid_parameters_fallback_to_defaults(
    test_app, test_client, query, expected_metric, expected_period
):
    with test_app.app_context():
        _seed_trending_scenario()

    response = test_client.get(query)
    assert response.status_code == 200

    card_html = _extract_trending_card(response.get_data(as_text=True))
    _assert_active_selectors(card_html, expected_metric, expected_period)

    if expected_metric == "downloads" and expected_period == "week":
        assert "Weekly Download Champ" in card_html
    elif expected_metric == "views" and expected_period == "week":
        assert "Weekly View Champ" in card_html
    else:
        assert "Monthly Download Champ" in card_html


def test_index_delegates_to_dataset_service_get_trending_datasets(test_client, monkeypatch):
    calls = []
    original = public_routes.dataset_service.get_trending_datasets

    def spy_get_trending_datasets(*, metric="downloads", period="week", limit=5):
        calls.append((metric, period, limit))
        return original(metric=metric, period=period, limit=limit)

    monkeypatch.setattr(public_routes.dataset_service, "get_trending_datasets", spy_get_trending_datasets)

    for query, expected in [
        ("/", ("downloads", "week", 3)),
        ("/?trending_metric=downloads&trending_period=month", ("downloads", "month", 3)),
        ("/?trending_metric=views&trending_period=week", ("views", "week", 3)),
        ("/?trending_metric=views&trending_period=month", ("views", "month", 3)),
        ("/?trending_metric=invalid&trending_period=year", ("downloads", "week", 3)),
    ]:
        response = test_client.get(query)
        assert response.status_code == 200
        assert calls[-1] == expected


def test_index_trending_card_preserves_selenium_xpath_isolation(test_app, test_client):
    with test_app.app_context():
        _seed_trending_scenario()

    html = test_client.get("/").get_data(as_text=True)
    card_html = _extract_trending_card(html)

    h2_contents = re.findall(r"<h2\b[^>]*>(.*?)</h2>", card_html, re.DOTALL)
    assert h2_contents
    assert all("/doi/" not in h2_body for h2_body in h2_contents)
    assert html.index("<b>Latest</b> datasets") < html.index("<b>Trending datasets</b>")
    assert html.index("<b>Trending datasets</b>") < html.index("<b>Hub statistics</b>")
