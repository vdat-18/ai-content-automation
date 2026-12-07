"""Video formats and hook types of a brief, and the numbered series of a product's videos."""

from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.pgstore import product_repository

from ai_content.domains.marketing.products.briefing import BriefUnavailable, ContentBriefWriter
from ai_content.domains.marketing.products.posting import (
    PostingPackageWriter,
    add_series,
    cross_posts,
    search_problems,
)
from ai_content.domains.marketing.products.series import (
    default_playlist,
    earlier_parts,
    series_parts,
)
from ai_content.domains.marketing.products.service import ProductCatalogService
from ai_content.entrypoints.api.dependencies import get_product_catalog_service
from ai_content.entrypoints.api.products import router

PRODUCT_ID = "1730000000000000001"
SECOND = f"{PRODUCT_ID}-v2"
THIRD = f"{PRODUCT_ID}-v3"
_BAML = Path(__file__).parents[1] / "baml_src"


# The brief writer


class _Baml:
    def __init__(self, format_problem: str = "") -> None:
        self.format_problem = format_problem
        self.asked: list[tuple[str, str, int, str]] = []

    async def DraftContentBrief(self, *arguments):
        self.asked.append(tuple(arguments[-4:]))
        return SimpleNamespace(
            model_dump=lambda: {
                "title": "T",
                "product_photo_numbers": [1],
                "hook_type": "shock",
                "format_problem": self.format_problem,
                "shots": [{}],
            }
        )


def _photos(request: httpx.Request) -> httpx.Response:
    from test_product_briefs import _picture

    return httpx.Response(200, content=_picture())


async def _write(baml: _Baml, **choices: object) -> dict:
    async with httpx.AsyncClient(transport=httpx.MockTransport(_photos)) as http:
        return await ContentBriefWriter(baml).write(
            {"images": ["https://x/p1.jpg"]}, "", http, **choices
        )


async def test_the_brief_records_its_format_and_the_hook_type_chosen_or_given() -> None:
    baml = _Baml()
    brief = await _write(baml, video_format="tutorial")
    assert (brief["format"], brief["hook_type"]) == ("tutorial", "shock")
    assert "format_problem" not in brief
    brief = await _write(baml, video_format="hands_on", hook_type="question")
    assert (brief["format"], brief["hook_type"]) == ("hands_on", "question")
    brief = await _write(baml, series_part=2, earlier_parts="Phần 1: A")
    assert brief["format"] == "review"  # the default
    assert baml.asked == [
        ("tutorial", "", 0, ""),
        ("hands_on", "question", 0, ""),
        ("review", "", 2, "Phần 1: A"),
    ]


async def test_a_before_and_after_without_a_visible_result_is_refused() -> None:
    baml = _Baml(format_problem="không có kết quả nhìn thấy được")
    with pytest.raises(BriefUnavailable, match="no visible before and after"):
        await _write(baml, video_format="before_after")
    # the same note means nothing for another format
    assert (await _write(baml, video_format="review"))["format"] == "review"


def test_the_brief_prompt_adapts_to_the_format_and_opens_with_a_visible_result() -> None:
    text = " ".join((_BAML / "content_brief.baml").read_text(encoding="utf-8").split())
    for format_name in ("hands_on", "tutorial", "unboxing", "before_after"):
        assert f'video_format == "{format_name}"' in text
    assert "the first frame of the first shot already shows a visible result" in text
    assert "never a promise of one" in text
    assert "lands within 3 seconds" in text
    assert "choose a selling angle none of them used" in text
    assert "makes the viewer want part {{ series_part + 1 }}" in text


# The series


def test_the_series_order_is_creation_order_unless_the_user_changed_it() -> None:
    made = [PRODUCT_ID, SECOND, THIRD]
    assert series_parts(made, []) == made
    assert series_parts(made, [THIRD, "gone", THIRD]) == [THIRD, PRODUCT_ID, SECOND]


def test_the_playlist_is_named_after_the_product() -> None:
    briefs = [{"search_keyword": ""}, {"search_keyword": "quạt cầm tay mini"}]
    assert default_playlist({"title": "X"}, briefs) == "Quạt cầm tay mini – review thật"
    title = {"title": "Quạt mini cầm tay sạc pin 2024"}
    assert default_playlist(title, []) == "Quạt mini cầm tay – review thật"
    assert earlier_parts([{"title": "A", "selling_angle": "mát"}]) == (
        "Phần 1: A. Selling angle: mát"
    )


class _Writer:
    def __init__(self) -> None:
        self.asked: list[dict] = []

    async def write(self, product, user_idea, shot_count=1, person_photos=None, **context):
        self.asked.append(context)
        number = len(self.asked)
        return {
            "title": f"Video {number}",
            "selling_angle": f"angle {number}",
            "search_keyword": "áo thun",
            "format": context["video_format"],
            "hook_type": context["hook_type"] or "story",
            "shots": [{"role": "hook", "keyframe_prompt": "x"}] * shot_count,
        }


async def _service(writer: _Writer | None = None, **parts: object) -> ProductCatalogService:
    repository = product_repository()
    await repository.upsert_detail(
        {"product_id": PRODUCT_ID, "title": "Áo thun cotton nam nữ", "images": []}
    )
    await repository.select_product(PRODUCT_ID, "áo thun")
    return ProductCatalogService(repository, briefer=writer, **parts)


async def test_a_part_of_a_series_knows_its_number_and_the_earlier_angles() -> None:
    writer = _Writer()
    service = await _service(writer)
    await service.create_brief(PRODUCT_ID, person_photos=[b"face"], video_format="unboxing")
    assert writer.asked[0]["series_part"] == 0  # not a series yet
    series = await service.set_series(SECOND, None, None)
    assert series is not None and series["playlist_name"] == "Áo thun – review thật"
    record = await service.create_brief(SECOND, person_photos=[b"face"], hook_type="question")
    assert record is not None and record["brief"]["series_part"] == 2
    assert writer.asked[1]["series_part"] == 2
    assert writer.asked[1]["earlier_parts"] == "Phần 1: Video 1. Selling angle: angle 1"
    assert (writer.asked[1]["video_format"], writer.asked[1]["hook_type"]) == ("review", "question")

    series = await service.series(SECOND)
    assert [(p["project_id"], p["part"], p["format"]) for p in series["parts"]] == [
        (PRODUCT_ID, 1, "unboxing"),
        (SECOND, 2, "review"),
    ]
    await service.set_series(PRODUCT_ID, "Áo thun – phần thật", [SECOND])
    series = await service.series(PRODUCT_ID)
    assert series["playlist_name"] == "Áo thun – phần thật"
    assert [p["project_id"] for p in series["parts"]] == [SECOND, PRODUCT_ID]
    # a new video comes after every part; the earlier parts are told in series order
    await service.create_brief(THIRD, person_photos=[b"face"])
    assert writer.asked[2]["series_part"] == 3
    assert writer.asked[2]["earlier_parts"].startswith("Phần 1: Video 2")

    with pytest.raises(ValueError, match="video of this product"):
        await service.set_series(PRODUCT_ID, None, ["999"])
    assert await service.stop_series(PRODUCT_ID)
    assert (await service.series(PRODUCT_ID))["enabled"] is False


def test_a_part_numbers_its_cover_and_captions_and_names_the_playlist() -> None:
    package = {
        "search_keyword": "áo thun",
        "captions": ["Áo thun mát. Mở giỏ hàng"],
        "hashtags": ["#aothun"],
        "cover_text": "Áo thun mặc cả ngày mát",
        "pinned_comment": "Áo thun cotton.",
        "checklist": ["Bật nhãn AI"],
    }
    add_series(package, 2, "Áo thun – review thật")
    assert package["cover_text"] == "Phần 2: Áo thun mặc cả ngày mát"
    assert package["captions"] == ["Phần 2: Áo thun mát. Mở giỏ hàng"]
    assert package["playlist"] == "Áo thun – review thật" and package["series_part"] == 2
    assert "danh sách phát (playlist) “Áo thun – review thật”" in package["checklist"][-1]
    brief = {"shots": [{"on_screen_text": "Áo thun", "voiceover": ""}]}
    assert search_problems(brief, package) == []  # "Phần 2" is not counted in the cover words
    assert cross_posts({}, package)["youtube"]["title"] == "Áo thun – Phần 2"


async def test_the_posting_package_of_a_part_is_numbered() -> None:
    class _Baml:
        async def WritePostingPackage(self, product_json, brief_json):
            return SimpleNamespace(
                search_keyword="áo thun",
                captions=["Áo thun mát nha"],
                hashtags=["#aothun"],
                cover_text="Áo thun mát",
                pinned_comment="Áo thun cotton.",
            )

    service = await _service(poster=PostingPackageWriter(_Baml()))
    await service._repository.save_brief(PRODUCT_ID, "", {"title": "T"}, "approved")
    plain = await service.create_post_package(PRODUCT_ID)
    assert plain is not None and "playlist" not in plain
    await service.set_series(PRODUCT_ID, "Áo thun – review thật", None)
    package = await service.create_post_package(PRODUCT_ID)
    assert package is not None
    assert package["cover_text"] == "Phần 1: Áo thun mát"
    assert package["facebook"]["caption"].startswith("Phần 1: Áo thun mát nha")
    assert any("Áo thun – review thật" in step for step in package["checklist"])


def test_the_series_api() -> None:
    import asyncio

    service = asyncio.run(_service())
    app = FastAPI()
    app.include_router(router)

    async def provide() -> AsyncIterator[ProductCatalogService]:
        yield service

    app.dependency_overrides[get_product_catalog_service] = provide
    client = TestClient(app)
    url = f"/api/v1/products/{SECOND}/series"
    assert client.get(url).json() == {
        "product_id": PRODUCT_ID,
        "enabled": False,
        "playlist_name": "",
        "parts": [],
    }
    started = client.put(url, json={}).json()
    assert started["enabled"] and started["playlist_name"] == "Áo thun cotton nam – review thật"
    renamed = client.put(url, json={"playlist_name": " Áo thun – phần 1 "}).json()
    assert renamed["playlist_name"] == "Áo thun – phần 1"
    assert client.put(url, json={"project_order": ["999"]}).status_code == 422
    assert client.put(url, json={"project_order": ["a b"]}).status_code == 422
    assert client.get("/api/v1/products/42/series").status_code == 404
    assert client.delete(url).json() == {"deleted": True}
    assert client.get(url).json()["enabled"] is False
