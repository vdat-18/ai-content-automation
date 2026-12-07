"""Comments read by the extension under the user's own videos, and what they ask."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from ai_content.domains.marketing.products.comments import CommentNotFound, CommentService

from .dependencies import get_comment_service

router = APIRouter(prefix="/api/v1/comments", tags=["comments"])


class CommentRow(BaseModel):
    """One comment as the page showed it; the commenter's name is never sent."""

    text: str = Field(min_length=1, max_length=2000)
    likes: str | None = Field(default=None, max_length=30)
    author_replied: bool = False
    time_text: str | None = Field(default=None, max_length=100)


class CommentCapture(BaseModel):
    video_url: str = Field(pattern=r"^https?://\S+$", max_length=2000)
    comments: list[CommentRow] = Field(min_length=1, max_length=500)
    captured_at: AwareDatetime | None = None


@router.post("/capture")
async def capture(
    body: CommentCapture, service: CommentService = Depends(get_comment_service)
) -> dict[str, Any]:
    try:
        return await service.capture(
            body.video_url, [row.model_dump() for row in body.comments], body.captured_at
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/posts/{post_id}")
async def post_comments(
    post_id: str, service: CommentService = Depends(get_comment_service)
) -> dict[str, Any]:
    """The comments of one ledger post: counts by topic, top unanswered questions and doubts."""
    try:
        return await service.for_post(post_id)
    except CommentNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


__all__ = ["router"]
