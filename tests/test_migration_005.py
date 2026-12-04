"""Tests for the 005 STI & Hubfile.dataset_id migration (upgrade and non-destructive downgrade)."""

import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask import Flask
from flask_migrate import Migrate

from app import db

pytestmark = pytest.mark.unit


@pytest.fixture
def db_at_004():
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    sa.Table("user", metadata, sa.Column("id", sa.Integer, primary_key=True))
    sa.Table(
        "user_session",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("revoked_at", sa.DateTime, nullable=True),
    )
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
        "file",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("checksum", sa.String(120), nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("feature_model_id", sa.Integer, sa.ForeignKey("feature_model.id"), nullable=False),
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

    with engine.begin() as conn:
        conn.execute(sa.text('INSERT INTO "user" (id) VALUES (1)'))
        conn.execute(sa.text("INSERT INTO user_session (id, revoked_at) VALUES (50, '2026-01-01 12:00:00')"))
        conn.execute(sa.text("INSERT INTO ds_meta_data (id) VALUES (1), (2)"))
        conn.execute(
            sa.text(
                "INSERT INTO data_set (id, user_id, ds_meta_data_id, created_at) "
                "VALUES (7, 1, 1, '2026-01-01 00:00:00')"
            )
        )
        conn.execute(sa.text("INSERT INTO feature_model (id, data_set_id) VALUES (8, 7)"))
        conn.execute(
            sa.text("INSERT INTO file (id, name, checksum, size, feature_model_id) VALUES (9, 'f1.uvl', 'abc', 100, 8)")
        )
        conn.execute(sa.text("INSERT INTO ds_download_record (id, dataset_id) VALUES (10, 7)"))
        conn.execute(sa.text("INSERT INTO ds_view_record (id, dataset_id) VALUES (11, 7)"))
    yield engine
    engine.dispose()


def _migration_005():
    path = Path(__file__).parents[1] / "migrations" / "versions" / "005.py"
    spec = importlib.util.spec_from_file_location("migration_005", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_op(conn, op_fn):
    ctx = MigrationContext.configure(conn)
    with Operations.context(ctx):
        op_fn()


def test_upgrade_005_preserves_uvl_and_supports_esports_files(db_at_004):
    mig = _migration_005()
    with db_at_004.begin() as conn:
        _run_op(conn, mig.upgrade)

    insp = sa.inspect(db_at_004)
    ds_cols = {c["name"]: c for c in insp.get_columns("data_set")}
    file_cols = {c["name"]: c for c in insp.get_columns("file")}
    session_cols = {c["name"]: c for c in insp.get_columns("user_session")}
    assert "dataset_type" in ds_cols
    assert "dataset_id" in file_cols
    assert "revoked_at" in session_cols
    assert file_cols["feature_model_id"]["nullable"] is True
    assert any(fk["referred_table"] == "data_set" for fk in insp.get_foreign_keys("file"))

    with db_at_004.begin() as conn:
        assert conn.scalar(sa.text("SELECT dataset_type FROM data_set WHERE id = 7")) == "uvl"
        assert conn.scalar(sa.text("SELECT revoked_at FROM user_session WHERE id = 50")) is not None
        conn.execute(
            sa.text(
                "INSERT INTO data_set (id, user_id, ds_meta_data_id, created_at, dataset_type) "
                "VALUES (12, 1, 2, '2026-01-02 00:00:00', 'esports')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO file (id, name, checksum, size, feature_model_id, dataset_id) "
                "VALUES (13, 'valorant.csv', 'def', 200, NULL, 12)"
            )
        )
        with pytest.raises(sa.exc.IntegrityError):
            conn.execute(
                sa.text(
                    "INSERT INTO file (id, name, checksum, size, feature_model_id, dataset_id) "
                    "VALUES (14, 'orphan.csv', 'xyz', 10, NULL, NULL)"
                )
            )
        with pytest.raises(sa.exc.IntegrityError):
            conn.execute(
                sa.text(
                    "INSERT INTO file (id, name, checksum, size, feature_model_id, dataset_id) "
                    "VALUES (15, 'dual.csv', 'xyz', 10, 8, 12)"
                )
            )


def test_downgrade_005_to_004_succeeds_without_data_loss_when_only_uvl_exists(db_at_004):
    mig = _migration_005()
    with db_at_004.begin() as conn:
        _run_op(conn, mig.upgrade)
        _run_op(conn, mig.downgrade)

    insp = sa.inspect(db_at_004)
    assert "dataset_type" not in {c["name"] for c in insp.get_columns("data_set")}
    assert "dataset_id" not in {c["name"] for c in insp.get_columns("file")}
    assert {c["name"]: c for c in insp.get_columns("file")}["feature_model_id"]["nullable"] is False
    assert "revoked_at" in {c["name"] for c in insp.get_columns("user_session")}

    with db_at_004.connect() as conn:
        assert conn.scalar(sa.text("SELECT id FROM data_set WHERE id = 7")) == 7
        assert conn.scalar(sa.text("SELECT id FROM file WHERE id = 9")) == 9
        assert conn.scalar(sa.text("SELECT id FROM ds_download_record WHERE id = 10")) == 10
        assert conn.scalar(sa.text("SELECT id FROM ds_view_record WHERE id = 11")) == 11
        assert conn.scalar(sa.text("SELECT id FROM user_session WHERE id = 50")) == 50
        assert conn.scalar(sa.text("SELECT revoked_at FROM user_session WHERE id = 50")) is not None


def test_downgrade_005_refuses_to_delete_esports_data(db_at_004):
    mig = _migration_005()
    with db_at_004.begin() as conn:
        _run_op(conn, mig.upgrade)
        conn.execute(
            sa.text(
                "INSERT INTO data_set (id, user_id, ds_meta_data_id, created_at, dataset_type) "
                "VALUES (12, 1, 2, '2026-01-02 00:00:00', 'esports')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO file (id, name, checksum, size, feature_model_id, dataset_id) "
                "VALUES (13, 'valorant.csv', 'def', 200, NULL, 12)"
            )
        )

    with db_at_004.begin() as conn:
        with pytest.raises(RuntimeError, match="without data loss"):
            _run_op(conn, mig.downgrade)

    with db_at_004.connect() as conn:
        assert conn.scalar(sa.text("SELECT COUNT(*) FROM data_set WHERE id = 12")) == 1
        assert conn.scalar(sa.text("SELECT COUNT(*) FROM file WHERE id = 13")) == 1


def test_migration_005_clean_db_upgrade_downgrade_and_metadata_match(tmp_path):
    migrations_dir = Path(__file__).parents[1] / "migrations"
    db_path = tmp_path / "clean_migrations.db"

    mig_app = Flask(__name__)
    mig_app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    mig_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(mig_app)
    Migrate(mig_app, db)

    cfg = Config(str(migrations_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(migrations_dir))

    with mig_app.app_context():
        try:
            command.upgrade(cfg, "005")

            with db.engine.connect() as conn:
                mc = MigrationContext.configure(conn)
                diffs = compare_metadata(mc, db.metadata)
            table_diffs = [
                diff
                for diff in diffs
                if any(
                    f"'{tbl}'" in repr(diff) or f'"{tbl}"' in repr(diff)
                    for tbl in ("data_set", "file", "feature_model", "user_session")
                )
            ]
            assert table_diffs == []

            command.downgrade(cfg, "004")
            insp = sa.inspect(db.engine)
            assert "dataset_type" not in {c["name"] for c in insp.get_columns("data_set")}
            assert "dataset_id" not in {c["name"] for c in insp.get_columns("file")}
            assert {c["name"]: c for c in insp.get_columns("file")}["feature_model_id"]["nullable"] is False
            assert "revoked_at" in {c["name"] for c in insp.get_columns("user_session")}

            command.upgrade(cfg, "005")
            insp_up = sa.inspect(db.engine)
            assert "dataset_type" in {c["name"] for c in insp_up.get_columns("data_set")}
            assert "dataset_id" in {c["name"] for c in insp_up.get_columns("file")}
            assert "revoked_at" in {c["name"] for c in insp_up.get_columns("user_session")}
        finally:
            db.engine.dispose()


def test_migration_005_offline_sql_generation_for_mariadb(capsys):
    migrations_dir = Path(__file__).parents[1] / "migrations"

    mig_app = Flask(__name__)
    mig_app.config["SQLALCHEMY_DATABASE_URI"] = "mariadb+pymysql://u:p@localhost:3306/d"
    mig_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(mig_app)
    Migrate(mig_app, db)

    cfg = Config(str(migrations_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(migrations_dir))

    with mig_app.app_context():
        capsys.readouterr()
        command.upgrade(cfg, "004:005", sql=True)
        upgrade_sql = capsys.readouterr().out

        assert "ALTER TABLE data_set ADD COLUMN dataset_type VARCHAR(50) NOT NULL DEFAULT 'uvl'" in upgrade_sql
        assert "ALTER TABLE file MODIFY feature_model_id INTEGER NULL" in upgrade_sql
        assert "ALTER TABLE file ADD COLUMN dataset_id INTEGER" in upgrade_sql
        assert "ADD CONSTRAINT fk_file_dataset_id FOREIGN KEY(dataset_id) REFERENCES data_set (id)" in upgrade_sql
        assert "ADD CONSTRAINT ck_file_single_owner CHECK" in upgrade_sql

        command.downgrade(cfg, "005:004", sql=True)
        downgrade_sql = capsys.readouterr().out

        assert "DROP CONSTRAINT ck_file_single_owner" in downgrade_sql
        assert "DROP FOREIGN KEY fk_file_dataset_id" in downgrade_sql
        assert "DROP COLUMN dataset_id" in downgrade_sql
        assert "ALTER TABLE file MODIFY feature_model_id INTEGER NOT NULL" in downgrade_sql
        assert "ALTER TABLE data_set DROP COLUMN dataset_type" in downgrade_sql
