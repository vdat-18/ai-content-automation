"""Add the results ledger: where each output was posted and the numbers measured over time.

Revision ID: b3e8d1f6a9c4
Revises: a7c1e9d3b5f2
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3e8d1f6a9c4"
down_revision: str | None = "a7c1e9d3b5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "published_posts",
        sa.Column("post_id", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("variant_id", sa.Text(), nullable=True),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("post_url", sa.Text(), nullable=False),
        sa.Column("platform_post_id", sa.Text(), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hook_text", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("selling_angle", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("music", sa.Boolean(), nullable=True),
        sa.Column("search_keyword", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source_kind IN ('video', 'hook', 'carousel', 'reply', 'dub')",
            name=op.f("ck_published_posts_valid_source_kind"),
        ),
        sa.CheckConstraint(
            "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')",
            name=op.f("ck_published_posts_valid_platform"),
        ),
        sa.PrimaryKeyConstraint("post_id", name=op.f("pk_published_posts")),
        sa.UniqueConstraint("post_url", name=op.f("uq_published_posts_post_url")),
        schema="marketing",
    )
    op.create_index(
        "ix_published_posts_platform_post_id",
        "published_posts",
        ["platform_post_id"],
        schema="marketing",
    )
    op.create_table(
        "post_metrics",
        sa.Column("snapshot_id", sa.Text(), nullable=False),
        sa.Column("post_id", sa.Text(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("views", sa.BigInteger(), nullable=True),
        sa.Column("likes", sa.BigInteger(), nullable=True),
        sa.Column("comments", sa.BigInteger(), nullable=True),
        sa.Column("shares", sa.BigInteger(), nullable=True),
        sa.Column("saves", sa.BigInteger(), nullable=True),
        sa.Column("avg_watch_seconds", sa.Numeric(8, 2), nullable=True),
        sa.Column("completion_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("search_share", sa.Numeric(5, 2), nullable=True),
        sa.Column("for_you_share", sa.Numeric(5, 2), nullable=True),
        sa.Column("new_followers", sa.BigInteger(), nullable=True),
        sa.Column("orders", sa.BigInteger(), nullable=True),
        sa.Column("gmv", sa.Numeric(16, 2), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source IN ('form', 'csv', 'extension')", name=op.f("ck_post_metrics_valid_source")
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["marketing.published_posts.post_id"],
            name=op.f("fk_post_metrics_post_id_published_posts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("snapshot_id", name=op.f("pk_post_metrics")),
        schema="marketing",
    )
    op.create_index(
        "ix_post_metrics_post", "post_metrics", ["post_id", "captured_at"], schema="marketing"
    )


def downgrade() -> None:
    op.drop_index("ix_post_metrics_post", table_name="post_metrics", schema="marketing")
    op.drop_table("post_metrics", schema="marketing")
    op.drop_index(
        "ix_published_posts_platform_post_id", table_name="published_posts", schema="marketing"
    )
    op.drop_table("published_posts", schema="marketing")
