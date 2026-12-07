"""PostgreSQL adapter for dub projects."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import dub_projects

INTERRUPTED_DUB = "The server restarted while this was running. Run it again."
_COLUMNS = (
    "dub_id",
    "status",
    "message",
    "source_url",
    "creator",
    "title",
    "source_language",
    "seconds",
    "segments",
    "package",
    "own_seconds",
    "created_at",
)
# What a step may change on a project; the id, the source and the creator never change
_CHANGEABLE = frozenset(
    {"status", "message", "source_language", "seconds", "segments", "package", "own_seconds"}
)


def _record(row: Any) -> dict[str, Any]:
    record = dict(zip(_COLUMNS, row, strict=True))
    record["created_at"] = record["created_at"].isoformat()
    return record


class PostgresDubRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(self, dub_id: str, source_url: str, creator: str, title: str) -> None:
        statement = insert(dub_projects).values(
            dub_id=dub_id, status="uploaded", source_url=source_url, creator=creator, title=title
        )
        async with self._engine.begin() as connection:
            await connection.execute(statement)

    async def get(self, dub_id: str) -> dict[str, Any] | None:
        statement = select(*(dub_projects.c[name] for name in _COLUMNS)).where(
            dub_projects.c.dub_id == dub_id
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return _record(row) if row else None

    async def list(self) -> list[dict[str, Any]]:
        statement = select(*(dub_projects.c[name] for name in _COLUMNS)).order_by(
            dub_projects.c.created_at.desc()
        )
        async with self._engine.connect() as connection:
            return [_record(row) for row in (await connection.execute(statement)).all()]

    async def update(self, dub_id: str, **changes: Any) -> bool:
        unknown = set(changes) - _CHANGEABLE
        if unknown:
            raise ValueError(
                f"A dub project does not have these changeable fields: {sorted(unknown)}"
            )
        statement = (
            update(dub_projects)
            .where(dub_projects.c.dub_id == dub_id)
            .values(**changes, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount > 0

    async def delete(self, dub_id: str) -> bool:
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(dub_projects).where(dub_projects.c.dub_id == dub_id)
            )
        return result.rowcount > 0

    async def interrupt_runs(self) -> int:
        statement = (
            update(dub_projects)
            .where(dub_projects.c.status == "running")
            .values(status="failed", message=INTERRUPTED_DUB, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount
