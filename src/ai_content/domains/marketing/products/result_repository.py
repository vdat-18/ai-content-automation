"""PostgreSQL adapter for the results ledger: posts of the outputs and their measured numbers."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import (
    accounts,
    ai_usage_events,
    dub_projects,
    live_projects,
    marketplace_products,
    post_metrics,
    product_briefs,
    published_posts,
)

from .result_metrics import METRICS

POST_COLUMNS = (
    "post_id",
    "source_kind",
    "source_id",
    "variant_id",
    "platform",
    "post_url",
    "platform_post_id",
    "posted_at",
    "hook_text",
    "selling_angle",
    "music",
    "search_keyword",
    "duration_seconds",
    "video_format",
    "hook_type",
    "account_id",
)
ACCOUNT_COLUMNS = ("account_id", "label", "platform", "niche")
# What was posted never changes; record another post instead
CHANGEABLE = frozenset(POST_COLUMNS) - {"post_id", "source_kind", "source_id", "variant_id"}
SNAPSHOT_COLUMNS = ("snapshot_id", "post_id", "captured_at", "source", *METRICS)


def _plain(row: Any, columns: tuple[str, ...]) -> dict[str, Any]:
    record = dict(zip(columns, row, strict=True))
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in record.items()}


class PostgresResultRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def source_exists(self, kind: str, source_id: str) -> bool:
        """A dub, a LIVE recording, or a studio project for every other kind of output."""
        table, key = {
            "dub": (dub_projects, dub_projects.c.dub_id),
            "live": (live_projects, live_projects.c.live_id),
        }.get(kind, (product_briefs, product_briefs.c.product_id))
        async with self._engine.connect() as connection:
            found = await connection.execute(select(key).select_from(table).where(key == source_id))
            return found.first() is not None

    async def brief_attributes(self, project_id: str) -> dict[str, str]:
        """The selling angle, video format and hook type of a project's brief; empty when the
        brief has none."""
        names = ("selling_angle", "format", "hook_type")
        statement = select(*(product_briefs.c.brief[name].astext for name in names)).where(
            product_briefs.c.product_id == project_id
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return {name: value or "" for name, value in zip(names, row or (), strict=False)}

    async def product_titles(self, product_ids: list[str]) -> dict[str, str]:
        """The collected title of each product that has one."""
        statement = select(marketplace_products.c.product_id, marketplace_products.c.title).where(
            marketplace_products.c.product_id.in_(product_ids),
            marketplace_products.c.title.is_not(None),
        )
        async with self._engine.connect() as connection:
            return dict((await connection.execute(statement)).all())

    async def create_post(self, values: dict[str, Any]) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(insert(published_posts).values(**values))

    async def url_taken(self, post_url: str, other_than: str = "") -> bool:
        statement = select(published_posts.c.post_id).where(
            published_posts.c.post_url == post_url, published_posts.c.post_id != other_than
        )
        async with self._engine.connect() as connection:
            return (await connection.execute(statement)).first() is not None

    async def get_post(self, post_id: str) -> dict[str, Any] | None:
        statement = select(*(published_posts.c[n] for n in POST_COLUMNS)).where(
            published_posts.c.post_id == post_id
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return _plain(row, POST_COLUMNS) if row else None

    async def list_posts(self) -> list[dict[str, Any]]:
        """Newest post first."""
        statement = select(*(published_posts.c[n] for n in POST_COLUMNS)).order_by(
            published_posts.c.posted_at.desc(), published_posts.c.post_id
        )
        async with self._engine.connect() as connection:
            return [_plain(row, POST_COLUMNS) for row in (await connection.execute(statement))]

    async def update_post(self, post_id: str, changes: dict[str, Any]) -> bool:
        unknown = set(changes) - CHANGEABLE
        if unknown:
            raise ValueError(f"A post does not have these changeable fields: {sorted(unknown)}")
        statement = (
            update(published_posts)
            .where(published_posts.c.post_id == post_id)
            .values(**changes, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount > 0

    async def delete_post(self, post_id: str) -> bool:
        """Removes its snapshots too."""
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(published_posts).where(published_posts.c.post_id == post_id)
            )
        return result.rowcount > 0

    async def add_snapshots(self, snapshots: list[dict[str, Any]]) -> None:
        if not snapshots:
            return
        async with self._engine.begin() as connection:
            await connection.execute(insert(post_metrics), snapshots)

    async def delete_snapshot(self, snapshot_id: str) -> bool:
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(post_metrics).where(post_metrics.c.snapshot_id == snapshot_id)
            )
        return result.rowcount > 0

    async def snapshots(self) -> list[dict[str, Any]]:
        """Every snapshot, oldest first."""
        statement = select(*(post_metrics.c[n] for n in SNAPSHOT_COLUMNS)).order_by(
            post_metrics.c.captured_at, post_metrics.c.created_at, post_metrics.c.snapshot_id
        )
        async with self._engine.connect() as connection:
            return [_plain(row, SNAPSHOT_COLUMNS) for row in (await connection.execute(statement))]

    async def usage_by_source(self) -> list[dict[str, Any]]:
        """Paid requests per project or dub (run), step, backend and outcome, from the usage
        ledger."""
        events = ai_usage_events.c
        statement = (
            select(
                events.run_id,
                events.operation,
                events.backend,
                events.status,
                func.sum(events.request_count).label("requests"),
            )
            .where(events.workstream.in_(("product_ad", "video_dub")), events.run_id.is_not(None))
            .group_by(events.run_id, events.operation, events.backend, events.status)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(statement)).mappings().all()
        return [{**row, "requests": int(row["requests"] or 0)} for row in rows]

    async def list_accounts(self) -> list[dict[str, Any]]:
        statement = select(*(accounts.c[n] for n in ACCOUNT_COLUMNS)).order_by(
            accounts.c.platform, accounts.c.label
        )
        async with self._engine.connect() as connection:
            return [
                dict(zip(ACCOUNT_COLUMNS, row, strict=True))
                for row in await connection.execute(statement)
            ]

    async def get_account(self, account_id: str) -> dict[str, Any] | None:
        statement = select(*(accounts.c[n] for n in ACCOUNT_COLUMNS)).where(
            accounts.c.account_id == account_id
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return dict(zip(ACCOUNT_COLUMNS, row, strict=True)) if row else None

    async def account_taken(self, platform: str, label: str, other_than: str = "") -> bool:
        statement = select(accounts.c.account_id).where(
            accounts.c.platform == platform,
            accounts.c.label == label,
            accounts.c.account_id != other_than,
        )
        async with self._engine.connect() as connection:
            return (await connection.execute(statement)).first() is not None

    async def create_account(self, values: dict[str, Any]) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(insert(accounts).values(**values))

    async def update_account(self, account_id: str, changes: dict[str, Any]) -> bool:
        statement = (
            update(accounts)
            .where(accounts.c.account_id == account_id)
            .values(**changes, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount > 0

    async def delete_account(self, account_id: str) -> bool:
        """The posts and plans of the account become unassigned."""
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(accounts).where(accounts.c.account_id == account_id)
            )
        return result.rowcount > 0
