"""The Today board (what to do next) and the posting calendar (reminders, no auto-posting)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, Field

from ai_content.domains.marketing.products.results import ResultConflict, ResultNotFound
from ai_content.domains.marketing.products.today_service import (
    PlanConflict,
    PlanNotFound,
    TodayService,
)

from .dependencies import get_today_service

router = APIRouter(prefix="/api/v1/today", tags=["today"])

Platform = Literal["tiktok", "facebook", "instagram", "youtube"]
_URL = r"^https?://\S+$"


class NewPlan(BaseModel):
    source_kind: Literal["video", "hook", "carousel", "reply", "silent", "dub", "live"]
    source_id: str = Field(min_length=1, max_length=200)
    variant_id: str | None = Field(default=None, pattern=r"^(hook|reply|clip)_\d+$")
    platform: Platform
    planned_at: AwareDatetime
    account_id: str | None = Field(default=None, max_length=64)


class PlanChanges(BaseModel):
    platform: Platform | None = None
    account_id: str | None = Field(default=None, max_length=64)
    planned_at: AwareDatetime | None = None


class DailyTarget(BaseModel):
    posts_per_day: int = Field(ge=1, le=5)


class Done(BaseModel):
    post_url: str = Field(pattern=_URL, max_length=2000)
    posted_at: AwareDatetime | None = None


def _problem(error: Exception) -> HTTPException:
    if isinstance(error, (PlanNotFound, ResultNotFound)):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, (PlanConflict, ResultConflict)):
        return HTTPException(status_code=409, detail=str(error))
    return HTTPException(status_code=422, detail=str(error))


@router.get("")
async def board(service: TodayService = Depends(get_today_service)) -> dict[str, Any]:
    """The prioritized to-do list and the posts per platform of the last 7 days."""
    return await service.board()


@router.get("/week")
async def week(service: TodayService = Depends(get_today_service)) -> dict[str, Any]:
    """The review of the last 7 days per account, and a short list of next actions."""
    return await service.week()


@router.put("/target")
async def set_target(
    body: DailyTarget, service: TodayService = Depends(get_today_service)
) -> dict[str, int]:
    """The posts per day per account the board warns above (default 1)."""
    return {"posts_per_day": await service.set_daily_target(body.posts_per_day)}


@router.get("/plans")
async def plans(service: TodayService = Depends(get_today_service)) -> dict[str, Any]:
    return {"items": await service.plans()}


@router.get("/plans.ics")
async def plans_calendar(
    request: Request, service: TodayService = Depends(get_today_service)
) -> Response:
    """The plans still to do as an iCalendar file for a phone calendar."""
    body = await service.calendar_file(str(request.base_url) + "today")
    return Response(
        body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="posting-calendar.ics"'},
    )


@router.post("/plans", status_code=201)
async def create_plan(
    body: NewPlan, service: TodayService = Depends(get_today_service)
) -> dict[str, Any]:
    try:
        return await service.create_plan(body.model_dump())
    except (PlanNotFound, ResultNotFound, ValueError) as error:
        raise _problem(error) from error


@router.patch("/plans/{plan_id}")
async def reschedule(
    plan_id: str, body: PlanChanges, service: TodayService = Depends(get_today_service)
) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    try:
        return await service.reschedule(plan_id, changes)
    except (PlanNotFound, PlanConflict, ResultNotFound, ValueError) as error:
        raise _problem(error) from error


@router.post("/plans/{plan_id}/done")
async def mark_done(
    plan_id: str, body: Done, service: TodayService = Depends(get_today_service)
) -> dict[str, Any]:
    """Record the post the user made, with the link they pasted, in the results ledger."""
    try:
        return await service.mark_done(plan_id, body.post_url, body.posted_at)
    except (PlanNotFound, PlanConflict, ResultNotFound, ResultConflict, ValueError) as error:
        raise _problem(error) from error


@router.post("/plans/{plan_id}/skip")
async def skip(plan_id: str, service: TodayService = Depends(get_today_service)) -> dict[str, Any]:
    try:
        return await service.skip(plan_id)
    except (PlanNotFound, PlanConflict) as error:
        raise _problem(error) from error


@router.delete("/plans/{plan_id}")
async def delete_plan(
    plan_id: str, service: TodayService = Depends(get_today_service)
) -> dict[str, bool]:
    try:
        await service.delete_plan(plan_id)
    except PlanNotFound as error:
        raise _problem(error) from error
    return {"deleted": True}


__all__ = ["router"]
