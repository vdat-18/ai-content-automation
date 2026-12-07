"""Trend signals read from the user's open pages, and products ranked by an opportunity score."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ai_content.domains.marketing.products.trends import TrendService

from .dependencies import get_trend_service
from .uploads import Clipped200, Clipped500

router = APIRouter(prefix="/api/v1/trends", tags=["trends"])

_URL = r"^https?://\S+$"
_SHOWN = Field(default=None, max_length=100)  # a value as the page showed it
_Raw = dict[Clipped200, Clipped500]


class ProductRow(BaseModel):
    """One product row as the page showed it; every number is optional."""

    name: str = Field(default="", max_length=300)
    url: str | None = Field(default=None, pattern=_URL, max_length=2000)
    product_ref: str | None = Field(default=None, max_length=40)
    price: str | None = _SHOWN
    commission: str | None = _SHOWN
    sales_7d: str | None = _SHOWN
    sales_30d: str | None = _SHOWN
    growth: str | None = _SHOWN
    videos: str | None = _SHOWN
    creators: str | None = _SHOWN
    livestreams: str | None = _SHOWN
    free_sample: str | None = _SHOWN
    raw: _Raw = Field(default_factory=dict, max_length=60)


class KeywordRow(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["hashtag", "keyword", "topic"]
    popularity: str | None = _SHOWN
    popularity_change: str | None = _SHOWN
    posts: str | None = _SHOWN
    content_gap: bool | None = None
    raw: _Raw = Field(default_factory=dict, max_length=60)


class PageCapture(BaseModel):
    source: Literal["fastmoss", "kalodata", "creative_center", "search_insights"]
    page_url: str = Field(pattern=_URL, max_length=2000)
    products: list[ProductRow] = Field(default_factory=list, max_length=500)
    keywords: list[KeywordRow] = Field(default_factory=list, max_length=500)


class Weights(BaseModel):
    room: float = Field(ge=0, le=100)
    growth: float = Field(ge=0, le=100)
    commission: float = Field(ge=0, le=100)
    price: float = Field(ge=0, le=100)
    sample: float = Field(ge=0, le=100)


class Settings(BaseModel):
    weights: Weights
    price_min: float = Field(ge=0, le=10**10)
    price_max: float = Field(ge=0, le=10**10)


@router.get("")
async def overview(service: TrendService = Depends(get_trend_service)) -> dict[str, Any]:
    """Products ranked by the opportunity score with why, and the captured keywords and topics."""
    return await service.overview()


@router.post("/capture")
async def capture(
    body: PageCapture, service: TrendService = Depends(get_trend_service)
) -> dict[str, int]:
    """Rows the extension read from the page the user had open."""
    if not body.products and not body.keywords:
        raise HTTPException(status_code=422, detail="No rows were read from this page")
    return await service.capture(
        body.source,
        body.page_url,
        [row.model_dump() for row in body.products],
        [row.model_dump() for row in body.keywords],
    )


@router.put("/settings")
async def save_settings(
    body: Settings, service: TrendService = Depends(get_trend_service)
) -> dict[str, Any]:
    try:
        return await service.save_settings(body.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


__all__ = ["router"]
