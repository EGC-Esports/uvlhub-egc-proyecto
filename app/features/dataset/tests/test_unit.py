"""Unit tests for dataset — pure logic, no app context and no database.

The helpers under test are either module-level functions or methods that only
read attributes off ``self``, so they are exercised against lightweight stubs
instead of persisted rows.
"""

import hashlib
import math
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.features.dataset.forms import DataSetForm
from app.features.dataset.models import BaseDataset, DataSet, PublicationType, UVLDataset
from app.features.dataset.services import DataSetService, SizeService, calculate_checksum_and_size

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "size, expected",
    [
        (0, "0 bytes"),
        (512, "512 bytes"),
        (1023, "1023 bytes"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1024**2, "1.0 MB"),
        (5 * 1024**2, "5.0 MB"),
        (1024**3, "1.0 GB"),
    ],
)
def test_get_human_readable_size_picks_the_right_unit(size, expected):
    assert SizeService().get_human_readable_size(size) == expected


def test_calculate_checksum_and_size_matches_file_contents(tmp_path):
    content = b"features\n\tRoot\n"
    uvl = tmp_path / "model.uvl"
    uvl.write_bytes(content)

    checksum, size = calculate_checksum_and_size(str(uvl))

    assert checksum == hashlib.md5(content).hexdigest()
    assert size == len(content)


def test_convert_publication_type_maps_enum_value_to_name():
    assert DataSetForm.convert_publication_type(None, "article") == "JOURNAL_ARTICLE"
    assert DataSetForm.convert_publication_type(None, "datamanagementplan") == "DATA_MANAGEMENT_PLAN"


def test_convert_publication_type_falls_back_to_none_for_unknown_values():
    assert DataSetForm.convert_publication_type(None, "not-a-publication-type") == "NONE"


def test_get_cleaned_publication_type_humanises_the_enum_name():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(publication_type=PublicationType.DATA_MANAGEMENT_PLAN))

    assert DataSet.get_cleaned_publication_type(dataset) == "Data Management Plan"


def test_get_zenodo_url_is_none_without_a_dataset_doi():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=42, dataset_doi=None))

    assert DataSet.get_zenodo_url(dataset) is None


def test_get_zenodo_url_is_none_without_a_deposition_id():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=None, dataset_doi="10.1234/dataset1"))

    assert DataSet.get_zenodo_url(dataset) is None


def test_get_zenodo_url_points_at_the_deposition_record():
    dataset = SimpleNamespace(ds_meta_data=SimpleNamespace(deposition_id=42, dataset_doi="10.1234/dataset1"))

    assert DataSet.get_zenodo_url(dataset) == "https://zenodo.org/record/42"


def test_files_and_sizes_are_aggregated_across_feature_models():
    dataset = SimpleNamespace(
        feature_models=[
            SimpleNamespace(files=[SimpleNamespace(size=100), SimpleNamespace(size=200)]),
            SimpleNamespace(files=[SimpleNamespace(size=724)]),
        ]
    )

    assert DataSet.get_files_count(dataset) == 3
    assert DataSet.get_file_total_size(dataset) == 1024
    assert len(DataSet.files(dataset)) == 3


def test_base_dataset_uses_data_set_table_for_polymorphic_sti():
    assert BaseDataset.__table__.name == "data_set"
    assert "dataset_type" in {column.name for column in BaseDataset.__table__.columns}
    assert BaseDataset.__mapper__.polymorphic_on.name == "dataset_type"


def test_uvl_dataset_inherits_base_dataset_and_shares_the_data_set_table():
    assert issubclass(UVLDataset, BaseDataset)
    assert UVLDataset.__table__.name == "data_set"
    assert UVLDataset.__mapper_args__["polymorphic_identity"] == "uvl"


def test_dataset_alias_points_at_uvl_dataset():
    assert DataSet is UVLDataset


def test_uvl_dataset_table_keeps_the_original_columns_plus_discriminator():
    columns = {column.name for column in UVLDataset.__table__.columns}

    assert columns == {"id", "user_id", "ds_meta_data_id", "created_at", "dataset_type"}


def test_base_dataset_files_must_be_implemented_by_each_dataset_type():
    with pytest.raises(NotImplementedError):
        BaseDataset.files(SimpleNamespace())


def test_base_dataset_counts_and_sizes_come_from_files():
    files = [SimpleNamespace(size=10), SimpleNamespace(size=32)]
    dataset = SimpleNamespace(files=lambda: files)

    assert BaseDataset.get_files_count(dataset) == 2
    assert BaseDataset.get_file_total_size(dataset) == 42


def test_publication_type_none_is_the_documented_default_value():
    assert PublicationType.NONE.value == "none"
    assert PublicationType("article") is PublicationType.JOURNAL_ARTICLE


def _stub_dataset(tags="", authors=None, created_at=None):
    author_stubs = [
        (
            SimpleNamespace(name=a.get("name"), orcid=a.get("orcid"))
            if isinstance(a, dict)
            else SimpleNamespace(name=a, orcid=None)
        )
        for a in (authors or [])
    ]
    return SimpleNamespace(
        created_at=created_at,
        ds_meta_data=SimpleNamespace(tags=tags, authors=author_stubs),
    )


def test_recommendation_score_combines_tags_authors_downloads_and_recency():
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    target = _stub_dataset(
        tags="Valorant, Esports, VCT",
        authors=[{"name": "Payán, Pedro", "orcid": "0000-0001-0000-0001"}, {"name": "Jiménez, Raúl"}],
        created_at=now,
    )
    candidate = _stub_dataset(
        tags="valorant, vct, fps",
        authors=[{"name": "P. Payán", "orcid": "0000-0001-0000-0001"}, {"name": "jiménez, raúl"}],
        created_at=now - timedelta(days=30),
    )

    score = DataSetService.calculate_recommendation_score(
        DataSetService,
        target_dataset=target,
        candidate_dataset=candidate,
        downloads_count=10,
        now=now,
    )

    # 2 shared tags (valorant, vct) * 3.0 = 6.0
    # 2 shared authors (1 by ORCID, 1 by normalized name) * 2.0 = 4.0
    # downloads: 1.0 * ln(1 + 10)
    # recency (30 days old with 30-day half-life): 1.0 * (1 / (1 + 30/30)) = 0.5
    expected = 2 * 3.0 + 2 * 2.0 + math.log1p(10) + 0.5
    assert score == pytest.approx(expected)


def test_recommendation_score_allows_candidates_without_shared_tags_or_authors_at_lower_priority():
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    target = _stub_dataset(tags="valorant,esports", authors=["Ada Lovelace"], created_at=now)
    unrelated_recent = _stub_dataset(tags="chess", authors=["Garry Kasparov"], created_at=now)
    unrelated_older = _stub_dataset(
        tags=None,
        authors=[],
        created_at=now - timedelta(days=60),
    )
    related = _stub_dataset(tags="valorant", authors=[], created_at=now - timedelta(days=60))

    score_unrelated_recent = DataSetService.calculate_recommendation_score(
        DataSetService, target, unrelated_recent, downloads_count=5, now=now
    )
    score_unrelated_older = DataSetService.calculate_recommendation_score(
        DataSetService, target, unrelated_older, downloads_count=0, now=now
    )
    score_related = DataSetService.calculate_recommendation_score(
        DataSetService, target, related, downloads_count=0, now=now
    )

    assert score_unrelated_older > 0.0
    assert score_unrelated_recent > score_unrelated_older
    assert score_related > score_unrelated_recent


def test_recommendation_recency_handles_naive_and_missing_dates():
    now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    naive_same_time = datetime(2026, 11, 28, 12, 0)

    assert DataSetService._calculate_recency_factor(None, now=now) == 0.0
    assert DataSetService._calculate_recency_factor(naive_same_time, now=now) == pytest.approx(1.0)
    assert DataSetService._to_utc_timestamp(None) == 0.0


def test_resolve_trending_window_computes_exact_rolling_utc_windows():
    cet_now = datetime(2026, 11, 30, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    naive_now = datetime(2026, 11, 30, 12, 0)

    week_start, week_end = DataSetService._resolve_trending_window("week", now=cet_now)
    month_start, month_end = DataSetService._resolve_trending_window("month", now=naive_now)

    assert week_end == datetime(2026, 11, 30, 12, 0)
    assert week_start == datetime(2026, 11, 23, 12, 0)
    assert week_end.tzinfo is None and week_start.tzinfo is None

    assert month_end == datetime(2026, 11, 30, 12, 0)
    assert month_start == datetime(2026, 10, 31, 12, 0)


def test_get_trending_datasets_validates_metric_period_and_non_positive_limit():
    service = DataSetService()

    with pytest.raises(ValueError, match="metric"):
        service.get_trending_datasets(metric="stars", period="week")

    with pytest.raises(ValueError, match="period"):
        service.get_trending_datasets(metric="downloads", period="year")

    assert service.get_trending_datasets(metric="downloads", period="week", limit=0) == []
    assert service.get_trending_datasets(metric="views", period="month", limit=-2) == []
