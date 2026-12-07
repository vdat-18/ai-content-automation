"""A numbered series: the videos (projects) of one product posted as Phần 1, 2, 3...

Viewers who come back to the same creator for the next part are rewarded, so each part takes a
selling angle the earlier parts did not use, ends by teasing the next part and is added to one
TikTok playlist. The order is the order the projects were made in, unless the user changes it.
"""

from __future__ import annotations

from typing import Any

_PLAYLIST_SUFFIX = "review thật"
_TITLE_WORDS = 4


def series_parts(projects: list[str], order: list[str]) -> list[str]:
    """The projects in series order: the user's order first, then the others as they came."""
    chosen = [project for project in dict.fromkeys(order) if project in projects]
    return chosen + [project for project in projects if project not in chosen]


def default_playlist(product: dict[str, Any], briefs: list[dict[str, Any]]) -> str:
    """The product's short name, from its first brief's search phrase or its title, then
    "review thật"."""
    keyword = next(
        (str(b.get("search_keyword") or "") for b in briefs if b.get("search_keyword")), ""
    )
    name = keyword or " ".join(str(product.get("title") or "").split()[:_TITLE_WORDS])
    name = name[:1].upper() + name[1:]
    return f"{name} – {_PLAYLIST_SUFFIX}" if name else _PLAYLIST_SUFFIX


def earlier_parts(briefs: list[dict[str, Any]]) -> str:
    """The earlier parts of the series, so a new part takes another selling angle."""
    return "\n".join(
        f"Phần {number}: {brief.get('title', '')}. Selling angle: {brief.get('selling_angle', '')}"
        for number, brief in enumerate(briefs, 1)
    )


def part_label(number: int) -> str:
    return f"Phần {number}"
