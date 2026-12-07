"""Cover variants: approved keyframes with the cover text, so the cover can be picked by eye.

No model call: each variant is one keyframe of the script (the hook, the demo and the result)
with the cover text in large letters and the search phrase under it, inside the middle of the
9:16 picture where TikTok's profile grid, buttons and caption leave it free.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .carousel import SIZE, wrap

# (variant id, the shot role it looks for); a missing role takes an unused shot nearest the middle
VARIANT_ROLES = (("hook", "hook"), ("demo", "demo"), ("result", "call_to_action"))
_TEXT_WIDTH = 900
_SAFE_TOP, _SAFE_BOTTOM = 480, 1250  # the 3:4 profile grid and the caption area lie outside
_HEADLINE_SIZES = (112, 96, 84, 72, 64)
_HEADLINE_LINES = 4
_KEYWORD_SIZE = 52
_KEYWORD_LINES = 2
_GAP = 36
_AMBER = (255, 215, 0)


def choose_shots(roles: Sequence[str], approved: Sequence[int]) -> list[tuple[str, int]]:
    """The (variant id, shot index) of up to three different approved shots: the first shot with
    each role, or when none has it the unused shot nearest the middle of the script."""
    chosen: list[tuple[str, int]] = []
    spare = sorted(approved, key=lambda index: abs(index - len(roles) // 2))
    for name, role in VARIANT_ROLES:
        used = {index for _, index in chosen}
        found = next((i for i in approved if i not in used and roles[i] == role), None)
        if found is None:
            found = next((i for i in spare if i not in used), None)
        if found is not None:
            chosen.append((name, found))
    return chosen


def _fitted(
    text: str, font_path: Path, sizes: Sequence[int], limit: int, margin: int
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """The first size at which the text fits in `limit` lines, else the last size cut short."""
    for size in sizes:
        font = ImageFont.truetype(str(font_path), size)
        lines = wrap(text, font, _TEXT_WIDTH - 2 * margin)
        if len(lines) <= limit:
            break
    return font, lines[:limit]


def render_cover(image: Path, headline: str, keyword: str, font_path: Path, output: Path) -> None:
    """One 1080x1920 cover: the keyframe filled to 9:16, the headline and the search phrase."""
    with Image.open(image) as source:
        cover = ImageOps.fit(source.convert("RGB"), SIZE, Image.LANCZOS).convert("RGBA")
    big, head = _fitted(headline, font_path, _HEADLINE_SIZES, _HEADLINE_LINES, 8)
    small, search = _fitted(keyword, font_path, (_KEYWORD_SIZE,), _KEYWORD_LINES, 5)
    head_h, search_h = big.size + 14, small.size + 10
    total = len(head) * head_h + (_GAP + len(search) * search_h if search else 0)
    top = max(_SAFE_TOP, min((_SAFE_TOP + _SAFE_BOTTOM - total) // 2, _SAFE_BOTTOM - total))
    shade = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    # keeps the letters readable on a busy picture
    ImageDraw.Draw(shade).rectangle((0, top - 60, SIZE[0], top + total + 60), (0, 0, 0, 110))
    cover.alpha_composite(shade)
    draw = ImageDraw.Draw(cover)
    y = top
    for line in head:
        x = (SIZE[0] - round(big.getlength(line))) // 2
        draw.text((x, y), line, font=big, fill="white", stroke_width=8, stroke_fill="black")
        y += head_h
    y += _GAP if search else 0
    for line in search:
        x = (SIZE[0] - round(small.getlength(line))) // 2
        draw.text((x, y), line, font=small, fill=_AMBER, stroke_width=5, stroke_fill="black")
        y += search_h
    cover.convert("RGB").save(output, "JPEG", quality=92)
