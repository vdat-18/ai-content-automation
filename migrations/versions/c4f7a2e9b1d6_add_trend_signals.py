"""Add trend signals read from product research tools and TikTok trend pages, and score weights.

Revision ID: c4f7a2e9b1d6
Revises: b3e8d1f6a9c4
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4f7a2e9b1d6"
down_revision: str | None = "b3e8d1f6a9c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trend_signals",
        sa.Column("signal_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("page_url", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("product_ref", sa.Text(), nullable=True),
        sa.Column("price", sa.Numeric(16, 2), nullable=True),
        sa.Column("commission_rate", sa.Numeric(6, 2), nullable=True),
        sa.Column("sales_7d", sa.BigInteger(), nullable=True),
        sa.Column("sales_30d", sa.BigInteger(), nullable=True),
        sa.Column("growth_rate", sa.Numeric(12, 2), nullable=True),
        sa.Column("videos", sa.BigInteger(), nullable=True),
        sa.Column("creators", sa.BigInteger(), nullable=True),
        sa.Column("livestreams", sa.BigInteger(), nullable=True),
        sa.Column("free_sample", sa.Boolean(), nullable=True),
        sa.Column("keyword_kind", sa.Text(), nullable=True),
        sa.Column("popularity", sa.Text(), nullable=True),
        sa.Column("popularity_change", sa.Numeric(12, 2), nullable=True),
        sa.Column("posts", sa.BigInteger(), nullable=True),
        sa.Column("content_gap", sa.Boolean(), nullable=True),
        sa.Column("raw", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('product', 'keyword')", name=op.f("ck_trend_signals_valid_kind")
        ),
        sa.CheckConstraint(
            "source IN ('fastmoss', 'kalodata', 'creative_center', 'search_insights')",
            name=op.f("ck_trend_signals_valid_source"),
        ),
        sa.PrimaryKeyConstraint("signal_id", name=op.f("pk_trend_signals")),
        schema="marketing",
    )
    op.create_index(
        "ix_trend_signals_kind", "trend_signals", ["kind", "captured_at"], schema="marketing"
    )
    op.create_index(
        "ix_trend_signals_product_ref", "trend_signals", ["product_ref"], schema="marketing"
    )
    op.create_table(
        "trend_settings",
        sa.Column("settings_id", sa.Text(), nullable=False),
        sa.Column("settings", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("settings_id", name=op.f("pk_trend_settings")),
        schema="marketing",
    )


def downgrade() -> None:
    op.drop_table("trend_settings", schema="marketing")
    op.drop_index("ix_trend_signals_product_ref", table_name="trend_signals", schema="marketing")
    op.drop_index("ix_trend_signals_kind", table_name="trend_signals", schema="marketing")
    op.drop_table("trend_signals", schema="marketing")
