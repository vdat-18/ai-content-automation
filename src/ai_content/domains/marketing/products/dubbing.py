"""Dub a video made by someone else into Vietnamese: listen, translate, read it aloud, mix it back.

The picture is kept as it is. The original sound is dropped, or kept quietly under the new voice
(the voice and music in it cannot be pulled apart), the Vietnamese voice lies over the same
moments, captions follow the new words, and the source is written on the picture, so a viewer can
always see whose video it is.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from baml_py.baml_py import BamlError
from loguru import logger

from ai_content.domains.marketing.products.adapters.baml_client import types as baml_types
from ai_content.domains.marketing.products.adapters.baml_client.async_client import b
from ai_content.domains.marketing.products.adapters.baml_registry import build_client_registry

from .captions import Cue, ass_document, spoken_cues
from .clips import (
    _LOUDNORM,
    _MUSIC_FADE,
    _MUSIC_VOLUME,
    StitchUnavailable,
    _font_family,
    _run,
    _spoken_filter,
    caption_font,
    caption_measure,
    find_bgm,
)
from .disclosure import AD_LABEL, ad_label_filter
from .speech import (
    MAX_SPEEDUP,
    SpeechClient,
    _level,
    _read_whole,
    tts_speed,
)
from .word_timing import Timing, whisper_model

MAX_SECONDS = 180  # the longest source video; every segment is one paid voice request
MIN_SLOT = 0.6  # a spoken piece with less room than this is dropped
WORDS_PER_SECOND = 3.5  # everyday spoken Vietnamese at the voice pace of the pipeline
_GAP = 0.05  # quiet kept between a spoken piece and the next one
_CALL_SECONDS = 240
_CREDIT_TAGS = r"{\an7\pos(40,180)\fs36\b0}"
_AD_TAGS = r"{\an9\pos(1040,180)\fs36\b0}"  # top right, level with the source line
OWN_SECONDS = (3, 60)  # the shortest and longest part of the person's own that opens a dub
ORIGINAL_VOLUME = 0.25  # the original sound, when kept, before it dips under the new voice
_DUCK = "sidechaincompress=threshold=0.08:ratio=4:attack=50:release=300"

WordTimer = Callable[[Path, str], Awaitable[Timing]]


class DubUnavailable(RuntimeError):
    """The video cannot be dubbed (or a step failed); the message says why."""


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Spoken:
    """One piece of the Vietnamese voice, placed in the video."""

    text: str
    start: float
    heard: float  # seconds the words are really heard
    starts: tuple[float, ...]  # when each word starts, from `start`; empty when not measured
    overflow: bool  # the reading needs more than the fastest pace allows, so its end is cut


def _printable(value: str) -> str:
    return " ".join("".join(c for c in value if c.isprintable()).split())


def clean_creator(value: str) -> str:
    """A creator name as one printable line, at most 60 characters."""
    return _printable(value)[:60]


def credit_text(creator: str, source_url: str) -> str:
    """The source line written on the video and in the caption."""
    name = clean_creator(creator) or (urlsplit(source_url).hostname or "")
    return f"Nguồn: {name}"


def slot_seconds(segments: list[Segment], total: float) -> list[float]:
    """How long each spoken piece may take: until the next one starts, the last until the end."""
    slots = []
    for number, segment in enumerate(segments):
        limit = segments[number + 1].start - _GAP if number + 1 < len(segments) else total
        slots.append(max(min(limit, total) - segment.start, 0.0))
    return slots


def usable(segments: list[Segment], total: float) -> list[Segment]:
    """Pieces with text and enough room to be said, in time order."""
    found = [s for s in sorted(segments, key=lambda s: s.start) if s.text.strip()]
    while True:
        slots = slot_seconds(found, total)
        kept = [s for s, slot in zip(found, slots, strict=True) if slot >= MIN_SLOT]
        if len(kept) == len(found):
            return found
        found = kept


def word_budget(slot: float) -> int:
    """The most Vietnamese words a piece of this length can say."""
    return max(1, int(slot * WORDS_PER_SECOND))


def listen(video: Path, model_dir: Path, total: float) -> tuple[str, list[Segment]]:
    """The language spoken in the video and what is said, piece by piece (blocking)."""
    pieces, info = whisper_model(model_dir).transcribe(str(video), vad_filter=True)
    segments = [Segment(float(p.start), float(p.end), p.text.strip()) for p in pieces]
    return str(info.language), usable(segments, total)


class _BamlDubClient(Protocol):
    async def TranslateDub(
        self, segments_json: str, source_language: str
    ) -> baml_types.DubTranslation: ...

    async def WriteDubPost(self, script: str, credit: str) -> baml_types.DubPost: ...


class DubModel:
    """The language model of the dub: translation of the lines and the text of the post."""

    def __init__(self, client: _BamlDubClient) -> None:
        self._client = client

    @classmethod
    def from_settings(cls, *, base_url: str, api_key: str, model: str) -> DubModel:
        registry = build_client_registry(
            name="Dub",
            base_url=base_url,
            model=model,
            api_key=api_key,
            reasoning_effort=None,
            temperature=0.3,
        )
        return cls(b.with_options(client_registry=registry))

    async def translate(
        self, segments: list[Segment], slots: list[float], language: str
    ) -> list[str]:
        """One Vietnamese line per segment; an incomplete answer is an error."""
        payload = json.dumps(
            [
                {"index": i, "text": s.text, "max_words": word_budget(slot)}
                for i, (s, slot) in enumerate(zip(segments, slots, strict=True))
            ],
            ensure_ascii=False,
        )
        try:
            result = await asyncio.wait_for(
                self._client.TranslateDub(payload, language), _CALL_SECONDS
            )
        except (BamlError, TimeoutError) as error:
            raise DubUnavailable(
                f"The translation failed: {str(error)[:200] or 'no answer in time'}"
            ) from error
        lines = {line.index: " ".join(line.text.split()) for line in result.lines}
        if set(lines) != set(range(len(segments))):
            raise DubUnavailable("The model did not translate every piece of the video")
        return [lines[i] for i in range(len(segments))]

    async def write_post(self, script: str, credit: str) -> dict[str, Any]:
        try:
            post = await asyncio.wait_for(self._client.WriteDubPost(script, credit), _CALL_SECONDS)
        except (BamlError, TimeoutError) as error:
            raise DubUnavailable(
                f"The caption could not be written: {str(error)[:200] or 'no answer in time'}"
            ) from error
        return {
            "captions": [c.strip() for c in post.captions if c.strip()],
            "hashtags": [h.strip() for h in post.hashtags if h.strip()],
        }


async def make_voice_track(
    client: SpeechClient,
    texts: list[str],
    segments: list[Segment],
    slots: list[float],
    total: float,
    output: Path,
    voice: str | None,
    timer: WordTimer,
) -> list[Spoken]:
    """Read every line inside its slot and lay the readings on one track as long as the video."""
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise StitchUnavailable("ffmpeg is not installed on this machine")
    folder = output.parent
    folder.mkdir(parents=True, exist_ok=True)
    scratch: list[Path] = []
    parts: list[Path] = []
    spoken: list[Spoken] = []

    async def silence(seconds: float, name: str) -> None:
        part = folder / name
        scratch.append(part)
        parts.append(part)
        await _run(
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
            "-t", f"{seconds:.3f}", part.name, cwd=folder,
        )  # fmt: skip

    try:
        cursor = 0.0
        for number, (text, segment, slot) in enumerate(zip(texts, segments, slots, strict=True)):
            if not text.strip():
                continue
            if segment.start > cursor:
                await silence(segment.start - cursor, f"dub_gap_{number}.wav")
            phrased = folder / f"dub_phrased_{number}.wav"
            scratch.append(phrased)
            length = await _read_whole(client, text, voice, phrased, folder, number, scratch)
            speed = min(max(length / slot, tts_speed()), MAX_SPEEDUP)
            part = folder / f"dub_part_{number}.wav"
            scratch.append(part)
            parts.append(part)
            await _run(
                "ffmpeg", "-v", "error", "-y", "-i", phrased.name,
                "-af", f"atempo={speed:.4f},apad=whole_dur={slot:.3f}",
                "-t", f"{slot:.3f}", "-ar", "24000", "-ac", "1", part.name, cwd=folder,
            )  # fmt: skip
            await _level(part)
            try:
                timing = await timer(part, text)
            except Exception as error:  # noqa: BLE001 - the model may be missing or fail to load
                raise DubUnavailable(
                    f"The words of piece {number + 1} could not be timed: {error}"
                ) from error
            spoken.append(
                Spoken(
                    text=text,
                    start=segment.start,
                    heard=min(length / speed, slot),
                    starts=tuple(timing.starts),
                    overflow=length / slot > MAX_SPEEDUP,
                )
            )
            cursor = segment.start + slot
        if not spoken:
            raise DubUnavailable("No piece of the video has a line to read")
        if total > cursor:
            await silence(total - cursor, "dub_end.wav")
        listing = folder / "dub_parts.txt"
        scratch.append(listing)
        listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
        await _run(
            "ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing.name,
            "-ar", "24000", "-ac", "1", output.name, cwd=folder,
        )  # fmt: skip
    finally:
        for path in scratch:
            path.unlink(missing_ok=True)
    return spoken


def _ass_safe(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


async def cut_video(source: Path, output: Path, start: float, end: float) -> None:
    """Keep only the part of the video between `start` and `end` seconds, cut on the exact frame."""
    await _run(
        "ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(source),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-movflags", "+faststart", str(output),
        cwd=output.parent,
    )  # fmt: skip


_PORTRAIT = (
    "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,"
    "setsar=1,fps=30,format=yuv420p"
)


async def join_videos(parts: list[Path], output: Path, *, label_first: bool = False) -> None:
    """Play the videos one after another on a 9:16 picture; every part must have sound.

    With `label_first`, the ad label is drawn on the first part (the later ones carry it
    already).
    """
    font = caption_font() if label_first else None
    graph = []
    for n in range(len(parts)):
        label = f",{ad_label_filter(font)}" if n == 0 and font is not None else ""
        graph.append(f"[{n}:v]{_PORTRAIT}{label}[v{n}]")
        graph.append(f"[{n}:a]aresample=44100,aformat=channel_layouts=stereo[a{n}]")
    pairs = "".join(f"[v{n}][a{n}]" for n in range(len(parts)))
    graph.append(f"{pairs}concat=n={len(parts)}:v=1:a=1[v][a]")
    await _run(
        "ffmpeg", "-v", "error", "-y", *(arg for part in parts for arg in ("-i", str(part))),
        "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", str(output),
        cwd=output.parent,
    )  # fmt: skip


def caption_cues(
    spoken: list[Spoken],
    total: float,
    credit: str,
    *,
    words: bool = True,
    ad_label: bool = False,
) -> list[Cue]:
    """The source line over the whole video, with the words of the voice as captions when
    `words` is set and the ad label over the whole video when `ad_label` is set."""
    measure = caption_measure(caption_font())
    cues: list[Cue] = []
    for item in spoken if words else []:
        for cue in spoken_cues(item.text, item.heard, item.starts, measure):
            cues.append(Cue(item.start + cue.start, item.start + cue.end, cue.text))
    cues.append(Cue(0.0, total, f"{_CREDIT_TAGS}{_ass_safe(_printable(credit))}"))
    if ad_label:
        cues.append(Cue(0.0, total, f"{_AD_TAGS}{AD_LABEL}"))
    return cues


async def has_audio(video: Path) -> bool:
    """Whether the file has a sound track."""
    process = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
        "-of", "csv=p=0", str(video),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )  # fmt: skip
    stdout, _ = await process.communicate()
    return bool(stdout.strip())


def _audio_graph(beds: list[str]) -> str:
    """The voice (input 1) over every bed, each dipping while the voice speaks; labelled [aout].

    A bed is a sound and its filters, such as "[0:a]volume=0.25".
    """
    if not beds:
        return f"[1:a]{_LOUDNORM}[aout]"
    taps = "".join(f"[sc{n}]" for n in range(len(beds)))
    parts = [f"[1:a]{_LOUDNORM},asplit={len(beds) + 1}[voice]{taps}"]
    for n, bed in enumerate(beds):
        parts.append(f"{bed}[bed{n}];[bed{n}][sc{n}]{_DUCK}[ducked{n}]")
    mixed = "".join(f"[ducked{n}]" for n in range(len(beds)))
    parts.append(
        f"[voice]{mixed}amix=inputs={len(beds) + 1}:duration=first:dropout_transition=2[pre]"
    )
    parts.append(f"[pre]{_LOUDNORM}[aout]")
    return ";".join(parts)


async def mix_video(
    video: Path,
    voice: Path,
    output: Path,
    *,
    total: float,
    cues: list[Cue] | None,
    music: bool,
    original: bool = False,
) -> None:
    """Put the voice on the picture, with music and the original sound quietly under it when
    asked; burn the captions when `cues` is given."""
    folder = output.parent
    folder.mkdir(parents=True, exist_ok=True)
    font = caption_font()
    subtitles = folder / "dub_captions.ass"
    scratch = [subtitles]
    try:
        picture = "null"
        if cues and font is not None:
            subtitles.write_text(ass_document(cues, _font_family(font)), encoding="utf-8")
            picture = _spoken_filter(font, subtitles.name)
        inputs = ["-i", str(video), "-i", str(voice)]
        beds = []
        bgm = find_bgm() if music else None
        if bgm is not None:
            inputs += ["-stream_loop", "-1", "-i", str(bgm)]
            fade = f",afade=t=out:st={max(total - _MUSIC_FADE, 0):.3f}:d={_MUSIC_FADE}"
            beds.append(f"[2:a]volume={_MUSIC_VOLUME}{fade}")
        if original and await has_audio(video):
            beds.append(f"[0:a]volume={ORIGINAL_VOLUME}")
        await _run(
            "ffmpeg", "-v", "error", "-y", *inputs,
            "-filter_complex", f"[0:v]{picture}[v];{_audio_graph(beds)}",
            "-map", "[v]", "-map", "[aout]", "-t", f"{total:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-movflags", "+faststart",
            str(output),
            cwd=folder,
        )  # fmt: skip
    finally:
        for path in scratch:
            path.unlink(missing_ok=True)
    logger.info("Dubbed video written: {} s", round(total, 1))
