"""Comments under the user's own videos: which questions are unanswered and which comments doubt.

The extension reads the comments the user has open; this groups them with word lists, no model.
The lists are heuristics, not a reading of meaning: a short word such as "giá" or "link" also
appears in comments that ask nothing, so the output is a list to scan, not a verdict. Vietnamese is
matched with and without accents because many comments are typed without them.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from .capture_repository import PostgresCaptureRepository
from .result_metrics import same_url, tiktok_video_id
from .trends import count

TOP = 10
MAX_TEXT = 1000


def _any(*alternatives: str) -> re.Pattern[str]:
    return re.compile(r"(?<!\w)(?:" + "|".join(alternatives) + r")(?!\w)")


# What a question is about; a question may match several topics. Values are (label, pattern).
TOPICS: dict[str, tuple[str, re.Pattern[str]]] = {
    "price": (
        "Price",
        _any(
            "bao nhiêu",
            "bao nhieu",
            "nhiêu tiền",
            "nhieu tien",
            "bn",
            "giá",
            r"gia(?!\s+(?:đình|dinh))",
        ),
    ),
    "shipping": (
        "Shipping",
        _any(
            "ship",
            "freeship",
            "giao hàng",
            "giao hang",
            "vận chuyển",
            "van chuyen",
            "cod",
            "bao lâu",
            "bao lau",
        ),
    ),
    "size": ("Size", _any("size", "sz", "cỡ", "kích thước", "kich thuoc", "mặc vừa", "mac vua")),
    "color": ("Color", _any("màu", "mau", "color")),
    "usage": (
        "How to use",
        _any(
            "dùng sao",
            "dung sao",
            "dùng thế nào",
            "dung the nao",
            "dùng như thế nào",
            "cách dùng",
            "cach dung",
            "sử dụng",
            "su dung",
            "dùng được",
            "dung duoc",
        ),
    ),
    "where": (
        "Where to buy",
        _any("link", "ở đâu", "o dau", "mua ở", "mua o", "giỏ hàng", "gio hang"),
    ),
    "yes_no": (
        "Yes or no",
        re.compile(r"(?<!\w)(?:có|co)(?!\w).*(?<!\w)(?:không|khong|ko|k|hông|hong)(?!\w)"),
    ),
}
# Doubt or complaint; "giả" (fake) is only matched with its accent, as "gia" is also "giá" (price)
DOUBT = _any(
    "lừa",
    "lừa đảo",
    "lua dao",
    "scam",
    "fake",
    "giả",
    "hàng giả",
    "hang gia",
    "dỏm",
    "dởm",
    "không tốt",
    "khong tot",
    "ko tốt",
    "thật không",
    "that khong",
    "thật ko",
    "có thật",
    "co that khong",
    "chất lượng kém",
    "kém chất lượng",
    "tệ",
    "thất vọng",
    "that vong",
    "dị ứng",
    "di ung",
    "nổi mụn",
    "không hiệu quả",
    "khong hieu qua",
    "quảng cáo láo",
)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", " ".join(text.split()).lower())


def topics_of(text: str) -> list[str]:
    """The topics a comment's words ask about; "other" for a question mark and no topic."""
    folded = _fold(text)
    found = [key for key, (_, pattern) in TOPICS.items() if pattern.search(folded)]
    return found or (["other"] if "?" in folded else [])


def is_question(text: str) -> bool:
    return bool(topics_of(text))


def is_doubt(text: str) -> bool:
    return bool(DOUBT.search(_fold(text)))


def _entry(comment: dict[str, Any]) -> dict[str, Any]:
    return {
        "comment_id": comment["comment_id"],
        "text": comment["text"],
        "likes": comment["likes"],
        "time_text": comment["time_text"],
        "author_replied": comment["author_replied"],
        "topics": topics_of(comment["text"]),
    }


def _by_likes(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(entries, key=lambda entry: -(entry["likes"] or 0))


def analyse(comments: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts by topic, and the most liked unanswered questions and doubting comments."""
    entries = [_entry(comment) for comment in comments]
    questions = [entry for entry in entries if entry["topics"]]
    unanswered = [entry for entry in questions if not entry["author_replied"]]
    doubts = [entry for entry in entries if is_doubt(entry["text"])]
    topics = [
        {
            "topic": key,
            "label": TOPICS[key][0] if key in TOPICS else "Other questions",
            "count": sum(key in entry["topics"] for entry in questions),
            "unanswered": sum(key in entry["topics"] for entry in unanswered),
        }
        for key in (*TOPICS, "other")
    ]
    return {
        "total": len(entries),
        "questions": len(questions),
        "unanswered_questions": len(unanswered),
        "doubts": len(doubts),
        "unanswered_doubts": sum(not entry["author_replied"] for entry in doubts),
        "topics": [topic for topic in topics if topic["count"]],
        "top_unanswered": _by_likes(unanswered)[:TOP],
        "top_doubts": _by_likes([entry for entry in doubts if not entry["author_replied"]])[:TOP],
        "captured_at": max((comment["captured_at"] for comment in comments), default=None),
    }


class CommentNotFound(LookupError):
    pass


class CommentService:
    def __init__(
        self,
        repository: PostgresCaptureRepository,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repository = repository
        self._now = now

    async def capture(
        self, page_url: str, comments: list[dict[str, Any]], captured_at: datetime | None
    ) -> dict[str, Any]:
        """Keep the comments read under one video, linked to its ledger post when there is one."""
        video_key = tiktok_video_id(page_url) or same_url(page_url)
        post_id = await self._find_post(page_url)
        kept: dict[str, dict[str, Any]] = {}
        for comment in comments:
            text = " ".join(comment["text"].split())[:MAX_TEXT]
            key = _fold(text)
            if text and key not in kept:
                kept[key] = {
                    "comment_id": uuid4().hex,
                    "post_id": post_id,
                    "video_url": page_url,
                    "video_key": video_key,
                    "comment_key": key,
                    "text": text,
                    "likes": count(comment.get("likes")),
                    "author_replied": bool(comment.get("author_replied")),
                    "time_text": (comment.get("time_text") or "")[:60] or None,
                    "captured_at": captured_at or self._now(),
                }
        if not kept:
            raise ValueError("No comment text was read from this page")
        await self._repository.save_comments(list(kept.values()))
        return {"saved": len(kept), "post_id": post_id}

    async def for_post(self, post_id: str) -> dict[str, Any]:
        post = next((p for p in await self._repository.posts() if p["post_id"] == post_id), None)
        if post is None:
            raise CommentNotFound("No such post")
        key = post["platform_post_id"] or same_url(post["post_url"])
        return analyse(await self._repository.post_comments(post_id, key))

    async def _find_post(self, page_url: str) -> str | None:
        video_id = tiktok_video_id(page_url)
        for post in await self._repository.posts():
            if (video_id and post["platform_post_id"] == video_id) or same_url(
                post["post_url"]
            ) == same_url(page_url):
                return post["post_id"]
        return None
