"""Cut a vertical clip from the user's own LIVE recording, with word captions and the ad label.

The footage is real (their face, their voice), so the clip carries no AI mark; it carries the ad
label when it promotes a product. The LIVE sound stays, with licensed music under it only when asked.
"""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .captions import Cue, ass_document, spoken_cues
from .clips import (
    _LOUDNORM,
    _MUSIC_FADE,
    StitchUnavailable,
    _font_family,
    _run,
    _spoken_filter,
    caption_font,
    caption_measure,
    find_bgm,
)
from .disclosure import AD_HASHTAG, AD_LABEL, ad_label_filter
from .dubbing import Segment
from .stickers import render_stickers, sticker_lines

MUSIC_VOLUME = 0.12  # under the LIVE sound, which stays the main thing
_STICKER_LEFT = 40
_STICKER_TOP = 190  # below the status bar TikTok draws, level with the ad label
_PORTRAIT_RATIO = 9 / 16
_PLAIN_FIT = "scale=1080:1920,setsar=1,fps=30,format=yuv420p"
# A picture that is not 9:16 is fitted whole over a blurred, enlarged copy of itself
_BLURRED_FIT = (
    "split=2[back][front];"
    "[back]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:4[blurred];"
    "[front]scale=1080:1920:force_original_aspect_ratio=decrease[whole];"
    "[blurred][whole]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30,format=yuv420p"
)
_MIN_CUE = 0.05
HASHTAGS = ("#tiktokshop", "#live")
_TITLE_WORDS = 14


async def picture_size(video: Path) -> tuple[int, int]:
    process = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width,height", "-of", "csv=p=0:s=x", str(video),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )  # fmt: skip
    stdout, _ = await process.communicate()
    try:
        width, height = stdout.decode().strip().split("x")
        return int(width), int(height)
    except ValueError as error:
        raise StitchUnavailable("The recording has no picture") from error


def caption_cues(segments: Iterable[Segment], start: float, end: float) -> list[Cue]:
    """Word captions for the sentences inside [start, end], timed from the clip's first second.

    The transcript times whole sentences, so the words of a sentence are spread over it by their
    length (see `spoken_cues`).
    """
    measure = caption_measure(caption_font())
    cues: list[Cue] = []
    for segment in segments:
        if segment.end <= start or segment.start >= end or not segment.text.strip():
            continue
        for cue in spoken_cues(segment.text, segment.end - segment.start, (), measure):
            begin = max(segment.start + cue.start - start, 0.0)
            stop = min(segment.start + cue.end - start, end - start)
            if stop - begin >= _MIN_CUE:
                cues.append(Cue(begin, stop, cue.text))
    return cues


async def cut_clip(
    source: Path,
    output: Path,
    *,
    start: float,
    end: float,
    cues: list[Cue],
    ad_label: bool,
    price: Path | None = None,
    music: bool = False,
) -> None:
    """Write the 1080x1920 clip of the recording between `start` and `end` seconds.

    `price` is a sticker picture to show over the whole clip; `music` lays the default licensed
    music quietly under the LIVE sound.
    """
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        raise StitchUnavailable("ffmpeg is not installed on this machine")
    seconds = end - start
    width, height = await picture_size(source)
    fitted = _PLAIN_FIT if abs(width / height - _PORTRAIT_RATIO) < 0.01 else _BLURRED_FIT
    folder = output.parent
    folder.mkdir(parents=True, exist_ok=True)
    font = caption_font()
    subtitles = folder / "live_captions.ass"
    try:
        inputs = ["-ss", f"{start:.3f}", "-t", f"{seconds:.3f}", "-i", str(source)]
        graph = [f"[0:v]{fitted}[fit]"]
        last = "fit"
        if cues and font is not None:
            subtitles.write_text(ass_document(cues, _font_family(font)), encoding="utf-8")
            graph.append(f"[{last}]{_spoken_filter(font, subtitles.name)}[words]")
            last = "words"
        if ad_label and font is not None:
            graph.append(f"[{last}]{ad_label_filter(font)}[labelled]")
            last = "labelled"
        taken = 1  # the recording is input 0
        if price is not None:
            inputs += ["-i", str(price)]
            graph.append(f"[{last}][{taken}:v]overlay={_STICKER_LEFT}:{_STICKER_TOP}[priced]")
            last, taken = "priced", taken + 1
        bgm = find_bgm() if music else None
        if bgm is not None:
            inputs += ["-stream_loop", "-1", "-i", str(bgm)]
            fade = f"afade=t=out:st={max(seconds - _MUSIC_FADE, 0):.3f}:d={_MUSIC_FADE}"
            graph.append(f"[{taken}:a]volume={MUSIC_VOLUME},{fade}[bed]")
            graph.append(
                "[0:a]aresample=44100[live];[live][bed]amix=inputs=2:duration=first[mixed]"
            )
            graph.append(f"[mixed]{_LOUDNORM}[sound]")
        else:
            graph.append(f"[0:a]aresample=44100,{_LOUDNORM}[sound]")
        await _run(
            "ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph),
            "-map", f"[{last}]", "-map", "[sound]", "-t", f"{seconds:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-movflags", "+faststart", str(output),
            cwd=folder,
        )  # fmt: skip
    finally:
        subtitles.unlink(missing_ok=True)


def price_sticker(detail: dict[str, Any] | None, folder: Path) -> Path | None:
    """The price sticker picture of a product, drawn from its collected data; None when the
    product has no price or there is no font to draw it with."""
    font = caption_font()
    sticker = sticker_lines(detail or {}).get("price")
    if sticker is None or font is None:
        return None
    path = folder / "live_price.png"
    render_stickers([("price", sticker)], font, path)
    return path


def _shorten(text: str, words: int) -> str:
    parts = text.split()
    return " ".join(parts[:words])


def clip_caption(
    detail: dict[str, Any] | None, keyword: str, ad_label: bool
) -> tuple[str, list[str], str]:
    """The text to post with a clip, written from the product's own data (no invented claims):
    (caption, hashtags, search keyword). `keyword` is the search keyword of the product's brief,
    when it has one."""
    title = " ".join(str((detail or {}).get("title") or "").split())
    search = keyword.strip() or _shorten(title, _TITLE_WORDS)
    lines = [search] if search else []
    sticker = sticker_lines(detail or {}).get("price")
    if sticker is not None:
        lines.append(f"Giá: {sticker.lines[0]}")
    if title:
        lines.append("Sản phẩm trong giỏ hàng của video.")
    tags = [*HASHTAGS]
    if ad_label:
        tags.insert(0, AD_HASHTAG)
    return "\n".join(lines), tags, search


def clip_checklist(
    *, ad_label: bool, flagged_words: list[str], price_shown: bool, notes: Iterable[str] = ()
) -> list[str]:
    """What to do in TikTok when posting a LIVE clip. It is the user's own real footage, so
    there is no AI label to switch on."""
    steps = []
    if flagged_words:
        steps.append(
            "Sửa trước khi đăng, TikTok không cho nói: "
            f"{', '.join(sorted(set(flagged_words)))}. Chọn đoạn khác hoặc cắt bớt câu đó."
        )
    steps.append(
        "Đây là cảnh quay thật từ LIVE của chính bạn (mặt, giọng, sản phẩm thật): không bật nhãn "
        "AI; chỉ đăng LIVE của mình, không đăng lại LIVE của người khác."
    )
    if ad_label:
        steps += [
            "Bật “Nội dung thương hiệu” hoặc “Quảng cáo” khi video giới thiệu sản phẩm để bán "
            "hoặc nhận hoa hồng.",
            f"Giữ chữ “{AD_LABEL}” trên video và hashtag {AD_HASHTAG} trong caption.",
        ]
    if price_shown:
        steps.append("Kiểm tra giá trên video còn đúng với giá đang bán trước khi đăng.")
    steps.append("Gắn đúng sản phẩm vào video và chỉ nói về điều bạn đã dùng hoặc hiểu rõ.")
    return [*steps, *notes]
