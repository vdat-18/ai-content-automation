"""Add TikTok search suggestions captured per query and comments captured under own videos.

Revision ID: d5a7c3e9f1b2
Revises: c4f9a2e7b1d3
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d5a7c3e9f1b2"
down_revision: str | None = "c4f9a2e7b1d3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "keyword_suggestions",
        sa.Column("capture_id", sa.Text(), nullable=False),
        sa.Column("seed", sa.Text(), nullable=False),
        sa.Column("seed_key", sa.Text(), nullable=False),
        sa.Column("suggestions", postgresql.JSONB(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("page_url", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("capture_id", name=op.f("pk_keyword_suggestions")),
        schema="marketing",
    )
    op.create_index(
        "ix_keyword_suggestions_seed",
        "keyword_suggestions",
        ["seed_key", "captured_at"],
        schema="marketing",
    )
    op.create_table(
        "post_comments",
        sa.Column("comment_id", sa.Text(), nullable=False),
        sa.Column("post_id", sa.Text(), nullable=True),
        sa.Column("video_url", sa.Text(), nullable=False),
        sa.Column("video_key", sa.Text(), nullable=False),
        sa.Column("comment_key", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("likes", sa.BigInteger(), nullable=True),
        sa.Column("author_replied", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("time_text", sa.Text(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["post_id"],
            ["marketing.published_posts.post_id"],
            name=op.f("fk_post_comments_post_id_published_posts"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("comment_id", name=op.f("pk_post_comments")),
        sa.UniqueConstraint("video_key", "comment_key", name=op.f("uq_post_comments_video_key")),
        schema="marketing",
    )
    op.create_index("ix_post_comments_post", "post_comments", ["post_id"], schema="marketing")


def downgrade() -> None:
    op.drop_index("ix_post_comments_post", table_name="post_comments", schema="marketing")
    op.drop_table("post_comments", schema="marketing")
    op.drop_index(
        "ix_keyword_suggestions_seed", table_name="keyword_suggestions", schema="marketing"
    )
    op.drop_table("keyword_suggestions", schema="marketing")
