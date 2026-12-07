import io
import json
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from tests.pgstore import product_repository

from ai_content.domains.marketing.products.carousel import SIZE, render_slide, wrap
from ai_content.domains.marketing.products.clips import caption_font
from ai_content.domains.marketing.products.disclosure import AD_HASHTAG, PHOTO_NOTE
from ai_content.domains.marketing.products.service import KeyframeUnavailable, ProductCatalogService

needs_font = pytest.mark.skipif(caption_font() is None, reason="no font that draws Vietnamese")
PRODUCT_ID = "51"
TEXTS = ["Đi nắng mà da vẫn ổn?", "Thấm nhanh, không vệt trắng", "Kem tốt nhất cho mùa hè"]


def test_text_is_wrapped_to_the_width() -> None:
    from PIL import ImageFont

    font = ImageFont.load_default(size=40)
    lines = wrap("một hai ba bốn năm sáu bảy tám chín mười", font, 200)
    assert len(lines) > 1 and all(font.getlength(line) <= 200 for line in lines)
    assert wrap("  ", font, 200) == []


@needs_font
def test_a_slide_is_portrait_and_carries_the_ai_mark(tmp_path: Path) -> None:
    source = tmp_path / "key.jpg"
    Image.new("RGB", (941, 1672), "teal").save(source)
    output = tmp_path / "slide.jpg"
    render_slide(source, TEXTS[0], caption_font(), output)  # type: ignore[arg-type]
    with Image.open(output) as slide:
        assert slide.size == SIZE
        assert slide.getexif()[0x010E] == PHOTO_NOTE
        assert slide.getpixel((540, 330)) != slide.getpixel((540, 1700))  # the text box is drawn


async def _service(tmp_path: Path, approved: int) -> ProductCatalogService:
    repository = product_repository()
    await repository.upsert_detail(
        {"product_id": PRODUCT_ID, "title": "Kem", "price": {"sale": "159000"}, "images": ["u"]}
    )
    shots = [{"voiceover": "v", "on_screen_text": text} for text in TEXTS]
    brief = {
        "title": "Kem",
        "shots": shots,
        "post_package": {"captions": ["Kem mát"], "hashtags": ["#kem"]},
    }
    await repository.save_brief(PRODUCT_ID, "idea", brief, "approved")
    for index in range(len(TEXTS)):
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
    return ProductCatalogService(repository, flagged_words=("tốt nhất",))  # type: ignore[arg-type]


@needs_font
async def test_a_photo_post_needs_two_approved_scenes(tmp_path: Path) -> None:
    service = await _service(tmp_path, approved=1)
    with pytest.raises(KeyframeUnavailable, match="at least 2"):
        await service.build_photo_post(PRODUCT_ID, tmp_path)
    assert await service.build_photo_post("missing", tmp_path) is None


@needs_font
async def test_the_approved_scenes_become_slides_in_a_zip_with_caption_and_checklist(
    tmp_path: Path,
) -> None:
    service = await _service(tmp_path, approved=3)
    assert await service.photo_post(PRODUCT_ID, tmp_path) is None
    post = await service.build_photo_post(PRODUCT_ID, tmp_path)
    assert post is not None and post["slides"] == 3 and post["flagged"] == ["tốt nhất"]
    assert await service.photo_post(PRODUCT_ID, tmp_path) == post

    content = await service.photo_zip(PRODUCT_ID, tmp_path)
    assert content is not None
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert sorted(archive.namelist()) == [
            "01.jpg", "02.jpg", "03.jpg", "caption.txt", "checklist.txt",
        ]  # fmt: skip
        caption = archive.read("caption.txt").decode()
        checklist = archive.read("checklist.txt").decode().splitlines()
    assert "Kem mát" in caption and AD_HASHTAG in caption and "#kem" in caption
    assert "tốt nhất" in checklist[0] and "đăng ảnh" in checklist[1]
    assert all("video giới thiệu" not in step for step in checklist)

    assert await service.start_over(PRODUCT_ID, tmp_path)
    assert await service.photo_post(PRODUCT_ID, tmp_path) is None
    assert json.dumps(post)  # nothing in the post record that cannot be stored
