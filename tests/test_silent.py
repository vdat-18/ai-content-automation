import asyncio
import json
import shutil
import subprocess
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import product_repository, result_repository, runtime_container

from ai_content.domains.marketing.products.captions import CAPTION_BOTTOM
from ai_content.domains.marketing.products.clips import caption_font
from ai_content.domains.marketing.products.media_store import MediaStore
from ai_content.domains.marketing.products.results import ResultService
from ai_content.domains.marketing.products.service import (
    SILENT_STEP,
    KeyframeUnavailable,
    ProductCatalogService,
)
from ai_content.domains.marketing.products.silent import (
    BODY_LINES,
    TEXT_WIDTH,
    scene_cue,
    scene_text,
    short_line,
    wrap,
)
from ai_content.entrypoints.api.dependencies import get_product_catalog_service
from ai_content.entrypoints.api.products import router

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
needs_font = pytest.mark.skipif(caption_font() is None, reason="no font that draws Vietnamese")
PRODUCT_ID = "1730000000000000009"
SHOTS = [
    {
        "voiceover": "Trời nóng mà phom áo vẫn rộng rãi, mặc cả ngày không bết. Mua ngay nhé!",
        "on_screen_text": "Mát cả ngày",
    },
    {"voiceover": "Cốt-tông mềm, giặt máy thoải mái.", "on_screen_text": ""},
]


def test_a_short_line_keeps_whole_sentences_or_cuts_the_first_at_a_comma() -> None:
    said = "Áo mát lắm. Mặc cả ngày không bết, giặt máy thoải mái nha."
    assert short_line(said, 3) == "Áo mát lắm."
    assert short_line(said, 12) == "Áo mát lắm."  # the second sentence does not fit
    assert short_line(said, 20) == said
    assert short_line("Mặc cả ngày không bết, giặt máy thoải mái nha.", 8) == (
        "Mặc cả ngày không bết"
    )
    assert short_line("Một hai ba bốn năm sáu, bảy tám.", 4) == "Một hai ba bốn…"
    assert short_line("Phom áo đẹp.", 3) == "Form áo đẹp."  # the written spelling
    assert short_line(said, 0) == ""


def test_a_scene_shows_its_text_and_as_much_of_the_voice_as_can_be_read() -> None:
    headline, body = scene_text(SHOTS[0], 4.0)  # 12 words can be read, the headline has 3
    assert headline == "Mát cả ngày"
    assert body == "Trời nóng mà form áo vẫn rộng rãi"
    assert len(headline.split()) + len(body.split()) <= 12
    assert scene_text(SHOTS[1], 3.0) == ("Cotton mềm, giặt máy thoải mái.", "")
    assert scene_text({"on_screen_text": "Giặt máy", "voiceover": "Giặt máy."}, 4.0) == (
        "Giặt máy",
        "",
    )
    assert scene_text(SHOTS[0], 1.0) == ("Mát cả ngày", "")  # too short to read more


def test_lines_stay_inside_the_safe_width() -> None:
    measure = lambda text: 40.0 * len(text)  # noqa: E731
    lines = wrap("một hai ba bốn năm sáu bảy tám chín mười mười một", measure)
    assert len(lines) > 1 and all(measure(line) <= TEXT_WIDTH for line in lines)
    assert wrap("", measure) == []


@needs_font
def test_the_scene_text_covers_the_scene_and_keeps_the_body_to_three_lines() -> None:
    font = caption_font()
    assert font is not None
    body = " ".join(["chữ"] * 40)
    cue = scene_cue("Mát {cả} ngày", body, 4.0, font)
    assert (cue.start, cue.end) == (0.2, 3.9)
    headline, _, rest = cue.text.partition(r"\N{\fs66")
    assert "{" not in headline.removeprefix(r"{\c&H00D7FF&}")  # the shot's braces are not tags
    assert rest.count(r"\N") == BODY_LINES - 1 and rest.endswith("…")


def _clip(path: Path, colour: str, seconds: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={colour}:s=360x640:d={seconds}",
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )  # fmt: skip


def _probe(path: Path, entries: str) -> str:
    return subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", entries, "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip


class _NoCalls:
    """A video or voice client that fails the test when it is used."""

    model = "none"

    def __getattr__(self, name: str):
        raise AssertionError(f"the silent version called {name}")


async def _product(media: Path, track: Path) -> ProductCatalogService:
    repository = product_repository()
    package = {"captions": ["Áo mát."], "hashtags": ["#quangcao"], "checklist": ["Bước"]}
    brief = {"title": "Áo mát", "shots": SHOTS, "post_package": package}
    await repository.save_brief(PRODUCT_ID, "idea", brief, "approved")
    for index in range(2):
        await repository.save_keyframe(
            {
                "product_id": PRODUCT_ID, "shot_index": index, "status": "approved",
                "prompt": "p", "image_path": "k.jpg", "attempts": 1, "error": None,
                "qa_problem": "",
            }
        )  # fmt: skip
        _clip(media / "clips" / PRODUCT_ID / f"shot_{index}.mp4", "black", 6)
        await repository.save_clip(
            {
                "product_id": PRODUCT_ID, "shot_index": index, "status": "ready", "job_id": "j",
                "job_model": "m", "video_path": f"clips/{PRODUCT_ID}/shot_{index}.mp4",
                "seconds": 6, "attempts": 1, "error": None, "qa_problem": "",
            }
        )  # fmt: skip
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=800:duration=20",
         str(track)],
        check=True,
    )  # fmt: skip
    (track.parent / "music_licences.json").write_text(
        json.dumps({"tracks": {track.name: {
            "title": "Loop", "source": "made here", "licence": "CC0", "url": "https://x/l"
        }}}),
        encoding="utf-8",
    )  # fmt: skip
    return ProductCatalogService(repository, videographer=_NoCalls(), speaker=_NoCalls())  # type: ignore[arg-type]


@needs_ffmpeg
@needs_font
def test_the_silent_version_is_text_and_music_over_the_same_clips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    library = tmp_path / "music"
    library.mkdir()
    track = library / "loop.wav"
    monkeypatch.setenv("AIC_BGM_PATH", str(track))
    media = tmp_path / "media"
    service = asyncio.run(_product(media, track))
    app = FastAPI()
    app.include_router(router)
    app.state.postgres_runtime = runtime_container()

    async def provide() -> AsyncIterator[ProductCatalogService]:
        yield service

    app.dependency_overrides[get_product_catalog_service] = provide
    client = TestClient(app)
    base = f"/api/v1/products/{PRODUCT_ID}"
    assert client.get(f"{base}/silent").json()["built"] is False
    assert client.get(f"{base}/silent/video").status_code == 404
    refused = client.post(f"{base}/silent/video")
    assert refused.status_code == 409 and "main video first" in refused.json()["detail"]
    assert client.post("/api/v1/products/nope/silent/video").status_code == 404

    # the main video, its shots cut to the voice-over as if it had been read
    folder = media / "videos" / PRODUCT_ID
    folder.mkdir(parents=True)
    held = {"0": 3.0, "1": 2.0}
    (folder / "voiceover.json").write_text(json.dumps({"shot_seconds": held}), encoding="utf-8")
    assert asyncio.run(service.build_video(PRODUCT_ID, media)) is not None
    main = (folder / "video.mp4").read_bytes()

    made = client.post(f"{base}/silent/video")
    assert made.status_code == 200, made.text
    assert made.json() == {"video": f"{base}/silent/video"}
    silent = folder / "silent"
    assert (folder / "video.mp4").read_bytes() == main
    assert (silent / "cover.jpg").is_file() and not list(silent.glob("voiceover*"))
    built = json.loads((silent / "video.json").read_text(encoding="utf-8"))
    assert built["texts"] == [
        "Mát cả ngày Trời nóng mà form áo vẫn…",
        "Cotton mềm, giặt máy thoải mái.",
    ]
    assert built["music_track"]["licence"] == "CC0" and built["disclosure"]["ai_mark"] is True
    assert built["stickers"] == [] and built["seconds"] == pytest.approx(5.0, abs=0.2)
    info = client.get(f"{base}/silent").json()
    assert info["built"] is True and info["texts"] == built["texts"]

    video, plain = silent / "video.mp4", silent / "video_no_music.mp4"
    assert sorted(_probe(video, "stream=codec_type").split()) == ["audio", "video"]
    assert _probe(plain, "stream=codec_type").split() == ["video"]  # no voice and no music
    assert _probe(video, "format_tags=ai_generated").strip() == "true"
    assert float(_probe(video, "format=duration")) == pytest.approx(5.0, abs=0.3)
    # large text on the black clips, ending above TikTok's own text at the bottom
    frame = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", "1", "-i", str(video), "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    rows = [frame[y * 1080 : (y + 1) * 1080] for y in range(1920)]
    lit = [y for y, row in enumerate(rows) if max(row) > 200]
    assert any(y < 400 for y in lit)  # the ad label in the top right corner
    text = [y for y in lit if y > 400]
    assert text and min(text) > 700 and max(text) <= CAPTION_BOTTOM + 20
    assert all(max(rows[y][:100]) < 200 and max(rows[y][-100:]) < 200 for y in text)

    assert client.get(f"{base}/silent/cover").content == (silent / "cover.jpg").read_bytes()
    download = client.get(f"{base}/silent/video?download=true&music=false")
    assert download.content == plain.read_bytes()
    assert f"{PRODUCT_ID}_silent_no_music.mp4" in download.headers["content-disposition"]

    verdict = client.get(f"{base}/originality?output=silent")
    assert verdict.status_code == 200, verdict.text
    assert verdict.json()["match"]["output_id"] == f"video:{PRODUCT_ID}"
    drafts = asyncio.run(service.originality_drafts(PRODUCT_ID, media))
    [draft] = [d for d in drafts if d.kind == "silent"]
    assert draft.output_id == f"video:{PRODUCT_ID}/silent" and draft.hook == built["texts"][0]

    content = client.get(f"{base}/post-package.zip")
    assert content.status_code == 200
    with zipfile.ZipFile(BytesIO(content.content)) as archive:
        assert archive.read("video_silent.mp4") == video.read_bytes()
        assert archive.read("video_silent_no_music.mp4") == plain.read_bytes()
        assert archive.read("cover_silent.jpg") == (silent / "cover.jpg").read_bytes()
        assert f"[ ] {SILENT_STEP}\n" in archive.read("checklist.txt").decode()


async def test_the_silent_version_needs_the_main_video(tmp_path: Path) -> None:
    repository = product_repository()
    service = ProductCatalogService(repository)
    assert await service.build_silent_video(PRODUCT_ID, tmp_path) is None
    await repository.save_brief(PRODUCT_ID, "", {"title": "t", "shots": SHOTS}, "approved")
    with pytest.raises(KeyframeUnavailable, match="main video first"):
        await service.build_silent_video(PRODUCT_ID, tmp_path)


async def test_a_posted_silent_version_goes_in_the_results_ledger(tmp_path: Path) -> None:
    await product_repository().save_brief(PRODUCT_ID, "", {"selling_angle": "Mát"}, "approved")
    results = ResultService(result_repository(), MediaStore(tmp_path))
    post = {
        "source_kind": "silent",
        "source_id": PRODUCT_ID,
        "platform": "tiktok",
        "post_url": "https://www.tiktok.com/@me/video/7445566778899001199",
        "posted_at": datetime(2026, 12, 1, tzinfo=UTC),
    }
    made = await results.create_post(post)
    assert (made["source_kind"], made["variant_id"], made["selling_angle"]) == (
        "silent",
        None,
        "Mát",
    )
    assert (await results.ledger())["posts"][0]["source_label"] == "Silent version"
    with pytest.raises(ValueError, match="other outputs none"):
        await results.create_post(
            {**post, "variant_id": "silent", "post_url": f"{post['post_url']}2"}
        )
