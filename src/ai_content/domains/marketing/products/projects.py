"""A product can have many videos: each one is a project whose id is the product id plus a suffix.

Everything made for one video (brief, images, clips, voice, video) is stored under its project id.
A project id without a suffix is the first video of the product, made before there were many.
"""

from __future__ import annotations

from typing import Any

SEPARATOR = "-v"


def product_of(project_id: str) -> str:
    """The product a project (one video) belongs to."""
    return project_id.partition(SEPARATOR)[0]


def next_stage(
    record: dict[str, Any] | None, keyframes: list[dict[str, Any]], has_video: bool
) -> tuple[str | None, str]:
    """The run that takes a video one step further, as the studio's buttons would, and why not.

    Returns ("images", "") to write the script and the first image or to make the other scenes,
    ("video", "") once every scene is approved, or (None, reason) when a person must look first.
    """
    if has_video:
        return None, "The video is made"
    if record is None:
        return "images", ""
    shots = len(record["brief"].get("shots") or [])
    status = {k["shot_index"]: k.get("status") for k in keyframes}
    if status.get(0) == "ready":
        return None, "The first image waits for your review"
    if status.get(0) != "approved":
        return "images", ""
    if len(status) < shots:
        return "images", ""
    if all(status.get(index) == "approved" for index in range(shots)):
        return "video", ""
    return None, "Some scenes wait for your review"
