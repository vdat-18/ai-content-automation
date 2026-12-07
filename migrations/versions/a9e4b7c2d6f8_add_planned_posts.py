"""Add the posting calendar: posts the user plans to make.

Revision ID: a9e4b7c2d6f8
Revises: d5a7c3e9f1b2
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9e4b7c2d6f8"
down_revision: str | None = "d5a7c3e9f1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "planned_posts",
        sa.Column("plan_id", sa.Text(), nullable=False),
        sa.Column("source_kind", sa.Text(), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("variant_id", sa.Text(), nullable=True),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("planned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), server_default=sa.text("'planned'"), nullable=False),
        sa.Column("post_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source_kind IN ('video', 'hook', 'carousel', 'reply', 'silent', 'dub')",
            name=op.f("ck_planned_posts_valid_source_kind"),
        ),
        sa.CheckConstraint(
            "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')",
            name=op.f("ck_planned_posts_valid_platform"),
        ),
        sa.CheckConstraint(
            "status IN ('planned', 'done', 'skipped')", name=op.f("ck_planned_posts_valid_status")
        ),
        sa.PrimaryKeyConstraint("plan_id", name=op.f("pk_planned_posts")),
        schema="marketing",
    )
    op.create_index(
        "ix_planned_posts_planned_at", "planned_posts", ["planned_at"], schema="marketing"
    )


def downgrade() -> None:
    op.drop_table("planned_posts", schema="marketing")
