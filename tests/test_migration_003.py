"""Tests for the 003 dataset-table migration."""

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


@pytest.fixture
def migration_database():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()

    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table("ds_meta_data", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table(
        "data_set",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id"), nullable=False),
        sa.Column("ds_meta_data_id", sa.Integer, sa.ForeignKey("ds_meta_data.id"), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    sa.Table(
        "feature_model",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("data_set_id", sa.Integer, sa.ForeignKey("data_set.id"), nullable=False),
    )
    sa.Table(
        "ds_download_record",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("dataset_id", sa.Integer, sa.ForeignKey("data_set.id")),
    )
    sa.Table(
        "ds_view_record",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("dataset_id", sa.Integer, sa.ForeignKey("data_set.id")),
    )
    metadata.create_all(engine)

    with engine.begin() as connection:
        connection.execute(sa.text('INSERT INTO "user" (id) VALUES (1)'))
        connection.execute(sa.text("INSERT INTO ds_meta_data (id) VALUES (1)"))
        connection.execute(
            sa.text(
                "INSERT INTO data_set (id, user_id, ds_meta_data_id, created_at) "
                "VALUES (7, 1, 1, '2026-01-01 00:00:00')"
            )
        )
        connection.execute(sa.text("INSERT INTO feature_model (id, data_set_id) VALUES (8, 7)"))
        connection.execute(sa.text("INSERT INTO ds_download_record (id, dataset_id) VALUES (9, 7)"))
        connection.execute(sa.text("INSERT INTO ds_view_record (id, dataset_id) VALUES (10, 7)"))

    yield engine
    engine.dispose()


def _migration():
    path = Path(__file__).parents[1] / "migrations" / "versions" / "003.py"
    spec = importlib.util.spec_from_file_location("migration_003", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


def _run_migration(connection, operation):
    context = MigrationContext.configure(connection)
    with Operations.context(context):
        operation()


def _foreign_key_target(engine, table_name, constrained_column):
    inspector = sa.inspect(engine)
    foreign_key = next(
        foreign_key
        for foreign_key in inspector.get_foreign_keys(table_name)
        if constrained_column in foreign_key["constrained_columns"]
    )
    return foreign_key["referred_table"]


def test_upgrade_renames_uvl_table_and_preserves_existing_references(migration_database):
    migration = _migration()
    with migration_database.begin() as connection:
        _run_migration(connection, migration.upgrade)

    inspector = sa.inspect(migration_database)
    table_names = inspector.get_table_names()
    assert "uvl_dataset" in table_names
    assert "data_set" not in table_names
    assert "esports_dataset" in table_names

    with migration_database.connect() as connection:
        assert connection.scalar(sa.text("SELECT id FROM uvl_dataset")) == 7
        assert connection.scalar(sa.text("SELECT data_set_id FROM feature_model")) == 7
        assert connection.scalar(sa.text("SELECT dataset_id FROM ds_download_record")) == 7
        assert connection.scalar(sa.text("SELECT dataset_id FROM ds_view_record")) == 7

    for table_name, column_name in (
        ("feature_model", "data_set_id"),
        ("ds_download_record", "dataset_id"),
        ("ds_view_record", "dataset_id"),
    ):
        assert _foreign_key_target(migration_database, table_name, column_name) == "uvl_dataset"

    esports_columns = {column["name"] for column in inspector.get_columns("esports_dataset")}
    assert {
        "id",
        "user_id",
        "ds_meta_data_id",
        "created_at",
        "match_date",
        "event_name",
        "event_stage",
        "team1",
        "team2",
        "team1_map_score",
        "team2_map_score",
        "map",
        "winner",
        "team1_total_rounds",
        "team2_total_rounds",
        "player_name",
        "player_team",
        "agent",
        "acs",
        "kills",
        "deaths",
        "assists",
        "adr",
        "hs_percent",
        "first_kills",
        "first_deaths",
        "plants",
        "defuses",
    }.issubset(esports_columns)
    assert _foreign_key_target(migration_database, "esports_dataset", "user_id") == "user"
    assert _foreign_key_target(migration_database, "esports_dataset", "ds_meta_data_id") == "ds_meta_data"


def test_downgrade_removes_esports_table_and_restores_legacy_table(migration_database):
    migration = _migration()
    with migration_database.begin() as connection:
        _run_migration(connection, migration.upgrade)
        _run_migration(connection, migration.downgrade)

    inspector = sa.inspect(migration_database)
    table_names = inspector.get_table_names()
    assert "data_set" in table_names
    assert "uvl_dataset" not in table_names
    assert "esports_dataset" not in table_names

    with migration_database.connect() as connection:
        assert connection.scalar(sa.text("SELECT id FROM data_set")) == 7
        assert connection.scalar(sa.text("SELECT data_set_id FROM feature_model")) == 7

    for table_name, column_name in (
        ("feature_model", "data_set_id"),
        ("ds_download_record", "dataset_id"),
        ("ds_view_record", "dataset_id"),
    ):
        assert _foreign_key_target(migration_database, table_name, column_name) == "data_set"
