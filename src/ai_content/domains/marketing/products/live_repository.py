"""PostgreSQL adapter for LIVE recordings and the clips cut from them."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import live_projects

INTERRUPTED_LIVE = "The server restarted while this was running. Run it again."
_COLUMNS = (
    "live_id",
    "status",
    "message",
    "title",
    "seconds",
    "language",
    "candidates",
    "clips",
    "created_at",
)
# What a step may change; the id and the title never change
_CHANGEABLE = frozenset(
    {"status", "message", "seconds", "language", "transcript", "candidates", "clips"}
)
# The transcript of a long recording is large: only the steps that need it read it
_LISTED = (
    *(live_projects.c[name] for name in _COLUMNS),
    live_projects.c.transcript.is_not(None).label("transcribed"),
)


def _record(row: Any) -> dict[str, Any]:
    record = dict(zip((*_COLUMNS, "transcribed"), row, strict=True))
    record["created_at"] = record["created_at"].isoformat()
    record["candidates"] = record["candidates"] or []
    record["clips"] = record["clips"] or []
    return record


class PostgresLiveRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(self, live_id: str, title: str, seconds: int) -> None:
        statement = insert(live_projects).values(
            live_id=live_id, status="uploaded", title=title, seconds=seconds
        )
        async with self._engine.begin() as connection:
            await connection.execute(statement)

    async def get(self, live_id: str) -> dict[str, Any] | None:
        statement = select(*_LISTED).where(live_projects.c.live_id == live_id)
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return _record(row) if row else None

    async def transcript(self, live_id: str) -> list[dict[str, Any]]:
        statement = select(live_projects.c.transcript).where(live_projects.c.live_id == live_id)
        async with self._engine.connect() as connection:
            return (await connection.execute(statement)).scalar_one_or_none() or []

    async def list(self) -> list[dict[str, Any]]:
        statement = select(*_LISTED).order_by(live_projects.c.created_at.desc())
        async with self._engine.connect() as connection:
            return [_record(row) for row in (await connection.execute(statement)).all()]

    async def update(self, live_id: str, **changes: Any) -> bool:
        unknown = set(changes) - _CHANGEABLE
        if unknown:
            raise ValueError(
                f"A LIVE recording does not have these changeable fields: {sorted(unknown)}"
            )
        statement = (
            update(live_projects)
            .where(live_projects.c.live_id == live_id)
            .values(**changes, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount > 0

    async def claim(self, live_id: str, message: str) -> bool:
        """Mark the recording as running unless it already is; one caller wins a race."""
        statement = (
            update(live_projects)
            .where(live_projects.c.live_id == live_id, live_projects.c.status != "running")
            .values(status="running", message=message, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount > 0

    async def delete(self, live_id: str) -> bool:
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(live_projects).where(live_projects.c.live_id == live_id)
            )
        return result.rowcount > 0

    async def interrupt_runs(self) -> int:
        statement = (
            update(live_projects)
            .where(live_projects.c.status == "running")
            .values(status="failed", message=INTERRUPTED_LIVE, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount
