"""Search suggestions TikTok showed for a query, read by the extension from the user's open page."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ai_content.domains.marketing.products.keywords import KeywordService

from .dependencies import get_keyword_service

router = APIRouter(prefix="/api/v1/keywords", tags=["keywords"])


class Suggestion(BaseModel):
    term: str = Field(min_length=1, max_length=100)
    kind: Literal["suggestion", "related", "others_searched"]


class SuggestionCapture(BaseModel):
    seed: str = Field(min_length=1, max_length=100)
    page_url: str = Field(pattern=r"^https?://\S+$", max_length=2000)
    suggestions: list[Suggestion] = Field(min_length=1, max_length=100)


@router.get("")
async def list_suggestions(
    seed: str | None = None, service: KeywordService = Depends(get_keyword_service)
) -> list[dict[str, Any]]:
    """Captured suggestions per query, newest query first; one query when `seed` is given."""
    return await service.overview(seed)


@router.get("/seed-ideas")
async def seed_ideas(
    service: KeywordService = Depends(get_keyword_service),
) -> list[dict[str, str]]:
    """Queries to type into TikTok's search box, from the collected products' titles and categories."""
    return await service.seed_ideas()


@router.post("/capture")
async def capture(
    body: SuggestionCapture, service: KeywordService = Depends(get_keyword_service)
) -> dict[str, Any]:
    try:
        return await service.capture(
            body.seed, body.page_url, [item.model_dump() for item in body.suggestions]
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


__all__ = ["router"]
