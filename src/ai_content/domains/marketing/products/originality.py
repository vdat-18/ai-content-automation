"""Originality guard: before a finished output is downloaded, tell how much it repeats the user's
other outputs.

TikTok keeps "unoriginal or reused material without anything new" out of For You, TikTok Shop
counts reposts "with small edits", and Meta and Douyin cut the reach of accounts that post
near-identical batches. This pipeline makes such batches cheaply (hook variants, replies and photo
posts reuse the same clips), so each output is compared with the others on four signals:

- the clips, keyframes or uploaded sources it reuses, by their ids;
- its voice-over, normalized, by word-sequence similarity;
- its on-screen opening line;
- a difference hash of one frame per second (or of each slide), which also catches a clip used in
  another kind of output.

The fingerprint of every output is kept (`marketing.output_fingerprints`) and taken again only
when the output file changes, so a comparison reads hashes and never decodes old videos.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import shutil
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from .embedding import dhash, difference_bits

FRAME_MATCH_BITS = 10  # two frames whose 64-bit hashes differ in this many bits look the same
NEAR = 0.5  # from this score an output is "near" another one
SAME = 0.9  # from this score it is a duplicate
SHOWN = 0.5  # a signal from this share is named as a reason
_FFMPEG_SECONDS = 120
_FRAME_BYTES = 8 * 9  # one grey 9x8 frame
# How much each signal counts: the picture most, since that is what a viewer and a checker see
_PICTURE, _VOICE, _HOOK = 0.6, 0.3, 0.1
_DIFFERENT, _NEAR_LEVEL, _DUPLICATE = "different", "near", "duplicate"
_HOOK_NOTE = (
    "Các bản hook dùng chung clip với video chính: đừng đăng tất cả trên cùng một tài khoản trong "
    "thời gian ngắn, hoặc làm mỗi bản khác cả cảnh mở đầu, giọng đọc và chữ trên màn hình."
)
_DONT_POST_BOTH = (
    "Nếu vẫn giữ cả hai: đừng đăng cả hai trên cùng một tài khoản trong thời gian ngắn (cùng ngày, "
    "cùng tuần)."
)


_HOOK_NOTE_EN = (
    "The hook versions share clips with the main video: do not post them all on one account in a "
    "short time, or make each one differ in the opening scene, the voice-over and the on-screen text."
)
_DONT_POST_BOTH_EN = (
    "If you keep both: do not post both on the same account close together (same day, same week)."
)


class OriginalityUnavailable(RuntimeError):
    """The fingerprint of an output could not be taken (no ffmpeg, or a file it cannot read)."""


@dataclass(frozen=True)
class OutputDraft:
    """A finished output as its maker sees it, before its fingerprint is taken."""

    output_id: str  # "video:<project>", "video:<project>/hook_1", "photos:<project>", "dub:<id>", "live:<id>/clip_1"
    kind: str  # video, hook, reply, silent, photos, dub or live
    group_id: str  # the project or dub it belongs to
    title: str
    files: tuple[Path, ...]  # the video, or the slides in order
    clips: tuple[str, ...]  # ids of the clips, keyframes or sources it is made from
    voiceover: str  # what the voice says (for a photo post: the text on the slides)
    hook: str  # the opening line shown on screen


class OriginalityRepository(Protocol):
    async def get(self, output_id: str) -> dict[str, Any] | None: ...

    async def save(self, fingerprint: dict[str, Any]) -> None: ...

    async def all(self) -> list[dict[str, Any]]: ...


def normalized(text: str) -> str:
    """Lowercase words without punctuation; Vietnamese marks stay, they tell words apart."""
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold()))


def text_similarity(first: str, second: str) -> float:
    """How much two normalized texts say the same words in the same order, from 0 to 1."""
    if not first or not second:
        return 0.0
    return SequenceMatcher(None, first.split(), second.split(), autojunk=False).ratio()


def visual_share(target: list[int], other: list[int]) -> float:
    """The share of the target's frames that look like some frame of the other output. Flat
    frames (hash 0: black, white, one colour) are left out, since they look like everything."""
    mine = np.array([h for h in target if h], dtype=np.uint64)
    theirs = np.array([h for h in other if h], dtype=np.uint64)
    if not mine.size or not theirs.size:
        return 0.0
    distance = np.bitwise_count(mine[:, None] ^ theirs[None, :]).min(axis=1)
    return float((distance <= FRAME_MATCH_BITS).mean())


def clip_share(target: list[str], other: list[str]) -> float:
    """The share of the target's clips (or keyframes, or sources) the other output also uses."""
    if not target:
        return 0.0
    theirs = set(other)
    return sum(1 for clip in target if clip in theirs) / len(target)


def image_hash(image: Path) -> int:
    return dhash(image.read_bytes())


async def video_hashes(video: Path) -> list[int]:
    """The difference hash of one frame per second of a video."""
    if shutil.which("ffmpeg") is None:
        raise OriginalityUnavailable("ffmpeg is not installed")
    process = await asyncio.create_subprocess_exec(
        "ffmpeg", "-v", "error", "-i", str(video), "-an",
        "-vf", "fps=1,scale=9:8:flags=lanczos,format=gray",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )  # fmt: skip
    try:
        raw, error = await asyncio.wait_for(process.communicate(), _FFMPEG_SECONDS)
    except TimeoutError as timeout:
        process.kill()
        await process.wait()
        raise OriginalityUnavailable("ffmpeg took too long to read the video") from timeout
    if process.returncode:
        raise OriginalityUnavailable(f"ffmpeg could not read the video: {error.decode()[-300:]}")
    frames = np.frombuffer(raw, dtype=np.uint8)
    usable = len(frames) // _FRAME_BYTES * _FRAME_BYTES
    grid = frames[:usable].reshape(-1, 8, 9).astype(np.int16)
    return [difference_bits(frame) for frame in grid]


def stamp_of(files: tuple[Path, ...]) -> str:
    """One sha256 over the files' contents: a new stamp means the output was made again."""
    digest = hashlib.sha256()
    for path in files:
        with path.open("rb") as content:
            digest.update(hashlib.file_digest(content, "sha256").digest())
    return digest.hexdigest()


async def fingerprint(draft: OutputDraft, stamp: str) -> dict[str, Any]:
    if draft.kind == "photos":
        hashes = [await asyncio.to_thread(image_hash, slide) for slide in draft.files]
    else:
        hashes = await video_hashes(draft.files[0])
    return {
        "output_id": draft.output_id,
        "kind": draft.kind,
        "group_id": draft.group_id,
        "title": draft.title,
        "stamp": stamp,
        "clips": list(draft.clips),
        "voiceover": normalized(draft.voiceover),
        "hook": normalized(draft.hook),
        "frames": [f"{value:016x}" for value in hashes],
    }


def _frames(fingerprint: dict[str, Any]) -> list[int]:
    return [int(value, 16) for value in fingerprint["frames"]]


def compare(target: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    """How much the target repeats the other output: each signal and the weighted score."""
    clips = clip_share(target["clips"], other["clips"])
    visual = visual_share(_frames(target), _frames(other))
    voice = text_similarity(target["voiceover"], other["voiceover"])
    same_hook = bool(target["hook"]) and target["hook"] == other["hook"]
    picture = max(clips, visual)
    return {
        "clips": clips,
        "visual": visual,
        "voice": voice,
        "same_hook": same_hook,
        # rounded so that a score meant to be exactly 0.9 (0.6 + 0.3) is not 0.8999999999999999
        "score": round(_PICTURE * picture + _VOICE * voice + _HOOK * same_hook, 6),
    }


def percent(score: float) -> int:
    """The score as a whole percent, rounded down so that "49%" is always "different" and "89%"
    never reads as a duplicate."""
    return int(score * 100 + 1e-6)


def display_name(fingerprint: dict[str, Any]) -> str:
    """How the verdict names an output, in Vietnamese."""
    title = fingerprint["title"] or fingerprint["group_id"]
    number = fingerprint["output_id"].rpartition("_")[2]
    return {
        "video": f"video “{title}”",
        "hook": f"bản hook {number} của “{title}”",
        "reply": f"video trả lời {number} của “{title}”",
        "silent": f"bản im lặng của “{title}”",
        "photos": f"bài ảnh “{title}”",
        "dub": f"video lồng tiếng “{title}”",
        "live": f"clip LIVE {number} của “{title}”",
    }[fingerprint["kind"]]


def _display_name_en(fingerprint: dict[str, Any]) -> str:
    title = fingerprint["title"] or fingerprint["group_id"]
    number = fingerprint["output_id"].rpartition("_")[2]
    return {
        "video": f"video “{title}”",
        "hook": f"hook version {number} of “{title}”",
        "reply": f"reply video {number} of “{title}”",
        "silent": f"silent version of “{title}”",
        "photos": f"photo post “{title}”",
        "dub": f"dubbed video “{title}”",
        "live": f"LIVE clip {number} of “{title}”",
    }[fingerprint["kind"]]


def _reasons_en(target: dict[str, Any], parts: dict[str, Any]) -> list[str]:
    reasons = []
    if parts["clips"]:
        used = len(target["clips"])
        reused = round(parts["clips"] * used)
        reasons.append(f"Reuses {reused}/{used} identical scenes (clips, images or source videos).")
    if parts["visual"] >= SHOWN:
        reasons.append(
            f"The picture is {round(parts['visual'] * 100)}% the same (compared per second)."
        )
    if parts["voice"] >= SHOWN:
        what = "The text on the slides" if target["kind"] == "photos" else "The voice-over"
        reasons.append(f"{what} is {round(parts['voice'] * 100)}% the same.")
    if parts["same_hook"]:
        reasons.append("Same opening line on screen.")
    return reasons


def _fixes_en(kind: str, parts: dict[str, Any]) -> list[str]:
    fixes = []
    if parts["voice"] >= SHOWN or parts["same_hook"]:
        fixes.append(
            "Write new text on the slides, above all the first one (free)."
            if kind == "photos"
            else "Write a new opening line and voice-over (costs one voice recording, no clip)."
        )
    if max(parts["clips"], parts["visual"]) >= SHOWN:
        fixes.append(
            {
                "photos": "Replace the first slide with a new scene image.",
                "dub": "Film a new part of your own (your face, voice or the real product) to open with.",
                "live": "Pick another part of the LIVE, or cut from a different LIVE.",
            }.get(kind, "Replace the opening scene with a new clip (one video request).")
        )
        if kind not in ("dub", "live"):
            fixes.append(
                "Film a part of your own (your face, voice or the real product) and put it first."
            )
    fixes.append(_DONT_POST_BOTH_EN)
    return fixes


def _reasons(target: dict[str, Any], parts: dict[str, Any]) -> list[str]:
    reasons = []
    if parts["clips"]:
        used = len(target["clips"])
        reused = round(parts["clips"] * used)
        reasons.append(f"Dùng lại {reused}/{used} cảnh (clip, ảnh hoặc video nguồn) giống hệt.")
    if parts["visual"] >= SHOWN:
        reasons.append(f"Hình giống {round(parts['visual'] * 100)}% (so từng giây).")
    if parts["voice"] >= SHOWN:
        what = "Chữ trên ảnh" if target["kind"] == "photos" else "Lời đọc"
        reasons.append(f"{what} giống {round(parts['voice'] * 100)}%.")
    if parts["same_hook"]:
        reasons.append("Cùng câu mở đầu trên màn hình.")
    return reasons


def _fixes(kind: str, parts: dict[str, Any]) -> list[str]:
    """What to change, cheapest first."""
    fixes = []
    if parts["voice"] >= SHOWN or parts["same_hook"]:
        fixes.append(
            "Viết chữ mới trên ảnh, nhất là ảnh đầu (không tốn gì)."
            if kind == "photos"
            else "Viết câu mở đầu và lời đọc mới (chỉ tốn một lần đọc giọng, không tốn clip)."
        )
    if max(parts["clips"], parts["visual"]) >= SHOWN:
        fixes.append(
            {
                "photos": "Đổi ảnh đầu bằng một ảnh cảnh mới.",
                "dub": "Quay đoạn của riêng bạn mới (mặt, giọng hoặc sản phẩm thật) để mở đầu.",
                "live": "Chọn một đoạn khác của buổi LIVE, hoặc cắt từ buổi LIVE khác.",
            }.get(kind, "Thay cảnh mở đầu bằng một clip mới (một lần gọi video).")
        )
        if kind not in ("dub", "live"):
            fixes.append(
                "Tự quay một đoạn của riêng bạn (mặt, giọng hoặc sản phẩm thật) và đặt ở đầu."
            )
    fixes.append(_DONT_POST_BOTH)
    return fixes


def verdict(target: dict[str, Any], others: list[dict[str, Any]]) -> dict[str, Any]:
    """The verdict on the target against the closest other output, in Vietnamese (the posting
    checklist) and under `en` in English (the screen)."""
    scored = [(compare(target, other), other) for other in others]
    best = max(scored, key=lambda pair: pair[0]["score"], default=None)
    hook_note = _HOOK_NOTE if target["kind"] == "hook" else ""
    if best is None or best[0]["score"] < NEAR:
        return {
            "level": _DIFFERENT,
            "verdict": "Khác biệt",
            "percent": percent(best[0]["score"]) if best else 0,
            "match": None,
            "reasons": [],
            "fixes": [],
            "hook_note": hook_note,
            "compared": len(others),
            "en": {
                "verdict": "Different",
                "reasons": [],
                "fixes": [],
                "hook_note": _HOOK_NOTE_EN if target["kind"] == "hook" else "",
            },
        }
    parts, other = best
    shown = percent(parts["score"])
    name = display_name(other)
    duplicate = parts["score"] >= SAME
    name_en = _display_name_en(other)
    return {
        "level": _DUPLICATE if duplicate else _NEAR_LEVEL,
        "verdict": f"Trùng với {name} ({shown}%)" if duplicate else f"Gần giống {name} ({shown}%)",
        "percent": shown,
        "match": {"output_id": other["output_id"], "kind": other["kind"], "name": name},
        "reasons": _reasons(target, parts),
        "fixes": _fixes(target["kind"], parts),
        "hook_note": hook_note or (_HOOK_NOTE if other["kind"] == "hook" else ""),
        "compared": len(others),
        # the same verdict in English, for the screen; the Vietnamese above goes into the checklist
        "en": {
            "verdict": f"{'Duplicate of' if duplicate else 'Close to'} {name_en} ({shown}%)",
            "reasons": _reasons_en(target, parts),
            "fixes": _fixes_en(target["kind"], parts),
            "hook_note": _HOOK_NOTE_EN
            if (target["kind"] == "hook" or other["kind"] == "hook")
            else "",
        },
    }


def checklist_lines(result: dict[str, Any]) -> list[str]:
    """The originality verdict as posting checklist steps."""
    if result["level"] == _DIFFERENT:
        lines = [
            f"Kiểm tra trùng lặp: khác biệt so với {result['compared']} video và bài ảnh đã làm."
        ]
    else:
        lines = [
            f"Kiểm tra trùng lặp: {result['verdict']}. {' '.join(result['reasons'])}",
            f"Cách sửa rẻ nhất: {result['fixes'][0]}",
        ]
    if result["hook_note"]:
        lines.append(result["hook_note"])
    return lines


class OriginalityGuard:
    """Keep the fingerprint of every output current and compare one with all the others."""

    def __init__(self, repository: OriginalityRepository) -> None:
        self._repository = repository

    async def refresh(self, drafts: list[OutputDraft]) -> None:
        """Take the fingerprint of the outputs whose file changed since it was last taken."""
        for draft in drafts:
            stamp = await asyncio.to_thread(stamp_of, draft.files)
            stored = await self._repository.get(draft.output_id)
            if stored is None or stored["stamp"] != stamp:
                await self._repository.save(await fingerprint(draft, stamp))

    async def check(self, output_id: str) -> dict[str, Any] | None:
        """The verdict on one output against every other one; None before its fingerprint is
        taken (see refresh)."""
        everything = await self._repository.all()
        target = next((f for f in everything if f["output_id"] == output_id), None)
        if target is None:
            return None
        return verdict(target, [f for f in everything if f["output_id"] != output_id])
