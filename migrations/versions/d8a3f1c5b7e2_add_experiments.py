"""Add experiments: tests of one attribute of a product's videos, judged by linked posts.

Revision ID: d8a3f1c5b7e2
Revises: c4f9a2e7b1d3
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8a3f1c5b7e2"
down_revision: str | None = "c4f9a2e7b1d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "experiments",
        sa.Column("experiment_id", sa.Text(), nullable=False),
        sa.Column("product_id", sa.Text(), nullable=False),
        sa.Column("attribute", sa.Text(), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "attribute IN ('hook_type', 'video_format', 'cover', 'music', 'search_keyword')",
            name=op.f("ck_experiments_valid_attribute"),
        ),
        sa.CheckConstraint(
            "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')",
            name=op.f("ck_experiments_valid_platform"),
        ),
        sa.PrimaryKeyConstraint("experiment_id", name=op.f("pk_experiments")),
        schema="marketing",
    )
    op.create_table(
        "experiment_variants",
        sa.Column("variant_id", sa.Text(), nullable=False),
        sa.Column("experiment_id", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("output", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.ForeignKeyConstraint(
            ["experiment_id"],
            ["marketing.experiments.experiment_id"],
            name=op.f("fk_experiment_variants_experiment_id_experiments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("variant_id", name=op.f("pk_experiment_variants")),
        sa.UniqueConstraint(
            "experiment_id", "label", name=op.f("uq_experiment_variants_experiment_id")
        ),
        schema="marketing",
    )
    op.create_table(
        "experiment_posts",
        sa.Column("post_id", sa.Text(), nullable=False),
        sa.Column("variant_id", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["marketing.published_posts.post_id"],
            name=op.f("fk_experiment_posts_post_id_published_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["marketing.experiment_variants.variant_id"],
            name=op.f("fk_experiment_posts_variant_id_experiment_variants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("post_id", name=op.f("pk_experiment_posts")),
        schema="marketing",
    )
    op.create_index(
        "ix_experiment_posts_variant", "experiment_posts", ["variant_id"], schema="marketing"
    )


def downgrade() -> None:
    op.drop_index("ix_experiment_posts_variant", table_name="experiment_posts", schema="marketing")
    op.drop_table("experiment_posts", schema="marketing")
    op.drop_table("experiment_variants", schema="marketing")
    op.drop_table("experiments", schema="marketing")
