"""The sample ledger: free samples asked from sellers and the deadline to post a video."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ai_content.domains.marketing.products.samples import (
    DEFAULT_POST_DAYS,
    DUE_SOON_DAYS,
    SampleNotFound,
    SampleService,
)

from .dependencies import get_sample_service

router = APIRouter(prefix="/api/v1/samples", tags=["samples"])


class SampleChanges(BaseModel):
    """What may change on a sample; a field left out keeps its value."""

    requested_on: date | None = None
    received_on: date | None = None
    post_by: date | None = None
    collaboration: Literal["open", "target"] | None = None
    commission_rate: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=2)
    status: Literal["requested", "received", "posted", "cancelled"] | None = None
    posted_on: date | None = None
    note: str | None = Field(default=None, max_length=1000)


class NewSample(SampleChanges):
    product_id: str = Field(min_length=1, max_length=200)
    requested_on: date  # type: ignore[assignment]


# Columns that may not be emptied once set
_REQUIRED = ("requested_on", "collaboration", "status", "note")


def _changes(body: SampleChanges) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True)
    cleared = [name for name in _REQUIRED if name in changes and changes[name] is None]
    if cleared:
        raise HTTPException(status_code=422, detail=f"These fields cannot be empty: {cleared}")
    return changes


@router.get("")
async def list_samples(service: SampleService = Depends(get_sample_service)) -> dict[str, Any]:
    return {
        "items": await service.list(),
        "default_post_days": DEFAULT_POST_DAYS,
        "due_soon_days": DUE_SOON_DAYS,
    }


@router.post("", status_code=201)
async def create_sample(
    body: NewSample, service: SampleService = Depends(get_sample_service)
) -> dict[str, Any]:
    try:
        return await service.create(_changes(body))
    except SampleNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.patch("/{sample_id}")
async def update_sample(
    sample_id: str, body: SampleChanges, service: SampleService = Depends(get_sample_service)
) -> dict[str, Any]:
    try:
        return await service.update(sample_id, _changes(body))
    except SampleNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.delete("/{sample_id}")
async def delete_sample(
    sample_id: str, service: SampleService = Depends(get_sample_service)
) -> dict[str, bool]:
    try:
        await service.delete(sample_id)
    except SampleNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return {"deleted": True}


__all__ = ["router"]
