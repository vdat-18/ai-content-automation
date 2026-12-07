"""Subtitle (SRT) and transcript files, so captions can be uploaded to YouTube or Facebook."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .captions import Cue


def srt_time(seconds: float) -> str:
    """HH:MM:SS,mmm for a number of seconds (negative counts as 0)."""
    milliseconds = max(round(seconds * 1000), 0)
    hours, rest = divmod(milliseconds, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    return f"{hours:02d}:{minutes:02d}:{rest // 1000:02d},{rest % 1000:03d}"


def _clean(text: str) -> str:
    """One line of plain text: no markup a player would read as a tag, no line breaks."""
    return " ".join(re.sub(r"<[^>]*>|[<>]", "", text).split())


def srt_document(cues: Iterable[Cue], offset: float = 0.0) -> str:
    """The cues as SubRip text, shifted by `offset` seconds. A cue with no text or no length is
    left out; an empty result is an empty string."""
    blocks: list[str] = []
    for cue in cues:
        text = _clean(cue.text)
        start, end = srt_time(cue.start + offset), srt_time(cue.end + offset)
        if not text or start == end or cue.end <= cue.start:
            continue
        blocks.append(f"{len(blocks) + 1}\n{start} --> {end}\n{text}\n")
    return "\n".join(blocks)


def dub_srt(segments: Sequence[Mapping[str, Any]], offset: float = 0.0) -> str:
    """The Vietnamese lines of a dub, each over its own piece of the video."""
    return srt_document(
        (Cue(float(s["start"]), float(s["end"]), str(s.get("vi") or "")) for s in segments),
        offset,
    )


def _minutes(seconds: float) -> str:
    tenths = round(max(seconds, 0.0) * 10)  # whole tenths, so 59.96 s is 01:00.0, not 00:60.0
    minutes, rest = divmod(tenths, 600)
    return f"{minutes:02d}:{rest // 10:02d}.{rest % 10}"


def dub_transcript(segments: Sequence[Mapping[str, Any]], offset: float = 0.0) -> str:
    """Each piece with its time, the source line, the Vietnamese line and the flagged words."""
    blocks = []
    for number, segment in enumerate(segments, start=1):
        start, end = float(segment["start"]) + offset, float(segment["end"]) + offset
        lines = [
            f"[{number}] {_minutes(start)} - {_minutes(end)}",
            f"Gốc: {_clean(str(segment.get('text') or ''))}",
            f"Việt: {_clean(str(segment.get('vi') or ''))}",
        ]
        if segment.get("flags"):
            lines.append(f"CẢNH BÁO từ cấm: {', '.join(segment['flags'])}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")
