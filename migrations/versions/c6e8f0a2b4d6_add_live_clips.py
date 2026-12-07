"""Add LIVE clips: a LIVE recording of the user's own, and the clips cut from it.

Also allows the 'live' kind in the originality guard and the results ledger.

Revision ID: c6e8f0a2b4d6
Revises: d8a3f1c5b7e2
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c6e8f0a2b4d6"
down_revision: str | None = "d8a3f1c5b7e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECKS = (
    # (table, constraint, column, kinds before this revision)
    (
        "output_fingerprints",
        "ck_output_fingerprints_valid_kind",
        "kind",
        ("video", "hook", "reply", "photos", "dub", "silent"),
    ),
    (
        "published_posts",
        "ck_published_posts_valid_source_kind",
        "source_kind",
        ("video", "hook", "carousel", "reply", "dub", "silent"),
    ),
)


def _set_kinds(table: str, name: str, column: str, kinds: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(name), table, schema="marketing", type_="check")
    listed = ", ".join(f"'{kind}'" for kind in kinds)
    op.create_check_constraint(op.f(name), table, f"{column} IN ({listed})", schema="marketing")


def upgrade() -> None:
    op.create_table(
        "live_projects",
        sa.Column("live_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("title", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=True),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column("transcript", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("candidates", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("clips", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("live_id"),
        schema="marketing",
    )
    for table, name, column, kinds in _CHECKS:
        _set_kinds(table, name, column, (*kinds, "live"))


def downgrade() -> None:
    op.execute("DELETE FROM marketing.output_fingerprints WHERE kind = 'live'")
    op.execute("DELETE FROM marketing.published_posts WHERE source_kind = 'live'")
    for table, name, column, kinds in _CHECKS:
        _set_kinds(table, name, column, kinds)
    op.drop_table("live_projects", schema="marketing")
