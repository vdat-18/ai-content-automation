import io
import json
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from tests.pgstore import product_repository

from ai_content.domains.marketing.products.carousel import SIZE
from ai_content.domains.marketing.products.clips import caption_font
from ai_content.domains.marketing.products.covers import choose_shots, render_cover
from ai_content.domains.marketing.products.service import KeyframeUnavailable, ProductCatalogService

needs_font = pytest.mark.skipif(caption_font() is None, reason="no font that draws Vietnamese")
PRODUCT_ID = "52"
ROLES = ["hook", "problem", "demo", "benefit", "call_to_action"]


def test_each_variant_takes_the_shot_of_its_role() -> None:
    assert choose_shots(ROLES, [0, 1, 2, 3, 4]) == [("hook", 0), ("demo", 2), ("result", 4)]


def test_a_missing_role_takes_an_unused_shot_near_the_middle_and_shots_never_repeat() -> None:
    assert choose_shots(["hook", "problem", "benefit"], [0, 1, 2]) == [
        ("hook", 0),
        ("demo", 1),
        ("result", 2),
    ]
    assert choose_shots(ROLES, [0, 3]) == [("hook", 0), ("demo", 3)]
    assert choose_shots(ROLES, [2]) == [("hook", 2)]
    assert choose_shots(ROLES, []) == []


@needs_font
def test_a_cover_is_portrait_with_its_text_inside_the_safe_zone(tmp_path: Path) -> None:
    source = tmp_path / "key.jpg"
    Image.new("RGB", (941, 1672), "teal").save(source)
    output = tmp_path / "cover.jpg"
    render_cover(
        source,
        "Giỏ đựng đồ gấp gọn trong ba giây",
        "giỏ đựng đồ",
        caption_font(),
        output,  # type: ignore[arg-type]
    )
    with Image.open(output) as cover:
        assert cover.size == SIZE
        rgb = cover.convert("RGB")
        plain = rgb.getpixel((540, 100))
        assert rgb.getpixel((540, 100)) == plain == rgb.getpixel((540, 1850))  # untouched edges
        band = [rgb.getpixel((540, y)) for y in range(480, 1250, 10)]
        assert any(pixel != plain for pixel in band)  # the text and its shade are drawn


async def _service(tmp_path: Path, approved: int):
    repository = product_repository()
    shots = [{"role": role} for role in ROLES]
    package = {
        "captions": ["c"], "hashtags": ["#a"], "cover_text": "Gọn trong 3 giây",
        "search_keyword": "giỏ đựng đồ", "pinned_comment": "p",
    }  # fmt: skip
    brief = {"title": "T", "shots": shots, "post_package": package}
    await repository.save_brief(PRODUCT_ID, "", brief, "approved")
    for index in range(len(shots)):
        image = f"keyframes/{PRODUCT_ID}/shot_{index}.jpg"
        (tmp_path / image).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (941, 1672), (40 * index, 90, 120)).save(tmp_path / image)
        await repository.save_keyframe(
            {
                "product_id": PRODUCT_ID, "shot_index": index,
                "status": "approved" if index < approved else "ready", "prompt": "p",
                "image_path": image, "attempts": 1, "error": None, "qa_problem": "",
            }
        )  # fmt: skip
    folder = tmp_path / "videos" / PRODUCT_ID
    folder.mkdir(parents=True)
    (folder / "video.mp4").write_bytes(b"video")
    (folder / "cover.jpg").write_bytes(b"first frame")
    return ProductCatalogService(repository)  # type: ignore[arg-type]


@needs_font
async def test_the_variants_are_made_from_approved_keyframes_and_the_pick_becomes_the_cover(
    tmp_path: Path,
) -> None:
    service = await _service(tmp_path, approved=5)
    assert await service.covers(PRODUCT_ID, tmp_path) is None
    info = await service.make_covers(PRODUCT_ID, tmp_path)
    assert info is not None and info["picked"] is None
    assert info["variants"] == [
        {"id": "hook", "shot_index": 0},
        {"id": "demo", "shot_index": 2},
        {"id": "result", "shot_index": 4},
    ]
    folder = tmp_path / "videos" / PRODUCT_ID
    assert all((folder / "covers" / f"{v['id']}.jpg").is_file() for v in info["variants"])

    with pytest.raises(ValueError, match="No cover variant"):
        await service.pick_cover(PRODUCT_ID, tmp_path, "nope")
    picked = await service.pick_cover(PRODUCT_ID, tmp_path, "demo")
    assert picked is not None and picked["picked"] == "demo" and picked["picked_at"]
    assert (folder / "cover.jpg").read_bytes() == (folder / "covers" / "demo.jpg").read_bytes()
    stored = json.loads((folder / "covers" / "covers.json").read_text(encoding="utf-8"))
    assert stored["picked"] == "demo"
    assert await service.pick_cover("missing", tmp_path, "demo") is None

    await service.make_covers(PRODUCT_ID, tmp_path)  # making them again forgets the old pick
    assert (await service.covers(PRODUCT_ID, tmp_path))["picked"] is None  # type: ignore[index]


@needs_font
async def test_the_post_zip_has_the_picked_cover_and_the_others_under_covers(
    tmp_path: Path,
) -> None:
    service = await _service(tmp_path, approved=3)
    info = await service.make_covers(PRODUCT_ID, tmp_path)
    assert info is not None and [v["id"] for v in info["variants"]] == ["hook", "demo", "result"]
    await service.pick_cover(PRODUCT_ID, tmp_path, "hook")
    content = await service.post_zip(PRODUCT_ID, tmp_path)
    assert content is not None
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = set(archive.namelist())
        assert {"cover.jpg", "covers/hook.jpg", "covers/demo.jpg", "covers/result.jpg"} <= names
        assert archive.read("cover.jpg") == archive.read("covers/hook.jpg")


async def test_covers_need_the_cover_text_and_an_approved_image(tmp_path: Path) -> None:
    service = await _service(tmp_path, approved=0)
    assert await service.make_covers("missing", tmp_path) is None
    if caption_font() is not None:
        with pytest.raises(KeyframeUnavailable, match="approved scene images"):
            await service.make_covers(PRODUCT_ID, tmp_path)
    nothing = await _service_without_text(tmp_path)
    with pytest.raises(KeyframeUnavailable, match="cover text"):
        await nothing.make_covers("53", tmp_path)


async def _service_without_text(tmp_path: Path) -> ProductCatalogService:
    repository = product_repository()
    await repository.save_brief("53", "", {"title": "T", "shots": [{"role": "hook"}]}, "approved")
    return ProductCatalogService(repository)  # type: ignore[arg-type]
