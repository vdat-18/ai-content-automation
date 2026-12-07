"""Run the whole video pipeline for one product on the server, one stage after another."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

from .briefing import BriefGenerationError, BriefUnavailable
from .clips import StitchUnavailable
from .posting import PostingPackageError
from .references import ProfileGenerationError
from .service import KeyframeUnavailable, ProductCatalogService

CLIP_POLL_SECONDS = 5.0
CLIP_WAIT_SECONDS = 20 * 60

# Stops that are expected: the message tells the user what to do before running again.
EXPECTED_STOPS = (
    BriefUnavailable,
    BriefGenerationError,
    ProfileGenerationError,
    KeyframeUnavailable,
    StitchUnavailable,
    PostingPackageError,
)


class PipelineStopped(RuntimeError):
    """The run cannot go on without the user; the message says what to look at."""


async def run_pipeline(
    service: ProductCatalogService,
    product_id: str,
    media_root: Path,
    *,
    idea: str,
    video_seconds: int,
    report: Callable[[str], None],
    poll_seconds: float = CLIP_POLL_SECONDS,
    until: str = "video",
    persona_id: str | None = None,
    video_format: str = "review",
    hook_type: str = "",
) -> None:
    """Brief, references, keyframes, clips, voice-over, video and post text, resuming what exists.

    Nothing is approved here: a person approves every image. Anything already approved or made is
    kept. The run stops with PipelineStopped when a result needs a human look (an image that is
    not approved yet, a failed or flagged clip) instead of paying for more.
    With until="script" it ends once the script is written. With until="images" it makes the
    first image and ends so a person can look at it; once that one is approved, it makes the other
    images and ends again. With until="video" every image must be approved already.
    """
    record = await service.get_brief(product_id)
    if record is None:
        report("Writing storyboard brief")
        persona_id, photos = await service.brief_persona(media_root, persona_id)
        record = await service.create_brief(
            product_id, idea, video_seconds, photos, persona_id, video_format, hook_type
        )
        if record is None:
            raise PipelineStopped("Product not captured")
    chosen = record["brief"].get("shot_references") or []
    if until != "video" and (
        len(chosen) < len(record["brief"].get("shots") or []) or not all(chosen)
    ):
        report("Choosing reference photos")
        record = await service.match_references(product_id) or record
    if until == "script":
        return
    shot_count = len(record["brief"].get("shots") or [])

    keyframes = {k["shot_index"]: k for k in await service.list_keyframes(product_id)}
    master = keyframes.get(0, {})
    if master.get("status") != "approved":
        if until == "video" or master.get("status") == "ready":
            raise PipelineStopped(
                "Approve the first image on this page: the other scenes are made to match it"
            )
        report("Generating master keyframe")
        made = {
            k["shot_index"]: k
            for k in await service.generate_keyframes(product_id, media_root, 0) or []
        }
        master = made.get(0, {})
        if master.get("status") != "ready":
            raise PipelineStopped(
                f"Master keyframe failed: {master.get('error') or 'no image'}. "
                "Retry it on this page"
            )
        return  # a person looks at the first image before the others are made

    if until == "images":
        report("Generating remaining scene keyframes")
        await service.generate_keyframes(product_id, media_root)
        return
    keyframes = {k["shot_index"]: k for k in await service.list_keyframes(product_id)}
    to_approve = [
        index + 1
        for index in range(shot_count)
        if keyframes.get(index, {}).get("status") != "approved"
    ]
    if to_approve:
        shots = ", ".join(str(number) for number in to_approve)
        raise PipelineStopped(f"Approve the images of shot {shots} on this page first")

    report("Creating video clips (this takes a few minutes)")
    clips = await service.clips(product_id, media_root)
    if sum(clip["status"] in ("ready", "processing") for clip in clips) < shot_count:
        if not clips and shot_count > 1:
            # the first clip alone: if it is bad, the run stops before the rest are paid for
            report("Making the first clip alone to check it before the rest")
            await service.generate_clips(product_id, media_root, 0)
            await _wait_for_clips(service, product_id, media_root, 1, poll_seconds)
        await service.generate_clips(product_id, media_root)
    await _wait_for_clips(service, product_id, media_root, shot_count, poll_seconds)

    report("Synthesizing voiceover")
    await service.create_voiceover(product_id, media_root)
    report("Stitching final video with transitions and music")
    await service.build_video(product_id, media_root, captions=True, stickers=True)
    report("Writing TikTok caption and hashtags")
    await service.create_post_package(product_id)


async def _wait_for_clips(
    service: ProductCatalogService,
    product_id: str,
    media_root: Path,
    shot_count: int,
    poll_seconds: float,
) -> None:
    waited = 0.0
    while True:
        # each call also collects the video jobs that have finished
        clips = await service.clips(product_id, media_root)
        failed = [clip for clip in clips if clip["status"] == "failed"]
        if failed:
            shots = ", ".join(str(clip["shot_index"] + 1) for clip in failed)
            raise PipelineStopped(
                f"The clip of shot {shots} failed: {failed[0]['error'] or 'video job failed'}. "
                "Make it again from the scenes list below"
            )
        if sum(clip["status"] == "ready" for clip in clips) >= shot_count:
            flagged = [clip for clip in clips if clip["qa_problem"]]
            if flagged:
                shots = ", ".join(str(clip["shot_index"] + 1) for clip in flagged)
                raise PipelineStopped(
                    f"The clip of shot {shots} looks wrong ({flagged[0]['qa_problem']}). "
                    "Below, make it again or use it as it is"
                )
            return
        if waited >= CLIP_WAIT_SECONDS:
            raise PipelineStopped("The clips are still being made; come back to this page later")
        await asyncio.sleep(poll_seconds)
        waited += poll_seconds
