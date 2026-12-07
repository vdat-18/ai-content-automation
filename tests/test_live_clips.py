"""Finding the stretches of a LIVE transcript that talk about a product, and cutting them."""

import shutil
import subprocess
from pathlib import Path

import pytest

from ai_content.domains.marketing.products.clips import video_seconds
from ai_content.domains.marketing.products.dubbing import Segment
from ai_content.domains.marketing.products.live_clips import (
    MAX_SECONDS,
    MIN_SECONDS,
    Product,
    count_mentions,
    find_candidates,
    fold,
    window_text,
)
from ai_content.domains.marketing.products.live_cut import (
    caption_cues,
    clip_caption,
    clip_checklist,
    cut_clip,
    picture_size,
)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

SUNSCREEN = Product("p1", "Kem Chống Nắng Anessa SPF50 nữ")
JACKET = Product("p2", "Áo khoác dù Hanvi chống nước")
TALK = (
    "Cái này mình dùng mỗi ngày thấy nhẹ da và không bết dính khi ra ngoài trời nắng nhé mọi người."
)
MENTION = "Các bạn ơi kem chống nắng Anessa này đang giảm giá trong phòng LIVE hôm nay nhé."


def _lines(start: float, texts: list[str], seconds: float = 4.0, gap: float = 0.5) -> list[Segment]:
    segments, at = [], start
    for text in texts:
        segments.append(Segment(at, at + seconds, text))
        at += seconds + gap
    return segments


def _sunscreen_talk(start: float, rounds: int = 3) -> list[Segment]:
    return _lines(start, [MENTION, TALK, TALK, MENTION, TALK, TALK] * rounds)


def test_words_are_compared_without_case_or_tone_marks() -> None:
    assert fold("Đẹp Áo Khoác, DÙ!") == ["dep", "ao", "khoac", "du"]
    assert fold("kem chong nang") == fold("Kem chống nắng")


def test_neighbouring_matching_words_are_one_mention() -> None:
    single, double = (
        frozenset({"anessa"}),
        frozenset({("kem", "chong"), ("chong", "nang"), ("nang", "anessa")}),
    )
    words = fold("Kem chống nắng Anessa này, kem chống nắng thôi, anessa")
    assert count_mentions(words, single, double) == 3


def test_a_product_is_found_where_it_is_named_again_and_again() -> None:
    segments = [
        *_lines(0, ["Chào cả nhà đã vào phòng LIVE của em nha."] * 3),
        *_sunscreen_talk(30.0, rounds=1),
    ]
    found = find_candidates(segments, [SUNSCREEN, JACKET])
    assert [c.product_id for c in found] == ["p1"]
    window = found[0]
    assert window.title == SUNSCREEN.title
    assert MIN_SECONDS <= window.end - window.start <= MAX_SECONDS
    assert window.mentions == 2 and window.density > 1
    assert "Anessa" in window.text and window.share == pytest.approx(2 / 5, abs=0.01)


def test_matching_works_on_a_transcript_without_any_tone_marks() -> None:
    plain = [
        Segment(s.start, s.end, " ".join(fold(s.text)) + ".")
        for s in _sunscreen_talk(0.0, rounds=1)
    ]
    assert [c.product_id for c in find_candidates(plain, [SUNSCREEN, JACKET])] == ["p1"]


def test_a_sentence_the_transcript_broke_in_two_is_kept_whole() -> None:
    segments = [
        Segment(0.0, 4.0, TALK),
        Segment(4.2, 8.0, "Và mình nói thêm là kem chống nắng Anessa dùng cả"),
        Segment(8.2, 12.0, "ngày không sao."),
        *_lines(13.0, [MENTION, TALK, TALK, TALK, TALK]),
    ]
    window = find_candidates(segments, [SUNSCREEN])[0]
    assert window.start == 0.0  # pulled back to the start of the broken sentence's segment run
    assert "cả ngày không sao." in window.text


def test_a_window_ends_at_the_end_of_a_sentence() -> None:
    texts = [
        MENTION,
        TALK,
        "Còn một điều nữa là kem chống nắng Anessa nhẹ",
        "và thấm rất nhanh nữa.",
        TALK,
    ]
    segments = _lines(0.0, texts * 2)
    window = find_candidates(segments, [SUNSCREEN])[0]
    assert window.text.rstrip().endswith(".")


def test_mentions_a_little_apart_are_merged_into_one_window() -> None:
    segments = [
        *_lines(0, [MENTION, TALK, TALK]),
        *_lines(20.0, [MENTION, TALK, TALK, TALK]),
    ]
    found = find_candidates(segments, [SUNSCREEN])
    assert len(found) == 1 and found[0].mentions == 2 and found[0].start == 0.0


def test_a_long_stretch_is_cut_into_windows_of_at_most_a_minute() -> None:
    found = find_candidates(_sunscreen_talk(0.0, rounds=6), [SUNSCREEN])
    assert len(found) >= 2
    assert all(MIN_SECONDS <= c.end - c.start <= MAX_SECONDS for c in found)
    spans = sorted((c.start, c.end) for c in found)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:], strict=False))  # none overlap


def test_one_mention_is_not_a_stretch() -> None:
    segments = _lines(0, [MENTION, TALK, TALK, TALK, TALK, TALK])
    assert find_candidates(segments, [SUNSCREEN]) == []


def test_windows_that_are_mostly_silence_or_filler_are_dropped() -> None:
    sparse = [Segment(i * 12.0, i * 12.0 + 1.5, "kem chống nắng Anessa nhé.") for i in range(6)]
    assert find_candidates(sparse, [SUNSCREEN]) == []
    filler = _lines(0, ["Dạ vâng ok nha anessa alo."] * 8)
    assert find_candidates(filler, [SUNSCREEN]) == []


def test_windows_are_ranked_by_how_much_of_them_talks_about_the_product() -> None:
    quiet = _lines(0, [MENTION, TALK, TALK, TALK, TALK, MENTION, TALK, TALK])
    busy = _lines(200.0, [MENTION, TALK, MENTION, TALK, MENTION, TALK, MENTION, TALK])
    found = find_candidates([*quiet, *busy], [SUNSCREEN])
    assert [round(c.start) for c in found] == [200, 0]
    assert found[0].density > found[1].density


def test_each_product_gets_its_own_windows() -> None:
    jacket = "Áo khoác dù Hanvi này chống nước tốt lắm mọi người ơi nhé."
    segments = [
        *_lines(0, [MENTION, TALK, TALK, MENTION, TALK]),
        *_lines(100.0, [jacket, TALK, TALK, jacket, TALK]),
    ]
    by_product = {c.product_id: c for c in find_candidates(segments, [SUNSCREEN, JACKET])}
    assert set(by_product) == {"p1", "p2"}
    assert by_product["p1"].end <= 40 < 100 <= by_product["p2"].start


def test_words_shared_by_many_products_do_not_identify_one() -> None:
    cream = [
        Product(f"c{n}", f"Kem dưỡng da {name}")
        for n, name in enumerate(("Aloe", "Cocoon", "Nivea", "Dove"))
    ]
    segments = _lines(0, ["Kem dưỡng da này mình dùng mỗi ngày và thấy rất ổn nhé mọi người."] * 8)
    assert find_candidates(segments, cream) == []


def test_the_words_of_a_window_can_be_read_back() -> None:
    segments = _lines(0, ["một.", "hai.", "ba."])
    assert window_text(segments, 4.5, 9.0) == "hai."
    assert window_text(segments, 0.0, 100.0) == "một. hai. ba."


# Cutting


def _recording(path: Path, size: str, seconds: int = 12) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={size}:d={seconds}:r=24",
         "-f", "lavfi", "-i", f"sine=frequency=400:duration={seconds}", "-shortest",
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )  # fmt: skip


def _picture(path: Path) -> tuple[str, str]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
         "-of", "csv=p=0", str(path)],
        capture_output=True, check=True, text=True,
    ).stdout.split()  # fmt: skip
    return tuple(out)  # type: ignore[return-value]


def test_captions_follow_the_sentences_inside_the_clip() -> None:
    segments = [
        Segment(1.0, 3.0, "một hai ba bốn"),
        Segment(6.0, 8.0, "năm sáu"),
        Segment(30, 32, "xa"),
    ]
    cues = caption_cues(segments, start=2.0, end=7.0)
    assert cues and cues[0].start == 0.0  # the first sentence began before the clip
    assert all(0 <= c.start < c.end <= 5.0 for c in cues)
    assert not any("xa" in c.text for c in cues)


@needs_ffmpeg
@pytest.mark.parametrize("size", ["360x640", "640x360"])
async def test_a_clip_is_cut_vertical_whatever_the_recording_shape(
    tmp_path: Path, size: str
) -> None:
    source = tmp_path / "live.mp4"
    _recording(source, size)
    assert await picture_size(source) == tuple(int(n) for n in size.split("x"))
    output = tmp_path / "clip" / "clip.mp4"
    cues = caption_cues([Segment(2.0, 6.0, "áo này mặc rất mát")], 2.0, 8.0)
    await cut_clip(source, output, start=2.0, end=8.0, cues=cues, ad_label=True)
    assert await picture_size(output) == (1080, 1920)
    assert await video_seconds(output) == pytest.approx(6.0, abs=0.3)
    assert "audio" in _picture(output)
    tags = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "default=nw=1", str(output)],
        capture_output=True, check=True, text=True,
    ).stdout  # fmt: skip
    assert "ai_generated" not in tags  # real footage carries no AI mark
    assert not (output.parent / "live_captions.ass").exists()


def test_the_post_text_comes_from_the_product_data_only() -> None:
    detail = {"title": "Kem chống nắng Anessa", "price": {"sale": "199000", "original": "250000"}}
    caption, tags, keyword = clip_caption(detail, "kem chống nắng đi biển", ad_label=True)
    assert keyword == "kem chống nắng đi biển" and caption.splitlines()[0] == keyword
    assert "Giá: 199.000đ" in caption and tags[0] == "#quangcao"
    caption, tags, keyword = clip_caption(detail, "", ad_label=False)
    assert keyword == "Kem chống nắng Anessa" and "#quangcao" not in tags
    assert clip_caption(None, "", ad_label=True)[0] == ""


def test_the_checklist_of_a_live_clip_has_no_ai_label_step() -> None:
    steps = clip_checklist(ad_label=True, flagged_words=["tốt nhất"], price_shown=True)
    text = "\n".join(steps)
    assert steps[0].startswith("Sửa trước khi đăng") and "tốt nhất" in steps[0]
    assert "không bật nhãn AI" in text and "Quảng cáo" in text and "giá" in text.lower()
    assert "Bật “Nội dung do AI tạo”" not in text
