"""Add accounts, and the account a published or planned post belongs to.

Revision ID: b5c8e1a3d7f9
Revises: a9e4b7c2d6f8
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b5c8e1a3d7f9"
down_revision: str | None = "a9e4b7c2d6f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POST_TABLES = ("published_posts", "planned_posts")


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("niche", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "platform IN ('tiktok', 'facebook', 'instagram', 'youtube')",
            name=op.f("ck_accounts_valid_platform"),
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_accounts")),
        sa.UniqueConstraint("platform", "label", name=op.f("uq_accounts_platform")),
        schema="marketing",
    )
    # Existing rows keep a NULL account: they stay "unassigned" and are grouped by platform
    for table in POST_TABLES:
        op.add_column(table, sa.Column("account_id", sa.Text(), nullable=True), schema="marketing")
        op.create_foreign_key(
            op.f(f"fk_{table}_account_id_accounts"),
            table,
            "accounts",
            ["account_id"],
            ["account_id"],
            source_schema="marketing",
            referent_schema="marketing",
            ondelete="SET NULL",
        )


def downgrade() -> None:
    for table in POST_TABLES:
        op.drop_constraint(
            op.f(f"fk_{table}_account_id_accounts"), table, schema="marketing", type_="foreignkey"
        )
        op.drop_column(table, "account_id", schema="marketing")
    op.drop_table("accounts", schema="marketing")
