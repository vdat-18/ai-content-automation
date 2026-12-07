"""Dubbing videos of other creators into Vietnamese, with the source kept and shown."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from loguru import logger
from pydantic import BaseModel, Field

from ai_content.domains.marketing.products.clips import StitchUnavailable
from ai_content.domains.marketing.products.dubbing import DubUnavailable
from ai_content.domains.marketing.products.dubs import DubService
from ai_content.domains.marketing.products.originality import (
    OriginalityGuard,
    OriginalityUnavailable,
    checklist_lines,
)
from ai_content.domains.marketing.products.preflight import checklist_line

from .dependencies import (
    dub_scope_for,
    get_dub_service,
    get_originality_guard,
    get_runtime_settings,
)

router = APIRouter(prefix="/api/v1/dubs", tags=["dubs"])

VIDEO_TYPES = {"video/mp4", "video/quicktime", "video/webm"}
MAX_SOURCE_BYTES = 150 * 1024 * 1024
# A step runs here, not in the browser, so closing the page does not stop it
_tasks: set[asyncio.Task[None]] = set()
# One video is worked on at a time; the others wait their turn (bounded use of the paid models)
_lane = asyncio.Semaphore(1)


def _media_root() -> Path:
    return get_runtime_settings().data_root / "media"


@router.put("/upload")
async def upload_source(
    request: Request,
    source_url: str = Query(min_length=1, max_length=2000),
    creator: str = Query(default="", max_length=200),
    title: str = Query(default="", max_length=400),
    rights: str = Query(default=""),
    start: float = Query(default=0.0, ge=0),
    end: float | None = Query(default=None, gt=0),
    service: DubService = Depends(get_dub_service),
) -> dict[str, Any]:
    """Keep a video (or the part from `start` to `end` seconds) and where it came from; the
    sender confirms they may reuse it."""
    if rights != "confirmed":
        raise HTTPException(
            status_code=422, detail="Confirm that you have the right to reuse this video"
        )
    kind = request.headers.get("content-type", "").split(";")[0].strip()
    if kind not in VIDEO_TYPES:
        raise HTTPException(status_code=415, detail=f"Use one of {sorted(VIDEO_TYPES)}")
    content = await request.body()
    if not content:
        raise HTTPException(status_code=422, detail="The file is empty")
    if len(content) > MAX_SOURCE_BYTES:
        raise HTTPException(status_code=413, detail="The video is larger than 150 MB")
    try:
        return await service.create(
            _media_root(), content, source_url, creator, title, start=start, end=end
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except DubUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("")
async def list_dubs(service: DubService = Depends(get_dub_service)) -> list[dict[str, Any]]:
    return await service.list()


async def _existing(service: DubService, dub_id: str) -> dict[str, Any]:
    record = await service.get(dub_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No such dub")
    return record


@router.get("/{dub_id}")
async def get_dub(dub_id: str, service: DubService = Depends(get_dub_service)) -> dict[str, Any]:
    return await _existing(service, dub_id)


class LineEdit(BaseModel):
    index: int = Field(ge=0)
    text: str = Field(max_length=2000)


class LinesUpdate(BaseModel):
    lines: list[LineEdit]


@router.put("/{dub_id}/lines")
async def edit_lines(
    dub_id: str, body: LinesUpdate, service: DubService = Depends(get_dub_service)
) -> dict[str, Any]:
    """Change the Vietnamese lines before they are read aloud."""
    await _existing(service, dub_id)
    try:
        record = await service.edit_lines(dub_id, {line.index: line.text for line in body.lines})
    except (ValueError, DubUnavailable) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    assert record is not None
    return record


async def _background(
    open_scope: Callable[[], Any],
    dub_id: str,
    step: Callable[[DubService], Awaitable[Any]],
) -> None:
    try:
        if _lane.locked():
            async with open_scope() as service:
                await service.mark(dub_id, "running", "Waiting for the video before it")
        async with _lane, open_scope() as service:
            await step(service)
        return
    except (DubUnavailable, StitchUnavailable) as error:
        logger.warning("Dub {} stopped: {}", dub_id, str(error)[:500])
        message = str(error)[:500]
    except Exception as error:  # noqa: BLE001
        logger.exception("Dub {} crashed", dub_id)
        message = str(error)[:300]
    async with open_scope() as service:
        await service.mark(dub_id, "failed", message)


async def _start(
    request: Request,
    service: DubService,
    dub_id: str,
    step: Callable[[DubService], Awaitable[Any]],
) -> dict[str, Any]:
    record = await _existing(service, dub_id)
    if record["status"] == "running":
        raise HTTPException(status_code=409, detail="This video is already being worked on")
    await service.mark(dub_id, "running", "Starting")
    task = asyncio.create_task(_background(dub_scope_for(request), dub_id, step))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return await _existing(service, dub_id)


class DubRequest(BaseModel):
    captions: bool = True
    music: bool = True
    original: bool = False
    ad_label: bool = True  # the video sells something: "Quảng cáo" on the picture


class TranslateRequest(DubRequest):
    then_dub: bool = False  # go on to the dubbed video without stopping for the lines


@router.post("/{dub_id}/translate")
async def translate(
    dub_id: str,
    request: Request,
    body: TranslateRequest | None = None,
    service: DubService = Depends(get_dub_service),
) -> dict[str, Any]:
    """Listen to the video and write the Vietnamese lines, in the background; with `then_dub`
    the dubbed video is made right after."""
    options = body or TranslateRequest()

    async def step(s: DubService) -> None:
        await s.translate(dub_id, _media_root())
        if options.then_dub:
            await s.dub(
                dub_id,
                _media_root(),
                captions=options.captions,
                music=options.music,
                original=options.original,
                ad_label=options.ad_label,
            )

    return await _start(request, service, dub_id, step)


@router.post("/{dub_id}/dub")
async def dub_video(
    dub_id: str,
    body: DubRequest,
    request: Request,
    service: DubService = Depends(get_dub_service),
) -> dict[str, Any]:
    """Read the lines aloud and mix the dubbed video, in the background."""
    record = await _existing(service, dub_id)
    if not record["segments"]:
        raise HTTPException(status_code=409, detail="Translate the video first")
    return await _start(
        request,
        service,
        dub_id,
        lambda s: s.dub(
            dub_id,
            _media_root(),
            captions=body.captions,
            music=body.music,
            original=body.original,
            ad_label=body.ad_label,
        ),
    )


@router.get("/{dub_id}/usage")
async def usage(dub_id: str, service: DubService = Depends(get_dub_service)) -> dict[str, Any]:
    """The paid calls made for this video, by kind."""
    report = await service.usage(dub_id)
    if report is None:
        raise HTTPException(status_code=404, detail="No such dub")
    return report


async def _file(service: DubService, dub_id: str, name: str, kind: str, **options: Any):
    await _existing(service, dub_id)
    path = await service.media(_media_root()).fetch(f"dubs/{dub_id}/{name}")
    if path is None:
        raise HTTPException(status_code=404, detail="That file is not made yet")
    return FileResponse(path, media_type=kind, headers={"Cache-Control": "no-cache"}, **options)


@router.get("/{dub_id}/source")
async def source_video(dub_id: str, service: DubService = Depends(get_dub_service)):
    return await _file(service, dub_id, "source.mp4", "video/mp4")


@router.put("/{dub_id}/own")
async def add_own_part(
    dub_id: str, request: Request, service: DubService = Depends(get_dub_service)
) -> dict[str, Any]:
    """Keep the person's own part (their face, voice or the real product) that opens the dub."""
    record = await _existing(service, dub_id)
    if record["status"] == "running":
        raise HTTPException(status_code=409, detail="This video is being worked on right now")
    kind = request.headers.get("content-type", "").split(";")[0].strip()
    if kind not in VIDEO_TYPES:
        raise HTTPException(status_code=415, detail=f"Use one of {sorted(VIDEO_TYPES)}")
    content = await request.body()
    if not content:
        raise HTTPException(status_code=422, detail="The file is empty")
    if len(content) > MAX_SOURCE_BYTES:
        raise HTTPException(status_code=413, detail="The video is larger than 150 MB")
    try:
        updated = await service.add_own_part(dub_id, _media_root(), content)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except (DubUnavailable, StitchUnavailable) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    assert updated is not None
    return updated


@router.get("/{dub_id}/own")
async def own_part(dub_id: str, service: DubService = Depends(get_dub_service)):
    return await _file(service, dub_id, "own.mp4", "video/mp4")


@router.get("/{dub_id}/video")
async def dubbed_video(
    dub_id: str, download: bool = False, service: DubService = Depends(get_dub_service)
):
    """The dub to watch; to download, the video to post: the own part, then the dub."""
    if not download:
        return await _file(service, dub_id, "dub.mp4", "video/mp4")
    await _existing(service, dub_id)
    try:
        path = await service.final_video(dub_id, _media_root())
    except DubUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return FileResponse(path, media_type="video/mp4", filename=f"{dub_id}.mp4")


@router.get("/{dub_id}/cover")
async def cover(dub_id: str, service: DubService = Depends(get_dub_service)):
    return await _file(service, dub_id, "cover.jpg", "image/jpeg")


@router.get("/{dub_id}/subtitles.srt")
async def subtitles(dub_id: str, service: DubService = Depends(get_dub_service)) -> Response:
    """The Vietnamese lines as SubRip subtitles, as edited."""
    record = await _existing(service, dub_id)
    return _text_file(service.subtitles(record), f"{dub_id}.srt", "application/x-subrip")


@router.get("/{dub_id}/transcript.txt")
async def transcript(dub_id: str, service: DubService = Depends(get_dub_service)) -> Response:
    """The source and Vietnamese lines with times and flagged words."""
    record = await _existing(service, dub_id)
    return _text_file(service.transcript(record), f"{dub_id}_transcript.txt", "text/plain")


def _text_file(content: str, filename: str, kind: str) -> Response:
    return Response(
        content,
        media_type=f"{kind}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _originality(
    service: DubService, guard: OriginalityGuard, dub_id: str
) -> dict[str, Any] | None:
    """The verdict on the video to post; None before it is made (it needs the own part)."""
    draft = await service.originality_draft(dub_id, _media_root())
    if draft is None:
        return None
    await guard.refresh([draft])
    return await guard.check(draft.output_id)


@router.get("/{dub_id}/originality")
async def originality(
    dub_id: str,
    service: DubService = Depends(get_dub_service),
    guard: OriginalityGuard = Depends(get_originality_guard),
) -> dict[str, Any]:
    """How much the video to post repeats the user's other outputs, with what to change; a
    warning, never a block (the own part stays required)."""
    await _existing(service, dub_id)
    try:
        result = await _originality(service, guard, dub_id)
    except OriginalityUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if result is None:
        raise HTTPException(status_code=404, detail="The video to post is not made yet")
    return result


@router.get("/{dub_id}/preflight")
async def preflight(
    dub_id: str,
    service: DubService = Depends(get_dub_service),
    guard: OriginalityGuard = Depends(get_originality_guard),
) -> dict[str, Any]:
    """The "Ready to post?" checks of the dubbed video, from its stored originality fingerprint;
    never a block."""
    await _existing(service, dub_id)
    result = await service.preflight(dub_id, _media_root(), await guard.check(f"dub:{dub_id}"))
    if result is None:
        raise HTTPException(status_code=404, detail="The video is not made yet")
    return result


@router.get("/{dub_id}/package")
async def package(
    dub_id: str,
    service: DubService = Depends(get_dub_service),
    guard: OriginalityGuard = Depends(get_originality_guard),
) -> Response:
    """The video (own part first), cover, caption, source and checklist in one zip; the
    checklist ends with the originality verdict."""
    await _existing(service, dub_id)
    try:
        result = await _originality(service, guard, dub_id)
    except OriginalityUnavailable as error:
        logger.warning("No originality check for dub {}: {}", dub_id, error)
        result = None
    notes = tuple(checklist_lines(result)) if result else ()
    ready = await service.preflight(dub_id, _media_root(), result)
    if ready:
        notes = (*notes, checklist_line(ready))
    try:
        content = await service.package_zip(dub_id, _media_root(), notes)
    except DubUnavailable as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return Response(
        content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{dub_id}.zip"'},
    )


@router.delete("/{dub_id}")
async def delete_dub(
    dub_id: str, service: DubService = Depends(get_dub_service)
) -> dict[str, bool]:
    record = await _existing(service, dub_id)
    if record["status"] == "running":
        raise HTTPException(status_code=409, detail="This video is being worked on right now")
    await service.remove(dub_id, _media_root())
    return {"deleted": True}
