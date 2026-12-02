"""Split datasets into concrete UVL and CSV tables.

Revision ID: 003
Revises: 002
Create Date: 2026-11-29 20:22:23.000000

"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    op.rename_table("data_set", "uvl_dataset")

    op.create_table(
        "esports_dataset",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("ds_meta_data_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("match_date", sa.DateTime(), nullable=True),
        sa.Column("event_name", sa.String(length=255), nullable=True),
        sa.Column("event_stage", sa.String(length=255), nullable=True),
        sa.Column("team1", sa.String(length=120), nullable=True),
        sa.Column("team2", sa.String(length=120), nullable=True),
        sa.Column("team1_map_score", sa.Integer(), nullable=True),
        sa.Column("team2_map_score", sa.Integer(), nullable=True),
        sa.Column("map", sa.String(length=120), nullable=True),
        sa.Column("winner", sa.String(length=120), nullable=True),
        sa.Column("team1_total_rounds", sa.Integer(), nullable=True),
        sa.Column("team2_total_rounds", sa.Integer(), nullable=True),
        sa.Column("player_name", sa.String(length=120), nullable=True),
        sa.Column("player_team", sa.String(length=64), nullable=True),
        sa.Column("agent", sa.String(length=64), nullable=True),
        sa.Column("acs", sa.Integer(), nullable=True),
        sa.Column("kills", sa.Integer(), nullable=True),
        sa.Column("deaths", sa.Integer(), nullable=True),
        sa.Column("assists", sa.Integer(), nullable=True),
        sa.Column("adr", sa.Integer(), nullable=True),
        sa.Column("hs_percent", sa.Float(), nullable=True),
        sa.Column("first_kills", sa.Integer(), nullable=True),
        sa.Column("first_deaths", sa.Integer(), nullable=True),
        sa.Column("plants", sa.Integer(), nullable=True),
        sa.Column("defuses", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["ds_meta_data_id"], ["ds_meta_data.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    op.drop_table("esports_dataset")
    op.rename_table("uvl_dataset", "data_set")
