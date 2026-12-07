import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai_content.domains.marketing.products.captions import Cue
from ai_content.domains.marketing.products.clips import caption_font, video_seconds
from ai_content.domains.marketing.products.disclosure import flagged, load_flagged_words
from ai_content.domains.marketing.products.dubbing import (
    DubModel,
    DubUnavailable,
    Segment,
    Spoken,
    _audio_graph,
    caption_cues,
    clean_creator,
    credit_text,
    cut_video,
    has_audio,
    make_voice_track,
    mix_video,
    slot_seconds,
    usable,
    word_budget,
)
from ai_content.domains.marketing.products.word_timing import Timing

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def test_pieces_without_text_or_room_are_dropped_and_the_rest_keep_their_room() -> None:
    segments = [
        Segment(0.0, 1.0, "một"),
        Segment(1.1, 1.3, "chen"),  # only 0.15 s until the next piece starts
        Segment(1.4, 3.0, "hai"),
        Segment(3.5, 4.0, "   "),
    ]
    kept = usable(segments, 6.0)
    assert [s.text for s in kept] == ["một", "hai"]
    # dropping a short piece gives its time to the piece before it
    assert slot_seconds(kept, 6.0) == pytest.approx([1.35, 4.6])


def test_the_last_piece_may_run_to_the_end_and_never_past_it() -> None:
    assert slot_seconds([Segment(5.0, 5.5, "x")], 6.0) == pytest.approx([1.0])
    assert slot_seconds([Segment(7.0, 7.5, "x")], 6.0) == [0.0]


def test_a_piece_can_say_about_three_and_a_half_words_a_second() -> None:
    assert word_budget(2.0) == 7
    assert word_budget(0.1) == 1


def test_the_credit_names_the_creator_or_else_the_site() -> None:
    assert credit_text("  @linh\x00 shop ", "https://v.douyin.com/abc") == "Nguồn: @linh shop"
    assert credit_text("", "https://www.douyin.com/video/1") == "Nguồn: www.douyin.com"
    assert len(clean_creator("a" * 200)) == 60


WORDS = load_flagged_words(Path(__file__).parents[1] / "config" / "flagged_words.json")


def test_a_line_with_a_word_tiktok_does_not_allow_is_marked() -> None:
    assert flagged("Kem này TỐT NHẤT, mua trên Shopee nhé", WORDS) == ["tốt nhất", "Shopee"]
    assert flagged("Hiệu quả thấy rõ 100%", WORDS) == ["100%"]
    assert flagged("Mình thuốc nhuộm... không", ("thuốc",)) == ["thuốc"]
    assert flagged("Thuốcxịt", ("thuốc",)) == []  # only whole words
    assert flagged("Kem mỏng nhẹ, thoa là thấm", WORDS) == []


def test_the_new_voice_lies_over_every_sound_kept_under_it() -> None:
    alone = _audio_graph([])
    assert alone.startswith("[1:a]") and alone.endswith("[aout]") and "amix" not in alone
    graph = _audio_graph(["[2:a]volume=0.7", "[0:a]volume=0.25"])
    assert "asplit=3[voice][sc0][sc1]" in graph
    assert "[0:a]volume=0.25[bed1];[bed1][sc1]sidechaincompress" in graph
    assert "amix=inputs=3" in graph and graph.endswith("[aout]")


class _Answer:
    def __init__(self, texts: list[str]) -> None:
        self.lines = [SimpleNamespace(index=i, text=t) for i, t in enumerate(texts)]


class _Client:
    def __init__(self, texts: list[str] | None = None, error: Exception | None = None) -> None:
        self.texts, self.error, self.asked = texts or [], error, []

    async def TranslateDub(self, payload: str, language: str) -> _Answer:
        self.asked.append((json.loads(payload), language))
        if self.error:
            raise self.error
        return _Answer(self.texts)

    async def WriteDubPost(self, script: str, credit: str):
        return SimpleNamespace(captions=[" Một ", ""], hashtags=["#a", " "])


async def test_every_piece_is_translated_with_the_words_it_has_room_for() -> None:
    client = _Client([" Xin  chào ", "Mua đi"])
    lines = await DubModel(client).translate(
        [Segment(0, 1, "你好"), Segment(2, 3, "买")], [1.9, 4.0], "zh"
    )
    assert lines == ["Xin chào", "Mua đi"]
    sent, language = client.asked[0]
    assert language == "zh"
    assert sent == [
        {"index": 0, "text": "你好", "max_words": 6},
        {"index": 1, "text": "买", "max_words": 14},
    ]


async def test_a_translation_that_misses_a_piece_is_an_error() -> None:
    with pytest.raises(DubUnavailable, match="every piece"):
        await DubModel(_Client(["only one"])).translate(
            [Segment(0, 1, "a"), Segment(2, 3, "b")], [1.0, 1.0], "zh"
        )


async def test_a_failed_call_names_the_translation() -> None:
    from baml_py.baml_py import BamlError

    with pytest.raises(DubUnavailable, match="translation failed"):
        await DubModel(_Client(error=BamlError("down"))).translate(
            [Segment(0, 1, "a")], [1.0], "zh"
        )


async def test_the_post_text_keeps_only_real_captions_and_hashtags() -> None:
    post = await DubModel(_Client()).write_post("script", "Nguồn: x")
    assert post == {"captions": ["Một"], "hashtags": ["#a"]}


def test_captions_follow_the_voice_and_the_source_stays_on_the_picture() -> None:
    spoken = [Spoken("áo mát lắm", 2.0, 1.5, (0.0, 0.5, 1.0), False)]
    cues = caption_cues(spoken, 8.0, "Nguồn: {@linh}")
    words, credit = cues[:-1], cues[-1]
    assert words[0].start == pytest.approx(2.0) and words[-1].end == pytest.approx(3.5)
    assert credit == Cue(0.0, 8.0, credit.text)
    assert credit.text.endswith("Nguồn: (@linh)")  # braces would be read as ASS tags
    assert credit.text.startswith(r"{\an7\pos(40,180)")


def test_without_captions_the_source_stays_and_an_ad_gets_its_label() -> None:
    spoken = [Spoken("áo mát lắm", 2.0, 1.5, (0.0, 0.5, 1.0), False)]
    cues = caption_cues(spoken, 8.0, "Nguồn: @linh", words=False, ad_label=True)
    assert len(cues) == 2
    assert cues[0].text.endswith("Nguồn: @linh")
    assert cues[1] == Cue(0.0, 8.0, cues[1].text) and cues[1].text.endswith("Quảng cáo")


class _Tone:
    model = "tts"

    async def speak(self, text, voice=None):
        return subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=1",
             "-f", "mp3", "-"],
            capture_output=True, check=True,
        ).stdout  # fmt: skip


async def _timer(audio, text):
    return Timing([0.1 * i for i, _ in enumerate(text.split())], 0.9)


@needs_ffmpeg
async def test_the_voice_is_placed_where_each_piece_starts_and_the_track_fills_the_video(
    tmp_path,
) -> None:
    segments = [Segment(0.5, 1.8, "a"), Segment(3.0, 4.5, "b")]
    slots = slot_seconds(segments, 6.0)
    spoken = await make_voice_track(
        _Tone(),
        ["áo mát", "mua đi"],
        segments,
        slots,
        6.0,
        tmp_path / "voice.wav",
        None,
        _timer,  # type: ignore[arg-type]
    )
    assert [s.start for s in spoken] == [0.5, 3.0]
    assert spoken[0].starts == pytest.approx((0.0, 0.1))
    assert all(0 < s.heard <= slot for s, slot in zip(spoken, slots, strict=True))
    assert await video_seconds(tmp_path / "voice.wav") == pytest.approx(6.0, abs=0.1)
    assert not list(tmp_path.glob("dub_*"))  # the scratch files are gone


@needs_ffmpeg
async def test_a_line_too_long_for_its_room_is_reported(tmp_path) -> None:
    segments = [Segment(0.0, 0.5, "a"), Segment(0.7, 3.0, "b")]  # the first has 0.65 s
    spoken = await make_voice_track(
        _Tone(), ["dài lắm", ""], segments, slot_seconds(segments, 4.0),  # type: ignore[arg-type]
        4.0, tmp_path / "voice.wav", None, _timer,
    )  # fmt: skip
    assert [s.overflow for s in spoken] == [True]  # the empty line is not read


@needs_ffmpeg
async def test_a_video_with_no_line_to_read_is_refused(tmp_path) -> None:
    with pytest.raises(DubUnavailable, match="has a line to read"):
        await make_voice_track(
            _Tone(),
            [""],
            [Segment(0, 1, "a")],
            [1.0],
            2.0,
            tmp_path / "v.wav",
            None,
            _timer,  # type: ignore[arg-type]
        )


def _video(path, seconds: int = 6) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=360x640:d={seconds}:r=24",
         "-f", "lavfi", "-i", f"sine=frequency=500:duration={seconds}", "-shortest",
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )  # fmt: skip


def _streams(path) -> set[str]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
        capture_output=True, check=True, text=True,
    ).stdout  # fmt: skip
    return set(out.split())


@needs_ffmpeg
@pytest.mark.parametrize(("music", "original"), [(False, False), (True, False), (True, True)])
async def test_the_dubbed_video_keeps_the_picture_and_has_one_new_voice(
    tmp_path, music, original
) -> None:
    source, voice, output = tmp_path / "s.mp4", tmp_path / "voice.wav", tmp_path / "out" / "d.mp4"
    _video(source)
    segments = [Segment(0.5, 1.8, "a")]
    spoken = await make_voice_track(
        _Tone(),
        ["áo mát lắm"],
        segments,
        slot_seconds(segments, 6.0),
        6.0,
        voice,
        None,
        _timer,  # type: ignore[arg-type]
    )
    cues = caption_cues(spoken, 6.0, "Nguồn: @linh") if caption_font() else None
    await mix_video(source, voice, output, total=6.0, cues=cues, music=music, original=original)
    assert await video_seconds(output) == pytest.approx(6.0, abs=0.3)
    assert _streams(output) == {"video", "audio"}
    assert not list(output.parent.glob("dub_captions.ass"))


@needs_ffmpeg
async def test_a_part_of_a_video_is_cut_on_the_exact_seconds(tmp_path) -> None:
    source, part = tmp_path / "s.mp4", tmp_path / "part.mp4"
    _video(source)
    await cut_video(source, part, 1.0, 3.5)
    assert await video_seconds(part) == pytest.approx(2.5, abs=0.1)
    assert await has_audio(part)


@needs_ffmpeg
async def test_a_video_without_sound_is_known(tmp_path) -> None:
    silent = tmp_path / "silent.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x160:d=1", str(silent)],
        check=True,
    )
    assert not await has_audio(silent)
