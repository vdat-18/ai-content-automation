"""PostgreSQL adapter for the sample ledger: free samples asked from sellers and their deadlines."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import (
    marketplace_products,
    product_briefs,
    product_samples,
)

from .projects import SEPARATOR

_COLUMNS = (
    "sample_id",
    "product_id",
    "requested_on",
    "received_on",
    "post_by",
    "collaboration",
    "commission_rate",
    "status",
    "posted_on",
    "note",
)
# The product a sample was asked for never changes; record a new sample instead
CHANGEABLE = frozenset(_COLUMNS) - {"sample_id", "product_id"}


def _select() -> Any:
    return select(
        *(product_samples.c[name] for name in _COLUMNS), marketplace_products.c.title
    ).join(marketplace_products, marketplace_products.c.product_id == product_samples.c.product_id)


def _record(row: Any) -> dict[str, Any]:
    record = dict(zip((*_COLUMNS, "product_title"), row, strict=True))
    if record["commission_rate"] is not None:
        record["commission_rate"] = float(record["commission_rate"])
    return record


class PostgresSampleRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def product_exists(self, product_id: str) -> bool:
        statement = select(marketplace_products.c.product_id).where(
            marketplace_products.c.product_id == product_id,
            marketplace_products.c.deleted.is_(False),
        )
        async with self._engine.connect() as connection:
            return (await connection.execute(statement)).first() is not None

    async def create(self, values: dict[str, Any]) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(insert(product_samples).values(**values))

    async def get(self, sample_id: str) -> dict[str, Any] | None:
        statement = _select().where(product_samples.c.sample_id == sample_id)
        async with self._engine.connect() as connection:
            row = (await connection.execute(statement)).one_or_none()
        return _record(row) if row else None

    async def list(self) -> list[dict[str, Any]]:
        """Soonest deadline first; samples without a deadline last, newest request first."""
        statement = _select().order_by(
            product_samples.c.post_by.asc().nulls_last(),
            product_samples.c.requested_on.desc(),
            product_samples.c.sample_id.asc(),
        )
        async with self._engine.connect() as connection:
            return [_record(row) for row in (await connection.execute(statement)).all()]

    async def update(self, sample_id: str, changes: dict[str, Any]) -> bool:
        unknown = set(changes) - CHANGEABLE
        if unknown:
            raise ValueError(f"A sample does not have these changeable fields: {sorted(unknown)}")
        statement = (
            update(product_samples)
            .where(product_samples.c.sample_id == sample_id)
            .values(**changes, updated_at=func.now())
        )
        async with self._engine.begin() as connection:
            return (await connection.execute(statement)).rowcount > 0

    async def delete(self, sample_id: str) -> bool:
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(product_samples).where(product_samples.c.sample_id == sample_id)
            )
        return result.rowcount > 0

    async def projects(self, product_id: str) -> list[str]:
        """The videos (projects) made for a product, oldest first."""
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
            .order_by(product_briefs.c.created_at.asc(), product_briefs.c.product_id.asc())
        )
        async with self._engine.connect() as connection:
            return list((await connection.execute(statement)).scalars().all())
