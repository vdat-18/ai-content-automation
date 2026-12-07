"""PostgreSQL adapter for experiments: their variants and the posts linked to each variant."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import (
    experiment_posts,
    experiment_variants,
    experiments,
)

EXPERIMENT_COLUMNS = (
    "experiment_id",
    "product_id",
    "attribute",
    "hypothesis",
    "platform",
    "starts_on",
)


class PostgresExperimentRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def create(self, experiment: dict[str, Any], variants: list[dict[str, Any]]) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(insert(experiments).values(**experiment))
            await connection.execute(insert(experiment_variants), variants)

    async def delete(self, experiment_id: str) -> bool:
        """Removes its variants and post links too; the posts stay in the ledger."""
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(experiments).where(experiments.c.experiment_id == experiment_id)
            )
        return result.rowcount > 0

    async def list(self) -> list[dict[str, Any]]:
        """Every experiment, newest first, with its variants (in order) and their post ids."""
        async with self._engine.connect() as connection:
            rows = (
                await connection.execute(
                    select(*(experiments.c[n] for n in EXPERIMENT_COLUMNS)).order_by(
                        experiments.c.created_at.desc(), experiments.c.experiment_id
                    )
                )
            ).all()
            variants = (
                await connection.execute(
                    select(
                        experiment_variants.c.variant_id,
                        experiment_variants.c.experiment_id,
                        experiment_variants.c.label,
                        experiment_variants.c.output,
                    ).order_by(experiment_variants.c.position)
                )
            ).all()
            links = (
                await connection.execute(
                    select(experiment_posts.c.variant_id, experiment_posts.c.post_id).order_by(
                        experiment_posts.c.post_id
                    )
                )
            ).all()
        posts: dict[str, list[str]] = {}
        for variant_id, post_id in links:
            posts.setdefault(variant_id, []).append(post_id)
        by_experiment: dict[str, list[dict[str, Any]]] = {}
        for variant_id, experiment_id, label, output in variants:
            by_experiment.setdefault(experiment_id, []).append(
                {
                    "variant_id": variant_id,
                    "label": label,
                    "output": output,
                    "post_ids": posts.get(variant_id, []),
                }
            )
        return [
            {**dict(zip(EXPERIMENT_COLUMNS, row, strict=True)), "variants": by_experiment[row[0]]}
            for row in rows
        ]

    async def get(self, experiment_id: str) -> dict[str, Any] | None:
        return next((e for e in await self.list() if e["experiment_id"] == experiment_id), None)

    async def post_variant(self, post_id: str) -> str | None:
        """The variant a post is linked to, if any."""
        statement = select(experiment_posts.c.variant_id).where(
            experiment_posts.c.post_id == post_id
        )
        async with self._engine.connect() as connection:
            return (await connection.execute(statement)).scalar_one_or_none()

    async def link(self, variant_id: str, post_id: str) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(experiment_posts).values(variant_id=variant_id, post_id=post_id)
            )

    async def unlink(self, post_id: str) -> bool:
        async with self._engine.begin() as connection:
            result = await connection.execute(
                delete(experiment_posts).where(experiment_posts.c.post_id == post_id)
            )
        return result.rowcount > 0
