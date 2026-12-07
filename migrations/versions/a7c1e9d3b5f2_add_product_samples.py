"""Add product samples: free samples requested from sellers and the deadline to post a video.

Revision ID: a7c1e9d3b5f2
Revises: e4a5b6c7d8e9
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c1e9d3b5f2"
down_revision: str | None = "e4a5b6c7d8e9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product_samples",
        sa.Column("sample_id", sa.Text(), nullable=False),
        sa.Column("product_id", sa.Text(), nullable=False),
        sa.Column("requested_on", sa.Date(), nullable=False),
        sa.Column("received_on", sa.Date(), nullable=True),
        sa.Column("post_by", sa.Date(), nullable=True),
        sa.Column("collaboration", sa.Text(), server_default=sa.text("'open'"), nullable=False),
        sa.Column("commission_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("status", sa.Text(), server_default=sa.text("'requested'"), nullable=False),
        sa.Column("posted_on", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "collaboration IN ('open', 'target')",
            name=op.f("ck_product_samples_valid_collaboration"),
        ),
        sa.CheckConstraint(
            "status IN ('requested', 'received', 'posted', 'cancelled')",
            name=op.f("ck_product_samples_valid_status"),
        ),
        sa.PrimaryKeyConstraint("sample_id", name=op.f("pk_product_samples")),
        schema="marketing",
    )
    op.create_index(
        "ix_product_samples_product", "product_samples", ["product_id"], schema="marketing"
    )


def downgrade() -> None:
    op.drop_index("ix_product_samples_product", table_name="product_samples", schema="marketing")
    op.drop_table("product_samples", schema="marketing")
