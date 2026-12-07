import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ai_content.domains.marketing.products.clips import caption_font
from ai_content.domains.marketing.products.disclosure import (
    AD_HASHTAG,
    AD_LABEL,
    disclose,
    posting_checklist,
    with_ad_hashtag,
)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def test_the_ad_hashtag_comes_first_and_only_once() -> None:
    assert with_ad_hashtag(["#a", "#QuangCao", "#b"]) == [AD_HASHTAG, "#a", "#b"]
    assert with_ad_hashtag([]) == [AD_HASHTAG]


def test_the_checklist_names_the_tiktok_settings_and_puts_bad_words_first() -> None:
    steps = posting_checklist()
    assert "AI" in steps[0] and any("thương hiệu" in step for step in steps)
    assert any(AD_LABEL in step and AD_HASHTAG in step for step in steps)

    dubbed = posting_checklist(dubbed=True, flagged=["Shopee", "100%", "Shopee"])
    assert dubbed[0].endswith("100%, Shopee.")
    assert "nguyên bản" in dubbed[-1]

    plain = posting_checklist(ad=False)
    assert len(plain) == 1 and AD_LABEL not in plain[0]

    assert any("Commercial Music Library" in step for step in steps)
    assert not any("Commercial Music Library" in step for step in dubbed + plain)

    photo = posting_checklist(photo=True)
    assert "đăng ảnh" in photo[0] and "gắn sản phẩm" in photo[0]
    assert any("trên bài ảnh" in step for step in photo)
    assert not any("video giới thiệu" in step for step in photo)


def _clip(path: Path) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=green:s=320x568:d=1",
         "-f", "lavfi", "-i", "sine=frequency=300:duration=1", "-shortest",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)],
        check=True,
    )  # fmt: skip


def _tags(path: Path) -> dict[str, str]:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(path)],
        capture_output=True, check=True, text=True,
    )  # fmt: skip
    return json.loads(probe.stdout)["format"]["tags"]


@needs_ffmpeg
async def test_the_file_says_it_was_made_with_ai(tmp_path: Path) -> None:
    video = tmp_path / "final.mp4"
    _clip(video)
    drawn = await disclose(video, dubbed=True, ad_label=False)
    assert drawn is False
    tags = _tags(video)
    assert tags["ai_generated"] == "true"
    assert "AI-dubbed" in tags["comment"]
    assert not (tmp_path / "marked_final.mp4").exists()


@needs_ffmpeg
async def test_an_ad_gets_the_label_on_the_picture_when_a_font_is_there(tmp_path: Path) -> None:
    video = tmp_path / "final.mp4"
    _clip(video)
    before = video.read_bytes()
    drawn = await disclose(video)
    assert drawn is (caption_font() is not None)
    assert "AI-generated" in _tags(video)["comment"]
    assert video.read_bytes() != before
