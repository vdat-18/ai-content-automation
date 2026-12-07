"""Allow the silent version as an output kind of the originality guard and the results ledger.

Revision ID: c5d7e9f1a3b5
Revises: b3e8d1f6a9c4
Create Date: 2026-12-07
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c5d7e9f1a3b5"
down_revision: str | None = "b3e8d1f6a9c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CHECKS = (
    # (table, constraint, column, kinds before this revision)
    (
        "output_fingerprints",
        "ck_output_fingerprints_valid_kind",
        "kind",
        ("video", "hook", "reply", "photos", "dub"),
    ),
    (
        "published_posts",
        "ck_published_posts_valid_source_kind",
        "source_kind",
        ("video", "hook", "carousel", "reply", "dub"),
    ),
)


def _set_kinds(table: str, name: str, column: str, kinds: tuple[str, ...]) -> None:
    op.drop_constraint(op.f(name), table, schema="marketing", type_="check")
    listed = ", ".join(f"'{kind}'" for kind in kinds)
    op.create_check_constraint(op.f(name), table, f"{column} IN ({listed})", schema="marketing")


def upgrade() -> None:
    for table, name, column, kinds in _CHECKS:
        _set_kinds(table, name, column, (*kinds, "silent"))


def downgrade() -> None:
    op.execute("DELETE FROM marketing.output_fingerprints WHERE kind = 'silent'")
    op.execute("DELETE FROM marketing.published_posts WHERE source_kind = 'silent'")
    for table, name, column, kinds in _CHECKS:
        _set_kinds(table, name, column, kinds)
