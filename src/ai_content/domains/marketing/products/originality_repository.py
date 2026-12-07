"""PostgreSQL adapter for the fingerprints of finished outputs (see originality.py)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import output_fingerprints

_COLUMNS = (
    "output_id",
    "kind",
    "group_id",
    "title",
    "stamp",
    "clips",
    "voiceover",
    "hook",
    "frames",
)


def _select() -> Any:
    return select(*(output_fingerprints.c[name] for name in _COLUMNS))


class PostgresOriginalityRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get(self, output_id: str) -> dict[str, Any] | None:
        statement = _select().where(output_fingerprints.c.output_id == output_id)
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return dict(zip(_COLUMNS, row, strict=True)) if row else None

    async def save(self, fingerprint: dict[str, Any]) -> None:
        """Insert the fingerprint, or replace the one of the same output."""
        values = {name: fingerprint[name] for name in _COLUMNS}
        changed = {name: value for name, value in values.items() if name != "output_id"}
        statement = (
            insert(output_fingerprints)
            .values(**values)
            .on_conflict_do_update(
                index_elements=[output_fingerprints.c.output_id],
                set_={**changed, "updated_at": func.now()},
            )
        )
        async with self._engine.begin() as connection:
            await connection.execute(statement)

    async def all(self) -> list[dict[str, Any]]:
        statement = _select().order_by(output_fingerprints.c.output_id)
        async with self._engine.connect() as connection:
            rows = (await connection.execute(statement)).all()
        return [dict(zip(_COLUMNS, row, strict=True)) for row in rows]
