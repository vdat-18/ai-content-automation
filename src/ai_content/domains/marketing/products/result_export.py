"""The results ledger as a CSV file that Excel opens, Vietnamese letters included."""

from __future__ import annotations

import csv
import io
from typing import Any

# Excel runs a cell that starts with one of these as a formula
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_METRICS = (
    "views",
    "likes",
    "comments",
    "shares",
    "saves",
    "avg_watch_seconds",
    "completion_rate",
    "search_share",
    "for_you_share",
    "new_followers",
    "orders",
    "gmv",
)
_COST = ("vnd", "status", "per_1k_views", "per_order", "gmv_minus_cost")
HEADER = (
    "posted_at",
    "platform",
    "account",
    "output",
    "source_id",
    "variant_id",
    "post_url",
    "hook",
    "hook_type",
    "video_format",
    "selling_angle",
    "music",
    "search_keyword",
    "duration_seconds",
    "measured_at",
    *_METRICS,
    "ratio_vs_baseline",
    *(f"cost_{name}" for name in _COST),
)


def safe(value: Any) -> Any:
    """Text that would start a formula gets an apostrophe in front; numbers stay numbers."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def _row(post: dict[str, Any]) -> list[Any]:
    latest = post["latest"] or {}
    cost = post.get("cost") or {}
    music = {True: "yes", False: "no", None: ""}[post["music"]]
    values = [
        post["posted_at"].isoformat(),
        post["platform"],
        post.get("account_label") or "",
        post["source_label"],
        post["source_id"],
        post["variant_id"] or "",
        post["post_url"],
        post["hook_text"],
        post["hook_type"],
        post["video_format"],
        post["selling_angle"],
        music,
        post["search_keyword"],
        post["duration_seconds"],
        latest["captured_at"].isoformat() if latest else "",
        *(latest.get(name) for name in _METRICS),
        post["ratio"],
        *(cost.get(name) for name in _COST),
    ]
    return [safe("" if v is None else v) for v in values]


def posts_csv(posts: list[dict[str, Any]]) -> bytes:
    """UTF-8 with a byte order mark, which is how Excel knows the file is not ANSI."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADER)
    writer.writerows(_row(post) for post in posts)
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")
