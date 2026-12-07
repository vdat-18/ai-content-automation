"""Caption and hashtags that go with a finished video, and the same text for other platforms.

One buyer search phrase runs through the whole post: the brief puts it in the first shot, and the
captions, the cover text and the pinned comment repeat it, so a search for it finds the video.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Protocol

from baml_py.baml_py import BamlError

from ai_content.domains.marketing.products.adapters.baml_client import types as baml_types
from ai_content.domains.marketing.products.adapters.baml_client.async_client import b
from ai_content.domains.marketing.products.adapters.baml_registry import build_client_registry
from ai_content.domains.marketing.products.briefing import product_facts
from ai_content.domains.marketing.products.series import part_label

_BRIEF_KEYS = (
    "title",
    "scene",
    "selling_angle",
    "target_audience",
    "search_keyword",
    "style",
    "colors",
    "shots",
)
_SHOT_KEYS = ("role", "description", "on_screen_text", "voiceover")
TIKTOK_HASHTAGS = 5
_FACEBOOK_HASHTAGS = 5  # Facebook shows fewer posts with more hashtags
_YOUTUBE_TITLE = 100  # the longest title YouTube takes
_COVER_WORDS = 6
# Shopee publishes no caption limit that could be confirmed (unverified); stay short on purpose
_SHOPEE_CAPTION = 150
_SHOPEE_HASHTAGS = 5
CROSS_POST_CHECKLIST = (
    "Tải file video gốc ở đây lên từng nền tảng; không đăng lại video tải về từ TikTok vì có logo "
    "TikTok, Facebook và Instagram ít phân phối video mang logo của nền tảng khác.",
    "Facebook và Instagram Reels: dùng caption cho Facebook, không dán link sản phẩm vào caption.",
    "YouTube Shorts và Facebook: đăng bản không có nhạc nền (video_no_music.mp4), vì nhạc có bản "
    "quyền làm Shorts bị chặn; chọn nhạc ngay trong app nếu muốn có nhạc.",
    "Instagram: đăng dạng Trial Reel (Thử nghiệm) để video hiện cho người chưa theo dõi trước; "
    "đây là cách thử hook miễn phí trước khi đăng chính thức.",
    "Mỗi video chỉ đăng một lần trên mỗi nền tảng và một tài khoản hoặc Trang; không đăng cùng "
    "file lên nhiều Trang.",
    "Link affiliate TikTok Shop không theo sang Reels hay Shorts: ở đó bạn được thêm view và người "
    "theo dõi, không có hoa hồng.",
    "Bật nhãn AI trên mỗi nền tảng: “Nội dung do AI tạo” trên TikTok, “AI info” trên Facebook và "
    "Instagram, “Altered or synthetic content” trên YouTube.",
    "Shopee Video: dùng caption trong shopee.txt (độ dài giới hạn của Shopee chưa được xác minh), "
    "gắn sản phẩm Shopee của bạn vào video; nếu video dùng cảnh do AI tạo, bật nhãn nội dung do AI "
    "tạo của Shopee theo hướng dẫn hiện hành trước khi đăng.",
    "Gõ chữ bìa lên ảnh bìa và ghim bình luận ngay sau khi đăng, trên mọi nền tảng.",
)


class PostingPackageError(RuntimeError):
    """The model could not produce the posting text."""


class _BamlPostingClient(Protocol):
    async def WritePostingPackage(
        self, product_json: str, brief_json: str
    ) -> baml_types.PostingPackage: ...


def _brief_for_text(brief: dict[str, Any]) -> dict[str, Any]:
    compact = {key: brief.get(key) for key in _BRIEF_KEYS if key != "shots"}
    compact["shots"] = [
        {key: shot.get(key) for key in _SHOT_KEYS} for shot in brief.get("shots") or []
    ]
    return compact


def _hashtag(tag: str) -> str:
    return "#" + "".join(tag.split()).lstrip("#").lower()


def _words(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def says(text: str, phrase: str) -> bool:
    """Whether the text contains the phrase, ignoring case and spacing."""
    return bool(phrase.strip()) and _words(phrase) in _words(text)


def first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?…])\s|\n", text.strip(), maxsplit=1)[0]


def add_series(package: dict[str, Any], number: int, playlist: str) -> None:
    """Number the post as one part of the product's series and add it to the playlist."""
    label = part_label(number)
    package["series_part"] = number
    package["playlist"] = playlist
    package["cover_text"] = f"{label}: {package['cover_text']}"
    package["captions"] = [f"{label}: {caption}" for caption in package["captions"]]
    package["checklist"] = [
        *package.get("checklist", []),
        f"Thêm video vào danh sách phát (playlist) “{playlist}” trên TikTok, để người xem "
        f"{label} tìm được các phần khác.",
    ]


def search_problems(brief: dict[str, Any], package: dict[str, Any]) -> list[str]:
    """Where the post does not repeat its search phrase, or the cover text is too long."""
    keyword = package.get("search_keyword") or ""
    if not keyword:
        return ["There is no search phrase"]
    problems = []
    first = (brief.get("shots") or [{}])[0]
    if not says(f"{first.get('on_screen_text') or ''} {first.get('voiceover') or ''}", keyword):
        problems.append("Shot 1 does not say the search phrase")
    for index, caption in enumerate(package.get("captions") or []):
        if not says(first_sentence(caption), keyword):
            problems.append(f"The first sentence of caption {index + 1} lacks the search phrase")
    cover = package.get("cover_text") or ""
    if not says(cover, keyword):
        problems.append("The cover text lacks the search phrase")
    label = part_label(package["series_part"]) if package.get("series_part") else ""
    if len(cover.split()) - len(label.split()) > _COVER_WORDS:
        problems.append(f"The cover text is longer than {_COVER_WORDS} words")
    if not says(package.get("pinned_comment") or "", keyword):
        problems.append("The pinned comment lacks the search phrase")
    return problems


def _cut(text: str, limit: int) -> str:
    """The text cut at a word so it fits the limit."""
    if len(text) <= limit:
        return text
    return text[: limit + 1].rsplit(" ", 1)[0].rstrip(" ,;:–-")


def share_message(package: dict[str, Any]) -> str:
    """A short message to paste in Zalo groups or Facebook with the video link."""
    keyword = package.get("search_keyword") or ""
    topic = f" về {keyword}" if keyword else ""
    return (
        f"Mình vừa làm video ngắn{topic}, bạn xem thử nhé: [dán link video vào đây]\n"
        "Thấy hữu ích thì thả tim hoặc chia sẻ giúp mình. "
        "Video có nội dung quảng cáo và có dùng hình ảnh, giọng đọc do AI tạo."
    )


def cross_posts(brief: dict[str, Any], package: dict[str, Any]) -> dict[str, Any]:
    """The text for Facebook or Instagram Reels and for YouTube Shorts, from the TikTok text.

    Neither has the product link: Facebook shows fewer posts with a link in the caption, and the
    TikTok Shop link does not sell on YouTube.
    """
    keyword = package.get("search_keyword") or ""
    captions = package.get("captions") or [""]
    caption = next((c for c in captions if says(first_sentence(c), keyword)), captions[0])
    text = f"{caption}\n\n{' '.join(package.get('hashtags', [])[:_FACEBOOK_HASHTAGS])}".strip()
    title = keyword[:1].upper() + keyword[1:]
    angle = str(brief.get("selling_angle") or "").strip().rstrip(".!")
    if angle and not says(angle, keyword):
        title = f"{title} – {angle}" if title else angle
    part = f" – {part_label(package['series_part'])}" if package.get("series_part") else ""
    shopee_tags = " ".join(package.get("hashtags", [])[:_SHOPEE_HASHTAGS])
    shopee_caption = _cut(first_sentence(caption), _SHOPEE_CAPTION - len(shopee_tags) - 2)
    return {
        "facebook": {"caption": text},
        "shopee": {"caption": f"{shopee_caption}\n\n{shopee_tags}".strip()},
        "share": share_message(package),
        "youtube": {"title": _cut(title, _YOUTUBE_TITLE - len(part)) + part, "description": text},
    }


class PostingPackageWriter:
    """Ask the BAML model for caption options and hashtags grounded in the brief."""

    def __init__(self, client: _BamlPostingClient) -> None:
        self._client = client

    @classmethod
    def from_settings(cls, *, base_url: str, api_key: str, model: str) -> PostingPackageWriter:
        registry = build_client_registry(
            name="PostingPackage",
            base_url=base_url,
            model=model,
            api_key=api_key,
            reasoning_effort=None,
            temperature=0.7,
        )
        return cls(b.with_options(client_registry=registry))

    async def write(self, product: dict[str, Any], brief: dict[str, Any]) -> dict[str, Any]:
        try:
            draft = await self._client.WritePostingPackage(
                json.dumps(product_facts(product), ensure_ascii=False),
                json.dumps(_brief_for_text(brief), ensure_ascii=False),
            )
        except BamlError as error:
            raise PostingPackageError(str(error)) from error
        hashtags = list(dict.fromkeys(_hashtag(tag) for tag in draft.hashtags if tag.strip()))
        return {
            # the brief's phrase is already in its first shot; an older brief has none
            "search_keyword": str(brief.get("search_keyword") or draft.search_keyword).strip(),
            "captions": [caption.strip() for caption in draft.captions if caption.strip()],
            "hashtags": hashtags,
            "cover_text": draft.cover_text.strip(),
            "pinned_comment": draft.pinned_comment.strip(),
            "product_url": product.get("url") or "",
        }
