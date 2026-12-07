"""Add output fingerprints: what each finished output is made of, for the originality guard.

Revision ID: b8d2f4a6c0e1
Revises: a7c1e9d3b5f2
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b8d2f4a6c0e1"
down_revision: str | None = "a7c1e9d3b5f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "output_fingerprints",
        sa.Column("output_id", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("group_id", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("stamp", sa.Text(), nullable=False),
        sa.Column("clips", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("voiceover", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("hook", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("frames", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('video', 'hook', 'reply', 'photos', 'dub')",
            name=op.f("ck_output_fingerprints_valid_kind"),
        ),
        sa.PrimaryKeyConstraint("output_id", name=op.f("pk_output_fingerprints")),
        schema="marketing",
    )


def downgrade() -> None:
    op.drop_table("output_fingerprints", schema="marketing")
