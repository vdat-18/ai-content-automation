"""Winning and weak hooks from the results ledger, and a short hint for the brief writer.

Plain code, no AI. A hook wins when its post got at least WIN_RATIO times the account's usual
views (the ratio of results.py); it is weak below the ledger's LOW_RATIO. The brief writer only gets the
patterns (hook type and video format), never the text, so it does not copy a hook word for word.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any

from .briefing import HOOK_TYPES, VIDEO_FORMATS
from .projects import product_of

WIN_RATIO = 1.5
MAX_HOOKS = 10
HINT_PATTERNS = 3
_OWN_PRODUCT_KINDS = frozenset({"video", "hook", "reply", "silent"})


def _owner(post: dict[str, Any]) -> str:
    return product_of(post["source_id"]) if post["source_kind"] in _OWN_PRODUCT_KINDS else ""


def product_ids(posts: list[dict[str, Any]]) -> list[str]:
    """The products the posts were made from; dubs and LIVE clips have none."""
    return sorted({owner for p in posts if (owner := _owner(p))})


def _entry(post: dict[str, Any], titles: dict[str, str]) -> dict[str, Any]:
    return {
        "text": post["hook_text"].strip(),
        "hook_type": post["hook_type"],
        "format": post["video_format"],
        "ratio": post["ratio"],
        "product_title": titles.get(_owner(post)),
    }


def _ranked(
    posts: list[dict[str, Any]], titles: dict[str, str], best_first: bool
) -> list[dict[str, Any]]:
    """One entry per distinct hook text (its most extreme post), most extreme first."""
    sign = -1 if best_first else 1
    chosen: dict[str, dict[str, Any]] = {}
    for post in sorted(posts, key=lambda p: sign * p["ratio"]):
        chosen.setdefault(post["hook_text"].strip().casefold(), _entry(post, titles))
    return list(chosen.values())[:MAX_HOOKS]


def hook_lists(
    posts: list[dict[str, Any]], titles: dict[str, str], low_ratio: float
) -> dict[str, Any]:
    """The top winning hooks (best ratio first) and the hooks below `low_ratio` to avoid."""
    with_hook = [p for p in posts if p["ratio"] is not None and (p["hook_text"] or "").strip()]
    return {
        "wins": _ranked([p for p in with_hook if p["ratio"] >= WIN_RATIO], titles, True),
        "avoid": _ranked([p for p in with_hook if p["ratio"] < low_ratio], titles, False),
        "rules": {"win_ratio": WIN_RATIO, "low_ratio": low_ratio},
    }


def winning_patterns(posts: list[dict[str, Any]]) -> list[tuple[str, str, float]]:
    """The hook type and video format pairs of the winning posts, best median ratio first."""
    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for post in posts:
        pair = (post["hook_type"] or "", post["video_format"] or "")
        if post["ratio"] is not None and post["ratio"] >= WIN_RATIO and any(pair):
            groups[pair].append(post["ratio"])
    ranked = sorted(
        ((*pair, statistics.median(ratios)) for pair, ratios in groups.items()),
        key=lambda item: (-item[2], item[0], item[1]),
    )
    return ranked[:HINT_PATTERNS]


def hook_hint(posts: list[dict[str, Any]]) -> str:
    """One prompt line naming the best patterns of past posts; empty while none won."""
    parts = []
    for hook_type, video_format, ratio in winning_patterns(posts):
        words = []
        if hook_type in HOOK_TYPES:
            words.append(f"hook type {HOOK_TYPES[hook_type]}")
        if video_format in VIDEO_FORMATS:
            words.append(f"video format {VIDEO_FORMATS[video_format]}")
        if words:
            parts.append(f"{' with '.join(words)} ({ratio:g}x usual views)")
    if not parts:
        return ""
    return (
        "- Patterns that beat our usual views on past posts (a hint to try, not proof; write a "
        "new hook, do not copy one): " + "; ".join(parts)
    )
