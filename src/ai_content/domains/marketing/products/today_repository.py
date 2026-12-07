"""PostgreSQL adapter for the Today board: the posting calendar and what the board reads besides."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import (
    dub_projects,
    live_projects,
    planned_posts,
    product_briefs,
    product_series,
    trend_settings,
)

from .projects import SEPARATOR

_SETTINGS_ID = "today"  # a row of the small settings table the trend weights also use
PLAN_COLUMNS = (
    "plan_id",
    "source_kind",
    "source_id",
    "variant_id",
    "platform",
    "planned_at",
    "status",
    "post_id",
    "account_id",
)
# What was planned stays; only its time, platform and account move, and its outcome is recorded
CHANGEABLE = frozenset({"platform", "planned_at", "status", "post_id", "account_id"})


class PostgresTodayRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create_plan(self, values: dict[str, Any]) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(insert(planned_posts).values(**values))

    async def get_plan(self, plan_id: str) -> dict[str, Any] | None:
        statement = select(*(planned_posts.c[n] for n in PLAN_COLUMNS)).where(
            planned_posts.c.plan_id == plan_id
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return dict(zip(PLAN_COLUMNS, row, strict=True)) if row else None

    async def list_plans(self) -> list[dict[str, Any]]:
        """Soonest first."""
        statement = select(*(planned_posts.c[n] for n in PLAN_COLUMNS)).order_by(
            planned_posts.c.planned_at, planned_posts.c.plan_id
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(statement)).all()
        return [dict(zip(PLAN_COLUMNS, row, strict=True)) for row in rows]

    async def update_plan(self, plan_id: str, changes: dict[str, Any]) -> bool:
        unknown = set(changes) - CHANGEABLE
        if unknown:
            raise ValueError(f"A plan does not have these changeable fields: {sorted(unknown)}")
        statement = (
            update(planned_posts)
            .where(planned_posts.c.plan_id == plan_id)
            .values(**changes, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount > 0

    async def delete_plan(self, plan_id: str) -> bool:
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(planned_posts).where(planned_posts.c.plan_id == plan_id)
            )
        return result.rowcount > 0

    async def settings(self) -> dict[str, Any]:
        statement = select(trend_settings.c.settings).where(
            trend_settings.c.settings_id == _SETTINGS_ID
        )
        async with self._engine.connect() as connection:
            return (await connection.execute(statement)).scalar_one_or_none() or {}

    async def save_settings(self, settings: dict[str, Any]) -> None:
        statement = insert(trend_settings).values(settings_id=_SETTINGS_ID, settings=settings)
        statement = statement.on_conflict_do_update(
            index_elements=["settings_id"],
            set_={"settings": statement.excluded.settings, "updated_at": func.now()},
        )
        async with self._engine.begin() as connection:
            await connection.execute(statement)

    async def titles(self) -> dict[str, str]:
        """Project id (or dub id) -> its title, for naming outputs."""
        async with self._engine.connect() as connection:
            briefs = await connection.execute(
                select(product_briefs.c.product_id, product_briefs.c.brief["title"].astext)
            )
            dubs = await connection.execute(select(dub_projects.c.dub_id, dub_projects.c.title))
            lives = await connection.execute(select(live_projects.c.live_id, live_projects.c.title))
            return {key: title or "" for key, title in [*briefs.all(), *dubs.all(), *lives.all()]}

    async def live_clips(self) -> list[dict[str, Any]]:
        """Every LIVE clip cut so far, as the output it is: (live, clip_N)."""
        statement = select(live_projects.c.live_id, live_projects.c.clips).order_by(
            live_projects.c.created_at, live_projects.c.live_id
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(statement)).all()
        return [
            {"source_kind": "live", "source_id": live_id, "variant_id": f"clip_{clip['n']}"}
            for live_id, clips in rows
            for clip in clips or []
        ]

    async def projects(self) -> list[str]:
        """Every project (video) with a brief, oldest first."""
        statement = select(product_briefs.c.product_id).order_by(
            product_briefs.c.created_at, product_briefs.c.product_id
        )
        async with self._engine.connect() as connection:
            return list((await connection.execute(statement)).scalars())

    async def series(self) -> list[dict[str, Any]]:
        """Each numbered series with the projects of its product, oldest first."""
        async with self._engine.connect() as connection:
            rows = (
                await connection.execute(
                    select(
                        product_series.c.product_id,
                        product_series.c.playlist_name,
                        product_series.c.project_order,
                    ).order_by(product_series.c.product_id)
                )
            ).all()
            series = []
            for product_id, playlist_name, order in rows:
                statement = (
                    select(product_briefs.c.product_id)
                    .where(
                        or_(
                            product_briefs.c.product_id == product_id,
                            product_briefs.c.product_id.startswith(
                                f"{product_id}{SEPARATOR}", autoescape=True
                            ),
                        )
                    )
                    .order_by(product_briefs.c.created_at, product_briefs.c.product_id)
                )
                series.append(
                    {
                        "product_id": product_id,
                        "playlist_name": playlist_name,
                        "project_order": order,
                        "projects": list((await connection.execute(statement)).scalars()),
                    }
                )
        return series
