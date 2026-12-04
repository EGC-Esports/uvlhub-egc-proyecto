"""Tests for upgrade and downgrade across Alembic revisions 001 -> 004 -> 001 -> 005."""

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from flask import Flask
from flask_migrate import Migrate

from app import db

pytestmark = pytest.mark.unit


def test_migrations_002_to_004_upgrade_and_downgrade_are_reversible(tmp_path):
    migrations_dir = Path(__file__).parents[1] / "migrations"
    db_path = tmp_path / "migrations_history.db"

    mig_app = Flask(__name__)
    mig_app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    mig_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(mig_app)
    Migrate(mig_app, db)

    cfg = Config(str(migrations_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(migrations_dir))

    with mig_app.app_context():
        try:
            command.upgrade(cfg, "004")
            insp = sa.inspect(db.engine)
            assert {"totp_secret", "two_factor_enabled"}.issubset({c["name"] for c in insp.get_columns("user")})
            assert insp.has_table("recovery_code")
            assert insp.has_table("user_session")
            assert "revoked_at" in {c["name"] for c in insp.get_columns("user_session")}

            command.downgrade(cfg, "003")
            insp = sa.inspect(db.engine)
            assert insp.has_table("user_session")
            assert "revoked_at" not in {c["name"] for c in insp.get_columns("user_session")}

            command.downgrade(cfg, "002")
            insp = sa.inspect(db.engine)
            assert not insp.has_table("user_session")
            assert insp.has_table("recovery_code")
            assert {"totp_secret", "two_factor_enabled"}.issubset({c["name"] for c in insp.get_columns("user")})

            command.downgrade(cfg, "001")
            insp = sa.inspect(db.engine)
            assert not insp.has_table("recovery_code")
            user_cols = {c["name"] for c in insp.get_columns("user")}
            assert "totp_secret" not in user_cols
            assert "two_factor_enabled" not in user_cols

            command.upgrade(cfg, "005")
            insp = sa.inspect(db.engine)
            assert insp.has_table("recovery_code")
            assert insp.has_table("user_session")
            assert "dataset_type" in {c["name"] for c in insp.get_columns("data_set")}
            assert "dataset_id" in {c["name"] for c in insp.get_columns("file")}
        finally:
            db.engine.dispose()
