"""Add the video format and hook type of a post, and numbered series of a product's videos.

Revision ID: c4f9a2e7b1d3
Revises: b3e8d1f6a9c4
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4f9a2e7b1d3"
down_revision: str | None = "b3e8d1f6a9c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name in ("video_format", "hook_type"):
        op.add_column(
            "published_posts",
            sa.Column(name, sa.Text(), server_default=sa.text("''"), nullable=False),
            schema="marketing",
        )
    op.create_table(
        "product_series",
        sa.Column("product_id", sa.Text(), nullable=False),
        sa.Column("playlist_name", sa.Text(), nullable=False),
        sa.Column(
            "project_order",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("product_id", name=op.f("pk_product_series")),
        schema="marketing",
    )


def downgrade() -> None:
    op.drop_table("product_series", schema="marketing")
    for name in ("hook_type", "video_format"):
        op.drop_column("published_posts", name, schema="marketing")
