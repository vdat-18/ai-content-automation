"""Slides for a TikTok photo post, drawn from the approved keyframes of a script.

A photo post costs no video call: each slide is one keyframe with the shot's on-screen text, the
last one also carries the price sticker, and every slide carries the ad label and the AI mark
(EXIF ImageDescription), as the video does.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .disclosure import AD_LABEL, PHOTO_NOTE
from .stickers import Sticker, quietest_spot, render_stickers

SIZE = (1080, 1920)
MAX_SLIDES = 10  # TikTok takes up to 35 photos, but a product post reads best in a few
MIN_SLIDES = 2  # TikTok needs at least two photos for a photo post
_TEXT_SIZE = 62
_TEXT_WIDTH = 900  # leaves the right edge free for TikTok's buttons
_TEXT_TOP = 300  # below the ad label and the status bar
_STICKER_LEFT = 40  # the right edge has TikTok's buttons
_STICKER_TOPS = (1150, 900)  # the first is preferred; the card takes the calmest of them
_STICKER_BOTTOM = 1500  # TikTok draws the caption below this
_LABEL_SIZE, _LABEL_TOP, _LABEL_RIGHT, _LABEL_PAD = 40, 175, 40, 14
_EXIF_DESCRIPTION, _EXIF_SOFTWARE = 0x010E, 0x0131


def wrap(text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    """The words of `text` in lines no wider than `width` (a longer single word stays whole)."""
    lines: list[str] = []
    for word in text.split():
        if lines and font.getlength(f"{lines[-1]} {word}") <= width:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def _text_box(slide: Image.Image, text: str, font_path: Path) -> int:
    """Draw the text in a dark box near the top; returns where the box ends."""
    font = ImageFont.truetype(str(font_path), _TEXT_SIZE)
    lines = wrap(text, font, _TEXT_WIDTH - 80)
    if not lines:
        return _TEXT_TOP
    ascent, descent = font.getmetrics()
    line_h = ascent + descent + 8
    width = max(round(font.getlength(line)) for line in lines) + 80
    height = line_h * len(lines) + 40
    x0 = (SIZE[0] - width) // 2
    layer = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle((x0, _TEXT_TOP, x0 + width, _TEXT_TOP + height), 28, (0, 0, 0, 150))
    for number, line in enumerate(lines):
        x = (SIZE[0] - round(font.getlength(line))) // 2
        draw.text((x, _TEXT_TOP + 20 + number * line_h), line, font=font, fill="white")
    slide.alpha_composite(layer)
    return _TEXT_TOP + height


def _ad_label(slide: Image.Image, font_path: Path) -> None:
    font = ImageFont.truetype(str(font_path), _LABEL_SIZE)
    left, top, right, bottom = font.getbbox(AD_LABEL)
    x = SIZE[0] - _LABEL_RIGHT - (right - left)
    layer = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    pad = _LABEL_PAD
    draw.rectangle(
        (x - pad, _LABEL_TOP - pad, x + right - left + pad, _LABEL_TOP + bottom - top + pad),
        (0, 0, 0, 140),
    )
    draw.text((x - left, _LABEL_TOP - top), AD_LABEL, font=font, fill="white")
    slide.alpha_composite(layer)


def render_slide(
    image: Path,
    text: str,
    font: Path,
    output: Path,
    *,
    stickers: list[tuple[str, Sticker]] | None = None,
) -> None:
    """One 1080x1920 slide: the keyframe filled to 9:16, its text, the ad label and the AI mark."""
    with Image.open(image) as source:
        slide = ImageOps.fit(source.convert("RGB"), SIZE, Image.LANCZOS).convert("RGBA")
    text_bottom = _text_box(slide, text, font)
    if stickers:
        sheet_path = output.with_name(f"{output.stem}_stickers.png")
        render_stickers(stickers, font, sheet_path)
        with Image.open(sheet_path) as sheet:
            card = sheet.convert("RGBA")
        sheet_path.unlink()
        spots = [
            (_STICKER_LEFT, top)
            for top in (*_STICKER_TOPS, text_bottom + 20)
            if top > text_bottom and top + card.height <= _STICKER_BOTTOM
        ]
        spot = quietest_spot([slide], card.size, spots) if spots else (_STICKER_LEFT, text_bottom)
        slide.alpha_composite(card, spot)
    _ad_label(slide, font)
    exif = Image.Exif()
    exif[_EXIF_DESCRIPTION] = PHOTO_NOTE
    exif[_EXIF_SOFTWARE] = "ai-content-automation"
    slide.convert("RGB").save(output, "JPEG", quality=92, exif=exif)
