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
from .projects import product_of
from .result_metrics import same_url, tiktok_video_id
from .trends import count

TOP = 10
IDEAS = 5
MAX_TEXT = 1000
OWN_KINDS = frozenset({"video", "hook", "reply", "silent"})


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


# Words that make two askings of the same question differ in the text only
FILLER = frozenset({"shop", "oi", "a", "vay", "nha", "nhe", "voi", "di"})
SEED = "Reply to this viewer question as the hook: {question}"


def _plain(text: str) -> str:
    """Lowercase, no accents (đ becomes d), spaces collapsed; accents are matched in NFD."""
    decomposed = unicodedata.normalize("NFD", _fold(text)).replace("đ", "d")
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _same_question_key(text: str) -> str:
    """The words of a question without accents, punctuation, case and filler, in a fixed order."""
    words = set(re.findall(r"\w+", _plain(text)))
    return " ".join(sorted(words - FILLER))


def comment_ideas(comments: list[dict[str, Any]], limit: int = IDEAS) -> list[dict[str, Any]]:
    """Unanswered questions grouped by what they ask, the ones with most likes and askers first.

    A group is the comments whose words match once accents, case, punctuation, word order and
    filler such as "shop" are ignored. Its text is the most liked comment of the group.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for comment in comments:
        if not comment["author_replied"] and is_question(comment["text"]):
            groups.setdefault(_same_question_key(comment["text"]), []).append(comment)
    cards = []
    for members in groups.values():
        best = max(members, key=lambda comment: comment["likes"] or 0)
        question = unicodedata.normalize("NFC", " ".join(best["text"].split()))
        likes = sum(comment["likes"] or 0 for comment in members)
        cards.append(
            {
                "question": question,
                "likes": likes,
                "count": len(members),
                "seed": SEED.format(question=question),
            }
        )
    cards.sort(key=lambda card: (-(card["likes"] + card["count"]), card["question"]))
    return cards[:limit]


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

    async def ideas_for_product(self, product_id: str) -> list[dict[str, Any]]:
        """Question cards from the comments under every own video made from the product."""
        kept: dict[str, dict[str, Any]] = {}
        for post in await self._repository.posts():
            if post["source_kind"] in OWN_KINDS and product_of(post["source_id"]) == product_id:
                key = post["platform_post_id"] or same_url(post["post_url"])
                for comment in await self._repository.post_comments(post["post_id"], key):
                    kept[comment["comment_id"]] = comment
        return comment_ideas(list(kept.values()))

    async def _find_post(self, page_url: str) -> str | None:
        video_id = tiktok_video_id(page_url)
        for post in await self._repository.posts():
            if (video_id and post["platform_post_id"] == video_id) or same_url(
                post["post_url"]
            ) == same_url(page_url):
                return post["post_id"]
        return None
