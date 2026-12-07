"""What a finished video says about itself: made with AI, and an ad when it sells something.

Vietnam's AI Law (134/2025/QH15, from 1 March 2026) asks for a machine-readable mark on audio and
video made with AI, and the Advertising Law (75/2025/QH15, from 1 January 2026) asks a creator to
make an ad recognisable as one before and while it runs. TikTok asks for its AI-generated label on
realistic AI content and for the branded-content setting on paid promotion. The file carries the
mark, the picture carries the ad label, and the posting checklist names the TikTok settings, since
they can only be switched on when the video is posted.

The implementing decree of the AI Law had not fixed the format of the mark when this was written,
so the mark is plain MP4 metadata, not C2PA content credentials.
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from pathlib import Path

from .clips import _run, caption_font

AD_LABEL = "Quảng cáo"
AD_HASHTAG = "#quangcao"
_AI_NOTE = "AI-generated content (made with AI: images, video and voice)"
PHOTO_NOTE = "AI-generated image (made with AI)"
_DUB_NOTE = "AI-dubbed content (the voice and its translation were made with AI)"
_LABEL_TOP = 175  # below the status bar TikTok draws over the top of the picture
_LABEL_RIGHT = 40


def load_flagged_words(path: Path) -> tuple[str, ...]:
    """The words a script, line or caption should not say, from the versioned list in config."""
    return tuple(json.loads(path.read_text(encoding="utf-8"))["words"])


def flagged(text: str, words: tuple[str, ...]) -> list[str]:
    """The listed words a text says, matched as whole words and ignoring case."""
    # the same letter can be one character or a base letter plus a tone mark, depending on where
    # the text was typed or pasted from
    text = unicodedata.normalize("NFC", text)
    return [
        w
        for w in words
        if re.search(rf"(?<!\w){re.escape(unicodedata.normalize('NFC', w))}(?!\w)", text, re.I)
    ]


def ad_label_filter(font: Path) -> str:
    """The ffmpeg filter that draws the ad label in the top right corner."""
    font_path = font.as_posix().replace(":", r"\:")
    return (
        f"drawtext=fontfile='{font_path}':text='{AD_LABEL}':fontcolor=white:fontsize=40"
        f":box=1:boxcolor=black@0.55:boxborderw=14:x=w-text_w-{_LABEL_RIGHT}:y={_LABEL_TOP}"
    )


async def disclose(video: Path, *, dubbed: bool = False, ad_label: bool = True) -> bool:
    """Write the AI mark into the file and, for an ad, the ad label on the whole picture.

    Returns whether the ad label is on the picture: it needs a font that draws Vietnamese.
    """
    note = _DUB_NOTE if dubbed else _AI_NOTE
    font = caption_font() if ad_label else None
    marked = video.with_name(f"marked_{video.name}")
    picture = (
        ["-vf", ad_label_filter(font), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p"]
        if font is not None
        else ["-c:v", "copy"]
    )  # fmt: skip
    try:
        await _run(
            "ffmpeg", "-v", "error", "-y", "-i", str(video), "-map", "0", *picture, "-c:a", "copy",
            "-metadata", f"comment={note}",
            "-metadata", f"description={note}",
            "-metadata", "ai_generated=true",
            "-metadata", f"ai_disclosure={note}",
            "-movflags", "+faststart+use_metadata_tags",
            str(marked),
        )  # fmt: skip
        shutil.move(marked, video)
    finally:
        marked.unlink(missing_ok=True)
    return font is not None


def posting_checklist(
    *, dubbed: bool = False, ad: bool = True, flagged: list[str] | None = None, photo: bool = False
) -> list[str]:
    """What to do in TikTok when posting, in the order the posting screen asks for it."""
    post = "bài ảnh" if photo else "video"
    steps = ["Bật “Nội dung do AI tạo” (AI-generated content) trong phần cài đặt khi đăng."]
    if photo:
        steps.insert(
            0,
            "Chọn đăng ảnh (không phải video), giữ đúng thứ tự từ ảnh 1, rồi gắn sản phẩm vào bài; "
            "nếu tài khoản chưa gắn được sản phẩm cho bài ảnh, hãy đăng video của sản phẩm.",
        )
    if ad and not photo and not dubbed:  # only the product video has a version without music
        steps.append(
            "Đăng bản không có nhạc nền rồi chọn nhạc ngay trong TikTok: tài khoản doanh nghiệp chỉ "
            "dùng nhạc trong Thư viện nhạc thương mại (Commercial Music Library)."
        )
    if ad:
        steps += [
            f"Bật “Nội dung thương hiệu” hoặc “Quảng cáo” khi {post} giới thiệu sản phẩm để bán "
            "hoặc nhận hoa hồng.",
            f"Giữ chữ “{AD_LABEL}” trên {post} và hashtag {AD_HASHTAG} trong caption.",
            "Chỉ nói về sản phẩm bạn đã dùng hoặc hiểu rõ; giữ giấy tờ sản phẩm khi được hỏi.",
        ]
    if dubbed:
        steps.append(
            "Giữ phần của riêng bạn ở đầu video, kể cả khi sửa lại trên CapCut: video chỉ thay "
            "giọng bị TikTok Shop tính là nội dung không nguyên bản."
        )
    if flagged:
        steps.insert(
            0, f"Sửa trước khi đăng, TikTok không cho nói: {', '.join(sorted(set(flagged)))}."
        )
    return steps


def with_ad_hashtag(hashtags: list[str]) -> list[str]:
    """The hashtags with the ad hashtag first, once."""
    return [AD_HASHTAG, *(tag for tag in hashtags if tag.lower() != AD_HASHTAG)]
