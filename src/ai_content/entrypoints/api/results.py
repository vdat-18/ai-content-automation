"""The results ledger: where each output was posted, its numbers over time and what won."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, Field

from ai_content.domains.marketing.creative_knowledge.service import CreativeKnowledgeService
from ai_content.domains.marketing.products.briefing import HookType, VideoFormat
from ai_content.domains.marketing.products.cost_return_service import CostReturnService
from ai_content.domains.marketing.products.learning import learn_from_results
from ai_content.domains.marketing.products.result_export import posts_csv
from ai_content.domains.marketing.products.results import (
    EARLY_EXIT_COMPLETION,
    FEW_POSTS,
    LOW_RATIO,
    REVIEW_AGE,
    ResultConflict,
    ResultNotFound,
    ResultService,
)

from .dependencies import (
    get_cost_return_service,
    get_creative_knowledge_service,
    get_result_service,
)
from .uploads import Clipped200, Clipped300

router = APIRouter(prefix="/api/v1/results", tags=["results"])

Platform = Literal["tiktok", "facebook", "instagram", "youtube"]
_URL = r"^https?://\S+$"
_COUNT = Field(default=None, ge=0, le=10**15)
_PERCENT = Field(default=None, ge=0, le=100)


class Metrics(BaseModel):
    """The numbers of one post at one moment; any may be missing."""

    views: int | None = _COUNT
    likes: int | None = _COUNT
    comments: int | None = _COUNT
    shares: int | None = _COUNT
    saves: int | None = _COUNT
    avg_watch_seconds: float | None = Field(default=None, ge=0, le=36000)
    completion_rate: float | None = _PERCENT
    search_share: float | None = _PERCENT
    for_you_share: float | None = _PERCENT
    new_followers: int | None = _COUNT
    orders: int | None = _COUNT
    gmv: float | None = Field(default=None, ge=0, le=10**13)


class NewSnapshot(Metrics):
    captured_at: AwareDatetime | None = None


class PostChanges(BaseModel):
    """What may change on a post; a field left out keeps its value."""

    platform: Platform | None = None
    post_url: str | None = Field(default=None, pattern=_URL, max_length=2000)
    posted_at: AwareDatetime | None = None
    hook_text: str | None = Field(default=None, max_length=300)
    selling_angle: str | None = Field(default=None, max_length=300)
    music: bool | None = None
    search_keyword: str | None = Field(default=None, max_length=100)
    duration_seconds: int | None = Field(default=None, ge=1, le=3600)
    video_format: VideoFormat | None = None
    hook_type: HookType | None = None
    # The account it was posted from; none keeps it unassigned
    account_id: str | None = Field(default=None, max_length=64)


class NewPost(PostChanges):
    source_kind: Literal["video", "hook", "carousel", "reply", "silent", "dub", "live"]
    source_id: str = Field(min_length=1, max_length=200)
    variant_id: str | None = Field(default=None, pattern=r"^(hook|reply|clip)_\d+$")
    platform: Platform  # type: ignore[assignment]
    post_url: str = Field(pattern=_URL, max_length=2000)  # type: ignore[assignment]
    posted_at: AwareDatetime  # type: ignore[assignment]


class AccountChanges(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=60, pattern=r"^\S(.*\S)?$")
    niche: str | None = Field(default=None, max_length=200)


class NewAccount(AccountChanges):
    label: str = Field(min_length=1, max_length=60, pattern=r"^\S(.*\S)?$")  # type: ignore[assignment]
    platform: Platform


class ExportUpload(BaseModel):
    csv: str = Field(min_length=1, max_length=2_000_000)
    captured_at: AwareDatetime | None = None


class PageCapture(BaseModel):
    """Label and value pairs read from one post's analytics page by the extension."""

    page_url: str = Field(pattern=_URL, max_length=2000)
    pairs: list[tuple[Clipped200, Clipped300]] = Field(max_length=300)
    captured_at: AwareDatetime | None = None


# Columns that may not be emptied once set
_REQUIRED = (
    "platform",
    "post_url",
    "posted_at",
    "hook_text",
    "selling_angle",
    "search_keyword",
    "video_format",
    "hook_type",
)


@router.get("")
async def ledger(
    account: str | None = None, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    """`account` is an account id, or "unassigned", to show only those posts."""
    return {
        **await service.ledger(account),
        "rules": {
            "few_posts": FEW_POSTS,
            "low_ratio": LOW_RATIO,
            "review_days": REVIEW_AGE.days,
            "early_exit_completion": EARLY_EXIT_COMPLETION,
        },
    }


@router.get("/costs")
async def costs(service: CostReturnService = Depends(get_cost_return_service)) -> dict[str, Any]:
    """Spend on what was posted, cost per 1,000 views, spend on outputs not posted yet."""
    return await service.summary()


@router.get("/hooks")
async def hooks(service: ResultService = Depends(get_result_service)) -> dict[str, Any]:
    """The hooks of posts that beat the account's usual views, and those to avoid."""
    return await service.hooks()


@router.get("/export.csv")
async def export_csv(
    account: str | None = None, service: ResultService = Depends(get_result_service)
) -> Response:
    """The posts with their attributes, latest numbers, ratio to the baseline and cost, as a CSV
    file Excel opens."""
    return Response(
        posts_csv((await service.ledger(account))["posts"]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="results.csv"'},
    )


@router.post("/learn")
async def learn(
    service: ResultService = Depends(get_result_service),
    knowledge: CreativeKnowledgeService = Depends(get_creative_knowledge_service),
) -> dict[str, int]:
    """Propose creative rules from the patterns in the ledger; a person approves them in the AI
    memory page. Running it again adds no duplicates."""
    return await learn_from_results((await service.ledger())["posts"], knowledge)


@router.get("/best-hours")
async def best_hours(
    account_id: str, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    """Vietnam-time posting window with the best median views ratio of one account's own history."""
    try:
        return await service.best_hours(account_id)
    except ResultNotFound as error:
        raise HTTPException(404, str(error)) from error


@router.get("/accounts")
async def accounts(service: ResultService = Depends(get_result_service)) -> dict[str, Any]:
    return {"items": await service.accounts()}


@router.post("/accounts", status_code=201)
async def create_account(
    body: NewAccount, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    try:
        return await service.create_account(body.model_dump(exclude_none=True))
    except ResultConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch("/accounts/{account_id}")
async def update_account(
    account_id: str, body: AccountChanges, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True)
    if changes.get("label", "") is None or changes.get("niche", "") is None:
        raise HTTPException(status_code=422, detail="The label and the note cannot be null")
    try:
        return await service.update_account(account_id, changes)
    except ResultNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ResultConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.delete("/accounts/{account_id}")
async def delete_account(
    account_id: str, service: ResultService = Depends(get_result_service)
) -> dict[str, bool]:
    """Its posts and plans stay and become unassigned."""
    try:
        await service.delete_account(account_id)
    except ResultNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return {"deleted": True}


@router.post("/posts", status_code=201)
async def create_post(
    body: NewPost, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    try:
        return await service.create_post(body.model_dump(exclude_unset=True))
    except ResultNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ResultConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.patch("/posts/{post_id}")
async def update_post(
    post_id: str, body: PostChanges, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True)
    cleared = [name for name in _REQUIRED if name in changes and changes[name] is None]
    if cleared:
        raise HTTPException(status_code=422, detail=f"These fields cannot be empty: {cleared}")
    try:
        return await service.update_post(post_id, changes)
    except ResultNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ResultConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.delete("/posts/{post_id}")
async def delete_post(
    post_id: str, service: ResultService = Depends(get_result_service)
) -> dict[str, bool]:
    try:
        await service.delete_post(post_id)
    except ResultNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return {"deleted": True}


@router.post("/posts/{post_id}/metrics", status_code=201)
async def add_metrics(
    post_id: str, body: NewSnapshot, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    metrics = body.model_dump(exclude={"captured_at"}, exclude_none=True)
    if not metrics:
        raise HTTPException(status_code=422, detail="Give at least one number")
    try:
        return await service.add_snapshot(post_id, metrics, body.captured_at)
    except ResultNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.delete("/metrics/{snapshot_id}")
async def delete_metrics(
    snapshot_id: str, service: ResultService = Depends(get_result_service)
) -> dict[str, bool]:
    try:
        await service.delete_snapshot(snapshot_id)
    except ResultNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return {"deleted": True}


@router.post("/import")
async def import_export(
    body: ExportUpload, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    """Read a TikTok Studio CSV export; rows of posts not in the ledger are reported, not added."""
    return await service.import_export(body.csv, body.captured_at)


@router.post("/capture")
async def capture_page(
    body: PageCapture, service: ResultService = Depends(get_result_service)
) -> dict[str, Any]:
    """Numbers the extension read from the user's own analytics page of one post."""
    return await service.capture_page(body.page_url, body.pairs, body.captured_at)


__all__ = ["router"]
