import pytest

from ai_content.domains.marketing.products.captions import Cue, line_cues
from ai_content.domains.marketing.products.subtitles import (
    dub_srt,
    dub_transcript,
    srt_document,
    srt_time,
)


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (0, "00:00:00,000"),
        (1.5, "00:00:01,500"),
        (59.9996, "00:01:00,000"),
        (3661.007, "01:01:01,007"),
        (-2, "00:00:00,000"),
    ],
)
def test_a_time_is_hours_minutes_seconds_comma_milliseconds(seconds: float, text: str) -> None:
    assert srt_time(seconds) == text


def test_cues_are_numbered_and_blank_line_separated() -> None:
    document = srt_document([Cue(0, 1.25, "Xin chào"), Cue(1.25, 3, "các bạn")])
    assert document == (
        "1\n00:00:00,000 --> 00:00:01,250\nXin chào\n\n2\n00:00:01,250 --> 00:00:03,000\ncác bạn\n"
    )


def test_text_cannot_break_a_cue_or_add_markup() -> None:
    document = srt_document([Cue(0, 1, "một\n\nhai <i>ba</i>  bốn >")])
    assert document == "1\n00:00:00,000 --> 00:00:01,000\nmột hai ba bốn\n"


def test_empty_or_zero_length_cues_are_left_out_and_numbering_stays_dense() -> None:
    cues = [Cue(0, 1, "  "), Cue(1, 1, "x"), Cue(2, 1, "y"), Cue(3, 4, "ok")]
    assert srt_document(cues) == "1\n00:00:03,000 --> 00:00:04,000\nok\n"
    assert srt_document([]) == ""


def test_an_offset_moves_every_cue() -> None:
    assert "00:00:04,500 --> 00:00:05,500" in srt_document([Cue(0.5, 1.5, "a")], offset=4)


SEGMENTS = [
    {"start": 0.0, "end": 2.5, "text": "你好", "vi": "Xin chào", "flags": []},
    {"start": 2.5, "end": 5.0, "text": "最好", "vi": "Tốt nhất", "flags": ["tốt nhất"]},
    {"start": 5.0, "end": 6.0, "text": "x", "vi": "", "flags": []},
]


def test_a_dub_has_its_vietnamese_lines_as_subtitles_and_skips_empty_ones() -> None:
    document = dub_srt(SEGMENTS, offset=3)
    assert document.count("-->") == 2
    assert "1\n00:00:03,000 --> 00:00:05,500\nXin chào" in document
    assert dub_srt([]) == ""


def test_the_transcript_pairs_source_and_vietnamese_and_marks_flagged_words() -> None:
    text = dub_transcript(SEGMENTS)
    assert "[1] 00:00.0 - 00:02.5\nGốc: 你好\nViệt: Xin chào" in text
    assert "Việt: Tốt nhất\nCẢNH BÁO từ cấm: tốt nhất" in text
    assert text.count("CẢNH BÁO") == 1
    assert dub_transcript([]) == ""


def test_lines_are_timed_by_the_heard_words_and_never_by_a_guess() -> None:
    words = "Một hai ba bốn năm sáu"
    cues = line_cues(words, 6.0, [0, 1, 2, 3, 4, 5])
    assert [c.text for c in cues] == ["Một hai ba", "bốn năm sáu"]
    assert (cues[0].start, cues[0].end, cues[1].start, cues[1].end) == (0, 3, 3, 6.0)
    assert line_cues(words, 6.0, []) == []  # words not timed
    assert line_cues(words, 0, [0, 1, 2, 3, 4, 5]) == []
    assert line_cues("", 3.0, []) == []
