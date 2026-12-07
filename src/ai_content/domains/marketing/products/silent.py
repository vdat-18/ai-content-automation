"""The silent version of a product video: its clips with no voice, the message carried by large
on-screen text and music, for the many viewers who watch without sound.

Each scene shows its on-screen text as a headline and, under it, a short form of its voice-over,
both cut to what can be read while the scene lasts. The text is made in code from the approved
script: no AI call, no voice reading and no clip.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import ImageFont

from .captions import _DISPLAY_SPELLING, CAPTION_SIZE, Cue

SILENT_VARIANT = "silent"  # its files live in videos/<id>/silent/
READ_RATE = 3.0  # words read per second; Vietnamese words are syllables
BODY_WORDS = 12  # at most this many words of the voice-over under the headline
BODY_SIZE = 66  # the headline has the caption size, CAPTION_SIZE
BODY_LINES = 3
# The text is centred and at most this wide, so 120 px stay free on each side: clear of TikTok's
# buttons on the right. It ends at the captions' bottom line, above TikTok's own text.
TEXT_WIDTH = 840
_SHOWN_FROM = 0.2  # seconds into the scene
_HEADLINE_COLOUR = r"{\c&H00D7FF&}"  # ASS colours are BGR: amber, as the spoken word in captions
_BODY_STYLE = rf"{{\fs{BODY_SIZE}\c&HFFFFFF&}}"
_ENDS = ",.;:!?…"


def _written(word: str) -> str:
    """A word of the voice-over in its usual spelling, with its punctuation."""
    core = word.rstrip(_ENDS)
    shown = _DISPLAY_SPELLING.get(core.lower(), core)
    if shown != core and core[:1].isupper():
        shown = shown.capitalize()
    return shown + word[len(core) :]


def _key(text: str) -> list[str]:
    return re.sub(r"[^\w\s]", " ", text.casefold()).split()


def short_line(voiceover: str, budget: int) -> str:
    """The whole sentences of a voice-over that fit in `budget` words, in their written spelling.
    When even the first does not fit, it is cut: at its last comma when that keeps at least half
    of the budget, otherwise with an ellipsis."""
    if budget <= 0:
        return ""
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", " ".join(voiceover.split())) if s]
    kept: list[str] = []
    for sentence in sentences:
        words = [_written(word) for word in sentence.split()]
        if len(kept) + len(words) > budget:
            if kept:
                break
            words = words[:budget]
            commas = [n for n, word in enumerate(words) if word.endswith(",")]
            if commas and commas[-1] + 1 >= budget / 2:
                return " ".join(words[: commas[-1] + 1]).rstrip(",")
            return " ".join(words).rstrip(_ENDS) + "…"
        kept += words
    return " ".join(kept)


def scene_text(shot: dict[str, Any], seconds: float) -> tuple[str, str]:
    """(headline, body) of a scene lasting `seconds`: its on-screen text and a short form of its
    voice-over, together no more words than can be read in that time. A scene without on-screen
    text has the short voice-over as its headline; a body that only repeats the headline is
    left out."""
    headline = " ".join(str(shot.get("on_screen_text") or "").split())
    budget = min(BODY_WORDS, int(seconds * READ_RATE) - len(headline.split()))
    body = short_line(str(shot.get("voiceover") or ""), budget)
    if not headline:
        return body, ""
    if set(_key(body)) <= set(_key(headline)):
        return headline, ""
    return headline, body


def wrap(text: str, measure: Callable[[str], float], width: float = TEXT_WIDTH) -> list[str]:
    """The text in lines no wider than `width` pixels (a single longer word keeps its own line)."""
    lines: list[str] = []
    for word in text.split():
        if lines and measure(f"{lines[-1]} {word}") <= width:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    return lines


def _ass(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")")


def scene_cue(headline: str, body: str, seconds: float, font: Path) -> Cue:
    """The scene's text over the whole scene, in the caption style (see captions.ass_document):
    the headline big and amber, the body smaller and white under it, at most BODY_LINES lines."""
    big = ImageFont.truetype(str(font), CAPTION_SIZE).getlength
    small = ImageFont.truetype(str(font), BODY_SIZE).getlength
    lines = wrap(body, small)
    words = body.split()
    while len(lines) > BODY_LINES:
        words = words[:-1]
        lines = wrap(" ".join(words).rstrip(_ENDS) + "…", small)
    text = _HEADLINE_COLOUR + r"\N".join(_ass(line) for line in wrap(headline, big))
    if lines:
        text += r"\N" + _BODY_STYLE + r"\N".join(_ass(line) for line in lines)
    return Cue(_SHOWN_FROM, max(seconds - 0.1, _SHOWN_FROM + 0.5), text)
