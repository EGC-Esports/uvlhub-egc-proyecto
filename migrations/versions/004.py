"""Polymorphic datasets (STI on data_set) and direct dataset files on file (WI-1.3, #10).

Revision ID: 004
Revises: 003
Create Date: 2026-12-03 15:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("data_set", schema=None) as batch_op:
        batch_op.add_column(sa.Column("dataset_type", sa.String(length=50), nullable=False, server_default="uvl"))

    op.execute(sa.text("UPDATE data_set SET dataset_type = 'uvl' WHERE dataset_type IS NULL OR dataset_type = ''"))

    with op.batch_alter_table("file", schema=None) as batch_op:
        batch_op.alter_column(
            "feature_model_id",
            existing_type=sa.Integer(),
            nullable=True,
        )
        batch_op.add_column(sa.Column("dataset_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_file_dataset_id",
            "data_set",
            ["dataset_id"],
            ["id"],
        )
        batch_op.create_check_constraint(
            "ck_file_single_owner",
            "(feature_model_id IS NOT NULL AND dataset_id IS NULL) "
            "OR (feature_model_id IS NULL AND dataset_id IS NOT NULL)",
        )


def downgrade():
    if not op.get_context().as_sql:
        bind = op.get_bind()
        orphan_files = bind.execute(sa.text("SELECT COUNT(*) FROM file WHERE feature_model_id IS NULL")).scalar() or 0
        non_uvl_datasets = (
            bind.execute(sa.text("SELECT COUNT(*) FROM data_set WHERE dataset_type != 'uvl'")).scalar() or 0
        )
        if orphan_files > 0 or non_uvl_datasets > 0:
            raise RuntimeError(
                "Cannot downgrade migration 004 safely without data loss: "
                f"found {non_uvl_datasets} non-UVL dataset(s) and {orphan_files} file(s) "
                "without feature_model_id. Export or remove those records explicitly before downgrading."
            )

    with op.batch_alter_table("file", schema=None) as batch_op:
        batch_op.drop_constraint("ck_file_single_owner", type_="check")
        batch_op.drop_constraint("fk_file_dataset_id", type_="foreignkey")
        batch_op.drop_column("dataset_id")
        batch_op.alter_column(
            "feature_model_id",
            existing_type=sa.Integer(),
            nullable=False,
        )

    with op.batch_alter_table("data_set", schema=None) as batch_op:
        batch_op.drop_column("dataset_type")
