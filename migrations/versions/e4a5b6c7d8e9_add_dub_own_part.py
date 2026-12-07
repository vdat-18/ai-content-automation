"""Add the length of the person's own part that opens a dubbed video.

Revision ID: e4a5b6c7d8e9
Revises: d3f4a5b6c7d8
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e4a5b6c7d8e9"
down_revision: str | None = "d3f4a5b6c7d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "dub_projects", sa.Column("own_seconds", sa.Integer(), nullable=True), schema="marketing"
    )


def downgrade() -> None:
    op.drop_column("dub_projects", "own_seconds", schema="marketing")
