"""Repository-level tests for dataset — queries against a real database."""

from datetime import datetime, timedelta, timezone

import pytest

from app.features.auth.repositories import UserRepository
from app.features.dataset.models import PublicationType
from app.features.dataset.repositories import (
    AuthorRepository,
    DataSetRepository,
    DOIMappingRepository,
    DSDownloadRecordRepository,
    DSMetaDataRepository,
    DSViewRecordRepository,
)

pytestmark = pytest.mark.repository


def _make_user(email):
    return UserRepository().create(email=email, password="secret")


def _make_dataset(user, title="Sample dataset", doi=None, created_at=None, authors=None):
    meta = DSMetaDataRepository().create(
        title=title,
        description=f"Description for {title}",
        publication_type=PublicationType.DATA_MANAGEMENT_PLAN,
        dataset_doi=doi,
        tags="tag1,tag2",
    )
    for author_name in authors or []:
        AuthorRepository().create(name=author_name, ds_meta_data_id=meta.id)
    return DataSetRepository().create(
        user_id=user.id,
        ds_meta_data_id=meta.id,
        created_at=created_at or datetime.now(timezone.utc),
    )


def test_get_synchronized_and_unsynchronized_split_on_dataset_doi(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        synced = _make_dataset(owner, title="Synced", doi="10.1234/synced")
        unsynced = _make_dataset(owner, title="Local")
        _make_dataset(other, title="Someone else", doi="10.1234/other")

        repo = DataSetRepository()
        assert [d.id for d in repo.get_synchronized(owner.id)] == [synced.id]
        assert [d.id for d in repo.get_unsynchronized(owner.id)] == [unsynced.id]


def test_get_unsynchronized_dataset_is_scoped_to_owner_and_missing_doi(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        intruder = _make_user("intruder@example.com")
        local = _make_dataset(owner, title="Local")
        synced = _make_dataset(owner, title="Synced", doi="10.1234/synced")

        repo = DataSetRepository()
        assert repo.get_unsynchronized_dataset(owner.id, local.id).id == local.id
        # A published dataset is no longer "unsynchronized"...
        assert repo.get_unsynchronized_dataset(owner.id, synced.id) is None
        # ...and another user must not reach it either.
        assert repo.get_unsynchronized_dataset(intruder.id, local.id) is None


def test_counts_split_datasets_across_every_user(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        _make_dataset(owner, title="A", doi="10.1234/a")
        _make_dataset(other, title="B", doi="10.1234/b")
        _make_dataset(owner, title="C")

        repo = DataSetRepository()
        assert repo.count_synchronized_datasets() == 2
        assert repo.count_unsynchronized_datasets() == 1
        assert repo.count_for_user(owner.id) == 2
        assert repo.count_for_user(other.id) == 1


def test_paginate_for_user_returns_newest_first_and_respects_page_size(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        other = _make_user("other@example.com")
        base = datetime(2024, 1, 1, tzinfo=timezone.utc)
        oldest = _make_dataset(owner, title="Oldest", created_at=base)
        middle = _make_dataset(owner, title="Middle", created_at=base + timedelta(days=1))
        newest = _make_dataset(owner, title="Newest", created_at=base + timedelta(days=2))
        _make_dataset(other, title="Not mine", created_at=base + timedelta(days=3))

        page = DataSetRepository().paginate_for_user(owner.id, page=1, per_page=2)
        assert page.total == 3
        assert [d.id for d in page.items] == [newest.id, middle.id]

        second = DataSetRepository().paginate_for_user(owner.id, page=2, per_page=2)
        assert [d.id for d in second.items] == [oldest.id]


def test_latest_synchronized_caps_the_result_at_five_newest(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        synced_ids = [_make_dataset(owner, title=f"Synced {i}", doi=f"10.1234/s{i}").id for i in range(7)]
        _make_dataset(owner, title="Local")

        latest = DataSetRepository().latest_synchronized()
        assert [d.id for d in latest] == sorted(synced_ids, reverse=True)[:5]


def test_filter_by_doi_finds_metadata_or_returns_none(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Published", doi="10.1234/published")

        repo = DSMetaDataRepository()
        found = repo.filter_by_doi("10.1234/published")
        assert found is not None
        assert found.id == dataset.ds_meta_data_id
        assert found.title == "Published"
        assert repo.filter_by_doi("10.1234/nope") is None


def test_doi_mapping_resolves_old_doi_to_the_new_row(test_app, clean_database):
    with test_app.app_context():
        repo = DOIMappingRepository()
        repo.create(dataset_doi_old="10.1234/old", dataset_doi_new="10.5678/new")

        mapping = repo.get_new_doi("10.1234/old")
        assert mapping is not None
        assert mapping.dataset_doi_new == "10.5678/new"
        assert repo.get_new_doi("10.5678/new") is None


def test_download_records_are_looked_up_by_user_dataset_and_cookie(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Downloadable")

        repo = DSDownloadRecordRepository()
        assert repo.total_dataset_downloads() == 0

        record = repo.create(
            user_id=owner.id,
            dataset_id=dataset.id,
            download_date=datetime.now(timezone.utc),
            download_cookie="cookie-a",
        )

        assert repo.find_by_user_dataset_cookie(owner.id, dataset.id, "cookie-a") is not None
        assert repo.find_by_user_dataset_cookie(owner.id, dataset.id, "cookie-b") is None
        assert repo.find_by_user_dataset_cookie(None, dataset.id, "cookie-a") is None
        assert repo.total_dataset_downloads() == 1

        repo.create(
            user_id=owner.id,
            dataset_id=dataset.id,
            download_date=datetime.now(timezone.utc),
            download_cookie="cookie-b",
        )
        assert repo.total_dataset_downloads() == 2

        # Deleting a row lowers the count even though the highest id survives.
        repo.delete(record.id)
        assert repo.total_dataset_downloads() == 1


def test_total_dataset_views_tracks_created_records(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        dataset = _make_dataset(owner, title="Viewable")

        repo = DSViewRecordRepository()
        assert repo.total_dataset_views() == 0

        records = [
            repo.create(
                user_id=owner.id,
                dataset_id=dataset.id,
                view_date=datetime.now(timezone.utc),
                view_cookie=cookie,
            )
            for cookie in ("cookie-a", "cookie-b")
        ]

        assert repo.total_dataset_views() == 2

        # Deleting a row lowers the count even though the highest id survives.
        repo.delete(records[0].id)
        assert repo.total_dataset_views() == 1


def test_get_synchronized_excluding_omits_target_and_unpublished_datasets(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        target = _make_dataset(owner, title="Target", doi="10.1234/target")
        published_a = _make_dataset(owner, title="Published A", doi="10.1234/a")
        published_b = _make_dataset(owner, title="Published B", doi="10.1234/b")
        _make_dataset(owner, title="Draft without DOI", doi=None)

        candidates = DataSetRepository().get_synchronized_excluding(target.id)
        assert {d.id for d in candidates} == {published_a.id, published_b.id}


def test_count_downloads_by_dataset_ids_aggregates_per_dataset(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("owner@example.com")
        ds1 = _make_dataset(owner, title="DS1", doi="10.1234/1")
        ds2 = _make_dataset(owner, title="DS2", doi="10.1234/2")
        ds3 = _make_dataset(owner, title="DS3", doi="10.1234/3")

        repo = DSDownloadRecordRepository()
        for cookie in ("c1", "c2", "c3"):
            repo.create(
                user_id=owner.id,
                dataset_id=ds1.id,
                download_date=datetime.now(timezone.utc),
                download_cookie=cookie,
            )
        repo.create(
            user_id=owner.id,
            dataset_id=ds2.id,
            download_date=datetime.now(timezone.utc),
            download_cookie="c1",
        )

        counts = repo.count_downloads_by_dataset_ids([ds1.id, ds2.id, ds3.id])
        assert counts == {ds1.id: 3, ds2.id: 1}
        assert repo.count_downloads_by_dataset_ids([]) == {}


def _seed_events(repo_cls, date_field, dataset, dates, user_id=None):
    repo = repo_cls()
    cookie_field = "download_cookie" if date_field == "download_date" else "view_cookie"
    for idx, event_dt in enumerate(dates):
        repo.create(
            user_id=user_id,
            dataset_id=dataset.id,
            **{date_field: event_dt, cookie_field: f"{date_field}-{dataset.id}-{idx}"},
        )


@pytest.mark.parametrize(
    "repo_cls, date_field",
    [
        (DSDownloadRecordRepository, "download_date"),
        (DSViewRecordRepository, "view_date"),
    ],
)
def test_top_datasets_in_range_filters_boundaries_future_and_unpublished(
    test_app, clean_database, repo_cls, date_field
):
    with test_app.app_context():
        owner = _make_user("trending-repo@example.com")
        now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        start = now - timedelta(days=7)

        ds_in = _make_dataset(owner, title="In Window", doi="10.1234/in", authors=["Ada Lovelace"])
        ds_bounds = _make_dataset(owner, title="Exact Bounds", doi="10.1234/bounds", authors=["Alan Turing"])
        ds_outside = _make_dataset(owner, title="Outside Only", doi="10.1234/out", authors=["Grace Hopper"])
        ds_draft = _make_dataset(owner, title="Draft", doi=None, authors=["Draft Author"])

        _seed_events(repo_cls, date_field, ds_in, [now - timedelta(days=2), now - timedelta(days=4), now])
        # Ambos extremos [start, now] se incluyen; 1s antes o 1s futuro se excluyen.
        _seed_events(
            repo_cls,
            date_field,
            ds_bounds,
            [start - timedelta(seconds=1), start, now, now + timedelta(seconds=1)],
        )
        _seed_events(
            repo_cls,
            date_field,
            ds_outside,
            [start - timedelta(days=1), now + timedelta(days=1)],
        )
        _seed_events(repo_cls, date_field, ds_draft, [now - timedelta(days=1)] * 5)

        ranking = repo_cls().get_top_datasets_in_range(start, now)

        assert ranking == [
            {
                "dataset_id": ds_in.id,
                "title": "In Window",
                "main_author": "Ada Lovelace",
                "total": 3,
                "dataset_doi": "10.1234/in",
            },
            {
                "dataset_id": ds_bounds.id,
                "title": "Exact Bounds",
                "main_author": "Alan Turing",
                "total": 2,
                "dataset_doi": "10.1234/bounds",
            },
        ]


@pytest.mark.parametrize(
    "repo_cls, date_field",
    [
        (DSDownloadRecordRepository, "download_date"),
        (DSViewRecordRepository, "view_date"),
    ],
)
def test_top_datasets_in_range_picks_first_author_without_multiplying_counts(
    test_app, clean_database, repo_cls, date_field
):
    with test_app.app_context():
        owner = _make_user("authors-repo@example.com")
        now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        start = now - timedelta(days=30)

        ds_multi = _make_dataset(
            owner,
            title="Multi Author",
            doi="10.1234/multi",
            authors=["Primary, Author", "Secondary, Author", "Third, Author"],
        )
        ds_none = _make_dataset(owner, title="No Author", doi="10.1234/noauth", authors=[])

        _seed_events(repo_cls, date_field, ds_multi, [now - timedelta(days=1), now - timedelta(days=10)])
        _seed_events(repo_cls, date_field, ds_none, [now - timedelta(days=5)])

        ranking = repo_cls().get_top_datasets_in_range(start, now)

        assert ranking == [
            {
                "dataset_id": ds_multi.id,
                "title": "Multi Author",
                "main_author": "Primary, Author",
                "total": 2,
                "dataset_doi": "10.1234/multi",
            },
            {
                "dataset_id": ds_none.id,
                "title": "No Author",
                "main_author": None,
                "total": 1,
                "dataset_doi": "10.1234/noauth",
            },
        ]


def test_top_datasets_in_range_handles_ties_limits_and_invalid_ranges(test_app, clean_database):
    with test_app.app_context():
        owner = _make_user("ties@example.com")
        now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
        start = now - timedelta(days=7)

        repo = DSDownloadRecordRepository()
        assert repo.get_top_datasets_in_range(start, now) == []

        ds_older = _make_dataset(owner, title="Older Tie", doi="10.1234/t1", created_at=now - timedelta(days=5))
        ds_newer_a = _make_dataset(owner, title="Newer A", doi="10.1234/t2", created_at=now - timedelta(days=1))
        ds_newer_b = _make_dataset(owner, title="Newer B", doi="10.1234/t3", created_at=now - timedelta(days=1))

        for ds in (ds_older, ds_newer_a, ds_newer_b):
            _seed_events(DSDownloadRecordRepository, "download_date", ds, [now - timedelta(hours=2), now])

        # Empate en total=2: primero los más recientes (created_at DESC), y a igual fecha menor id.
        all_rows = repo.get_top_datasets_in_range(start, now)
        assert [row["dataset_id"] for row in all_rows] == [ds_newer_a.id, ds_newer_b.id, ds_older.id]

        top_two = repo.get_top_datasets_in_range(start, now, limit=2)
        assert [row["dataset_id"] for row in top_two] == [ds_newer_a.id, ds_newer_b.id]

        assert repo.get_top_datasets_in_range(start, now, limit=0) == []
        assert repo.get_top_datasets_in_range(now, start) == []
