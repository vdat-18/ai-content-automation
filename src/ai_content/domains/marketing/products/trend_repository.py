"""PostgreSQL adapter for trend signals, the opportunity score weights and what they are matched to."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import (
    marketplace_products,
    product_samples,
    trend_settings,
    trend_signals,
)

SIGNAL_COLUMNS = tuple(c.name for c in trend_signals.columns if c.name != "created_at")
_SETTINGS_ID = "opportunity"


def _plain(row: Any) -> dict[str, Any]:
    record = dict(zip(SIGNAL_COLUMNS, row, strict=True))
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in record.items()}


class PostgresTrendRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add_signals(self, signals: list[dict[str, Any]]) -> None:
        if not signals:
            return
        async with self._engine.begin() as connection:
            await connection.execute(insert(trend_signals), signals)

    async def signals(self, kind: str) -> list[dict[str, Any]]:
        """Every signal of one kind, newest first."""
        statement = (
            select(*(trend_signals.c[n] for n in SIGNAL_COLUMNS))
            .where(trend_signals.c.kind == kind)
            .order_by(
                trend_signals.c.captured_at.desc(),
                trend_signals.c.created_at.desc(),
                trend_signals.c.signal_id,
            )
        )
        async with self._engine.connect() as connection:
            return [_plain(row) for row in await connection.execute(statement)]

    async def collected_products(self) -> dict[str, str | None]:
        """Product id -> title of every collected product that is not hidden."""
        statement = select(marketplace_products.c.product_id, marketplace_products.c.title).where(
            marketplace_products.c.deleted.is_(False)
        )
        async with self._engine.connect() as connection:
            return {row.product_id: row.title for row in await connection.execute(statement)}

    async def products_with_samples(self) -> set[str]:
        """Products with a sample asked for, in hand or posted in the sample ledger."""
        statement = select(product_samples.c.product_id).where(
            product_samples.c.status != "cancelled"
        )
        async with self._engine.connect() as connection:
            return set((await connection.execute(statement)).scalars().all())

    async def settings(self) -> dict[str, Any] | None:
        statement = select(trend_settings.c.settings).where(
            trend_settings.c.settings_id == _SETTINGS_ID
        )
        async with self._engine.connect() as connection:
            return (await connection.execute(statement)).scalar_one_or_none()

    async def save_settings(self, settings: dict[str, Any]) -> None:
        statement = upsert(trend_settings).values(settings_id=_SETTINGS_ID, settings=settings)
        statement = statement.on_conflict_do_update(
            index_elements=["settings_id"],
            set_={"settings": statement.excluded.settings, "updated_at": func.now()},
        )
        async with self._engine.begin() as connection:
            await connection.execute(statement)
