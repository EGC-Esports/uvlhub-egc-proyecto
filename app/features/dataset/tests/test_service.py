"""Service-level tests for dataset — orchestration on top of a real database."""

import os
import shutil
from datetime import datetime, timedelta, timezone
from io import BytesIO
from zipfile import ZipFile

import pytest
from werkzeug.datastructures import FileStorage

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import (
    AuthorRepository,
    DataSetRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)
from app.features.dataset.services import (
    DataSetService,
    DOIMappingService,
    DSDownloadRecordService,
    DSMetaDataService,
    DSViewRecordService,
)

pytestmark = pytest.mark.service


def _make_user(email):
    return UserRepository().create(email=email, password="secret")


def _make_dataset(user, title="Sample dataset", doi=None, tags="tag1,tag2", authors=None, created_at=None):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
        tags=tags,
    )
    for author_name in authors or []:
        AuthorRepository().create(name=author_name, ds_meta_data_id=meta.id)
    return DataSetRepository().create(
        user_id=user.id,
        ds_meta_data_id=meta.id,
        created_at=created_at or datetime.now(timezone.utc),
    )


def _uvl_upload(filename, content=b"features\n\tRoot\n"):
    return FileStorage(stream=BytesIO(content), filename=filename, content_type="text/plain")


def test_synchronized_lookups_are_delegated_and_scoped_to_the_user(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        synced = _make_dataset(owner, title="Synced", doi="10.1234/synced")
        local = _make_dataset(owner, title="Local")
        theirs = _make_dataset(other, title="Theirs", doi="10.1234/theirs")

        service = DataSetService()
        assert [d.id for d in service.get_synchronized(owner.id)] == [synced.id]
        assert [d.id for d in service.get_unsynchronized(owner.id)] == [local.id]
        assert service.get_unsynchronized_dataset(owner.id, local.id).id == local.id
        assert service.count_synchronized_datasets() == 2
        assert {d.id for d in service.latest_synchronized()} == {synced.id, theirs.id}


def test_counts_reflect_the_rows_actually_persisted(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Counted")
        AuthorRepository().create(name="Ada Lovelace", ds_meta_data_id=dataset.ds_meta_data_id)
        AuthorRepository().create(name="Alan Turing", ds_meta_data_id=dataset.ds_meta_data_id)

        service = DataSetService()
        assert service.count_authors() == 2
        assert service.count_dsmetadata() == 1
        assert service.count() == 1


def test_get_uvlhub_doi_builds_a_url_from_the_configured_domain(test_app, clean_database, monkeypatch):
    monkeypatch.setenv("DOMAIN", "uvlhub.test")
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published")

        assert DataSetService().get_uvlhub_doi(dataset) == "http://uvlhub.test/doi/10.1234/published"


def test_dsmetadata_service_updates_and_finds_by_doi(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Draft")

        service = DSMetaDataService()
        assert service.filter_by_doi("10.1234/minted") is None

        service.update(dataset.ds_meta_data_id, dataset_doi="10.1234/minted", deposition_id=99)

        found = service.filter_by_doi("10.1234/minted")
        assert found is not None
        assert found.id == dataset.ds_meta_data_id
        assert found.deposition_id == 99


def test_doi_mapping_service_unwraps_the_new_doi(test_app, clean_database):
    with test_app.app_context():
        service = DOIMappingService()
        service.create(dataset_doi_old="10.1234/old", dataset_doi_new="10.5678/new")

        assert service.get_new_doi("10.1234/old") == "10.5678/new"
        assert service.get_new_doi("10.1234/unknown") is None


def test_record_download_is_recorded_once_per_cookie(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Downloadable")

        service = DSDownloadRecordService()
        service.record_download(owner, dataset.id, "cookie-a")
        service.record_download(owner, dataset.id, "cookie-a")
        assert service.count() == 1

        service.record_download(owner, dataset.id, "cookie-b")
        assert service.count() == 2


def test_create_cookie_registers_a_single_view_per_cookie(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Viewable")

        service = DSViewRecordService()
        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=abc-123"}):
            assert service.create_cookie(dataset) == "abc-123"
            assert service.count() == 1

            # Same visitor, same cookie: no duplicate row.
            assert service.create_cookie(dataset) == "abc-123"
            assert service.count() == 1

        with test_app.test_request_context("/", headers={"Cookie": "view_cookie=def-456"}):
            service.create_cookie(dataset)
            assert service.count() == 2


def test_save_temp_uvl_rejects_files_that_are_not_uvl(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        result = DataSetService().save_temp_uvl(_uvl_upload("notes.txt"), owner)

        assert result["status"] == "error"
        assert result["code"] == 400
        assert result["message"] == "No valid file"
        assert not os.path.isdir(owner.temp_folder())


def test_save_temp_uvl_disambiguates_repeated_filenames(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()

        first = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)
        second = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)
        third = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)

        assert first["filename"] == "model.uvl"
        assert second["filename"] == "model (1).uvl"
        assert third["filename"] == "model (2).uvl"
        assert sorted(os.listdir(owner.temp_folder())) == ["model (1).uvl", "model (2).uvl", "model.uvl"]


def test_delete_temp_file_removes_an_uploaded_file(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        service = DataSetService()

        saved = service.save_temp_uvl(_uvl_upload("model.uvl"), owner)
        assert os.path.exists(os.path.join(owner.temp_folder(), saved["filename"]))

        deleted = service.delete_temp_file(saved["filename"], owner)
        assert deleted["code"] == 200
        assert not os.path.exists(os.path.join(owner.temp_folder(), saved["filename"]))

        # Deleting the same file twice, or passing no filename at all, is an error.
        assert service.delete_temp_file(saved["filename"], owner)["code"] == 404
        assert service.delete_temp_file("", owner)["code"] == 400


def test_build_download_archive_zips_the_dataset_upload_folder(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Zippable")
        source_dir = tmp_path / "uploads" / f"user_{owner.id}" / f"dataset_{dataset.id}"
        source_dir.mkdir(parents=True)
        (source_dir / "file1.uvl").write_text("features\n\tRoot\n")

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)

        assert zip_name == f"dataset_{dataset.id}.zip"
        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert archive.namelist() == [f"dataset_{dataset.id}/file1.uvl"]
            assert archive.read(f"dataset_{dataset.id}/file1.uvl") == b"features\n\tRoot\n"
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_build_download_archive_yields_an_empty_zip_when_nothing_was_uploaded(
    test_app, clean_database, monkeypatch, tmp_path
):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Empty")

        tmp_dir, zip_name = DataSetService().build_download_archive(dataset)
        with ZipFile(os.path.join(tmp_dir, zip_name)) as archive:
            assert archive.namelist() == []
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _seed_downloads(dataset, count):
    repo = DSDownloadRecordRepository()
    for i in range(count):
        repo.create(
            user_id=None,
            dataset_id=dataset.id,
            download_date=datetime.now(timezone.utc),
            download_cookie=f"cookie-{dataset.id}-{i}",
        )


def test_get_recommendations_orders_known_seeded_datasets_by_score(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("recommender@example.com")
        now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)

        target = _make_dataset(
            owner,
            title="Feature Models for Software Product Lines",
            doi="10.1234/target",
            tags="spl, uvl, variability",
            authors=["Lovelace, Ada", "Turing, Alan"],
            created_at=now,
        )

        # 1st expected: 2 shared tags (6.0) + 1 shared author (2.0) + 5 downloads (~1.79) + fresh (1.0) = ~10.79
        top_match = _make_dataset(
            owner,
            title="Variability Models for Mobile Apps",
            doi="10.1234/top",
            tags="spl, variability, mobile",
            authors=["Lovelace, Ada"],
            created_at=now,
        )
        _seed_downloads(top_match, 5)

        # 2nd expected: 1 shared tag (3.0) + 1 shared author (2.0) + 10 downloads (~2.40) + 30d old (0.5) = ~7.90
        second_match = _make_dataset(
            owner,
            title="SPL Datasets from Industry",
            doi="10.1234/second",
            tags="spl, industry",
            authors=["Turing, Alan"],
            created_at=now - timedelta(days=30),
        )
        _seed_downloads(second_match, 10)

        # 3rd expected: 1 shared tag (3.0) + 0 authors + 20 downloads (~3.04) + 30d old (0.5) = ~6.54
        third_popular = _make_dataset(
            owner,
            title="Popular UVL Benchmark",
            doi="10.1234/third",
            tags="uvl",
            authors=["Hopper, Grace"],
            created_at=now - timedelta(days=30),
        )
        _seed_downloads(third_popular, 20)

        # 4th expected: 1 shared tag (3.0) + 0 authors + 0 downloads + 10d old (0.75) = 3.75
        fourth_recent = _make_dataset(
            owner,
            title="Recent UVL Case Study",
            doi="10.1234/fourth",
            tags="uvl",
            authors=["Dijkstra, Edsger"],
            created_at=now - timedelta(days=10),
        )

        # 5th expected: 1 shared tag (3.0) + 0 authors + 0 downloads + 90d old (0.25) = 3.25
        fifth_older = _make_dataset(
            owner,
            title="Historical UVL Archive",
            doi="10.1234/fifth",
            tags="uvl",
            authors=["Dijkstra, Edsger"],
            created_at=now - timedelta(days=90),
        )

        # 6th expected (fallback without shared tags or authors): 0 + 0 + 2 downloads (~1.10) + fresh (1.0) = ~2.10
        sixth_unrelated = _make_dataset(
            owner,
            title="Unrelated Chess Openings",
            doi="10.1234/sixth",
            tags="chess, boardgames",
            authors=["Kasparov, Garry"],
            created_at=now,
        )
        _seed_downloads(sixth_unrelated, 2)

        # Unpublished draft despite identical tags and authors: must never appear
        _make_dataset(
            owner,
            title="Unpublished Twin Draft",
            doi=None,
            tags="spl, uvl, variability",
            authors=["Lovelace, Ada", "Turing, Alan"],
            created_at=now,
        )

        service = DataSetService()

        # Default limit (5) excludes the 6th lowest-scoring dataset, unpublished draft, and target itself
        top_five = service.get_recommendations(target, now=now)
        assert [d.id for d in top_five] == [
            top_match.id,
            second_match.id,
            third_popular.id,
            fourth_recent.id,
            fifth_older.id,
        ]
        assert target.id not in [d.id for d in top_five]

        # With limit=10, the unrelated published dataset appears in 6th place as fallback
        all_ranked = service.get_recommendations(target, limit=10, now=now)
        assert [d.id for d in all_ranked] == [
            top_match.id,
            second_match.id,
            third_popular.id,
            fourth_recent.id,
            fifth_older.id,
            sixth_unrelated.id,
        ]

        # Custom limit=2 returns only top 2
        assert [d.id for d in service.get_recommendations(target, limit=2, now=now)] == [
            top_match.id,
            second_match.id,
        ]


def test_get_recommendations_handles_empty_or_non_positive_limits(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("alone@example.com")
        only_dataset = _make_dataset(owner, title="Only One", doi="10.1234/only")

        service = DataSetService()
        assert service.get_recommendations(only_dataset) == []
        assert service.get_recommendations(only_dataset, limit=0) == []
        assert service.get_recommendations(None) == []


def _seed_downloads_at(dataset, dates):
    repo = DSDownloadRecordRepository()
    for idx, dt in enumerate(dates):
        repo.create(
            user_id=None,
            dataset_id=dataset.id,
            download_date=dt,
            download_cookie=f"dl-{dataset.id}-{idx}",
        )


def _seed_views_at(dataset, dates):
    repo = DSViewRecordRepository()
    for idx, dt in enumerate(dates):
        repo.create(
            user_id=None,
            dataset_id=dataset.id,
            view_date=dt,
            view_cookie=f"vw-{dataset.id}-{idx}",
        )


def test_get_trending_datasets_ranks_all_metric_and_period_combinations(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("trending-svc@example.com")
        now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)

        ds_alpha = _make_dataset(
            owner,
            title="Alpha Week Downloads",
            doi="10.1234/alpha",
            authors=["Alpha, Main", "Alpha, Second"],
            created_at=now - timedelta(days=3),
        )
        ds_beta = _make_dataset(
            owner,
            title="Beta Month Leader",
            doi="10.1234/beta",
            authors=["Beta, Main"],
            created_at=now - timedelta(days=10),
        )
        ds_gamma = _make_dataset(
            owner,
            title="Gamma Boundary",
            doi="10.1234/gamma",
            authors=[],
            created_at=now - timedelta(days=1),
        )
        ds_old = _make_dataset(
            owner,
            title="Old Only",
            doi="10.1234/old",
            authors=["Old, Author"],
            created_at=now - timedelta(days=60),
        )
        ds_draft = _make_dataset(
            owner,
            title="Unpublished Draft",
            doi=None,
            authors=["Draft, Author"],
            created_at=now,
        )

        # Descargas:
        # - alpha: 4 en 7d (+1 a los 20d = 5 en 30d) + 2 a los 35d (fuera)
        _seed_downloads_at(
            ds_alpha,
            [
                now - timedelta(days=1),
                now - timedelta(days=2),
                now - timedelta(days=3),
                now - timedelta(days=6),
                now - timedelta(days=20),
                now - timedelta(days=35),
                now - timedelta(days=40),
            ],
        )
        # - beta: 1 en 7d (+5 a los 15d = 6 en 30d)
        _seed_downloads_at(
            ds_beta,
            [now - timedelta(days=2)] + [now - timedelta(days=15)] * 5,
        )
        # - gamma: 2 exactamente en los límites [now-7d, now] + 1 futura excluida
        _seed_downloads_at(
            ds_gamma,
            [now - timedelta(days=7), now, now + timedelta(seconds=1)],
        )
        _seed_downloads_at(ds_old, [now - timedelta(days=31)] * 8)
        _seed_downloads_at(ds_draft, [now - timedelta(hours=1)] * 10)

        # Visualizaciones:
        # - beta: 5 en 7d (+3 a los 25d = 8 en 30d) + 4 a los 31d (fuera)
        _seed_views_at(
            ds_beta,
            [now - timedelta(days=1)] * 5 + [now - timedelta(days=25)] * 3 + [now - timedelta(days=31)] * 4,
        )
        # - alpha: 2 en 7d (+4 a los 29d = 6 en 30d)
        _seed_views_at(
            ds_alpha,
            [now - timedelta(days=3), now - timedelta(days=4)] + [now - timedelta(days=29)] * 4,
        )
        # - gamma: 0 en 7d, 3 exactamente en now-30d (límite 30d) + 1 futura excluida
        _seed_views_at(
            ds_gamma,
            [now - timedelta(days=30)] * 3 + [now + timedelta(minutes=5)],
        )
        _seed_views_at(ds_old, [now - timedelta(days=45)] * 9)
        _seed_views_at(ds_draft, [now - timedelta(hours=1)] * 10)

        service = DataSetService()

        downloads_week = service.get_trending_datasets(metric="downloads", period="week", now=now)
        assert [(d["dataset_id"], d["main_author"], d["total"]) for d in downloads_week] == [
            (ds_alpha.id, "Alpha, Main", 4),
            (ds_gamma.id, None, 2),
            (ds_beta.id, "Beta, Main", 1),
        ]

        downloads_month = service.get_trending_datasets(metric="downloads", period="month", now=now)
        assert [(d["dataset_id"], d["title"], d["total"]) for d in downloads_month] == [
            (ds_beta.id, "Beta Month Leader", 6),
            (ds_alpha.id, "Alpha Week Downloads", 5),
            (ds_gamma.id, "Gamma Boundary", 2),
        ]

        views_week = service.get_trending_datasets(metric="views", period="week", now=now)
        assert [(d["dataset_id"], d["main_author"], d["total"]) for d in views_week] == [
            (ds_beta.id, "Beta, Main", 5),
            (ds_alpha.id, "Alpha, Main", 2),
        ]

        views_month = service.get_trending_datasets(metric="views", period="month", now=now)
        assert [(d["dataset_id"], d["main_author"], d["total"]) for d in views_month] == [
            (ds_beta.id, "Beta, Main", 8),
            (ds_alpha.id, "Alpha, Main", 6),
            (ds_gamma.id, None, 3),
        ]


def test_get_trending_datasets_applies_default_limit_five_and_supports_unbounded(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("limit-svc@example.com")
        now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)

        datasets = []
        for rank in range(1, 7):
            ds = _make_dataset(
                owner,
                title=f"Ranked {rank}",
                doi=f"10.1234/rank-{rank}",
                authors=[f"Author {rank}"],
                created_at=now - timedelta(days=rank),
            )
            _seed_downloads_at(ds, [now - timedelta(hours=1)] * (7 - rank))
            datasets.append(ds)

        service = DataSetService()

        default_top = service.get_trending_datasets(metric="downloads", period="week", now=now)
        assert len(default_top) == 5
        assert [row["dataset_id"] for row in default_top] == [ds.id for ds in datasets[:5]]

        all_ranked = service.get_trending_datasets(metric="downloads", period="week", limit=None, now=now)
        assert len(all_ranked) == 6
        assert [row["dataset_id"] for row in all_ranked] == [ds.id for ds in datasets]


def test_get_trending_datasets_handles_empty_period_ties_and_non_utc_now(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("empty-tie@example.com")
        utc_now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        cet_now = datetime(2026, 11, 30, 14, 0, tzinfo=timezone(timedelta(hours=2)))

        ds_old = _make_dataset(owner, title="Expired", doi="10.1234/exp", authors=["Old"])
        _seed_downloads_at(ds_old, [utc_now - timedelta(days=31)])
        _seed_views_at(ds_old, [utc_now - timedelta(days=31)])

        service = DataSetService()
        assert service.get_trending_datasets("downloads", "week", now=cet_now) == []
        assert service.get_trending_datasets("views", "month", now=cet_now) == []

        ds_first = _make_dataset(owner, title="Tie First", doi="10.1234/tf", created_at=utc_now - timedelta(days=1))
        ds_second = _make_dataset(owner, title="Tie Second", doi="10.1234/ts", created_at=utc_now - timedelta(days=2))
        _seed_views_at(ds_first, [utc_now - timedelta(hours=1), utc_now])
        _seed_views_at(ds_second, [utc_now - timedelta(hours=1), utc_now])

        tied = service.get_trending_datasets("views", "week", now=cet_now)
        assert [row["dataset_id"] for row in tied] == [ds_first.id, ds_second.id]


def test_save_temp_file_dispatches_by_dataset_type_and_preserves_uvl(test_app, clean_database, monkeypatch, tmp_path):
    monkeypatch.setenv("WORKING_DIR", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    with test_app.app_context():
        owner = _make_user("dispatch@example.com")
        service = DataSetService()

        uvl_res = service.save_temp_file(_uvl_upload("model.uvl"), owner, dataset_type="uvl")
        assert uvl_res["code"] == 200
        assert uvl_res["filename"] == "model.uvl"

        csv_as_uvl = service.save_temp_file(_uvl_upload("matches.csv", b"a;b\n1;2\n"), owner, dataset_type="uvl")
        assert csv_as_uvl["code"] == 400
        assert csv_as_uvl["message"] == "No valid file"

        invalid_type = service.save_temp_file(_uvl_upload("model.uvl"), owner, dataset_type="unknown")
        assert invalid_type["code"] == 400

        traversal_del = service.delete_temp_file("../model.uvl", owner)
        assert traversal_del["code"] == 400
        assert traversal_del["error"] == "Error: invalid filename"
