"""Experiments: plans to compare variants of one attribute, with a cautious verdict."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ai_content.domains.marketing.products.experiments import (
    CHECKPOINTS,
    MIN_MEASURED,
    SPACING_DAYS,
    WIN_MARGIN,
    ExperimentService,
)
from ai_content.domains.marketing.products.results import ResultConflict, ResultNotFound

from .dependencies import get_experiment_service

router = APIRouter(prefix="/api/v1/experiments", tags=["experiments"])


class NewVariant(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    # hook_N, silent, a cover name... empty while the output is still to make
    output: str = Field(default="", max_length=80)


class NewExperiment(BaseModel):
    product_id: str = Field(min_length=1, max_length=200)
    attribute: Literal["hook_type", "video_format", "cover", "music", "search_keyword"]
    hypothesis: str = Field(min_length=1, max_length=500)
    platform: Literal["tiktok", "facebook", "instagram", "youtube"]
    starts_on: date | None = None
    variants: list[NewVariant] = Field(min_length=2, max_length=4)


class PostLink(BaseModel):
    variant_id: str = Field(min_length=1, max_length=64)
    post_id: str = Field(min_length=1, max_length=64)


def _fail(error: Exception) -> HTTPException:
    if isinstance(error, ResultNotFound):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, ResultConflict):
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(status_code=422, detail=str(error))


@router.get("")
async def list_experiments(
    service: ExperimentService = Depends(get_experiment_service),
) -> dict[str, Any]:
    return {
        "experiments": await service.list(),
        "templates": service.templates(),
        "rules": {
            "min_measured": MIN_MEASURED,
            "win_margin": WIN_MARGIN,
            "spacing_days": SPACING_DAYS,
            "checkpoints": [name for name, _ in CHECKPOINTS],
        },
    }


@router.post("", status_code=201)
async def create_experiment(
    body: NewExperiment, service: ExperimentService = Depends(get_experiment_service)
) -> dict[str, Any]:
    try:
        return await service.create(body.model_dump())
    except ValueError as error:
        raise _fail(error) from error


@router.get("/{experiment_id}")
async def get_experiment(
    experiment_id: str, service: ExperimentService = Depends(get_experiment_service)
) -> dict[str, Any]:
    try:
        return await service.get(experiment_id)
    except ResultNotFound as error:
        raise _fail(error) from error


@router.delete("/{experiment_id}")
async def delete_experiment(
    experiment_id: str, service: ExperimentService = Depends(get_experiment_service)
) -> dict[str, bool]:
    try:
        await service.delete(experiment_id)
    except ResultNotFound as error:
        raise _fail(error) from error
    return {"deleted": True}


@router.post("/{experiment_id}/posts", status_code=201)
async def link_post(
    experiment_id: str,
    body: PostLink,
    service: ExperimentService = Depends(get_experiment_service),
) -> dict[str, Any]:
    try:
        return await service.link_post(experiment_id, body.variant_id, body.post_id)
    except (ResultNotFound, ResultConflict, ValueError) as error:
        raise _fail(error) from error


@router.delete("/{experiment_id}/posts/{post_id}")
async def unlink_post(
    experiment_id: str,
    post_id: str,
    service: ExperimentService = Depends(get_experiment_service),
) -> dict[str, Any]:
    try:
        return await service.unlink_post(experiment_id, post_id)
    except ResultNotFound as error:
        raise _fail(error) from error


__all__ = ["router"]
