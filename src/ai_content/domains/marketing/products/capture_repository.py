"""PostgreSQL adapter for search suggestions captured from TikTok and comments under own videos."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, insert, or_, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncEngine

from ai_content.platform.database.schema import (
    keyword_suggestions,
    marketplace_products,
    post_comments,
    published_posts,
)

COMMENT_COLUMNS = tuple(c.name for c in post_comments.columns if c.name != "created_at")


class PostgresCaptureRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add_suggestions(self, capture: dict[str, Any]) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(insert(keyword_suggestions), capture)

    async def suggestions(self, seed_key: str | None) -> list[dict[str, Any]]:
        """Captures, newest first; those of one seed when a key is given."""
        statement = select(
            keyword_suggestions.c.seed,
            keyword_suggestions.c.seed_key,
            keyword_suggestions.c.suggestions,
            keyword_suggestions.c.captured_at,
            keyword_suggestions.c.page_url,
        ).order_by(keyword_suggestions.c.captured_at.desc(), keyword_suggestions.c.capture_id)
        if seed_key is not None:
            statement = statement.where(keyword_suggestions.c.seed_key == seed_key)
        async with self._engine.connect() as connection:
            return [dict(row._mapping) for row in await connection.execute(statement)]

    async def product_names(self) -> list[dict[str, Any]]:
        """Title and category names of every collected product that is not hidden."""
        statement = select(
            marketplace_products.c.product_id,
            marketplace_products.c.title,
            marketplace_products.c.detail["categories"].label("categories"),
        ).where(marketplace_products.c.deleted.is_(False))
        async with self._engine.connect() as connection:
            return [dict(row._mapping) for row in await connection.execute(statement)]

    async def posts(self) -> list[dict[str, Any]]:
        """The ledger posts' ids, sources and addresses, to find the post of a video."""
        statement = select(
            published_posts.c.post_id,
            published_posts.c.source_kind,
            published_posts.c.source_id,
            published_posts.c.post_url,
            published_posts.c.platform_post_id,
        )
        async with self._engine.connect() as connection:
            return [dict(row._mapping) for row in await connection.execute(statement)]

    async def save_comments(self, comments: list[dict[str, Any]]) -> None:
        """Add the comments; one already kept for the video gets its numbers and link updated."""
        if not comments:
            return
        statement = upsert(post_comments)
        statement = statement.on_conflict_do_update(
            index_elements=["video_key", "comment_key"],
            set_={
                "likes": statement.excluded.likes,
                "author_replied": statement.excluded.author_replied,
                "time_text": statement.excluded.time_text,
                "captured_at": statement.excluded.captured_at,
                "post_id": func.coalesce(statement.excluded.post_id, post_comments.c.post_id),
            },
        )
        async with self._engine.begin() as connection:
            await connection.execute(statement, comments)

    async def post_comments(self, post_id: str, video_key: str) -> list[dict[str, Any]]:
        """Comments linked to the post, or captured under its video before the post was added."""
        statement = (
            select(*(post_comments.c[n] for n in COMMENT_COLUMNS))
            .where(or_(post_comments.c.post_id == post_id, post_comments.c.video_key == video_key))
            .order_by(post_comments.c.created_at, post_comments.c.comment_id)
        )
        async with self._engine.connect() as connection:
            return [dict(row._mapping) for row in await connection.execute(statement)]

    async def linked_comments(self) -> list[dict[str, Any]]:
        """Every comment that is linked to a post of the ledger."""
        statement = (
            select(*(post_comments.c[n] for n in COMMENT_COLUMNS))
            .where(post_comments.c.post_id.is_not(None))
            .order_by(post_comments.c.created_at, post_comments.c.comment_id)
        )
        async with self._engine.connect() as connection:
            return [dict(row._mapping) for row in await connection.execute(statement)]
