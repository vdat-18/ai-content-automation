"""Clips cut from the user's own LIVE recording."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from loguru import logger
from pydantic import BaseModel, Field

from ai_content.domains.marketing.products.clips import StitchUnavailable
from ai_content.domains.marketing.products.lives import MAX_BYTES, LiveService, LiveUnavailable
from ai_content.domains.marketing.products.originality import (
    OriginalityGuard,
    OriginalityUnavailable,
    checklist_lines,
)

from .dependencies import (
    get_live_service,
    get_originality_guard,
    get_runtime_settings,
    live_scope_for,
)

router = APIRouter(prefix="/api/v1/lives", tags=["lives"])

VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm"}
# A step runs here, not in the browser, so closing the page does not stop it
_tasks: set[asyncio.Task[None]] = set()
# One recording is worked on at a time: listening to three hours takes the whole machine
_lane = asyncio.Semaphore(1)


def _media_root() -> Path:
    return get_runtime_settings().data_root / "media"


@router.put("/upload")
async def upload_recording(
    request: Request,
    title: str = Query(default="", max_length=400),
    own_live: str = Query(default=""),
    service: LiveService = Depends(get_live_service),
) -> dict[str, Any]:
    """Keep a LIVE recording; the sender confirms it is their own LIVE. The file is written to
    disk as it arrives, so a long recording does not sit in memory."""
    if own_live != "confirmed":
        raise HTTPException(status_code=422, detail="Confirm that this is your own LIVE")
    kind = request.headers.get("content-type", "").split(";")[0].strip()
    if kind not in VIDEO_TYPES:
        raise HTTPException(status_code=415, detail=f"Use one of {sorted(VIDEO_TYPES)}")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The recording is larger than 4 GB")
    incoming = _media_root() / "lives" / f"incoming-{uuid.uuid4().hex}"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    received = 0
    try:
        with incoming.open("wb") as out:
            async for chunk in request.stream():
                received += len(chunk)
                if received > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="The recording is larger than 4 GB")
                await asyncio.to_thread(out.write, chunk)
        if not received:
            raise HTTPException(status_code=422, detail="The file is empty")
        return await service.create(_media_root(), incoming, title)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except LiveUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    finally:
        incoming.unlink(missing_ok=True)


@router.get("")
async def list_lives(service: LiveService = Depends(get_live_service)) -> list[dict[str, Any]]:
    return await service.list()


async def _existing(service: LiveService, live_id: str) -> dict[str, Any]:
    record = await service.get(live_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No such LIVE recording")
    return record


@router.get("/{live_id}")
async def get_live(
    live_id: str, service: LiveService = Depends(get_live_service)
) -> dict[str, Any]:
    return await _existing(service, live_id)


async def _background(
    open_scope: Callable[[], Any],
    live_id: str,
    step: Callable[[LiveService], Awaitable[Any]],
) -> None:
    try:
        if _lane.locked():
            async with open_scope() as service:
                await service.mark(live_id, "running", "Waiting for the recording before it")
        async with _lane, open_scope() as service:
            await step(service)
        return
    except (LiveUnavailable, StitchUnavailable) as error:
        logger.warning("LIVE {} stopped: {}", live_id, str(error)[:500])
        message = str(error)[:500]
    except Exception as error:  # noqa: BLE001
        logger.exception("LIVE {} crashed", live_id)
        message = str(error)[:300]
    async with open_scope() as service:
        await service.mark(live_id, "failed", message)


async def _start(
    request: Request,
    service: LiveService,
    live_id: str,
    step: Callable[[LiveService], Awaitable[Any]],
) -> dict[str, Any]:
    record = await _existing(service, live_id)
    if record["status"] == "running":
        raise HTTPException(status_code=409, detail="This recording is already being worked on")
    await service.mark(live_id, "running", "Starting")
    task = asyncio.create_task(_background(live_scope_for(request), live_id, step))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return await _existing(service, live_id)


@router.post("/{live_id}/analyze")
async def analyze(
    live_id: str, request: Request, service: LiveService = Depends(get_live_service)
) -> dict[str, Any]:
    """Listen to the recording (once) and find where each product is talked about, in the
    background. Run again to look for the products collected since."""
    return await _start(request, service, live_id, lambda s: s.analyze(live_id, _media_root()))


class ManualClip(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    product_id: str | None = Field(default=None, max_length=200)


@router.post("/{live_id}/candidates")
async def add_candidate(
    live_id: str, body: ManualClip, service: LiveService = Depends(get_live_service)
) -> dict[str, Any]:
    """Add a clip by its start and end seconds."""
    record = await _existing(service, live_id)
    if record["status"] == "running":
        raise HTTPException(status_code=409, detail="This recording is being worked on right now")
    try:
        return await service.add_manual(live_id, body.start, body.end, body.product_id)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except LiveUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


class CutRequest(BaseModel):
    candidate_ids: list[str] = Field(min_length=1, max_length=50)
    captions: bool = True
    music: bool = False  # the LIVE sound stays either way
    price: bool = False  # the price sticker, from the product's collected data
    ad_label: bool = True  # "Quảng cáo" on the picture and #quangcao in the caption


@router.post("/{live_id}/cut")
async def cut(
    live_id: str,
    body: CutRequest,
    request: Request,
    service: LiveService = Depends(get_live_service),
) -> dict[str, Any]:
    """Cut a clip for each picked stretch, in the background."""
    record = await _existing(service, live_id)
    if not record["transcribed"]:
        raise HTTPException(status_code=409, detail="Listen to the recording first")
    known = {c["id"] for c in record["candidates"]}
    if not set(body.candidate_ids) <= known:
        raise HTTPException(status_code=422, detail="Some stretches do not exist any more")
    return await _start(
        request,
        service,
        live_id,
        lambda s: s.cut(
            live_id,
            _media_root(),
            body.candidate_ids,
            captions=body.captions,
            music=body.music,
            price=body.price,
            ad_label=body.ad_label,
        ),
    )


async def _file(service: LiveService, live_id: str, path: str, kind: str, **options: Any):
    await _existing(service, live_id)
    found = await service.media(_media_root()).fetch(f"lives/{live_id}/{path}")
    if found is None:
        raise HTTPException(status_code=404, detail="That file is not made yet")
    return FileResponse(found, media_type=kind, headers={"Cache-Control": "no-cache"}, **options)


@router.get("/{live_id}/source")
async def source_video(live_id: str, service: LiveService = Depends(get_live_service)):
    """The recording, to watch a stretch before cutting it."""
    return await _file(service, live_id, "source.mp4", "video/mp4")


@router.get("/{live_id}/clips/{number}/video")
async def clip_video(
    live_id: str,
    number: int,
    download: bool = False,
    service: LiveService = Depends(get_live_service),
):
    await _existing(service, live_id)
    try:
        path = await service.clip_file(live_id, number, _media_root(), "clip.mp4")
    except LiveUnavailable as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return FileResponse(
        path,
        media_type="video/mp4",
        headers={"Cache-Control": "no-cache"},
        filename=f"{live_id}_clip_{number}.mp4" if download else None,
    )


@router.get("/{live_id}/clips/{number}/cover")
async def clip_cover(live_id: str, number: int, service: LiveService = Depends(get_live_service)):
    return await _file(service, live_id, f"clip_{number}/cover.jpg", "image/jpeg")


async def _originality(
    service: LiveService, guard: OriginalityGuard, live_id: str, number: int
) -> dict[str, Any] | None:
    draft = await service.originality_draft(live_id, number, _media_root())
    if draft is None:
        return None
    await guard.refresh([draft])
    return await guard.check(draft.output_id)


@router.get("/{live_id}/clips/{number}/originality")
async def originality(
    live_id: str,
    number: int,
    service: LiveService = Depends(get_live_service),
    guard: OriginalityGuard = Depends(get_originality_guard),
) -> dict[str, Any]:
    """How much the clip repeats the user's other outputs, with what to change; a warning,
    never a block."""
    await _existing(service, live_id)
    try:
        result = await _originality(service, guard, live_id, number)
    except OriginalityUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if result is None:
        raise HTTPException(status_code=404, detail="The clip is not made yet")
    return result


@router.get("/{live_id}/clips/{number}/package")
async def package(
    live_id: str,
    number: int,
    service: LiveService = Depends(get_live_service),
    guard: OriginalityGuard = Depends(get_originality_guard),
) -> Response:
    """The clip, its cover, caption and checklist in one zip; the checklist ends with the
    originality verdict."""
    await _existing(service, live_id)
    try:
        result = await _originality(service, guard, live_id, number)
    except OriginalityUnavailable as error:
        logger.warning("No originality check for LIVE {} clip {}: {}", live_id, number, error)
        result = None
    notes = tuple(checklist_lines(result)) if result else ()
    try:
        content = await service.package_zip(live_id, number, _media_root(), notes)
    except LiveUnavailable as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return Response(
        content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{live_id}_clip_{number}.zip"'},
    )


@router.delete("/{live_id}")
async def delete_live(
    live_id: str, service: LiveService = Depends(get_live_service)
) -> dict[str, bool]:
    record = await _existing(service, live_id)
    if record["status"] == "running":
        raise HTTPException(status_code=409, detail="This recording is being worked on right now")
    await service.remove(live_id, _media_root())
    return {"deleted": True}
