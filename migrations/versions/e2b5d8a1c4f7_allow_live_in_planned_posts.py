"""Allow LIVE clips in the posting calendar.

Revision ID: e2b5d8a1c4f7
Revises: b5c8e1a3d7f9
Create Date: 2026-12-08
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e2b5d8a1c4f7"
down_revision: str | None = "b5c8e1a3d7f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAME = "ck_planned_posts_valid_source_kind"
_BEFORE = ("video", "hook", "carousel", "reply", "silent", "dub")


def _set_kinds(kinds: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(_NAME), "planned_posts", schema="marketing", type_="check")
    listed = ", ".join(f"'{kind}'" for kind in kinds)
    op.create_check_constraint(
        op.f(_NAME), "planned_posts", f"source_kind IN ({listed})", schema="marketing"
    )


def upgrade() -> None:
    _set_kinds((*_BEFORE, "live"))


def downgrade() -> None:
    op.execute("DELETE FROM marketing.planned_posts WHERE source_kind = 'live'")
    _set_kinds(_BEFORE)
