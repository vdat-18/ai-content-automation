import asyncio
import io
import json
import shutil
import subprocess
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from tests.pgstore import originality_repository, product_repository, runtime_container

from ai_content.domains.marketing.products import originality as originality_module
from ai_content.domains.marketing.products.clips import caption_font
from ai_content.domains.marketing.products.originality import (
    OriginalityGuard,
    OutputDraft,
    checklist_lines,
    clip_share,
    image_hash,
    normalized,
    text_similarity,
    verdict,
    video_hashes,
    visual_share,
)
from ai_content.domains.marketing.products.service import ProductCatalogService
from ai_content.entrypoints.api.dependencies import get_product_catalog_service
from ai_content.entrypoints.api.products import router

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
needs_font = pytest.mark.skipif(caption_font() is None, reason="no font that draws Vietnamese")
PRODUCT_ID = "61"
SHOTS = [
    {"voiceover": "Da dầu đi nắng là bết cả ngày", "on_screen_text": "Da dầu đi nắng?"},
    {"voiceover": "Kem này thấm nhanh, không để vệt trắng", "on_screen_text": "Thấm nhanh"},
    {"voiceover": "Giá chỉ một trăm năm mươi chín nghìn", "on_screen_text": "159k"},
]
HOOK = "Bôi kem mà vẫn bóng dầu?"


def _video(path: Path, source: str, seconds: int = 4, quality: int = 23) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{source}=size=180x320:rate=10",
         "-t", str(seconds), "-c:v", "libx264", "-crf", str(quality), "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )  # fmt: skip


def _print(**changes: object) -> dict[str, object]:
    """A stored fingerprint with every signal set, changed by `changes`."""
    base: dict[str, object] = {
        "output_id": "video:61",
        "kind": "video",
        "group_id": "61",
        "title": "Kem chống nắng",
        "stamp": "s",
        "clips": ["clips/61/shot_0.mp4#1", "clips/61/shot_1.mp4#1", "clips/61/shot_2.mp4#1"],
        "voiceover": normalized(" ".join(s["voiceover"] for s in SHOTS)),
        "hook": normalized(SHOTS[0]["on_screen_text"]),
        "frames": [f"{value:016x}" for value in (0x0F0F, 0xFF00FF, 0x123456789A)],
    }
    return {**base, **changes}


def test_text_is_compared_without_case_or_punctuation_but_with_vietnamese_marks() -> None:
    assert normalized("  Da DẦU, đi nắng?! ") == "da dầu đi nắng"
    assert text_similarity(normalized("Da dầu đi nắng"), normalized("da dầu, đi nắng!")) == 1.0
    assert text_similarity("da dầu", "da dâu") < 1.0  # another word, not the same one
    assert text_similarity("", "da dầu") == 0.0


def test_clip_and_frame_shares_count_what_the_target_repeats() -> None:
    assert clip_share(["a", "b", "c", "d"], ["a", "b", "x"]) == 0.5
    assert clip_share([], ["a"]) == 0.0
    near = 0xFFFF_0000_FFFF_0000
    assert visual_share([near, 0xAAAA], [near ^ 0b111]) == 0.5  # 3 bits apart: the same picture
    assert visual_share([near], [near ^ 0xFFFF]) == 0.0  # 16 bits apart: another picture
    assert visual_share([0, 0], [0]) == 0.0  # flat frames look like everything, so do not count


def test_an_identical_output_is_a_duplicate_and_another_one_is_different() -> None:
    same = verdict(_print(), [_print(output_id="video:61-v2", group_id="61-v2")])
    assert same["level"] == "duplicate" and same["percent"] == 100
    assert same["verdict"].startswith("Trùng với video “Kem chống nắng”")
    assert "Dùng lại 3/3 cảnh" in same["reasons"][0]
    assert "Cùng câu mở đầu trên màn hình." in same["reasons"]
    assert same["fixes"][0].startswith("Viết câu mở đầu và lời đọc mới")
    assert "đừng đăng cả hai trên cùng một tài khoản" in same["fixes"][-1]

    other = _print(
        output_id="video:77",
        clips=["clips/77/shot_0.mp4#1"],
        voiceover=normalized("Nồi chiên không dầu chín đều"),
        hook=normalized("Nồi chiên"),
        frames=[f"{0xF0F0F0F0F0F0F0F0:016x}"],
    )
    different = verdict(_print(), [other])
    assert (different["level"], different["verdict"], different["match"]) == (
        "different",
        "Khác biệt",
        None,
    )
    assert checklist_lines(different) == [
        "Kiểm tra trùng lặp: khác biệt so với 1 video và bài ảnh đã làm."
    ]
    assert verdict(_print(), [])["compared"] == 0


def test_the_screen_gets_the_same_verdict_in_english() -> None:
    same = verdict(_print(), [_print(output_id="video:61-v2", group_id="61-v2")])
    english = same["en"]
    assert english["verdict"] == "Duplicate of video “Kem chống nắng” (100%)"
    assert english["reasons"][0].startswith("Reuses 3/3 identical scenes")
    assert "Same opening line on screen." in english["reasons"]
    assert english["fixes"][0].startswith("Write a new opening line")
    assert len(english["reasons"]) == len(same["reasons"]) and len(english["fixes"]) == len(
        same["fixes"]
    )

    nothing = verdict(_print(), [])
    assert nothing["en"] == {"verdict": "Different", "reasons": [], "fixes": [], "hook_note": ""}


def test_a_hook_variant_is_near_its_main_video_and_says_how_to_post_it() -> None:
    said = [HOOK, *(s["voiceover"] for s in SHOTS[1:])]
    hook = _print(
        output_id="video:61/hook_1",
        kind="hook",
        voiceover=normalized(" ".join(said)),
        hook=normalized(HOOK),
    )
    result = verdict(hook, [_print()])
    assert result["level"] == "near"
    assert result["verdict"] == f"Gần giống video “Kem chống nắng” ({result['percent']}%)"
    assert 50 <= result["percent"] < 90
    assert "cùng một tài khoản" in result["hook_note"]
    lines = checklist_lines(result)
    assert lines[0].startswith("Kiểm tra trùng lặp: Gần giống") and lines[2] == result["hook_note"]
    assert lines[1].startswith("Cách sửa rẻ nhất: ")

    assert result["en"]["verdict"] == f"Close to video “Kem chống nắng” ({result['percent']}%)"
    assert "do not post them all on one account" in result["en"]["hook_note"]

    # the main video is told the same about its hook variant
    back = verdict(_print(), [hook])
    assert back["match"]["name"] == "bản hook 1 của “Kem chống nắng”" and back["hook_note"]

    # a new opening clip, a new voice and a new text make it different
    remade = _print(
        output_id="video:61/hook_2",
        kind="hook",
        clips=["clips/61-v2/shot_0.mp4#1", *_print()["clips"][1:]],  # type: ignore[index]
        voiceover=normalized("Một câu mở đầu khác hẳn, đọc bằng giọng khác"),
        hook=normalized("Câu khác"),
        frames=[f"{0xF0F0F0F0F0F0F0F0:016x}"],
    )
    assert verdict(remade, [_print()])["level"] == "different"


@needs_ffmpeg
async def test_the_frames_of_a_video_are_hashed_once_a_second(tmp_path: Path) -> None:
    first, again, other = tmp_path / "a.mp4", tmp_path / "b.mp4", tmp_path / "c.mp4"
    _video(first, "testsrc")
    _video(again, "testsrc", quality=35)  # the same picture, coded again
    _video(other, "mandelbrot")
    hashes = await video_hashes(first)
    assert len(hashes) == 4
    assert visual_share(hashes, await video_hashes(again)) == 1.0
    assert visual_share(hashes, await video_hashes(other)) < 0.5
    with pytest.raises(originality_module.OriginalityUnavailable):
        await video_hashes(tmp_path / "missing.mp4")


def test_a_slide_hash_survives_recompression(tmp_path: Path) -> None:
    picture = Image.effect_mandelbrot((270, 480), (-2, -1.5, 1, 1.5), 60).convert("RGB")
    picture.save(tmp_path / "a.jpg", quality=95)
    picture.save(tmp_path / "b.jpg", quality=40)
    picture.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(tmp_path / "c.jpg", quality=95)
    first = image_hash(tmp_path / "a.jpg")
    assert visual_share([first], [image_hash(tmp_path / "b.jpg")]) == 1.0
    assert visual_share([first], [image_hash(tmp_path / "c.jpg")]) == 0.0


@needs_ffmpeg
async def test_the_guard_takes_a_fingerprint_again_only_when_the_file_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    video = tmp_path / "video.mp4"
    _video(video, "testsrc")
    taken: list[str] = []
    real = originality_module.fingerprint

    async def counting(draft: OutputDraft, stamp: str) -> dict[str, object]:
        taken.append(draft.output_id)
        return await real(draft, stamp)

    monkeypatch.setattr(originality_module, "fingerprint", counting)
    guard = OriginalityGuard(originality_repository())
    draft = OutputDraft("video:61", "video", "61", "Kem", (video,), ("c#1",), "Da dầu", "Da")
    assert await guard.check("video:61") is None
    await guard.refresh([draft])
    await guard.refresh([draft])
    assert taken == ["video:61"]
    result = await guard.check("video:61")
    assert result is not None and (result["level"], result["compared"]) == ("different", 0)

    _video(video, "mandelbrot")
    await guard.refresh([draft])
    assert taken == ["video:61", "video:61"]


async def _product(media: Path) -> ProductCatalogService:
    """A product with a main video and one hook variant whose picture is the same."""
    repository = product_repository()
    await repository.upsert_detail(
        {"product_id": PRODUCT_ID, "title": "Kem", "price": {"sale": "159000"}, "images": ["u"]}
    )
    await repository.save_brief(
        PRODUCT_ID, "idea", {"title": "Kem chống nắng", "shots": SHOTS}, "approved"
    )
    for index in range(len(SHOTS)):
        image = media / f"keyframes/{PRODUCT_ID}/shot_{index}.jpg"
        image.parent.mkdir(parents=True, exist_ok=True)
        Image.effect_mandelbrot((270, 480), (-2 + index, -1.5, 1, 1.5), 40).convert("RGB").save(
            image
        )
        await repository.save_keyframe(
            {
                "product_id": PRODUCT_ID, "shot_index": index, "status": "approved",
                "prompt": "p", "image_path": f"keyframes/{PRODUCT_ID}/shot_{index}.jpg",
                "attempts": 1, "error": None, "qa_problem": "",
            }
        )  # fmt: skip
    folder = media / "videos" / PRODUCT_ID
    _video(folder / "video.mp4", "testsrc")
    used = {str(index): 1 for index in range(len(SHOTS))}
    (folder / "video.json").write_text(json.dumps({"clip_attempts": used, "hook": ""}))
    hooks = {
        "opening": SHOTS[0]["voiceover"],
        "hooks": [{"id": "hook_1", "angle": "q", "text": HOOK}],
    }
    (folder / "hooks.json").write_text(json.dumps(hooks, ensure_ascii=False))
    (folder / "hook_1").mkdir()
    shutil.copy(folder / "video.mp4", folder / "hook_1" / "video.mp4")
    (folder / "hook_1" / "video.json").write_text(
        json.dumps({"clip_attempts": used, "hook": HOOK}, ensure_ascii=False)
    )
    return ProductCatalogService(repository)


@needs_ffmpeg
async def test_the_outputs_of_a_product_are_drafted_with_their_clips_and_lines(
    tmp_path: Path,
) -> None:
    service = await _product(tmp_path)
    drafts = {d.output_id: d for d in await service.originality_drafts(PRODUCT_ID, tmp_path)}
    assert set(drafts) == {f"video:{PRODUCT_ID}", f"video:{PRODUCT_ID}/hook_1"}
    main, hook = drafts[f"video:{PRODUCT_ID}"], drafts[f"video:{PRODUCT_ID}/hook_1"]
    assert main.clips == hook.clips == tuple(f"clips/61/shot_{i}.mp4#1" for i in range(3))
    assert main.hook == SHOTS[0]["on_screen_text"] and hook.hook == HOOK
    assert hook.voiceover.startswith(HOOK) and SHOTS[1]["voiceover"] in hook.voiceover
    assert (main.kind, hook.kind) == ("video", "hook")


@needs_ffmpeg
def test_the_originality_endpoint_warns_about_a_hook_variant(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    media = tmp_path / "media"
    service = asyncio.run(_product(media))
    app = FastAPI()
    app.include_router(router)
    app.state.postgres_runtime = runtime_container()

    async def provide() -> AsyncIterator[ProductCatalogService]:
        yield service

    app.dependency_overrides[get_product_catalog_service] = provide
    client = TestClient(app)
    base = f"/api/v1/products/{PRODUCT_ID}/originality"

    hook = client.get(f"{base}?output=hook_1")
    assert hook.status_code == 200, hook.text
    found = hook.json()
    assert found["level"] == "near" and found["match"]["output_id"] == f"video:{PRODUCT_ID}"
    assert "Dùng lại 3/3 cảnh" in found["reasons"][0] and found["hook_note"]
    main = client.get(base).json()
    assert main["level"] == "near" and main["match"]["kind"] == "hook"
    assert client.get(f"{base}?output=reply_1").status_code == 404
    assert client.get(f"{base}?output=photos").status_code == 404
    assert client.get(f"{base}?output=other").status_code == 422
    # the video still downloads
    assert client.get(f"/api/v1/products/{PRODUCT_ID}/hooks/hook_1/video").status_code == 200


@needs_ffmpeg
@needs_font
def test_the_photo_post_zip_ends_its_checklist_with_the_originality_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    media = tmp_path / "media"
    service = asyncio.run(_product(media))
    post = asyncio.run(service.build_photo_post(PRODUCT_ID, media))
    assert post is not None and post["keyframes"] == {"0": 1, "1": 1, "2": 1}
    app = FastAPI()
    app.include_router(router)
    app.state.postgres_runtime = runtime_container()

    async def provide() -> AsyncIterator[ProductCatalogService]:
        yield service

    app.dependency_overrides[get_product_catalog_service] = provide
    client = TestClient(app)
    photos = client.get(f"/api/v1/products/{PRODUCT_ID}/originality?output=photos").json()
    assert photos["level"] in {"different", "near"}  # the slides are the clips' first frames
    content = client.get(f"/api/v1/products/{PRODUCT_ID}/photos.zip")
    assert content.status_code == 200
    with zipfile.ZipFile(io.BytesIO(content.content)) as archive:
        checklist = archive.read("checklist.txt").decode()
    assert "[ ] Kiểm tra trùng lặp:" in checklist
    assert "[ ] Kiểm tra trước khi đăng:" in checklist


@needs_ffmpeg
def test_the_post_package_zip_ends_its_checklist_with_the_originality_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AIC_AI_DATA_ROOT", str(tmp_path))
    media = tmp_path / "media"
    service = asyncio.run(_product(media))
    package = {"captions": ["Kem chống nắng."], "hashtags": ["#quangcao"], "checklist": ["Bước"]}
    brief = {"title": "Kem chống nắng", "shots": SHOTS, "post_package": package}
    asyncio.run(service._repository.save_brief(PRODUCT_ID, "idea", brief, "approved"))
    app = FastAPI()
    app.include_router(router)
    app.state.postgres_runtime = runtime_container()

    async def provide() -> AsyncIterator[ProductCatalogService]:
        yield service

    app.dependency_overrides[get_product_catalog_service] = provide
    content = TestClient(app).get(f"/api/v1/products/{PRODUCT_ID}/post-package.zip")
    assert content.status_code == 200
    with zipfile.ZipFile(io.BytesIO(content.content)) as archive:
        checklist = archive.read("checklist.txt").decode()
    assert checklist.startswith("[ ] Bước\n")
    assert "[ ] Kiểm tra trùng lặp:" in checklist
